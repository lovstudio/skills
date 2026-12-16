#!/usr/bin/env python3
"""Measure mosaic text. Only input pixels and local glyphs enter inference."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from glyphs import bank
from grid import observe, scan
from PIL import Image, ImageOps
from profile_store import read_command


def weights(n, d, start, count, mode):
    if d == 0:
        d = 1
    k = d // 2 if mode == "center" else 0
    lo = np.arange(k, n, d)[:, None]
    hi = np.minimum(lo + (d if mode == "mean" else 1), n)
    pixels = np.arange(count)[None, :] + start
    return (
        np.maximum(0, np.minimum(hi, pixels + 1) - np.maximum(lo, pixels)) / (hi - lo)
    ).astype("f")


def project(tiles, ymat, xmat):
    # Keep temporary memory bounded for the full CJK bank.
    shape = (len(tiles), len(ymat), len(xmat))
    if np.prod(shape) > 32_000_000:
        raise ValueError("reduce font size or use the common inventory")
    out = np.empty(shape, np.float32)
    for i in range(0, len(tiles), 512):
        out[i : i + 512] = (ymat @ tiles[i : i + 512].astype("f") @ xmat.T) / 255
    return out


def trial(tiles, target, w, h, step, x, y, count, d, mode, shortlist, phrases):
    # Only one shared cell column per adjacent pair for supported pitches.
    ym = weights(h, d, y, tiles.shape[1], mode)
    xs = [x + round(k * step) for k in range(count)]
    xm = [weights(w, d, left, tiles.shape[2], mode) for left in xs]
    used = np.array([m.sum(axis=1) > 0.0001 for m in xm])
    if not used.any(1).all() or (used.sum(0) > 2).any():
        return None
    slots = []
    phrase_predictions = np.zeros((len(phrases), *target.shape), np.float32)
    for k, m in enumerate(xm):
        cols = np.flatnonzero(used[k])
        pure = used.sum(0)[cols] == 1

        v = project(tiles, ym, m[cols])
        for j, ids in enumerate(phrases):
            phrase_predictions[j][:, cols] += v[ids[k]]
        if not np.any(pure):
            slots.append(None)
            continue
        err = v[:, :, pure] - target[:, cols[pure]]
        cost = np.sum(err * err, axis=(1, 2))
        ids = np.argsort(cost, kind="stable")[:shortlist]
        slots.append((cols, v[ids], cost[ids], ids, int(pure.sum() * len(ym))))
    if any(slot is None for slot in slots):
        scores = np.sqrt(((phrase_predictions - target) ** 2).mean((1, 2)))
        return 0, [], scores
    seams = []
    for k in range(1, count):
        a, left = slots[k - 1][:2]
        b, right = slots[k][:2]
        seam = np.zeros((len(left), len(right)), np.float32)
        if a[-1] == b[0]:
            e = left[:, None, :, -1] + right[None, :, :, 0] - target[:, b[0]]
            seam = (e * e).sum(axis=2)
        seams.append(seam)
    # Exact minimum costs with each retained character fixed, including both neighbours.
    forward = [slots[0][2]]
    parents = []
    for k, seam in enumerate(seams):
        t = forward[-1][:, None] + seam
        parents.append(t.argmin(0))
        forward.append(slots[k + 1][2] + t.min(0))
    path = [int(forward[-1].argmin())]
    for p in reversed(parents):
        path.append(int(p[path[-1]]))
    path.reverse()
    pred = np.zeros_like(target)
    for i, (cols, v, *_) in enumerate(slots):
        pred[:, cols] += v[path[i]]
    square = (target - pred) ** 2
    out = []
    backward = 0
    for i in reversed(range(count)):
        cols, v, cost, ids, anchors = slots[i]
        margin = forward[i] + backward
        best = path[i]
        margin = np.maximum(0, margin - margin[best])
        alt = np.argsort(margin, kind="stable")
        rival = next(int(j) for j in alt if j != best)
        out.append(
            (
                int(ids[best]),
                int(ids[rival]),
                float(np.sqrt(margin[rival] / (len(cols) * len(ym)))),
                float(np.sqrt(square[:, cols].mean())),
                anchors,
                float(np.ptp(target[:, cols])),
            )
        )
        if i:
            backward = (seams[i - 1] + (cost + backward)[None, :]).min(1)
    scores = np.sqrt(((phrase_predictions - target) ** 2).mean((1, 2)))
    return float(np.sqrt(square.mean())), out[::-1], scores


def abstain(n, reason, **kwargs):
    return dict(status="abstain", mask="□" * n, reason=reason, **kwargs)


def solve(
    a,
    d,
    n,
    size,
    step,
    origin,
    bg,
    fg,
    mode="mean",
    font=None,
    index=0,
    smooth=False,
    full=False,
    cache=None,
    jitter=1,
    phrases=(),
    edge=False,
):
    if (
        not 1 <= n <= 64
        or not 6 <= size <= 128
        or not 4 <= step <= 160
        or not 0 <= jitter <= 3
        or not 0 <= d <= 256
        or mode not in ("mean", "corner", "center")
    ):
        raise ValueError("invalid count, font size, advance, jitter, mode or pitch")
    h, w = a.shape
    if not all(0 <= c <= 255 for c in (bg, fg)) or abs(bg - fg) < 32:
        raise ValueError("use distinct foreground and background luminances (0..255)")
    if edge and (n != 1 or d != 0 or h < 2 or h > size or w > size * 2):
        raise ValueError("edge mode requires a single exposed glyph strip")
    if not edge and not d:
        raise ValueError("pitch must be positive")
    if d >= 0.85 * step or (d and h < 1.5 * d):
        return abstain(n, "coarse_grid", pitch=d, advance=step)
    if w * h > 4000000 or w > 3 * step * n or h > 3 * size:
        raise ValueError("crop one text line tightly")
    target, noise = observe(a, d, mode)
    if target.size == 0 or np.ptp(target) < 12:
        return abstain(n, "low_contrast")
    if noise > 4.5:
        return abstain(n, "check_grid_alignment", within_cell_rms=round(noise, 2))
    if not edge and (target.shape[0] < 2 or target.size < 4 * n) and not phrases:
        return abstain(n, "too_few_cells")
    width = round(step)
    if not edge and (
        origin[0] < -2
        or origin[0] + round((n - 1) * step) + width > w + 2
        or origin[1] < -2
        or origin[1] + size > h + 2
    ):
        return abstain(n, "incomplete_line")
    letters, tiles, hit = bank(size, width, font, index, full, smooth, cache)
    lut = {c: i for i, c in enumerate(letters)}
    phrases = list(dict.fromkeys(phrases))
    if len(phrases) > 2000 or len(phrases) * target.size > 4000000:
        raise ValueError("split the candidate list")
    if any(len(p) != n or any(c not in lut for c in p) for p in phrases):
        raise ValueError(
            "each phrase must have exactly count supported glyphs; try --full"
        )
    pids = [[lut[c] for c in p] for p in phrases]
    # Normalize using actual contrast, scores remain in 8-bit levels.
    delta = abs(fg - bg)
    target = ((target - bg) / (fg - bg)).astype("f")
    if not np.isfinite(target).all() or target.min() < -0.12 or target.max() > 1.12:
        return abstain(n, "check_colours")
    runs = []
    for dx in range(-jitter, jitter + 1):
        for dy in range(-jitter, jitter + 1):
            x, y = origin[0] + dx, origin[1] + dy
            r = trial(tiles, target, w, h, step, x, y, n, d, mode, 128, pids)
            if r:
                runs.append((r[0] * delta, r[1], r[2] * delta, [x, y]))
    if not runs:
        return abstain(n, "insufficient_independent_cells")
    if any(not r[1] for r in runs) or (not edge and target.size < 4 * n):
        blocked = abstain(n, "insufficient_independent_cells")
        if phrases:
            e = np.min([r[2] for r in runs], axis=0)
            blocked["phrase_diagnostics_only"] = [
                {"index": int(i), "rms": round(float(e[i]), 2)} for i in e.argsort()[:5]
            ]
        return blocked
    runs.sort(key=lambda t: t[0])
    err, slots, _, best_origin = runs[0]
    tol = max(1.0, noise)
    plausible = [r for r in runs if r[0] <= err + tol]
    result = []
    mask = ""
    for k, (i, j, gap, local, anchors, span) in enumerate(slots):
        reasons = []
        if any(t[1][k][0] != i for t in plausible):
            reasons.append("alignment_sensitive")
        if gap * delta < max(tol * 2, 1.25 * local * delta):
            reasons.append("near_tie")
        if err > (14 if edge else 5) or local * delta > (16 if edge else 6):
            reasons.append("poor_fit")
        if anchors < 4 or span * delta < 12:
            reasons.append("weak_signal")
        if edge and h < max(4, 0.15 * size):
            reasons.append("short_edge")
        mask += "□" if reasons else letters[i]
        result.append(
            {
                "position": k + 1,
                "glyph": mask[-1],
                "reasons": reasons,
                "separation": round(gap * delta, 2),
                "rms": round(local * delta, 2),
                "independent_samples": anchors,
            }
        )
    data = {
        "status": "abstain" if mask == "□" * n else "candidate",
        "mask": mask,
        "origin": best_origin,
        "pitch": d,
        "mode": "exposed" if edge else mode,
        "rms": round(err, 2),
        "within_cell_rms": round(noise, 2),
        "alignments": len(runs),
        "comparable_alignments": len(plausible),
        "slots": result,
        "alphabet_size": len(letters),
        "cache_hit": hit,
    }
    if phrases:
        e = np.min([t[2] for t in runs], axis=0)
        data["phrase_diagnostics_only"] = [
            {"index": int(i), "rms": round(float(e[i]), 2)} for i in e.argsort()[:5]
        ]
    return data


def numbers(s):
    return tuple(int(v) for v in s.split(","))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["scan", "read", "edge"])
    p.add_argument("image", type=Path)
    p.add_argument("--box", type=numbers, help="left,top,right,bottom (exclusive end)")
    p.add_argument("--origin", type=numbers, help="x,y of first em box within crop")
    p.add_argument("--size", type=int, help="em height in physical pixels")
    p.add_argument("--step", type=float, help="advance in pixels (default: size)")
    p.add_argument("--pitch", type=int)
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--bg", type=float)
    p.add_argument("--fg", type=float)
    p.add_argument("--mode", choices=["mean", "corner", "center"], default="mean")
    p.add_argument("--font", type=Path, help="TTF/OTF/TTC; omitted uses macOS UI font")
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--smooth", action="store_true", help="macOS font smoothing")
    p.add_argument("--full", action="store_true")
    p.add_argument("--jitter", type=int, default=1)
    p.add_argument(
        "--phrases", type=Path, help="optional UTF-8 file, one candidate per line"
    )
    p.add_argument("--cache-dir", type=Path)
    args = p.parse_args()
    profile = read_command(
        argparse.Namespace(profile=None, skill_id="lov-mosaic-reader")
    )
    if not args.font and profile["records"].get("font_file"):
        args.font = Path(profile["records"]["font_file"]).expanduser()
    with Image.open(args.image) as img:
        if img.width * img.height > 36_000_000:
            p.error("use a smaller region")
        image = ImageOps.exif_transpose(img)
        l, t, r, b = args.box or (0, 0, image.width, image.height)
        if not 0 <= l < r <= image.width or not 0 <= t < b <= image.height:
            p.error("invalid crop")
        crop = image.crop((l, t, r, b))
        if crop.convert("RGBA").getchannel("A").getextrema()[0] < 255:
            p.error("provide an opaque source or select an opaque region")
        if args.action == "scan":
            patches = scan(np.asarray(crop.convert("RGB")))
            for item in patches:
                item["y_phase"] = (item["y_phase"] + t) % item["pitch"]
                item["box"] = [v + i for v, i in zip(item["box"], [l, t, l, t])]
            data = {"size": list(image.size), "patches": patches}
        else:
            if (
                None in [args.origin, args.size, args.bg, args.fg]
                or len(args.origin) != 2
                or (args.action == "read" and not args.pitch)
            ):
                p.error("supply --origin X,Y --size --bg --fg and --pitch for read")
            if args.font and args.smooth:
                p.error("--smooth only applies to the system UI renderer")
            words = (
                args.phrases.read_text(encoding="utf-8").splitlines()
                if args.phrases
                else []
            )
            data = solve(
                np.asarray(crop.convert("L"), dtype="f"),
                args.pitch or 0,
                args.count,
                args.size,
                args.step if args.step is not None else args.size,
                args.origin,
                args.bg,
                args.fg,
                args.mode,
                args.font,
                args.index,
                args.smooth,
                args.full,
                args.cache_dir,
                args.jitter,
                words,
                args.action == "edge",
            )
    print(json.dumps(data, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, IndexError) as e:
        sys.exit(str(e))
