#!/usr/bin/env python3
"""Package the two deliveries after koubo finish.py rendered the film: remux both mixes by stream copy, verify, make a phone preview.

usage: package.py EPISODE --name NAME --version v0.x [--preview]

finish.py renders <name>-<version>.mp4 with an AAC track re-encoded by the renderer (about 2048 samples of encoder delay). This
script replaces that track with audio/mix-promo.m4a by stream copy and writes <name>-<version>-nobgm.mp4 with mix-promo-nobgm.m4a,
so the two files share one video stream and identical SFX timing. It then checks frame count, bt709 tags, loudness (−16 ±1 LUFS-I)
and true peak (≤ −1 dBTP), and with --preview writes qc/preview-<version>.mp4 (720 wide, about 1.5 Mbps) for phones.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames,color_primaries",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)["streams"][0]


def loudness(path):
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    tail = out[out.rfind("Summary:"):]
    get = lambda key: float(tail.split(key)[1].split()[0]) if key in tail else None  # noqa: E731
    return get("I:"), get("Peak:")


def remux(video, audio, out):
    tmp = out.with_suffix(".tmp.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c", "copy", "-shortest",
                    "-movflags", "+faststart", str(tmp)], check=True)
    tmp.replace(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("episode")
    ap.add_argument("--name", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--preview", action="store_true")
    a = ap.parse_args()
    ep = Path(a.episode).resolve()
    pub = ep / "work" / "remotion" / "public"
    tl = json.loads((pub / "data" / "timeline.json").read_text())
    d = ep / "deliverables" / a.version
    film = d / f"{a.name}-{a.version}.mp4"
    if not film.exists():
        sys.exit(f"{film} not found — run lov-koubo-media-creator finish.py first")
    nobgm = d / f"{a.name}-{a.version}-nobgm.mp4"
    remux(film, pub / "audio" / "mix-promo-nobgm.m4a", nobgm)
    remux(film, pub / "audio" / "mix-promo.m4a", film)
    report, ok = {}, True
    for f in (film, nobgm):
        st = probe(f)
        lufs, tp = loudness(f)
        checks = {"frames": int(st.get("nb_frames", 0)) == tl["durationInFrames"], "bt709": st.get("color_primaries") == "bt709",
                  "lufs": lufs is not None and -17 <= lufs <= -15, "true_peak": tp is not None and tp <= -1}
        ok &= all(checks.values())
        report[f.name] = {"frames": st.get("nb_frames"), "lufs": lufs, "true_peak": tp, "checks": checks}
    if a.preview:
        prev = ep / "qc" / f"preview-{a.version}.mp4"
        prev.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(film), "-c:v", "libx264", "-crf", "30", "-preset", "slow", "-vf", "scale=720:-2",
                        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(prev)], check=True)
        report["preview"] = str(prev)
    report["ok"] = ok
    print(json.dumps(report, ensure_ascii=False, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
