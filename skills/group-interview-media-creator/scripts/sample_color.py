#!/usr/bin/env python3
"""Measure a colour through the film's own colour chain, to paste into privacy.edge_scan colors.

  "$PY" scripts/sample_color.py SOURCE TIME --box x0 y0 x1 y1 [--project project.json]
  "$PY" scripts/sample_color.py --photo NAME --box x0 y0 x1 y1 [--project project.json]

The box is normalized to the upright frame, the same coordinates as the privacy boxes: put it on the clothes of the person who must not appear,
and on nothing else. A source goes through render_segment.py for a fifth of a second, because tone mapping moves a colour far enough that a value
read from the raw file would miss. A photo is read from <paths.photos>/<NAME>.jpg and converted to sRGB through its own profile, as a browser shows it.

Prints the median and the p10 and p90 of the box, then one line to paste into colors:

  {"rgb": [40, 60, 120], "tolerance": 24}

The tolerance covers the p10 to p90 spread plus a margin for what encoding does to the colour. A wide spread means the box holds more than one
colour, and a tolerance that wide would match the whole room, so the script says so: measure a smaller box, or list each colour on its own.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np

from project_config import add_project_arg, load_project

CLIP_S = 0.2
MIN_TOLERANCE = 12  # a flat colour still moves this much between encodes
ENCODE_MARGIN = 6
WIDE_SPREAD = 40


def box_errors(box) -> list:
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        return [f"--box 要满足 0 <= x0 < x1 <= 1、0 <= y0 < y1 <= 1：{list(box)}"]
    return []


def box_pixels(frames: np.ndarray, box) -> np.ndarray:
    """The pixels inside a normalized box, from an array of (frames, height, width, 3), as (n, 3)."""
    h, w = frames.shape[1:3]
    x0, y0, x1, y1 = box
    return frames[:, math.floor(y0 * h):math.ceil(y1 * h), math.floor(x0 * w):math.ceil(x1 * w)].reshape(-1, 3)


def color_stats(pixels: np.ndarray) -> dict:
    p10, median, p90 = np.percentile(pixels, [10, 50, 90], axis=0)
    spread = float(max((p90 - median).max(), (median - p10).max()))
    return {"pixels": int(len(pixels)), "median": [int(round(v)) for v in median], "p10": [int(round(v)) for v in p10], "p90": [int(round(v)) for v in p90],
            "spread": round(spread, 1)}


def color_entry(stats: dict) -> dict:
    return {"rgb": stats["median"], "tolerance": max(MIN_TOLERANCE, int(math.ceil(stats["spread"])) + ENCODE_MARGIN)}


def source_frames(project, source: str, t: float) -> np.ndarray:
    """RGB frames decoded the way privacy_scan.py decodes the film, so the number measured here is the number it compares against."""
    project.path("cache").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=project.path("cache"), prefix="sample-") as td:
        clip = Path(td) / "sample.mp4"
        r = subprocess.run([project.python, "-B", str(project.script("render_segment.py")), source, f"{t:.3f}", str(CLIP_S), str(clip), "--project", str(project.file)],
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"render_segment failed on {source} at {t:.3f}:\n{r.stderr[-800:]}")
        d = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(clip), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
        if d.returncode:
            raise SystemExit(f"cannot decode the sample of {source}:\n{d.stderr.decode('utf-8', 'replace')[-800:]}")
    return np.frombuffer(d.stdout, np.uint8).reshape(-1, project.height, project.width, 3)


def photo_frames(project, name: str) -> np.ndarray:
    from PIL import Image, ImageCms

    file = project.path("photos") / f"{name}.jpg"
    if not file.is_file():
        raise SystemExit(f"photo not found: {file} (run prepare_photos.py first)")
    with Image.open(file) as im:
        icc = im.info.get("icc_profile")
        rgb = im.convert("RGB")
    if icc:
        rgb = ImageCms.profileToProfile(rgb, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB")
    return np.asarray(rgb, np.uint8)[None]


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("source", nargs="?", metavar="SOURCE", help="source name from project.json")
    ap.add_argument("time", nargs="?", type=float, metavar="TIME", help="source second")
    ap.add_argument("--photo", metavar="NAME", help="a photo in paths.photos, instead of SOURCE TIME")
    ap.add_argument("--box", nargs=4, type=float, required=True, metavar=("x0", "y0", "x1", "y1"), help="normalized box on the upright frame")
    a = ap.parse_args()
    if bool(a.photo) == (a.source is not None) or (a.source is not None and a.time is None):
        ap.error("give SOURCE TIME, or --photo NAME")
    errs = box_errors(a.box)
    if errs:
        raise SystemExit("\n".join(errs))
    project = load_project(a.project)
    frames = photo_frames(project, a.photo) if a.photo else source_frames(project, a.source, a.time)
    stats = color_stats(box_pixels(frames, a.box))
    where = f"photo {a.photo}" if a.photo else f"{a.source} {a.time:.3f}"
    print(f"{where}  box {a.box}  {stats['pixels']} px over {len(frames)} frame(s)")
    print(f"median RGB {stats['median']}  p10 {stats['p10']}  p90 {stats['p90']}")
    if stats["spread"] > WIDE_SPREAD:
        print(f"注意：p10 到 p90 偏离中位数 {stats['spread']}，框里不止一种颜色。这个容差会到处命中：缩小框，或者分开量每种颜色。")
    print(json.dumps(color_entry(stats)))


if __name__ == "__main__":
    main()
