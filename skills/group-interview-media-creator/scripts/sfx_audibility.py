#!/usr/bin/env python3
"""Sound effect audibility: octave-band energy with and without the effects, in the 120 ms after each hit.

  "$PY" scripts/sfx_audibility.py [NAME] [--version v0.1] [--strict] [--project project.json]

NAME defaults to main, and a clip key works too: a timeline with no sound effects, which every single-guest short is, says there is nothing to measure and exits 0.
The film is mixed once more without its sfx cue to get "everything else" (in a temporary folder, nothing of the delivered mix changes). An effect counts as audible
when some band rises by at least 3 dB, and as audible on a phone speaker when some band at 500 Hz or above rises by at least 3 dB.

These are levels, not taste: whether an effect sounds right is the author's call. WEAK lines are candidates to fix, so the exit
status is 0 unless --strict is given. Writes <paths.qc>/sfx-audibility-<version>-<NAME>.json.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np

from project_config import add_project_arg, load_project, write_text

OCTAVES_HZ = (63, 125, 250, 500, 1000, 2000, 4000, 8000)
PHONE_HZ = 500  # this octave band starts at 354 Hz: a phone speaker reproduces little below it, so a rise down there says nothing about phones
AUDIBLE_DB = 3
WINDOW_S = 0.12
PEAK_SEARCH_S = 0.6
BEFORE_PEAK_S = 0.02


def load(path, sr):
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def bands(x, sr):
    S = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    return {fc: S[(f >= fc / 2 ** 0.5) & (f < fc * 2 ** 0.5)].sum() + 1e-12 for fc in OCTAVES_HZ}


def rises(rest, full, sr):
    """dB rise per octave band between two equally long excerpts."""
    a, b = bands(rest, sr), bands(full, sr)
    return {k: 10 * np.log10(b[k] / a[k]) for k in a}


def row_for(name, t, rise):
    best = max(rise, key=rise.get)
    phone = max(v for k, v in rise.items() if k >= PHONE_HZ)
    return {"name": name, "t": round(t, 2), "best_hz": best, "rise_db": round(rise[best], 1), "phone_rise_db": round(phone, 1)}


def is_audible(row):
    return row["rise_db"] >= AUDIBLE_DB and row["phone_rise_db"] >= AUDIBLE_DB


def mix(project, voice, cues_file, tracks_file, out_dir):
    r = subprocess.run([project.python, str(project.mc_script("score_mix.py")), "--voice", str(voice), "--cues", str(cues_file),
                        "--tracks", str(tracks_file), "--out-dir", str(out_dir), "--stems"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"score_mix failed:\n{r.stdout[-800:]}\n{r.stderr[-800:]}")


def main():
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("name", nargs="?", default="main", help="timeline name (default main)")
    ap.add_argument("--version", help="version in artifact names (default: the timeline's version)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any effect is weak")
    a = ap.parse_args()
    project = load_project(a.project)
    sr = project.sr
    tl_file = project.timelines / f"{a.name}.json"
    if not tl_file.is_file():
        raise SystemExit(f"timeline not found: {tl_file} (run build_cut.py first)")
    tl = json.loads(tl_file.read_text(encoding="utf-8"))
    version = a.version or tl.get("version") or project.version
    layers = tl["cards"] + tl.get("callouts", []) + tl.get("inserts", [])  # cards and lov-interview-media-creator's layers
    events = [x for c in layers for x in c.get("sfx", [])]
    if not events:  # before the mix files, whose names only main_music.py uses: a short has its own folder, and no effects to look for in it
        print(f"{a.name}: no sound effects on this timeline, nothing to measure")
        return
    mdir = project.path("music") / version
    voice = project.path("audio") / f"voice-{project.tag(a.name, version)}.json"
    cues_file, tracks_file = mdir / f"cues-{a.name}.json", mdir / f"tracks-{a.name}.json"
    for f in (voice, cues_file, tracks_file):
        if not f.is_file():
            raise SystemExit(f"not found: {f} (run main_music.py first)")
    cues = json.loads(cues_file.read_text(encoding="utf-8"))
    if not any(c["id"] == "sfx" for c in cues["cues"]):
        print(f"{a.name}: no sound effects on this timeline, nothing to measure")
        return

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "cues.json").write_text(json.dumps({**cues, "cues": [c for c in cues["cues"] if c["id"] != "sfx"]}, ensure_ascii=False), encoding="utf-8")
        mix(project, voice, td / "cues.json", tracks_file, td / "a")
        mix(project, voice, cues_file, tracks_file, td / "b")
        rest = load(td / "a/stem-music.wav", sr) + load(td / "a/stem-voice.wav", sr)
        full = load(td / "b/stem-music.wav", sr) + load(td / "b/stem-voice.wav", sr)

    manifest_file = project.file_at("sfx.manifest") or project.path("music") / "sfx" / "manifest.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    offset = {}
    for k in {x["name"] for x in events}:
        y = load(manifest_file.parent / manifest[k]["file"], sr)
        # A slow attack such as a chime reads as nothing from its start: the window opens just before the sound's own peak.
        offset[k] = max(0.0, np.abs(y[:int(PEAK_SEARCH_S * sr)]).argmax() / sr - BEFORE_PEAK_S) - manifest[k]["t_hit"]
    rows = []
    n = int(WINDOW_S * sr)
    for c in layers:
        for x in c.get("sfx", []):
            t = x["at"] / tl["fps"]
            i = int((t + offset.get(x["name"], 0)) * sr)
            row = row_for(x["name"], t, rises(rest[i:i + n], full[i:i + n], sr))
            rows.append(row)
            print(f"{row['name']:8} t={t:6.2f}  best {row['best_hz']:5}Hz +{row['rise_db']:5.1f} dB   >={PHONE_HZ}Hz +{row['phone_rise_db']:5.1f} dB   {'OK' if is_audible(row) else 'WEAK'}")
    write_text(project.path("qc") / f"sfx-audibility-{project.tag(a.name, version)}.json", json.dumps(rows, ensure_ascii=False, indent=1))
    weak = sum(not is_audible(r) for r in rows)
    print(f"RESULT {len(rows) - weak} of {len(rows)} audible on a phone speaker, {weak} weak")
    if weak and a.strict:
        sys.exit(1)


if __name__ == "__main__":
    main()
