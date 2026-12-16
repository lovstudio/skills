#!/usr/bin/env python3
"""Read the words that appear in a video with Apple Vision: badges, lanyards, clothes, screens.

  "$PY" scripts/text_scan.py VIDEO OUT_DIR [--interval 0.5] [--timeline NAME] [--workers 4] [--project project.json]

Takes one frame per interval, recognizes the text in each, and merges the same text at neighbouring times into one entry. Writes OUT_DIR/text.json:

  {"video", "interval", "frames", "timeline",
   "segments": [{"t0", "t1", "text", "box": [x0, y0, x1, y1]}],    what a person has to read; box is the widest extent, normalized
   "overlay_removed": [the same fields],                           words the film itself draws, only with --timeline
   "term_hits": [the same fields plus "terms"]}

With --timeline NAME (a timeline in paths.remotion/src/timelines, rendered into this video) the subtitles, name tags, cards and date stamp showing at
that moment are taken out, so what is left is the text standing in the room. They still go through the banned terms, since a banned word on screen is
a leak whoever put it there, and they stay in the file under overlay_removed.

Every text runs through privacy.term_hits, as does everything visible in one frame read together, because a vertical sign comes back a character at a
time. Hits are printed and the exit status is 1. Everything else is only counted: a person reads those segments, since the regexes know only what was
listed. Recognition on a review copy loses small print, so check the full-size render before publishing. Text Vision did not recognize is not absent.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

sys.dont_write_bytecode = True

import privacy
from project_config import add_project_arg, load_project, replacing

DEFAULT_INTERVAL = 0.5
DROPOUT_SAMPLES = 1  # recognition flickers on a moving hand or a fade: one missed sample inside a run is still the same text
OVERLAY_PAD_S = 0.1  # the sampled frame can sit up to half a frame away from the requested time, on either side of a cut
FUZZY_MIN_CHARS = 4
FUZZY_SHARE = 0.7  # glyphs under a stroke and a shadow misread now and then, and most of the line still lines up with the subtitle
MERGED_LINE_SHARE = 0.6  # two rendered lines read as one: the overlay has to fill most of it, so a short name inside a long sign keeps the sign
DURATION_SLACK_S = 0.5
MANUAL_REVIEW = "这些字必须有人读一遍：胸牌、挂绳、衣服、屏幕上的字。读得出的人名、公司名报告给作者。Vision 没认出来不等于画面里没有。"


def normalized(text: str) -> str:
    """Letters and digits only, so line wraps and punctuation do not decide whether two strings are the same."""
    return re.sub(r"[\W_]+", "", text).casefold()


def overlay_spans(timeline: dict) -> list:
    """(t0, t1, text) for everything the film draws over the picture. Film.tsx hides the date stamp while a card is up."""
    fps = timeline["fps"]
    spans = [(s["from"] / fps, s["to"] / fps, s["text"]) for s in timeline.get("subs", [])]
    for t in timeline.get("tags", []):
        spans += [(t["from"] / fps, t["to"] / fps, x) for x in (t.get("name"), t.get("note")) if x]
    cards = timeline.get("cards", [])
    for c in cards:
        words = list(c.get("lines", [])) + [p["text"] for b in c.get("beats", []) for p in b.get("parts", [])]
        spans += [(c["from"] / fps, (c["from"] + c["dur"]) / fps, x) for x in words if x]
    if timeline.get("stampText"):
        spans += [(s["from"] / fps, (s["from"] + s["dur"]) / fps, timeline["stampText"]) for s in timeline.get("shots", []) if s.get("stamp")]
    return spans


def matches_overlay(text: str, overlays: list) -> bool:
    """Whether recognized text is one of these overlay strings (or a wrapped line of one), allowing a few misread characters."""
    t = normalized(text)
    if not t:
        return False
    for raw in overlays:
        o = normalized(raw)
        if not o:
            continue
        if t in o or (o in t and len(o) >= MERGED_LINE_SHARE * len(t)):
            return True
        if len(t) >= FUZZY_MIN_CHARS:
            blocks = SequenceMatcher(None, t, o, autojunk=False).get_matching_blocks()
            if sum(b.size for b in blocks) >= FUZZY_SHARE * len(t):
                return True
    return False


def active_overlays(spans: list, t: float) -> list:
    return [x for a, b, x in spans if a - OVERLAY_PAD_S <= t <= b + OVERLAY_PAD_S]


def merge_segments(samples: list, interval: float) -> list:
    """Segments from (time, items) samples, in time order: the same text at neighbouring samples is one segment with the union of its boxes."""
    limit = (DROPOUT_SAMPLES + 1) * interval + 1e-6
    open_runs, done = {}, []
    for t, items in samples:
        for item in items:
            key = normalized(item["text"]) or item["text"]
            run = open_runs.get(key)
            if run and t - run["t1"] <= limit:
                run["t1"] = t
                run["box"] = union(run["box"], item["box"])
            else:
                if run:
                    done.append(run)
                open_runs[key] = {"t0": t, "t1": t, "text": item["text"], "box": list(item["box"])}
    done.extend(open_runs.values())
    return sorted(done, key=lambda r: (r["t0"], r["t1"], r["text"]))


def union(a, b) -> list:
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def split_overlays(samples: list, spans: list) -> tuple:
    """Each sample's items, split into text standing in the room and text the film draws at that moment."""
    room, overlay = [], []
    for t, items in samples:
        active = active_overlays(spans, t)
        kept, removed = [], []
        for item in items:
            (removed if matches_overlay(item["text"], active) else kept).append(item)
        room.append((t, kept))
        overlay.append((t, removed))
    return room, overlay


def term_hit_rows(samples: list, segments: list, matchers: tuple) -> list:
    """Hits on each merged text, then on each frame read as a whole, for words that come back in pieces."""
    rows = []
    for seg in segments:
        terms = privacy.term_hits(seg["text"], matchers)
        if terms:
            rows.append({**seg, "terms": sorted(set(terms))})
    known = {t for row in rows for t in row["terms"]}
    for t, items in samples:
        if len(items) < 2:
            continue
        whole = "".join(item["text"] for item in items)
        terms = sorted(set(privacy.term_hits(whole, matchers)) - known)
        if terms:
            box = items[0]["box"]
            for item in items[1:]:
                box = union(box, item["box"])
            rows.append({"t0": t, "t1": t, "text": whole, "box": box, "terms": terms})
            known.update(terms)
    return sorted(rows, key=lambda r: (r["t0"], r["t1"]))


def probe_duration(video: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration:format=duration", "-of", "json", video],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffprobe failed on {video}: {r.stderr.strip()[-400:]}")
    info = json.loads(r.stdout)
    for value in [s.get("duration") for s in info.get("streams", [])] + [info.get("format", {}).get("duration")]:
        if value not in (None, "N/A"):
            return float(value)
    raise SystemExit(f"cannot read a duration from {video}")


def extract_frames(video: str, out: Path, interval: float) -> list:
    """One frame per interval. round=up makes frame k the one showing at k x interval: with the filter's default, frame k comes from up to half an
    interval later, and a subtitle that started in between would look like text standing in the room."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-vf", f"fps=1/{interval}:round=up", "-q:v", "2", str(out / "f_%06d.jpg")], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffmpeg failed on {video}: {r.stderr.strip()[-400:]}")
    return sorted(out.glob("f_*.jpg"))


def recognize(tool: Path, files: list, workers: int) -> list:
    """Items per file, in file order. A short answer stops the run: a frame nobody read must not count as a frame with no text in it."""
    if not files:
        return []
    size = math.ceil(len(files) / max(1, workers))
    chunks = [files[i:i + size] for i in range(0, len(files), size)]

    def run(chunk):
        r = subprocess.run([str(tool), *map(str, chunk)], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"textscan failed: {r.stderr.strip()[-400:]}")
        rows = [json.loads(line) for line in r.stdout.splitlines() if line.strip()]
        if [row["file"] for row in rows] != [str(f) for f in chunk]:
            raise SystemExit(f"textscan answered for {len(rows)} of {len(chunk)} frames")
        return [row["items"] for row in rows]

    with ThreadPoolExecutor(len(chunks)) as ex:
        return [items for rows in ex.map(run, chunks) for items in rows]


def load_timeline(project, name: str, duration: float) -> dict:
    file = project.timelines / f"{name}.json"
    if not file.is_file():
        raise SystemExit(f"timeline not found: {file}")
    timeline = json.loads(file.read_text(encoding="utf-8"))
    seconds = timeline["durationInFrames"] / timeline["fps"]
    if abs(seconds - duration) > DURATION_SLACK_S:
        raise SystemExit(f"视频 {duration:.2f} s，时间线 {name} {seconds:.2f} s，对不上：这条视频不是这条时间线渲的，字幕不能按时间去掉")
    return timeline


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("video")
    ap.add_argument("out", metavar="OUT_DIR")
    ap.add_argument("--interval", type=float, default=DEFAULT_INTERVAL, help=f"seconds between frames (default {DEFAULT_INTERVAL})")
    ap.add_argument("--timeline", metavar="NAME", help="take out what this timeline draws over the picture")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.interval <= 0:
        ap.error("--interval must be above 0")
    project = load_project(a.project)
    if not shutil.which("swiftc") and not (project.path("bin") / "textscan").is_file():
        raise SystemExit("text_scan needs Apple Vision through swiftc, which macOS has and this machine does not. Read the frames by eye instead.")
    if not Path(a.video).is_file():
        raise SystemExit(f"video not found: {a.video}")
    duration = probe_duration(a.video)
    timeline = load_timeline(project, a.timeline, duration) if a.timeline else None
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tool = project.tool("textscan")
    with tempfile.TemporaryDirectory(dir=out, prefix="frames-") as td:
        files = extract_frames(a.video, Path(td), a.interval)
        if len(files) < int(duration / a.interval):  # the filter rounds up at the end, so fewer than this means frames were lost
            raise SystemExit(f"只抽到 {len(files)} 帧，{duration:.2f} s 按 {a.interval} s 一帧至少要 {int(duration / a.interval)} 帧，这次不算数")
        items = recognize(tool, files, a.workers)
    samples = [(round(min(i * a.interval, duration), 3), row) for i, row in enumerate(items)]
    room, overlay = split_overlays(samples, overlay_spans(timeline)) if timeline else (samples, [(t, []) for t, _ in samples])
    segments, removed = merge_segments(room, a.interval), merge_segments(overlay, a.interval)
    hits = term_hit_rows(samples, merge_segments(samples, a.interval), privacy.term_matchers(project))
    report = {"video": a.video, "interval": a.interval, "frames": len(files), "timeline": a.timeline,
              "segments": segments, "overlay_removed": removed, "term_hits": hits, "manual_review": MANUAL_REVIEW}
    with replacing(out / "text.json") as tmp:
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"文字识别：{len(files)} 帧（每 {a.interval} s 一帧），画面自带的字 {len(segments)} 段" + (f"，按时间线 {a.timeline} 去掉 {len(removed)} 段" if timeline else "，没有给时间线，字幕和字卡也算在内"))
    if hits:
        print(f"禁用词命中 {len(hits)} 处：")
        for row in hits:
            print(f"  {row['t0']:.1f}–{row['t1']:.1f} {row['terms']} 「{row['text']}」 box {row['box']}")
    print(MANUAL_REVIEW)
    print(f"写入 {out / 'text.json'}")
    sys.exit(1 if hits else 0)


if __name__ == "__main__":
    main()
