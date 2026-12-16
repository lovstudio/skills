#!/usr/bin/env python3
"""Card timing gate: turn a timeline and its EDL into the table lov-video-studio's card_timing.py checks, then run it.

  "$PY" scripts/card_gate.py [NAME] [--edl FILE] [--version v0.1] [--project project.json]

NAME defaults to main. The EDL defaults to <paths.project>/edl-main.json (or edl-<version>-main.json when a project keeps one per
version) for main, and <paths.clips>/<NAME>.edl.json for a clip. Writes <paths.qc>/cards-<tag>.json and card-timing-<tag>.json, and
exits with card_timing.py's code (1 when any card fails).

Trigger points come from the word-level transcript and live in the EDL, because a card's timing is an editorial fact about
that cut. build_cut.py copies only known fields into the timeline, so these never reach it:

  cards[].trigger        {"segment": id, "src": source second the card follows, "extra_hold"?: s, "over_speech"?: true, "reason"?: "why"}
  segments[].tag.trigger_src   source second in that segment where the name is said

Use the end of the line a card explains, or the moment a laugh lands when the card sits on the laugh (over_speech, with a reason).
A beat card without a trigger cannot be timed, so it is reported and skipped. A name tag without trigger_src is a shot where nobody
says the name: only its hold time is checked.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from project_config import add_project_arg, load_project, run_with_report, write_text

TRIGGER_FIELDS = ("extra_hold", "over_speech", "reason")
SNAP_SLACK_S = 0.2  # build_cut.py may move a segment's edges by up to 150 ms, so a trigger right at an edge is still valid


def read_json(path, what: str) -> dict:
    if not path.is_file():
        raise SystemExit(f"{what} not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def edl_file(project, name: str, version: str):
    if name != "main":
        return project.path("clips") / f"{name}.edl.json"
    plain = project.path("project") / "edl-main.json"
    versioned = project.path("project") / f"edl-{version}-main.json"
    return plain if plain.is_file() or not versioned.is_file() else versioned


def card_text(card: dict) -> str:
    if card.get("beats"):
        return "".join(p["text"] for b in card["beats"] for p in b["parts"])
    return "".join(card.get("lines", []))


def build_cards(tl: dict, edl: dict, voice: dict | None = None) -> list:
    """The card table for card_timing.py. Timeline cards and tags are built from the EDL in order, so any mismatch means a stale timeline.
    voice is voice-<tag>.json from build_cut.py: it holds where each line really starts after snapping and frame alignment."""
    fps = tl["fps"]
    shots = {s["id"]: s for s in tl["shots"]}
    segments = {s["id"]: s for s in edl["segments"]}
    lines = {x["id"]: x for x in (voice or {}).get("lines", [])}

    def film_t(segment: str, src: float) -> float:
        seg = segments.get(segment)
        if segment not in shots or seg is None or "source_start" not in seg:
            raise SystemExit(f"trigger points at '{segment}': it must be a video segment in both the EDL and the timeline")
        if not seg["source_start"] - SNAP_SLACK_S <= src <= seg["source_end"] + SNAP_SLACK_S:
            print(f"WARN trigger {src:.2f} is outside segment {segment} [{seg['source_start']:.2f}, {seg['source_end']:.2f}]")
        line = lines.get(segment)
        if line:
            return line["at"] + (src - line["source_spans"][0][0])
        # A segment without sound has no line: its EDL start is off by at most a snap, and nothing is said over it for a card to clash with.
        return shots[segment]["from"] / fps + (src - seg["source_start"])

    edl_cards = edl.get("cards", [])
    if [c["kind"] for c in tl["cards"]] != [c["kind"] for c in edl_cards]:
        raise SystemExit("timeline cards do not match the EDL: rebuild the timeline first")
    tagged = [s for s in edl["segments"] if s.get("tag")]
    if [g["name"] for g in tl["tags"]] != [s["tag"]["name"] for s in tagged]:
        raise SystemExit("timeline name tags do not match the EDL: rebuild the timeline first")

    cards = []
    for c, spec in zip(tl["cards"], edl_cards):
        t0 = c["from"] / fps
        trigger = spec.get("trigger")
        if not trigger:
            label = "WARN beat card has no trigger, timing not checked:" if c["kind"] == "beat" else "SKIP fixed-format card, not timed from a line:"
            print(f"{label} {c['kind']} at {t0:.2f}s")
            continue
        if "segment" not in trigger or "src" not in trigger:
            raise SystemExit(f"{c['kind']} card at {t0:.2f}s: trigger needs segment and src")
        unknown = set(trigger) - {"segment", "src", *TRIGGER_FIELDS}
        if unknown:  # a misspelt over_speech would turn into a timing failure that points at the wrong thing
            print(f"WARN {c['kind']} card at {t0:.2f}s: unknown trigger fields {sorted(unknown)}")
        item = {"id": f"{c['kind']}@{t0:.2f}", "kind": "context", "start": t0, "end": (c["from"] + c["dur"]) / fps, "text": card_text(c),
                "trigger_end": film_t(trigger["segment"], trigger["src"])}
        item.update({k: trigger[k] for k in TRIGGER_FIELDS if k in trigger})
        cards.append(item)
    for g, s in zip(tl["tags"], tagged):
        item = {"id": f"tag:{g['name']}", "kind": "tag", "start": g["from"] / fps, "end": g["to"] / fps}
        if s["tag"].get("trigger_src") is not None:
            item["trigger_end"] = film_t(s["id"], s["tag"]["trigger_src"])
        cards.append(item)
    return cards


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("name", nargs="?", default="main", help="timeline name: main (default) or a clip key")
    ap.add_argument("--edl", help="EDL file (default: derived from NAME)")
    ap.add_argument("--version", help="version in artifact names (default: the timeline's version)")
    a = ap.parse_args()
    project = load_project(a.project)
    tl = read_json(project.timelines / f"{a.name}.json", "timeline")
    version = a.version or tl.get("version") or project.version
    tag = project.tag(a.name, version)
    edl = read_json(Path(a.edl) if a.edl else edl_file(project, a.name, version), "EDL")
    srt = project.path("project") / f"subs-{tag}.srt"
    if not srt.is_file():
        raise SystemExit(f"subtitles not found: {srt}")

    voice_file = project.path("audio") / f"voice-{tag}.json"
    cards = build_cards(tl, edl, read_json(voice_file, "voice list"))
    qc = project.path("qc")
    qc.mkdir(parents=True, exist_ok=True)
    cards_file = qc / f"cards-{tag}.json"
    write_text(cards_file, json.dumps(cards, ensure_ascii=False, indent=1))
    r = run_with_report([sys.executable, project.mc_script("card_timing.py"), "--cards", cards_file, "--srt", srt, "--json"], qc / f"card-timing-{tag}.json")
    print(r.stdout.strip())
    if r.stderr.strip():
        print(r.stderr.strip()[-800:], file=sys.stderr)
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
