#!/usr/bin/env python3
"""Single-guest covers (3:4, 1080x1440): the frame the design file names, retouched, cropped around the face, titled with the guest's own words.

  "$PY" scripts/make_covers.py guest_a guest_b [--project project.json]

Reads <paths.clips>/<KEY>.design.json: cover_frame {source, time}, cover_hook (what the guest said, up to two lines), cover_shade (optional).
The series bar reads "<brand.series> · <name>", where name is the guest's name tag in the design, then clips.<KEY>.label.

Writes <paths.covers>/<KEY>.png, <paths.covers>/<KEY>-props.json and public/cover/<KEY>.jpg. The props stay on disk so that a later change
to one cover does not have to be reconstructed from an old session. After the last cover, lov-channels-cover's wall_preview.py, when it is
installed, tiles every single-guest cover the way the profile wall crops them, into <paths.covers>/covers-wall.png.

The words on every cover asked for pass the copy gate before the first frame is rendered: the hook and the series bar, through
privacy.copy_problems (reversal lines and banned terms). The hook's two lines are read as one sentence.

Each frame passes the privacy gate before it is used: source-time zones before anything is rendered, then frame regions against the crop
the cover actually shows. Nothing is written for a frame that fails.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

from PIL import Image

import privacy
from project_config import add_project_arg, load_project, replacing, run_with_report, validate_key

COVER_W, COVER_H = 1080, 1440
DEFAULT_FACE = (0.35, 0.30, 0.65, 0.55)  # no face found: a seated guest's head sits about here in a portrait frame
FACE_AT = 0.58  # face centre at 58% of the cover height, which leaves the top for the title
TITLE_TOP = 110
TITLE_MAX_SIZE = 150
TITLE_WIDTH = 860  # leaves room for the second line's indent and the stroke, so a line never wraps
FACE_CLEARANCE = 30
SERIES_BAR = 92 + 118  # bottom offset and height of the series bar in Cover.tsx
SECOND_LINE_DX = 30
ACCENT_MAX_CHARS = 5  # a short second line carries the punch, so it takes the accent colour


def hook_lines(hook: str) -> list:
    lines = [line.strip() for line in hook.split("\n") if line.strip()][:2]
    if not lines:
        raise SystemExit("cover_hook is empty: the title is what the guest said, and it cannot be left out")
    return lines


def cover_layout(face, frame_size, hook: str) -> dict:
    """Where the crop and the title go, from the face box and the frame's shape. The window is what privacy.still_errors has to see."""
    lines = hook_lines(hook)
    x0, y0, x1, y1 = face
    fy = (y0 + y1) / 2
    h = COVER_H * frame_size[0] / (COVER_W * frame_size[1])  # share of the frame height a width-filling 3:4 crop keeps
    if h >= 1:
        raise SystemExit(f"frame {frame_size[0]}x{frame_size[1]} is not taller than the 3:4 cover")
    pos_y = min(1.0, max(0.0, (fy - FACE_AT * h) / (1 - h)))
    top_px = (y0 - pos_y * (1 - h)) / h * COVER_H
    bottom_px = (y1 - pos_y * (1 - h)) / h * COVER_H
    longest = max(len(line) for line in lines)
    size = int(min(TITLE_MAX_SIZE, TITLE_WIDTH / (max(1, longest) + 0.4)))
    block = len(lines) * size * 1.14 + 20
    title_top = TITLE_TOP
    if title_top + block > top_px - FACE_CLEARANCE:  # the title would cover the face, so it moves below the face and above the series bar
        title_top = int(max(bottom_px + FACE_CLEARANCE, COVER_H - SERIES_BAR - 40 - block))
    y_start = pos_y * (1 - h)
    return {"face_y": fy, "pos_y": pos_y, "window": (0.0, y_start, 1.0, y_start + h), "top_px": top_px, "bottom_px": bottom_px,
            "lines": lines, "size": size, "title_top": title_top}


def cover_props(project, key: str, design: dict, layout: dict) -> dict:
    series = project.get("brand.series")
    if not series:
        raise SystemExit("project.json: brand.series is required for the series bar")
    lines, size = layout["lines"], layout["size"]
    words = [[{"text": lines[0], "size": size}]]
    if len(lines) > 1:
        words.append([{"text": lines[1], "size": size, "accent": len(lines[1]) <= ACCENT_MAX_CHARS, "dx": SECOND_LINE_DX}])
    return {"bg": f"cover/{key}.jpg", "focusX": 0.5, "focusY": round(layout["pos_y"], 4), "zoom": 1.0, "titleTop": layout["title_top"],
            "shade": design.get("cover_shade", 0.15), "series": series_bar(project, key, design), "stamp": "", "lines": words}


def guest_name(project, key: str, design: dict) -> str:
    for segment in design.get("segments", []):
        tag = segment.get("tag") or {}
        if tag.get("name") and tag.get("style") != "voice":
            return tag["name"]
    return project.clip_label(key)


def series_bar(project, key: str, design: dict) -> str:
    return f"{project.get('brand.series')} · {guest_name(project, key, design)}"


def copy_errors(project, key: str, design: dict) -> list:
    """Reasons the words on this cover cannot go out. The hook is read joined up, as it reads on the cover: a reversal split over its two lines is still one."""
    matchers = privacy.term_matchers(project)
    errs = []
    for label, text in (("cover_hook", "".join(hook_lines(design.get("cover_hook", "")))), ("系列条", series_bar(project, key, design))):
        errs += [f"封面 {key} {label}「{text}」{problem}" for problem in privacy.copy_problems(text, matchers)]
    return errs


def read_design(project, key: str) -> dict:
    file = project.path("clips") / f"{key}.design.json"
    if not file.is_file():
        raise SystemExit(f"design file not found: {file}")
    return json.loads(file.read_text(encoding="utf-8"))


def gate_configs(project) -> tuple:
    return privacy.load_zones(project), privacy.load_photo_config(project)


def run(cmd, **kwargs) -> subprocess.CompletedProcess:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kwargs)
    if r.returncode:
        raise SystemExit(f"FAILED {' '.join(str(c) for c in cmd)[:220]}\n{r.stderr[-1500:]}")
    return r


def render_frame(project, source: str, t: float, jpg: Path) -> None:
    jpg.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=project.path("covers")) as td:
        clip = Path(td) / "frame.mp4"
        run([project.python, "-B", project.script("render_segment.py"), source, f"{t:.3f}", "0.2", clip, "--project", project.file])
        with replacing(jpg) as tmp:
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", clip, "-frames:v", "1", "-q:v", "2", tmp])


def face_box(project, jpg: Path) -> tuple:
    faces = list(json.loads(run([project.tool("photofaces"), jpg]).stdout).values())[0]
    if not faces:
        return DEFAULT_FACE
    x0, y0, x1, y1, _ = max(faces, key=lambda f: (f[2] - f[0]) * (f[3] - f[1]))
    return (x0, y0, x1, y1)


def still(project, png: Path, props_file: Path) -> None:
    binary = project.path("remotion") / "node_modules" / ".bin" / "remotion"
    if not binary.exists():
        raise SystemExit(f"{binary} not found: run npm install in {binary.parents[2]}, or setup_project.py --node-modules PATH")
    project.path("cache").mkdir(parents=True, exist_ok=True)
    # A private TMPDIR: when a still is interrupted, Remotion leaves its bundle in the temp directory and nothing else cleans it up.
    with tempfile.TemporaryDirectory(dir=project.path("cache"), prefix="still-") as td, replacing(png) as tmp:
        run([binary, "still", "src/index.ts", "Cover3x4", tmp, f"--props={props_file}", "--log=error"],
            cwd=project.path("remotion"), env={**os.environ, "TMPDIR": td})


def make_cover(project, key: str, zones: list, cfg: dict) -> None:
    design = read_design(project, key)
    if "cover_frame" not in design:  # build_clips.py accepts an end_photo without one, so a design can get this far
        raise SystemExit(f"{key}.design.json: cover_frame is required for a cover: {{\"source\": ..., \"time\": ...}}")
    errs = copy_errors(project, key, design)
    if errs:
        raise SystemExit("文案门禁没过，没有渲染：\n" + "\n".join(errs))
    source, t = design["cover_frame"]["source"], float(design["cover_frame"]["time"])
    hits = privacy.picture_zone_hits(zones, source, t)
    if hits:
        raise SystemExit(f"封面 {key} {source} {t:.2f} 落在禁用区间 {hits[0]['id']}（{hits[0]['reason']}）")
    out = project.path("covers")
    out.mkdir(parents=True, exist_ok=True)
    jpg = project.public / "cover" / f"{key}.jpg"
    render_frame(project, source, t, jpg)
    with Image.open(jpg) as im:
        frame_size = im.size
    layout = cover_layout(face_box(project, jpg), frame_size, design.get("cover_hook", ""))
    errs = privacy.still_errors(zones, cfg, source, t, layout["window"], label=f"封面 {key}")
    if errs:
        jpg.unlink()  # public/ is served to every render, so a frame that failed its gate does not stay there
        raise SystemExit("\n".join(errs))
    props = cover_props(project, key, design, layout)
    props_file = out / f"{key}-props.json"
    with replacing(props_file) as tmp:
        tmp.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
    png = out / f"{key}.png"
    still(project, png, props_file)
    print(json.dumps({"key": key, "png": str(png), "face_y": round(layout["face_y"], 3), "pos_y": round(layout["pos_y"], 3),
                      "size": layout["size"], "title_top": layout["title_top"], "face_px": [round(layout["top_px"]), round(layout["bottom_px"])],
                      "lines": layout["lines"]}, ensure_ascii=False), flush=True)


def wall_preview(project, covers: list, out: Path) -> None:
    configured = os.environ.get("CHANNELS_COVER_DIR") or project.get("runtime.channels_cover_dir")
    roots = [Path(os.path.expandvars(os.path.expanduser(configured)))] if configured else [Path.home() / d / "skills" / "lov-channels-cover" for d in (".agents", ".claude")]
    script = next((r / "scripts" / "wall_preview.py" for r in roots if (r / "scripts" / "wall_preview.py").is_file()), None)
    if not script:
        print(f"wall preview skipped: no scripts/wall_preview.py in {', '.join(str(r) for r in roots)} (lov-channels-cover is optional; CHANNELS_COVER_DIR points to it)")
        return
    r = run_with_report([project.python, "-B", script, *covers, "--out"], out)
    print("\n".join(s for s in (r.stdout.strip(), r.stderr.strip()) if s))
    if r.returncode == 1:  # exit 1 is a drift report for a person to read: covers from this Skill have no spec.json, and the picture is still written
        print("wall preview: consistency notes above; judge them by eye")
    elif r.returncode:
        print(f"wall preview failed with exit status {r.returncode}")


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("keys", nargs="+", metavar="KEY", help="single-guest clip key")
    a = ap.parse_args()
    project = load_project(a.project)
    keys = [validate_key(k) for k in a.keys]
    zones, cfg = gate_configs(project)
    errs = [e for key in keys for e in copy_errors(project, key, read_design(project, key))]
    if errs:  # all covers first, so a bad line on the last one does not stop a run halfway with half the covers new
        raise SystemExit("文案门禁没过，没有渲染：\n" + "\n".join(errs))
    for key in keys:
        make_cover(project, key, zones, cfg)
    covers = [p for p in (project.path("covers") / f"{k}.png" for k in project.clip_keys()) if p.is_file()]
    if len(covers) > 1:
        wall_preview(project, covers, project.path("covers") / "covers-wall.png")


if __name__ == "__main__":
    main()
