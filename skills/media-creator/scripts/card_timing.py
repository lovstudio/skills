#!/usr/bin/env python3
"""Check overlay card timing against the rules in references/overlay-cards.md.

Input: --cards JSON array of {id, kind: context|tag|product, start, end, text, trigger_end?, extra_hold?, over_speech?, reason?},
times in seconds on the finished film; --srt the film's subtitles (optional, used to find cards that cover dialogue).
Exit code 1 when any card fails. Timing only: it says nothing about how the card looks or sounds.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CHARS_PER_S = 8.0
READ_PAD = 0.4
READ_SLACK = 0.8
LATE_AFTER_TRIGGER = 0.35
EARLY_TOLERANCE = 0.05
TAG_MAX = 3.0
TAG_EARLY = 0.1
TAG_LATE = 0.6
PRODUCT_DELAY = (0.15, 0.6)
PRODUCT_MAX = 5.5


def parse_srt(text: str) -> list[dict]:
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.strip().splitlines()
        stamp = next((l for l in lines if "-->" in l), None)
        if not stamp:
            continue
        a, b = [p.strip().replace(",", ".") for p in stamp.split("-->")]
        to_s = lambda t: sum(float(x) * m for x, m in zip(t.split(":"), (3600, 60, 1)))
        body = lines[lines.index(stamp) + 1:]
        cues.append({"start": to_s(a), "end": to_s(b), "text": " ".join(body)})
    return cues


def visible_chars(text: str) -> int:
    return len(re.sub(r"[\s，。、！？,.!?：:；;“”\"'·…—-]", "", text))


def check_card(card: dict, cues: list[dict]) -> list[str]:
    errs = []
    start, end = float(card["start"]), float(card["end"])
    kind = card.get("kind", "context")
    dur = end - start
    trig = card.get("trigger_end")
    if dur <= 0:
        return [f"end {end} is not after start {start}"]
    if kind == "context":
        if trig is None:
            errs.append("no trigger_end: a context card has to be timed from the line it explains")
        else:
            if start < trig - EARLY_TOLERANCE:
                errs.append(f"enters {trig - start:.2f}s before its trigger ends")
            if start > trig + LATE_AFTER_TRIGGER:
                errs.append(f"enters {start - trig:.2f}s after its trigger (limit {LATE_AFTER_TRIGGER}s)")
        need = visible_chars(card.get("text", "")) / CHARS_PER_S + READ_PAD
        extra = float(card.get("extra_hold", 0))
        if dur < need:
            errs.append(f"on screen {dur:.2f}s, needs at least {need:.2f}s to read")
        if dur > need + READ_SLACK + extra:
            errs.append(f"on screen {dur:.2f}s, limit {need + READ_SLACK + extra:.2f}s")
        if not card.get("over_speech"):
            for c in cues:
                ov = min(end, c["end"]) - max(start, c["start"])
                if ov > 0.05:
                    errs.append(f"covers dialogue for {ov:.2f}s: {c['text'][:24]}")
    elif kind == "tag":
        if dur > TAG_MAX:
            errs.append(f"name tag stays {dur:.2f}s, limit {TAG_MAX}s")
        if trig is not None:
            if start < trig - TAG_EARLY:
                errs.append(f"name tag enters {trig - start:.2f}s before the name is said")
            if start > trig + TAG_LATE:
                errs.append(f"name tag enters {start - trig:.2f}s after the name is said")
    elif kind == "product":
        if dur > PRODUCT_MAX:
            errs.append(f"product card stays {dur:.2f}s, limit {PRODUCT_MAX}s")
        if trig is not None and not PRODUCT_DELAY[0] <= start - trig <= PRODUCT_DELAY[1]:
            errs.append(f"product card enters {start - trig:+.2f}s from the product name")
    else:
        errs.append(f"unknown kind {kind}")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cards", required=True)
    ap.add_argument("--srt")
    ap.add_argument("--json", help="write the report here")
    a = ap.parse_args()
    cards = json.loads(Path(a.cards).read_text(encoding="utf-8"))
    cues = parse_srt(Path(a.srt).read_text(encoding="utf-8")) if a.srt else []
    rows = [{"id": c.get("id"), "kind": c.get("kind", "context"), "start": c["start"], "end": c["end"], "errors": check_card(c, cues)} for c in cards]
    fails = [r for r in rows if r["errors"]]
    report = {"cards": rows, "fails": len(fails)}
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in fails:
        print(f"FAIL {r['id']} ({r['kind']} {r['start']:.2f}-{r['end']:.2f}): " + "; ".join(r["errors"]))
    print(f"{'FAIL' if fails else 'PASS'} {len(rows)} cards, {len(fails)} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
