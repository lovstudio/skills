#!/usr/bin/env python3
"""Rewrite a published film's motivational-timeline/v1 as documentary-timeline/v1.

Used once for the re-check case in this folder. It changes no timing: it renames
the archetype, labels each shot by what is on screen, and adds the annotations
the documentary check reads (premise, topic gate, iconic moments, sensitive
flags). Those annotations are passed in from a JSON file so the judgement calls
are visible and separate from the mechanical rewrite.

Without --redact the wording is copied as it is. With --redact every free-text
field is replaced by a placeholder of the same length, so the file can be shared
without the film's script, sources or notes in it. The copy bundled in this
folder was written with --redact.

Usage
  adapt_timeline.py source-timeline.json annotations.json --out timeline.json
  adapt_timeline.py source-timeline.json annotations.json --redact --out timeline.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

# The same character classes check_timeline.py counts.
CJK_RE = re.compile(r"[一-鿿]")
DIGIT_RE = re.compile(r"[0-9０-９]")

# Free-text fields, by list. Ids, timings, kinds, roles and statuses are not text.
REDACTED_FIELDS = {
    "beats": ("note",),
    "voice": ("text", "subtitle", "tts"),
    "music": ("note",),
    "titles": ("text",),
    "sources": ("origin",),
    "claims": ("text", "source"),
}


def mask(text: str) -> str:
    """Chinese characters become 某, digits 0, other letters x; spaces and punctuation stay.

    A masked string has as many Chinese characters and digits as the original and
    is in the same language as far as the check can tell, so narration pace,
    caption length and subtitle checks read the same before and after.
    """
    out = []
    for ch in text:
        if CJK_RE.match(ch):
            out.append("某")
        elif DIGIT_RE.match(ch):
            out.append("0")
        elif ch.isalnum():
            out.append("x")
        else:
            out.append(ch)
    return "".join(out)


def redact(timeline: dict) -> None:
    """Mask every free-text field in place. The film's title stays: it is public."""
    timeline["premise"] = mask(str(timeline.get("premise", "")))
    timeline["topic_gate"] = {
        key: mask(value) if isinstance(value, str) else value
        for key, value in (timeline.get("topic_gate") or {}).items()
    }
    for group, fields in REDACTED_FIELDS.items():
        for item in timeline.get(group, []):
            for field in fields:
                if isinstance(item.get(field), str):
                    item[field] = mask(item[field])


def main() -> int:
    parser = argparse.ArgumentParser(description="Adapt motivational-timeline/v1 to documentary-timeline/v1.")
    parser.add_argument("source", help="motivational-timeline/v1 JSON")
    parser.add_argument("annotations", help="JSON with premise, topic_gate, iconic, shot_kinds, sensitive")
    parser.add_argument("--redact", action="store_true",
                        help="replace every free-text field with a same-length placeholder")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    src = json.loads(Path(args.source).read_text(encoding="utf-8"))
    notes = json.loads(Path(args.annotations).read_text(encoding="utf-8"))
    if src.get("schema") != "motivational-timeline/v1":
        print("error: source is not motivational-timeline/v1", file=sys.stderr)
        return 2

    out = {
        "schema": "documentary-timeline/v1",
        "title": src.get("title"),
        "archetype": {"single-arc": "portrait", "chorus": "chronicle"}[src["archetype"]],
        "voice_mode": notes.get("voice_mode", "narration-led"),
        "status": src.get("status", "draft"),
        "duration_s": src["duration_s"],
        "premise": notes.get("premise", ""),
        "topic_gate": notes.get("topic_gate", {}),
        "beats": src.get("beats", []),
        "voice": [],
        "music": src.get("music", []),
        "shots": [],
        "titles": src.get("titles", []),
        "sources": src.get("sources", []),
        "claims": src.get("claims", []),
        "sensitive": {**(src.get("sensitive") or {}), **notes.get("sensitive", {})},
    }
    if "title_position" in notes:
        out["title_position"] = notes["title_position"]
    iconic = set(notes.get("iconic", []))
    for item in src.get("voice", []):
        item = dict(item)
        if item.get("kind") == "narration":
            item.pop("source", None)  # narration needs no footage source in this format
        if item.get("id") in iconic:
            item["iconic"] = True
        out["voice"].append(item)
    kinds = notes.get("shot_kinds", {})
    for shot in src.get("shots", []):
        shot = dict(shot)
        if shot.get("source") in kinds:
            shot["kind"] = kinds[shot["source"]]
        out["shots"].append(shot)
    if args.redact:
        redact(out)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"beats={len(out['beats'])} voice={len(out['voice'])} shots={len(out['shots'])} "
          f"redacted={'yes' if args.redact else 'no'} out={args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
