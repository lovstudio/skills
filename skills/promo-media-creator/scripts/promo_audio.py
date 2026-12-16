#!/usr/bin/env python3
"""Build the SFX stem from timeline.sc.sfx and mix the two deliveries (with / without the music bed).

usage: promo_audio.py EPISODE [--bus -6] [--sting work/sting/sting.wav] [--sting-gain 0.40]

- every cue: the Freesound preview normalised to −1 dBFS peak, 5 ms fades, its table gain and the bus gain; align "peak" puts the
  sample's measured 10 ms energy peak (audio-manifest analysis) on the action frame, "start" starts the sample on it
- with music: public/audio/mix.m4a (koubo mix.py: voice + bed + shared outro) + stem      → audio/mix-promo.m4a
- without music: public/audio/voice.proc.wav + outro sting at timeline.end.from + stem      → audio/mix-promo-nobgm.m4a
Both pass through lov-logo-sting `media_end.py mix` (static gain to −16 LUFS-I, limiter to ≤ −3 dBTP). The processing is recorded in
the SFX folder's audio-manifest.json `changes` and FREESOUND-CREDITS.md; the preview files themselves stay untouched.
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np

SR = 48000
MEDIA_END = Path.home() / ".agents" / "skills" / "lov-logo-sting" / "scripts" / "media_end.py"


def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def write_wav(path, x):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-", "-c:a", "pcm_f32le", str(path)],
                   input=x.astype(np.float32).tobytes(), check=True)


def loudness(path):
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    tail = out[out.rfind("Summary:"):]
    get = lambda key: float(tail.split(key)[1].split()[0]) if key in tail else None  # noqa: E731
    return {"lufs": get("I:"), "tp": get("Peak:")}


def media_end_mix(mix, stem, frame, out, gain):
    if not MEDIA_END.exists():
        raise SystemExit(f"lov-logo-sting is required: {MEDIA_END} not found (npx -y lovstudio@latest skills add logo-sting -y)")
    subprocess.run(["python3", str(MEDIA_END), "mix", "--mix", str(mix), "--sting", str(stem), "--at-frame", str(frame), "--fps", "30",
                    "--out", str(out), "--gain", str(gain), "--target", "-16", "--tp", "-3.0"], check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("episode")
    ap.add_argument("--bus", type=float, default=-6.0, help="SFX bus gain dB after per-cue gains (dialogue first)")
    ap.add_argument("--sting", default=None, help="outro sting wav for the no-music mix (default work/sting/sting.wav)")
    ap.add_argument("--sting-gain", type=float, default=0.40)
    a = ap.parse_args()
    ep = Path(a.episode).resolve()
    pub = ep / "work" / "remotion" / "public"
    tl = json.loads((pub / "data" / "timeline.json").read_text())
    sc = tl.get("sc") or {}
    sfx_dir = pub / sc.get("sfxDir", "promo/sfx")
    man_path = sfx_dir / "audio-manifest.json"
    man = {x["file"]: x for x in json.loads(man_path.read_text())["assets"]}
    n = int(round(tl["durationInFrames"] / tl["fps"] * SR))
    stem = np.zeros((n, 2), dtype=np.float64)
    cache = {}
    for c in sc.get("sfx", []):
        f = c["file"]
        if f not in cache:
            x = decode(sfx_dir / f)
            x = x / (float(np.abs(x).max()) or 1.0) * 10 ** (-1 / 20)
            fade = int(0.005 * SR)
            x[:fade] *= np.linspace(0, 1, fade)[:, None]
            x[-fade:] *= np.linspace(1, 0, fade)[:, None]
            cache[f] = x
        x = cache[f] * 10 ** ((c["gain_db"] + a.bus) / 20)
        t0 = c["frame"] / tl["fps"] - (man[f]["analysis"]["energy_peak_seconds"] if c["align"] == "peak" else 0.0)
        i0 = max(0, int(round(t0 * SR)))
        i1 = min(n, i0 + len(x))
        stem[i0:i1] += x[: i1 - i0]
    stem_wav = pub / "audio" / "sfx-stem.wav"
    write_wav(stem_wav, stem)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        mix_a = td / "mix-a.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(pub / "audio" / "mix.m4a"), "-ar", str(SR), "-ac", "2", "-c:a", "pcm_f32le", str(mix_a)], check=True)
        media_end_mix(mix_a, stem_wav, 0, pub / "audio" / "mix-promo.m4a", 1.0)
        sting = Path(a.sting) if a.sting else ep / "work" / "sting" / "sting.wav"
        vs = td / "voice-sting.wav"
        if tl.get("end", {}).get("sting") and sting.exists():
            media_end_mix(pub / "audio" / "voice.proc.wav", sting, tl["end"]["from"], vs, a.sting_gain)
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(pub / "audio" / "voice.proc.wav"), "-c:a", "pcm_f32le", str(vs)], check=True)
        media_end_mix(vs, stem_wav, 0, pub / "audio" / "mix-promo-nobgm.m4a", 1.0)

    used = sorted({c["file"] for c in sc.get("sfx", [])})
    mj = json.loads(man_path.read_text())
    note = {"tool": "lov-promo-media-creator/promo_audio.py",
            "change": f"mix-time only: peak-normalised to -1 dBFS, 5 ms fade in/out, per-cue gain from timeline sc.sfx, SFX bus {a.bus:+.0f} dB"}
    for x in mj["assets"]:
        if x["file"] in used:
            x["changes"] = [c for c in x.get("changes", []) if c.get("tool") != note["tool"]] + [note]
    man_path.write_text(json.dumps(mj, ensure_ascii=False, indent=2))
    credits = sfx_dir / "FREESOUND-CREDITS.md"
    if credits.exists():
        marker = "## Processing"
        text = credits.read_text().split(marker)[0].rstrip()
        credits.write_text(text + f"\n\n{marker}\n\nAll files above are used unmodified on disk. At mix time each preview is peak-normalised to -1 dBFS, "
                           f"faded 5 ms in/out, given the per-cue gain listed in the timeline's `sc.sfx`, and an SFX bus gain of {a.bus:+.0f} dB.\n")
    print(json.dumps({"cues": len(sc.get("sfx", [])), "stem": loudness(stem_wav), "with_music": loudness(pub / "audio" / "mix-promo.m4a"),
                      "no_music": loudness(pub / "audio" / "mix-promo-nobgm.m4a")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
