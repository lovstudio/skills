#!/usr/bin/env python3
"""Rearrange a generated track by bars into one continuous music bed as long as the film (48 kHz stereo WAV).

  "$PY" scripts/music_bed.py PLAN.json OUT.wav

PLAN.json:
  {"track": "work/music/gen/a.mp3", "bpm": 90.0, "phase": 0.05, "beats_per_bar": 4,
   "pieces": [[0, 4], [4, 20], ...],     source bar ranges [from, to), joined in order
   "xfade_beats": 1,                     equal-power crossfade at each join, in beats
   "duration": 120.0,                    film length in seconds: a shorter bed pads with silence, a longer one is cut and faded over tail_fade
   "tail_fade": 2.0,
   "eq": "highpass=f=70:poles=2,..."}    optional ffmpeg filter chain over the whole bed (midrange make-up for phone speakers)

Each piece starts on a bar line (phase + bar x bar length). A relative track path resolves against the working directory:
build_clips.py and main_music.py run this from the project root.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import wave
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np

from project_config import replacing

SR = 48000


def decode(path):
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(pcm, np.float32).reshape(-1, 2)


def apply_eq(y, chain):
    """The whole bed through an ffmpeg filter chain, float32 in and out over pipes. The length does not change."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-af", chain,
                          "-f", "f32le", "-ar", str(SR), "-ac", "2", "-"], input=np.ascontiguousarray(y, np.float32).tobytes(),
                         capture_output=True, check=True).stdout
    z = np.frombuffer(out, np.float32).reshape(-1, 2)
    return z[:len(y)] if len(z) >= len(y) else np.concatenate([z, np.zeros((len(y) - len(z), 2), np.float32)])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", metavar="PLAN.json")
    ap.add_argument("out", metavar="OUT.wav")
    a = ap.parse_args()
    if not Path(a.plan).is_file():
        raise SystemExit(f"plan not found: {a.plan}")
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    if not Path(plan["track"]).is_file():
        raise SystemExit(f"track not found: {plan['track']} (a relative path resolves against the working directory)")
    out = Path(a.out)
    x = decode(plan["track"])
    bar = 60.0 / plan["bpm"] * plan.get("beats_per_bar", 4)
    ph = plan["phase"]
    xf = int(60.0 / plan["bpm"] * plan.get("xfade_beats", 1) * SR)
    merged = []  # bars that are contiguous in the source merge first: crossfading a passage with itself stacks the same sound (locally +3 dB)
    for a0, b0 in plan["pieces"]:
        if merged and abs(merged[-1][1] - a0) < 1e-9:
            merged[-1][1] = b0
        else:
            merged.append([a0, b0])
    plan["pieces"] = merged
    pieces = []
    for a0, b0 in plan["pieces"]:
        s0 = int(round((ph + a0 * bar) * SR))
        s1 = int(round((ph + b0 * bar) * SR))
        # Half a crossfade extra at each end, so that after the crossfade the join sits exactly on the bar line.
        lo = max(0, s0 - xf // 2)
        hi = min(len(x), s1 + xf // 2)
        pieces.append((x[lo:hi].copy(), s0 - lo, hi - s1))
    y = pieces[0][0]
    for seg, head, _ in pieces[1:]:
        n = min(xf, len(y), len(seg))
        t = np.linspace(0, np.pi / 2, n)[:, None]
        y = np.concatenate([y[:-n], y[-n:] * np.cos(t) + seg[:n] * np.sin(t), seg[n:]])
    y = y[pieces[0][1]:]  # the first piece's extra lead-in has nothing to fade against
    total = int(round(plan["duration"] * SR))
    tail = int(plan.get("tail_fade", 2.5) * SR)
    if len(y) >= total:
        y = y[:total].copy()
        y[-tail:] *= np.cos(np.linspace(0, np.pi / 2, tail))[:, None] ** 2
    else:
        y = np.concatenate([y, np.zeros((total - len(y), 2), np.float32)])
    if plan.get("eq"):
        y = apply_eq(y, plan["eq"])
    peak = float(np.abs(y).max())
    if peak > 0.95:  # correlated signal can pass full scale where a crossfade adds up: scale the whole bed rather than clip, since the mix aligns loudness by RMS anyway
        y = y * (0.95 / peak)
    with replacing(out) as tmp, wave.open(str(tmp), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    print(json.dumps({"out": str(out), "seconds": round(len(y) / SR, 3), "bar_s": round(bar, 4), "peak": round(peak, 3),
                      "joins_s": [round(sum((b0 - a0) * bar for a0, b0 in plan["pieces"][:i]), 3) for i in range(1, len(plan["pieces"]))]}))


if __name__ == "__main__":
    main()
