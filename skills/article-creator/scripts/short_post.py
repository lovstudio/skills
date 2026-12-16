#!/usr/bin/env python3
"""Prepare or check a local plain-text photo post. Never writes to a platform."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from PIL import Image

from validate_article_package import (
    WECHAT_ACCOUNT_ID, duplicate_sentences, sha256, writing_review_errors,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/human-writing/scripts"))
from discourse_gate import scan, validate_review  # noqa: E402

FORMATTING = re.compile(
    r"(?m)^\s*(?:#{1,6}\s|:::?|\x60{3}|~~~|>\s|[-*+]\s|---\s*$)|"
    r"!?\[[^\]\n]*\]\s*(?:\(|\[)|<[/!]?[a-zA-Z][^>]*>|<!--|\*\*.+?\*\*|"
    r"__.+?__|==.+?==|\x60[^\n]+?\x60"
)
PRIVATE = re.compile(r"(?:file://|(?:^|\s)~[/\\]|/(?:Users|home|private|var|tmp)/|[a-z]:\\)", re.I)
SCHEMA = "lovstudio/short-post/v1"
EXT = {"JPEG": ".jpg", "PNG": ".png"}


def require(test, message):
    if not test:
        raise ValueError(message)


def check_copy(title, body, limit):
    require(type(limit) is int and limit > 0, "max-chars must be a positive integer")
    require(isinstance(title, str) and len(title.splitlines()) <= 1 and title == title.strip(),
            "provide one title line or omit it")
    require(body.strip() and len(body.strip()) <= limit, f"empty body or more than {limit} characters")
    require(body.strip().splitlines()[0].strip() != title, "remove repeated title from the body")
    require(not duplicate_sentences(body), "repeated sentences")
    for field in (body, title):
        require(not FORMATTING.search(field), "plain text only, attach pictures separately")
        require(not (PRIVATE.search(field) or WECHAT_ACCOUNT_ID.search(field) or "\x00" in field),
                "private identifier, local path or invalid text")


def picture(path, number, source, alt):
    require(isinstance(source, str) and source.strip() and isinstance(alt, str) and alt.strip(),
            "each picture needs a source and description")
    require(not PRIVATE.search(source + " " + alt) and not WECHAT_ACCOUNT_ID.search(source + " " + alt),
            "private attachment metadata")
    with Image.open(path) as im:
        require(im.format in EXT and not getattr(im, "is_animated", False), "use a static JPEG or PNG")
        require(not im.getexif().get(34853), "remove location metadata before packaging")
        im.load()
        return {"file": f"images/{number:02d}{EXT[im.format]}", "width": im.width, "height": im.height,
                "sha256": sha256(path), "source": source, "alt": alt}


def inspect(folder, title, limit, channels, specs):
    require(isinstance(channels, list) and channels and all(
        isinstance(c, str) and re.fullmatch(r"[a-z][a-z0-9_-]*", c) for c in channels),
        "invalid target channel")
    text = folder / "body.txt"
    data = text.read_bytes()
    body = data.decode("utf-8-sig").strip()
    check_copy(title, body, limit)
    receipt = json.loads((folder / "writing-review.json").read_text(encoding="utf-8"))
    errors = writing_review_errors(data, receipt)
    require(not errors, ", ".join(errors))
    fresh = scan(data)
    require(fresh["units"] == receipt["units"] and not validate_review(fresh, receipt["review"]),
            "incomplete paragraph review")
    require(isinstance(specs, list) and specs, "missing attachments")
    if "wechat" in channels:
        require(len(specs) <= 20 and len(body) <= 1000, "exceeds WeChat photo post limits")
    images = []
    for i, spec in enumerate(specs, 1):
        require(isinstance(spec, dict) and spec.get("file") in
                [f"images/{i:02d}{suffix}" for suffix in EXT.values()], "wrong attachment path or order")
        path = folder / spec["file"]
        images.append(picture(path, i, spec.get("source"), spec.get("alt")))
    require(len({x["sha256"] for x in images}) == len(images), "duplicate attachment")
    require({str(p.relative_to(folder)) for p in (folder / "images").iterdir()} ==
            {x["file"] for x in images}, "unexpected attachment or file format")
    return {"schema": SCHEMA, "status": "prepared", "remote_write": False, "title": title,
            "channels": channels, "max_chars": limit, "characters": len(body),
            "body": "body.txt", "sha256": sha256(text), "attachments": images}


def verify(folder):
    for path in ("post.json", "writing-review.json", "body.txt", "images"):
        require(not (folder / path).is_symlink(), "linked package entry")
    require(not any(p.is_symlink() for p in (folder / "images").iterdir()), "linked image")
    manifest = json.loads((folder / "post.json").read_text(encoding="utf-8"))
    require(isinstance(manifest, dict), "invalid post.json")
    result = inspect(folder, manifest.get("title"), manifest.get("max_chars"),
                     manifest.get("channels"), manifest.get("attachments"))
    require(result == manifest, "post.json differs from the verified content")
    return result


def build(args):
    destination = args.output
    require(not destination.exists(), "choose a new output directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp) / "post"
        (folder / "images").mkdir(parents=True)
        shutil.copyfile(args.text, folder / "body.txt")
        shutil.copyfile(args.review, folder / "writing-review.json")
        specs = []
        for i, (file, source, alt) in enumerate(args.image, 1):
            item = picture(Path(file), i, source, alt)
            shutil.copyfile(file, folder / item["file"])
            specs.append(item)
        manifest = inspect(folder, args.title, args.max_chars, args.channel or ["wechat", "xiaohongshu"], specs)
        (folder / "post.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
        verify(folder)
        folder.rename(destination)
    return manifest


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    new = actions.add_parser("build")
    new.add_argument("--text", type=Path, required=True)
    new.add_argument("--review", type=Path, required=True)
    new.add_argument("--title", default="")
    new.add_argument("--max-chars", type=int, default=500)
    new.add_argument("--channel", action="append", help="repeat per target, default wechat and xiaohongshu")
    new.add_argument("--image", nargs=3, action="append", required=True, metavar=("FILE", "SOURCE", "ALT"))
    new.add_argument("--output", type=Path, required=True)
    actions.add_parser("verify").add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        result = build(args) if args.action == "build" else verify(args.folder)
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
