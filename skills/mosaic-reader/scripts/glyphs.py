"""Local raster banks. Cache only the fixed, public character inventory."""

import hashlib
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import PIL
from PIL import Image, ImageDraw, ImageFont


def alphabet(full):
    if full:
        han = "".join(map(chr, range(0x4E00, 0xA000)))
    else:
        han = bytes(
            v for a in range(0xB0, 0xD8) for b in range(0xA1, 0xFF) for v in (a, b)
        ).decode("gb2312", "ignore")
    return "".join(
        dict.fromkeys(
            han + "，。！？、：；（）《》“”…" + "".join(map(chr, range(33, 127)))
        )
    )


def apple(chars, size, width, smooth):
    if sys.platform != "darwin":
        raise ValueError("Apple UI requires macOS; pass --font PATH")
    with tempfile.TemporaryDirectory() as tmp:
        exe = str(Path(tmp) / "raster")
        subprocess.run(
            [
                "cc",
                "-O2",
                str(Path(__file__).with_name("apple.c")),
                "-framework",
                "CoreText",
                "-framework",
                "CoreGraphics",
                "-framework",
                "CoreFoundation",
                "-o",
                exe,
            ],
            check=True,
        )
        raw = subprocess.check_output(
            [exe, str(size), str(width), str(int(smooth))],
            input=" ".join(str(ord(c)) for c in chars).encode(),
        )
    return np.frombuffer(raw, np.uint8).reshape(len(chars), size, width)


def freetype(chars, size, width, path, index):
    from fontTools.ttLib import TTFont

    with TTFont(path, fontNumber=index, lazy=True) as ff:
        coverage = set(ff.getBestCmap())
    font = ImageFont.truetype(str(path), size, index=index)
    a = np.zeros((len(chars), size, width), np.uint8)
    tile = Image.new("L", (width, size))
    draw = ImageDraw.Draw(tile)
    for i, c in enumerate(chars):
        if ord(c) not in coverage:
            continue
        tile.paste(0, (0, 0, width, size))
        draw.text((width / 2, round(size * 0.87)), c, 255, font, anchor="ms")
        a[i] = np.asarray(tile)
    return a


def bank(size, width, font=None, index=0, full=False, smooth=False, cache=None):
    chars = alphabet(full)
    shape = (len(chars), size, width)
    if np.prod(shape) > 128_000_000:
        raise ValueError(
            "glyph bank too large; use the common alphabet or a smaller size"
        )
    if font:
        ident = hashlib.sha256(Path(font).read_bytes()).hexdigest()
    else:
        ident = ("system-ui", platform.mac_ver()[0], platform.machine())
    code = (
        Path(__file__).read_bytes() + Path(__file__).with_name("apple.c").read_bytes()
    )
    key = hashlib.sha256(
        code + repr((PIL.__version__, ident, index, smooth, chars, shape)).encode()
    ).hexdigest()
    a = None
    if cache:
        target = Path(cache) / (key + ".npy")
        if target.is_file() and target.stat().st_size < np.prod(shape) + 8192:
            try:
                data = np.load(target, allow_pickle=False, mmap_mode="r")
                if data.dtype == np.uint8 and data.shape == shape:
                    a = data
            except (ValueError, OSError, EOFError):
                pass
    hit = a is not None
    if not hit:
        a = (
            freetype(chars, size, width, font, index)
            if font
            else apple(chars, size, width, smooth)
        )
        if cache:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
                np.save(f, a, allow_pickle=False)
            os.replace(f.name, target)
    keep = np.flatnonzero(a.max(axis=(1, 2)) > 0)
    if len(keep) < 2:
        raise ValueError("font lacks usable glyphs")
    return "".join(chars[i] for i in keep), a[keep], hit
