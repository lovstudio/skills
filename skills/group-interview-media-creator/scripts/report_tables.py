#!/usr/bin/env python3
"""Structure tables and the ear-check list for the delivery report, read from the current EDL, timeline and subtitles.

  "$PY" scripts/report_tables.py main guest_a [--project project.json]
  "$PY" scripts/report_tables.py --ear work/project/ear-check.json
  "$PY" scripts/report_tables.py --roster

Each structure row: segment, start in the film, source span, name tag, first and last subtitle.

--roster prints the whole-cast table from paths.project/roster.json (template: assets/templates/roster.example.json): each person, whether they are in the
film and if not why, where their name tags fall in the main film, and their single-guest short. A protected person's row says only that they asked not to
appear: no name, role, source or reason, because a report travels further than the project does.

--ear prints the ear-check tables. Items are written in assets/templates/ear-check.template.md's JSON form: the film, a piece of the subtitle's own
text, and what to confirm. The time comes from the subtitle file on every run, and text no longer in the subtitles stops the run, so the list can
never carry a stale time.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import privacy
from project_config import add_project_arg, load_project

TIME_LINE = re.compile(r"(\d+):(\d+):(\d+),(\d+)")


def load_timeline(project, name: str) -> dict:
    file = project.timelines / f"{name}.json"
    if not file.is_file():
        raise SystemExit(f"no timeline '{name}' in {project.timelines}")
    return json.loads(file.read_text(encoding="utf-8"))


def edl_file(project, name: str, version: str) -> Path:
    if name != "main":
        return project.path("clips") / f"{name}.edl.json"
    plain = project.path("project") / "edl-main.json"
    versioned = project.path("project") / f"edl-{version}-main.json"
    return plain if plain.is_file() or not versioned.is_file() else versioned


def table(project, name: str) -> str:
    tl = load_timeline(project, name)
    file = edl_file(project, name, tl["version"])
    if not file.is_file():
        raise SystemExit(f"EDL not found: {file}")
    edl = {s["id"]: s for s in json.loads(file.read_text(encoding="utf-8"))["segments"]}
    fps = tl["fps"]
    rows = ["| 段 | 成片起点 s | 源区间 | 标签 | 内容 |", "| --- | --- | --- | --- | --- |"]
    for shot in tl["shots"]:
        if shot["id"] not in edl:  # a picture cutaway such as <id>-cut0 is part of its segment
            continue
        s = edl[shot["id"]]
        if shot["kind"] == "video":
            # The timeline's trimStart is the frame-aligned offset. The span stays the EDL's; what snapping moved is in the seams report.
            src = f"{s['source']} {s['source_start']:.2f}–{s['source_end']:.2f}" + ("（无声）" if not s.get("audio", True) else "")
        else:
            src = f"照片 {s['file']}"
        tag = s.get("tag") or {}
        label = f"{tag['name']}" + (f" · {tag['note']}" if tag.get("note") else "") if tag else ""
        subs = [x["text"] if isinstance(x, dict) else x for x in s.get("subs", [])]
        content = s.get("role") or ""
        if subs:
            content = subs[0] if len(subs) == 1 else f"{subs[0]} … {subs[-1]}"
        if s.get("freeze"):
            content += f"（{s['freeze']['at']:.2f} 定格）"
        rows.append(f"| {shot['id']} | {shot['from'] / fps:.2f} | {src} | {label} | {content} |")
    total = tl["durationInFrames"] / fps
    return f"**{name}**：{total:.2f} s，{len(tl['shots'])} 个镜头，{len(tl['subs'])} 条字幕\n\n" + "\n".join(rows)


def read_cues(path: Path) -> list:
    """(start seconds, text) per cue of an SRT file."""
    cues = []
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.split("\n")
        m = TIME_LINE.match(lines[1]) if len(lines) > 1 else None
        if m:
            cues.append((int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000, " ".join(lines[2:])))
    return cues


def ear_rows(cues: list, items: list) -> tuple:
    """Table rows and the items whose text the subtitles no longer hold."""
    rows, missing = [], []
    for item in items:
        hits = [(t, text) for t, text in cues if item["find"] in text]
        if not hits:
            missing.append(item["find"])
            continue
        more = f"（另有 {len(hits) - 1} 处相同）" if len(hits) > 1 else ""
        rows.append(f"| {hits[0][0]:.1f} | {hits[0][1]} | {item['ask']}{more} |")
    return rows, missing


def ear_tables(project, file: Path) -> str:
    by_film = {}
    for item in json.loads(file.read_text(encoding="utf-8"))["items"]:
        by_film.setdefault(item["film"], []).append(item)
    out, missing = [], []
    for film, items in by_film.items():
        srt = project.path("project") / f"subs-{project.tag(film, load_timeline(project, film)['version'])}.srt"
        if not srt.is_file():
            raise SystemExit(f"subtitles not found: {srt}")
        rows, gone = ear_rows(read_cues(srt), items)
        missing += [f"{film}: {text}" for text in gone]
        out.append(f"**{film}**\n\n| 时间 s | 现在的字幕 | 要确认什么 |\n| --- | --- | --- |\n" + "\n".join(rows))
    if missing:
        raise SystemExit("字幕里找不到（字幕改过，先更新清单）：\n" + "\n".join(missing))
    return "\n\n".join(out)


def clip_cell(project, clip: str) -> str:
    file = project.timelines / f"{clip}.json"
    if not file.is_file():
        return f"{clip}（未生成）"
    tl = json.loads(file.read_text(encoding="utf-8"))
    return f"{clip}（{tl['durationInFrames'] / tl['fps']:.1f} s）"


def roster_table(project) -> str:
    file = privacy.roster_file(project)
    if not file.is_file():
        raise SystemExit(f"no roster: {file}. Start from assets/templates/roster.example.json.")
    people = privacy.read_roster(file)
    main_file = project.timelines / "main.json"
    main = json.loads(main_file.read_text(encoding="utf-8")) if main_file.is_file() else None
    rows = ["| 人 | 入片 | 主片里的位置 | 单人片 |", "| --- | --- | --- | --- |"]
    for person in people:
        if person.get("protected"):
            rows.append("| — | 应本人要求不入片 | — | — |")
            continue
        who = (person.get("formal") or person.get("name", "")) + (f" · {person['role']}" if person.get("role") else "")
        in_film = person.get("in_film")
        status = "入片" if in_film else f"不入片：{person.get('reason', '')}"
        place = "—"
        if in_film:
            tags = privacy.person_tags(person, main) if main else []
            place = "、".join(f"{g['from'] / main['fps']:.1f} s" for g in tags) or ("不挂人名条" if person.get("no_tag") else "没有人名条" if main else "主片未生成")
        rows.append(f"| {who} | {status} | {place} | {clip_cell(project, person['clip']) if person.get('clip') else '—'} |")
    in_count = sum(1 for person in people if person.get("in_film") and not person.get("protected"))
    return f"**全员表**：{len(people)} 人，{in_count} 人入片\n\n" + "\n".join(rows)


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("names", nargs="*", metavar="NAME", help="main or a clip key")
    ap.add_argument("--ear", type=Path, help="ear-check items as JSON: print the tables with times from the current subtitles")
    ap.add_argument("--roster", action="store_true", help="print the whole-cast table from paths.project/roster.json")
    a = ap.parse_args()
    if not a.names and not a.ear and not a.roster:
        ap.error("name a timeline, or pass --ear FILE or --roster")
    project = load_project(a.project)
    for name in a.names:
        print(table(project, name) + "\n")
    if a.ear:
        print(ear_tables(project, a.ear))
    if a.roster:
        print(roster_table(project))


if __name__ == "__main__":
    main()
