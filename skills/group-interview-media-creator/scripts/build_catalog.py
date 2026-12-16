#!/usr/bin/env python3
"""Merge the survey results into the catalog an edit is designed from, and mark what the privacy zones block.

  "$PY" scripts/build_catalog.py [--project project.json]

Reads paths.project/survey/survey-*.json, paths.project/privacy.json and paths.asr/banned-candidates.*.json. Writes
paths.project/catalog.json ({"quotes": [...], "segments": [...]}) and a readable catalog.md next to it. Quotes and segments are
sorted by source order (sources.<name>.order in project.json), then by start. Every record gains "chunk" and "blocked"
(the id of the first zone it overlaps, or null); quotes also gain "qid" (Q001 and up), which edit designs cite.

Before any of that, this reconciles what was found with what was banned. Every entry of a survey's "privacy" array and every
banned-term candidate must lie inside the zones of privacy.json, or inside its "reviewed" list, which records that somebody
looked and it was a false alarm:

  "reviewed": [{"source": "CLIP_A", "start": 88.0, "end": 91.5, "why": "an ordinary word that sounds like the banned one"}]

Several zones or reviewed spans may join up to cover one entry. A qr_or_phone entry is something seen, so an audio-only zone
does not cover it. Anything left over is listed and nothing is written (exit 1): a zone that was never written is otherwise
indistinguishable from nothing being wrong.

A survey file is what one reader, person or agent, returns for one transcript block and its contact sheets. All
times are source seconds. Keys marked * are required; the rest pass through to catalog.json untouched.

  {
    "chunk_id"*: "A1",
    "overview": "what happens in this block, one paragraph",
    "segments"*: [{
      "source"*: "CLIP_A", "start"*: 12.0, "end"*: 58.5,
      "kind"*: "self_intro | conversation | transition | ambiance | other",
      "summary"*: "one sentence",
      "usable": "yes | maybe | no", "usable_reason": "one sentence",
      "person_name": "...", "person_role": "...", "person_visual": "how to tell who is on screen"
    }],
    "quotes"*: [{
      "source"*: "CLIP_A", "start"*: 20.4, "end"*: 26.1,
      "speaker"*: "...", "text"*: "the line as heard",
      "interest"*: 4 (1 to 5), "why"*: "why it is worth using",
      "standalone": true, "tags": ["..."],
      "audio_quality": "good | ok | poor", "visual_quality": "good | ok | poor"
    }],
    "privacy": [{
      "source": "CLIP_A", "kind": "restricted_person | restricted_org | qr_or_phone | editorial",
      "start": 30.0, "end": 34.0, "mention_start": 31.0, "mention_end": 33.0,
      "speaker": "...", "text": "...", "evidence": "...", "confidence": "high | medium | low"
    }],
    "people": [{"name": "...", "role": "...", "visual": "...", "times": [12.0, 90.5]}],
    "asr_problems": [{"source": "CLIP_A", "start": 40.0, "end": 41.5, "issue": "what the transcript got wrong"}]
  }

A second pass over the "privacy" entries may keep its result beside them as hunt-<chunk_id>.json. This script does
not read those; their findings reach the catalog once they are zones in privacy.json. A "confirmed" entry has the
keys of a "privacy" entry plus "verified_by".

  {
    "chunk_id": "A1",
    "confirmed": [],
    "rejected": [{"source": "CLIP_A", "start": 30.0, "text": "...", "reason": "..."}],
    "windows_checked": [{"source": "CLIP_A", "start": 25, "end": 40, "model": "v3", "finding": "..."}],
    "restricted_person_seen": "where the protected guest appears, or none",
    "notes": "..."
  }
"""
from __future__ import annotations

import argparse
import json
import sys

sys.dont_write_bytecode = True

from privacy import TOLERANCE_S, load_privacy
from project_config import add_project_arg, load_project, write_text

REQUIRED_SURVEY = ("chunk_id", "quotes", "segments")
REQUIRED_SEGMENT = ("source", "start", "end", "kind", "summary")
REQUIRED_QUOTE = ("source", "start", "end", "speaker", "text", "interest", "why")


def blocked(zones: list, source: str, a: float, b: float) -> str | None:
    """Scope is ignored on purpose: a catalog entry is for its sound as well as its picture, so an audio-only zone blocks it too."""
    for z in zones:
        if z["source"] == source and min(b, z["end"]) - max(a, z["start"]) > TOLERANCE_S:
            return z["id"]
    return None


def check_survey(survey: dict, order: dict, label: str) -> None:
    """Stop on the file at fault: a dropped key or a misnamed source otherwise surfaces later as a bare KeyError."""
    missing = [k for k in REQUIRED_SURVEY if k not in survey]
    if missing:
        raise SystemExit(f"{label}: missing {', '.join(missing)}")
    for kind, required in (("segments", REQUIRED_SEGMENT), ("quotes", REQUIRED_QUOTE)):
        for i, record in enumerate(survey[kind]):
            missing = [k for k in required if k not in record]
            if missing:
                raise SystemExit(f"{label}: {kind}[{i}] is missing {', '.join(missing)}")
            if record["source"] not in order:
                raise SystemExit(f"{label}: {kind}[{i}] names source {record['source']}, which project.json does not list")


def merge(surveys: list, zones: list, source_names: list) -> tuple:
    """Key order in the records is part of the output: the survey's keys, then chunk, blocked and qid."""
    order = {name: i for i, name in enumerate(source_names)}
    quotes, segs = [], []
    for v in surveys:
        for kind, out in (("quotes", quotes), ("segments", segs)):
            for record in v[kind]:
                record = dict(record)
                record["chunk"] = v["chunk_id"]
                record["blocked"] = blocked(zones, record["source"], record["start"], record["end"])
                out.append(record)
    quotes.sort(key=lambda q: (order[q["source"]], q["start"]))
    segs.sort(key=lambda s: (order[s["source"]], s["start"]))
    for i, q in enumerate(quotes, 1):
        q["qid"] = f"Q{i:03d}"
    return quotes, segs


def covered(start: float, end: float, spans: list) -> bool:
    """Whether the spans, joined up, reach all the way across [start, end]. Two within the tolerance of each other count as joined, as they do at the gates."""
    t = start
    for a, b in sorted(spans):
        if a > t + TOLERANCE_S:
            return False
        if b < t:
            continue
        t = b
        if t >= end - TOLERANCE_S:
            return True
    return False


def privacy_gaps(items: list, zones: list, reviewed: list, sources) -> list:
    """Lines for the (label, entry) pairs that nothing accounts for. An entry the check cannot read counts as one: it would otherwise drop out in silence."""
    gaps = []
    for label, e in items:
        if not (isinstance(e, dict) and isinstance(e.get("source"), str) and e["source"] in sources and all(isinstance(e.get(k), (int, float)) for k in ("start", "end"))):
            gaps.append(f"{label}: needs a source from project.json, a start and an end, got {json.dumps(e, ensure_ascii=False)[:120]}")
            continue
        seen_only = e.get("kind") == "qr_or_phone"
        banned = [z for z in zones if not (seen_only and z.get("scope", "av") == "audio")]
        spans = [(r["start"], r["end"]) for r in banned + reviewed if r["source"] == e["source"]]
        if not covered(e["start"], e["end"], spans):
            kind = f" {e['kind']}" if e.get("kind") else ""
            gaps.append(f"{label}: {e['source']} {e['start']:.2f}-{e['end']:.2f}{kind} {str(e.get('text') or e.get('evidence') or '')[:40]}".rstrip())
    return gaps


def found_items(named_surveys: list, candidate_files: list) -> list:
    """(label, entry) for everything a reader or a scan flagged."""
    items = []
    for name, survey in named_surveys:
        items += [(f"{name} privacy[{i}]", e) for i, e in enumerate(survey.get("privacy") or [])]
    for f in candidate_files:
        items += [(f"{f.name}[{i}]", e) for i, e in enumerate(json.loads(f.read_text(encoding="utf-8")))]
    return items


def mmss(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


def render_markdown(quotes: list, segs: list) -> str:
    def mark(record):
        return f" **BLOCKED:{record['blocked']}**" if record["blocked"] else ""

    lines = ["# 素材目录（剪辑设计用）", "", "时间均为源文件秒数；括号内为 mm:ss。BLOCKED=与隐私/编辑禁用区间相交，不得使用。", ""]
    lines.append("## 段落（按源时间）")
    for s in segs:
        lines.append(f"- {s['source']} {s['start']:.1f}–{s['end']:.1f} ({mmss(s['start'])}) [{s['kind']}/{s.get('usable')}]"
                     f"{mark(s)} {s.get('person_name') or ''} — {s['summary']}")
    lines.append("")
    lines.append("## 可用句子（按源时间；兴趣 1–5；standalone=无需上下文）")
    for q in quotes:
        lines.append(f"- {q['qid']} {q['source']} {q['start']:.2f}–{q['end']:.2f} ({mmss(q['start'])}) 兴趣{q['interest']} "
                     f"{'独立' if q.get('standalone') else '需上下文'} 音{q.get('audio_quality', '?')}/画{q.get('visual_quality', '?')}"
                     f"{mark(q)} | {q['speaker']}：{q['text']} —— {q['why']}")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    a = ap.parse_args()

    project = load_project(a.project)
    project_dir = project.path("project")
    config = load_privacy(project)
    files = sorted((project_dir / "survey").glob("survey-*.json"))
    if not files:
        raise SystemExit(f"no survey-*.json in {project_dir / 'survey'}")
    names = project.source_names()
    order = {name: i for i, name in enumerate(names)}
    surveys = []
    for f in files:
        survey = json.loads(f.read_text(encoding="utf-8"))
        check_survey(survey, order, f.name)
        surveys.append(survey)

    items = found_items([(f.name, v) for f, v in zip(files, surveys)], sorted(project.path("asr").glob("banned-candidates.*.json")))
    gaps = privacy_gaps(items, config["zones"], config.get("reviewed", []), order)
    if gaps:
        raise SystemExit(f"{len(gaps)} of {len(items)} privacy finding(s) are in no zone of privacy.json. Write a zone for each, or if you looked and it is a false alarm, "
                         'list it under reviewed as {"source", "start", "end", "why"}:\n  ' + "\n  ".join(gaps))

    quotes, segs = merge(surveys, config["zones"], names)
    write_text(project_dir / "catalog.json", json.dumps({"quotes": quotes, "segments": segs}, ensure_ascii=False, indent=1))
    write_text(project_dir / "catalog.md", render_markdown(quotes, segs))
    print(len(segs), "segments", len(quotes), "quotes", sum(1 for q in quotes if q["blocked"]), "blocked quotes")


if __name__ == "__main__":
    main()
