#!/usr/bin/env python3
"""Measure a generated track's beat grid: the bpm and phase to register in music.tracks.

  "$PY" scripts/beat_grid.py TRACK.mp3 [TRACK2.mp3 ...] [--out beatgrid.json]

Prompts lie about tempo, so the grid is always measured. Onset strength is spectral flux, timed at the centre of each window.
A comb fold then scores every tempo from 60 to 181 BPM (0.05 steps) and every phase (0.01 s steps) by how much stronger the
onsets are on the grid than on average. "neighbours" scores tempos just off the winner: a sharp drop means the grid is real.

This measures beats only. Which bar is a downbeat, and where the intro, groove and closing chord sit, comes from band_report.py bars, which infers
them from levels: an agent cannot listen, so mark them unheard and ask the author to listen. Each track takes tens of seconds.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

sys.dont_write_bytecode = True

import numpy as np

from project_config import write_text

SR, HOP, WIN = 22050, 220, 1024
BPM_RANGE = (60, 181)
BPM_STEP = 0.05
PHASE_STEP_S = 0.01
ON_GRID_S = 0.03


def onset(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode:
        raise SystemExit(f"cannot decode {path}:\n{r.stderr.decode('utf-8', 'replace')[-800:]}")
    x = np.frombuffer(r.stdout, np.float32)
    n = (len(x) - WIN) // HOP
    if n < 2:
        raise SystemExit(f"{path} is too short to measure")
    frames = np.lib.stride_tricks.as_strided(x, (n, WIN), (x.strides[0] * HOP, x.strides[0]))
    S = np.log1p(np.abs(np.fft.rfft(frames * np.hanning(WIN), axis=1)) * 10)
    flux = np.maximum(0, np.diff(S, axis=0)).sum(1)
    flux = np.concatenate([[0], flux])
    t = (np.arange(n) * HOP + WIN / 2) / SR  # window centres: timing a frame by its start would put the phase half a window off
    return t, flux / (flux.max() + 1e-9), len(x) / SR


def fold_score(t, o, period, phase):
    k = np.round((t - phase) / period)
    d = np.abs(t - phase - k * period)
    return o[d < ON_GRID_S].mean() / (o.mean() + 1e-9)


def measure(path, bpm_range=BPM_RANGE):
    t, o, dur = onset(path)
    best = None
    for bpm in np.arange(bpm_range[0], bpm_range[1], BPM_STEP):
        p = 60 / bpm
        for ph in np.arange(0, p, PHASE_STEP_S):
            s = fold_score(t, o, p, ph)
            if best is None or s > best[0]:
                best = (s, bpm, ph)
    s, bpm, ph = best
    near = {round(b, 2): round(max(fold_score(t, o, 60 / b, q) for q in np.arange(0, 60 / b, PHASE_STEP_S)), 2)
            for b in [bpm - 0.3, bpm - 0.1, bpm + 0.1, bpm + 0.3]}
    return {"bpm": round(float(bpm), 2), "phase": round(float(ph), 3), "score": round(float(s), 2), "neighbours": near, "duration": dur}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tracks", nargs="+", metavar="TRACK")
    ap.add_argument("--out", help="also write all results to this JSON file, keyed by the path given")
    a = ap.parse_args()
    res = {}
    for path in a.tracks:
        res[path] = measure(path)
        print(json.dumps({"track": path, **res[path]}, ensure_ascii=False), flush=True)
    if a.out:
        write_text(a.out, json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
