"""Reader-facing Markdown helpers shared by manuscript comparison and package checks."""
from __future__ import annotations

import re

NON_READER = re.compile(r"<!--.*?(?:-->|\Z)|<(style|script)\b[^>]*>.*?</\1\s*>", re.I | re.S)
MEDIA_LINE = re.compile(r"!\[[^\]\n]*\]\([^)\n]*\)")
LINK = re.compile(r"\[([^\]\n]*)\]\([^)\n]*\)")
EMBED_LINE = re.compile(r"::(?!:)[A-Za-z]")
MEDIA_TAG = re.compile(r"<(img|video|audio|mp-common-videosnap|mpvoice)\b", re.I)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)", re.M | re.S)


def without_targets(text: str) -> str:
    """Keep the link label but not the destination or image description."""
    return LINK.sub(r"\1", MEDIA_LINE.sub("", text))


def visible_text(line: str) -> str:
    """Return the reader-visible characters of one Markdown line."""
    text = without_targets(line)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"^(?:#{1,6}|>|[-+*]|\d+\.)\s+", "", text)
    return re.sub(r"[\s*_`~]", "", text)


def media_kind(line: str) -> str | None:
    if MEDIA_LINE.fullmatch(line):
        return "image"
    tag = MEDIA_TAG.match(line)
    if tag:
        name = tag[1].lower()
        return {"img": "image", "mp-common-videosnap": "video", "mpvoice": "audio"}.get(name, name)
    if EMBED_LINE.match(line):
        name = re.match(r"::([\w-]+)", line)[1].lower()
        if name in {"wechat-channels", "wechat-video", "video"}:
            return "video"
        return "audio" if name in {"audio", "wechat-audio"} else "embed"
    return None


def reading_view(paragraphs: list[str]) -> dict:
    """Index standalone media, without inferring what any image or recording proves."""
    # Mask across blank lines without changing paragraph offsets used by compare().
    source = "\n\n".join(paragraphs)
    for pattern in (NON_READER, FENCE):
        source = pattern.sub(lambda m: " " * len(m[0]), source)
    media = []
    previous = None
    offset = pending = count = chars = 0
    for number, raw in enumerate(paragraphs, 1):
        block = source[offset:offset + len(raw)]
        offset += len(raw) + 2
        has_prose = False
        for line in block.splitlines():
            line = line.strip()
            if not line or line.startswith((":::", "|")) or re.match(r"^#{1,6}\s", line):
                continue
            kind = media_kind(line)
            if kind:
                media.append({"paragraph": number, "kind": kind, "previous": previous, "next": None})
                continue
            if re.fullmatch(r"[-*_]{3,}", line):
                continue
            text = visible_text(line)
            if not text or re.fullmatch(r"https?://\S+", text):
                continue
            for item in media[pending:]:
                item["next"] = number
            pending = len(media)
            previous = number
            has_prose = True
            chars += len(text)
        if has_prose:
            count += 1
    return {"prose_nonspace": chars, "prose_paragraphs": count, "media": media}
