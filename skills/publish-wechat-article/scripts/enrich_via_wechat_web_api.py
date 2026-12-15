#!/usr/bin/env python3
"""Snapshot and verify editor-only WeChat fields through ego-browser.

The 2026-10 ProseMirror editor no longer exposes the legacy named form fields
(js_file_id, cdn_url0, data_seq), so posting a copied form to the private
operate_appmsg endpoint would reset settings the form no longer carries.  The
write therefore happens in the editor UI (see references/editor-enrichment.md);
this script reads the persisted state before the write and, after the UI save,
opens the same draft again and verifies it.  Every read opens a throwaway page
in the agent's ego-browser task space and closes it immediately, so an idle
editor tab cannot autosave over newer edits.  The session token never leaves
the page and is redacted from any browser output that reaches the terminal.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from verify_article_state import MISSING, flatten, parse_expected, verify


class EnrichmentError(RuntimeError):
    pass


STATE_MARKER = "LOV_WECHAT_EDITOR_STATE "
# Edit-page type observed for news drafts in the 2026-10 editor.
EDITOR_TYPE = "77"
COVER_KEYS = ("cdn_url", "cdn_235_1_url", "cdn_1_1_url", "cdn_url_back")
PAGE_DATA_KEYS = ("copyright_type", "original_article_type", *COVER_KEYS)

EXTRACT_JS = r"""(keys) => {
  const shown = (e) => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden";
  };
  const clean = (e) => (e.innerText || "").replace(/\s+/g, " ").trim();
  const value = (selectors) => {
    for (const selector of selectors) {
      const e = document.querySelector(selector);
      const v = e && ("value" in e ? e.value : e.getAttribute("data-value"));
      if (v != null && String(v).trim()) return String(v).trim();
    }
    return null;
  };
  const editors = Array.from(document.querySelectorAll('.ProseMirror[contenteditable="true"]'));
  const body = editors.slice().sort((a, b) => b.innerHTML.length - a.innerHTML.length)[0] || null;
  const titleEditor = editors.find((e) => e !== body) || null;
  const html = document.documentElement.innerHTML;
  const pageData = {};
  for (const key of keys) {
    const i = html.indexOf('"' + key + '":');
    pageData[key] = i < 0 ? null : html.slice(i, i + 1500);
  }
  const params = new URL(location.href).searchParams;
  return {
    location: { t: params.get("t"), appmsgid: params.get("appmsgid") },
    editor: body ? "prosemirror" : document.querySelector("#ueditor_0, .edui-body-container") ? "ueditor" : "unknown",
    title: value(["#title", "textarea#title", 'input[name="title"]', ".js_title"]) ?? (titleEditor ? clean(titleEditor) : null),
    author: value(["#author", "input#author", 'input[name="author"]', ".js_author"]),
    digest: value(["#js_description", 'textarea[name="digest"]', ".js_desc"]),
    bodyText: body ? body.innerText : null,
    bodyImages: body
      ? Array.from(body.querySelectorAll("img"))
          .filter((img) => !img.classList.contains("ProseMirror-separator"))
          .map((img) => img.getAttribute("data-src") || img.getAttribute("src") || "")
      : [],
    originalRows: Array.from(document.querySelectorAll('.origined__setting-group, [class*="origined__area"]'))
      .map((e) => ({ visible: shown(e), text: clean(e) }))
      .filter((row) => row.text.startsWith("原创")),
    pageData,
  };
}"""

READY_JS = r"""() =>
  document.querySelectorAll('.ProseMirror[contenteditable="true"]').length >= 2 &&
  Boolean(document.querySelector(".origined__setting-group")) &&
  document.documentElement.innerHTML.includes('"copyright_type"')"""

ROUND_TEMPLATE = r"""const ARGS = __ARGS__;
const MARK = __MARK__;
const READY = __READY__;
const EXTRACT = __EXTRACT__;
const tokenFrom = (url) => {
  try {
    const parsed = new URL(url);
    return parsed.hostname === "mp.weixin.qq.com" ? parsed.searchParams.get("token") : null;
  } catch {
    return null;
  }
};
const task = await taskSpace(ARGS.taskSpace);
let token = (await task.tabs()).map((tab) => tokenFrom(tab.url)).find(Boolean) || null;
const page = await task.newPage();
try {
  if (!token) {
    await page.goto("https://mp.weixin.qq.com/", { waitUntil: "load", timeout: ARGS.timeoutMs });
    await page.waitForFunction(() => new URL(location.href).searchParams.get("token"), undefined, { timeout: 8000 }).catch(() => null);
    token = tokenFrom(await page.url());
  }
  if (!token) {
    console.log(MARK + JSON.stringify({ loggedIn: false }));
  } else {
    const query = new URLSearchParams({
      t: "media/appmsg_edit", action: "edit", type: ARGS.editorType,
      appmsgid: ARGS.appMsgId, token, lang: "zh_CN",
    });
    await page.goto("https://mp.weixin.qq.com/cgi-bin/appmsg?" + query, { waitUntil: "load", timeout: ARGS.timeoutMs });
    const ready = await page.waitForFunction(READY, undefined, { timeout: ARGS.timeoutMs }).then(() => true, () => false);
    if (!ready) {
      console.log(MARK + JSON.stringify({ loggedIn: true, ready: false, path: new URL(await page.url()).pathname }));
    } else {
      // Settings rows and lazy image attributes settle shortly after the editor mounts.
      await page.waitForTimeout(1500);
      console.log(MARK + JSON.stringify({ loggedIn: true, ready: true, ...(await page.evaluate(EXTRACT, ARGS.pageDataKeys)) }));
    }
  }
} finally {
  await page.close();
}
"""

_JSON_VALUE = re.compile(r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?|true|false|null')
_DECLARED = re.compile(r"(?P<type>[^·•・\s]+原创)\s*[·•・]\s*作者\s*[:：]\s*(?P<author>.+)$")


def _redact_url(text: str) -> str:
    return re.sub(r"(token=)[^&\s\"']+", r"\1[REDACTED]", text)


def build_round(task_space: str, app_msg_id: str, timeout_ms: int = 40_000) -> str:
    if not re.fullmatch(r"\d+", str(app_msg_id)):
        raise EnrichmentError("--appmsg-id 必须是公众号后台草稿的数字 appmsgid。")
    args = {
        "taskSpace": int(task_space) if str(task_space).isdigit() else task_space,
        "appMsgId": str(app_msg_id),
        "editorType": EDITOR_TYPE,
        "pageDataKeys": list(PAGE_DATA_KEYS),
        "timeoutMs": timeout_ms,
    }
    return (
        ROUND_TEMPLATE.replace("__MARK__", json.dumps(STATE_MARKER))
        .replace("__READY__", READY_JS)
        .replace("__EXTRACT__", EXTRACT_JS)
        .replace("__ARGS__", json.dumps(args, ensure_ascii=False))
    )


def run_ego_round(script: str, *, timeout: int = 180) -> dict[str, Any]:
    binary = shutil.which("ego-browser")
    if not binary:
        raise EnrichmentError("未找到 ego-browser CLI；先按 ego-browser Skill 的 references/install.md 安装 ego lite。")
    try:
        completed = subprocess.run(
            [binary, "nodejs"], input=script, capture_output=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        raise EnrichmentError(f"ego-browser 在 {timeout} 秒内没有返回。") from None
    # ego-browser 0.6.1.13 prints console.log output to stderr and leaves stdout empty.
    output = completed.stdout + "\n" + completed.stderr
    for line in output.splitlines():
        if line.startswith("[ego-browser:notice]"):
            print(_redact_url(line), file=sys.stderr)
    for line in output.splitlines():
        if line.startswith(STATE_MARKER):
            try:
                return json.loads(line[len(STATE_MARKER):])
            except json.JSONDecodeError:
                raise EnrichmentError("ego-browser 返回的编辑页状态不是合法 JSON，已停止。") from None
    tail = "\n".join(output.strip().splitlines()[-6:])
    raise EnrichmentError(f"ego-browser 没有返回编辑页状态（exit {completed.returncode}）：{_redact_url(tail)}")


def page_value(window: str | None, key: str) -> Any:
    """Decode the JSON value that starts a page-data window captured in the editor."""
    if not window:
        return None
    match = re.match(r'"%s"\s*:\s*' % re.escape(key), window)
    value = _JSON_VALUE.match(window, match.end()) if match else None
    return json.loads(value.group(0)) if value else None


def asset_identity(url: Any) -> str | None:
    """Compare WeChat CDN assets by host and path; scheme, query and the /640 size vary."""
    if not isinstance(url, str) or not url.strip():
        return None
    parts = urlsplit(url.strip())
    path = parts.path
    if parts.hostname in {"mmbiz.qpic.cn", "mmbiz.qlogo.cn"} and path.rsplit("/", 1)[-1] in {"0", "640"}:
        path = path.rsplit("/", 1)[0] + "/0"
    return urlunsplit(("https", parts.netloc, path, "", ""))


def original_status(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Read the declaration from visible rows only; the editor keeps a hidden 「未声明」 template."""
    visible = sorted({str(row.get("text") or "") for row in rows if row.get("visible")})
    declared: set[tuple[str, str]] = set()
    undeclared = False
    for text in visible:
        rest = text[len("原创"):].strip()
        match = _DECLARED.match(rest)
        if match:
            declared.add((match["type"], match["author"].strip()))
        elif "未声明" in rest:
            undeclared = True
    if len(declared) == 1 and not undeclared:
        kind, author = next(iter(declared))
        status = "declared"
    else:
        kind = author = None
        status = "ambiguous" if declared else "undeclared" if undeclared else "not_visible"
    return {"status": status, "type": kind, "author": author, "visibleRows": visible}


def editor_state(raw: dict[str, Any], app_msg_id: str) -> dict[str, Any]:
    if not raw.get("loggedIn"):
        raise EnrichmentError(
            "公众号后台未登录：在 ego-browser 里对同一 task space 调用 task.handOff()，"
            "请用户扫码登录，再用 takeOverTaskSpace 接回后重试。"
        )
    if not raw.get("ready"):
        raise EnrichmentError(
            f"编辑页未就绪（停在 {raw.get('path')}）：未出现新版 ProseMirror 编辑器、原创设置行或页面数据。"
            "页面回到登录页时请重新扫码；结构已变化时停止，不要改用旧版私有接口。"
        )
    location = raw.get("location") or {}
    if location.get("t") != "media/appmsg_edit" or str(location.get("appmsgid")) != str(app_msg_id):
        raise EnrichmentError("读到的页面不是目标草稿的编辑页，已停止。")
    if raw.get("editor") != "prosemirror":
        raise EnrichmentError(f"编辑器结构与 2026-10 新版不符（{raw.get('editor')}），已停止。")
    data = raw.get("pageData") or {}
    copyright_type = page_value(data.get("copyright_type"), "copyright_type")
    if isinstance(copyright_type, str) and copyright_type.isdigit():
        copyright_type = int(copyright_type)
    if not isinstance(copyright_type, int):
        raise EnrichmentError("页面数据里没有 copyright_type，无法观测原创状态，已停止。")
    text = re.sub(r"\s+", "", str(raw.get("bodyText") or ""))
    images = [asset_identity(src) for src in raw.get("bodyImages") or []]
    cover = {key: asset_identity(page_value(data.get(key), key)) for key in COVER_KEYS}
    return {
        "schemaVersion": 1,
        "source": {"adapter": "wechat-mp-editor-prosemirror", "appMsgId": str(app_msg_id)},
        "metadata": {"title": raw.get("title"), "author": raw.get("author"), "digest": raw.get("digest")},
        "original": {
            "copyrightType": copyright_type,
            **original_status(raw.get("originalRows") or []),
            # The 2026-10 dialog has no 文章类别; declaring adds an empty original_article_type.
            "category": page_value(data.get("original_article_type"), "original_article_type") or None,
        },
        "body": {
            "textSha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "textLength": len(text),
            "imageCount": len(images),
            "images": images,
        },
        "cover": {"present": bool(cover["cdn_url"] or cover["cdn_235_1_url"] or cover["cdn_1_1_url"]), **cover},
    }


def read_editor_state(task_space: str, app_msg_id: str) -> dict[str, Any]:
    return editor_state(run_ego_round(build_round(task_space, app_msg_id)), app_msg_id)


def changed_paths(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    old, new = flatten(before), flatten(after)
    return sorted(path for path in set(old) | set(new) if old.get(path, MISSING) != new.get(path, MISSING))


def verify_states(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    expect_original: bool,
    author: str | None = None,
    category: str | None = None,
    allow: list[str] | None = None,
    expect: list[tuple[str, Any]] | None = None,
) -> tuple[list[str], list[str]]:
    patterns = [*(allow or []), *(["original.*"] if expect_original else [])]
    errors = verify(before, after, patterns, list(expect or []))
    warnings: list[str] = []
    if not after["cover"]["present"]:
        errors.append("编辑页页面数据里没有封面 cdn_url，封面缺失或页面结构已变化。")
    if expect_original:
        original = after["original"]
        wanted_author = author or before["metadata"].get("author")
        if original["copyrightType"] != 1:
            errors.append(f"页面数据 copyright_type={original['copyrightType']}，原创声明没有保存。")
        if original["status"] != "declared":
            errors.append(
                f"可见的原创行没有显示「文字原创 · 作者: …」（{original['status']}）；"
                "页面里写着「未声明」的隐藏模板不计入。"
            )
        elif wanted_author and original["author"] != wanted_author:
            errors.append(f"原创作者为「{original['author']}」，预期「{wanted_author}」。")
        if category:
            if not original["category"]:
                warnings.append(f"当前编辑器没有「文章类别」，--original-category {category} 无从写入，已忽略。")
            elif original["category"] != category:
                errors.append(f"文章类别为「{original['category']}」，预期「{category}」。")
    elif not changed_paths(before, after):
        errors.append("重载后没有观察到任何持久化变化，保存可能没有成功。")
    return errors, warnings


def build_receipt(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    errors: list[str],
    warnings: list[str],
    expect_original: bool,
    rights_confirmed: bool,
    author: str | None,
    category: str | None,
    before_path: Path,
    after_path: Path,
) -> dict[str, Any]:
    verified = not errors
    if expect_original:
        state = "draft_ready" if verified else "draft_enriching"
    else:
        state = "draft_saved" if verified else "draft_editing"
    original = after["original"]
    changes = changed_paths(before, after)
    return {
        "schemaVersion": 1,
        "platform": "wechat_official_account",
        "action": "editor_enrichment" if expect_original else "edit_draft",
        "state": state,
        "verificationPending": not verified,
        "editorFields": {
            "originalRequested": expect_original,
            "originalType": original.get("type"),
            "copyrightTypeObserved": original.get("copyrightType"),
            "originalVerified": expect_original and verified,
            "authorRequested": author or before["metadata"].get("author"),
            "authorObserved": original.get("author"),
            "originalCategoryRequested": category,
            "originalCategoryObserved": original.get("category"),
            "rightsConfirmed": rights_confirmed,
            "saved": bool(changes),
            "reloaded": True,
            "editorFieldsVerified": verified,
        },
        "cover": {
            "observedVia": "editor_page_data",
            "present": after["cover"]["present"],
            "unchanged": all(before["cover"].get(key) == after["cover"].get(key) for key in COVER_KEYS),
        },
        "changedPaths": changes,
        "errors": errors,
        "warnings": warnings,
        "technicalDetail": {
            "transport": "wechat-web-editor-ui",
            "browser": "ego-browser",
            "appMsgId": after["source"]["appMsgId"],
            "beforeSnapshot": str(before_path),
            "afterSnapshot": str(after_path),
            "sessionSecretsPersisted": False,
        },
        "checkedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read and verify a WeChat draft in the logged-in web editor through ego-browser."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot = commands.add_parser("snapshot", help="Read the persisted editor state before a UI write.")
    check = commands.add_parser("verify", help="Reopen the draft after the UI save and verify the result.")
    for command in (snapshot, check):
        command.add_argument("--task-space", required=True, help="ego-browser task space id or name holding the login.")
        command.add_argument("--appmsg-id", required=True)
    snapshot.add_argument("--output", type=Path, required=True)
    check.add_argument("--before", type=Path, required=True, help="Snapshot taken before the UI write.")
    check.add_argument("--receipt", type=Path, required=True)
    check.add_argument("--expect-original", action="store_true")
    check.add_argument("--confirm-original-rights", action="store_true")
    check.add_argument("--author", help="Expected 原创作者; defaults to the draft author in the snapshot.")
    check.add_argument("--original-category", help="Legacy; the 2026-10 editor has no 文章类别 field.")
    check.add_argument("--allow", action="append", default=[], help="Planned change, e.g. 'body.images.1'.")
    check.add_argument("--expect", action="append", type=parse_expected, default=[], help="PATH=JSON_VALUE")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "snapshot":
        state = read_editor_state(args.task_space, args.appmsg_id)
        _write_json(args.output.expanduser().resolve(), state)
        print(json.dumps({"state": "draft_read", "snapshot": str(args.output), "original": state["original"],
                          "cover": state["cover"], "body": state["body"]}, ensure_ascii=False, indent=2))
        return 0
    if args.expect_original and not args.confirm_original_rights:
        raise EnrichmentError("核验原创声明前必须显式传入 --confirm-original-rights：原创权利只能由用户确认。")
    before_path = args.before.expanduser().resolve()
    before = json.loads(before_path.read_text(encoding="utf-8"))
    if before.get("source", {}).get("appMsgId") != str(args.appmsg_id):
        raise EnrichmentError("--before 快照不属于这篇草稿；先对同一 appmsgid 运行 snapshot。")
    after = read_editor_state(args.task_space, args.appmsg_id)
    receipt_path = args.receipt.expanduser().resolve()
    after_path = receipt_path.with_suffix(".after.json")
    _write_json(after_path, after)
    errors, warnings = verify_states(
        before, after, expect_original=args.expect_original, author=args.author,
        category=args.original_category, allow=args.allow, expect=args.expect,
    )
    receipt = build_receipt(
        before, after, errors=errors, warnings=warnings, expect_original=args.expect_original,
        rights_confirmed=args.confirm_original_rights, author=args.author,
        category=args.original_category, before_path=before_path, after_path=after_path,
    )
    _write_json(receipt_path, receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    if errors:
        raise EnrichmentError(f"重载回读未通过，草稿仍为 {receipt['state']}：" + "；".join(errors))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except EnrichmentError as error:
        print(json.dumps({"status": "failed", "message": str(error)}, ensure_ascii=False))
        raise SystemExit(1)
