#!/usr/bin/env python3
"""Check every source in project.json, extract its WAVs and report what each one can be used for.

  "$PY" scripts/prepare_sources.py [CLIP_A CLIP_B] [--project project.json]
                                   [--allow-unsupported] [--allow-placeholders] [--force] [--limit-seconds 30]

Every source is probed with ffprobe for rotation, size, frame rate, colour and audio. This version only
handles footage shot vertically: rotation +90 or -90 on a 1920x1080 coded picture, because the HDR reader,
the face tracker and the mezzanine geometry all assume that shape. Anything else stops the run before a
single WAV is written, and the stop says what to do about each source: vertical footage of the same shape in another
size (4K, say) can go on with --allow-unsupported, because render_segment.py scales by shape; a 1080x1920 picture
with no rotation tag needs the author to say which way up it is; horizontal footage is not for this version, so
lov-video-studio takes it. --allow-unsupported carries on and leaves the problem in the report.

Outputs:

- paths.audio_cache/<src>.48k.wav: mono PCM for the cut. <src>.16k.wav: mono PCM for ASR, made from the 48k file.
- paths.qc/source-probe.json: one entry per source. A source with no audio stream, or whose whole track is
  digital silence, has role "broll_only": its picture can be used, its sound cannot.
- The transcribe commands for both ASR models, printed at the end. Silent sources are left out of them:
  Whisper returns invented lines for a track of zeros, and those lines read like dialogue. While asr.nouns still
  holds the template's placeholder, the run stops there instead (exit 1, the WAVs and the report are in place):
  the nouns go into the model's prompt, and only real names help it. --allow-placeholders prints the commands anyway.

--limit-seconds is for trying the script on a long file. It writes to paths.audio_cache/limit-<S>s/ and
paths.qc/source-probe.limit-<S>s.json, so a truncated WAV can never be mistaken for the real one by a later
run, and a silence verdict that only covers the first seconds never reaches the real report.
"""
from __future__ import annotations

import argparse
import json
import math
import shlex
import subprocess
import sys
import wave
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True

from project_config import add_project_arg, load_project, replacing, write_text

REPORT_SCHEMA = "lovstudio/group-interview-source-probe/v1"
CODED_SIZE = (1920, 1080)
ASR_ALIASES = ("v3", "turbo")
# 1 LSB of 16-bit PCM is about -90 dBFS: a track that never goes above it holds no speech to recover.
SILENCE_PEAK = 1
# A cached WAV further than this from the audio track is stale or truncated, not rounding.
WAV_TOLERANCE_S = 0.5
VERIFIED_TRANSFER = "arib-std-b67"
VERIFIED_ROTATION = -90
PLACEHOLDER = "示例"  # how assets/templates/project.example.json fills asr.nouns


# ---------- probe ----------
def ffprobe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffprobe failed on {path.name}: {r.stderr.strip()[-500:]}")
    return json.loads(r.stdout)


def _number(value, cast=float):
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def _rate(value):
    """ffprobe writes rates as fractions such as 30000/1001, and 0/0 when it does not know."""
    try:
        return round(float(Fraction(value)), 3)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def rotation_of(stream: dict) -> int:
    """Display rotation in (-180, 180]. Recent ffprobe puts it in side data, older builds in a tag."""
    value = stream.get("tags", {}).get("rotate")
    for side in stream.get("side_data_list") or []:
        if side.get("side_data_type") == "Display Matrix" and "rotation" in side:
            value = side["rotation"]
    return ((int(round(_number(value) or 0)) + 179) % 360) - 179


def _dolby_profile(stream: dict):
    for side in stream.get("side_data_list") or []:
        if side.get("side_data_type") == "DOVI configuration record":
            return side.get("dv_profile")
    return None


def describe_video(stream: dict) -> dict:
    # width and height, not coded_width and coded_height: HEVC at 1080 lines reports a coded height of 1088.
    w, h, rot = stream.get("width"), stream.get("height"), rotation_of(stream)
    upright = abs(rot) == 90
    return {
        "codec": stream.get("codec_name"),
        "profile": stream.get("profile"),
        "width": w,
        "height": h,
        "rotation": rot,
        "display_width": h if upright else w,
        "display_height": w if upright else h,
        "r_frame_rate": _rate(stream.get("r_frame_rate")),
        "avg_frame_rate": _rate(stream.get("avg_frame_rate")),
        "nb_frames": _number(stream.get("nb_frames"), int),
        "pix_fmt": stream.get("pix_fmt"),
        "color_range": stream.get("color_range"),
        "color_space": stream.get("color_space"),
        "color_transfer": stream.get("color_transfer"),
        "color_primaries": stream.get("color_primaries"),
        "dolby_vision_profile": _dolby_profile(stream),
    }


def describe_audio(streams: list) -> dict:
    """The first audio stream is the one that gets extracted; later ones are only counted."""
    if not streams:
        return {"present": False, "streams": 0, "digital_silence": None}
    s = streams[0]
    return {
        "present": True,
        "streams": len(streams),
        "codec": s.get("codec_name"),
        "sample_rate": _number(s.get("sample_rate"), int),
        "channels": s.get("channels"),
        "duration_s": _number(s.get("duration")),
        "digital_silence": None,
    }


def unsupported_reason(video: dict | None) -> str | None:
    if video is None:
        return "no video stream"
    size = (video["width"], video["height"])
    if size != CODED_SIZE or abs(video["rotation"]) != 90:
        return f"coded {size[0]}x{size[1]}, rotation {video['rotation']}"
    return None


def next_step(video: dict | None, target: tuple = (1080, 1920)) -> str:
    """What to do about a source unsupported_reason() refused."""
    if video is None:
        return "there is no picture to cut. Leave it out of sources"
    w, h = video["display_width"], video["display_height"]
    if w > h:
        return ("shot horizontally, which this version does not support. Tell the author; with their agreement cut it with lov-video-studio independent-clips, "
                "and say that it has no whole-cast coverage and no per-person gates")
    if abs(w * target[1] - h * target[0]) > 0.01 * h * target[0]:
        return f"vertical, but not the shape of the {target[0]}x{target[1]} target, and render_segment.py only takes that shape. Crop it to that shape first, or leave it out"
    if (video["width"], video["height"]) == target and video["rotation"] == 0:
        return ("vertical pixels with no rotation tag, which phones do not usually write. Ask the author which way up it was shot: "
                "if it plays upright, --allow-unsupported goes on; if not, it would be cut lying on its side")
    return "vertical and the target's shape, in a size or rotation no film has been delivered from yet. --allow-unsupported goes on and render_segment.py scales by shape"


def footage_notes(video: dict | None, target_fps: int) -> list:
    """Where a supported source differs from the only footage this pipeline has been run on. None of it stops a run."""
    if video is None:
        return []
    notes = []
    if abs(video["rotation"]) == 90 and video["rotation"] != VERIFIED_ROTATION:
        notes.append(f"rotation {video['rotation']}: only rotation {VERIFIED_ROTATION} has been through this pipeline")
    if video["color_transfer"] != VERIFIED_TRANSFER:
        notes.append(f"transfer {video['color_transfer']}: only {VERIFIED_TRANSFER} has been through this pipeline")
    fps = video["avg_frame_rate"]
    if fps is None or abs(fps - target_fps) > 0.5:
        notes.append(f"{fps} fps: the HDR reader resamples everything to {target_fps} fps, so motion may judder")
    return notes


def describe(file_name: str, raw: dict, target_fps: int = 30) -> dict:
    """One report entry from a parsed ffprobe result. The audio measurement and the role are filled in later."""
    streams = raw.get("streams", [])
    fmt = raw.get("format", {})
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    video = describe_video(video_streams[0]) if video_streams else None
    reason = unsupported_reason(video)
    return {
        "file": file_name,
        "duration_s": _number(fmt.get("duration")),
        "size_bytes": _number(fmt.get("size"), int),
        "supported": reason is None,
        "problems": [reason] if reason else [],
        "notes": footage_notes(video, target_fps),
        "video": video,
        "audio": describe_audio([s for s in streams if s.get("codec_type") == "audio"]),
        "role": "unmeasured",
    }


# ---------- audio ----------
def ffmpeg_wav(source: Path, out: Path, rate: int, extra: list) -> None:
    """Write under a temporary name: a later run trusts any WAV it finds, so a killed run must not leave a partial one."""
    with replacing(out) as tmp:
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), *extra,
                            "-ac", "1", "-ar", str(rate), "-c:a", "pcm_s16le", str(tmp)], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"ffmpeg failed on {source.name}: {r.stderr.strip()[-500:]}")


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def measure_silence(path: Path) -> dict:
    """Peak of a 16-bit WAV over every sample. No sampling: one spoken word anywhere makes the track usable."""
    import numpy as np

    peak = 0
    with wave.open(str(path), "rb") as w:
        seconds = w.getnframes() / w.getframerate()
        while True:
            block = w.readframes(1 << 20)
            if not block:
                break
            # int32 before abs: abs(-32768) does not fit in int16.
            peak = max(peak, int(np.abs(np.frombuffer(block, dtype="<i2").astype(np.int32)).max()))
    return {
        "measured_s": round(seconds, 3),
        "peak_sample": peak,
        "peak_dbfs": round(20 * math.log10(peak / 32768), 1) if peak else None,
        "digital_silence": peak <= SILENCE_PEAK,
    }


def _usable(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def ensure_wavs(source: Path, wav48: Path, wav16: Path, expected_s: float | None, limit: float | None, force: bool) -> None:
    if not force and expected_s is not None:
        for wav in (wav48, wav16):
            if _usable(wav) and abs(wav_seconds(wav) - expected_s) > WAV_TOLERANCE_S:
                raise SystemExit(f"{wav.name} holds {wav_seconds(wav):.2f} s but the audio track has {expected_s:.2f} s: "
                                 f"a stale or truncated cache. Re-run with --force to replace it.")
    fresh = force or not _usable(wav48)
    if fresh:
        ffmpeg_wav(source, wav48, 48000, ["-map", "0:a:0", *(["-t", f"{limit:g}"] if limit else [])])
    if fresh or not _usable(wav16):
        ffmpeg_wav(wav48, wav16, 16000, [])


def assign_role(entry: dict) -> None:
    audio = entry["audio"]
    entry["role"] = "broll_only" if not audio["present"] or audio["digital_silence"] else "dialogue"


# ---------- report ----------
def report_path(project, limit: float | None) -> Path:
    name = f"source-probe.limit-{limit:g}s.json" if limit else "source-probe.json"
    return project.path("qc") / name


def wav_paths(project, name: str, limit: float | None) -> tuple:
    if limit:
        d = project.path("audio_cache") / f"limit-{limit:g}s"
        return d / f"{name}.48k.wav", d / f"{name}.16k.wav"
    return project.wav_48k(name), project.wav_16k(name)


def write_report(project, entries: dict, limit: float | None) -> Path:
    """Merged with earlier entries so that a run on one source does not forget the others. Listed sources only, in order."""
    path = report_path(project, limit)
    merged = json.loads(path.read_text(encoding="utf-8")).get("sources", {}) if path.is_file() else {}
    merged.update(entries)
    report = {"schema": REPORT_SCHEMA}
    if limit:
        report["limit_seconds"] = limit
    report["sources"] = {n: merged[n] for n in project.source_names() if n in merged}
    write_text(path, json.dumps(report, ensure_ascii=False, indent=1))
    return path


# ---------- transcribe hint ----------
def transcribe_commands(project, names: list) -> list:
    """The second model is an independent pass for cross-checking uncertain proper nouns.
    Its alias and v3 are part of the file names that build_cut.py and the ASR cache rely on."""
    asr = project.path("asr")
    nouns = ",".join(project.get("asr.nouns", []) or [])
    todo = [(alias, n) for alias in ASR_ALIASES for n in names if not (asr / f"{n}.{alias}.json").is_file()]
    if not todo:
        return []
    script = project.imc_script("transcribe.py")
    # transcribe.py opens --out without creating its directory.
    asr.mkdir(parents=True, exist_ok=True)
    commands = []
    for alias, n in todo:
        cmd = [project.python, str(script), str(project.wav_16k(n)), "--out", str(asr / f"{n}.{alias}.json"),
               "--model", project.asr_model(alias), "--language", project.language]
        if nouns:
            cmd += ["--nouns", nouns]
        commands.append(shlex.join(cmd))
    return commands


def placeholder_nouns(project) -> list:
    return [n for n in project.get("asr.nouns", []) or [] if PLACEHOLDER in n]


def summary_line(name: str, entry: dict) -> str:
    v, a = entry["video"] or {}, entry["audio"]
    if not a["present"]:
        sound = "no audio stream"
    elif a["digital_silence"]:
        sound = "digital silence"
    else:
        sound = f"peak {a.get('peak_dbfs')} dBFS"
    return (f"{name}: {v.get('width')}x{v.get('height')} rotation {v.get('rotation')}, {v.get('avg_frame_rate')} fps, "
            f"{v.get('color_transfer')}, {entry['duration_s']} s, {sound} -> {entry['role']}")


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("names", nargs="*", help="source names (default: every source in project.json)")
    ap.add_argument("--allow-unsupported", action="store_true", help="extract audio from sources this version does not support; later steps may fail on them")
    ap.add_argument("--allow-placeholders", action="store_true", help="print the transcribe commands even though asr.nouns still holds the template's placeholder")
    ap.add_argument("--force", action="store_true", help="extract again although the WAVs exist")
    ap.add_argument("--limit-seconds", type=float, help="trial run on the first S seconds, kept apart from the real WAVs and report")
    a = ap.parse_args()
    if a.limit_seconds is not None and a.limit_seconds <= 0:
        ap.error("--limit-seconds must be positive")

    project = load_project(a.project)
    names = a.names or project.source_names()
    if not names:
        raise SystemExit("project.json lists no sources")
    files = {n: project.source_file(n) for n in names}
    missing = [str(p) for p in files.values() if not p.is_file()]
    if missing:
        raise SystemExit("source files not found:\n  " + "\n  ".join(missing))

    limit = a.limit_seconds
    entries = {n: describe(project.sources[n]["file"], ffprobe(p), project.fps) for n, p in files.items()}
    unsupported = {n: e for n, e in entries.items() if not e["supported"]}
    if unsupported and not a.allow_unsupported:
        path = write_report(project, entries, limit)
        lines = "\n".join(f"  {n}: {e['problems'][0]}. {next_step(e['video'], (project.width, project.height))}." for n, e in unsupported.items())
        raise SystemExit(
            "unsupported footage: this version only handles sources shot vertically "
            f"(rotation +90 or -90 on a {CODED_SIZE[0]}x{CODED_SIZE[1]} coded picture).\n{lines}\n"
            f"Nothing was extracted. Probe report: {path}\n"
            "--allow-unsupported extracts audio anyway, but rendering and framing are untested on such footage.")

    for n, entry in entries.items():
        audio = entry["audio"]
        if audio["present"]:
            wav48, wav16 = wav_paths(project, n, limit)
            expected = audio["duration_s"]
            if limit and expected is not None:
                expected = min(limit, expected)
            ensure_wavs(files[n], wav48, wav16, expected, limit, a.force)
            audio.update(measure_silence(wav48))
        assign_role(entry)
        print(summary_line(n, entry), flush=True)
        for note in entry["notes"] + entry["problems"]:
            print(f"  note: {note}", flush=True)
    path = write_report(project, entries, limit)
    print(f"probe report: {path}")

    broll = [n for n, e in entries.items() if e["role"] == "broll_only"]
    if broll:
        print("B-roll only (no sound to use or transcribe): " + ", ".join(broll))
    if limit:
        print(f"trial run on the first {limit:g} s: no transcribe commands; re-run without --limit-seconds for the real WAVs")
        return
    commands = transcribe_commands(project, [n for n in names if n not in broll])
    if commands:
        placeholders = placeholder_nouns(project)
        if placeholders and not a.allow_placeholders:
            raise SystemExit(f"asr.nouns in project.json still holds the template's placeholder: {', '.join(placeholders)}. The WAVs and the report are ready, and no transcribe command "
                             "was printed, because these words go into the model's prompt. Write this event's real names into asr.nouns and run this again, which reuses the WAVs. "
                             "--allow-placeholders prints the commands anyway.")
        print("\nnext: transcribe with both models, one at a time, since each loads a whole model into GPU memory")
        print("\n".join(commands))


if __name__ == "__main__":
    main()
