#!/usr/bin/env python3
"""Check when each subtitle appears against the real speech onsets in the film's dialogue track.

  "$PY" scripts/cue_timing.py NAME [NAME ...] [--version v0.1] [--strict] [--project project.json]

Reads the timeline <NAME>.json and <paths.audio>/dialogue-<version>-<NAME>.wav, where version defaults to the timeline's. The speech envelope is the
300-3400 Hz band of a 20 ms Hann STFT at a 10 ms hop. This is an independent check after the build, because
build_cut.py places cues from the transcript and a wrong placement there looks fine in the timeline.

early: after the cue starts there is silence (p90 < -56 dB) for more than 0.30 s before speech.
late: speech (> -45 dB for more than 0.15 s) already runs in the 0.25 s before the cue, and the previous cue left before it.

Flags are candidates to listen to: a pause or a laugh can trip them, so only --strict exits 1 on a flag.
"""
from __future__ import annotations

import argparse
import json
import sys
import wave

sys.dont_write_bytecode = True

import numpy as np

from project_config import add_project_arg, load_project


def load_wav(path):
    with wave.open(str(path)) as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        x = np.frombuffer(w.readframes(n), {2: np.int16, 4: np.int32}[sw]).astype(np.float32) / (2 ** (8 * sw - 1))
    return x.reshape(-1, ch).mean(1), sr


def envelope(x, sr):
    hop, n = sr // 100, sr // 50
    w = np.hanning(n).astype(np.float32)
    f = np.fft.rfftfreq(n, 1 / sr)
    band = (f >= 300) & (f <= 3400)
    xp = np.pad(x, (hop // 2, n))
    frames = np.lib.stride_tricks.sliding_window_view(xp, n)[::hop][: len(x) // hop] * w
    p = 2 * (np.abs(np.fft.rfft(frames, axis=1))[:, band] ** 2).sum(1) / (n * (w ** 2).sum())
    return 10 * np.log10(p + 1e-18)


def check(timeline: dict, wav) -> list:
    x, sr = load_wav(wav)
    e = envelope(x, sr)
    fps = timeline["fps"]
    subs = timeline["subs"]
    out = []
    for i, s in enumerate(subs):
        t0 = s["from"] / fps
        k0 = int(t0 * 100)
        seg = e[k0:k0 + 150]
        loud = np.nonzero(seg > -50)[0]
        if len(loud) and loud[0] * 0.01 > 0.30 and np.percentile(seg[:loud[0]], 90) < -56:
            out.append((round(t0, 2), "early", round(loud[0] * 0.01, 2), s["text"]))
            continue
        prev_end = subs[i - 1]["to"] / fps if i else -1
        pre = e[max(0, k0 - 25):k0]
        if len(pre) and (pre > -45).sum() * 0.01 > 0.15 and prev_end < t0 - 0.2:
            first = max(0, k0 - 25) + int(np.argmax(pre > -45))
            out.append((round(t0, 2), "late", round(t0 - first * 0.01, 2), s["text"]))
    return out


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("names", nargs="+", metavar="NAME", help="timeline name: main or a clip key")
    ap.add_argument("--version", help="version in the dialogue file name (default: the timeline's version)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any cue is flagged")
    a = ap.parse_args()
    project = load_project(a.project)
    flagged = 0
    for name in a.names:
        tl_file = project.timelines / f"{name}.json"
        if not tl_file.is_file():
            raise SystemExit(f"not found: {tl_file} (run build_cut.py or build_clips.py first)")
        tl = json.loads(tl_file.read_text(encoding="utf-8"))
        wav = project.path("audio") / f"dialogue-{project.tag(name, a.version or tl.get('version'))}.wav"
        if not wav.is_file():
            raise SystemExit(f"not found: {wav} (run build_cut.py or build_clips.py first)")
        res = check(tl, wav)
        flagged += len(res)
        print(f"== {name}: {len(res)} flagged")
        for r in res:
            print("  ", *r)
    sys.exit(1 if a.strict and flagged else 0)


if __name__ == "__main__":
    main()
