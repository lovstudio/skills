#!/usr/bin/env python3
"""Redact and prepare product screenshots before they enter a film (run on every capture, before any render).

usage:
  redact.py crop    IN OUT --box X0 Y0 X1 Y1
  redact.py blur    IN OUT --box X0 Y0 X1 Y1 [--box ...] [--radius 7]     prices, balances, phone numbers, IDs
  redact.py erase   IN OUT --row Y0 Y1 --cut X0 X1 [--fill-from X]      delete a word in a text field and close the gap
                                                                          (e.g. an account name before a path); fill comes
                                                                          from a clean stretch of the same field at --fill-from
  redact.py decolor IN OUT [--rgb 170 140 140] [--delta 60]            remove a reviewer's red box drawn on a screenshot
  redact.py grid    IN OUT [--step 100]                                 overlay a coordinate grid to locate boxes by eye

Boxes are in source pixels. Keep the original next to the output and record every change in the episode's SOURCES.json.
"""
import argparse

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def load(p):
    im = Image.open(p)
    return im.convert("RGBA") if im.mode in ("P", "RGBA", "LA") else im.convert("RGB")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("crop", "blur", "erase", "decolor", "grid"):
        s = sub.add_parser(name)
        s.add_argument("inp")
        s.add_argument("out")
        if name in ("crop", "blur"):
            s.add_argument("--box", nargs=4, type=int, action="append", required=True)
        if name == "blur":
            s.add_argument("--radius", type=float, default=7)
        if name == "erase":
            s.add_argument("--row", nargs=2, type=int, required=True)
            s.add_argument("--cut", nargs=2, type=int, required=True)
            s.add_argument("--fill-from", type=int, required=True)
            s.add_argument("--until", type=int, default=None, help="right end of the text to shift left (default: image width)")
        if name == "decolor":
            s.add_argument("--rgb", nargs=3, type=int, default=[170, 140, 140], help="min R, max G, max B")
            s.add_argument("--delta", type=int, default=60, help="min R−G")
        if name == "grid":
            s.add_argument("--step", type=int, default=100)
    a = ap.parse_args()
    im = load(a.inp)
    if a.cmd == "crop":
        im = im.crop(tuple(a.box[0]))
    elif a.cmd == "blur":
        for b in a.box:
            im.paste(im.crop(tuple(b)).filter(ImageFilter.GaussianBlur(a.radius)), (b[0], b[1]))
    elif a.cmd == "erase":
        y0, y1 = a.row
        x0, x1 = a.cut
        right = a.until or im.width
        seg = im.crop((x1, y0, right, y1))
        gap = x1 - x0
        fill = im.crop((a.fill_from, y0, a.fill_from + gap, y1))
        im.paste(seg, (x0, y0))
        im.paste(fill, (right - gap, y0))
    elif a.cmd == "decolor":
        arr = np.array(im.convert("RGB")).astype(int)
        r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
        m = (r > a.rgb[0]) & (g < a.rgb[1]) & (b < a.rgb[2]) & ((r - g) > a.delta)
        grow = m.copy()
        grow[1:] |= m[:-1]; grow[:-1] |= m[1:]; grow[:, 1:] |= m[:, :-1]; grow[:, :-1] |= m[:, 1:]
        arr[grow] = [255, 255, 255]
        im = Image.fromarray(arr.astype("uint8"))
        print({"pixels": int(m.sum())})
    elif a.cmd == "grid":
        bg = Image.new("RGBA", im.size, "white")
        bg.alpha_composite(im.convert("RGBA"))
        im = bg.convert("RGB")
        d = ImageDraw.Draw(im)
        for x in range(0, im.width, a.step):
            d.line([(x, 0), (x, im.height)], fill=(255, 0, 0), width=1)
            d.text((x + 2, 2), str(x), fill=(255, 0, 0))
        for y in range(0, im.height, a.step // 2):
            d.line([(0, y), (im.width, y)], fill=(0, 0, 255), width=1)
            d.text((2, y + 2), str(y), fill=(0, 0, 255))
    im.save(a.out)


if __name__ == "__main__":
    main()
