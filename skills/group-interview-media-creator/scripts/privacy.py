#!/usr/bin/env python3
"""The one implementation of the per-person privacy gates. Build, cover and QC scripts import it.

Check a project's constraints against an EDL or a design file from the command line:

  "$PY" scripts/privacy.py check work/project/edl-main.json [--project project.json]
  "$PY" scripts/privacy.py frame CLIP_A 41.0 --window 0.2 0.1 0.9 0.625 [--project project.json]
  "$PY" scripts/privacy.py terms "some subtitle text" [--project project.json]

check looks at what build_cut.py looks at: source-time zones, cutaways, stills, freezes, frame regions, photo windows,
title-card prints and on-screen text. A segment with no kind counts as video, so a design file can be checked as it is.

Three configs hold the constraints:

- privacy.json zones: source-time spans. scope "av" (the default) bans picture and sound, "audio" bans sound only.
  A segment's bleep (a word replaced by a tone, the EDL field) clears the part of an audio zone it covers, never an av zone.
- privacy.json reviewed: spans somebody looked at and found harmless, [{"source", "start", "end", "why"}]. No gate reads
  them; build_catalog.py accepts them in place of a zone when it reconciles what was found with what was banned.
- photo-privacy.json boxes and banned: photo regions and whole photos.
- photo-privacy.json frames: regions of a source video over a time span (a sleeve at the frame edge).
- project.json privacy.banned_terms: regexes run over dialogue and on-screen text, as text and as pinyin. The names of
  protected people and organisations belong here: anything on screen that matches stops the build.

The loaders refuse a wrong config and list everything wrong with it at once. A zone on a misspelt source, a scope nobody
reads or a box on a photo name that does not exist would match nothing, which looks exactly like passing. A missing file
stops too: to say nothing is restricted, write {"zones": []} to privacy.json and {} to photo-privacy.json.

A gate pass only means that nothing in these configs was hit. Detectors and these configs both miss
things nobody listed, so the contact sheets and full-resolution frames are still read by eye.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

TOLERANCE_S = 0.02
BLEEP_MIN_S, BLEEP_MAX_S = 0.08, 3.0
DEFAULT_MARGIN = 0.03
DEFAULT_FOCUS = (0.5, 0.45)
SCOPES = ("av", "audio")
REQUIRED_ZONE = ("id", "source", "start", "end", "reason")
REQUIRED_REVIEWED = ("source", "start", "end", "why")
MINIMAL_CONFIG = {"privacy.json": '{"zones": []}', "photo-privacy.json": "{}"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}


# ---------- configs ----------
def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _missing(record: dict, keys) -> list:
    return [k for k in keys if record.get(k) in (None, "")]


def _span_errors(label: str, record: dict, longer_than: float | None = None) -> list:
    """start and end in order. A span no longer than a gate's tolerance can never count as an overlap, so a zone has to be longer than that."""
    start, end = record.get("start"), record.get("end")
    if start is None or end is None:
        return []  # reported as missing
    if not (_number(start) and _number(end)):
        return [f"{label}: start and end must be seconds, got {start!r} and {end!r}"]
    if end < start:
        return [f"{label}: ends at {end} before it starts at {start}"]
    if longer_than is not None and end - start <= longer_than:
        return [f"{label}: {start}-{end} is too short to ever match, the gates ignore overlaps of {longer_than} s or less"]
    return []


def zone_config_errors(data, sources) -> list:
    """Everything wrong with privacy.json."""
    if not isinstance(data, dict) or not isinstance(data.get("zones"), list):
        return [f"must be an object with a zones list; if nothing is restricted, write {MINIMAL_CONFIG['privacy.json']}"]
    errs, seen = [], {}
    for i, z in enumerate(data["zones"]):
        label = f"zones[{i}]"
        if not isinstance(z, dict):
            errs.append(f"{label}: must be an object")
            continue
        label += f" ({z['id']})" if z.get("id") else ""
        if z.get("id") not in (None, ""):
            if z["id"] in seen:  # every gate message names the zone by id, so a repeated one points the reader at the wrong reason
                errs.append(f"{label}: id {z['id']!r} is already used by zones[{seen[z['id']]}]")
            seen.setdefault(z["id"], i)
        missing = _missing(z, REQUIRED_ZONE)
        if missing:
            errs.append(f"{label}: missing {', '.join(missing)}")
        if z.get("source") not in (None, "") and not _named(z["source"], sources):
            errs.append(f"{label}: source {z['source']!r} is not in project.json sources")
        if z.get("scope", "av") not in SCOPES:
            errs.append(f"{label}: scope {z['scope']!r} must be one of {', '.join(SCOPES)}")
        errs += _span_errors(label, z, longer_than=TOLERANCE_S)
    reviewed = data.get("reviewed", [])
    if not isinstance(reviewed, list):
        return errs + ["reviewed: must be a list"]
    for i, r in enumerate(reviewed):
        label = f"reviewed[{i}]"
        if not isinstance(r, dict):
            errs.append(f"{label}: must be an object")
            continue
        missing = _missing(r, REQUIRED_REVIEWED)
        if missing:
            errs.append(f"{label}: missing {', '.join(missing)}")
        if r.get("source") not in (None, "") and not _named(r["source"], sources):
            errs.append(f"{label}: source {r['source']!r} is not in project.json sources")
        errs += _span_errors(label, r)
    return errs


def _named(value, names) -> bool:
    return isinstance(value, str) and value in names


def _box_errors(label: str, entry) -> list:
    if not isinstance(entry, dict):
        return [f"{label}: must be an object with box and kind"]
    errs = [f"{label}: missing {k}" for k in _missing(entry, ("box", "kind"))]
    box = entry.get("box")
    if box is not None and not _valid_box(box):  # pixels, or the corners swapped, would pass the overlap test nowhere or everywhere
        errs.append(f"{label}: box must be normalized [x0, y0, x1, y1] with 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, got {box!r}")
    if "margin" in entry and not (_number(entry["margin"]) and entry["margin"] >= 0):
        errs.append(f"{label}: margin must be a number, zero or more, got {entry['margin']!r}")
    return errs


def _valid_box(box) -> bool:
    if not isinstance(box, (list, tuple)) or len(box) != 4 or not all(_number(v) for v in box):
        return False
    x0, y0, x1, y1 = box
    return 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def _photo_key_errors(label: str, key: str, photos: set, photos_dir) -> list:
    """Gates look a photo up by this exact name, so one that names no file there guards nothing. Compared with a listing: a case-insensitive disk would pass a differently cased name."""
    if Path(key).suffix.lower() in IMAGE_SUFFIXES:
        return [f"{label}: write the photo's name without its extension: {Path(key).stem}"]
    return [] if key in photos else [f"{label}: there is no {key}.jpg in {photos_dir}"]


PHOTO_CONFIG_KEYS = ("margin", "frame_margin", "boxes", "banned", "frames", "note")  # a misspelt boxes would mean no boxes, and every gate would pass
ROSTER_KEYS = ("key", "name", "formal", "role", "source", "in_film", "reason", "clip", "protected", "no_tag", "note")  # a misspelt protected would print a name in the report


def photo_config_errors(cfg, sources, photos_dir) -> list:
    """Everything wrong with photo-privacy.json."""
    if not isinstance(cfg, dict):
        return [f"must be an object; if nothing is restricted, write {MINIMAL_CONFIG['photo-privacy.json']}"]
    errs = [f"{key}: unknown key, so nothing would read it; the keys are {', '.join(PHOTO_CONFIG_KEYS)}" for key in cfg if key not in PHOTO_CONFIG_KEYS]
    tables = {}
    for key in ("boxes", "banned", "frames"):
        tables[key] = cfg.get(key, {})
        if not isinstance(tables[key], dict):
            errs.append(f"{key}: must be an object keyed by {'source' if key == 'frames' else 'photo'} name")
            tables[key] = {}
    for key in ("margin", "frame_margin"):
        if key in cfg and not (_number(cfg[key]) and cfg[key] >= 0):
            errs.append(f"{key}: must be a number, zero or more, got {cfg[key]!r}")
    photos_dir = Path(photos_dir)
    photos = {f.name[:-4] for f in photos_dir.glob("*.jpg")} if photos_dir.is_dir() else set()
    for table in ("boxes", "banned"):
        for name in tables[table]:
            errs += _photo_key_errors(f"{table}.{name}", name, photos, photos_dir)
    for table, names_ok in (("boxes", None), ("frames", sources)):
        for name, entries in tables[table].items():
            if names_ok is not None and not _named(name, names_ok):
                errs.append(f"{table}.{name}: source {name!r} is not in project.json sources")
            if not isinstance(entries, list):
                errs.append(f"{table}.{name}: must be a list")
                continue
            for i, entry in enumerate(entries):
                label = f"{table}.{name}[{i}]"
                errs += _box_errors(label, entry)
                if table == "frames" and isinstance(entry, dict):
                    errs += [f"{label}: missing {k}" for k in _missing(entry, ("start", "end"))]
                    errs += _span_errors(label, entry)
    return errs


def _read_config(project, name: str):
    """The parsed file. No file is not the same as no restrictions, so that has to be stated, in the smallest form the validator below accepts."""
    path = project.path("project") / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"privacy config not found: {path}. Nothing is built without it: start from assets/templates, "
                         f"or if nothing is restricted write {MINIMAL_CONFIG[name]}") from None
    except ValueError as e:
        raise SystemExit(f"{path} is not valid JSON: {e}") from None


def _refuse(project, name: str, errs: list) -> None:
    if errs:
        raise SystemExit(f"{project.path('project') / name} has {len(errs)} error(s), and a wrong privacy config guards nothing:\n  " + "\n  ".join(errs))


def load_privacy(project) -> dict:
    data = _read_config(project, "privacy.json")
    _refuse(project, "privacy.json", zone_config_errors(data, project.sources))
    return data


def load_zones(project) -> list:
    return load_privacy(project)["zones"]


def load_photo_config(project) -> dict:
    cfg = _read_config(project, "photo-privacy.json")
    _refuse(project, "photo-privacy.json", photo_config_errors(cfg, project.sources, project.path("photos")))
    return cfg


# ---------- source-time zones ----------
def bleep_spans(seg: dict) -> list:
    """A segment's bleeps as sorted (from, to) source seconds. bleep_errors says whether they are well formed."""
    return sorted((b["from"], b["to"]) for b in seg.get("bleep") or [] if isinstance(b, dict) and _number(b.get("from")) and _number(b.get("to")))


def uncovered_s(lo: float, hi: float, spans: list) -> float:
    """Seconds of [lo, hi] that no span covers."""
    left, t = 0.0, lo
    for a, b in sorted(spans):
        if b <= t or a >= hi:
            continue
        left += max(0.0, a - t)
        t = max(t, b)
        if t >= hi:
            break
    return left + max(0.0, hi - t)


def bleep_errors(edl: dict) -> list:
    """bleep on a segment: [{"from", "to"}] in source seconds, replaced by a tone in the dialogue. Each one sits inside the
    segment's final span, on a segment that plays its sound, between BLEEP_MIN_S and BLEEP_MAX_S long, apart from the others.
    A bleep outside the span would silence nothing while the subtitles say it did."""
    errs = []
    for s in edl.get("segments", []):
        raw = s.get("bleep")
        if raw in (None, []):
            continue
        sid = s.get("id")
        if s.get("kind", "video") != "video":
            errs.append(f"{sid}: bleep only works on a video segment with sound")
            continue
        if not s.get("audio", True):
            errs.append(f"{sid}: bleep on a segment with audio false, which plays no sound to bleep")
            continue
        if not isinstance(raw, list):
            errs.append(f"{sid}: bleep must be a list of {{\"from\", \"to\"}} in source seconds")
            continue
        for i, b in enumerate(raw):
            label = f"{sid} bleep[{i}]"
            if not isinstance(b, dict) or not (_number(b.get("from")) and _number(b.get("to"))):
                errs.append(f"{label}: must be {{\"from\", \"to\"}} in source seconds, got {b!r}")
                continue
            n = b["to"] - b["from"]
            if not BLEEP_MIN_S <= n <= BLEEP_MAX_S:
                errs.append(f"{label}: {b['from']}-{b['to']} is {n:.3f} s, a bleep is {BLEEP_MIN_S}-{BLEEP_MAX_S} s")
            if b["from"] < s["source_start"] - TOLERANCE_S or b["to"] > s["source_end"] + TOLERANCE_S:
                errs.append(f"{label}: {b['from']:.2f}-{b['to']:.2f} is not inside the segment's span {s['source_start']:.2f}-{s['source_end']:.2f}")
        spans = bleep_spans(s)
        for (a0, a1), (b0, _) in zip(spans, spans[1:]):
            if b0 < a1:
                errs.append(f"{sid}: bleeps {a0:.2f}-{a1:.2f} and {b0:.2f}-... overlap; write them as one")
    return errs


def zone_errors(edl: dict, zones: list, tails: dict, fps: int) -> list:
    """Every video segment against every zone. A crossfade tail counts as picture, so it counts for av zones. A segment that plays no sound cannot break an audio zone,
    and neither can the part of it that a bleep replaces. A bleep never clears an av zone: the picture still plays."""
    errs = []
    for s in edl["segments"]:
        if s.get("kind", "video") != "video":
            continue
        a, b = s["source_start"], s["source_end"]
        b_vis = b + tails.get(s["id"], 0) / fps
        bleeps = bleep_spans(s)
        for z in zones:
            if z["source"] != s["source"]:
                continue
            audio_only = z.get("scope", "av") == "audio"
            if audio_only and not s.get("audio", True):
                continue
            end = b if audio_only else b_vis
            lo, hi = max(a, z["start"]), min(end, z["end"])
            if hi - lo <= TOLERANCE_S:
                continue
            left = uncovered_s(lo, hi, bleeps) if audio_only else hi - lo
            if left > TOLERANCE_S:
                how = f"，哔声没盖住 {left:.2f} s" if audio_only and bleeps and left < hi - lo else ""
                errs.append(f"{s['id']} [{a:.2f}-{end:.2f}] 与禁用区间 {z['id']} [{z['start']:.2f}-{z['end']:.2f}]（{z['reason']}）相交{how}")
    return errs


def picture_zone_hits(zones: list, source: str, a: float, b: float | None = None) -> list:
    """av zones touched by a picture-only use of a source time or span. Audio-only zones do not restrict picture."""
    b = a if b is None else b
    hits = []
    for z in zones:
        if z["source"] != source or z.get("scope", "av") != "av":
            continue
        overlaps = min(b, z["end"]) - max(a, z["start"]) > TOLERANCE_S if b > a else z["start"] - TOLERANCE_S <= a <= z["end"] + TOLERANCE_S
        if overlaps:
            hits.append(z)
    return hits


def picture_errors(edl: dict, zones: list, fps: int) -> list:
    """Cutaways, stills and freeze frames: each one shows picture that the segment's own span does not cover."""
    errs = []
    for s in edl["segments"]:
        if s.get("kind", "video") != "video":
            continue
        uses = []
        for key in ("still", "freeze", "freeze_head"):
            if s.get(key) and "at" in s[key]:
                uses.append((key, s["source"], s[key]["at"], None))
        for i, cw in enumerate(s.get("cutaways", [])):
            n = int(round((cw["to"] - cw["at"]) * fps))
            uses.append((f"cutaway{i}", cw.get("source", s["source"]), cw["from"], cw["from"] + n / fps))
        for label, src, a, b in uses:
            for z in picture_zone_hits(zones, src, a, b):
                span = f"{a:.2f}" if b is None else f"{a:.2f}-{b:.2f}"
                errs.append(f"{s['id']} {label} {src} [{span}] 与禁用区间 {z['id']}（{z['reason']}）相交")
    return errs


# ---------- renderer geometry: must match Film.tsx and CoverSign.tsx ----------
def photo_window(W: int, H: int, focus=(0.5, 0.5), fit: str = "cover", target=(1080, 1920)) -> tuple:
    """objectFit cover: focus is the centre of the visible window. Returns (objectPosition, window at zoom 1.0).
    Zoom on a photo is around its centre, so it only shrinks this window."""
    if fit == "blur-fit":
        return (0.5, 0.5), (0.0, 0.0, 1.0, 1.0)
    fx, fy = focus
    r, R = W / H, target[0] / target[1]
    w = min(1.0, R / r)
    h = min(1.0, r / R)
    px = 0.5 if w >= 1 else min(1.0, max(0.0, (fx - w / 2) / (1 - w)))
    py = 0.5 if h >= 1 else min(1.0, max(0.0, (fy - h / 2) / (1 - h)))
    x0 = px * (1 - w)
    y0 = py * (1 - h)
    return (round(px, 4), round(py, 4)), (round(x0, 4), round(y0, 4), round(x0 + w, 4), round(y0 + h, 4))


def video_window(zoom=(1.0, 1.0), focus=None) -> tuple:
    """Visible part of the 1080x1920 mezzanine under scale(z) with transformOrigin at focus.
    The widest window over the shot is at the smallest zoom, and that is the one that can leak."""
    fx, fy = focus or DEFAULT_FOCUS
    z = min(zoom)
    if z < 1:
        raise SystemExit(f"zoom below 1.0 is not supported: {zoom}")
    return (fx - fx / z, fy - fy / z, fx + (1 - fx) / z, fy + (1 - fy) / z)


def touches(window, box, margin: float) -> bool:
    x0, y0, x1, y1 = window
    a0, b0, a1, b1 = box
    return x0 < a1 + margin and x1 > a0 - margin and y0 < b1 + margin and y1 > b0 - margin


# ---------- photo boxes ----------
def photo_errors(cfg: dict, photo: str, window, label: str = "") -> list:
    """A photo is banned outright, or its visible window touches a box. Each box may carry its own margin:
    faces use the default; large regions such as arms use a small one."""
    prefix = f"{label} " if label else ""
    if photo in cfg.get("banned", {}):
        return [f"{prefix}照片 {photo} 被禁用：{cfg['banned'][photo]}"]
    margin = cfg.get("margin", DEFAULT_MARGIN)
    errs = []
    for b in cfg.get("boxes", {}).get(photo, []):
        if touches(window, b["box"], b.get("margin", margin)):
            errs.append(f"{prefix}照片 {photo} 可见窗口 {tuple(window)} 与 {b['kind']} 框 {b['box']} 相交")
    return errs


def edl_photo_errors(edl: dict, cfg: dict, size_of, target=(1080, 1920)) -> list:
    """Photo segments through their visible window, title-card prints through their crop. size_of(name) gives a photo's (width, height)."""
    errs = []
    for s in edl["segments"]:
        if s.get("kind", "video") == "photo":
            W, H = size_of(s["file"])
            _, window = photo_window(W, H, s.get("focus", (0.5, 0.5)), s.get("fit", "cover"), target)
            errs += photo_errors(cfg, s["file"], window, s["id"])
    for c in edl.get("cards", []):
        for p in c.get("prints", []):
            errs += photo_errors(cfg, p["file"], p["crop"], f"{c.get('kind')}@{c.get('anchor')} print")
    return errs


def photo_size(project, name: str) -> tuple:
    path = project.path("photos") / f"{name}.jpg"
    if not path.is_file():
        raise SystemExit(f"photo not found: {path}")
    from PIL import Image
    with Image.open(path) as im:
        return im.size


# ---------- video frame boxes ----------
def frame_errors(cfg: dict, source: str, t0: float, t1: float, window, label: str = "") -> list:
    """A source region measured over a time span: use the widest extent seen in that span, not one frame's."""
    prefix = f"{label} " if label else ""
    margin = cfg.get("frame_margin", 0.0)
    errs = []
    for b in cfg.get("frames", {}).get(source, []):
        if min(t1, b["end"]) < b["start"] or max(t0, b["start"]) > b["end"]:
            continue
        if touches(window, b["box"], b.get("margin", margin)):
            errs.append(f"{prefix}{source} [{t0:.2f}-{t1:.2f}] 可见窗口 {tuple(round(v, 4) for v in window)} 与 {b['kind']} 区域 {b['box']} 相交")
    return errs


def edl_frame_errors(edl: dict, cfg: dict, fps: int) -> list:
    """Every shot's widest window against the frame regions of its source, cutaways included."""
    errs = []
    if not cfg.get("frames"):
        return errs
    segs = edl["segments"]
    for i, s in enumerate(segs):
        if s.get("kind", "video") != "video":
            continue
        tail = int(segs[i + 1].get("xfade_in", 0)) / fps if i + 1 < len(segs) else 0.0
        win = video_window(s.get("zoom", (1.0, 1.0)), s.get("focus"))
        errs += frame_errors(cfg, s["source"], s["source_start"], s["source_end"] + tail, win, s["id"])
        for key in ("still", "freeze", "freeze_head"):
            if s.get(key) and "at" in s[key]:
                errs += frame_errors(cfg, s["source"], s[key]["at"], s[key]["at"], win, f"{s['id']} {key}")
        for k, cw in enumerate(s.get("cutaways", [])):
            n = (cw["to"] - cw["at"])
            cw_win = video_window(cw.get("zoom", (1.0, 1.0)), cw.get("focus"))
            errs += frame_errors(cfg, cw.get("source", s["source"]), cw["from"], cw["from"] + n, cw_win, f"{s['id']} cutaway{k}")
    return errs


def still_errors(zones: list, cfg: dict, source: str, t: float, window=(0.0, 0.0, 1.0, 1.0), label: str = "") -> list:
    """One frame taken from a video: a cover frame or an end-card frame. Window is the crop that frame will be seen through."""
    prefix = f"{label} " if label else ""
    errs = [f"{prefix}{source} {t:.2f} 落在禁用区间 {z['id']}（{z['reason']}）" for z in picture_zone_hits(zones, source, t)]
    return errs + frame_errors(cfg, source, t, t, window, label)


# ---------- dialogue terms ----------
def term_matchers(project) -> tuple:
    terms = project.get("privacy.banned_terms", {}) or {}
    return [re.compile(x, re.I) for x in terms.get("text", [])], [re.compile(x) for x in terms.get("pinyin", [])]


def term_hits(text: str, matchers: tuple) -> list:
    """Regexes run over the text and over its pinyin, because transcription writes proper nouns as homophones."""
    plain, pinyin = matchers
    hits = [m.group(0) for rx in plain for m in rx.finditer(text)]
    if pinyin:
        from pypinyin import lazy_pinyin
        joined = " ".join(lazy_pinyin(text))
        hits += [m.group(0) for rx in pinyin for m in rx.finditer(joined)]
    return hits


def screen_texts(edl: dict):
    """(where, text) for everything an EDL or a design file puts on screen."""
    for s in edl.get("segments", []):
        for i, cue in enumerate(s.get("subs") or []):
            yield f"{s.get('id')} 字幕 {i}", cue["text"] if isinstance(cue, dict) else cue
            if isinstance(cue, dict) and cue.get("en"):
                yield f"{s.get('id')} 英文字幕 {i}", cue["en"]
        tag = s.get("tag") or {}
        for key in ("name", "note"):
            if tag.get(key):
                yield f"{s.get('id')} 人名条 {key}", tag[key]
    for c in edl.get("cards") or []:
        label = f"{c.get('kind')}@{c.get('anchor')} 字卡"
        for line in c.get("lines") or []:
            yield label, line
        for b in c.get("beats") or []:
            for p in b.get("parts", []):
                yield label, p["text"]
    # lov-interview-media-creator's layers: location tag, explanatory graphics, reference cards
    if (edl.get("location") or {}).get("text"):
        yield "地点条", edl["location"]["text"]
    for c in edl.get("callouts") or []:
        label = f"{c.get('kind')}@{c.get('anchor')} 讲解图形"
        for key in ("text", "value", "unit", "label", "from", "to"):
            if isinstance(c.get(key), str) and c[key]:
                yield label, c[key]
        for st in c.get("steps") or []:
            yield label, st.get("text", "")
    for ins in edl.get("inserts") or []:
        for key in ("name", "sub", "desc", "credit"):
            if (ins.get("ref") or {}).get(key):
                yield f"{ins.get('kind')}@{ins.get('anchor')} 参考卡", ins["ref"][key]
    for key in ("title_card_lines", "end_card_lines"):  # a design file's cards, which build_clips.py makes later
        for line in edl.get(key) or []:
            yield key, line
    if edl.get("stamp_text"):
        yield "stamp_text", edl["stamp_text"]


def screen_text_errors(edl: dict, matchers: tuple) -> list:
    """Banned terms in on-screen text. Transcripts and dialogue are scanned on their own, and a name typed into a subtitle, a tag or a card reaches the frame without passing either."""
    if not any(matchers):
        return []
    errs = []
    for where, text in screen_texts(edl):
        hits = term_hits(text, matchers)
        if hits:
            errs.append(f"{where} 有禁用词 {'、'.join(dict.fromkeys(hits))}：{text}")
    return errs


# ---------- copy on covers, titles and descriptions ----------
REVERSAL = re.compile(r"却是|不是.{1,10}而是|看似.{1,10}(其实|实则)")  # summary lines an author rejected as machine-written; the same pattern as lov-channels-cover's score_hook.py


def copy_problems(text: str, matchers: tuple) -> list:
    """Why a line must not go on a cover, a title or a description. Plain words from the room pass: this checks nothing about hooks or width."""
    problems = [f"反转套话：{m.group(0)}" for m in REVERSAL.finditer(text)]
    return problems + [f"禁用词：{hit}" for hit in term_hits(text, matchers)]


# ---------- roster: who is in the film, and who asked not to be ----------
def roster_file(project) -> Path:
    return project.path("project") / "roster.json"


def read_roster(path) -> list:
    """The people of a roster file. Their fields are checked by roster_errors, whose findings a caller reports beside its own."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit(f"{path} is not valid JSON: {e}") from None
    people = data.get("people") if isinstance(data, dict) else None
    if not isinstance(people, list) or not all(isinstance(person, dict) for person in people):
        raise SystemExit(f"{path}: must be an object whose people is a list of objects, see assets/templates/roster.example.json")
    unknown = sorted(set(data) - {"people", "note"})
    if unknown:
        raise SystemExit(f"{path}: unknown keys {unknown}: only people and note are read")
    return people


def person_names(person: dict) -> list:
    return [person[k] for k in ("name", "formal") if isinstance(person.get(k), str) and person[k].strip()]


def name_in_text(name: str, text: str) -> bool:
    """A person's name as it would read on screen. A Latin name has to stand as a word, or a short one would hit inside longer words.
    Chinese has no word breaks, and subtitles put spaces where commas were, so spaces between its characters do not hide it."""
    if name.isascii():
        words = r"\s*".join(map(re.escape, name.split()))
        return bool(words) and re.search(rf"(?<![a-z0-9]){words}(?![a-z0-9])", text, re.I) is not None
    squashed = "".join(name.split()).casefold()
    return bool(squashed) and squashed in "".join(text.split()).casefold()


def person_tags(person: dict, timeline: dict) -> list:
    """This person's name tags in a built timeline."""
    names = {n.strip() for n in person_names(person)}
    return [g for g in timeline.get("tags", []) if g.get("name", "").strip() in names]


def roster_errors(people: list, clips: dict | None = None) -> list:
    """What is wrong with the roster itself. clips is project.json's table, or None when no project is at hand."""
    errs, seen = [], set()
    for i, person in enumerate(people):
        key = person.get("key")
        label = f"people[{i}]" + (f" ({key})" if key else "")
        errs += [f"{label}: missing {k}" for k in _missing(person, ("key", "name"))]
        errs += [f"{label}: unknown key {k!r}; the keys are {', '.join(ROSTER_KEYS)}" for k in person if k not in ROSTER_KEYS]
        if person.get("no_tag") not in (None, True, False):
            errs.append(f"{label}: no_tag must be true or false")
        if person.get("no_tag") and not person.get("in_film"):
            errs.append(f"{label}: no_tag means in the film without a name tag, and in_film is not true")
        errs += [f"{label}: {k} must be text" for k in ("key", "name", "formal", "clip", "reason") if not isinstance(person.get(k, ""), (str, type(None)))]
        if isinstance(key, str):
            if key in seen:
                errs.append(f"{label}: key is used twice")
            seen.add(key)
        if not isinstance(person.get("in_film"), bool):
            errs.append(f"{label}: in_film must be true or false")
        elif not person["in_film"] and not person.get("reason"):
            errs.append(f"{label}: not in the film, and no reason says why")
        if person.get("protected") not in (None, True, False):
            errs.append(f"{label}: protected must be true or false")
        if person.get("protected") and person.get("in_film"):
            errs.append(f"{label}: protected and in_film cannot both be true")
        if person.get("protected") and person.get("clip"):
            errs.append(f"{label}: protected, and yet has a clip")
        if person.get("clip") and clips is not None and not _named(person["clip"], clips):
            errs.append(f"{label}: clip {person['clip']!r} is not in project.json clips")
        if person.get("protected") and clips:
            errs += [f"{label}: the name is in clips.{clip}.label" for clip, spec in clips.items()
                     if any(name_in_text(n, (spec or {}).get("label", "")) for n in person_names(person))]
    return errs


# ---------- an EDL or a design file, before any build ----------
def edl_errors(edl: dict, zones: list, cfg: dict, project) -> list:
    """Everything build_cut.py checks on an EDL."""
    segs = edl["segments"]
    tails = {s["id"]: (int(segs[i + 1].get("xfade_in", 0)) if i + 1 < len(segs) else 0) for i, s in enumerate(segs)}
    return (bleep_errors(edl) + zone_errors(edl, zones, tails, project.fps) + picture_errors(edl, zones, project.fps) + edl_frame_errors(edl, cfg, project.fps)
            + edl_photo_errors(edl, cfg, lambda name: photo_size(project, name), (project.width, project.height))
            + screen_text_errors(edl, term_matchers(project)))


# ---------- CLI ----------
def main() -> None:
    from project_config import add_project_arg, load_project

    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="every gate build_cut.py runs, on an EDL or design file")
    c.add_argument("edl")
    f = sub.add_parser("frame", help="one source frame, e.g. a cover candidate")
    f.add_argument("source")
    f.add_argument("time", type=float)
    f.add_argument("--window", nargs=4, type=float, default=[0.0, 0.0, 1.0, 1.0])
    t = sub.add_parser("terms", help="banned-term scan on a string")
    t.add_argument("text")
    for command in (c, f, t):  # also after the subcommand, where the usage above writes it; SUPPRESS keeps a value given before it
        command.add_argument("--project", default=argparse.SUPPRESS, help="path to project.json")
    a = ap.parse_args()
    p = load_project(a.project)

    if a.cmd == "terms":
        hits = term_hits(a.text, term_matchers(p))
        print(json.dumps(hits, ensure_ascii=False))
        sys.exit(1 if hits else 0)
    zones, cfg = load_zones(p), load_photo_config(p)
    if a.cmd == "frame":
        if a.source not in p.sources:  # an unknown name matches no zone and no region, which would print OK
            sys.exit(f"source {a.source} is not in project.json sources")
        errs = still_errors(zones, cfg, a.source, a.time, tuple(a.window))
    else:
        if not Path(a.edl).is_file():
            sys.exit(f"EDL not found: {a.edl}")
        errs = edl_errors(json.loads(Path(a.edl).read_text(encoding="utf-8")), zones, cfg, p)
    print("\n".join(errs) if errs else "OK")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
