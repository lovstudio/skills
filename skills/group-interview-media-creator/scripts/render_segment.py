#!/usr/bin/env python3
"""One span of a source to an SDR portrait mezzanine: Apple tone mapping, upright, natural skin retouch, high-bitrate x264.

  "$PY" scripts/render_segment.py SRC START DUR OUT.mp4 [--beauty 0.75] [--no-beauty] [--crf 14] [--project project.json]

Retouch: Apple Vision finds faces every 0.1 s and positions are interpolated in time. An edge-preserving bilateral smooth
scaled to the face width and a lift of about 5% apply only inside a feathered mask of (skin range AND face ellipse). Face
shape and background are untouched.

Exit status is non-zero and OUT is not written when fewer frames than requested could be read: build_cut.py and every
timeline that uses a window trust it to be complete.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

sys.dont_write_bytecode = True

import cv2
import numpy as np

from project_config import add_project_arg, load_project

ROTATE_CODES = {0: None, 90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_CLOCKWISE}
SIZE_LINE = re.compile(r"^SIZE (\d+) (\d+)$")


def probe_rotation(path) -> int:
    """Display rotation of the first video stream, 0-359 in ffprobe's counter-clockwise sense (portrait phone footage is 270)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ffprobe failed on {path}:\n{r.stderr[-800:]}")
    streams = json.loads(r.stdout).get("streams")
    if not streams:
        sys.exit(f"no video stream in {path}")
    stream = streams[0]
    for side in stream.get("side_data_list", []):
        if "rotation" in side:
            return int(side["rotation"]) % 360
    # Older ffprobe builds report a clockwise "rotate" tag instead of the side data.
    return -int(stream.get("tags", {}).get("rotate", 0)) % 360


def load_faces(project, src, start, dur):
    cache = project.path("faces") / f"{src}_{start:.3f}_{dur:.3f}.jsonl"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_name(f".{cache.name}.{os.getpid()}.tmp")  # a failed run must not leave an empty file that later reads as "no faces"
        with open(tmp, "w") as f:
            r = subprocess.run([str(project.tool("facetrack")), str(project.source_file(src)), f"{max(0, start - 0.3)}", f"{dur + 0.6}", "10"],
                               stdout=f)
        if r.returncode:
            tmp.unlink(missing_ok=True)
            sys.exit(f"facetrack failed with exit status {r.returncode} on {src}")
        os.replace(tmp, cache)
    return [json.loads(line) for line in cache.read_text().splitlines() if line.strip()]


def faces_at(rows, t):
    """The two detections around t, matched by position and interpolated; only faces with confidence >= 0.5 and width >= 60 px."""
    if not rows:
        return []
    ts = [r["t"] for r in rows]
    i = int(np.searchsorted(ts, t))
    a = rows[max(0, i - 1)]
    b = rows[min(len(rows) - 1, i)]
    fa = [f for f in a["faces"] if f[4] >= 0.5 and f[2] >= 60]
    fb = [f for f in b["faces"] if f[4] >= 0.5 and f[2] >= 60]
    if a is b or not fa or not fb:
        return fa or fb
    k = 0 if b["t"] == a["t"] else (t - a["t"]) / (b["t"] - a["t"])
    out = []
    for f in fa:
        c = np.array(f[:2]) + np.array(f[2:4]) / 2
        g = min(fb, key=lambda g: np.linalg.norm(np.array(g[:2]) + np.array(g[2:4]) / 2 - c))
        if np.linalg.norm(np.array(g[:2]) + np.array(g[2:4]) / 2 - c) > f[2]:
            out.append(f)
            continue
        out.append([f[j] + (g[j] - f[j]) * k for j in range(4)] + [f[4]])
    return out


def beautify(img, faces, strength):
    if not faces or strength <= 0:
        return img
    H, W = img.shape[:2]
    out = img.copy()
    for (x, y, w, h, _) in faces:
        cx, cy = x + w / 2, y + h * 0.55  # the detected box stops short of the forehead and chin
        rx, ry = w * 0.62, h * 0.78
        x0, x1 = int(max(0, cx - rx * 1.3)), int(min(W, cx + rx * 1.3))
        y0, y1 = int(max(0, cy - ry * 1.3)), int(min(H, cy + ry * 1.3))
        if x1 - x0 < 20 or y1 - y0 < 20:
            continue
        roi = out[y0:y1, x0:x1]
        ell = np.zeros(roi.shape[:2], np.float32)
        cv2.ellipse(ell, (int(cx - x0), int(cy - y0)), (int(rx), int(ry)), 0, 0, 360, 1.0, -1)
        ycc = cv2.cvtColor(roi, cv2.COLOR_BGR2YCrCb)
        skin = cv2.inRange(ycc, (40, 133, 77), (255, 178, 130)).astype(np.float32) / 255
        skin = cv2.morphologyEx(skin, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        feather = max(3, int(w * 0.06)) | 1
        m = cv2.GaussianBlur(ell * skin, (feather * 2 + 1, feather * 2 + 1), 0)[..., None] * strength
        sig_s = max(3.0, w * 0.025)
        smooth = cv2.bilateralFilter(roi, d=0, sigmaColor=28, sigmaSpace=sig_s)
        bright = np.clip(smooth.astype(np.float32) * 1.05, 0, 255)
        roi_f = roi.astype(np.float32)
        out[y0:y1, x0:x1] = np.clip(roi_f * (1 - m) + bright * m, 0, 255).astype(np.uint8)
    return out


class DecoderStderr(threading.Thread):
    """Drains the decoder's stderr: SIZE announces the coded frame size, and everything else is kept for the error report."""

    def __init__(self, stream):
        super().__init__(daemon=True)
        self.stream = stream
        self.size = None
        self.lines = []
        self.settled = threading.Event()

    def run(self):
        for raw in self.stream:
            line = raw.decode("utf-8", "replace").strip()
            m = SIZE_LINE.match(line)
            if m:
                self.size = (int(m.group(1)), int(m.group(2)))
                self.settled.set()
            elif line:
                self.lines.append(line)
        self.settled.set()  # the decoder is gone without announcing a size


def display_plan(coded, rotation, target):
    """How coded frames become target frames: (cv2 rotate code or None, display width, display height, needs resize)."""
    if rotation not in ROTATE_CODES:
        raise ValueError(f"unsupported source rotation: {rotation} degrees")
    w, h = coded if rotation in (0, 180) else coded[::-1]
    W, H = target
    if abs(w * H - h * W) > 0.01 * h * W:
        raise ValueError(f"source displays as {w}x{h}, which does not match the {W}x{H} target's shape: only same-shape sources are supported, "
                         "because the privacy windows and face boxes are defined on the whole frame")
    return ROTATE_CODES[rotation], w, h, (w, h) != (W, H)


def main():
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("src", help="source name from project.json")
    ap.add_argument("start", type=float, help="start, source seconds")
    ap.add_argument("dur", type=float, help="duration, seconds")
    ap.add_argument("out", help="output .mp4")
    ap.add_argument("--beauty", type=float, help="retouch strength (default: render.beauty, then 0.75)")
    ap.add_argument("--no-beauty", action="store_true")
    ap.add_argument("--crf", type=int, help="x264 CRF (default: render.crf, then 14)")
    a = ap.parse_args()

    project = load_project(a.project)
    fps, W, H = project.fps, project.width, project.height
    beauty = project.get("render.beauty", 0.75) if a.beauty is None else a.beauty
    crf = project.get("render.crf", 14) if a.crf is None else a.crf
    strength = 0 if a.no_beauty else beauty
    source = project.source_file(a.src)
    if not source.is_file():
        sys.exit(f"source file not found: {source}")
    rotation = probe_rotation(source)
    rows = load_faces(project, a.src, a.start, a.dur) if strength > 0 else []
    n = int(round(a.dur * fps))

    out = Path(a.out)
    partial = out.with_name(f"{out.stem}.{os.getpid()}.partial{out.suffix}")
    dec = subprocess.Popen([str(project.tool("hdr2sdr")), str(source), f"{a.start}", f"{a.dur}"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=1 << 24)
    log = DecoderStderr(dec.stderr)
    log.start()
    enc = None

    def abort(message):
        dec.kill()
        dec.wait()
        log.join(timeout=2)
        if enc:
            enc.kill()
            enc.wait()
        partial.unlink(missing_ok=True)
        sys.exit("\n".join([f"render_segment {a.src} {a.start} {a.dur}: {message}", *log.lines]))

    log.settled.wait()
    if not log.size:
        dec.wait()
        log.join(timeout=2)
        abort(f"decoder produced no frames (exit status {dec.returncode})")
    sw, sh = log.size
    try:
        rotate_code, dw, dh, resize = display_plan(log.size, rotation, (W, H))
    except ValueError as e:
        abort(str(e))
    if resize:  # face boxes come in display pixels; retouch runs on target pixels
        k = W / dw
        rows = [{**r, "faces": [[f[0] * k, f[1] * k, f[2] * k, f[3] * k, f[4]] for f in r["faces"]]} for r in rows]
    enc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", str(crf), "-preset", "medium",
                            "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                            "-color_range", "tv", "-movflags", "+faststart", str(partial)], stdin=subprocess.PIPE)
    frame_bytes = sw * sh * 4
    frames = 0
    try:
        for i in range(n):
            buf = dec.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            frame = np.frombuffer(buf, np.uint8).reshape(sh, sw, 4)[..., :3]
            if rotate_code is not None:
                frame = cv2.rotate(frame, rotate_code)
            if resize:
                frame = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
            if strength > 0:
                frame = beautify(frame, faces_at(rows, a.start + i / fps), strength)
            enc.stdin.write(np.ascontiguousarray(frame).tobytes())
            frames += 1
        if frames == n:
            enc.stdin.close()
    except BrokenPipeError:
        abort(f"encoder stopped after {frames} frames (exit status {enc.poll()})")
    if frames < n:
        abort(f"read {frames} of {n} frames")
    enc.wait()
    dec.kill()
    dec.wait()
    log.join(timeout=2)
    if enc.returncode:
        abort(f"encoder failed with exit status {enc.returncode}")
    os.replace(partial, out)
    for line in log.lines:
        if not line.startswith("EMITTED"):
            print(line, file=sys.stderr)
    print(json.dumps({"out": a.out, "frames": frames, "expected": n, "beauty": strength}))


if __name__ == "__main__":
    main()
