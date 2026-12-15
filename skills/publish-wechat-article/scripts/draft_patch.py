#!/usr/bin/env python3
"""Prepare exact paragraph edits and check saved drafts, without rewriting WeChat HTML."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bs4 import BeautifulSoup
from reuse_editor import CHANNEL_KEYS, build_plan, compact, fingerprint

NATIVE = "mp-common-mpaudio,mp-common-videosnap,iframe,mpvoice,video,audio"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tree(record):
    fields = record["article_fields"]
    html = fields["content"]
    require(record.get("media_id") and type(record.get("index")) is int and record["index"] >= 0
            and record.get("article_sha256") and isinstance(html, str) and html, "草稿快照不完整。")
    require(all(k not in record or record[k] == v for k, v in fields.items()), "快照内外字段冲突。")
    return BeautifulSoup(html, "html.parser")


def players(soup):
    found = []
    paragraphs = []
    previous = ""
    for tag in soup.select("p,h1,h2,h3,h4,h5,h6,img," + NATIVE):
        if tag.find_parent(["mp-common-videosnap", "mp-common-mpaudio", "iframe"]):
            continue
        if tag.name == "p":
            text = compact(tag.get_text())
            if text:
                previous = text
                paragraphs.append(text)
            continue
        if tag.name == "img" or tag.name.startswith("h"):
            previous = ""
            continue
        if tag.name == "mp-common-videosnap":
            kind, key = "channels", [tag.get(k) for k in CHANNEL_KEYS]
            require(all(key), "视频号身份不完整。")
        elif tag.name == "mp-common-mpaudio":
            kind, key = "audio", tag.get("voice_encode_fileid")
        elif tag.name == "iframe" and "video_iframe" in tag.get("class", []):
            kind, key = "video", tag.get("data-mpvid")
        else:
            raise ValueError("遇到无法核验的播放器。")
        require(key and previous, "播放器缺少身份或前置段落。")
        found.append((kind, fingerprint(key), previous))
    require(all(paragraphs.count(p[2]) == 1 for p in found), "播放器段落不唯一。")
    return found


def verify_delivery(snapshot, folder):
    plan = build_plan(folder)
    soup = tree(snapshot)
    require(snapshot["article_fields"].get("title") == plan["title"], "目标标题有变化。")
    expected = [(p["type"], p["mediaHash"], p["paragraph"]) for p in plan["players"]]
    require(players(soup) == expected, "远端播放器数量、身份、顺序或段落与绑定不一致。")
    return {"nativePlayersVerified": True, "players": len(expected)}


def protect_update(before, html):
    """Reject unsafe bulk transports before even uploading an image."""
    fields = before.get("article_fields", {})
    old = fields.get("content")
    require(isinstance(old, str) and old and before.get("content", old) == old, "草稿正文缺失或快照冲突。")
    for body in (old, html):
        if BeautifulSoup(body, "html.parser").select_one(NATIVE):
            raise ValueError("含原生媒体，请在原草稿编辑器局改并重载核验，禁止整篇覆盖。")
    if fields.get("copyright_type") or before.get("copyright_type"):
        raise ValueError("原稿含原创声明，请使用原草稿编辑器。")


def mask_ranges(soup, changes, side):
    # Work only on comparison copies. Each old/new range is a unique sequence
    # of adjacent paragraphs. No links, placeholders, images or tables inside.
    groups = []
    paragraphs = soup.find_all("p")
    texts = [p.get_text() for p in paragraphs]
    cursor = 0
    for i, change in enumerate(changes):
        values = change[side]
        require(isinstance(values, list) and values and all(isinstance(t, str) and t.strip() for t in values),
                "改动必须给出非空段落列表。")
        hits = [j for j in range(len(texts)) if texts[j:j+len(values)] == values]
        require(len(hits) == 1 and hits[0] >= cursor, "局改段落不存在、不唯一、重叠或顺序已变。")
        start = hits[0]
        cursor = start + len(values)
        group = paragraphs[start:cursor]
        for n, p in enumerate(group):
            require(not p.find_parent(["table", "a", "mp-common-videosnap"])
                    and not p.select_one("a,img,table,script,style,object,embed,svg," + NATIVE)
                    and not any(k.lower().startswith("on") for t in [p, *p.find_all(True)] for k in t.attrs),
                    "局改仅支持普通文本段落。")
            if n:
                require(group[n-1].find_next_sibling() is p, "局改范围跨过了其他区块。")
        groups.append(start + 1)
        for p in group[1:]:
            p.decompose()
        marker = soup.new_tag("verified-edit")
        marker["n"] = str(i)
        group[0].replace_with(marker)
    return groups


def normalized(soup):
    for tag in soup.select("mp-common-videosnap"):
        tag.attrs.pop("data-url", None)  # ephemeral CDN signature
    return fingerprint(str(soup))


def check(before, edits, after=None):
    source = tree(before)
    require(edits.get("article_sha256") == before["article_sha256"], "基线已变，请重新读取原稿。")
    changes = edits["changes"]
    require(isinstance(changes, list) and changes, "没有待核对的局改。")
    for item in changes:
        require(isinstance(item, dict) and set(item) == {"old", "new"} and item["old"] != item["new"],
                "请只列出实际变化的 old/new 段落。")
    original = players(source)
    result = {"state": "prepared", "verificationPending": True,
              "players": len(original), "images": len(source.select("img")), "tables": len(source.select("table")),
              "baseline": before["article_sha256"], "editsSha256": fingerprint(changes),
              "paragraphStarts": mask_ranges(source, changes, "old")}
    require(players(source) == original, "改动涉及播放器定位段落，请先修订并复核绑定。")
    if after is None:
        return result
    actual = tree(after)
    for key in ("media_id", "index", "copyright_type", "app_id", "title", "author", "digest",
                "content_source_url", "thumb_media_id", "cover_info", "need_open_comment", "only_fans_can_comment"):
        require(before.get(key) == after.get(key), "目标草稿或非目标字段有变化。")
    def metadata(record):
        return {k: v for k, v in record["article_fields"].items() if k != "content"}
    require(metadata(before) == metadata(after), "回读的非目标字段变化。")
    require(players(actual) == original, "播放器身份、位置或顺序变化。")
    mask_ranges(actual, changes, "new")
    require(normalized(source) == normalized(actual), "授权段落以外的正文、版式或素材发生变化。")
    require(before["article_sha256"] != after["article_sha256"], "回读散列未更新。")
    result.update(state="draft_saved", verificationPending=False, afterArticleSha256=after["article_sha256"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--edits", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--media-package", type=Path)
    args = parser.parse_args()
    try:
        if args.before or args.edits:
            require(args.edits and args.before, "请同时提供 --before 和 --edits。")
            result = check(read(args.before), read(args.edits), read(args.after) if args.after else None)
        else:
            require(args.media_package and args.after, "请提供 --after 和 --media-package。")
            result = {"state": "media_verified", "verificationPending": True}
        if args.media_package:
            result.update(verify_delivery(read(args.after or args.before), args.media_package))
    except (KeyError, OSError, IndexError, AttributeError, TypeError, ValueError) as exc:
        reason = str(exc) if type(exc) is ValueError else "输入或绑定无效，请核对原草稿与媒体包。"
        parser.exit(2, reason + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
