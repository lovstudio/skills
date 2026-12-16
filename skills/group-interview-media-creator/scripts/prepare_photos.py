#!/usr/bin/env python3
"""Normalize event photos into paths.photos, find faces, and print a labelled sheet for drawing privacy boxes.

  "$PY" scripts/prepare_photos.py [--project project.json] [--from DIR] [--long-edge 3000] [--no-faces]

Output: <paths.photos>/<stem>.jpg, <paths.project>/photo-faces.json, <paths.frames>/photo-sheet-<n>.jpg.

Every photo ends up with its pixels upright and no orientation tag. The browser honours EXIF orientation
while PIL's size does not, so a rotated tag would make the privacy gate check a different crop from the
one the renderer shows. The colour profile stays with the photo, or the film and the covers would show it
in the wrong colours.

A photo is converted again when its source is newer or its long edge is not what this run asks for. Two sources
with one stem stop the run, since one would overwrite the other. Files of other formats are skipped and listed in
the report, apart from hidden files and the video, audio and text files a source folder normally holds.

A later batch (--from DIR) adds to photo-faces.json, and a photo already in it takes the new result. Sheets show the batch of this
run only, and replace the previous sheets. Each photo has its name on a band of its own above the picture, and the 0.1 grid
covers exactly the picture, so a box read off the sheet is in normalized photo coordinates. A name goes on the sheet as written when the project's
font is there (public/<theme.font_sans>); without it, Pillow's built-in font has no CJK, so such a name becomes a number, and sheet_index
in the report says which number is which photo.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True

from project_config import add_project_arg, load_project, replacing

SUFFIXES = {".heic", ".heif", ".jpg", ".jpeg", ".png"}
NOT_PHOTOS = {".mov", ".mp4", ".m4v", ".mkv", ".avi", ".mts", ".wav", ".m4a", ".mp3", ".aac", ".flac", ".json", ".md", ".txt", ".csv"}
QUALITY = 92
SHEET_COLS = 5
SHEET_ROWS = 4
THUMB_W = 380
CELL_GAP = 8
LABEL_H = 28
LABEL_SIZE = 20
LABEL_STROKE = 1  # a variable font opens at its default weight, often the thinnest one, which is hard to read at this size
ICC_RGB_MARKER = b"RGB "  # bytes 16-20 of an ICC profile name its colour space


def rgb_profile(im) -> bytes | None:
    """The image's ICC profile if it can still describe the pixels after convert("RGB"). A grey or CMYK profile cannot, and on RGB data it misleads."""
    icc = im.info.get("icc_profile")
    return icc if icc and icc[16:20] == ICC_RGB_MARKER else None


def upright(path: Path) -> None:
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        orientation = im.getexif().get(274)
        needs_mode = im.mode != "RGB"
        if orientation in (None, 1) and not needs_mode:
            return
        icc = rgb_profile(im)
        fixed = ImageOps.exif_transpose(im).convert("RGB")
    with replacing(path) as tmp:
        fixed.save(tmp, "JPEG", quality=QUALITY, icc_profile=icc)


def convert(src: Path, dst: Path, long_edge: int) -> None:
    sips = shutil.which("sips")
    if sips:  # the only route here that also reads HEIC without extra packages
        with replacing(dst) as tmp:
            r = subprocess.run([sips, "-s", "format", "jpeg", "-s", "formatOptions", str(QUALITY), "-Z", str(long_edge), str(src), "--out", str(tmp)],
                               capture_output=True, text=True)
            if r.returncode or not tmp.is_file():
                raise SystemExit(f"sips failed on {src.name}: {r.stderr.strip()[-400:]}")
    else:
        from PIL import Image, ImageOps

        if src.suffix.lower() in (".heic", ".heif"):
            raise SystemExit(f"{src.name}: HEIC needs macOS sips here; convert it to JPEG first")
        with Image.open(src) as im:
            icc = rgb_profile(im)
            fixed = ImageOps.exif_transpose(im).convert("RGB")
        fixed.thumbnail((long_edge, long_edge))
        with replacing(dst) as tmp:
            fixed.save(tmp, "JPEG", quality=QUALITY, icc_profile=icc)
    upright(dst)


def is_stale(src: Path, dst: Path, long_edge: int) -> bool:
    """Whether dst has to be made again. sips scales every photo to the long edge, smaller ones too; the fallback only shrinks."""
    from PIL import Image

    if not dst.is_file() or dst.stat().st_mtime < src.stat().st_mtime:
        return True
    with Image.open(dst) as im:
        have = max(im.size)
    if have == long_edge:
        return False
    if shutil.which("sips") or src.suffix.lower() in (".heic", ".heif"):
        return True
    with Image.open(src) as im:
        return have != min(long_edge, max(im.size))


def stem_collisions(files: list) -> list:
    """Groups of sources that land on one output file. APFS folds case and Unicode form, so two spellings of a name are one file there."""
    groups = {}
    for f in files:
        groups.setdefault(unicodedata.normalize("NFC", f.stem).casefold(), []).append(f.name)
    return [sorted(names) for names in groups.values() if len(names) > 1]


def split_sources(src_dir: Path) -> tuple:
    photos, skipped = [], []
    for f in sorted(src_dir.iterdir()):
        if not f.is_file() or f.name.startswith("."):
            continue
        suffix = f.suffix.lower()
        if suffix in SUFFIXES:
            photos.append(f)
        elif suffix not in NOT_PHOTOS:
            skipped.append(f.name)
    return photos, skipped


def merged_faces(target: Path, faces: dict) -> dict:
    old = {}
    if target.is_file():
        try:
            old = json.loads(target.read_text(encoding="utf-8"))
        except ValueError as e:
            raise SystemExit(f"{target} is not valid JSON ({e}). Fix or move it: overwriting it would lose the faces of the earlier batches.")
    return {**old, **faces}


def detect_faces(project, files: list) -> dict:
    r = subprocess.run([str(project.tool("photofaces")), *map(str, files)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"photofaces failed: {r.stderr.strip()[-400:]}")
    return json.loads(r.stdout)


def project_font(project, size: int):
    """The project's own font, or None. Pillow's built-in has no CJK glyphs, and a system font path would tie this script to one OS."""
    from PIL import ImageFont

    try:
        return ImageFont.truetype(str(project.public / project.get("theme.font_sans", "fonts/sans.ttf")), size)
    except OSError:
        return None


def builtin_font(size: int):
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=size)  # Pillow 10.1 and later
    except TypeError:
        return ImageFont.load_default()


def sheet_labels(files: list, font) -> tuple:
    """The label for each file, and which number stands for which name when a name could not be drawn."""
    labels, index = [], {}
    for n, f in enumerate(files, 1):
        if font is None and not f.stem.isascii():
            labels.append(f"#{n}")
            index[f"#{n}"] = f.stem
        else:
            labels.append(f.stem)
    return labels, index


def fit_label(draw, text: str, font, width: int) -> str:
    """Cut from the middle. Names that run long tend to differ at the end, as in a series of numbered shots."""
    if draw.textlength(text, font=font) <= width:
        return text
    keep = len(text)
    while keep > 2:
        keep -= 1
        short = f"{text[:(keep + 1) // 2]}..{text[-(keep // 2):]}"
        if draw.textlength(short, font=font) <= width:
            return short
    return text[:1]


def sheet_cell(path: Path, label: str, font):
    """The thumbnail with its grid, under a label band of its own."""
    from PIL import Image, ImageDraw

    with Image.open(path) as im:
        im = im.convert("RGB")
        thumb = im.resize((THUMB_W, max(1, int(round(im.height * THUMB_W / im.width)))))
    d = ImageDraw.Draw(thumb)
    W, H = thumb.size
    for k in range(1, 10):  # a 0.1 grid, so boxes can be read off the sheet in normalized coordinates
        x, y = int(round(W * k / 10)), int(round(H * k / 10))
        d.line([(x, 0), (x, H - 1)], fill=(255, 255, 255), width=1)
        d.line([(0, y), (W - 1, y)], fill=(255, 255, 255), width=1)
    cell = Image.new("RGB", (W, LABEL_H + H), (0, 0, 0))
    band = ImageDraw.Draw(cell)
    text = fit_label(band, label, font, W - 8)
    top, bottom = band.textbbox((0, 0), text, font=font, stroke_width=LABEL_STROKE)[1::2]
    # Centred from the glyphs' own box: a CJK font's line box is taller than Latin text's, and a fixed y would push it under the photo pasted below.
    band.text((4, (LABEL_H - top - bottom) // 2), text, fill=(255, 255, 0), font=font, stroke_width=LABEL_STROKE)
    cell.paste(thumb, (0, LABEL_H))
    return cell


def sheets(files: list, out_dir: Path, font=None) -> tuple:
    """photo-sheet-<n>.jpg for these files, and only these. Returns (paths, number-to-name table)."""
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("photo-sheet-*.jpg"):  # a smaller batch would otherwise leave pages of the previous one to be read by mistake
        old.unlink()
    labels, index = sheet_labels(files, font)
    draw_font = font or builtin_font(LABEL_SIZE)
    written = []
    per_sheet = SHEET_COLS * SHEET_ROWS
    for page, start in enumerate(range(0, len(files), per_sheet), 1):
        cells = [sheet_cell(f, label, draw_font) for f, label in zip(files[start:start + per_sheet], labels[start:start + per_sheet])]
        rows = [cells[i:i + SHEET_COLS] for i in range(0, len(cells), SHEET_COLS)]
        H = sum(max(c.height for c in r) + CELL_GAP for r in rows)
        sheet = Image.new("RGB", (SHEET_COLS * (THUMB_W + CELL_GAP), H), "white")
        y = 0
        for r in rows:
            for i, c in enumerate(r):
                sheet.paste(c, (i * (THUMB_W + CELL_GAP), y))
            y += max(c.height for c in r) + CELL_GAP
        path = out_dir / f"photo-sheet-{page}.jpg"
        with replacing(path) as tmp:
            sheet.save(tmp, "JPEG", quality=85)
        written.append(path)
    return written, index


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("--from", dest="src", help="directory holding the photos (default: paths.sources)")
    ap.add_argument("--long-edge", type=int, default=3000)
    ap.add_argument("--no-faces", action="store_true", help="skip Vision face boxes (they need macOS swiftc)")
    a = ap.parse_args()
    p = load_project(a.project)
    src_dir = Path(a.src).expanduser() if a.src else p.path("sources")
    if not src_dir.is_dir():
        sys.exit(f"not a directory: {src_dir}")
    out = p.path("photos")
    out.mkdir(parents=True, exist_ok=True)
    srcs, skipped = split_sources(src_dir)
    if not srcs:
        sys.exit(f"no photos in {src_dir}" + (f"; these formats are not supported: {skipped}" if skipped else ""))
    collisions = stem_collisions(srcs)
    if collisions:
        sys.exit("these sources would land on one output file, so one photo would replace the other. Rename them first:\n" + "\n".join(f"  {names}" for names in collisions))
    done, converted = [], 0
    for f in srcs:
        dst = out / f"{f.stem}.jpg"
        if is_stale(f, dst, a.long_edge):
            convert(f, dst, a.long_edge)
            converted += 1
        done.append(dst)
    report = {"photos": len(done), "converted": converted, "dir": str(out), "skipped_unsupported": skipped}
    if not a.no_faces:
        target = p.path("project") / "photo-faces.json"
        faces = merged_faces(target, detect_faces(p, done))
        with replacing(target) as tmp:
            tmp.write_text(json.dumps(faces, ensure_ascii=False, indent=1), encoding="utf-8")
        report["faces"] = str(target)
        report["faces_total"] = len(faces)
    written, index = sheets(done, p.path("frames"), project_font(p, LABEL_SIZE))
    report["sheets"] = [str(x) for x in written]
    if index:
        report["sheet_index"] = index
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if skipped:
        print(f"Skipped {len(skipped)} file(s) of unsupported formats, listed above: nothing from them is on the sheets. Convert them to JPEG if they are photos.")
    if index:
        print("The project font is missing, so names it could not draw are numbers on the sheets: sheet_index says which is which.")
    if report.get("faces_total", 0) > len(done):
        print(f"The sheets show the {len(done)} photos of this batch. Run again without --from for a batch's sheets; nothing is converted twice.")
    print("Next: read the sheets, then write boxes for everyone who asked not to appear into photo-privacy.json. Include hands and sleeves, not only faces.")


if __name__ == "__main__":
    main()
