#!/usr/bin/env python3
"""Bring the chosen sound effects to one format: 48 kHz stereo WAV, no leading silence, cut to length, faded tail, peak at 0 dBFS.

  "$PY" scripts/prep_sfx.py [--project project.json]

The effects are listed in project.json. File paths resolve against the project root:

  "sfx": {
    "manifest": "work/music/sfx/manifest.json",      optional, default <paths.music>/sfx/manifest.json
    "items": {"pop": {"file": "sfx-src/pop.mp3", "length_s": 0.22, "fade_s": 0.05, "hit_at_peak": false, "rate": 1.0}}
  }

length_s and fade_s are in seconds. rate above 1.0 plays the sound faster and higher, for a second voice of the same sound.
hit_at_peak marks a sound whose hit is not at its start (a shutter's second blade, a slow attack).

Writes <name>.wav and manifest.json next to each other. In the manifest, t_hit is where the hit sits inside the file:
main_music.py lines it up with the frame a card's sfx names.

This Skill ships no audio. Use only CC0 or cleared sounds, and list each file's source and licence in a CREDITS.md beside the manifest.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np

from project_config import add_project_arg, load_project, replacing, write_text

ONSET_FRACTION = 0.01


def source_path(project, value):
    p = Path(os.path.expandvars(os.path.expanduser(value)))
    return p if p.is_absolute() else project.root / p


def prepare(src, sr, length_s, fade_s=0.05, hit_at_peak=False, rate=1.0):
    """The normalized samples and the hit position in seconds."""
    af = f"asetrate={int(sr * rate)},aresample={sr}" if rate != 1.0 else "anull"
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(src), "-af", af, "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    if r.returncode:
        raise SystemExit(f"cannot decode {src}:\n{r.stderr.decode('utf-8', 'replace')[-800:]}")
    x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()
    if not len(x):
        raise SystemExit(f"{src} holds no audio")
    a = np.abs(x).max(1)
    start = int(np.argmax(a > a.max() * ONSET_FRACTION))
    x = x[start:start + int(length_s * sr)]
    n = len(x)
    nf = min(int(fade_s * sr), n)
    x[n - nf:] *= np.linspace(1, 0, nf)[:, None]
    x /= max(1e-6, np.abs(x).max())
    hit = float(np.abs(x).max(1).argmax() / sr) if hit_at_peak else 0.0
    return x, hit


def main():
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    a = ap.parse_args()
    project = load_project(a.project)
    items = project.get("sfx.items") or {}
    if not items:
        raise SystemExit("project.json: sfx.items is empty, so there is nothing to prepare")
    manifest_file = project.file_at("sfx.manifest") or project.path("music") / "sfx" / "manifest.json"
    sr = project.sr
    manifest = {}
    for name, item in items.items():
        missing = [k for k in ("file", "length_s") if k not in item]
        if missing:
            raise SystemExit(f"project.json: sfx.items.{name} needs {' and '.join(missing)}")
        x, hit = prepare(source_path(project, item["file"]), sr, item["length_s"], item.get("fade_s", 0.05), item.get("hit_at_peak", False), item.get("rate", 1.0))
        out = manifest_file.parent / f"{name}.wav"
        with replacing(out) as tmp:
            p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "-", "-c:a", "pcm_s24le", str(tmp)],
                               input=x.astype(np.float32).tobytes(), capture_output=True)
            if p.returncode:
                raise SystemExit(f"cannot write {out}:\n{p.stderr.decode('utf-8', 'replace')[-800:]}")
        manifest[name] = {"file": out.name, "t_hit": round(hit, 4), "seconds": round(len(x) / sr, 3)}
        print(name, json.dumps(manifest[name], ensure_ascii=False), flush=True)
    write_text(manifest_file, json.dumps(manifest, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
