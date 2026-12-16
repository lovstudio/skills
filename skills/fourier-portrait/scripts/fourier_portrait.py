#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy>=1.26",
#   "opencv-python-headless>=4.9",
#   "scipy>=1.11",
#   "skia-python>=87.6",
#   "matplotlib>=3.8",
#   "segno>=1.6",
# ]
# ///
"""Photo -> line art -> Fourier epicycles -> cinematic vertical MP4 with narration, music and effects.

  uv run fourier_portrait.py --photo me.heic --workdir work --stills-only            # QC stills only
  uv run fourier_portrait.py --photo me.heic --workdir work --out out.mp4 \\
      --title "..." --logo logo-white.png --music track.mp3 --narration narration.json \\
      --cta-name "..." --cta-url "..." --cta-qr "https://..."

Work files land in --workdir: lineart.png, stills/, stills_sheet.jpg, tts/, video.mp4, mix.wav,
video_sheet.jpg and report.json. Narration needs VOICENGINE_API_KEY; without --music the cut has
effects and narration only.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import audio  # noqa: E402
import fourier  # noqa: E402
import lineart  # noqa: E402
import render  # noqa: E402
import tts  # noqa: E402
from timeline import Timeline  # noqa: E402

DEFAULT_NARRATION = {"lines": [
    {"anchor": "intro", "text": "一张照片，能只用旋转的圆画出来吗？"},
    {"anchor": "idea", "text": "任何一条闭合曲线，都能用一串旋转的圆来逼近。"},
    {"anchor": "detail", "text": "圆越多，细节越多。"},
    {"anchor": "zoom", "text": "放大看，越小的圆，转得越快。"},
    {"anchor": "final", "text": "{N} 个圆，误差只剩 {ERR}%。", "say": "{N_ZH}个圆，误差只剩百分之{ERR_ZH}。"},
    {"anchor": "reveal", "text": "这就是傅里叶级数。"},
]}

DIGITS = "零一二三四五六七八九"


def zh_int(n):
    """Chinese reading of 0..9999 (1024 -> 一千零二十四)."""
    if n == 0:
        return DIGITS[0]
    out, zero = "", False
    for value, unit in ((1000, "千"), (100, "百"), (10, "十"), (1, "")):
        d = n // value % 10
        if d:
            if zero and out:
                out += DIGITS[0]
            out += ("" if (unit == "十" and d == 1 and not out) else DIGITS[d]) + unit
            zero = False
        elif out:
            zero = True
    return out


def zh_decimal(text):
    whole, _, frac = text.partition(".")
    return zh_int(int(whole)) + ("点" + "".join(DIGITS[int(c)] for c in frac) if frac else "")


def contact_sheet(inputs, out, *, cols, rows, fps_filter=""):
    vf = f"{fps_filter}scale=270:-1,tile={cols}x{rows}:padding=4:color=gray"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-vf", vf, "-frames:v", "1", str(out)], check=True)


def place_narration(lines, tl, gap=0.3):
    """Start each line at its anchor or after the previous line; returns placed lines."""
    anchors, placed, prev_end = tl.anchors(), [], 0.0
    for ln in lines:
        if ln["anchor"] not in anchors:
            continue
        start = max(anchors[ln["anchor"]], prev_end + gap)
        placed.append({**ln, "start": round(start, 3), "end": round(start + ln["seconds"], 3)})
        prev_end = start + ln["seconds"]
    return placed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo", required=True, type=Path)
    ap.add_argument("--out", type=Path, help="output .mp4 (omit with --stills-only)")
    ap.add_argument("--workdir", type=Path, default=Path("fourier-work"))
    ap.add_argument("--mode", choices=["complex", "xy"], default="complex",
                    help="complex: one chain whose tip is the pen (default); xy: x and y chains like the classic clip")
    ap.add_argument("--title", default="")
    ap.add_argument("--logo", type=Path, help="light logo PNG for the dark background")
    ap.add_argument("--title-font", default="Songti SC")
    ap.add_argument("--ui-font", default="PingFang SC", help="captions and card text (needs CJK glyphs)")
    # line art
    ap.add_argument("--crop", default="auto", help="auto (face-based bust) | full | x0,y0,x1,y1 fractions")
    ap.add_argument("--block", type=int, default=35)
    ap.add_argument("--offset", type=int, default=9, help="adaptive threshold offset; higher = less ink")
    ap.add_argument("--blur", type=float, default=2.0)
    ap.add_argument("--min-area", type=int, default=150, help="drop ink specks smaller than this (px)")
    ap.add_argument("--no-thin-lines", action="store_true", help="skip the glasses-frame detector")
    ap.add_argument("--points", type=int, default=8192)
    # timeline
    ap.add_argument("--stages", default="1,2,4,8,16,32,64,128,256,512,1024")
    ap.add_argument("--stage-seconds", default="1.4,1.4,1.6,1.8,2.0,2.4,2.8,3.2,6.8,4.0,5.2")
    ap.add_argument("--zoom-stage", default="auto", help="stage index for the slow-motion zoom, auto or none")
    ap.add_argument("--intro", type=float, default=4.2)
    ap.add_argument("--reveal", type=float, default=6.5)
    ap.add_argument("--fps", type=int, default=30)
    # sound
    ap.add_argument("--music", type=Path, help="instrumental music bed (generate one with bgm.py)")
    ap.add_argument("--impact-at", default="auto",
                    help="auto: land the reveal impact on the music's main drop; none; or seconds")
    ap.add_argument("--music-offset", type=float, default=0.0, help="seconds skipped at the start of the music")
    ap.add_argument("--narration", default="none", help="none | default | path to a narration JSON")
    ap.add_argument("--speaker", default=tts.DEFAULT_SPEAKER)
    ap.add_argument("--rate", type=int, default=8, help="Seed-TTS speech_rate (-50..100)")
    # call to action
    ap.add_argument("--cta-name", default="")
    ap.add_argument("--cta-name-en", default="")
    ap.add_argument("--cta-line", default="")
    ap.add_argument("--cta-badge", default="")
    ap.add_argument("--cta-url", default="", help="shown as text")
    ap.add_argument("--cta-qr", default="", help="full URL encoded in the QR code")
    ap.add_argument("--cta-seconds", type=float, default=6.0, help="minimum card time; extended to fit narration")
    ap.add_argument("--stills-only", action="store_true")
    a = ap.parse_args()

    stages = [int(v) for v in a.stages.split(",")]
    secs = [float(v) for v in a.stage_seconds.split(",")]
    if len(stages) != len(secs):
        ap.error("--stages and --stage-seconds need the same number of entries")
    if not a.stills_only and not a.out:
        ap.error("--out is required unless --stills-only")
    for p, what in ((a.photo, "photo"), (a.logo, "logo"), (a.music, "music")):
        if p and not p.is_file():
            ap.error(f"{what} not found: {p}")
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found on PATH")
    a.workdir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    ink, cutout, meta = lineart.make_lineart(a.photo, a.workdir, crop=a.crop, block=a.block, offset=a.offset,
                                             blur=a.blur, min_area=a.min_area, thin_lines=not a.no_thin_lines)
    z = fourier.resample(fourier.order_contours(ink), a.points)
    np.save(a.workdir / "path.npy", z)
    sp = fourier.spectrum(z, a.mode)
    print(f"[lineart] segmented={meta['segmented']} faces={len(meta['faces'])} crop={meta['crop']}")

    # --- timeline, fitted to the music's drop when there is one
    drop = None
    if a.music and a.impact_at == "auto":
        drop, step, track_len = audio.suggest_drop(a.music)
        print(f"[music] {track_len}s, main drop at {drop}s (+{step} dB)")
    elif a.impact_at not in ("auto", "none"):
        drop = float(a.impact_at)
    if drop:
        factor = (drop - a.music_offset - 0.6 - a.intro) / sum(secs)
        if 0.7 <= factor <= 1.5:
            secs = [round(v * factor, 3) for v in secs]
            print(f"[timeline] stage durations x{factor:.3f} so the impact lands on {drop}s")
        else:
            print(f"[timeline] drop at {drop}s would need x{factor:.2f}; keeping default timing")
    if a.zoom_stage == "auto":
        zoom = stages.index(256) if (a.mode == "complex" and 256 in stages) else None
    else:
        zoom = None if a.zoom_stage == "none" else int(a.zoom_stage)
    cta = None
    if a.cta_name:
        cta = render.CTA(a.cta_name, a.cta_name_en, a.cta_line, a.cta_badge, a.cta_url, a.cta_qr)
    tl = Timeline(stages, secs, intro=a.intro, reveal=a.reveal, cta=a.cta_seconds if cta else 0.0, zoom_stage=zoom)

    # --- narration (placed on timeline anchors; the card stays up until the last line ends)
    errors = [fourier.relative_error(z, fourier.reconstruct(sp, n, 2 * np.pi * np.arange(len(z)) / len(z))) for n in stages]
    err_txt = f"{errors[-1] * 100:.2f}"
    fill = {"N": str(stages[-1]), "ERR": err_txt, "N_ZH": zh_int(stages[-1]), "ERR_ZH": zh_decimal(err_txt)}
    placed = []
    if a.narration != "none":
        spec = DEFAULT_NARRATION if a.narration == "default" else json.loads(Path(a.narration).read_text())
        lines = [{**ln, "text": ln["text"].format(**fill), "say": (ln.get("say") or ln["text"]).format(**fill)}
                 for ln in spec["lines"]]
        voiced = tts.synthesize(lines, a.workdir / "tts", speaker=spec.get("speaker", a.speaker),
                                rate=spec.get("rate", a.rate), ledger=a.workdir / "costs.jsonl")
        lines = [{**ln, "wav": v["wav"], "seconds": v["seconds"]} for ln, v in zip(lines, voiced)]
        placed = place_narration(lines, tl)
        if cta and placed:
            tl.cta = max(tl.cta, placed[-1]["end"] - tl.cta_start + 1.6)
        for ln in placed:
            print(f"  [{ln['start']:6.2f}-{ln['end']:6.2f}] {ln['text']}")

    style = render.Style(fps=a.fps, title=a.title, logo=a.logo, title_font=a.title_font, ui_font=a.ui_font, cta=cta,
                         captions=[(ln["start"], ln["end"], ln["text"]) for ln in placed])
    scene = render.Scene(z, sp, ink, cutout, style, tl)
    for n, e in zip(stages, scene.errors):
        print(f"  N={n:<5d} error={e * 100:.2f}%")
    print(f"  decay ~ k^-{scene.decay:.2f}; duration {tl.duration:.1f}s")

    zs = tl.stage_start[zoom] if zoom is not None else tl.stage_start[-3]
    still_times = [0.4, 1.7, 3.5, tl.stage_start[1] + 0.3, tl.stage_start[5] + 0.8, zs + 2.5,
                   tl.stage_start[-1] + 2.0, tl.draw_end + 0.7, tl.draw_end + 1.4, tl.draw_end + 4.0]
    if cta:
        still_times += [tl.cta_start + 3.0]
    still_times.append(tl.duration - 0.1)
    out = None if a.stills_only else a.workdir / "video.mp4"
    render.render(scene, out, stills_dir=a.workdir / "stills", still_times=still_times)
    contact_sheet(["-pattern_type", "glob", "-i", str(a.workdir / "stills" / "still_*.png")],
                  a.workdir / "stills_sheet.jpg", cols=6, rows=2)

    report = {"photo": str(a.photo), "mode": a.mode, "lineart": meta, "points": a.points,
              "stages": [{"n": n, "start": round(t, 2), "seconds": s, "error": round(e, 6)}
                         for n, t, s, e in zip(stages, tl.stage_start, secs, scene.errors)],
              "decay_exponent": round(scene.decay, 3), "impact_at": round(tl.draw_end + 0.6, 2),
              "duration": round(tl.duration, 2), "fps": a.fps,
              "narration": [{k: ln[k] for k in ("anchor", "text", "start", "end")} for ln in placed],
              "music": str(a.music) if a.music else None, "stills_sheet": str(a.workdir / "stills_sheet.jpg")}
    if out:
        mix = a.workdir / "mix.wav"
        report["audio"] = audio.build_mix(mix, duration=tl.duration, cues=tl.cues(), narration=placed, music=a.music,
                                          impact_t=tl.draw_end + 0.6, music_offset=a.music_offset)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-i", str(mix), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                        str(a.out)], check=True)
        contact_sheet(["-i", str(a.out)], a.workdir / "video_sheet.jpg", cols=8, rows=2,
                      fps_filter=f"fps={16 / tl.duration:.4f},")
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                "format=duration,size:stream=codec_type,codec_name,width,height",
                                "-of", "json", str(a.out)], capture_output=True, text=True)
        report.update(output=str(a.out), video_sheet=str(a.workdir / "video_sheet.jpg"),
                      ffprobe=json.loads(probe.stdout or "{}"))
    report["elapsed_seconds"] = round(time.time() - t0, 1)
    (a.workdir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(f"[done] {report['elapsed_seconds']}s, report: {a.workdir / 'report.json'}")


if __name__ == "__main__":
    main()
