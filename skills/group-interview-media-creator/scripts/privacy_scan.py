#!/usr/bin/env python3
"""Pre-publish privacy scan of an encoded MP4: QR candidates and edge colour on every frame, a 5 fps contact sheet and edge strip pages to read.

  "$PY" scripts/privacy_scan.py VIDEO OUT_DIR [--workers 6] [--project project.json]

Writes OUT_DIR/scan.json, OUT_DIR/sheet_*.jpg and OUT_DIR/edge_*.jpg. Exits 1 only when the scan could not cover every frame: the detectors pick
frames for a person to look at and do not decide anything, so a clean or a noisy result both still need the sheets read in full.

QR: a detector firing is only a candidate. Lattices, tiles and door frames set it off, so each candidate is also decoded and the
two counts are reported apart. A decoded code is real. A missed code is possible too, since small or angled stickers decode badly.

Edge colour: a protected guest sitting just outside the frame can leak in at the sides as a patch of colour. The rule is project.json
privacy.edge_scan, in 1080x1920 reference pixels, with the colours measured on this project's own footage by sample_color.py:

  {"strip_px": 50, "y_range": [100, 1800], "colors": [{"rgb": [40, 60, 120], "tolerance": 24}], "min_fraction": 0.05}

A pixel counts when it sits within tolerance of any listed colour on all three channels, and a strip counts when more than min_fraction
of its pixels do. Frames over the threshold are merged into time spans; look at the worst frame of each span. Write all four keys or none:
without a rule the edge scan is skipped and says so.

Edge pages: the contact sheet shrinks the frame too far to show a cuff, so edge_*.jpg shows every frame at 5 fps as two strips, the left
and the right edge of the frame at the file's own resolution, side by side under the frame's time. Each strip is twice strip_px wide and
spans y_range; without a rule, twice the default width over the full height. These pages come out with or without a rule.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True

import cv2
import numpy as np

from project_config import add_project_arg, find_project, load_project, replacing

CHUNK_FRAMES = 300
DETECT_SCALE = 0.75
GROUP_GAP_S = 0.5
SHEET_FPS = 5
SHEET_GRID = "10x10"
EDGE_KEYS = ("strip_px", "y_range", "colors", "min_fraction")
REF_W, REF_H = 1080, 1920
EDGE_PAGE_FPS = 5
EDGE_PAGE_COLS, EDGE_PAGE_ROWS = 20, 2  # eight seconds a page: at review size this reads without zooming, at full size a person can zoom in
EDGE_PAGE_STRIP_PX = 40  # used only for the pages when no rule sets strip_px
EDGE_MIN_STRIP_PX = 4
EDGE_GUTTER = 2
EDGE_CELL_GAP = 10
EDGE_LABEL_H = 22
EDGE_HEADER_H = 26
EDGE_MIN_CELL_W = 56  # room for a time label on a narrow file
EDGE_PAGE_QUALITY = 88
MANUAL_REVIEW = "检测器只负责挑帧，不下结论：无论候选多少，联系表和边缘条带表都必须人工看完，命中段再看原图。"


def read_chunk(video, start: int, n: int, w: int, h: int, fps: float):
    # Seek exactly to the frame. CHUNK_FRAMES lands on a whole time at every common rate, and seeking even half a frame early makes ffmpeg
    # repeat the first frame, which shifts every frame number by one and loses the last frame of the chunk while the count still looks right.
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start / fps:.6f}", "-i", str(video), "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def decode_candidate(detector, small, frame, pts) -> str:
    """Decoded text, or "" for a false candidate. Full resolution is the second try because detection ran on a downscale."""
    for img, corners in ((small, pts), (frame, pts / DETECT_SCALE)):
        try:
            text, _ = detector.decode(img, corners)
        except cv2.error:
            continue
        if text:
            return text
    return ""


def color_mask(strip, colors: list):
    """Which pixels of a BGR strip sit within tolerance of any colour, on all three channels."""
    pixels = strip.astype(np.int16)  # uint8 subtraction would wrap around
    mask = np.zeros(strip.shape[:2], bool)
    for color in colors:
        target = np.array(color["rgb"][::-1], np.int16)
        mask |= (np.abs(pixels - target) <= color["tolerance"]).all(axis=-1)
    return mask


def edge_hits(frame, idx: int, rule: dict, w: int, h: int) -> list:
    strip = max(EDGE_MIN_STRIP_PX, int(round(rule["strip_px"] * w / REF_W)))
    y0, y1 = (v * h // REF_H for v in rule["y_range"])
    hits = []
    for side, a in (("L", frame[y0:y1, :strip]), ("R", frame[y0:y1, -strip:])):
        frac = float(color_mask(a, rule["colors"]).mean())
        if frac > rule["min_fraction"]:
            hits.append((idx, side, round(frac, 3)))
    return hits


def scan(args):
    video, start, n, w, h, fps, rule = args
    frames = read_chunk(video, start, n, w, h, fps)
    detectors = [("cv", cv2.QRCodeDetector()), ("aruco", cv2.QRCodeDetectorAruco())]
    qr, edges = [], []
    for i, frame in enumerate(frames):
        idx = start + i
        small = cv2.resize(frame, None, fx=DETECT_SCALE, fy=DETECT_SCALE, interpolation=cv2.INTER_AREA)
        for name, d in detectors:
            try:
                ok, pts = d.detect(small)
            except cv2.error:
                ok = False
            if ok:
                qr.append((idx, name, decode_candidate(d, small, frame, pts)))
        if rule:
            edges += edge_hits(frame, idx, rule, w, h)
    return qr, edges, len(frames)


def by_key(rows) -> list:
    """Sort by detector or side first. Sorted by frame alone, two detectors hitting the same code would break each other's spans apart."""
    return sorted(rows, key=lambda v: (v[1], v[0]))


def groups(rows: list, fps: float) -> list:
    gap = int(round(GROUP_GAP_S * fps))
    out = []
    for r in rows:
        if out and r[0] - out[-1]["to"] <= gap and r[1] == out[-1]["key"]:
            out[-1]["to"] = r[0]
            out[-1]["max"] = max(out[-1]["max"], r[2])
        else:
            out.append({"from": r[0], "to": r[0], "key": r[1], "max": r[2]})
    return [{"t0": round(g["from"] / fps, 2), "t1": round(g["to"] / fps, 2), "where": g["key"], "max": g["max"]} for g in out]


def decoded_values(rows: list, fps: float) -> list:
    seen = {}
    for idx, _, text in rows:
        seen.setdefault(text, []).append(idx)
    return [{"text": text, "t0": round(min(v) / fps, 2), "t1": round(max(v) / fps, 2), "hits": len(v)} for text, v in seen.items()]


def edge_rule_errors(rule: dict) -> list:
    """Why a rule cannot be scanned with. A partial rule would scan for the wrong thing and still look like a clean result."""
    errs = []
    missing = [k for k in EDGE_KEYS if k not in rule]
    if missing:
        errs.append(f"缺少 {missing}：四个键要么全写要么不写")
    unknown = [k for k in rule if k not in EDGE_KEYS]
    if unknown:
        errs.append(f"有不认识的键 {unknown}：可写的键是 {list(EDGE_KEYS)}")
    if "strip_px" in rule and not (isinstance(rule["strip_px"], (int, float)) and 0 < rule["strip_px"] <= REF_W / 2):
        errs.append(f"strip_px 要在 (0, {REF_W // 2}] 内：{rule['strip_px']}")
    if "y_range" in rule:
        y = rule["y_range"]
        if not (isinstance(y, (list, tuple)) and len(y) == 2 and all(isinstance(v, int) for v in y) and 0 <= y[0] < y[1] <= REF_H):
            errs.append(f"y_range 要写成 [上, 下]，整数，在 0–{REF_H} 内：{y}")
    if "min_fraction" in rule and not (isinstance(rule["min_fraction"], (int, float)) and 0 <= rule["min_fraction"] < 1):
        errs.append(f"min_fraction 要在 [0, 1) 内：{rule['min_fraction']}")
    if "colors" in rule:
        colors = rule["colors"]
        if not (isinstance(colors, list) and colors):
            errs.append(f"colors 至少写一个颜色：{colors}")
        else:
            for i, c in enumerate(colors):
                rgb = c.get("rgb") if isinstance(c, dict) else None
                tolerance = c.get("tolerance") if isinstance(c, dict) else None
                if not (isinstance(rgb, (list, tuple)) and len(rgb) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in rgb)):
                    errs.append(f"colors[{i}].rgb 要写成三个 0–255 的整数：{rgb}")
                if not (isinstance(tolerance, (int, float)) and tolerance >= 0):
                    errs.append(f"colors[{i}].tolerance 要是不小于 0 的数：{tolerance}")
    return errs


def edge_rule(explicit: str | None) -> dict | None:
    """privacy.edge_scan, or None when there is no rule. A named project that cannot load is an error, not a skipped scan."""
    if not explicit and not os.environ.get("GROUP_FILM_PROJECT"):
        try:
            find_project()
        except SystemExit:
            return None
    rule = load_project(explicit).get("privacy.edge_scan")
    if rule:
        errs = edge_rule_errors(rule)
        if errs:
            raise SystemExit("privacy.edge_scan 写得不对：\n" + "\n".join(errs))
    return rule or None


def edge_crop(rule: dict | None, w: int, h: int) -> tuple:
    """The strip width and the vertical span of an edge page, in this file's pixels."""
    strip_px = rule["strip_px"] if rule else EDGE_PAGE_STRIP_PX
    crop_w = min(w // 2, 2 * max(EDGE_MIN_STRIP_PX, int(round(strip_px * w / REF_W))))
    y0, y1 = (v * h // REF_H for v in rule["y_range"]) if rule else (0, h)
    return crop_w, y0, y1


def edge_cell_size(crop_w: int, crop_h: int) -> tuple:
    return max(2 * crop_w + EDGE_GUTTER, EDGE_MIN_CELL_W), EDGE_LABEL_H + crop_h


def edge_page(cells: list, crop_w: int, crop_h: int, title: str, cols: int = EDGE_PAGE_COLS, rows: int = EDGE_PAGE_ROWS):
    """One page from (time, left strip, right strip) cells. The labels sit in their own bands, so no pixel of the picture is covered."""
    cell_w, cell_h = edge_cell_size(crop_w, crop_h)
    page_w = cols * (cell_w + EDGE_CELL_GAP) + EDGE_CELL_GAP
    page_h = EDGE_HEADER_H + rows * (cell_h + EDGE_CELL_GAP)
    page = np.full((page_h, page_w, 3), 255, np.uint8)
    cv2.putText(page, title, (EDGE_CELL_GAP, EDGE_HEADER_H - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    for i, (t, left, right) in enumerate(cells):
        x = EDGE_CELL_GAP + (i % cols) * (cell_w + EDGE_CELL_GAP)
        y = EDGE_HEADER_H + (i // cols) * (cell_h + EDGE_CELL_GAP)
        cv2.putText(page, f"{t:.1f}", (x, y + EDGE_LABEL_H - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        page[y + EDGE_LABEL_H:y + cell_h, x:x + crop_w] = left
        page[y + EDGE_LABEL_H:y + cell_h, x + crop_w + EDGE_GUTTER:x + 2 * crop_w + EDGE_GUTTER] = right
    return page


def write_edge_page(path: Path, page) -> None:
    params = [cv2.IMWRITE_JPEG_QUALITY, EDGE_PAGE_QUALITY]
    if hasattr(cv2, "IMWRITE_JPEG_SAMPLING_FACTOR"):  # OpenCV 4.5.3 on. Chroma at half size would bleed between neighbouring strips, right where a sleeve's colour has to be read
        params += [cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444]
    with replacing(path) as tmp:
        if not cv2.imwrite(str(tmp), page, params):
            raise SystemExit(f"cannot write {path}")


def edge_pages(video, out: Path, rule: dict | None, w: int, h: int) -> dict:
    """edge_*.jpg, one page per EDGE_PAGE_COLS x EDGE_PAGE_ROWS frames. Only the two strips leave ffmpeg, so a long film stays cheap to page through."""
    for old in out.glob("edge_*.jpg"):  # a shorter video would otherwise leave pages of the previous render to be read by mistake
        old.unlink()
    crop_w, y0, y1 = edge_crop(rule, w, h)
    crop_h = y1 - y0
    # round=up keeps the label true: frame k is the one showing at k / fps. With the filter's default it comes from up to half a step later.
    # format comes before crop because crop rounds to even numbers on 4:2:0, and an odd y_range would then no longer add up to the frame size read below.
    graph = f"fps={EDGE_PAGE_FPS}:round=up,format=bgr24,split[a][b];[a]crop={crop_w}:{crop_h}:0:{y0}[l];[b]crop={crop_w}:{crop_h}:{w - crop_w}:{y0}[r];[l][r]hstack"
    size = 2 * crop_w * crop_h * 3
    per_page = EDGE_PAGE_COLS * EDGE_PAGE_ROWS
    cells, names, shown = [], [], 0

    def flush():
        name = f"edge_{len(names) + 1:03d}.jpg"
        title = f"left edge | right edge, {crop_w}px each, y {y0}-{y1}, {EDGE_PAGE_FPS} fps, time in s, page {len(names) + 1}"
        write_edge_page(out / name, edge_page(cells, crop_w, crop_h, title))
        names.append(name)
        cells.clear()

    with tempfile.TemporaryFile() as log:  # a file, not a pipe: a chatty decoder must not block on stderr while this loop waits on stdout
        with subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-filter_complex", graph, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                              stdout=subprocess.PIPE, stderr=log) as proc:
            while True:
                raw = proc.stdout.read(size)
                if len(raw) < size:
                    break
                pair = np.frombuffer(raw, np.uint8).reshape(crop_h, 2 * crop_w, 3)
                cells.append((shown / EDGE_PAGE_FPS, pair[:, :crop_w], pair[:, crop_w:]))
                shown += 1
                if len(cells) == per_page:
                    flush()
        if cells:
            flush()
        if proc.returncode:
            log.seek(0)
            raise SystemExit(f"ffmpeg failed while making the edge pages of {video}:\n{log.read().decode('utf-8', 'replace')[-800:]}")
    return {"edge_pages": len(names), "edge_sheets": names, "edge_sheet_fps": EDGE_PAGE_FPS, "edge_sheet_grid": f"{EDGE_PAGE_COLS}x{EDGE_PAGE_ROWS}",
            "edge_sheet_frames": shown, "edge_sheet_strip": {"width_px": crop_w, "y": [y0, y1]}}


def probe(video: str) -> tuple:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=width,height,nb_read_packets,avg_frame_rate,r_frame_rate", "-of", "json", video], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffprobe failed on {video}: {r.stderr.strip()[-400:]}")
    s = json.loads(r.stdout)["streams"][0]
    rate = next((Fraction(v) for v in (s.get("avg_frame_rate"), s.get("r_frame_rate")) if v and not v.endswith("/0") and Fraction(v) > 0), None)
    if rate is None:
        raise SystemExit(f"cannot read a frame rate from {video}")
    return int(s["width"]), int(s["height"]), int(s["nb_read_packets"]), float(rate)


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("video")
    ap.add_argument("out", metavar="OUT_DIR")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    rule = edge_rule(a.project)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    w, h, total, fps = probe(a.video)
    jobs = [(a.video, s, min(CHUNK_FRAMES, total - s), w, h, fps, rule) for s in range(0, total, CHUNK_FRAMES)]
    qr, edges, seen = [], [], 0
    with ProcessPoolExecutor(a.workers) as ex:
        for q, e, n in ex.map(scan, jobs):
            qr += q
            edges += e
            seen += n

    for old in out.glob("sheet_*.jpg"):  # a shorter video would otherwise leave sheets of the previous render to be read by mistake
        old.unlink()
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", a.video, "-vf", f"fps={SHEET_FPS},scale=192:-1,tile={SHEET_GRID}:padding=2:color=white",
                    "-q:v", "4", str(out / "sheet_%02d.jpg")], check=True)
    pages = edge_pages(a.video, out, rule, w, h)
    # The pages promise 5 fps. Fewer frames than the duration asks for means the pipe ended early, and the frames after that were never shown.
    shown_all = pages["edge_sheet_frames"] >= int(total / fps * EDGE_PAGE_FPS)

    decoded = [row for row in qr if row[2]]
    rep = {"video": a.video, "fps": round(fps, 3), "frames_scanned": seen, "frames_total": total,
           "qr_candidates": len(qr), "qr_candidate_frames": len({row[0] for row in qr}),
           "qr_decoded": len(decoded), "qr_decoded_frames": len({row[0] for row in decoded}),
           "qr_decoded_values": decoded_values(decoded, fps),
           "qr_groups": groups(by_key((i, name, 1) for i, name, _ in qr), fps),
           "qr_decoded_groups": groups(by_key((i, name, 1) for i, name, _ in decoded), fps),
           "edge_scan": "configured" if rule else "未配置，已跳过",
           "edge_groups": groups(by_key(edges), fps),
           "sheets": sorted(p.name for p in out.glob("sheet_*.jpg")), "sheet_fps": SHEET_FPS, "sheet_grid": SHEET_GRID,
           **pages,
           "manual_review": MANUAL_REVIEW}
    with replacing(out / "scan.json") as tmp:
        tmp.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")

    print(json.dumps({k: rep[k] for k in ("frames_scanned", "frames_total", "fps")}, ensure_ascii=False))
    print(f"二维码：检测候选 {rep['qr_candidates']} 次（{rep['qr_candidate_frames']} 帧），能解码 {rep['qr_decoded']} 次（{rep['qr_decoded_frames']} 帧）")
    if decoded:
        print("能解码的时间段：", json.dumps(rep["qr_decoded_groups"], ensure_ascii=False))
    if rule:
        print("edge groups:", json.dumps(rep["edge_groups"], ensure_ascii=False))
    else:
        print("边缘扫描：privacy.edge_scan 未配置，已跳过")
    print(f"sheets: {len(rep['sheets'])} ({SHEET_FPS} fps, {SHEET_GRID})")
    print(f"edge sheets: {rep['edge_pages']} ({EDGE_PAGE_FPS} fps, {rep['edge_sheet_grid']}, 左右各 {rep['edge_sheet_strip']['width_px']} px，原分辨率)")
    print(MANUAL_REVIEW)
    if seen != total or not shown_all:
        print(f"ERROR 只扫到 {seen} / {total} 帧，边缘条带表 {rep['edge_sheet_frames']} 帧，这次扫描不算数", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
