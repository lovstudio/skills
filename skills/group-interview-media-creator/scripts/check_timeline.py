#!/usr/bin/env python3
"""Check built timelines (shots, subs, tags, cards) against the files they use, before Studio review and rendering.

  "$PY" scripts/check_timeline.py [NAME|FILE.json ...] [--public DIR] [--before-mix] [--roster FILE] [--project project.json]

With no names it checks every timeline in the project. --public defaults to <paths.remotion>/public. A FILE.json with --public needs
no project.json, and then only the checks that read project artifacts are left out.

Errors (exit 1):
- shots: a gap or overlap in the main shot chain, a total that differs from durationInFrames, a cutaway outside its parent shot,
  a duplicate id, an unknown kind.
- files: anything the timeline refers to that is missing under public (shots, title-card prints, preview audio); a window with too few
  frames for trimStart + dur, counting freezes; a window whose frame rate differs from the timeline's.
- subs: outside the film, ending before they start, overlapping, out of order, blank.
- tags: outside the film, on screen together with a card or a cutaway (the tag names somebody the cutaway has left), or on top of another tag.
- cards: outside the film, an unknown kind, a beat line or print that appears after its card ended, a sound effect outside the film,
  a beat line too wide for the frame, a beat card with no lines.
- totals: the dialogue track, voice list, film.json or preview audio disagreeing with the timeline's length.
- version: a timeline whose version differs from project.json's. Its artifacts are named after that version, so a later step would read older files.
- roster, on top of the above (below).

Warnings: a subtitle under 0.35 s; a subtitle over 14 Chinese characters or 16 characters in all, not counting spaces, because it wraps when rendered and
somebody has to look; a subtitle ending on sentence punctuation, though not on an ellipsis, which is how a line trails off; cards on screen together; a beat
line inside the side safe margin; an end card one frame over (rounding, and it has no fade-out to lose); a missing voice list, film.json or dialogue track.
Use --before-mix between build_cut.py and the first mix, when the preview audio does not exist yet: a missing or stale one is then a warning.

Roster: paths.project/roster.json, or --roster FILE, is checked whenever it exists (template: assets/templates/roster.example.json). Everybody marked in_film
needs a name tag in the main timeline whose name equals their name or formal, unless no_tag says they appear without one, as a host does. A clip must be a key of project.json clips. A protected person's name and formal
may appear in no subtitle, tag or card of any timeline in the project, whether or not it was named on this command line, nor in any clips.<key>.label; such a
person cannot be in_film or have a clip. in_film false needs a reason. Without a roster it warns, because nothing then shows that everybody was accounted for.

This reads the output clock, so the re-ordered EDL of a group film is fine here. It says nothing about how a frame looks.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
import wave
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True

import privacy
from project_config import add_project_arg, find_project, load_project

REQUIRED = ("version", "fps", "width", "height", "durationInFrames", "shots", "subs", "tags", "cards")
SHOT_KINDS = {"video", "photo"}
CARD_KINDS = {"title", "end", "clip-title", "beat", "sting"}
CUTAWAY_ID = re.compile(r"^(.+)-cut\d+$")  # how build_cut.py names a cutaway: it overlays its parent and is not part of the chain
MIN_SUB_S = 0.35
MAX_SUB_HANZI = 14
MAX_SUB_CHARS = 16
HANZI = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
SENTENCE_END = set("。．.！!？?；;，,、：:")
CLOSERS = "”’\"'》〉）)】」』"  # what a closing mark closes is what tells whether the line ends a sentence
SIDE_SAFE_PX = 46
LETTER_SPACING_EM = 0.02  # BeatLine's letterSpacing
AUDIO_SLACK_FRAMES = 1
TIMELINE_GLOB = "[!.]*.json"  # a timeline building in parallel has a temporary .<name>.<pid>.tmp.json in the same folder


def probe_window(path: Path, cache: dict):
    """(frame count, frame rate), or None when the file cannot be read. Many shots and timelines share one window, so each is probed once."""
    if path not in cache:
        cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames,avg_frame_rate", "-of", "json", str(path)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        streams = json.loads(r.stdout or "{}").get("streams", []) if not r.returncode else []
        if not streams:
            cache[path] = None
        else:
            s = streams[0]
            count = s.get("nb_frames", "")
            if not count.isdigit():  # some containers carry no count in the header, so the packets have to be counted
                r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets",
                                    "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
                count = r.stdout.strip()
            rate = s.get("avg_frame_rate", "0/0")
            cache[path] = (int(count) if count.isdigit() else 0, Fraction(rate) if not rate.endswith("/0") else Fraction(0))
    return cache[path]


def frames_needed(s: dict) -> int:
    """One past the last window frame this shot shows. A frozen stretch shows only freezeAt, so a still can sit in a short window."""
    trim, dur = s.get("trimStart", 0), s["dur"]
    first, end = 0, dur
    if "freezeAt" in s and "freezeFrom" in s:
        end = min(dur, s["freezeFrom"])
    if "freezeAt" in s and "freezeUntil" in s:
        first = s["freezeUntil"]
    last_played = trim + end - 1 if end > first else -1
    return max(last_played, s.get("freezeAt", -1)) + 1


def split_shots(shots: list) -> tuple:
    """(the main chain, the cutaways), which overlay their parent and are not part of it."""
    ids = {s["id"] for s in shots}
    chain, cutaways = [], []
    for s in shots:
        m = CUTAWAY_ID.match(s["id"])
        (cutaways if m and m.group(1) in ids else chain).append(s)
    return chain, cutaways


def check_shots(tl: dict, public: Path, cache: dict, errs: list) -> None:
    fps, total = tl["fps"], tl["durationInFrames"]
    shots = tl["shots"]
    if not shots:
        errs.append("没有镜头")
        return
    by_id = {}
    for s in shots:
        if s["id"] in by_id:
            errs.append(f"镜头 id 重复：{s['id']}")
        by_id[s["id"]] = s
    chain, cutaways = split_shots(shots)

    cur = 0
    for i, s in enumerate(chain):
        expected = cur - s.get("fadeIn", 0) if i else 0
        if s["from"] != expected:
            errs.append(f"镜头 {s['id']} 从第 {s['from']} 帧开始，按上一镜应为 {expected}（{'断档' if s['from'] > expected else '重叠'}）")
        cur = s["from"] + s["dur"]
    if cur != total:
        errs.append(f"镜头链到第 {cur} 帧结束，durationInFrames 是 {total}")
    for c in cutaways:
        parent = by_id[CUTAWAY_ID.match(c["id"]).group(1)]
        if c["from"] < parent["from"] or c["from"] + c["dur"] > parent["from"] + parent["dur"]:
            errs.append(f"插入镜头 {c['id']} [{c['from']}, {c['from'] + c['dur']}) 超出所属镜头 [{parent['from']}, {parent['from'] + parent['dur']})")

    for s in shots:
        if s.get("kind") not in SHOT_KINDS:
            errs.append(f"镜头 {s['id']} 类型未知：{s.get('kind')}")
            continue
        if s["dur"] < 1 or s["from"] < 0 or s.get("trimStart", 0) < 0 or s.get("fadeIn", 0) < 0 or s.get("fadeIn", 0) > s["dur"]:
            errs.append(f"镜头 {s['id']} 帧范围不合法：from={s['from']} dur={s['dur']} trimStart={s.get('trimStart', 0)} fadeIn={s.get('fadeIn', 0)}")
        path = public / s["src"]
        if not path.is_file():
            errs.append(f"镜头 {s['id']} 引用的 {s['src']} 不在 public 里")
            continue
        if s["kind"] != "video":
            continue
        info = probe_window(path, cache)
        if info is None:
            errs.append(f"镜头 {s['id']} 的 {s['src']} 读不出来")
            continue
        count, rate = info
        if rate != fps:
            errs.append(f"镜头 {s['id']} 的 {s['src']} 帧率是 {float(rate):.3f}，时间线是 {fps}：trimStart 会算错")
        need = frames_needed(s)
        if count < need:
            errs.append(f"镜头 {s['id']} 要用到窗口第 {need} 帧，{s['src']} 只有 {count} 帧")


def check_subs(tl: dict, errs: list, warns: list) -> None:
    fps, total = tl["fps"], tl["durationInFrames"]
    prev = None
    for i, s in enumerate(tl["subs"]):
        label = f"字幕 {i}（第 {s['from']} 帧）"
        if s["from"] < 0 or s["to"] > total:
            errs.append(f"{label} 超出成片：[{s['from']}, {s['to']})，总长 {total}")
        if s["to"] <= s["from"]:
            errs.append(f"{label} 结束不晚于开始：[{s['from']}, {s['to']})")
        elif (s["to"] - s["from"]) / fps < MIN_SUB_S:
            warns.append(f"{label} 只停留 {(s['to'] - s['from']) / fps:.2f} s")
        if not s["text"].strip():
            errs.append(f"{label} 文字为空")
        text = "".join(s["text"].split())
        hanzi = len(HANZI.findall(text))
        if hanzi > MAX_SUB_HANZI or len(text) > MAX_SUB_CHARS:
            warns.append(f"{label} 有 {hanzi} 个汉字、{len(text)} 个字符，上限是 {MAX_SUB_HANZI} 和 {MAX_SUB_CHARS}：渲染时会折行，要人看")
        if text.rstrip(CLOSERS)[-1:] in SENTENCE_END:
            warns.append(f"{label} 以句末标点结束")
        if prev is not None:
            if s["from"] < prev["from"]:
                errs.append(f"{label} 排在上一条之后却更早开始（上一条第 {prev['from']} 帧）")
            elif s["from"] < prev["to"]:
                errs.append(f"{label} 和上一条重叠 {prev['to'] - s['from']} 帧")
        prev = s


def beat_line_width(beat: dict) -> float:
    """Estimated width of a beat line. These lines never wrap, so a long one runs off the frame. CJK advances 1 em; other glyphs about 0.6."""
    width = 0.0
    for p in beat.get("parts", []):
        ems = sum(1.0 if unicodedata.east_asian_width(ch) in "WF" else 0.6 for ch in p["text"])
        width += (ems + LETTER_SPACING_EM * len(p["text"])) * p["size"] + p.get("dx", 0)
    return width


def check_cards(tl: dict, public: Path, errs: list, warns: list) -> None:
    fps, total, frame_w = tl["fps"], tl["durationInFrames"], tl["width"]
    cards = tl["cards"]
    for c in cards:
        kind, start, dur = c.get("kind"), c["from"], c["dur"]
        label = f"{kind} 卡（第 {start} 帧）"
        if kind not in CARD_KINDS:
            errs.append(f"{label} 类型未知")
            continue
        if start < 0 or dur < 1:
            errs.append(f"{label} 帧范围不合法：from={start} dur={dur}")
        over = start + dur - total
        if over == 1 and kind == "end":
            warns.append(f"{label} 比成片长 1 帧：秒转帧取整造成，片尾卡没有淡出，画面上看不出")
        elif over > 0:
            errs.append(f"{label} 越界：到第 {start + dur} 帧，总长 {total}")
        if kind == "beat" and not c.get("beats"):
            errs.append(f"{label} 没有文字行")
        if kind == "sting" and not (isinstance(c.get("spec"), dict) and isinstance(c.get("timing"), dict)):
            errs.append(f"{label} 没有 lov-logo-sting 的 spec 和 timing")
        for i, b in enumerate(c.get("beats", [])):
            if not 0 <= b["at"] < dur:
                errs.append(f"{label} 第 {i} 行在第 {b['at']} 帧出现，卡只有 {dur} 帧")
            width = beat_line_width(b)
            if width > frame_w:
                errs.append(f"{label} 第 {i} 行估算宽 {width:.0f} px，超出画面 {frame_w} px")
            elif width > frame_w - 2 * SIDE_SAFE_PX:
                warns.append(f"{label} 第 {i} 行估算宽 {width:.0f} px，压到两侧 {SIDE_SAFE_PX} px 安全边")
        for p in c.get("prints", []):
            if not 0 <= p["at"] < dur:
                errs.append(f"{label} 的照片 {p['src']} 在第 {p['at']} 帧落下，卡只有 {dur} 帧")
            if not (public / p["src"]).is_file():
                errs.append(f"{label} 引用的 {p['src']} 不在 public 里")
        for x in c.get("sfx", []):
            if not 0 <= x["at"] <= total:
                errs.append(f"{label} 的音效落在第 {x['at']} 帧，超出成片")
    for c in tl.get("callouts", []) + tl.get("inserts", []):
        for x in c.get("sfx", []):
            if not 0 <= x["at"] <= total:
                errs.append(f"{c.get('kind')}（第 {c['from']} 帧）的音效落在第 {x['at']} 帧，超出成片")
    ordered = sorted(cards, key=lambda c: c["from"])
    for a, b in zip(ordered, ordered[1:]):
        if b["from"] < a["from"] + a["dur"]:
            warns.append(f"{a.get('kind')} 卡和 {b.get('kind')} 卡同时在屏：第 {b['from']} 帧起")


def check_tags(tl: dict, errs: list, warns: list | None = None) -> None:
    warns = [] if warns is None else warns
    total = tl["durationInFrames"]
    tags = tl["tags"]
    for g in tags:
        label = f"人名条（第 {g['from']} 帧）"
        if g["from"] < 0 or g["to"] > total or g["to"] <= g["from"]:
            errs.append(f"{label} 帧范围不合法：[{g['from']}, {g['to']})，总长 {total}")
        for c in tl["cards"]:
            overlap = min(g["to"], c["from"] + c["dur"]) - max(g["from"], c["from"])
            if overlap > 0:
                errs.append(f"{label} 和 {c.get('kind')} 卡（第 {c['from']} 帧）同时在屏 {overlap} 帧")
        for c in split_shots(tl["shots"])[1]:
            overlap = min(g["to"], c["from"] + c["dur"]) - max(g["from"], c["from"])
            if overlap > 0:
                errs.append(f"{label} 和插入镜头 {c['id']} 同时在屏 {overlap} 帧：人名条写的是这时不在画面里的人")
        for ins in tl.get("inserts", []):  # a product clip, album or photo covers the frame; the reference card is picture-in-picture
            if ins.get("kind") == "ref":
                continue
            overlap = min(g["to"], ins["to"]) - max(g["from"], ins["from"])
            if overlap > 0:
                errs.append(f"{label} 和 {ins.get('kind')} 插入件（第 {ins['from']} 帧）同时在屏 {overlap} 帧：人名条会压在别的画面上")
        for co in tl.get("callouts", []):
            if co.get("kind") == "equation" and min(g["to"], co["to"]) > max(g["from"], co["from"]):
                warns.append(f"{label} 和顶部算式条（第 {co['from']} 帧）同时在屏：两者都在画面上方，看一眼会不会叠")
    for i, a in enumerate(tags):
        for b in tags[i + 1:]:
            same_spot = a.get("pos", "left") == b.get("pos", "left") and a.get("top") == b.get("top")
            if same_spot and min(a["to"], b["to"]) > max(a["from"], b["from"]):
                errs.append(f"两个人名条叠在同一位置：第 {a['from']} 帧和第 {b['from']} 帧")


CHEST_CALLOUTS = ("stamp", "number", "arrow")


def check_pip(tl: dict, errs: list, warns: list) -> None:
    """The concept reference is a picture-in-picture card in the band between the chest and the caption floor (InterviewLayers PIP).
    Whatever else uses that band while it is up lands on it: stamps, numbers and arrows sit there, any other insert takes the frame,
    and a caption that wraps or a question card grows up into it."""
    inserts = tl.get("inserts", [])
    for ins in inserts:
        if ins.get("kind") != "ref":
            continue
        label = f"参考卡（第 {ins['from']} 帧）"
        if not (ins.get("ref") or {}).get("ar", 0) > 0:
            errs.append(f"{label} 缺图片宽高比 ar")
        for co in tl.get("callouts", []):
            overlap = min(ins["to"], co["to"]) - max(ins["from"], co["from"])
            if co.get("kind") in CHEST_CALLOUTS and overlap > 0:
                errs.append(f"{label} 和 {co['kind']} 讲解图形（第 {co['from']} 帧）同时在屏 {overlap} 帧：两者都在胸口到字幕之间")
        for other in inserts:
            if other is ins:
                continue
            overlap = min(ins["to"], other["to"]) - max(ins["from"], other["from"])
            if overlap > 0 and (other.get("kind") != "ref" or other["from"] > ins["from"]):
                errs.append(f"{label} 和 {other.get('kind')} 插入件（第 {other['from']} 帧）同时在屏 {overlap} 帧")
        for s in tl.get("subs", []):
            if min(ins["to"], s["to"]) <= max(ins["from"], s["from"]):
                continue
            text = "".join(s["text"].split())
            if s.get("q"):
                warns.append(f"{label} 和提问卡（第 {s['from']} 帧）同时在屏：提问卡比答句高，看一眼会不会顶到参考卡")
            elif len(HANZI.findall(text)) > MAX_SUB_HANZI or len(text) > MAX_SUB_CHARS:
                warns.append(f"{label} 在屏时字幕（第 {s['from']} 帧）会折成两行，看一眼会不会顶到参考卡")


def media_seconds(path: Path) -> float | None:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def check_audio(tl: dict, public: Path, before_mix: bool, errs: list, warns: list) -> None:
    rel = tl.get("audio")
    if not rel:
        return
    report = warns if before_mix else errs
    path = public / rel
    if not path.is_file():
        report.append(f"预览音频 {rel} 不在 public 里" + ("" if before_mix else "（第一次混音之前加 --before-mix）"))
        return
    fps, total = tl["fps"], tl["durationInFrames"]
    seconds = media_seconds(path)
    if seconds is None:
        report.append(f"预览音频 {rel} 读不出时长")
    elif abs(seconds - total / fps) > AUDIO_SLACK_FRAMES / fps:
        report.append(f"预览音频 {rel} 长 {seconds:.3f} s，时间线 {total / fps:.3f} s：时间线改过之后还没有重新混音")


def check_artifacts(tl: dict, name: str, project, errs: list, warns: list) -> None:
    """Files build_cut.py writes next to the timeline. A different length here means the timeline and its audio come from different builds."""
    fps, total = tl["fps"], tl["durationInFrames"]
    seconds = total / fps
    tag = project.tag(name, tl["version"])
    for what, path in (("人声清单", project.path("audio") / f"voice-{tag}.json"), ("film.json", project.path("music") / f"film-{tag}.json")):
        if not path.is_file():
            warns.append(f"没有 {what}：{path.name}")
            continue
        duration = json.loads(path.read_text(encoding="utf-8")).get("duration")
        if duration is None or abs(duration - seconds) > 1e-6:
            errs.append(f"{what} {path.name} 时长 {duration}，时间线 {seconds:.3f} s")
    wav = project.path("audio") / f"dialogue-{tag}.wav"
    if not wav.is_file():
        warns.append(f"没有对白轨：{wav.name}")
        return
    with wave.open(str(wav)) as w:
        samples, sr = w.getnframes(), w.getframerate()
    expected = total * sr // fps
    if samples != expected:
        errs.append(f"对白轨 {wav.name} 有 {samples} 个样本，时间线折算应为 {expected}")


def check(tl: dict, name: str, public: Path, project, before_mix: bool, cache: dict) -> tuple:
    errs, warns = [], []
    missing = [k for k in REQUIRED if k not in tl]
    if missing:
        return [f"时间线缺字段：{missing}"], warns
    if project:
        for key, want in (("fps", project.fps), ("width", project.width), ("height", project.height)):
            if tl[key] != want:
                errs.append(f"{key} 是 {tl[key]}，project.json 的 target 是 {want}")
        if tl["version"] != project.version:
            errs.append(f"时间线版本 {tl['version']}，project.json 是 {project.version}")
    check_shots(tl, public, cache, errs)
    check_subs(tl, errs, warns)
    check_cards(tl, public, errs, warns)
    check_tags(tl, errs, warns)
    check_pip(tl, errs, warns)
    check_audio(tl, public, before_mix, errs, warns)
    if project:
        check_artifacts(tl, name, project, errs, warns)
    return errs, warns


def screen_texts(tl: dict):
    """(where, text) for everything a built timeline puts on screen."""
    for i, s in enumerate(tl.get("subs", [])):
        yield f"字幕 {i}（第 {s.get('from')} 帧）", s.get("text", "")
        if s.get("en"):
            yield f"英文字幕 {i}（第 {s.get('from')} 帧）", s["en"]
    for g in tl.get("tags", []):
        label = f"人名条（第 {g.get('from')} 帧）"
        yield label, g.get("name", "")
        yield label, g.get("note", "")
    if tl.get("location"):
        yield "地点条", tl["location"].get("text", "")
    for c in tl.get("callouts", []):
        label = f"{c.get('kind')} 讲解图形（第 {c.get('from')} 帧）"
        for key in ("text", "value", "unit", "label", "src", "dst"):
            if isinstance(c.get(key), str):
                yield label, c[key]
        for st in c.get("steps", []):
            yield label, st.get("text", "")
    for ins in tl.get("inserts", []):
        for key in ("name", "sub", "desc", "credit"):
            if (ins.get("ref") or {}).get(key):
                yield f"参考卡（第 {ins.get('from')} 帧）", ins["ref"][key]
    for c in tl.get("cards", []):
        label = f"{c.get('kind')} 卡（第 {c.get('from')} 帧）"
        for line in c.get("lines", []):
            yield label, line
        for b in c.get("beats", []):
            for p in b.get("parts", []):
                yield label, p.get("text", "")


def check_roster(people: list, timelines: dict, clips: dict | None, errs: list, warns: list) -> None:
    """timelines is every timeline in the project by name. clips is project.json's table, or None when no project is at hand."""
    errs += privacy.roster_errors(people, clips)
    main = timelines.get("main")
    if main is None:
        warns.append("没有主片时间线 main：入片的人没法对人名条")
    for person in people:
        key = person.get("key", "?")
        if person.get("protected"):
            names = privacy.person_names(person)
            for name, tl in timelines.items():
                for where, text in screen_texts(tl):
                    if any(privacy.name_in_text(n, text) for n in names):
                        errs.append(f"受保护的 {key} 的名字出现在时间线 {name} 的{where}")
        elif person.get("in_film") and not person.get("no_tag") and main is not None and not privacy.person_tags(person, main):
            errs.append(f"{key} 标了入片，主片没有 name 或 formal 和 tags[].name 一致的人名条")
    claimed = {person["clip"] for person in people if isinstance(person.get("clip"), str)}
    for clip in clips or {}:
        if clip not in claimed:
            warns.append(f"clips.{clip} 不属于全员表里的任何人")


def run_roster(explicit: Path | None, project, files: list) -> bool:
    """True when the roster check failed."""
    path = explicit or (privacy.roster_file(project) if project else None)
    if path is None:
        return False
    if not path.is_file():
        if explicit:
            print(f"FAIL roster: {path} not found")
            return True
        print(f"WARN 没有全员表，无法查全员覆盖：{path}（模板 assets/templates/roster.example.json）")
        return False
    people = privacy.read_roster(path)
    # Every timeline, not only those named here: a protected name in a film nobody asked about is the same leak.
    timelines = {}
    for f in files + (sorted(project.timelines.glob(TIMELINE_GLOB)) if project else []):
        if f.is_file():
            timelines.setdefault(f.stem, json.loads(f.read_text(encoding="utf-8")))
    errs, warns = [], []
    check_roster(people, timelines, (project.get("clips", {}) or {}) if project else None, errs, warns)
    for w in warns:
        print(f"WARN roster: {w}")
    for e in errs:
        print(f"ERROR roster: {e}")
    print(f"{'FAIL' if errs else 'PASS'} roster: {len(people)} people, {len(errs)} errors, {len(warns)} warnings")
    return bool(errs)


def optional_project(explicit: str | None):
    """The project if one is named or nearby. A named project that cannot load is an error."""
    if not explicit and not os.environ.get("GROUP_FILM_PROJECT"):
        try:
            find_project()
        except SystemExit:
            return None
    return load_project(explicit)


def resolve(items: list, project) -> list:
    if not items:
        if not project:
            raise SystemExit("no timelines given and no project.json found")
        files = sorted(project.timelines.glob(TIMELINE_GLOB))
        if not files:
            raise SystemExit(f"no timelines in {project.timelines}")
        return files
    out = []
    for item in items:
        if item.endswith(".json") or "/" in item:
            out.append(Path(item))
        elif project:
            out.append(project.timelines / f"{item}.json")
        else:
            raise SystemExit(f"'{item}' is a timeline name, which needs project.json; pass a FILE.json instead")
    return out


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("timelines", nargs="*", metavar="NAME|FILE.json", help="default: every timeline in the project")
    ap.add_argument("--public", type=Path, help="Remotion public dir (default: <paths.remotion>/public)")
    ap.add_argument("--before-mix", action="store_true", help="the preview audio does not exist yet: a missing or stale one is only a warning")
    ap.add_argument("--roster", type=Path, metavar="FILE", help="the roster to check (default: roster.json in paths.project, when a project is known)")
    a = ap.parse_args()
    project = optional_project(a.project)
    public = a.public or (project.public if project else None)
    if public is None:
        raise SystemExit("no project.json found: pass --project or --public")
    failed, cache = 0, {}
    files = resolve(a.timelines, project)
    for f in files:
        if not f.is_file():
            print(f"FAIL {f.stem}: {f} not found")
            failed += 1
            continue
        tl = json.loads(f.read_text(encoding="utf-8"))
        errs, warns = check(tl, f.stem, public, project, a.before_mix, cache)
        for w in warns:
            print(f"WARN {f.stem}: {w}")
        for e in errs:
            print(f"ERROR {f.stem}: {e}")
        failed += bool(errs)
        total, fps = tl.get("durationInFrames", 0), tl.get("fps") or 1
        print(f"{'FAIL' if errs else 'PASS'} {f.stem}: {len(tl.get('shots', []))} shots, {len(tl.get('subs', []))} subs, {len(tl.get('tags', []))} tags, "
              f"{len(tl.get('cards', []))} cards, {total} frames ({total / fps:.2f} s), {len(errs)} errors, {len(warns)} warnings")
    if len(files) > 1:
        print(f"{'FAIL' if failed else 'PASS'}: {len(files) - failed} of {len(files)} timelines clean")
    failed += run_roster(a.roster, project, files)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
