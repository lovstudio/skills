#!/usr/bin/env python3
"""Main-film sign covers (3:4, 1080x1440): the series name is the main visual, and large type only ever carries what someone actually said.

  "$PY" scripts/make_sign_covers.py [PLAN ...] [--project project.json]

Plans live in project.json under covers.sign, each with a photo or a video frame and the normalized crop to show:

  "covers": {"sign": {
    "A": {"photo": "PHOTO_A", "window": [0.1, 0.1, 0.46, 0.74], "fade": [880, 1210], "context": "一行事实", "layout": "top"},
    "B": {"frame": {"source": "CLIP_A", "time": 41.0}, "window": [0.2, 0.1, 0.9, 0.625], "quote": ["现场原话", "第二行"], "quoteTop": 860, "quoteSize": 150}
  }}

Optional keys: layout ("top" or "side", default top), context, quote, quoteTop, quoteSize, fade, fadeMax, sideX, stamp (default brand.stamp).
The sign text and issue come from brand.series and brand.issue. photo names <paths.photos>/<photo>.jpg.

Every plan asked for passes its gates before any rendering, so one bad window or line stops the run with nothing new on disk. The words (series,
issue, context, quote) go through privacy.copy_problems, a quote's lines read as one sentence. A photo plan goes through privacy.photo_errors, a frame
plan through privacy.still_errors with its window. The sign cover stretches the window to fill 3:4, so a window of another shape stops here too rather
than distorting faces.

Writes <paths.covers>/sign-<PLAN>.png, sign-<PLAN>.json (the props), and sign-compare.jpg, the plans side by side at 540x720. lov-channels-cover's
wall_preview.py, when it is installed, adds sign-wall.png, the plans as the profile wall crops them; without it that step is skipped and says so.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

from PIL import Image, ImageDraw, ImageFont

import privacy
from project_config import add_project_arg, load_project, replacing, run_with_report

COVER_W, COVER_H = 1080, 1440
ASPECT_SLACK = 0.02  # beyond about 2% a stretched face starts to read as wrong
PANEL_W, PANEL_H = 540, 720
PANEL_GAP = 10
LABEL_SIZE = 26
PROP_KEYS = ("context", "quote", "quoteTop", "quoteSize", "fadeMax", "sideX")


def sign_plans(project) -> dict:
    plans = project.get("covers.sign")
    if not plans:
        raise SystemExit("project.json has no covers.sign: see the plan format in scripts/make_sign_covers.py --help")
    return plans


def gate_configs(project) -> tuple:
    return privacy.load_zones(project), privacy.load_photo_config(project)


def window_errors(label: str, window, size) -> list:
    if not isinstance(window, (list, tuple)) or len(window) != 4:
        return [f"{label} window 要写成 [x0, y0, x1, y1]：{window}"]
    x0, y0, x1, y1 = window
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        return [f"{label} window 超出画面：{list(window)}"]
    if size is None:
        return []
    got = (x1 - x0) * size[0] / ((y1 - y0) * size[1])
    wanted = COVER_W / COVER_H
    if abs(got / wanted - 1) > ASPECT_SLACK:
        y1_fixed = y0 + (x1 - x0) * size[0] / wanted / size[1]
        return [f"{label} window {list(window)} 在 {size[0]}x{size[1]} 的素材上宽高比是 {got:.3f}，不是 3:4，封面会拉伸；同样的宽度 y1 应约为 {y1_fixed:.4f}"]
    return []


def copy_errors(project, name: str, plan: dict) -> list:
    """Reasons the words on this cover cannot go out. A quote is read joined up, as it reads on the cover: a reversal split over two lines is still one."""
    matchers = privacy.term_matchers(project)
    quote = plan.get("quote") or []
    texts = (("series", project.get("brand.series")), ("issue", project.get("brand.issue")), ("context", plan.get("context")),
             ("quote", "".join(quote) if isinstance(quote, (list, tuple)) else quote))
    return [f"封面 {name} {field}「{text}」{problem}" for field, text in texts if text for problem in privacy.copy_problems(text, matchers)]


def plan_errors(project, name: str, plan: dict, zones: list, cfg: dict) -> list:
    """Everything that stops a plan before rendering: its words, its gate, its files, the shape of its window."""
    return copy_errors(project, name, plan) + picture_errors(project, name, plan, zones, cfg)


def picture_errors(project, name: str, plan: dict, zones: list, cfg: dict) -> list:
    label = f"封面 {name}"
    window = plan.get("window")
    if plan.get("photo"):
        file = project.path("photos") / f"{plan['photo']}.jpg"
        if not file.is_file():
            return [f"{label} 找不到照片 {file.name}（{project.path('photos')}）"]
        with Image.open(file) as im:
            size = im.size
        errs = window_errors(label, window, size)
        return errs or privacy.photo_errors(cfg, plan["photo"], tuple(window), label=label)
    frame = plan.get("frame")
    if not isinstance(frame, dict) or "source" not in frame or "time" not in frame:
        return [f"{label} 要写 photo，或 frame: {{source, time}}"]
    if frame["source"] not in project.sources:
        return [f"{label} 素材 {frame['source']} 不在 project.json 的 sources 里"]
    errs = window_errors(label, window, (project.width, project.height))
    return errs or privacy.still_errors(zones, cfg, frame["source"], float(frame["time"]), tuple(window), label=label)


def run(cmd, **kwargs) -> subprocess.CompletedProcess:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kwargs)
    if r.returncode:
        raise SystemExit(f"FAILED {' '.join(str(c) for c in cmd)[:220]}\n{r.stderr[-1500:]}")
    return r


def frame_background(project, source: str, t: float) -> str:
    jpg = project.public / "cover" / f"sign-frame-{source}-{t:g}.jpg"
    if not jpg.exists():
        jpg.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=project.path("covers")) as td:
            clip = Path(td) / "frame.mp4"
            run([project.python, "-B", project.script("render_segment.py"), source, f"{t:.3f}", "0.2", clip, "--project", project.file])
            with replacing(jpg) as tmp:
                run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", clip, "-frames:v", "1", "-q:v", "2", tmp])
    return f"cover/{jpg.name}"


def photo_background(project, photo: str) -> str:
    """Refreshed whenever the source differs: the privacy boxes were drawn on that source, not on an older copy sitting in public/."""
    src = project.path("photos") / f"{photo}.jpg"
    dst = project.public / "cover" / src.name
    stale = not dst.exists() or dst.stat().st_size != src.stat().st_size or dst.stat().st_mtime < src.stat().st_mtime
    if stale:
        with replacing(dst) as tmp:  # a real file: Remotion's render server answers 404 for a symlink under public/
            shutil.copy2(src, tmp)
    return f"cover/{dst.name}"


def sign_props(project, plan: dict, bg: str) -> dict:
    brand = project.get("brand", {}) or {}
    if not brand.get("series"):
        raise SystemExit("project.json: brand.series is required: it is the text on the sign")
    props = {"bg": bg, "window": plan["window"], "layout": plan.get("layout", "top"), "name": brand["series"], "issue": brand.get("issue", "")}
    if "fade" in plan:
        props["fade"] = plan["fade"]
    props["stamp"] = plan.get("stamp", brand.get("stamp", ""))
    props.update({k: plan[k] for k in PROP_KEYS if k in plan})
    return props


def still(project, png: Path, props_file: Path) -> None:
    binary = project.path("remotion") / "node_modules" / ".bin" / "remotion"
    if not binary.exists():
        raise SystemExit(f"{binary} not found: run npm install in {binary.parents[2]}, or setup_project.py --node-modules PATH")
    project.path("cache").mkdir(parents=True, exist_ok=True)
    # A private TMPDIR: when a still is interrupted, Remotion leaves its bundle in the temp directory and nothing else cleans it up.
    with tempfile.TemporaryDirectory(dir=project.path("cache"), prefix="still-") as td, replacing(png) as tmp:
        run([binary, "still", "src/index.ts", "CoverSign3x4", tmp, f"--props={props_file}", "--log=error"],
            cwd=project.path("remotion"), env={**os.environ, "TMPDIR": td})


def label_font(project, size: int):
    """The project's own font, then Pillow's built-in. A system font path would tie this script to one OS."""
    try:
        return ImageFont.truetype(str(project.public / project.get("theme.font_sans", "fonts/sans.ttf")), size)
    except OSError:
        pass
    try:
        return ImageFont.load_default(size=size)  # Pillow 10.1 and later
    except TypeError:
        return ImageFont.load_default()


def compare_sheet(project, names: list, out: Path) -> Path:
    font = label_font(project, LABEL_SIZE)
    panels = []
    for name in names:
        with Image.open(out / f"sign-{name}.png") as im:
            panel = im.convert("RGB").resize((PANEL_W, PANEL_H), Image.LANCZOS)
        draw = ImageDraw.Draw(panel)
        left, top, right, bottom = draw.textbbox((12, 4), name, font=font)
        draw.rectangle([0, 0, right + 12, bottom + 4], fill=(0, 0, 0))
        draw.text((12, 4), name, fill=(255, 255, 0), font=font)
        panels.append(panel)
    sheet = Image.new("RGB", (len(panels) * (PANEL_W + PANEL_GAP) + PANEL_GAP, PANEL_H + 2 * PANEL_GAP), "white")
    for i, panel in enumerate(panels):
        sheet.paste(panel, (PANEL_GAP + i * (PANEL_W + PANEL_GAP), PANEL_GAP))
    path = out / "sign-compare.jpg"
    with replacing(path) as tmp:
        sheet.save(tmp, "JPEG", quality=90)
    return path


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
    ap.add_argument("plans", nargs="*", metavar="PLAN", help="plan names under covers.sign (default: all of them)")
    a = ap.parse_args()
    project = load_project(a.project)
    plans = sign_plans(project)
    names = a.plans or list(plans)
    unknown = [n for n in names if n not in plans]
    if unknown:
        raise SystemExit(f"covers.sign has no {unknown}; it has {list(plans)}")
    zones, cfg = gate_configs(project)
    errs = [e for n in names for e in plan_errors(project, n, plans[n], zones, cfg)]
    if errs:
        raise SystemExit("文案门禁、隐私门禁或方案检查没过，没有渲染：\n" + "\n".join(errs))
    out = project.path("covers")
    out.mkdir(parents=True, exist_ok=True)
    for n in names:
        plan = plans[n]
        if plan.get("photo"):
            if plan["photo"] not in cfg.get("boxes", {}):
                print(f"note: {n}: photo {plan['photo']} has no boxes in photo-privacy.json, so the gate had nothing to check; look at the crop yourself")
            bg = photo_background(project, plan["photo"])
        else:
            bg = frame_background(project, plan["frame"]["source"], float(plan["frame"]["time"]))
        props_file = out / f"sign-{n}.json"
        with replacing(props_file) as tmp:
            tmp.write_text(json.dumps(sign_props(project, plan, bg), ensure_ascii=False), encoding="utf-8")
        still(project, out / f"sign-{n}.png", props_file)
        print(f"rendered {n}: {out / f'sign-{n}.png'}", flush=True)
    print(f"compare: {compare_sheet(project, names, out)}")
    wall_preview(project, [out / f"sign-{n}.png" for n in names], out / "sign-wall.png")


if __name__ == "__main__":
    main()
