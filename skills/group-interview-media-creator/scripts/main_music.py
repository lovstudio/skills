#!/usr/bin/env python3
"""Score the main film in acts: rearrange each act's bed by bars to land on the current cut, write the cues, validate, mix.

  "$PY" scripts/main_music.py [--name main] [--plan FILE] [--dry-run] [--project project.json]

The plan (default: music.main_plan, then <paths.project>/music-plan.main.json; template: assets/templates/music-plan.main.example.json)
holds everything about this film. This script resolves anchors, counts bars and writes cues. Anchors name shots and cards rather than
seconds, so after a recut a rerun moves the beds with the film.

Anchors take an optional "plus" in seconds:
  {"t": 12.0}                       film time
  {"shot": ID}                      first frame of a shot
  {"card": KIND}                    first frame of the first card of that kind
  {"card": KIND, "cut": true}       the cut that card sits on: the last shot starting at or before it
  {"first_photo_after": ANCHOR}     first frame of the first photo shot starting after the anchor
  {"film_end": true}                end of the film
  {"quiet": true}, {"chord": true}  where this act's quiet bars or closing chord begin (env points only)

Plan fields: acts, title_lift_db, title_lift_ramp_s (four offsets from the title cut), mix_intent {intent, reason}. Act fields:
  id, track        cue id, and a key in music.tracks
  eq               true puts music.eq_phone on this bed
  start, end       the cue's span
  entry            {"bar": 4, "at": ANCHOR}: the downbeat of that source bar lands on the anchor and the bars before it play from start.
                   Leave it out to begin on the groove's first bar at start. A lead longer than those bars stops the run.
  groove           source bar ranges, taken in order and repeated
  fill_to          how far the bed has to reach, default end: run it past end when the next act crossfades in over this one's tail
  quiet            {"bars": [a, b], "at": ANCHOR, "min_bars_before": 4, "then": [ranges]}: a quiet passage on the bar line nearest the anchor,
                   followed by "then" instead of groove
  ending           {"bars": [a, b], "at": ANCHOR, "max_offset_s"?: s}: a closing chord on the bar line nearest the anchor. Stops the run when it lands
                   further off than max_offset_s, default half a bar. The nearest bar line is never further than that, so set a smaller value for a real limit
  fade_in_s, fade_out_s, tail_fade_s   in seconds; tail_fade_s is where the bed itself runs out and must be above 0
  card_lifts       true lifts the music in this act under beat cards (the card's music_db) and under the title card (title_lift_db)
  env              [{"at": ANCHOR, "db": 5}, ...]: envelope points. [0, 0] is added for you; write the last point at the cue's end
  rationale        why this music here: goes into the bed plan and the cue. No names: cues-*.json stays out of the deliverables, but it is a working file that gets passed around
  mix_note         optional, appended to the cue's rationale only
Rationale and mix_note may use {start} {end} {entry} {quiet} {chord} {total} {next_start}, such as "{start:.1f}-{end:.1f}", and stay true after a recut.

--dry-run prints the bars and cues and writes nothing. Otherwise writes, under <paths.music>/<version>/: bed-<name>-<n>.json and .wav, sfx-<name>.wav,
tracks-<name>.json, cues-<name>.json, cue-check-<name>.json, smr-<name>.json; the mix in <paths.audio>/mix-<version>-<name>/, with voice.sha256 naming the voice list
that went in, for render_film.py; and <remotion>/public/audio/preview-<version>-<name>.m4a. Every file goes through a temporary name, so a cache entry that is a link
into another project is replaced and never written through. validate_cues.py runs on the music alone, before the effects track joins, and an ERROR stops the run.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np

import privacy
from project_config import add_project_arg, load_project, replacing, run_with_report, validate_key, write_text

# Generated tracks often keep nearly all their energy under 300 Hz. On a phone speaker that leaves the midrange at -24 to -29 dB, and the title card,
# held frames and the ending, where nothing else plays, come out close to silent. This cuts under 70 Hz, drops 6 dB at 150 Hz and adds 6 dB at 450 Hz,
# which leaves full-range loudness about where it was. Put it only on beds that need it: a piano with its own midrange masked a line once it had this too.
DEFAULT_EQ_PHONE = "highpass=f=70:poles=2,lowshelf=f=150:g=-6:t=s:w=0.8,equalizer=f=450:t=q:w=0.8:g=6"
# Offsets from the title cut: up just before it, down as the card goes.
DEFAULT_TITLE_RAMP_S = [-0.1, 0.05, 2.7, 3.1]
BEAT_LIFT_RAMP_S = (-0.06, 0.04, -0.06, 0.02)
INTO_TITLE_S = 0.2  # a beat card this close to the title cut hands its lift straight to the title instead of dropping for an instant
DEFAULT_MIX_INTENT = {"intent": "clear", "reason": "对白都是信息句，音乐让开"}
ANCHOR_KINDS = ("t", "shot", "card", "first_photo_after", "film_end", "quiet", "chord")
PLAN_FIELDS = {"note", "acts", "title_lift_db", "title_lift_ramp_s", "mix_intent", "silences"}
ACT_REQUIRED = ("id", "track", "start", "end", "groove", "fade_in_s", "fade_out_s", "tail_fade_s", "rationale")
ACT_OPTIONAL = {"note", "eq", "entry", "fill_to", "quiet", "ending", "card_lifts", "env", "mix_note", "xfade_beats"}


def run(cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        raise SystemExit(f"FAILED {' '.join(map(str, cmd))[:200]}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r.stdout


def read_json(path, what):
    if not path.is_file():
        raise SystemExit(f"{what} not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


# ---------- anchors ----------
def first_card_from(tl, kind):
    for c in tl["cards"]:
        if c["kind"] == kind:
            return c["from"]
    raise SystemExit(f"anchor: this timeline has no '{kind}' card")


def cut_before_frame(tl, frame):
    return max(s["from"] for s in tl["shots"] if s["from"] <= frame)


def first_photo_after(tl, t):
    fps = tl["fps"]
    for s in tl["shots"]:
        if s["kind"] == "photo" and s["from"] / fps > t:
            return s["from"] / fps
    raise SystemExit(f"anchor: no photo shot after {t:.2f} s")


def resolve(tl, anchor, marks=None):
    """An anchor to film seconds. marks holds the current act's bar-derived positions, for the anchors that depend on them."""
    kinds = [k for k in ANCHOR_KINDS if k in anchor] if isinstance(anchor, dict) else []
    if len(kinds) != 1:
        raise SystemExit(f"anchor needs exactly one of {', '.join(ANCHOR_KINDS)}: {anchor}")
    kind = kinds[0]
    fps = tl["fps"]
    if kind == "t":
        base = float(anchor["t"])
    elif kind == "shot":
        shot = next((s for s in tl["shots"] if s["id"] == anchor["shot"]), None)
        if shot is None:
            raise SystemExit(f"anchor: '{anchor['shot']}' is not a shot of this timeline")
        base = shot["from"] / fps
    elif kind == "card":
        frame = first_card_from(tl, anchor["card"])
        base = (cut_before_frame(tl, frame) if anchor.get("cut") else frame) / fps
    elif kind == "first_photo_after":
        base = first_photo_after(tl, resolve(tl, anchor["first_photo_after"], marks))
    elif kind == "film_end":
        base = tl["durationInFrames"] / fps
    else:
        if not marks or marks.get(kind) is None:
            raise SystemExit(f"anchor: {{'{kind}': true}} is used in an act that has no {kind} passage, or before it is known")
        base = marks[kind]
    return base + anchor.get("plus", 0)


# ---------- bars ----------
def bar_seconds(track):
    return 60.0 / track["bpm"] * track.get("beats_per_bar", 4)


def fill_bars(groove, n):
    """n bars taken in order from the groove's bar ranges, starting over when they run out."""
    if n > 0 and not any(b > a for a, b in groove):
        raise SystemExit(f"groove holds no bars: {groove}")
    out, need = [], n
    while need > 0:
        for a, b in groove:
            take = min(b - a, need)
            if take > 0:
                out.append([a, a + take])
                need -= take
            if need <= 0:
                break
    return out


def lead_in_piece(entry_bar, lead_s, bar, label):
    """The source bars that play before the entry. They run out at entry_bar, so its downbeat lands lead_s after the bed starts."""
    head = entry_bar - lead_s / bar
    if head < -1e-9:
        raise SystemExit(f"{label}: the entry comes {lead_s:.2f} s into the act, and the track has only {entry_bar * bar:.2f} s ({entry_bar} bars) before that bar. "
                         "Move the anchor, or enter on a later bar.")
    return [max(0.0, round(head, 4)), entry_bar]


def plan_bars(tl, act, bar):
    """The bars of one act and where they land. Returns pieces, bed seconds, and start, end, entry, quiet and chord in film seconds (quiet and chord may be None).

    Lengths are counted from the entry. Every count rounds to a whole bar, so anything that lands on a bar line lands off its anchor by up to half a bar:
    the offsets go in the report for the ear to judge."""
    start, end = resolve(tl, act["start"]), resolve(tl, act["end"])
    if end <= start:
        raise SystemExit(f"{act['id']}: end {end:.2f} is not after start {start:.2f}")
    report = {"id": act["id"], "start": round(start, 2), "end": round(end, 2)}
    pieces, entry = [], start
    if act.get("entry"):
        entry = resolve(tl, act["entry"]["at"]) if act["entry"].get("at") else start
        if entry < start:
            raise SystemExit(f"{act['id']}: entry at {entry:.2f} comes before the act's start at {start:.2f}")
        if entry > start:
            pieces.append(lead_in_piece(act["entry"]["bar"], entry - start, bar, act["id"]))
        report["entry"] = round(entry, 2)

    source, bars_done, quiet_at, chord = act["groove"], 0, None, None
    if act.get("quiet"):
        q = act["quiet"]
        target = resolve(tl, q["at"])
        before = max(q.get("min_bars_before", 4), round((target - entry) / bar))
        pieces += fill_bars(act["groove"], before) + [list(q["bars"])]
        bars_done = before + (q["bars"][1] - q["bars"][0])
        quiet_at = entry + before * bar
        report.update(quiet_at=round(quiet_at, 2), quiet_offset_s=round(quiet_at - target, 2))
        source = q["then"]
    if act.get("ending"):
        target = resolve(tl, act["ending"]["at"])
        n = round((target - entry - bars_done * bar) / bar)
        if n < 0:
            raise SystemExit(f"{act['id']}: the closing chord's anchor at {target:.2f} s comes before the bars laid so far end")
        pieces += fill_bars(source, n) + [list(act["ending"]["bars"])]
        chord = entry + (bars_done + n) * bar
        report.update(chord_at=round(chord, 2), chord_offset_s=round(chord - target, 2))
        limit = act["ending"].get("max_offset_s", bar / 2)
        if abs(chord - target) > limit:
            raise SystemExit(json.dumps({**report, "error": f"the closing chord lands over {limit:.2f} s from its anchor: change that shot's length and run again"}, ensure_ascii=False))
        seconds = round(end - start, 3)
    else:
        n = math.ceil((resolve(tl, act.get("fill_to", act["end"])) - (entry + bars_done * bar)) / bar)
        if n > 0:
            pieces += fill_bars(source, n)
        seconds = round(entry - start + (bars_done + max(n, 0)) * bar, 3)
    report.update(pieces=pieces, duration=seconds)
    return {"pieces": pieces, "seconds": seconds, "start": start, "end": end, "entry": entry, "quiet": quiet_at, "chord": chord, "report": report}


def card_lift_points(tl, start, end, title_db, title_ramp):
    """Envelope points for one act from the timeline's cards. Beat cards hold still with no voice under them and the title card has only music, so the score comes up to carry them."""
    fps = tl["fps"]
    has_title = any(c["kind"] == "title" for c in tl["cards"])
    t_title = cut_before_frame(tl, first_card_from(tl, "title")) / fps if has_title else None
    points, into_title = [], 0
    up0, up1, down0, down1 = BEAT_LIFT_RAMP_S
    for c in sorted((c for c in tl["cards"] if c["kind"] == "beat" and c.get("musicDb")), key=lambda c: c["from"]):
        a0, a1 = c["from"] / fps, (c["from"] + c["dur"]) / fps
        if not start <= a0 < end:
            continue
        points += [[round(a0 - start + up0, 2), 0], [round(a0 - start + up1, 2), c["musicDb"]]]
        if t_title is not None and abs(a1 - t_title) < INTO_TITLE_S:
            into_title = c["musicDb"]
        else:
            points += [[round(a1 - start + down0, 2), c["musicDb"]], [round(a1 - start + down1, 2), 0]]
    if title_db and t_title is not None and start <= t_title < end:
        r0, r1, r2, r3 = (round(t_title - start + r, 2) for r in title_ramp)
        points += [[r0, into_title], [r1, title_db], [r2, title_db], [r3, 0]]
    return points


def text_with(template, values, act_id):
    try:
        return template.format(**values)
    except KeyError as e:
        raise SystemExit(f"{act_id}: rationale uses {e}, and this act has only {', '.join(sorted(values))}") from None
    except (ValueError, IndexError) as e:
        raise SystemExit(f"{act_id}: rationale is not a valid format string ({e}): write a literal brace as {{{{ or }}}}") from None


def check_plan(plan, tracks):
    unknown = set(plan) - PLAN_FIELDS
    if unknown:
        raise SystemExit(f"music plan: unknown fields {sorted(unknown)}")
    if not plan.get("acts"):
        raise SystemExit("music plan: acts is empty")
    ids = [act.get("id") for act in plan["acts"]]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"music plan: act ids must differ: {ids}")
    for act in plan["acts"]:
        missing = [k for k in ACT_REQUIRED if k not in act]
        if missing:
            raise SystemExit(f"music plan: act {act.get('id', '?')} is missing {', '.join(missing)}")
        unknown = set(act) - set(ACT_REQUIRED) - ACT_OPTIONAL
        if unknown:  # a misspelt "ending" would quietly become a bed with no closing chord
            raise SystemExit(f"music plan: act {act['id']} has unknown fields {sorted(unknown)}")
        if act["track"] not in tracks:
            raise SystemExit(f"music plan: act {act['id']} asks for track '{act['track']}', and music.tracks has {' '.join(sorted(tracks))}")
        if act["tail_fade_s"] <= 0:
            raise SystemExit(f"music plan: act {act['id']}: tail_fade_s must be above 0")
        if act.get("entry") and "bar" not in act["entry"]:
            raise SystemExit(f"music plan: act {act['id']}: entry needs bar")
        for point in act.get("env", []):
            if "at" not in point or "db" not in point:
                raise SystemExit(f"music plan: act {act['id']}: an env point needs at and db: {point}")
        for section, fields in (("quiet", ("bars", "at", "then")), ("ending", ("bars", "at"))):
            lacking = [f for f in fields if act.get(section) and f not in act[section]]
            if lacking:
                raise SystemExit(f"music plan: act {act['id']}: {section} needs {', '.join(lacking)}")


def film_plan(tl, plan, tracks, eq):
    """Beds, cues and a report for the whole film, with nothing written: when a bar gate fires, no file has changed yet."""
    check_plan(plan, tracks)
    fps = tl["fps"]
    total = tl["durationInFrames"] / fps
    laid = []
    for act in plan["acts"]:
        laid.append(plan_bars(tl, act, bar_seconds(tracks[act["track"]])))
    title_ramp = plan.get("title_lift_ramp_s", DEFAULT_TITLE_RAMP_S)
    beds, cues = [], []
    for i, (act, a) in enumerate(zip(plan["acts"], laid)):
        track = tracks[act["track"]]
        marks = {"quiet": a["quiet"], "chord": a["chord"]}
        values = {"start": a["start"], "end": a["end"], "entry": a["entry"], "total": total, "next_start": laid[i + 1]["start"] if i + 1 < len(laid) else total,
                  **{k: v for k, v in marks.items() if v is not None}}
        why = text_with(act["rationale"], values, act["id"])
        bed = {"track": os.path.expandvars(os.path.expanduser(track["file"])), "bpm": track["bpm"], "phase": track["phase"], "beats_per_bar": track.get("beats_per_bar", 4),
               "pieces": a["pieces"], "xfade_beats": act.get("xfade_beats", 1), "duration": a["seconds"], "tail_fade": act["tail_fade_s"], "rationale": why}
        if act.get("eq"):
            bed["eq"] = eq
        beds.append(bed)
        env = [[0, 0]]
        if act.get("card_lifts"):
            env += card_lift_points(tl, a["start"], a["end"], plan.get("title_lift_db"), title_ramp)
        env += [[round(resolve(tl, p["at"], marks) - a["start"], 2), p["db"]] for p in act.get("env", [])]
        env.sort(key=lambda p: p[0])
        note = text_with(act["mix_note"], values, act["id"]) if act.get("mix_note") else ""
        cues.append({"id": act["id"], "track": f"bed{chr(ord('A') + i)}", "track_in": 0.0, "at": round(a["start"], 3), "dur": round(a["end"] - a["start"], 3),
                     "level_db": 0, "level_ref": "track", "fade_in": act["fade_in_s"], "fade_out": act["fade_out_s"], "env": env,
                     "rationale": f"{why}；{note}" if note else why})
    intent = plan.get("mix_intent", DEFAULT_MIX_INTENT)
    # Designed music-free spans, e.g. a lov-logo-sting outro that carries its own sound: [{"from": anchor, "to": anchor, "reason"}]
    silences = []
    for sil in plan.get("silences", []):
        if not sil.get("reason"):
            raise SystemExit("music plan: every silence needs a reason")
        silences.append({"t0": round(resolve(tl, sil["from"]), 3), "t1": round(resolve(tl, sil["to"]), 3), "reason": sil["reason"]})
    sheet = {"level_ref": "track", "cues": cues, "silences": silences,
             "mix_intents": [{"t0": 0, "t1": round(total, 3), "intent": intent["intent"], "reason": intent.get("reason", "")}]}
    return beds, sheet, {"total": round(total, 2), "acts": [a["report"] for a in laid]}


# ---------- sound effects ----------
def sfx_events(tl):
    """Every effect on the timeline: cards, and lov-interview-media-creator's layers (callouts, inserts), all at film frames."""
    return [x for c in tl["cards"] + tl.get("callouts", []) + tl.get("inserts", []) for x in c.get("sfx", [])]


def build_sfx(project, tl, out):
    """Lay the cards' effects at their frames on one stereo track as long as the film. Their levels are peak dBFS before the mix: the track joins the music bus and is mastered with it."""
    manifest_file = project.file_at("sfx.manifest") or project.path("music") / "sfx" / "manifest.json"
    manifest = read_json(manifest_file, "sfx manifest (run prep_sfx.py)")
    fps, sr = tl["fps"], project.sr
    buf = np.zeros((int(tl["durationInFrames"] / fps * sr) + 2 * sr, 2), np.float32)  # 2 s spare: the last hit's tail may run past the end before the mix trims it
    events = []
    for x in sfx_events(tl):
        if x["name"] not in manifest:
            raise SystemExit(f"sfx '{x['name']}' is not in {manifest_file}: add it to sfx.items and run prep_sfx.py")
        m = manifest[x["name"]]
        raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(manifest_file.parent / m["file"]), "-f", "f32le", "-ac", "2", "-ar", str(sr), "-"],
                             capture_output=True, check=True).stdout
        y = np.frombuffer(raw, np.float32).reshape(-1, 2)
        t = x["at"] / fps
        i = max(0, int(round((t - m["t_hit"]) * sr)))
        buf[i:i + len(y)] += y * 10 ** (x["db"] / 20)
        events.append({"name": x["name"], "t": round(t, 3), "db": x["db"]})
    with replacing(out) as tmp:
        p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "-", "-c:a", "pcm_s24le", str(tmp)],
                           input=buf.astype(np.float32).tobytes(), capture_output=True)
        if p.returncode:
            raise SystemExit(f"cannot write {out}:\n{p.stderr.decode('utf-8', 'replace')[-800:]}")
    return sorted(events, key=lambda e: e["t"])


# ---------- main ----------
def main():
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("--name", default="main", help="timeline name (default main)")
    ap.add_argument("--plan", help="music plan (default: music.main_plan, then <paths.project>/music-plan.main.json)")
    ap.add_argument("--dry-run", action="store_true", help="print the bars and cues, write nothing")
    a = ap.parse_args()
    project = load_project(a.project)
    name = validate_key(a.name)
    tl = read_json(project.timelines / f"{name}.json", "timeline")
    plan_file = Path(a.plan) if a.plan else project.file_at("music.main_plan") or project.path("project") / "music-plan.main.json"
    plan = read_json(plan_file, "music plan")
    tracks = project.get("music.tracks") or {}
    beds, sheet, report = film_plan(tl, plan, tracks, project.get("music.eq_phone", DEFAULT_EQ_PHONE))
    hits = sorted({hit for cue in sheet["cues"] for hit in privacy.term_hits(cue["rationale"], privacy.term_matchers(project))})
    if hits:
        sys.exit(f"PRIVACY GATE FAILED: the plan's rationale has banned terms, and it goes into cues-{name}.json: {' '.join(hits)}")
    if a.dry_run:
        print(json.dumps({**report, **sheet}, ensure_ascii=False, indent=1))
        return

    for act in plan["acts"]:
        audio_file = project.root / os.path.expandvars(os.path.expanduser(tracks[act["track"]]["file"]))
        if not audio_file.is_file():
            raise SystemExit(f"music track not found: {audio_file}")
    version = tl.get("version") or project.version
    tag = project.tag(name, version)
    voice = project.path("audio") / f"voice-{tag}.json"
    if not voice.is_file():  # before the beds, which take the longest; the mix is what needs it
        raise SystemExit(f"voice list not found: {voice} (run build_cut.py first)")
    mdir = project.path("music") / version
    mdir.mkdir(parents=True, exist_ok=True)
    sfx_wav = mdir / f"sfx-{name}.wav" if sfx_events(tl) else None
    if sfx_wav:  # first, because the beds take the longest and an unlisted effect should not wait for them
        report["sfx"] = build_sfx(project, tl, sfx_wav)
    keyed = []
    for i, bed in enumerate(beds, 1):
        bed_json, bed_wav = mdir / f"bed-{name}-{i}.json", mdir / f"bed-{name}-{i}.wav"
        write_text(bed_json, json.dumps(bed, ensure_ascii=False))
        run([project.python, project.script("music_bed.py"), bed_json, bed_wav], cwd=project.root)  # a relative track path in the plan is project-relative
        keyed.append((sheet["cues"][i - 1]["track"], bed_wav))
    cues_file, tracks_file = mdir / f"cues-{name}.json", mdir / f"tracks-{name}.json"
    write_text(cues_file, json.dumps(sheet, ensure_ascii=False, indent=1))
    if sfx_wav:
        keyed.append(("sfx", sfx_wav))
    with replacing(tracks_file) as tracks_tmp, replacing(mdir / f"tracks-{name}.md") as summary_tmp:
        run([project.python, project.mc_script("bgm_tracks.py"), *[arg for key, wav in keyed for arg in ("--track", f"{key}={wav}")],
             *[arg for key, _ in keyed for arg in ("--instrumental", key)], "--output", tracks_tmp, "--summary", summary_tmp])
    chk = run_with_report([project.python, project.mc_script("validate_cues.py"), "--cues", cues_file, "--tracks", tracks_file,
                           "--film", project.path("music") / f"film-{tag}.json", "--preset", "narrative", "--json"], mdir / f"cue-check-{name}.json")
    lines = chk.stdout.strip().splitlines()
    report["validate_cues"] = (lines or [""])[-1][:300]
    if chk.returncode:
        raise SystemExit(json.dumps({**report, "error": "validate_cues failed", "errors": [l for l in lines if l.startswith("ERROR")], "stderr": chk.stderr[-800:]}, ensure_ascii=False))
    warnings = [l for l in lines if l.startswith("WARN")]  # each one needs a written reason or a fix, so they must not vanish into the JSON
    if warnings:
        print(f"{tag} cue check:\n  " + "\n  ".join(warnings), file=sys.stderr, flush=True)
    if sfx_wav:
        # Added after validation, which is about the music alone. gain_db 0: the levels are already set in the track, so no loudness matching.
        sheet["cues"].append({"id": "sfx", "track": "sfx", "track_in": 0.0, "at": 0.0, "dur": round(tl["durationInFrames"] / tl["fps"], 3), "gain_db": 0, "fade_in": 0, "fade_out": 0,
                              "rationale": "字卡与快门的音效轨，落点写在 EDL 卡片的 sfx 里"})
        write_text(cues_file, json.dumps(sheet, ensure_ascii=False, indent=1))
    mix_dir = project.path("audio") / f"mix-{tag}"
    project.score_mix(voice, cues_file, tracks_file, mix_dir)
    smr_file = mdir / f"smr-{name}.json"
    smr = run_with_report([project.python, project.mc_script("smr_check.py"), "--voice", voice, "--cues", cues_file, "--tracks", tracks_file, "--output"], smr_file)
    if smr.returncode:
        raise SystemExit(f"FAILED smr_check.py on {tag}, report in {smr_file}\n{smr.stdout[-1500:]}\n{smr.stderr[-1500:]}")
    project.write_preview(mix_dir / "final-mix.wav", tag)
    final = read_json(mix_dir / "mix-report.json", "mix report")["final"]
    report.update(I=final["I"], TP=final["TP"], smr=smr.stdout.strip().splitlines()[-1][:120])
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
