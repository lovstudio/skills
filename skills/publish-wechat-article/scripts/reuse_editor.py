#!/usr/bin/env python3
"""Audit native players in an open WeChat draft. Only --restore can insert library items."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

from bs4 import BeautifulSoup

from article_media import verify_transfer


CHANNEL_KEYS = ("data-id", "data-nonceid", "data-username", "data-pluginname", "data-type")


class RecoveryError(ValueError):
    """Only fixed diagnostics, never browser output or session values."""


def require(condition, code):
    if not condition:
        raise RecoveryError(code)


def fingerprint(key):
    serialized = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def compact(text):
    return " ".join(text.split())


def build_plan(root: Path, suggest=False):
    root = root.resolve()
    try:
        transfer = verify_transfer(root)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise RecoveryError("transfer_invalid") from exc
    files = read_json(root / "editor/files.json")
    title = (root / "manuscript.md").read_text(encoding="utf-8").splitlines()[0][2:].strip()
    bindings = {"title": title, "entries": []} if suggest or not files else read_json(root / "editor/bindings.json")
    require(title and title == bindings["title"], "title_changed")
    entries = bindings["entries"]
    require(isinstance(files, list) and isinstance(entries, list), "bindings_invalid")
    require(suggest or len(files) == len(entries), "binding_count")
    html = (root / "article.lovpen.wechat.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    players = []
    paragraphs = []
    channels = []
    for node in soup.select("p,mp-common-videosnap"):
        if node.find_parent("mp-common-videosnap"):
            continue
        if node.name == "p":
            text = compact(node.get_text())
            if text:
                paragraphs.append(text)
        else:
            keys = [node.get(key) for key in CHANNEL_KEYS]
            require(all(keys) and paragraphs, "channel_invalid")
            channels.append((paragraphs[-1], fingerprint(keys)))

    channel_index = file_index = 0
    for part in transfer["media"]:
        if part["route"] == "channels":
            require(channel_index < len(channels), "channel_count")
            anchor, digest = channels[channel_index]
            channel_index += 1
            players.append(dict(type="channels", anchor=anchor, mediaHash=digest))
        for attachment in part["editorAttachments"]:
            require(file_index < len(files), "file_count")
            row = files[file_index]
            require(row["slot"] == part["slot"] and row["label"] == attachment["label"], "file_order")
            path = (root / row["file"]).resolve()
            require(root in path.parents and path.is_file(), "file_invalid")
            kind = {".mp3": "audio", ".mp4": "video"}.get(path.suffix.lower())
            require(kind, "file_type")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            require(digest == row["sha256"], "file_changed")
            if suggest:
                entry = dict(anchor=row["after"], title="", mediaHash=None)
            else:
                entry = entries[file_index]
                require(entry["fileHash"] == digest, "file_changed")
                require(entry["type"] == kind and entry["label"] == row["label"], "binding_order")
                require(isinstance(entry["title"], str) and compact(entry["title"]), "library_title")
                require(re.fullmatch("[0-9a-f]{64}", entry["mediaHash"]), "media_hash")
            players.append(dict(type=kind, label=row["label"], title=entry["title"],
                                anchor=entry["anchor"], fileHash=digest, mediaHash=entry["mediaHash"]))
            file_index += 1
    require(channel_index == len(channels) and file_index == len(files), "file_count")
    seen = set()
    previous = -1
    for item in players:
        anchor = compact(item["anchor"])
        matches = [i for i, text in enumerate(paragraphs) if text.endswith(anchor)]
        require(anchor and len(matches) == 1, "source_anchor")
        index = matches[0]
        require(index >= previous, "source_order")
        previous = index
        # Bind the whole visible paragraph even when the old file contains only its suffix.
        item["paragraph"] = paragraphs[index]
        digest = item["mediaHash"]
        if digest:
            require(digest not in seen, "duplicate_binding")
            seen.add(digest)
    return dict(title=title, players=players)


# Keep the browser bridge self-contained. Neither page URLs nor raw native IDs reach stdout.
BRIDGE = r"""
const crypto = await import('node:crypto');
const hash = key => crypto.createHash('sha256').update(JSON.stringify(key)).digest('hex');
const stop = code => { throw {code}; };
const compact = text => text.trim().replace(/\s+/g, ' ');

function audit(plan, snapshot, suggest) {
  const positions = plan.players.map(item => {
    const matches = snapshot.paragraphs.flatMap((text, i) =>
      text.endsWith(compact(item.anchor)) ? [i] : []);
    if (matches.length !== 1 || snapshot.paragraphs[matches[0]] !== item.paragraph)
      stop('editor_anchor');
    return matches[0];
  });
  if (positions.some((n,i) => i && positions[i-1] > n)) stop('editor_order');
  const present = new Set(), keys = new Set();
  let last = -1;
  for (const [i, player] of snapshot.players.entries()) {
    if (!player.key || (Array.isArray(player.key) && !player.key.every(Boolean))) stop('missing_identity');
    const digest = hash(player.key);
    if (keys.has(digest)) stop('duplicate_player');
    keys.add(digest);
    const index = suggest ? i : plan.players.findIndex(x => x.mediaHash === digest);
    const item = plan.players[index];
    if (!item || item.type !== player.type || (item.mediaHash && item.mediaHash !== digest))
      stop('unexpected_identity');
    if (index <= last) stop('editor_order');
    if (positions[index] !== player.position) stop('player_position');
    present.add(index);
    last = index;
  }
  const missing = plan.players.flatMap((item,i) => present.has(i) ? [] : [i]);
  if (missing.some(i => plan.players[i].type === 'channels')) stop('channel_missing');
  if (suggest && missing.length) stop('incomplete_suggestion');
  return {missing, positions};
}

// Re-read the target and body in the same DOM turn as every action. The final
// confirmation is confined to the verified media picker, never a global button.
function editorStep({target, action, before, item, key}) {
  const compact = text => text.trim().replace(/\s+/g, ' ');
  const visible = x => x.getClientRects().length && getComputedStyle(x).visibility !== 'hidden';
  const all = (selector, parent=document) => [...parent.querySelectorAll(selector)].filter(visible);
  const url = new URL(location.href);
  if (url.origin !== 'https://mp.weixin.qq.com' || url.pathname !== '/cgi-bin/appmsg' ||
      url.searchParams.get('t') !== 'media/appmsg_edit' ||
      url.searchParams.get('action') !== 'edit' || url.searchParams.getAll('appmsgid').length !== 1 ||
      url.searchParams.get('appmsgid') !== target.id) return {error:'wrong_draft'};
  if (target.account) {
    const accounts = all('.weui-desktop-account__nickname,.weui-desktop-account__name')
      .map(x => compact(x.innerText)).filter(Boolean);
    if (window.wx?.data?.nick_name) accounts.push(compact(window.wx.data.nick_name));
    if (!accounts.length || accounts.some(name => name !== target.account)) return {error:'wrong_account'};
  }
  const editors = all('.ProseMirror');
  const bodies = editors.slice(1).filter(x => x.isContentEditable && x.querySelector('p'));
  if (bodies.length !== 1 || compact(editors[0].innerText) !== compact(target.title))
    return {error:'wrong_editor'};
  const ed = bodies[0], nodes = [], paragraphs = [], players = [];
  const native = 'mp-common-mpaudio,iframe.video_iframe,mp-common-videosnap';
  let position = -1;
  for (const x of ed.querySelectorAll('p,img,h1,h2,h3,h4,h5,h6,iframe,audio,video,mpvoice,mp-common-mpaudio,mp-common-videosnap')) {
    if (x.parentElement.closest(native) || x.matches('img.ProseMirror-separator')) continue;
    if (x.matches(native)) {
      if (x.matches('mp-common-mpaudio')) {
        players.push({type:'audio', key:x.getAttribute('voice_encode_fileid'), position});
      } else if (x.matches('iframe')) {
        players.push({type:'video', key:x.getAttribute('data-mpvid'), position});
      } else {
        players.push({type:'channels', key:target.channelKeys.map(k => x.getAttribute(k)), position});
      }
    } else if (x.matches('audio,video,iframe,mpvoice')) {
      return {error:'unknown_player'};
    } else if (x.matches('p')) {
      if (!compact(x.innerText)) continue;
      position = nodes.length;
      nodes.push(x);
      paragraphs.push(compact(x.innerText));
    } else {
      position = -1;
    }
  }
  const snapshot = {paragraphs, players};
  if (action === 'read') return snapshot;
  if (JSON.stringify(snapshot) !== JSON.stringify(before)) return {error:'concurrent_change'};
  const click = node => {
    if (!node || node.closest('.ProseMirror,[contenteditable=true]') ||
        node.matches(':disabled,[aria-disabled=true]') || (node.closest('form') && node.type === 'submit') ||
        /保存|发表|发布|协议|同意/.test([node.innerText,node.title,node.getAttribute('aria-label')].join(' ')))
      return {error:'control_unavailable'};
    node.click();
    return {ok:true};
  };
  const modal = '.weui-desktop-dialog,.weui-desktop-dialog__wrp,[role=dialog]';
  const audio = item.type === 'audio';
  if (action === 'open') {
    if (all(modal).length) return {error:'dialog_open'};
    const control = all(audio ? '#audio_music_plugin_btn' : '#js_editor_insertvideo');
    const paragraph = nodes[item.position];
    if (control.length !== 1 || !paragraph || !visible(paragraph) || paragraph.querySelector(native))
      return {error:'selection_failed'};
    ed.focus({preventScroll:true});
    const range = document.createRange(), selection = getSelection();
    range.selectNodeContents(paragraph);
    range.collapse(false);
    selection.removeAllRanges();
    selection.addRange(range);
    if (document.activeElement !== ed || !paragraph.contains(selection.focusNode))
      return {error:'selection_failed'};
    return click(control[0]);
  }
  if (action === 'menu') {
    const menu = all('.js_insertaudio');
    if (menu.length !== 1 || all(modal).length) return {error:'control_unavailable'};
    return click(menu[0]);
  }
  const rowSelector = audio ? '.audio_item' : '.more-video__item';
  const titleSelector = audio ? '.audio_title' : '.more-video__item-title';
  const rows = all(rowSelector);
  const hits = rows.filter(x => compact(x.querySelector(titleSelector)?.innerText || '') === compact(item.title));
  if (hits.length !== 1) return {error:'library_title_ambiguous'};
  const row = hits[0], dialog = row.closest(modal);
  if (!dialog || dialog.closest('.ProseMirror,[contenteditable=true]') || all(modal).some(x => !x.contains(row)) ||
      /同意|协议|发表|保存草稿|确认发布/.test(dialog.innerText)) return {error:'unsafe_dialog'};
  if (/转码中|未通过|失败|审核中/.test(row.innerText) || row.querySelector('input:disabled'))
    return {error:'library_unavailable'};
  const attrs = audio ? ['voice_encode_fileid','data-voice-encode-fileid','data-voice_encode_fileid']
                      : ['data-mpvid','data-vid'];
  const ids = new Set();
  for (const attr of attrs) {
    for (const node of [row, ...row.querySelectorAll('['+attr+']')]) {
      if (node.getAttribute(attr)) ids.add(node.getAttribute(attr));
    }
  }
  if (ids.size !== 1) return {error:'library_identity_unavailable'};
  const [id] = ids;
  if (action === 'inspect') return {id};
  if (key !== id) return {error:'library_identity_changed'};
  const selected = [...dialog.querySelectorAll('input:checked')];
  if (action === 'select') {
    if (selected.length) return {error:'unexpected_selection'};
    const buttons = all(audio ? '.audio_title' : '.weui-desktop-icon-checkbox', row);
    if (buttons.length !== 1) return {error:'control_unavailable'};
    return click(buttons[0]);
  }
  if (action !== 'insert' || selected.length !== 1 || !row.contains(selected[0]))
    return {error:'unexpected_selection'};
  const buttons = all('button,[role=button],a.weui-desktop-btn', dialog)
    .filter(x => compact(x.innerText) === (audio ? '插入' : '确定'));
  if (buttons.length !== 1) return {error:'control_unavailable'};
  return click(buttons[0]);
}

async function run(config, page) {
  const {plan, target, restore, suggest} = config;
  const step = async (action, before, item, key) => {
    const result = await page.evaluate(editorStep, {target, action, before, item, key});
    if (result.error) stop(result.error);
    return result;
  };
  let snapshot = await step('read');
  const {missing, positions} = audit(plan, snapshot, suggest);
  if (suggest) {
    const entries = plan.players.flatMap((item, i) => {
      if (item.type === 'channels') return [];
      const {paragraph, ...entry} = item;
      return [{...entry, mediaHash:hash(snapshot.players[i].key)}];
    });
    return {status:'review_required', bindingSuggestion:{title:plan.title, entries}};
  }
  const labels = missing.map(i => plan.players[i].label);
  if (!restore || !missing.length)
    return {status:missing.length ? 'missing' : 'matched', missing:labels, count:snapshot.players.length};

  // Inserting after a paragraph prepends to its group. Only a missing prefix can be restored.
  for (const i of missing) {
    if (positions.some((n,j) => j < i && positions[i] === n && !missing.includes(j)))
      stop('shared_anchor_gap');
  }
  for (const i of [...missing].reverse()) {
    const item = {...plan.players[i], position:positions[i]};
    await step('open', snapshot, item);
    if (item.type === 'audio') {
      await page.waitForSelector('.js_insertaudio', {state:'visible',timeout:5000});
      await step('menu', snapshot, item);
    }
    const selector = item.type === 'audio' ? '.audio_item .audio_title' : '.more-video__item .more-video__item-title';
    await page.waitForSelector(selector, {state:'visible',timeout:8000});
    const {id} = await step('inspect', snapshot, item);
    if (!id || hash(id) !== item.mediaHash) stop('library_identity_mismatch');
    await step('select', snapshot, item, id);
    await step('insert', snapshot, item, id);
    await page.waitForFunction(n => [...document.querySelectorAll('.ProseMirror')]
      .some(ed => ed.querySelectorAll('mp-common-mpaudio,iframe.video_iframe,mp-common-videosnap').length > n),
      snapshot.players.length, {timeout:8000});
    const after = await step('read');
    if (JSON.stringify(after.paragraphs) !== JSON.stringify(snapshot.paragraphs) ||
        after.players.length !== snapshot.players.length+1) stop('concurrent_change');
    const pending = audit(plan, after, false).missing;
    if (JSON.stringify(pending) !== JSON.stringify(missing.filter(index => index < i)))
      stop('insert_unverified');
    snapshot = after;
  }
  return {status:'review_before_save', inserted:labels, count:snapshot.players.length};
}

try {
  const task = await taskSpace(config.space);
  console.log('player-result ' + JSON.stringify(await run(config, task.page(config.page))));
} catch (error) {
  const code = /^[a-z_]+$/.test(error?.code) ? error.code : 'browser_error';
  console.log('player-result ' + JSON.stringify({status:'blocked',code}));
}
"""


def browser(config):
    try:
        guide = subprocess.run(["ego-browser", "skill"], capture_output=True, text=True, timeout=15)
        require(guide.returncode == 0 and "[ego-browser:skill] end of guide" in guide.stdout,
                "ego_guide")
        script = "const config = " + json.dumps(config, ensure_ascii=True) + ";\n" + BRIDGE
        result = subprocess.run(["ego-browser", "nodejs"], input=script, capture_output=True,
                                text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RecoveryError("browser_unavailable") from exc
    marker = "player-result "
    lines = [line.removeprefix(marker) for line in (result.stdout + '\n' + (result.stderr or '')).splitlines()
             if line.startswith(marker)]
    require(result.returncode == 0 and len(lines) == 1, "browser_error")
    return json.loads(lines[0])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--space", "--task-space", type=int, required=True)
    parser.add_argument("--page", required=True)
    parser.add_argument("--appmsg-id", required=True, help="Exact editor draft ID, never a URL")
    parser.add_argument("--account-name", help="Verified account name, required for --restore")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--suggest", action="store_true", help="Read an already populated draft for manual binding")
    modes.add_argument("--restore", action="store_true", help="Insert missing verified library items only")
    args = parser.parse_args(argv)
    try:
        require(args.space > 0 and re.fullmatch("p[1-9][0-9]*", args.page), "page_invalid")
        require(re.fullmatch("[1-9][0-9]*", args.appmsg_id), "draft_id_invalid")
        account = compact(args.account_name or "")
        require(not args.restore or account, "account_required")
        plan = build_plan(args.folder, args.suggest)
        target = dict(title=plan["title"], id=args.appmsg_id, account=account, channelKeys=CHANNEL_KEYS)
        result = browser(dict(plan=plan, target=target, space=args.space, page=args.page,
                              restore=args.restore, suggest=args.suggest))
    except RecoveryError as exc:
        result = dict(status="blocked", code=str(exc))
    except (AttributeError, IndexError, KeyError, OSError, TypeError, ValueError):
        result = dict(status="blocked", code="package_invalid")
    status = result["status"]
    if status == "blocked":
        result["recovery"] = ("停止操作，检查编辑器是否已有部分改动，按 references/player-recovery.md "
                              "核对目标与绑定后重新只读检查。")
    result["mode"] = "restore" if args.restore else "suggest" if args.suggest else "audit"
    result["verificationPending"] = True
    print(json.dumps(result, ensure_ascii=False))
    return {"matched": 0, "review_required": 0, "review_before_save": 0, "missing": 3}.get(status, 2)


if __name__ == "__main__":
    raise SystemExit(main())
