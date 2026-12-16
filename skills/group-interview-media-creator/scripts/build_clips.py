#!/usr/bin/env python3
"""Single-guest shorts in batch: design file to EDL, two builds to fit the music's bars, music bed, mix, preview audio.

  "$PY" scripts/build_clips.py KEY [KEY ...] [--plan-only] [--no-render] [--asr-cache-only] [--strict-asr] [--workers N] [--project project.json]

Reads <paths.clips>/<KEY>.design.json (template: assets/templates/design.example.json) and music.tracks in project.json. Writes
<paths.clips>/<KEY>.edl.json, <paths.music>/<version>/clip-<KEY>/, <paths.audio>/mix-<version>-<KEY>/ (voice.sha256 in there names the voice list
that went into the mix, for render_film.py) and <remotion>/public/audio/preview-<version>-<KEY>.m4a, plus what build_cut.py writes for the timeline <KEY>.
Every file goes through a temporary name, so a cache entry that is a link into another project is replaced and never written through. The result line carries
build_cut.py's asr_failures, asr_empty and asr_mismatch.

Music. The track's intro sits under the hook, and the first groove bar lands on the cut where the title card appears. The closing
chord starts on the first bar line near the end still, whose length follows so that the chord rings for about music.end_ring_s.
That takes the cut's real positions, hence two builds: the first finds them, the second carries the fitted end still. A hook
longer than the intro stops the run, because the groove could not reach that cut. validate_cues.py runs after the mix, and an ERROR
stops the run before the preview audio is made.

End still. The design's end_photo wins. Otherwise end_frame, or else cover_frame, is rendered with the film's own grade and retouch,
once it has passed the privacy gates. Going into a still of the guest is a hard cut by default: it shares the last shot's camera but
not the pose, and a crossfade shows two faces. An end_photo crossfades over 12 frames. end_xfade overrides either.

--plan-only writes the EDL, bed.json and cues.json, plus what build_cut.py writes, and skips every audio step. No windows are rendered.
An end still that is missing is still rendered, because the build reads that file.

music.tracks.<id> in project.json: file (relative to project.json), bpm and phase (from beat_grid.py), beats_per_bar (default 4),
intro_end_bar (default 4), groove (source bar ranges), ending (the closing chord's bar range), and optionally ring_s, a shorter ring for a
track with a stray note after its chord, which a longer ring would cut inside the tail fade, and eq (default true): false leaves music.eq_phone off this
track's bed, for one with enough midrange of its own. music.default_track, music.end_ring_s (default 4 s) and music.eq_phone are optional.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys

sys.dont_write_bytecode = True

import privacy
from project_config import add_project_arg, load_project, replacing, run_with_report, validate_key, write_text

DEFAULT_RING_S = 4.0
DEFAULT_INTRO_END_BAR = 4
DEFAULT_TITLE_LINES = ["{series}", "{name}", "{issue} · {date_label} · {place}"]
# Generated tracks often keep their energy under 300 Hz, which a phone speaker cannot play. See main_music.py.
DEFAULT_EQ_PHONE = "highpass=f=70:poles=2,lowshelf=f=150:g=-6:t=s:w=0.8,equalizer=f=450:t=q:w=0.8:g=6"
END_FOCUS = [0.5, 0.45]
TITLE_TAG_OFFSET_S = 3.0  # the title card already shows the name: the name tag waits until the card is gone
TITLE_TAG_HOLD_S = 3.0
TITLE_TAG_MIN_S = 1.0  # less than this left in the anchor after the card would be a flash, not a name tag
FIRST_PASS_END = (4.0, 0.4)  # placeholders: the first build only needs positions before the end still
CHORD_BEFORE_END_S = 0.8  # the chord may start this far ahead of the end still: otherwise a still just past a bar line would wait a whole bar for it
MIN_GROOVE_BARS = 2
END_MAX_S = 7.0
END_MIN_S = 3.5
END_CARD_OFFSET_S = (0.3, 1.6)
TAIL_FADE_S = 1.5
END_LIFT_DB = 3.0  # no dialogue over the end still: the music can come up
DUCK_RAMP_S = 0.3


def run(cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        raise SystemExit(f"FAILED {' '.join(map(str, cmd))[:200]}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r


def read_json(path, what):
    if not path.is_file():
        raise SystemExit(f"{what} not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_design(project, key):
    d = read_json(project.path("clips") / f"{key}.design.json", "design file")
    missing = [k for k in ("title", "segments", "title_card_anchor", "end_card_lines") if k not in d]
    if not (d.get("end_photo") or d.get("end_frame") or d.get("cover_frame")):
        missing.append("end_photo, end_frame or cover_frame")
    if missing:
        raise SystemExit(f"{key}.design.json: missing {', '.join(missing)}")
    if d["title_card_anchor"] not in {s["id"] for s in d["segments"]}:
        raise SystemExit(f"{key}.design.json: title_card_anchor '{d['title_card_anchor']}' is not one of its segments")
    return d


def load_track(project, key, design):
    tracks = project.get("music.tracks") or {}
    if not tracks:
        raise SystemExit("project.json: music.tracks is empty. Measure each track with beat_grid.py and register it there.")
    name = design.get("music") or project.get("music.default_track") or next(iter(tracks))
    if name not in tracks:
        raise SystemExit(f"{key}: the design asks for music '{name}', and music.tracks has {' '.join(sorted(tracks))}")
    missing = [k for k in ("file", "bpm", "phase", "groove", "ending") if k not in tracks[name]]
    if missing:
        raise SystemExit(f"project.json: music.tracks.{name} is missing {', '.join(missing)}")
    if not isinstance(tracks[name].get("eq", True), bool):  # a quoted "false" would be truthy and leave the compensation on
        raise SystemExit(f"project.json: music.tracks.{name}.eq must be true or false: {tracks[name]['eq']!r}")
    return tracks[name]


def bar_seconds(track):
    return 60.0 / track["bpm"] * track.get("beats_per_bar", 4)


def track_file(track):
    return os.path.expandvars(os.path.expanduser(track["file"]))


def guest_name(design):
    """The first name tag, not counting off-screen voice labels; failing that, the last line of the design's title card."""
    name = next((s["tag"]["name"] for s in design["segments"] if s.get("tag") and s["tag"].get("style") != "voice"), None)
    if name is None:
        if not design.get("title_card_lines"):
            raise SystemExit(f"{design['title']}: no segment has a name tag and there are no title_card_lines, so this clip has no guest name")
        name = design["title_card_lines"][-1]
    return name


def title_lines(project, name):
    values = {**(project.get("brand") or {}), "name": name}
    try:
        return [line.format(**values) for line in project.get("cards.clip_title_lines", DEFAULT_TITLE_LINES)]
    except KeyError as e:
        raise SystemExit(f"project.json: cards.clip_title_lines uses {e}, which brand does not define") from None


def end_still(project, key, design, zones, photo_cfg):
    """The end still as (photo name, focus, reason). A frame from a video is gated first: it never passes through build_cut.py's source-time checks."""
    if design.get("end_photo"):
        photo = design["end_photo"]
        return photo["file"], photo.get("focus", END_FOCUS), photo.get("why", "片尾：设计稿指定照片")
    frame = design.get("end_frame") or design["cover_frame"]
    want = {"source": frame["source"], "time": float(frame["time"])}
    errs = privacy.still_errors(zones, photo_cfg, want["source"], want["time"], label=f"{key} end still")
    if errs:
        sys.exit("PRIVACY GATE FAILED:\n  " + "\n  ".join(errs))
    stem = f"clipend-{key}"
    jpg = project.path("photos") / f"{stem}.jpg"
    meta = jpg.with_suffix(".json")
    if not jpg.exists() or not meta.exists() or json.loads(meta.read_text(encoding="utf-8")) != want:
        clip = project.path("covers") / f"{stem}.mp4"
        clip.parent.mkdir(parents=True, exist_ok=True)
        jpg.parent.mkdir(parents=True, exist_ok=True)
        run([project.python, project.script("render_segment.py"), want["source"], f"{want['time']:.3f}", "0.2", clip, "--project", project.file])
        with replacing(jpg) as tmp:
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", clip, "-frames:v", "1", "-q:v", "2", tmp])
        write_text(meta, json.dumps(want))
        (project.public / "photos" / f"{stem}.jpg").unlink(missing_ok=True)  # build_cut.py copies only when missing, so a new frame needs the old copy gone
    return stem, END_FOCUS, f"片尾：嘉宾本人静帧（{want['source']} {want['time']}）"


def make_edl(project, key, design, name, still, end_dur, end_offset):
    segs = []
    anchor = design["title_card_anchor"]
    for s in design["segments"]:
        s = dict(s)
        s["kind"] = "video"
        s.setdefault("intent", "clear")  # single-guest dialogue is information, so the music makes way unless a line says otherwise
        s.setdefault("audio", True)
        if s.get("tag") and s["tag"].get("style") != "voice" and s["id"] == anchor:
            s["tag"] = {**s["tag"], "offset": TITLE_TAG_OFFSET_S, "hold": min(TITLE_TAG_HOLD_S, s["tag"].get("hold", TITLE_TAG_HOLD_S))}
            # A short anchor ends while the title card is still up, and a tag clipped to its segment would then end before it starts. It runs on into the next shot instead.
            if s["source_end"] - s["source_start"] < TITLE_TAG_OFFSET_S + TITLE_TAG_MIN_S:
                s["tag"]["extend"] = True
        segs.append(s)
    file, focus, why = still
    end_id = f"{key}99"
    segs.append({"id": end_id, "kind": "photo", "file": file, "duration": round(end_dur, 3), "focus": focus,
                 "fit": "cover", "xfade_in": design.get("end_xfade", 12 if design.get("end_photo") else 0), "zoom": [1.02, 1.08], "role": why})
    title = {"kind": "clip-title", "anchor": anchor,
             "offset": design.get("title_card_offset", project.get("cards.clip_title_offset_s", 0.15)),
             "duration": design.get("title_card_duration", project.get("cards.clip_title_duration_s", 2.6)),
             "lines": title_lines(project, name), **({"pos": design["title_card_pos"]} if design.get("title_card_pos") else {})}
    tag = project.tag(key)
    return {"schema": "lovstudio/media-edit/v1", "version": project.version, "stamp_text": project.get("brand.stamp", ""), "title": design["title"],
            "preview_audio": f"audio/preview-{tag}.m4a", "segments": segs,
            "cards": [title, {"kind": "end", "anchor": end_id, "offset": round(end_offset, 3), "duration": round(end_dur - end_offset, 3),
                              "lines": design["end_card_lines"], "pos": "low"}]}


def build(project, key, edl, flags, show_warnings):
    p = project.path("clips") / f"{key}.edl.json"
    write_text(p, json.dumps(edl, ensure_ascii=False, indent=1))
    r = run([project.python, project.script("build_cut.py"), p, "--project", project.file, "--name", key, *flags])
    if show_warnings and r.stderr.strip():
        print(r.stderr.strip(), file=sys.stderr, flush=True)
    return json.loads(r.stdout.strip().splitlines()[-1]), read_json(project.timelines / f"{key}.json", "timeline")


def fit_end(t_title, t_end, bar, ring):
    """How many groove bars reach the end still, where the closing chord then starts, and the end still's length and card offset.
    The end card comes in with the chord, within limits, so that the still is neither covered at once nor bare for long."""
    n_groove = max(MIN_GROOVE_BARS, math.ceil((t_end - t_title - CHORD_BEFORE_END_S) / bar))
    b_end = t_title + n_groove * bar
    end_dur = min(END_MAX_S, max(min(END_MIN_S, ring + 0.3), b_end + ring - t_end))
    end_off = min(END_CARD_OFFSET_S[1], max(END_CARD_OFFSET_S[0], b_end - t_end))
    return n_groove, b_end, end_dur, end_off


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


def bed_pieces(track, t_title, bar, n_groove, label):
    """Intro up to the groove's first bar, whose downbeat lands at t_title, then n_groove bars, then the closing chord."""
    intro_end = track.get("intro_end_bar", DEFAULT_INTRO_END_BAR)
    head = intro_end - t_title / bar
    if head < -1e-9:
        raise SystemExit(f"{label}: the hook runs {t_title:.2f} s and this track's intro only {intro_end * bar:.2f} s ({intro_end} bars), so the groove cannot "
                         "land on the title card's cut. Shorten the hook, or use a track with a longer intro.")
    return [[max(0.0, round(head, 4)), intro_end]] + fill_bars(track["groove"], n_groove) + [list(track["ending"])]


def bed_plan(project, track, pieces, total, rationale):
    """What music_bed.py reads. eq is the only key that can be left out: music.tracks.<id>.eq false means this track has midrange of its own."""
    plan = {"track": track_file(track), "bpm": track["bpm"], "phase": track["phase"], "beats_per_bar": track.get("beats_per_bar", 4), "pieces": pieces,
            "xfade_beats": 1, "duration": round(total, 3), "tail_fade": TAIL_FADE_S}
    if track.get("eq", True):
        plan["eq"] = project.get("music.eq_phone", DEFAULT_EQ_PHONE)
    plan["rationale"] = rationale
    return plan


def music_env(tl, t_end, total, ducks):
    """Level curve of the bed, in dB against the track's own level, sorted by time."""
    fps = tl["fps"]
    env = [[0, 0], [max(0.1, t_end - 0.2), 0], [t_end + 0.4, END_LIFT_DB], [total, END_LIFT_DB]]
    shots = {s["id"]: s for s in tl["shots"]}
    for duck in ducks:  # one line can graze the SMR floor on its own (distant crosstalk, say): lowering the music there is enough
        if duck["segment"] not in shots:
            raise SystemExit(f"music_duck names '{duck['segment']}', which is not a shot of this timeline")
        s = shots[duck["segment"]]
        a0, a1 = s["from"] / fps, (s["from"] + s["dur"]) / fps
        env += [[round(a0 - DUCK_RAMP_S, 2), 0], [round(a0, 2), duck["db"]], [round(a1, 2), duck["db"]], [round(a1 + DUCK_RAMP_S, 2), 0]]
    env.sort(key=lambda p: p[0])
    return env


def validate_cues(project, tag, mdir):
    """Last line of validate_cues.py. A short carries one bed by design, so the check for several tracks is off."""
    r = run_with_report([project.python, project.mc_script("validate_cues.py"), "--cues", mdir / "cues.json", "--tracks", mdir / "tracks.json",
                         "--film", project.path("music") / f"film-{tag}.json", "--preset", "narrative", "--min-tracks", "1", "--json"], mdir / "cue-check.json")
    lines = r.stdout.strip().splitlines()
    if r.returncode:
        raise SystemExit("validate_cues stopped this clip, and no preview audio was made:\n  "
                         + "\n  ".join([l for l in lines if l.startswith("ERROR")] or lines[-5:] or [r.stderr[-800:]]))
    warnings = [l for l in lines if l.startswith("WARN")]  # each one needs a written reason or a fix, so they must not vanish into the JSON
    if warnings:
        print(f"{tag} cue check:\n  " + "\n  ".join(warnings), file=sys.stderr, flush=True)
    return lines[-1] if lines else ""


def build_audio(project, key, tag, mdir, voice):
    """Bed, track analysis, mix, SMR gate, cue gate, preview."""
    run([project.python, project.script("music_bed.py"), mdir / "bed.json", mdir / "bed.wav"], cwd=project.root)  # a relative track path in the plan is project-relative
    with replacing(mdir / "tracks.json") as tracks, replacing(mdir / "tracks.md") as summary:
        run([project.python, project.mc_script("bgm_tracks.py"), "--track", f"bed={mdir / 'bed.wav'}", "--instrumental", "bed", "--output", tracks, "--summary", summary])
    mix_dir = project.path("audio") / f"mix-{tag}"
    project.score_mix(voice, mdir / "cues.json", mdir / "tracks.json", mix_dir)
    checked = run_with_report([project.python, project.mc_script("smr_check.py"), "--voice", voice, "--cues", mdir / "cues.json", "--tracks", mdir / "tracks.json", "--output"], mdir / "smr.json")
    if checked.returncode:
        raise SystemExit(f"FAILED smr_check.py on {tag}, report in {mdir / 'smr.json'}\n{checked.stdout[-1500:]}\n{checked.stderr[-1500:]}")
    smr = checked.stdout
    cue_check = validate_cues(project, tag, mdir)
    project.write_preview(mix_dir / "final-mix.wav", tag)
    final = read_json(mix_dir / "mix-report.json", "mix report")["final"]
    return {"I": final["I"], "TP": final["TP"], "smr": smr.strip().splitlines()[-1][:80], "cue_check": cue_check}


def process_clip(project, key, a, zones, photo_cfg, flags):
    design = load_design(project, key)
    track = load_track(project, key, design)
    if not a.plan_only:
        # Checked here because the first thing to need the file is the bed, after both builds.
        audio_file = project.root / track_file(track)
        if not audio_file.is_file():
            raise SystemExit(f"music track not found: {audio_file}")
    bar = bar_seconds(track)
    ring = track.get("ring_s", project.get("music.end_ring_s", DEFAULT_RING_S))
    name = guest_name(design)
    still = end_still(project, key, design, zones, photo_cfg)

    # First build: where the title card and the end still fall.
    _, tl = build(project, key, make_edl(project, key, design, name, still, *FIRST_PASS_END), flags, show_warnings=False)
    fps = tl["fps"]
    pos = {s["id"]: s["from"] / fps for s in tl["shots"]}
    t_title, t_end = pos[design["title_card_anchor"]], pos[f"{key}99"]
    n_groove, b_end, end_dur, end_off = fit_end(t_title, t_end, bar, ring)
    pieces = bed_pieces(track, t_title, bar, n_groove, key)  # before the second build: a hook this long needs a new cut anyway

    # Second build: the same cut with the fitted end still.
    summary, tl = build(project, key, make_edl(project, key, design, name, still, end_dur, end_off), flags, show_warnings=True)
    total = tl["durationInFrames"] / fps
    tag = project.tag(key)
    mdir = project.path("music") / project.version / f"clip-{key}"
    mdir.mkdir(parents=True, exist_ok=True)
    rationale = f"{name}：前奏垫钩子，律动在片头卡那一刀（{t_title:.2f}s）进入，收尾和弦约 {b_end:.2f}s 落在片尾卡"
    write_text(mdir / "bed.json", json.dumps(bed_plan(project, track, pieces, total, rationale), ensure_ascii=False, indent=1))
    cues = {"level_ref": "track",
            "cues": [{"id": f"{key}-bed", "track": "bed", "track_in": 0.0, "at": 0.0, "dur": round(total, 3), "level_db": 0, "level_ref": "track",
                      "fade_in": 0.6, "fade_out": 1.0, "env": music_env(tl, t_end, total, design.get("music_duck", [])), "rationale": rationale}],
            "silences": [], "mix_intents": [{"t0": 0, "t1": round(total, 3), "intent": "clear", "reason": "对白都是信息句，音乐让开"}]}
    write_text(mdir / "cues.json", json.dumps(cues, ensure_ascii=False, indent=1))

    result = {"key": key, "name": name, "seconds": round(total, 2), "title_at": round(t_title, 2), "end_photo_at": round(t_end, 2),
              "chord_at": round(b_end, 2), "groove_bars": n_groove, "subs": summary["subs"],
              "asr_failures": summary.get("asr_failures", 0), "asr_empty": summary.get("asr_empty", 0), "asr_mismatch": summary.get("asr_mismatch", 0)}
    if a.plan_only:
        result["plan_only"] = True
    else:
        result.update(build_audio(project, key, tag, mdir, project.path("audio") / f"voice-{tag}.json"))
    print(json.dumps(result, ensure_ascii=False), flush=True)


def main():
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("keys", nargs="+", metavar="KEY", help="clip key: lowercase ASCII, with a <paths.clips>/<KEY>.design.json")
    ap.add_argument("--plan-only", action="store_true", help="write the EDL and the music plan, skip every audio step and render no windows")
    ap.add_argument("--no-render", action="store_true", help="passed to build_cut.py: render no windows")
    ap.add_argument("--asr-cache-only", action="store_true", help="passed to build_cut.py: window ASR reads the cache only")
    ap.add_argument("--strict-asr", action="store_true", help="passed to build_cut.py: a window ASR failure, a window that heard nothing or a subtitle that does not match what was heard stops the build before it writes anything")
    ap.add_argument("--workers", type=int, help="passed to build_cut.py: parallel window renders")
    a = ap.parse_args()

    project = load_project(a.project)
    flags = [f for f, on in (("--no-render", a.no_render or a.plan_only), ("--asr-cache-only", a.asr_cache_only), ("--strict-asr", a.strict_asr)) if on]
    if a.workers:
        flags += ["--workers", a.workers]
    zones, photo_cfg = privacy.load_zones(project), privacy.load_photo_config(project)
    for key in a.keys:
        process_clip(project, validate_key(key), a, zones, photo_cfg, flags)


if __name__ == "__main__":
    main()
