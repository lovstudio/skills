"""Known-answer controls from an independent rasterization and pixelation path."""

import argparse
import json
import tempfile
import time
from pathlib import Path

import numpy as np
from glyphs import bank
from grid import scan
from mosaic import solve
from PIL import Image, ImageDraw, ImageFont


def make_line(word, font, size, d, mode, invert=False, shift=0):
    w = len(word) * size + 2 * d
    h = size + 2 * d
    bg, fg = (32, 213) if invert else (238, 26)
    pic = Image.new("L", (w, h), bg)
    draw = ImageDraw.Draw(pic)
    for i, c in enumerate(word):
        draw.text(
            (d + shift + (i + 0.5) * size, d + round(size * 0.87)),
            c,
            font=font,
            fill=fg,
            anchor="ms",
        )
    a = np.array(pic, dtype=float)
    for y in range(0, h, d):
        for x in range(0, w, d):
            tile = a[y : y + d, x : x + d]
            if mode == "mean":
                tile[:] = round(tile.mean())
            else:
                p = 0 if mode == "corner" else d // 2
                tile[:] = tile[min(p, len(tile) - 1), min(p, tile.shape[1] - 1)]
    return a, bg, fg


def check(fontpath, index, cache):
    size = 32
    font = ImageFont.truetype(str(fontpath), size, index=index)
    kw = {"font": fontpath, "index": index, "cache": cache}
    result = {}
    for key in ("cold", "warm"):
        t = time.perf_counter()
        letters, _, hit = bank(size, size, **kw)
        result[key + "_bank_ms"] = round((time.perf_counter() - t) * 1000, 2)
        assert hit == (key == "warm")
    chinese = all(c in letters for c in "春天明月清风山水花园湖边小路黄昏落日")
    samples = (
        ["春天花园", "明月清风", "湖边小路", "黄昏落日"]
        if chinese
        else ["ROAD", "WAVE", "TREE", "HILL"]
    )

    def read(a, d, bg, fg, mode="mean", **options):
        return solve(a, d, 4, size, size, (d, d), bg, fg, mode, **kw, **options)

    for mode, d in [
        ("mean", 4),
        ("mean", 8),
        ("mean", 16),
        ("mean", 40),
        ("corner", 4),
        ("center", 4),
    ]:
        masks = []
        right = wrong = blank = 0
        for j, word in enumerate(samples):
            a, bg, fg = make_line(word, font, size, d, mode, j % 2, j // 2)
            report = read(a, d, bg, fg, mode, phrases=[samples[(j + 1) % 4]])
            mask = report["mask"]
            masks.append(mask)
            for t, c in zip(word, mask):
                blank += int(c == "□")
                right += int(t == c)
                wrong += int(c not in ("□", t))
            if d == 40:
                assert mask == "□□□□" and "phrase_diagnostics_only" not in report
            if d == 4 and mode == "mean":
                assert mask == word, (word, report)
                assert any(
                    b["pitch"] == d
                    for b in scan(np.repeat(a.astype("uint8")[:, :, None], 3, axis=2))
                )
        result[f"{mode}_{d}"] = {
            "correct": right,
            "incorrect": wrong,
            "blank": blank,
            "masks": masks,
        }
    flat = np.ones((40, 136)) * 238
    assert read(flat, 4, 238, 26)["reason"] == "low_contrast"
    noisy = flat + np.random.default_rng(7).normal(0, 20, flat.shape)
    assert read(noisy, 4, 238, 26)["status"] == "abstain"
    a, bg, fg = make_line(samples[0], font, size, 4, "mean")
    assert read(np.roll(a, 2, axis=1), 4, bg, fg)["status"] == "abstain"
    assert read(a, 4, fg, bg)["status"] == "abstain"
    assert read(a, 4, bg, fg, phrases=samples)["mask"] == read(a, 4, bg, fg)["mask"]
    assert (
        read(a, 4, bg, fg, phrases=samples)["phrase_diagnostics_only"][0]["index"] == 0
    )
    return {
        "controls": "synthetic",
        "alphabet": len(letters),
        "input": samples,
        "results": result,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", type=Path)
    ap.add_argument("--index", type=int, default=0)
    args = ap.parse_args()
    if not args.font:
        for name in ("Arial Unicode.ttf", "DejaVuSans.ttf"):
            try:
                args.font = Path(ImageFont.truetype(name, 32).path)
                break
            except OSError:
                continue
    if not args.font:
        ap.error("provide --font with a CJK or Latin font file")
    with tempfile.TemporaryDirectory() as cache:
        print(json.dumps(check(args.font, args.index, cache), ensure_ascii=False))
