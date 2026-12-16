#!/usr/bin/env python3
"""Pre-render source-time mezzanine windows from a window table; files already present are skipped.

  "$PY" scripts/render_windows.py [work/project/proxy-windows.json] [--workers 3] [--beauty 0.75] [--project project.json]

The table is JSON: [[source, start, end], ...]. Output is paths.windows/<source>_<start>_<end>_b<beauty>.mp4. The file name
carries only source, span and retouch strength, never an EDL version, so every timeline of a project shares these renders
and re-cutting costs nothing until a cut leaves the windows that exist.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True

from project_config import add_project_arg, load_project


def main():
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("windows", nargs="?", help="window table (default: paths.project/proxy-windows.json)")
    ap.add_argument("--workers", type=int, help="parallel renders (default: render.workers, then 3)")
    ap.add_argument("--beauty", type=float, help="retouch strength (default: render.beauty, then 0.75)")
    a = ap.parse_args()

    project = load_project(a.project)
    table = Path(a.windows) if a.windows else project.path("project") / "proxy-windows.json"
    if not table.is_file():
        sys.exit(f"window table not found: {table}. Start from assets/templates/proxy-windows.example.json")
    windows = list(dict.fromkeys(tuple(w) for w in json.loads(table.read_text(encoding="utf-8"))))
    beauty = project.get("render.beauty", 0.75) if a.beauty is None else a.beauty
    workers = a.workers or project.get("render.workers", 3)
    win_dir = project.path("windows")
    win_dir.mkdir(parents=True, exist_ok=True)
    # Compiled once here: workers reaching for a tool on first use at the same moment would race swiftc.
    project.tool("hdr2sdr")
    if beauty > 0:
        project.tool("facetrack")

    def run(window):
        src, start, end = window
        out = win_dir / f"{src}_{start:.2f}_{end:.2f}_b{beauty:.2f}.mp4"
        if out.exists():
            return True, f"skip {out.name}"
        t0 = time.time()
        tmp = out.with_name(f"{out.stem}.{os.getpid()}.tmp.mp4")
        r = subprocess.run([project.python, str(project.script("render_segment.py")), src, f"{start:.2f}", f"{end - start:.2f}", str(tmp),
                            "--beauty", f"{beauty}", "--project", str(project.file)], capture_output=True, text=True)
        if r.returncode != 0:
            tmp.unlink(missing_ok=True)
            return False, f"FAIL {out.name}: {r.stderr[-800:]}"
        os.replace(tmp, out)
        return True, f"done {out.name} {time.time() - t0:.0f}s"

    failed = 0
    with ThreadPoolExecutor(workers) as ex:
        for ok, message in ex.map(run, windows):
            failed += not ok
            print(message, flush=True)
    if failed:
        sys.exit(f"{failed} of {len(windows)} windows failed")
    print(f"ALL DONE: {len(windows)} windows", flush=True)


if __name__ == "__main__":
    main()
