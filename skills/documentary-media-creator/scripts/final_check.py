#!/usr/bin/env python3
"""Measure an encoded film: opening seconds, black and frozen picture, silences,
loudness and the loudness arc.

It reads the file a viewer would receive, not the editor's preview. The opening
checks exist because a feed viewer decides in the first three seconds: black,
a frozen frame or silence there costs the film its audience before it starts.

Needs ffmpeg and ffprobe on PATH. Standard library only.

Usage
  final_check.py film.mp4 [--lufs -16] [--lufs-tol 1.5] [--tp-max -1.0] [--out report.json] [--strict]
"""
from __future__ import annotations

import argparse
import array
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BLACK_RE = re.compile(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)")
FREEZE_START_RE = re.compile(r"freeze_start:\s*([0-9.]+)")
FREEZE_END_RE = re.compile(r"freeze_end:\s*([0-9.]+)")
SILENCE_START_RE = re.compile(r"silence_start:\s*(-?[0-9.]+)")
SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")
LOUD_I_RE = re.compile(r"\bI:\s+(-?[0-9.]+)\s+LUFS")
LOUD_LRA_RE = re.compile(r"\bLRA:\s+([0-9.]+)\s+LU\b")
LOUD_TP_RE = re.compile(r"\bPeak:\s+(-?[0-9.]+)\s+dBFS")
ARC_RATE = 8000


def run(cmd: List[str], binary: bool = False) -> Tuple[int, Any, str]:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out = proc.stdout if binary else proc.stdout.decode("utf-8", "replace")
    return proc.returncode, out, proc.stderr.decode("utf-8", "replace")


def probe(path: Path) -> Dict[str, Any]:
    code, out, err = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    if code != 0:
        raise RuntimeError("ffprobe failed: " + err.strip()[:300])
    data = json.loads(out)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    info: Dict[str, Any] = {"duration_s": round(float(data.get("format", {}).get("duration", 0.0)), 3)}
    if video:
        rate = str(video.get("avg_frame_rate") or "0/1").split("/")
        fps = float(rate[0]) / float(rate[1]) if len(rate) == 2 and float(rate[1]) else 0.0
        info.update({"width": video.get("width"), "height": video.get("height"), "fps": round(fps, 3), "video_codec": video.get("codec_name")})
    if audio:
        info.update({"audio_codec": audio.get("codec_name"), "sample_rate": int(audio.get("sample_rate", 0) or 0), "channels": audio.get("channels")})
    info["has_video"], info["has_audio"] = bool(video), bool(audio)
    return info


def picture_events(path: Path) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]]]:
    vf = "fps=10,scale=320:-2,blackdetect=d=0.25:pix_th=0.10,freezedetect=n=-55dB:d=1.5"
    code, _, err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:v:0", "-vf", vf, "-an", "-f", "null", "-"])
    if code != 0:
        raise RuntimeError("picture scan failed: " + err.strip()[-300:])
    black = [(float(a), float(b)) for a, b in BLACK_RE.findall(err)]
    starts = [float(x) for x in FREEZE_START_RE.findall(err)]
    ends = [float(x) for x in FREEZE_END_RE.findall(err)]
    freeze = list(zip(starts, ends + [math.inf] * (len(starts) - len(ends))))
    return black, freeze


def audio_events(path: Path) -> Tuple[Dict[str, Optional[float]], List[Tuple[float, float]]]:
    af = "silencedetect=noise=-50dB:d=1.0,ebur128=peak=true"
    code, _, err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0", "-af", af, "-vn", "-f", "null", "-"])
    if code != 0:
        raise RuntimeError("audio scan failed: " + err.strip()[-300:])
    summary = err[err.rfind("Summary:"):] if "Summary:" in err else err

    def last(pattern: "re.Pattern[str]") -> Optional[float]:
        found = pattern.findall(summary)
        return float(found[-1]) if found else None

    loudness = {"integrated_lufs": last(LOUD_I_RE), "lra_lu": last(LOUD_LRA_RE), "true_peak_dbtp": last(LOUD_TP_RE)}
    starts = [max(0.0, float(x)) for x in SILENCE_START_RE.findall(err)]
    ends = [float(x) for x in SILENCE_END_RE.findall(err)]
    silences = list(zip(starts, ends + [math.inf] * (len(starts) - len(ends))))
    return loudness, silences


def loudness_arc(path: Path, parts: int = 10) -> List[Optional[float]]:
    """RMS level (dBFS) of each tenth of the film, from an 8 kHz mono decode."""
    code, raw, err = run(["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-i", str(path), "-map", "0:a:0",
                          "-ac", "1", "-ar", str(ARC_RATE), "-f", "s16le", "-"], binary=True)
    if code != 0 or not raw:
        raise RuntimeError("audio decode failed: " + err.strip()[-300:])
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if sys.byteorder == "big":
        samples.byteswap()
    size = max(1, len(samples) // parts)
    arc: List[Optional[float]] = []
    for index in range(parts):
        chunk = samples[index * size: (index + 1) * size if index < parts - 1 else len(samples)]
        if not chunk:
            arc.append(None)
            continue
        mean_square = sum(v * v for v in chunk) / len(chunk)
        arc.append(round(10 * math.log10(mean_square / (32768.0 ** 2)), 1) if mean_square > 0 else -120.0)
    return arc


def clip(events: List[Tuple[float, float]], lo: float, hi: float) -> float:
    return sum(max(0.0, min(end, hi) - max(start, lo)) for start, end in events)


def check(path: Path, args: argparse.Namespace) -> Dict[str, Any]:
    info = probe(path)
    duration = info["duration_s"]
    warnings: List[Dict[str, str]] = []

    def warn(code: str, message: str) -> None:
        warnings.append({"code": code, "message": message})

    report: Dict[str, Any] = {"schema": "documentary-final-check/v1", "file": path.name, "media": info}
    if duration <= 0:
        raise RuntimeError("file has no duration")
    if duration < args.min_duration or duration > args.max_duration:
        warn("duration.range", f"片长 {duration:.1f} 秒，在 {args.min_duration:.0f}–{args.max_duration:.0f} 秒之外")

    if info["has_video"]:
        black, freeze = picture_events(path)
        freeze = [(a, min(b, duration)) for a, b in freeze]
        opening_black = clip(black, 0.0, 3.0)
        opening_freeze = clip(freeze, 0.0, 3.0)
        body_black = [(a, b) for a, b in black if a > 3.0 and b < duration - 3.0]
        report["picture"] = {
            "black": [[round(a, 2), round(b, 2)] for a, b in black],
            "freeze": [[round(a, 2), round(b, 2)] for a, b in freeze],
            "opening_black_s": round(opening_black, 2),
            "opening_freeze_s": round(opening_freeze, 2),
            "body_black_s": round(sum(b - a for a, b in body_black), 2),
        }
        if opening_black >= 0.3:
            warn("opening.black", f"开头 3 秒里有 {opening_black:.1f} 秒黑场：第一眼要是真实画面")
        if opening_freeze >= 1.5:
            warn("opening.freeze", f"开头 3 秒里有 {opening_freeze:.1f} 秒静止画面（片名卡或定格）：把会动的名场面放在最前面")
        if len(body_black) > 3 or sum(b - a for a, b in body_black) > 0.04 * duration:
            warn("picture.black", f"片中有 {len(body_black)} 处黑场，共 {sum(b - a for a, b in body_black):.1f} 秒：黑场只留给转折和换气")
        long_freeze = [(a, b) for a, b in freeze if b - a >= 6.0 and a > 3.0 and b < duration - 8.0]
        if long_freeze:
            where = "、".join(f"{a:.0f}–{b:.0f}s" for a, b in long_freeze[:5])
            warn("picture.freeze", f"片中有 6 秒以上不动的画面（{where}）：是字卡或图表的话，确认它值得停这么久")
    else:
        warn("media.no-video", "文件里没有视频流")

    if info["has_audio"]:
        loudness, silences = audio_events(path)
        silences = [(a, min(b, duration)) for a, b in silences]
        arc = loudness_arc(path)
        opening_silence = clip(silences, 0.0, 2.0)
        body_silence = [(a, b) for a, b in silences if a > 3.0 and b < duration - 3.0 and b - a >= 1.5]
        valid_arc = [v for v in arc if v is not None]
        loudest = max(range(len(arc)), key=lambda i: arc[i] if arc[i] is not None else -999.0)
        report["audio"] = {
            **loudness,
            "silences": [[round(a, 2), round(b, 2)] for a, b in silences],
            "opening_silence_s": round(opening_silence, 2),
            "body_silences": len(body_silence),
            "arc_dbfs_by_tenth": arc,
            "loudest_tenth": loudest + 1,
            "opening_vs_loudest_db": round(arc[0] - max(valid_arc), 1) if arc[0] is not None and valid_arc else None,
        }
        if opening_silence >= 1.0:
            warn("opening.silence", f"开头 2 秒里有 {opening_silence:.1f} 秒没有声音")
        if len(body_silence) >= 3:
            warn("audio.gaps", f"片中有 {len(body_silence)} 处 1.5 秒以上的静音：音乐和人声之间断开，听起来会一段一段的")
        integrated, peak = loudness["integrated_lufs"], loudness["true_peak_dbtp"]
        if integrated is None:
            warn("audio.loudness", "没有读到整体响度")
        elif abs(integrated - args.lufs) > args.lufs_tol:
            warn("audio.loudness", f"整体响度 {integrated:.1f} LUFS，目标 {args.lufs:.1f} ± {args.lufs_tol:.1f}")
        if peak is not None and peak > args.tp_max:
            warn("audio.true-peak", f"真峰值 {peak:.1f} dBTP，高于上限 {args.tp_max:.1f}")
        if loudest + 1 <= 3:
            warn("audio.early-peak", f"最响的十分之一在第 {loudest + 1} 段：后面没有更高的地方可去")
    else:
        warn("media.no-audio", "文件里没有音频流")

    report["warnings"] = warnings
    report["note"] = "这是对编码文件的测量。测量通过不等于有人从头到尾看过、听过。"
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Measure an encoded documentary film.")
    parser.add_argument("film", help="Encoded video file")
    parser.add_argument("--lufs", type=float, default=-16.0, help="Target integrated loudness (default: -16)")
    parser.add_argument("--lufs-tol", type=float, default=1.5, help="Allowed distance from the target (default: 1.5)")
    parser.add_argument("--tp-max", type=float, default=-1.0, help="True peak ceiling in dBTP (default: -1.0)")
    parser.add_argument("--min-duration", type=float, default=90.0)
    parser.add_argument("--max-duration", type=float, default=330.0)
    parser.add_argument("--out", default="", help="Write the JSON report here instead of stdout")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when there are warnings")
    args = parser.parse_args(argv)

    path = Path(args.film)
    if not path.is_file():
        print(f"error: film not found: {path}", file=sys.stderr)
        return 2
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            print(f"error: {tool} not found on PATH", file=sys.stderr)
            return 2
    try:
        report = check(path, args)
    except (RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(f"warnings={len(report['warnings'])} out={args.out}")
    else:
        print(payload)
    return 1 if (args.strict and report["warnings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
