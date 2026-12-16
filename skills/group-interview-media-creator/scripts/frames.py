#!/usr/bin/env python3
"""Contact sheets and frame strips, for reading what a source shows.

  "$PY" scripts/frames.py sheets [CLIP_A CLIP_B] [--step 10] [--project project.json]
  "$PY" scripts/frames.py at CLIP_A 12.5 80 301.2 [--w 270] [--out strip.jpg] [--project project.json]

sheets: one frame every sources.<name>.contact_step_s seconds (or --step), starting 1 s in, pasted into sheets of
10 by 4 with time codes. Frames go to paths.frames/<src>/, sheets to paths.frames/sheet_<src>_NN.jpg.

at: the given source seconds of one source, as one horizontal strip in paths.frames/adhoc/ unless --out says
otherwise. The path of the strip is printed.

The tone mapping here is only for seeing content. This ffmpeg mobius curve ignores Dolby Vision metadata and is
not the Apple mapping that render_segment.py uses, so walls and skin come out in different colours from the film.
Never judge colour, skin or exposure from these frames; look at a mezzanine for that.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True

from project_config import add_project_arg, load_project, replacing

HDR_TRANSFERS = ("arib-std-b67", "smpte2084")
DEFAULT_STEP_S = 10.0
WORKERS = 6
COLS, ROWS = 10, 4
SHEET_LABEL_H, STRIP_LABEL_H = 24, 22
SHEET_CELL_W = {"portrait": 180, "landscape": 320}


class FrameNotGrabbed(Exception):
    """Raised inside replacing(), which then leaves dst as it was. Callers get it back as text: one lost frame is a black cell, not the end of the sheet."""


def probe(path: Path) -> dict:
    """Duration, transfer curve and display size. ffmpeg applies the rotation itself when it decodes."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-print_format", "json",
                        "-show_format", "-show_streams", str(path)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffprobe failed on {path.name}: {r.stderr.strip()[-500:]}")
    d = json.loads(r.stdout)
    if not d.get("streams"):
        raise SystemExit(f"{path.name}: no video stream")
    s = d["streams"][0]
    duration = d.get("format", {}).get("duration") or s.get("duration")
    if duration is None:
        raise SystemExit(f"{path.name}: ffprobe reports no duration")
    rotation = s.get("tags", {}).get("rotate", 0)
    for side in s.get("side_data_list") or []:
        if side.get("side_data_type") == "Display Matrix" and "rotation" in side:
            rotation = side["rotation"]
    w, h = s["width"], s["height"]
    if abs(int(round(float(rotation)))) % 180 == 90:
        w, h = h, w
    return {"duration": float(duration), "transfer": s.get("color_transfer"), "display": (w, h)}


def view_filter(transfer: str | None) -> str:
    """The chain ends in plain 8-bit bt709. SDR sources need none of it: forcing an HDR input curve on them skews the picture."""
    if transfer not in HDR_TRANSFERS:
        return ""
    return (f"zscale=tin={transfer}:min=bt2020nc:pin=bt2020:t=linear:npl=203,format=gbrpf32le,"
            "zscale=p=bt709,tonemap=tonemap=mobius:param=0.3:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,")


def frame_height(w: int, display: tuple) -> int:
    return int(w * display[1] / display[0]) // 2 * 2


def contact_times(duration: float, step: float) -> list:
    """Starts 1 s in, stops short of the end where seeking can come back empty. A very short source still gets one frame."""
    times = [t for t in (i * step + 1.0 for i in range(int(duration // step) + 1)) if t < duration - 0.3]
    return times or [duration / 2]


def grab(source: Path, t: float, dst: Path, vf: str, quality: int) -> str | None:
    """One frame into dst, returning an error message or None. dst only ever appears complete, because it doubles as the cache."""
    if dst.exists():
        return None
    try:
        with replacing(dst) as tmp:
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(source),
                                "-frames:v", "1", "-vf", vf, "-q:v", str(quality), str(tmp)], capture_output=True, text=True)
            if r.returncode or not tmp.is_file():
                raise FrameNotGrabbed(f"{dst.name}: {r.stderr.strip()[-300:] or 'ffmpeg wrote no frame'}")
    except FrameNotGrabbed as e:
        return str(e)
    return None


def label_font(size: int):
    """A monospaced face by name, so that Pillow searches the system font folders; its built-in font otherwise."""
    from PIL import ImageFont

    for name in ("Menlo.ttc", "DejaVuSansMono.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except (OSError, ImportError):  # ImportError: a Pillow built without FreeType
            continue
    try:
        return ImageFont.load_default(size)
    except (TypeError, ImportError):  # Pillow before 10.1 has no size argument; without FreeType it cannot scale
        return ImageFont.load_default()


def build_sheets(key: str, jobs: list, w: int, h: int, out_dir: Path) -> None:
    """jobs is [(time, frame path)]. A frame that could not be grabbed leaves a black cell with its time code."""
    from PIL import Image, ImageDraw

    font = label_font(18)
    per = COLS * ROWS
    for s in range(0, len(jobs), per):
        sheet = Image.new("RGB", (COLS * w, ROWS * (h + SHEET_LABEL_H)), "black")
        draw = ImageDraw.Draw(sheet)
        for i, (t, p) in enumerate(jobs[s:s + per]):
            x, y = (i % COLS) * w, (i // COLS) * (h + SHEET_LABEL_H)
            if p.exists():
                with Image.open(p) as im:
                    sheet.paste(im, (x, y + SHEET_LABEL_H))
            m, sec = divmod(int(t), 60)
            draw.text((x + 4, y + 2), f"{m:02d}:{sec:02d}", fill="yellow", font=font)
        with replacing(out_dir / f"sheet_{key}_{s // per + 1:02d}.jpg") as tmp:
            sheet.save(tmp, quality=80)


def contact_sheets(project, key: str, step: float | None) -> list:
    """Returns the frames that failed. A gap in a contact sheet hides exactly what someone came to check, so callers must report it."""
    source = project.source_file(key)
    if not source.is_file():
        raise SystemExit(f"source file not found: {source}")
    info = probe(source)
    if step is None:
        step = float(project.sources[key].get("contact_step_s", DEFAULT_STEP_S))
    if step <= 0:
        raise SystemExit(f"{key}: the contact sheet step must be positive")
    w = SHEET_CELL_W["portrait" if info["display"][1] >= info["display"][0] else "landscape"]
    h = frame_height(w, info["display"])
    vf = f"{view_filter(info['transfer'])}scale={w}:{h}"
    out = project.path("frames")
    frames_dir = out / key
    frames_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(t, frames_dir / f"{key}_{t:07.1f}.jpg") for t in contact_times(info["duration"], step)]
    with ThreadPoolExecutor(WORKERS) as ex:
        errors = [e for e in ex.map(lambda job: grab(source, job[0], job[1], vf, 4), jobs) if e]
    build_sheets(key, jobs, w, h, out)
    print(key, len(jobs), "frames", flush=True)
    return errors


def frame_strip(project, key: str, times: list, w: int, out: str | None) -> Path:
    from PIL import Image, ImageDraw

    source = project.source_file(key)
    if not source.is_file():
        raise SystemExit(f"source file not found: {source}")
    info = probe(source)
    h = frame_height(w, info["display"])
    vf = f"{view_filter(info['transfer'])}scale={w}:{h}"
    adhoc = project.path("frames") / "adhoc"
    adhoc.mkdir(parents=True, exist_ok=True)
    font = label_font(16)
    sheet = Image.new("RGB", (w * len(times), h + STRIP_LABEL_H), "black")
    draw = ImageDraw.Draw(sheet)
    for i, t in enumerate(times):
        p = adhoc / f"{key}_{t:08.2f}_{w}.jpg"
        error = grab(source, t, p, vf, 3)
        if error:
            raise SystemExit(f"could not grab {t} s from {key}: {error}")
        with Image.open(p) as im:
            sheet.paste(im, (i * w, STRIP_LABEL_H))
        m, s = divmod(t, 60)
        draw.text((i * w + 4, 3), f"{int(m):02d}:{s:04.1f}", fill="yellow", font=font)
    path = Path(out) if out else adhoc / f"strip_{key}_{times[0]:.1f}-{times[-1]:.1f}.jpg"
    with replacing(path) as tmp:
        sheet.save(tmp, quality=85)
    return path


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sheets = sub.add_parser("sheets", help="contact sheets at an interval")
    sheets.add_argument("names", nargs="*", help="source names (default: every source in project.json)")
    sheets.add_argument("--step", type=float, help="seconds between frames (default: sources.<name>.contact_step_s, then 10)")
    at = sub.add_parser("at", help="one strip of frames at given source seconds")
    at.add_argument("name", help="source name")
    at.add_argument("times", nargs="+", type=float, metavar="T", help="source seconds")
    at.add_argument("--w", type=int, default=270, help="frame width (default: 270)")
    at.add_argument("--out", help="strip path (default: paths.frames/adhoc/strip_<src>_<first>-<last>.jpg)")
    for parser in (sheets, at):
        # SUPPRESS, or the subcommand's empty default would overwrite a --project given before it.
        parser.add_argument("--project", default=argparse.SUPPRESS, help="path to project.json")
    a = ap.parse_args()

    project = load_project(a.project)
    if a.cmd == "at":
        if a.w <= 0:
            ap.error("--w must be positive")
        print(frame_strip(project, a.name, a.times, a.w, a.out))
        return
    names = a.names or project.source_names()
    if not names:
        raise SystemExit("project.json lists no sources")
    errors = [e for n in names for e in contact_sheets(project, n, a.step)]
    if errors:
        raise SystemExit(f"{len(errors)} frames could not be grabbed and show as black cells; first error:\n{errors[0]}")


if __name__ == "__main__":
    main()
