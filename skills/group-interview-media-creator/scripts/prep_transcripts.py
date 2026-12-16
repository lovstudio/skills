#!/usr/bin/env python3
"""Turn Whisper JSON into time-coded Simplified Chinese text and list the lines that may hold banned terms.

  "$PY" scripts/prep_transcripts.py [v3 turbo] [--project project.json]

Reads paths.asr/<src>.<tag>.json, as written by transcribe.py --out. Without tags it takes v3 and turbo, whichever
have transcripts: the two models hear proper nouns differently, so scanning only one misses homophones. Writes:

- paths.asr/text/<src>.<tag>.txt: every line as [mm:ss.s–mm:ss.s] text. Long files drift back to Traditional
  characters, and the JSON keeps Whisper's raw text, so the conversion happens here.
- paths.asr/text/<src>.<tag>.<a>-<b>.txt: for a source longer than 10 minutes, the same lines in 10-minute blocks
  a reader can take one at a time. A line belongs to the block its start falls in. A stretch with no speech gives
  an empty block, so the numbering has no gaps and the line counts of the blocks add up to the whole file.
- paths.asr/banned-candidates.<tag>.json: [{source, start, end, text}] for each line that matches
  privacy.banned_terms, as text or as pinyin. These are candidates to read, not findings: pinyin matches
  plenty of ordinary homophones, and an empty list only means nothing matched the configured patterns.

Sources that the probe report marks as B-roll only are skipped. Their tracks are silent, so any transcript of
them is invented text.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys

sys.dont_write_bytecode = True

from privacy import term_hits, term_matchers
from project_config import add_project_arg, load_project, write_text

CHUNK_S = 600
DEFAULT_TAGS = ("v3", "turbo")


def ts(t: float) -> str:
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:04.1f}"


def timecoded(lines: list) -> str:
    return "".join(f"[{ts(a)}–{ts(e)}] {t}\n" for a, e, t in lines)


def transcript_lines(segments: list, convert=lambda s: s) -> list:
    """[(start, end, text)] with times untouched. Segments that are empty after stripping are dropped."""
    lines = []
    for s in segments:
        t = convert(s["text"].strip())
        if t:
            lines.append((s["start"], s["end"], t))
    return lines


def chunk_starts(duration: float | None, lines: list) -> list:
    """Block starts in seconds, or [] for a source of at most one block. duration is the real length of the source;
    without it the last line's end stands in. The lines also count, so that no line can fall off the last block."""
    if duration is None:
        duration = max((e for _, e, _ in lines), default=0.0)
    last_start = max((a for a, _, _ in lines), default=0.0)
    n = max(math.ceil(duration / CHUNK_S), int(last_start // CHUNK_S) + 1)
    return [k * CHUNK_S for k in range(n)] if n > 1 else []


def chunk_lines(lines: list, start: int) -> list:
    return [line for line in lines if start <= line[0] < start + CHUNK_S]


def chunk_names(starts: list) -> dict:
    """{start: "<a>-<b>"}. Padded to the widest bound, because readers take blocks in file name order:
    past 10000 s a fixed width of four would sort 10200 before 1200."""
    width = max(4, len(str(starts[-1] + CHUNK_S))) if starts else 4
    return {k: f"{k:0{width}d}-{k + CHUNK_S:0{width}d}" for k in starts}


def candidates(source: str, lines: list, matchers: tuple) -> list:
    """Lines are already converted, which is what the patterns expect: they are written in Simplified."""
    return [{"source": source, "start": round(a, 2), "end": round(e, 2), "text": t} for a, e, t in lines if term_hits(t, matchers)]


def source_seconds(project, name: str) -> float | None:
    """The source's real length, or None when the media is not at hand: transcripts can be read without it."""
    path = project.source_file(name)
    if not path.is_file():
        return None
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True)
        return float(r.stdout)
    except (OSError, ValueError):
        return None


def broll_sources(project) -> set:
    report = project.path("qc") / "source-probe.json"
    if not report.is_file():
        return set()
    sources = json.loads(report.read_text(encoding="utf-8")).get("sources", {})
    return {n for n, e in sources.items() if e.get("role") == "broll_only"}


def tags_with_transcripts(project) -> list:
    asr = project.path("asr")
    return [t for t in DEFAULT_TAGS if any((asr / f"{n}.{t}.json").is_file() for n in project.source_names())]


def prepare_tag(project, tag: str, matchers: tuple, convert) -> None:
    asr = project.path("asr")
    text_dir = asr / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    broll = broll_sources(project)
    hits, done, missing = [], 0, []
    for name in project.source_names():
        p = asr / f"{name}.{tag}.json"
        if not p.is_file():
            if name not in broll:
                missing.append(name)
            continue
        if name in broll:
            print(f"{name}.{tag}: skipped, B-roll only in the probe report")
            continue
        segments = json.loads(p.read_text(encoding="utf-8"))["segments"]
        lines = transcript_lines(segments, convert)
        hits += candidates(name, lines, matchers)
        write_text(text_dir / f"{name}.{tag}.txt", timecoded(lines))
        starts = chunk_starts(source_seconds(project, name), lines)
        for k, block in chunk_names(starts).items():
            write_text(text_dir / f"{name}.{tag}.{block}.txt", timecoded(chunk_lines(lines, k)))
        print(f"{name}.{tag}: {len(lines)} lines, {len(starts)} blocks")
        done += 1
    if not done:
        # Stop rather than write an empty candidate list that would read as "nothing banned was said".
        raise SystemExit(f"no transcripts with tag {tag} in {asr}")
    if missing:
        print(f"no {tag} transcript for: {', '.join(missing)}. The candidate list does not cover them.")
    write_text(asr / f"banned-candidates.{tag}.json", json.dumps(hits, ensure_ascii=False, indent=1))
    print(len(hits), "candidates")
    for h in hits:
        print(h["source"], ts(h["start"]), h["text"])


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("tags", nargs="*", help="transcript tags, the middle part of <src>.<tag>.json (default: v3 and turbo, whichever have transcripts)")
    a = ap.parse_args()

    project = load_project(a.project)
    tags = a.tags or tags_with_transcripts(project)
    if not tags:
        raise SystemExit(f"no transcripts with tag {' or '.join(DEFAULT_TAGS)} in {project.path('asr')}")
    import opencc

    convert = opencc.OpenCC("t2s").convert
    matchers = term_matchers(project)
    if not any(matchers):
        print("privacy.banned_terms is empty: the candidate list will be empty because nothing was scanned")
    for tag in tags:
        prepare_tag(project, tag, matchers, convert)


if __name__ == "__main__":
    main()
