#!/usr/bin/env python3
"""可选的一步：拿找回的小图，去用户指定的照片文件夹里找原图，换成清晰版。

只读照片，不改动、不上传。逐像素对得上的，裁成正方形存进工作目录并自动采用；
差一点的放进 originals/review.jpg，看过再决定：把 avatars.json 里那一条的 candidate.image 抄到 original 就算采用。

向标准输出打印一份 JSON，进度走标准错误；退出码 0 成功，1 出错。
"""
import argparse
import collections
import io
import json
import multiprocessing
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from avatar_history import HistoryError, emit, np, open_work, read_json, save_picture, say, write_json, Image, ImageDraw, ImageOps  # noqa: E402
from PIL import ImageFile  # noqa: E402

ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = 400000000

ACCEPT = 0.975      # 实测：真原图大多在 0.98 以上，同一场景的另一张最高 0.967
MAYBE = 0.95        # 也有一张真原图只有 0.967，所以这中间的要看过再定
SEARCH_SIDE = 560   # 先在缩略图上找，够快
COARSE, FINE = 16, 28
KINDS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")
SKIP_FOLDERS = {"node_modules", "__pycache__", "site-packages", "dist", "target", "venv"}


def unit(values):
    values = values - values.mean(axis=-1, keepdims=True)
    return values / (np.linalg.norm(values, axis=-1, keepdims=True) + 1e-6)


def inner(image, side, mode):
    """去掉四周 6% 再缩小：圆角和边缘不参与比较。"""
    margin = image.size[0] * 0.06
    return np.asarray(image.resize((side, side), Image.LANCZOS, box=(margin, margin, image.size[0] - margin, image.size[1] - margin)).convert(mode), np.float32).ravel()


def open_photo(path, side=None):
    """打开一张照片；HEIC 用系统自带的 sips 转一下。"""
    if path.lower().endswith((".heic", ".heif")):
        handle, jpeg = tempfile.mkstemp(suffix=".jpg")
        os.close(handle)
        try:
            size = ["-Z", str(side)] if side else []
            subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg"] + size + [path, "--out", jpeg], check=True, capture_output=True)
            with open(jpeg, "rb") as opened:
                data = opened.read()
        finally:
            os.unlink(jpeg)
        image = Image.open(io.BytesIO(data))
    else:
        image = Image.open(path)
        if side and image.format == "JPEG":
            image.draft("RGB", (side, side))
    taken = None
    try:
        taken = image.getexif().get_ifd(0x8769).get(36867) or None
    except Exception:
        pass
    image = ImageOps.exif_transpose(image).convert("RGB")
    if side:
        image.thumbnail((side, side), Image.BILINEAR)
    return image, taken


TARGETS = {}


def set_targets(coarse, fine):
    TARGETS.update(coarse=coarse, fine=fine)


def search(path):
    """在一张照片里找所有头像：先用灰度小图滑窗粗找，再用彩色小图细调。返回 [(第几张头像, 相似度, 位置)]，打不开返回 None。"""
    try:
        if os.path.getsize(path) < 2000:
            return path, None
        photo, _ = open_photo(path, SEARCH_SIDE)
    except Exception:
        return path, None
    width, height = photo.size
    short = min(width, height)
    if short < 48 or max(width, height) / short > 5:
        return path, []
    grey, best = photo.convert("L"), {}
    scale = 1.0
    while scale > 0.25:
        side = 0.88 * scale * short
        scale *= 0.93
        if side < 24:
            break
        ratio = COARSE / side
        across, down = max(COARSE, round(width * ratio)), max(COARSE, round(height * ratio))
        pixels = np.asarray(grey.resize((across, down), Image.BOX), np.float32)
        windows = np.lib.stride_tricks.sliding_window_view(pixels, (COARSE, COARSE)).reshape(-1, COARSE * COARSE)
        usable = np.where(windows.std(axis=1) > 5)[0]
        if not len(usable):
            continue
        scores = unit(windows[usable]) @ TARGETS["coarse"].T
        for target in np.where(scores.max(axis=0) > 0.8)[0]:
            at = int(scores[:, target].argmax())
            if scores[at, target] > best.get(target, (0,))[0]:
                y, x = divmod(int(usable[at]), across - COARSE + 1)
                best[target] = (float(scores[at, target]), x / ratio, y / ratio, side)
    hits = []
    for target, (_, x, y, side) in sorted(best.items(), key=lambda item: -item[1][0])[:6]:
        score = -1.0
        for step in (0.05, 0.025, 0.0125):
            middle_x, middle_y, base = x + side / 2, y + side / 2, side
            for grow in (-1, 0, 1):
                for right in (-1, 0, 1):
                    for lower in (-1, 0, 1):
                        s = base * (1 + grow * step)
                        left, top = middle_x + right * step * base - s / 2, middle_y + lower * step * base - s / 2
                        if left < -1 or top < -1 or left + s > width + 1 or top + s > height + 1:
                            continue
                        box = (max(0, left), max(0, top), min(width, left + s), min(height, top + s))
                        patch = np.asarray(photo.resize((FINE, FINE), Image.BILINEAR, box=box), np.float32).ravel()
                        value = float(unit(patch) @ TARGETS["fine"][target])
                        if value > score:
                            score, x, y, side = value, left, top, s
        if score > 0.9:
            whole = side / 0.88   # 换算回没裁边的整张头像
            hits.append((int(target), score, ((x - whole * 0.06) / width, (y - whole * 0.06) / height, whole / width)))
    return path, hits


def settle(avatar, photo, spot):
    """在原尺寸上逐像素对齐，返回（相似度, 左, 上, 边长）。"""
    size = avatar.size[0]
    goal = np.asarray(avatar, np.float32)[3:-3, 3:-3].ravel()
    goal = unit(goal)
    width, height = photo.size
    side = spot[2] * width
    ratio = min(1.0, size * 8 / side)
    small = photo.resize((max(1, round(width * ratio)), max(1, round(height * ratio))), Image.LANCZOS)
    w, h = small.size
    slack = side * ratio * 0.02

    def score(at):
        x, y, s = at
        if s < size / 2 or x < -slack or y < -slack or x + s > w + slack or y + s > h + slack:
            return -1.0
        patch = small.resize((size, size), Image.LANCZOS, box=(max(0, x), max(0, y), min(w, x + s), min(h, y + s)))
        return float(unit(np.asarray(patch, np.float32)[3:-3, 3:-3].ravel()) @ goal)

    at = (spot[0] * width * ratio, spot[1] * height * ratio, side * ratio)
    best = score(at)
    for step in (0.03, 0.015, 0.008, 0.004, 0.002):
        step *= side * ratio
        moves = [(step, 0, 0), (-step, 0, 0), (0, step, 0), (0, -step, 0), (0, 0, step), (0, 0, -step),
                 (-step / 2, -step / 2, step), (step / 2, step / 2, -step), (-step / 2, 0, step), (step / 2, 0, -step)]
        better = True
        while better:
            better = False
            for move in moves:
                tried = tuple(a + b for a, b in zip(at, move))
                value = score(tried)
                if value > best + 1e-6:
                    best, at, better = value, tried, True
    return (best,) + tuple(v / ratio for v in at)


def photo_files(folders):
    for folder in folders:
        for root, names, files in os.walk(os.path.expanduser(folder)):
            names[:] = [n for n in names if n not in SKIP_FOLDERS and not n.startswith(".") and not n.endswith((".app", ".photoslibrary"))]
            for name in sorted(files):
                if not name.startswith(".") and name.lower().endswith(KINDS):
                    yield os.path.join(root, name)


def review_sheet(pairs, path):
    sheet = Image.new("RGB", (2 * 408, len(pairs) * 228), "white")
    pen = ImageDraw.Draw(sheet)
    for row, (name, score, small, large) in enumerate(pairs):
        sheet.paste(small.resize((200, 200), Image.BICUBIC), (4, row * 228 + 2))
        sheet.paste(large.resize((200, 200), Image.LANCZOS), (212, row * 228 + 2))
        sheet.paste(large.resize(small.size, Image.LANCZOS).resize((200, 200), Image.BICUBIC), (420, row * 228 + 2))
        pen.text((8, row * 228 + 206), "%s  %.3f   recovered / photo / photo at the same size" % (name, score), fill="black")
    sheet.save(path, quality=90)


def find(work, folders, jobs):
    book_path = os.path.join(work, "avatars.json")
    if not os.path.exists(book_path):
        raise HistoryError("work", "还没有结果，先运行 avatar_history.py recover")
    book = read_json(book_path)
    wanted = []
    for entry in book["avatars"]:
        picture = Image.open(os.path.join(work, entry["image"])).convert("RGB")
        if entry.get("status") == "confirmed" and not entry.get("original") and picture.size[0] <= 132:
            wanted.append((entry, picture))
    paths = list(photo_files(folders))
    if not paths:
        raise HistoryError("photos", "这些文件夹里没有照片")
    if not wanted:
        return {"photos": len(paths), "adopted": 0, "maybe": [], "wanted": 0}
    coarse = unit(np.stack([inner(p, COARSE, "L") for _, p in wanted]))
    fine = unit(np.stack([inner(p, FINE, "RGB") for _, p in wanted]))
    hits, unreadable = collections.defaultdict(list), 0
    with multiprocessing.Pool(jobs, set_targets, (coarse, fine)) as pool:
        for done, (path, found) in enumerate(pool.imap_unordered(search, paths, chunksize=8), 1):
            unreadable += found is None
            for target, score, spot in found or ():
                hits[target].append((score, path, spot))
            if done % 1000 == 0 or done == len(paths):
                say("比对照片 %d/%d" % (done, len(paths)))
    folder = os.path.join(work, "originals")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    adopted, maybe, pairs, late = 0, [], [], []
    for target, (entry, picture) in enumerate(wanted):
        best = None
        for _, path, spot in sorted(hits[target], key=lambda h: -h[0])[:6]:
            try:
                photo, taken = open_photo(path)
            except Exception:
                continue
            score, x, y, side = settle(picture, photo, spot)
            if side > picture.size[0] * 1.2 and (best is None or score > best[0]):   # 比找回的还小就没意义
                box = (max(0, round(x)), max(0, round(y)), min(photo.size[0], round(x + side)), min(photo.size[1], round(y + side)))
                best = (score, photo.crop(box), taken)
        if best is None or best[0] < MAYBE:
            continue
        score, crop, taken = best
        edge = min(crop.size)
        crop = crop.resize((edge, edge), Image.LANCZOS)
        crop.thumbnail((2048, 2048), Image.LANCZOS)
        if score >= ACCEPT:
            entry["original"] = "originals/%s.jpg" % entry["id"]
            entry["originalScore"] = round(score, 4)
            save_picture(crop, os.path.join(work, entry["original"]))
            adopted += 1
            day = str(taken or "")[:10].replace(":", "-")
            if day and entry.get("date") and day > entry["date"]:
                late.append({"id": entry["id"], "taken": day, "date": entry["date"]})   # 照片不可能比头像晚
        else:
            entry["candidate"] = {"image": "originals/%s-maybe.jpg" % entry["id"], "score": round(score, 4)}
            save_picture(crop, os.path.join(work, entry["candidate"]["image"]))
            maybe.append({"id": entry["id"], "score": round(score, 4)})
            pairs.append((entry["id"], score, picture, crop))
    if pairs:
        review_sheet(pairs, os.path.join(folder, "review.jpg"))
    write_json(book_path, book)
    return {"photos": len(paths), "unreadable": unreadable, "wanted": len(wanted), "adopted": adopted, "maybe": maybe, "takenAfterDate": late}


def main(argv=None):
    parser = argparse.ArgumentParser(description="去照片文件夹里找旧头像的原图")
    parser.add_argument("--work", required=True, help="avatar_history.py recover 用的工作目录")
    parser.add_argument("--photos", required=True, nargs="+", help="照片文件夹，可以给多个")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args(argv)
    try:
        return emit(dict({"ok": True, "command": "find_originals"}, **find(open_work(args.work), args.photos, args.jobs)))
    except HistoryError as error:
        return emit({"ok": False, "command": "find_originals", "error": dict({"stage": error.stage, "message": str(error)}, **error.detail)}, 1)


if __name__ == "__main__":
    sys.exit(main())
