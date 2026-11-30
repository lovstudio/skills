#!/usr/bin/env python3
"""Lay several images side by side into one comparison sheet, each shown whole.

Every image keeps its own aspect ratio inside an equal cell (no cropping), with a
label under it. The page is laid out in HTML and rendered to PNG by a local headless
Chrome, Chromium or Edge, so CJK labels are typeset by the browser, not drawn by a model.

Examples:
  python3 compare_sheet.py --out sheet.png --size 2390x1000 \
      --item "原图=source.jpg" --item "Zine 构图=zine.png" --item "蓝图=blueprint.png"
  python3 compare_sheet.py --out overview.png --size 2400x1600 --cols 3 \
      --title "同一张图，五种风格" --item "原图=a.jpg" --item "水墨=b.png" ...
  python3 compare_sheet.py --out sheet.png --item "A=a.jpg" --item "B=b.jpg" --html-only

Prints one JSON line with the PNG path, pixel size and the HTML path when kept.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

MIME_BY_SUFFIX = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
BROWSER_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--item", action="append", required=True, metavar="LABEL=PATH",
                   help="One image and its label; repeat in display order")
    p.add_argument("--out", required=True, help="Output PNG path")
    p.add_argument("--size", default="2390x1000",
                   help="Canvas WIDTHxHEIGHT in pixels (default 2390x1000, a 2.39:1 card cover)")
    p.add_argument("--cols", type=int, default=0, help="Columns; default fits the items to the canvas")
    p.add_argument("--title", default="", help="Optional title line above the grid")
    p.add_argument("--background", default="#f4f1ea", help="Canvas color")
    p.add_argument("--label-size", type=int, default=0,
                   help="Label font size in px; raise it when the sheet is shown small (e.g. 52 for a card cover)")
    p.add_argument("--html", default="", help="Also keep the generated HTML at this path")
    p.add_argument("--html-only", action="store_true", help="Write the HTML (with --html) and skip rendering")
    p.add_argument("--browser", default=os.environ.get("CHROME_PATH", ""), help="Chrome/Chromium/Edge binary")
    return p.parse_args()


def parse_items(raw: list[str]) -> list[tuple[str, Path]]:
    items = []
    for entry in raw:
        if "=" not in entry:
            raise SystemExit(f"--item needs LABEL=PATH: {entry}")
        label, path = entry.split("=", 1)
        image = Path(path).expanduser().resolve()
        if not image.is_file():
            raise SystemExit(f"image not found: {path}")
        if image.suffix.lower() not in MIME_BY_SUFFIX:
            raise SystemExit(f"unsupported image type: {image.name}")
        items.append((label.strip(), image))
    return items


def best_cols(n: int, width: int, height: int) -> int:
    """Pick the column count whose cells come closest to 4:3, preferring full rows."""
    best, best_score = 1, float("inf")
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        cell_ratio = (width / cols) / (height / rows)
        empty = rows * cols - n
        score = abs(math.log(cell_ratio / (4 / 3))) + 0.5 * empty / n
        if score < best_score:
            best, best_score = cols, score
    return best


def build_html(items, width, height, cols, title, background, embed, label_px=0) -> str:
    rows = math.ceil(len(items) / cols)
    unit = min(width, height) / 100  # spacing scales with the canvas
    pad, gap = round(unit * 3.2), round(unit * 2.2)
    label_size = label_px or max(14, round(unit * 3.0))
    title_size = max(18, round(unit * 4.2))
    cells = []
    for label, image in items:
        if embed:
            src = f"data:{MIME_BY_SUFFIX[image.suffix.lower()]};base64,{base64.b64encode(image.read_bytes()).decode()}"
        else:
            src = image.as_uri()
        cells.append(
            f'<figure><div class="frame"><img src="{html.escape(src, quote=True)}" alt=""></div>'
            f"<figcaption>{html.escape(label)}</figcaption></figure>"
        )
    title_block = f'<h1>{html.escape(title)}</h1>' if title else ""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  html, body {{ margin: 0; width: {width}px; height: {height}px; overflow: hidden; background: {background}; }}
  body {{ box-sizing: border-box; padding: {pad}px; display: flex; flex-direction: column; gap: {gap}px;
         font-family: "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", system-ui, sans-serif;
         color: #2b2925; }}
  h1 {{ margin: 0; font-size: {title_size}px; font-weight: 600; letter-spacing: .02em; }}
  main {{ flex: 1; min-height: 0; display: grid; gap: {gap}px;
         grid-template-columns: repeat({cols}, minmax(0, 1fr)); grid-template-rows: repeat({rows}, minmax(0, 1fr)); }}
  figure {{ margin: 0; min-height: 0; display: flex; flex-direction: column; gap: {round(unit * 1.1)}px; }}
  .frame {{ flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; }}
  img {{ max-width: 100%; max-height: 100%; object-fit: contain; display: block;
        box-shadow: 0 {round(unit * .3)}px {round(unit * 1.2)}px rgba(40, 32, 20, .16); }}
  figcaption {{ text-align: center; font-size: {label_size}px; line-height: 1.2; font-weight: 500; }}
</style></head>
<body>{title_block}<main>{''.join(cells)}</main></body></html>
"""


def find_browser(explicit: str) -> str | None:
    if explicit:
        if os.path.isfile(explicit):
            return explicit
        found = shutil.which(explicit)
        if not found:
            raise SystemExit(f"browser not found: {explicit}")
        return found
    for candidate in BROWSER_CANDIDATES:
        if os.path.isabs(candidate) and os.path.isfile(candidate):
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def png_size(path: Path) -> tuple[int, int] | None:
    head = path.read_bytes()[:24]
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", head[16:24])
    return None


def main() -> int:
    args = parse_args()
    items = parse_items(args.item)
    try:
        width, height = (int(v) for v in args.size.lower().split("x"))
    except ValueError:
        raise SystemExit("--size must look like 2390x1000")
    cols = args.cols or best_cols(len(items), width, height)
    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    keep_html = Path(args.html).expanduser().resolve() if args.html else None
    page = build_html(items, width, height, cols, args.title, args.background, embed=bool(keep_html),
                      label_px=args.label_size)
    if keep_html:
        keep_html.parent.mkdir(parents=True, exist_ok=True)
        keep_html.write_text(page, encoding="utf-8")
    if args.html_only:
        if not keep_html:
            raise SystemExit("--html-only needs --html PATH")
        print(json.dumps({"html": str(keep_html), "png": None}, ensure_ascii=False))
        return 0

    browser = find_browser(args.browser)
    if not browser:
        raise SystemExit("no Chrome, Chromium or Edge found; pass --browser or use --html-only with --html")

    with tempfile.TemporaryDirectory() as tmp:
        page_path = Path(tmp) / "sheet.html"
        page_path.write_text(build_html(items, width, height, cols, args.title, args.background, embed=False,
                                        label_px=args.label_size), encoding="utf-8")
        cmd = [
            browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--no-default-browser-check", "--allow-file-access-from-files",
            f"--user-data-dir={Path(tmp) / 'profile'}", "--force-device-scale-factor=1",
            f"--window-size={width},{height}", "--virtual-time-budget=8000",
            f"--screenshot={out}", page_path.as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if result.returncode != 0 or not out.is_file():
            sys.stderr.write(result.stderr[-1500:])
            raise SystemExit(f"browser render failed (exit {result.returncode})")

    size = png_size(out)
    print(json.dumps({
        "png": str(out),
        "width": size[0] if size else None,
        "height": size[1] if size else None,
        "cols": cols,
        "html": str(keep_html) if keep_html else None,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
