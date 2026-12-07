#!/usr/bin/env python3
"""活动照片批处理：自然美颜，全组统一加 Logo。全程本机运行，不联网，不改原图。

    event_photo.py scan   <照片文件夹> --work <工作目录> [--logo logo.png] [--prefix 名称]
    event_photo.py sample --work <工作目录> [--only 003,017,021]
    event_photo.py run    --work <工作目录> --out <新的版本目录>
    event_photo.py verify --work <工作目录> --out <版本目录>

scan 出联系表、人脸编号图和 config.json；看完图、改好 config.json 再往下走。
Logo 的位置和大小只能全组设一次，不能逐张设。

退出码：0 成功；1 verify 没通过；2 参数或设置有误；3 有照片处理失败（其余照常出片）。
依赖：Python 3.9+、opencv-python、Pillow、numpy。SVG Logo 另需 rsvg-convert。
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps
except ImportError as e:
    sys.exit(f"缺少依赖 {e.name}，请先运行：python3 -m pip install opencv-python pillow numpy")

MODEL = Path(__file__).resolve().parent.parent / "assets/yunet/face_detection_yunet_2023mar.onnx"
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
Image.MAX_IMAGE_PIXELS = 300_000_000

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".heic", ".heif"}
RAW_EXT = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2"}
EDITORS = re.compile(r"lightroom|photoshop|capture one|snapseed|meitu|美图|vsco|醒图|pixelcake|像素蛋糕", re.I)
CORNERS = {"top-left", "top-right", "bottom-left", "bottom-right"}
PHOTO_KEYS = {"exclude", "skip_faces", "strength", "tone", "lift"}
MANIFEST = "处理清单.csv"
MIN_FACE = 60               # 比这更窄的脸只跟着全组校色偏，不磨皮：像素太少，磨了只会糊
SKIN_HUE = (42.0, 68.0)     # 各种肤色在正常光下的 Lab 色相角范围；只有整组偏出去才校


def explain(e):
    text = str(e)
    if isinstance(e, Image.UnidentifiedImageError):
        return "不是能识别的图片，可能是空文件或改过后缀"
    if "truncated" in text or "broken" in text:
        return "文件不完整，请重新导出或下载"
    return f"{type(e).__name__}: {text}"[:160]


class UserError(Exception):
    """参数或设置问题，直接把话说给用户听。"""


# ---------- 小工具 ----------

def smoothstep(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def blur(x, sigma):
    return cv2.GaussianBlur(x, (0, 0), max(0.5, float(sigma)))


def to_lab(rgb):
    lab = cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    lab[..., 0] *= 2.55
    return lab


def to_rgb(lab):
    lab = lab.copy()
    lab[..., 0] /= 2.55
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB) * 255 + 0.5, 0, 255).astype(np.uint8)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def natural(p):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def inside(child, parent):
    child, parent = child.resolve(), parent.resolve()
    return child == parent or parent in child.parents


# ---------- 读写照片 ----------

def list_photos(src):
    files = sorted((p for p in src.iterdir() if p.is_file() and not p.name.startswith(".")), key=natural)
    photos = [p for p in files if p.suffix.lower() in PHOTO_EXT]
    raws = [p.name for p in files if p.suffix.lower() in RAW_EXT]
    wx = [re.match(r"微信图片_\d+_(\d+)_\d+$", p.stem) for p in photos]
    ids = [m.group(1).zfill(3) for m in wx if m]
    if len(ids) != len(photos) or len(set(ids)) != len(ids):
        n = max(3, len(str(len(photos))))
        ids = [str(i + 1).zfill(n) for i in range(len(photos))]
    return sorted(zip(ids, photos), key=lambda t: (len(t[0]), t[0])), raws


def open_image(path):
    if path.suffix.lower() in {".heic", ".heif"}:
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            sips = shutil.which("sips")
            if not sips:
                raise ValueError("HEIC 打不开：装 pillow-heif，或先转成 JPG")
            with tempfile.TemporaryDirectory() as tmp:
                jpg = Path(tmp) / "x.jpg"
                subprocess.run([sips, "-s", "format", "jpeg", "-s", "formatOptions", "100", str(path), "--out", str(jpg)],
                               check=True, capture_output=True)
                im = Image.open(jpg)
                im.load()
                return im
    im = Image.open(path)
    im.load()
    return im


def clean_exif(exif):
    """方向归一；去掉位置、机身序列号和机主名。拍摄时间、相机型号、作者保留。"""
    try:
        exif[0x0112] = 1
        sub = exif.get_ifd(0x8769)
        for tag in (0x927C, 0xA430, 0xA431, 0xA435):
            sub.pop(tag, None)
        if sub:
            exif[0x8769] = dict(sub)
        if 0x8825 in exif:
            del exif[0x8825]
        return exif.tobytes()
    except Exception:  # EXIF 本身是坏的：宁可不带，也不因此丢一张照片
        return b""


def load(path):
    """返回 (RGB 像素, 干净的 EXIF, 拍摄或编辑软件名)。像素已按拍摄方向转正，颜色已转 sRGB。"""
    im = open_image(path)
    icc = im.info.get("icc_profile")
    try:
        exif = im.getexif()
        software = str(exif.get(0x0131, "") or "")
        im = ImageOps.exif_transpose(im)
        raw = clean_exif(exif)
    except Exception:
        software, raw = "", b""
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        rgba = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), rgba).convert("RGB")
    if icc:
        try:
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), SRGB, outputMode="RGB")
        except (ImageCms.PyCMSError, OSError, ValueError):
            pass
    return np.array(im.convert("RGB")), raw, software


def save_jpeg(rgb, path, exif):
    kw = {"quality": 95, "subsampling": 0, "icc_profile": SRGB.tobytes()}
    tmp = path.with_name(path.name + ".part")
    try:
        Image.fromarray(rgb).save(tmp, "JPEG", exif=exif, **kw)
    except ValueError:  # EXIF 超过 64 KB
        Image.fromarray(rgb).save(tmp, "JPEG", **kw)
    with Image.open(tmp) as chk:
        chk.load()
        if chk.size != (rgb.shape[1], rgb.shape[0]):
            raise OSError("成片尺寸不对")
    os.replace(tmp, path)


# ---------- 人脸 ----------

def detect(rgb):
    """两个尺度各找一遍再合并：小尺度找近处的大脸，大尺度找合影后排的小脸。"""
    h, w = rgb.shape[:2]
    found, done = [], set()
    for side in (1280, 2560):
        s = min(1.0, side / max(h, w))
        if s in done:
            continue
        done.add(s)
        small = cv2.resize(rgb[..., ::-1], None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        det = cv2.FaceDetectorYN.create(str(MODEL), "", (small.shape[1], small.shape[0]), 0.6, 0.3, 500)
        _, out = det.detect(small)
        if out is not None:
            found += [np.r_[f[:14] / s, f[14]] for f in out]
    keep = []
    for f in sorted(found, key=lambda f: -f[14]):
        if all(iou(f, k) < 0.3 for k in keep):
            keep.append(f)
    keep.sort(key=lambda f: f[0] + f[2] / 2)
    return [[round(float(v), 2) for v in f] for f in keep]


def iou(a, b):
    x = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    y = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return x * y / max(1e-6, min(a[2] * a[3], b[2] * b[3]))


def skin_median(lab, f):
    x, y, w, h = f[:4]
    cx, cy, r = int(x + w / 2), int(y + h * 0.55), max(2, int(w * 0.18))
    p = lab[max(0, cy - r):max(0, cy + r), max(0, cx - r):max(0, cx + r)].reshape(-1, 3)
    return np.median(p, 0) if len(p) else np.zeros(3, np.float32)


# ---------- 光线 ----------

def expose(lab, faces, lift):
    """按整张照片的曝光提亮，所有人一起提同样多，不把谁的肤色往某个固定亮度上拉。

    人脸只用来做两个限制：已经够亮的不再往上推，压黑位不许把人压暗。
    逆光或偏暗的场子由 Agent 看图后设 lift。
    """
    L = lab[..., 0]
    black = min(14.0, float(np.percentile(L, 1)) * 0.5)
    base = np.clip((L - black) * 255 / (255 - black), 0, 255)

    def gamma(v, goal):
        v = float(np.clip(v, 16 + black, 245))
        return math.log(min(goal, 250) / 255) / math.log((v - black) / (255 - black))

    ref = max(16.0, float(np.median(L)))
    g = gamma(ref, max(ref, ref + (118 - ref) * 0.7))
    skin = [float(skin_median(lab, f)[0]) for f in faces if f[2] >= MIN_FACE]
    if skin:
        bright, dark = float(np.percentile(skin, 75)), min(skin)
        g = min(max(g, gamma(bright, max(bright, 160))), gamma(dark, dark))
    g = float(np.clip(g, 0.78, 1.0)) * (1 - 0.3 * lift)
    lifted = 255 * (base / 255) ** g
    lab[..., 0] = base + (lifted - base) * (1 - smoothstep(190, 250, base))  # 大屏和灯具不再提
    lab[..., 1:] *= 1.07
    return g


def cast(lab, faces):
    """整组人的肤色偏出正常色相才校，全组用同一个校正量，所以人与人的差别不变。"""
    meds = [skin_median(lab, f) for f in faces if f[2] >= 60] or [skin_median(lab, f) for f in faces]
    if not meds:
        return 0.0, 0.0
    a, b = float(np.median([m[1] for m in meds])), float(np.median([m[2] for m in meds]))
    if math.hypot(a, b) < 4:  # 黑白照片
        return 0.0, 0.0
    hue = math.degrees(math.atan2(b, a))
    if SKIN_HUE[0] <= hue <= SKIN_HUE[1]:
        return 0.0, 0.0
    edge = math.radians(SKIN_HUE[0] if hue < SKIN_HUE[0] else SKIN_HUE[1])
    t = max(0.0, a * math.cos(edge) + b * math.sin(edge))
    return tuple(float(np.clip(d * 0.5, -4, 4)) for d in (t * math.cos(edge) - a, t * math.sin(edge) - b))


# ---------- 美颜 ----------

def ellipse(shape, c, ax, feather):
    m = np.zeros(shape, np.float32)
    cv2.ellipse(m, (int(c[0]), int(c[1])), (max(1, int(ax[0])), max(1, int(ax[1]))), 0, 0, 360, 1.0, -1)
    return blur(m, feather)


def guided(I, r, eps):
    k = (2 * r + 1, 2 * r + 1)
    mean = cv2.blur(I, k)
    var = cv2.blur(I * I, k) - mean * mean
    a = var / (var + eps)
    return cv2.blur(a, k) * I + cv2.blur(mean * (1 - a), k)


def retouch(lab, f, strength, shift):
    """修一张脸：压斑块、匀色、去油光、去镜片反光。不动脸型五官，也不往某个固定肤色上靠。"""
    f = np.asarray(f[:14], np.float32)
    H, W = lab.shape[:2]
    x, y, w, h = f[:4]
    x0, y0 = int(max(0, x - 0.8 * w)), int(max(0, y - 0.6 * h))
    x1, y1 = int(min(W, x + 1.8 * w)), int(min(H, y + 1.9 * h))
    roi = lab[y0:y1, x0:x1]
    if min(roi.shape[:2]) < 8:
        return
    L, a, b = (roi[..., i].copy() for i in range(3))
    Lm, am, bm = skin_median(lab, f)
    pts = f[4:14].reshape(5, 2) - (x0, y0)
    cx, cy = x + w / 2 - x0, y - y0

    # 皮肤 = 色度贴近这张脸自己的肤色；偏红一侧放宽，否则红斑会被排除在外
    as_, bs_ = blur(a, w / 120), blur(b, w / 120)
    da = np.where(as_ > am, (as_ - am) / 15, (as_ - am) / 8)
    db = (bs_ - bm) / 10
    skin = (1 - smoothstep(0.9, 1.5, np.sqrt(da * da + db * db))) * smoothstep(0.45 * Lm, 0.7 * Lm + 1, blur(L, w / 150))

    face = ellipse(L.shape, (cx, cy + 0.52 * h), (0.60 * w, 0.64 * h), w / 18)
    wide = ellipse(L.shape, (cx, cy + 0.66 * h), (0.92 * w, 1.0 * h), w / 5)
    eyes = np.maximum(*(ellipse(L.shape, p, (0.15 * w, 0.085 * w), w / 45) for p in pts[:2]))
    mouth_w = max(0.14 * w, 0.62 * float(np.linalg.norm(pts[3] - pts[4])))
    mouth = ellipse(L.shape, pts[3:5].mean(0), (mouth_w, 0.10 * w), w / 45)
    # 侧脸的嘴部定位会落到脸颊上，所以匀色和校色只避开确实比皮肤偏红或偏紫的唇部像素
    lips = blur(mouth * smoothstep(4, 9, np.maximum(0, as_ - am) + np.maximum(0, bm - bs_)), w / 90)
    smooth_m = blur(skin * face * (1 - np.maximum(eyes, mouth)), w / 90)
    even_m = blur(skin * face * (1 - np.maximum(eyes, lips)), w / 90)
    tone_m = blur(skin, w / 40) * wide * (1 - 0.85 * lips)
    k = strength * float(smoothstep(MIN_FACE, 130, w))

    # 三频段：基底保边、中频（斑块痘印）压低、高频（毛孔胡茬）基本保留
    hi = L - blur(L, w / 260)
    base = guided(L, max(2, int(w / 15)), 90.0)
    mid = L - hi - base
    keep = 0.28 + 0.72 * smoothstep(9, 24, np.abs(mid))
    L2 = base + mid * keep + hi * 0.85
    L = L + (L2 - L) * smooth_m * k

    # 匀色：色度只在皮肤内部做归一化平均，不会把口红和帽子的颜色带进来
    wsum = blur(even_m, w / 12) + 1e-4
    a_avg, b_avg = blur(a * even_m, w / 12) / wsum, blur(b * even_m, w / 12) / wsum
    red = np.maximum(0, blur(a, w / 40) - am)
    a2 = a + (a_avg - a) * 0.6
    a2 = np.where(a2 > am, am + (a2 - am) * 0.55, a2)
    L = L + 0.7 * red * even_m * k
    a = a + (a2 - a) * even_m * k
    b = b + (b_avg - b) * 0.6 * even_m * k

    # 校色偏：整张照片同一个量，覆盖到耳朵、脖子，避免脸和脖子两个色
    a += shift[0] * tone_m * strength
    b += shift[1] * tone_m * strength
    shine = np.maximum(0, L - (Lm + 38))
    L -= 0.55 * shine * smooth_m * k

    # 镜片蓝紫反光；蓝光现场里整张脸都偏蓝，所以和这张脸自己比
    glass = np.maximum(*(ellipse(L.shape, p, (0.2 * w, 0.14 * w), w / 30) for p in pts[:2]))
    glare = smoothstep(4, 14, min(float(bm), 0.0) - blur(b, w / 120)) * glass
    a, b = a * (1 - 0.7 * glare), b * (1 - 0.7 * glare)

    lab[y0:y1, x0:x1] = np.dstack([np.clip(L, 0, 255), a, b])


# ---------- Logo ----------

def read_logo(cfg):
    """读 Logo 并裁掉四周透明边，这样宽度和边距说的都是看得见的部分。"""
    path = Path(cfg["file"]).expanduser()
    if not path.is_file():
        raise UserError(f"找不到 Logo 文件：{path}")
    if path.suffix.lower() == ".svg":
        tool = shutil.which("rsvg-convert")
        if not tool:
            raise UserError("SVG Logo 需要 rsvg-convert（macOS：brew install librsvg），或者换成透明底 PNG")
        png = subprocess.run([tool, "-w", "2400", str(path)], check=True, capture_output=True).stdout
        logo = Image.open(io.BytesIO(png)).convert("RGBA")
    else:
        try:
            logo = Image.open(path).convert("RGBA")
        except OSError:
            raise UserError(f"Logo 打不开：{path}（要透明底 PNG 或 SVG）")
    px = np.asarray(logo)
    if px[..., 3].min() > 250 and not cfg.get("opaque"):
        raise UserError("Logo 没有透明底，会贴上一整块方形。换透明底的 PNG 或 SVG；"
                        "如果这块底就是官方样式，在 config.json 的 logo 里写 \"opaque\": true")
    ys, xs = np.where(px[..., 3] > 8)
    if not len(xs):
        raise UserError("Logo 是全透明的")
    return px[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def logo_box(W, H, logo, cfg):
    """Logo 的位置和大小，全部按图宽取同一比例：手机和公众号按宽度铺满，横竖版看起来才一样大。"""
    ratio = logo.shape[1] / logo.shape[0]
    width = cfg.get("width") or min(0.26, 0.09 * ratio)
    lw, m = round(W * width), round(W * cfg.get("margin", 0.04))
    lh = round(lw / ratio)
    if lw < 8 or lh < 2 or m + lh > H or m + lw > W:
        raise ValueError("照片太小或太扁，放不下 Logo")
    corner = cfg.get("corner", "top-right")
    return (W - m - lw if corner.endswith("right") else m), (H - m - lh if corner.startswith("bottom") else m), lw, lh


def resize_logo(logo, lw, lh):
    """预乘 alpha 再缩放，边缘不出白边。"""
    px = logo.astype(np.float32) / 255
    px = np.dstack([px[..., :3] * px[..., 3:], px[..., 3]])
    return cv2.resize(px, (lw, lh), interpolation=cv2.INTER_AREA if lw <= logo.shape[1] else cv2.INTER_CUBIC)


def place_logo(rgb, logo, cfg):
    H, W = rgb.shape[:2]
    x, y, lw, lh = logo_box(W, H, logo, cfg)
    pad = int(lh * 0.6) + 2
    x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(W, x + lw + pad), min(H, y + lh + pad)
    px = np.zeros((y1 - y0, x1 - x0, 4), np.float32)
    px[y - y0:y - y0 + lh, x - x0:x - x0 + lw] = np.clip(resize_logo(logo, lw, lh), 0, 1)
    alpha = px[..., 3]
    # 一层很淡的软阴影，让 Logo 在相近颜色的背景上也分得开
    soft = blur(alpha, lh * 0.10)
    d = round(lh * 0.03)
    if d:
        soft = np.vstack([np.zeros((d, soft.shape[1]), np.float32), soft[:-d]])
    soft *= cfg.get("shadow", 0.18)
    out = rgb.copy()
    bg = out[y0:y1, x0:x1].astype(np.float32)
    bg = bg * ((1 - soft) * (1 - alpha))[..., None] + px[..., :3] * 255
    out[y0:y1, x0:x1] = np.clip(bg + 0.5, 0, 255).astype(np.uint8)
    return out, (x, y, lw, lh)


# ---------- 设置 ----------

def read_work(work):
    for name in ("scan.json", "config.json"):
        if not (work / name).is_file():
            raise UserError(f"{work} 里没有 {name}，先运行 scan")
    scan = json.loads((work / "scan.json").read_text(encoding="utf-8"))
    try:
        cfg = json.loads((work / "config.json").read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise UserError(f"config.json 格式不对：{e}")
    src = Path(scan["source"])
    now = [(i, p.name) for i, p in list_photos(src)[0]] if src.is_dir() else None
    if now != [(p["id"], p["file"]) for p in scan["photos"]]:
        raise UserError("照片文件夹和上次 scan 时不一样了，编号可能对不上，请重新 scan")
    photos = {p["id"]: p for p in scan["photos"]}
    for pid, opt in cfg.get("photos", {}).items():
        if pid not in photos:
            raise UserError(f"config.json 里的编号 {pid} 不存在")
        extra = set(opt) - PHOTO_KEYS
        if extra & {"logo", "corner", "width", "margin"}:
            raise UserError(f"照片 {pid} 单独设了 Logo。Logo 全组只有一套规则，要改就改最上面的 logo")
        if extra:
            raise UserError(f"照片 {pid} 有不认识的设置：{'、'.join(sorted(extra))}")
        bad = [n for n in opt.get("skip_faces", []) if not 1 <= n <= len(photos[pid].get("faces", []))]
        if bad:
            raise UserError(f"照片 {pid} 没有 {bad} 号人脸")
    logo = cfg.get("logo") or {}
    if logo.get("file"):
        if logo.get("corner", "top-right") not in CORNERS:
            raise UserError(f"logo.corner 只能是 {'、'.join(sorted(CORNERS))}")
        for key, lo, hi in (("width", 0.03, 0.6), ("margin", 0.0, 0.2), ("shadow", 0.0, 1.0)):
            v = logo.get(key)
            if v is not None and not (isinstance(v, (int, float)) and lo <= v <= hi):
                raise UserError(f"logo.{key} 要在 {lo} 到 {hi} 之间（按图宽的比例）")
    return src, photos, cfg


# ---------- scan ----------

def scan_one(job):
    pid, path, work = job
    cv2.setNumThreads(2)
    row = {"id": pid, "file": path.name, "sha256": sha256(path)}
    try:
        rgb, _, software = load(path)
        h, w = rgb.shape[:2]
        faces = detect(rgb)
        row.update(width=w, height=h, faces=faces, edited=bool(EDITORS.search(software)))
        im = Image.fromarray(rgb)
        im.thumbnail((2000, 2000), Image.LANCZOS)
        if faces:
            mark_faces(im.copy(), faces, im.width / w).save(work / "faces" / f"{pid}.jpg", quality=88)
        im.thumbnail((500, 400), Image.LANCZOS)
        im.save(work / "thumbs" / f"{pid}.jpg", quality=88)
    except Exception as e:
        row["error"] = explain(e)
    return row


def mark_faces(im, faces, s):
    d = ImageDraw.Draw(im)
    for n, f in enumerate(faces, 1):
        x, y, w, h = (v * s for v in f[:4])
        d.rectangle([x, y, x + w, y + h], outline="#34c759", width=2)
        size = int(np.clip(w * 0.45, 15, 40))
        text = str(n)
        tw = d.textlength(text, font=ImageFont.load_default(size))
        d.rectangle([x, y - size - 4, x + tw + 6, y - 1], fill="#34c759")
        d.text((x + 3, y - size - 4), text, fill="white", font=ImageFont.load_default(size))
    return im


def sheets(items, out, stem, cols=4, rows=4, cell=(500, 400)):
    """items: [(标签, 图片路径)]。标签只用数字和字母，默认字体没有中文。"""
    made = []
    font = ImageFont.load_default(22)
    for i in range(0, len(items), cols * rows):
        part = items[i:i + cols * rows]
        sheet = Image.new("RGB", (cols * cell[0], math.ceil(len(part) / cols) * (cell[1] + 30)), "#1c1c1e")
        d = ImageDraw.Draw(sheet)
        for n, (label, path) in enumerate(part):
            x, y = (n % cols) * cell[0], (n // cols) * (cell[1] + 30)
            with Image.open(path) as im:
                im.draft("RGB", (cell[0] * 2, cell[1] * 2))
                im = im.convert("RGB")
            im.thumbnail((cell[0] - 8, cell[1] - 4), Image.LANCZOS)
            sheet.paste(im, (x + (cell[0] - im.width) // 2, y + 30 + (cell[1] - im.height) // 2))
            d.text((x + 8, y + 3), label, fill="#ffd60a", font=font)
        made.append(out / f"{stem}-{i // (cols * rows) + 1:02d}.jpg")
        sheet.save(made[-1], quality=88)
    return made


def cmd_scan(a):
    src, work = a.src.expanduser().resolve(), a.work.expanduser().resolve()
    if not src.is_dir():
        raise UserError(f"照片文件夹不存在：{src}")
    if inside(work, src):
        raise UserError("工作目录不能放在照片文件夹里")
    listed, raws = list_photos(src)
    if not listed:
        raise UserError(f"{src} 里没有照片" + (f"（有 {len(raws)} 个 RAW，请先转成 JPG）" if raws else ""))
    for d in ("faces", "thumbs"):
        shutil.rmtree(work / d, ignore_errors=True)
        (work / d).mkdir(parents=True)
    rows = run_pool(scan_one, [(i, p, work) for i, p in listed], a.j)
    (work / "scan.json").write_text(json.dumps({"source": str(src), "photos": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    cfg_path = work / "config.json"
    if not cfg_path.exists():
        cfg_path.write_text(json.dumps({
            "prefix": a.prefix or src.name,
            "logo": {"file": str(a.logo.expanduser().resolve()) if a.logo else None,
                     "corner": "top-right", "width": None, "margin": 0.04, "shadow": 0.18},
            "strength": 1.0, "tone": True, "lift": 0, "photos": {}}, ensure_ascii=False, indent=2), encoding="utf-8")
    for old in work.glob("contact-*.jpg"):
        old.unlink()
    ok = [r for r in rows if "error" not in r]
    made = sheets([(f"{r['id']}   faces {len(r['faces'])}" + ("   edited" if r["edited"] else ""), work / "thumbs" / f"{r['id']}.jpg") for r in ok], work, "contact")
    land = sum(r["width"] >= r["height"] for r in ok)
    print(f"照片 {len(rows)} 张：能处理 {len(ok)}（横 {land}，竖 {len(ok) - land}），打不开 {len(rows) - len(ok)}；"
          f"检出人脸 {sum(len(r['faces']) for r in ok)}")
    for r in rows:
        if "error" in r:
            print(f"  打不开 {r['id']} {r['file']}：{r['error']}")
    if raws:
        print(f"  另有 {len(raws)} 个 RAW 不处理，请先转成 JPG")
    sub = [p.name for p in src.iterdir() if p.is_dir() and not p.name.startswith(".")]
    if sub:
        print(f"  子文件夹不处理：{'、'.join(sub[:5])}")
    ed = [r["id"] for r in ok if r["edited"]]
    if ed:
        print(f"  后期软件导出，默认不再调色：{'、'.join(ed)}")
    print(f"联系表：{len(made)} 张，{work}/contact-*.jpg\n人脸编号图：{work}/faces/<编号>.jpg\n设置：{cfg_path}")
    return 0


# ---------- sample / run ----------

def process_one(job):
    pid, path, out, row, opt, cfg, logo, crops = job
    cv2.setNumThreads(2)
    res = {"编号": pid, "原图": path.name, "成片": out.name, "状态": "完成", "说明": "", "宽": "", "高": ""}
    try:
        src, exif, _ = load(path)
        h, w = src.shape[:2]
        faces = row["faces"]
        skip = set(opt.get("skip_faces", []))
        strength = float(opt.get("strength", cfg.get("strength", 1.0)))
        tone = bool(opt.get("tone", cfg.get("tone", True) and not row.get("edited")))
        real = [f for n, f in enumerate(faces, 1) if n not in skip]
        todo = real if strength > 0 else []
        g, shift, img = 1.0, (0.0, 0.0), src
        if tone or todo:
            lab = to_lab(src)
            if tone:
                g = expose(lab, real, float(opt.get("lift", cfg.get("lift", 0))))
                shift = cast(lab, todo)
            for f in sorted(todo, key=lambda f: f[2]):
                retouch(lab, f, strength, shift)
            img = to_rgb(lab)
        hit, box = [], ("", "", "", "")
        if logo is not None:
            img, box = place_logo(img, logo, cfg["logo"])
            hit = [n for n, f in enumerate(faces, 1) if f[0] < box[0] + box[2] and f[0] + f[2] > box[0]
                   and f[1] < box[1] + box[3] and f[1] + f[3] > box[1]]
        save_jpeg(img, out, exif)
        res.update({"宽": w, "高": h, "检出人脸": len(faces), "修了": sum(f[2] >= MIN_FACE for f in todo),
                    "太小只校色": sum(f[2] < MIN_FACE for f in todo), "排除": len(skip), "调色": "是" if tone else "否",
                    "提亮gamma": round(g, 3), "肤色校正": f"{shift[0]:+.1f}/{shift[1]:+.1f}",
                    "Logo左": box[0], "Logo上": box[1], "Logo宽": box[2], "Logo高": box[3],
                    "说明": f"Logo 压到 {'、'.join(map(str, hit))} 号人脸" if hit else ""})
        for n, f in enumerate(sorted([f for f in todo if f[2] >= 90], key=lambda f: -f[2])[:2]):
            x, y, fw, fh = f[:4]
            s = (slice(int(max(0, y - .45 * fh)), int(y + 1.5 * fh)), slice(int(max(0, x - .45 * fw)), int(x + 1.45 * fw)))
            tile = Image.new("RGB", (964, 524), "#1c1c1e")
            for k, i in enumerate((src, img)):
                tile.paste(ImageOps.fit(Image.fromarray(i[s]), (480, 520), Image.LANCZOS), (482 * k, 0))
            tile.save(crops / f"{pid}-{n}.jpg", quality=92)
    except Exception as e:
        out.with_name(out.name + ".part").unlink(missing_ok=True)
        res.update({"状态": "失败", "说明": explain(e)})
    return res


def run_pool(fn, jobs, j):
    """一张一个任务；某张出错，甚至把处理进程带崩，其余的也要出片。"""
    results = {}
    with ProcessPoolExecutor(max_workers=j) as ex:
        futs = {ex.submit(fn, job): n for n, job in enumerate(jobs)}
        for done, fut in enumerate(as_completed(futs), 1):
            try:
                results[futs[fut]] = fut.result()
            except Exception:
                pass
            if done % 20 == 0:
                print(f"  {done}/{len(jobs)}", flush=True)
    for n in range(len(jobs)):  # 进程崩溃会连累排在后面的照片，逐张单独重来
        if n not in results:
            try:
                with ProcessPoolExecutor(max_workers=1) as ex:
                    results[n] = ex.submit(fn, jobs[n]).result()
            except Exception as e:
                job = jobs[n]
                results[n] = ({"id": job[0], "file": job[1].name, "sha256": sha256(job[1]), "error": f"处理进程崩溃：{e}"}
                              if fn is scan_one else {"编号": job[0], "原图": job[1].name, "成片": "", "状态": "失败", "说明": f"处理进程崩溃：{e}"})
    return [results[n] for n in range(len(jobs))]


def execute(work, out, ids, src, photos, cfg, j):
    logo = None
    lc = cfg.get("logo") or {}
    if lc.get("file"):
        logo = read_logo(lc)
        need = max((logo_box(p["width"], p["height"] + p["width"], logo, lc)[2] for p in photos.values() if "width" in p), default=0)
        if need > logo.shape[1] * 1.15:
            print(f"注意：Logo 只有 {logo.shape[1]} 像素宽，最大的照片要用到 {need} 像素，会发虚；最好换矢量或更大的文件")
    opts = cfg.get("photos", {})
    crops = work / "crops"
    shutil.rmtree(crops, ignore_errors=True)
    crops.mkdir(parents=True)
    prefix = re.sub(r'[\\/:*?"<>|]+', "-", str(cfg.get("prefix") or src.name)).strip(" .-") or "photo"
    jobs, rows = [], []
    for pid in ids:
        p, opt = photos[pid], opts.get(pid, {})
        name = f"{prefix}-{pid}.jpg"
        if opt.get("exclude"):
            rows.append({"编号": pid, "原图": p["file"], "成片": "", "状态": "跳过", "说明": "设置里排除"})
        elif "error" in p:
            rows.append({"编号": pid, "原图": p["file"], "成片": "", "状态": "失败", "说明": p["error"]})
        else:
            jobs.append((pid, src / p["file"], out / name, p, opt, cfg, logo, crops))
    rows += run_pool(process_one, jobs, j)
    rows.sort(key=lambda r: ids.index(r["编号"]))
    return rows


def write_manifest(rows, path):
    cols = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    cols.sort(key=lambda k: k == "说明")
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        wr = csv.DictWriter(fh, cols, restval="")
        wr.writeheader()
        wr.writerows(rows)


def review(work, out, rows, name):
    d = work / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    done = [r for r in rows if r["状态"] == "完成"]
    made = sheets([(r["编号"], out / r["成片"]) for r in done], d, "overview")
    tiles = sorted((work / "crops").glob("*-0.jpg")) + sorted((work / "crops").glob("*-1.jpg"))
    made += sheets([(t.stem, t) for t in tiles[:36]], d, "before-after", cols=2, rows=3, cell=(964, 524))
    return made


def summary(rows):
    n = {s: [r for r in rows if r["状态"] == s] for s in ("完成", "失败", "跳过")}
    print(f"完成 {len(n['完成'])}，失败 {len(n['失败'])}，跳过 {len(n['跳过'])}；"
          f"修了 {sum(r.get('修了') or 0 for r in rows)} 张脸，排除 {sum(r.get('排除') or 0 for r in rows)} 张")
    for r in rows:
        if r["说明"]:
            print(f"  {r['编号']} {r['原图']}：{r['说明']}")
    return 3 if n["失败"] else 0


def pick_samples(work, photos, cfg):
    """横版人最多的一张、竖版脸最大的一张、Logo 那个角最不好认的一张。"""
    ok = {i: p for i, p in photos.items() if "error" not in p and not cfg.get("photos", {}).get(i, {}).get("exclude")}
    lc = cfg.get("logo") or {}
    hard = {}
    if lc.get("file"):
        logo = read_logo(lc)
        for i in ok:
            try:
                t = np.array(Image.open(work / "thumbs" / f"{i}.jpg").convert("RGB"))
                x, y, lw, lh = logo_box(t.shape[1], t.shape[0], logo, lc)
                px = np.clip(resize_logo(logo, lw, lh), 0, 1)
                m = px[..., 3] > 0.6
                fg = to_lab(np.clip(px[..., :3] / np.maximum(px[..., 3:], 1e-3) * 255, 0, 255).astype(np.uint8))
                bg = to_lab(t[y:y + lh, x:x + lw])
                hard[i] = float(np.percentile(np.linalg.norm((fg - bg)[m], axis=1), 20)) if m.any() else 999
            except (OSError, ValueError):
                pass
    land = sorted((i for i, p in ok.items() if p["width"] >= p["height"]), key=lambda i: -len(ok[i]["faces"]))
    port = sorted((i for i, p in ok.items() if p["width"] < p["height"]), key=lambda i: -max([f[2] for f in ok[i]["faces"]] or [0]))
    got = []
    for group in (land, port, sorted(hard, key=hard.get), land, port):
        left = [i for i in group if i not in got]
        if left and len(got) < 3:
            got.append(left[0])
    return sorted(got)


def wanted(only, photos):
    ids = [s.strip() for s in only.split(",") if s.strip()]
    bad = [i for i in ids if i not in photos]
    if bad:
        raise UserError(f"没有这些编号：{'、'.join(bad)}")
    return ids


def cmd_sample(a):
    work = a.work.expanduser().resolve()
    src, photos, cfg = read_work(work)
    ids = wanted(a.only, photos) if a.only else pick_samples(work, photos, cfg)
    if not ids:
        raise UserError("没有可以出小样的照片")
    out = work / "sample"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    rows = execute(work, out, ids, src, photos, cfg, a.j)
    made = review(work, out, rows, "sample-review")
    code = summary(rows)
    print(f"小样：{out}\n总览和前后对比：{', '.join(str(m) for m in made)}")
    return code


def cmd_run(a):
    work, out = a.work.expanduser().resolve(), a.out.expanduser().resolve()
    src, photos, cfg = read_work(work)
    if inside(out, src):
        raise UserError("成片目录不能放在照片文件夹里")
    if out.exists() and any(out.iterdir()):
        raise UserError(f"{out} 已经有东西了，换一个新的版本目录，不覆盖旧成片")
    out.mkdir(parents=True, exist_ok=True)
    rows = execute(work, out, list(photos), src, photos, cfg, a.j)
    write_manifest(rows, out / MANIFEST)
    made = review(work, out, rows, "review")
    code = summary(rows)
    print(f"成片：{out}\n总览和前后对比（{len(made)} 张）：{work}/review/")
    return code


# ---------- verify ----------

def measure_logo(rgb, logo, cfg):
    """从成片像素里把 Logo 找出来，不看清单。返回相对预期的 (左, 上, 宽) 偏差，单位是图宽的比例。"""
    H, W = rgb.shape[:2]
    s = min(1.0, 1600 / W)
    small = cv2.resize(rgb, (round(W * s), round(H * s)), interpolation=cv2.INTER_AREA) if s < 1 else rgb
    w = small.shape[1]
    x, y, lw, lh = (v * s for v in logo_box(W, H, logo, cfg))
    slack = max(6, round(w * 0.012))
    X0, Y0 = max(0, int(x) - slack), max(0, int(y) - slack)
    crop = small[Y0:min(small.shape[0], int(y + lh) + slack + 1), X0:min(w, int(x + lw) + slack + 1)].astype(np.float32)
    best = None
    step = max(1, round(w * 0.0006))
    for d in range(-6, 7):
        tw = round(lw) + d * step
        th = max(2, round(tw * logo.shape[0] / logo.shape[1]))
        px = np.clip(resize_logo(logo, tw, th), 0, 1)
        m = px[..., 3]
        solid = (m > 0.97).astype(np.float32)
        if solid.sum() < 30:
            return None
        if th > crop.shape[0] or tw > crop.shape[1]:
            continue
        res = cv2.matchTemplate(crop, px[..., :3] * 255, cv2.TM_SQDIFF, mask=np.dstack([solid] * 3))
        v, _, loc, _ = cv2.minMaxLoc(res)
        rms = math.sqrt(max(0.0, v) / (3 * solid.sum()))
        # 大小差一点时误差往往相近，略偏向预期大小；真偏了 0.1% 以上，误差会明显变大
        if best is None or rms + 0.4 * abs(d) < best[0]:
            best = (rms + 0.4 * abs(d), rms, loc[0] + X0, loc[1] + Y0, tw)
    if best is None:
        return None
    _, rms, bx, by, bw = best
    return (bx - x) / w, (by - y) / w, (bw - lw) / w, rms


def verify_one(job):
    pid, path, out, row, opt, cfg, logo = job
    cv2.setNumThreads(2)
    bad, dev = [], None
    try:
        if sha256(path) != row["sha256"]:
            bad.append("原图变了")
        im = Image.open(out)
        im.load()
        if im.size != (row["width"], row["height"]):
            bad.append(f"尺寸 {im.size[0]}×{im.size[1]}，应为 {row['width']}×{row['height']}")
        if 0x8825 in im.getexif():
            bad.append("还带着 GPS")
        rgb = np.array(im.convert("RGB"))
        if logo is not None:
            m = measure_logo(rgb, logo, cfg["logo"])
            if m:
                dev = [round(v * 100, 3) for v in m[:3]]
                if m[3] > 30:
                    bad.append("在成片里找不到 Logo")
                elif max(abs(v) for v in dev) > 0.1:
                    bad.append(f"Logo 偏了：左 {dev[0]:+.2f}% 上 {dev[1]:+.2f}% 宽 {dev[2]:+.2f}%")
        skip = set(opt.get("skip_faces", []))
        faces = [f for n, f in enumerate(row["faces"], 1) if n not in skip]
        if len(faces) > 1:
            a, b = to_lab(load(path)[0]), to_lab(rgb)
            before, after = [skin_median(a, f)[0] for f in faces], [skin_median(b, f)[0] for f in faces]
            flips = sum(1 for i in range(len(faces)) for j in range(len(faces))
                        if before[i] - before[j] > 4 and after[i] - after[j] < 0)
            if flips:
                bad.append(f"{flips} 对人的肤色深浅顺序反了")
    except Exception as e:
        bad.append(explain(e))
    return {"id": pid, "bad": bad, "dev": dev}


def cmd_verify(a):
    work, out = a.work.expanduser().resolve(), a.out.expanduser().resolve()
    src, photos, cfg = read_work(work)
    if not (out / MANIFEST).is_file():
        raise UserError(f"{out} 里没有 {MANIFEST}，不是 run 出来的成片目录")
    with open(out / MANIFEST, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    lc = cfg.get("logo") or {}
    logo = read_logo(lc) if lc.get("file") else None
    done = [r for r in rows if r["状态"] == "完成"]
    jobs = [(r["编号"], src / r["原图"], out / r["成片"], photos[r["编号"]], cfg.get("photos", {}).get(r["编号"], {}), cfg, logo)
            for r in done]
    res = run_verify(jobs, a.j)
    fails = [x for x in res if x["bad"]]
    missing = [i for i in photos if i not in {r["编号"] for r in rows}]
    extra = {p.name for p in out.glob("*.jpg")} - {r["成片"] for r in done}
    for i in (r for r in rows if r["状态"] != "完成"):
        if sha256(src / i["原图"]) != photos[i["编号"]]["sha256"]:
            fails.append({"id": i["编号"], "bad": ["原图变了"]})
    devs = [x["dev"] for x in res if x["dev"]]
    print(f"照片 {len(photos)}：成片 {len(done)}，失败 {sum(r['状态'] == '失败' for r in rows)}，跳过 {sum(r['状态'] == '跳过' for r in rows)}")
    if logo is None:
        print("Logo：没有加")
    elif devs:
        mx = [max(abs(d[k]) for d in devs) for k in range(3)]
        print(f"Logo 实测 {len(devs)}/{len(done)} 张，最大偏差占图宽：左 {mx[0]:.3f}%，上 {mx[1]:.3f}%，宽 {mx[2]:.3f}%（允许 0.1%）")
    if logo is not None and len(devs) < len(done):
        print(f"  {len(done) - len(devs)} 张量不出来（半透明 Logo 没有实心像素），请看总览图")
    for x in fails:
        print(f"  不合格 {x['id']}：{'；'.join(x['bad'])}")
    if missing:
        print(f"  清单里缺：{'、'.join(missing)}")
    if extra:
        print(f"  多出来的文件：{'、'.join(sorted(extra))}")
    for r in done:
        if r.get("说明"):
            print(f"  请看一眼 {r['编号']}：{r['说明']}")
    ok = not (fails or missing or extra)
    print("通过" if ok else "没通过")
    return 0 if ok else 1


def run_verify(jobs, j):
    with ProcessPoolExecutor(max_workers=j) as ex:
        return list(ex.map(verify_one, jobs))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("scan", help="看全部照片：联系表、人脸编号图、设置文件")
    p.add_argument("src", type=Path)
    p.add_argument("--logo", type=Path, help="Logo 文件，写进 config.json")
    p.add_argument("--prefix", help="成片文件名前缀，默认用照片文件夹名")
    p.set_defaults(fn=cmd_scan)
    p = sp.add_parser("sample", help="出三张小样")
    p.add_argument("--only", help="指定编号，逗号分隔")
    p.set_defaults(fn=cmd_sample)
    p = sp.add_parser("run", help="处理全组")
    p.add_argument("--out", type=Path, required=True, help="新的版本目录")
    p.set_defaults(fn=cmd_run)
    p = sp.add_parser("verify", help="从成片像素上验收")
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(fn=cmd_verify)
    for p in sp.choices.values():
        p.add_argument("--work", type=Path, required=True, help="工作目录，放联系表和设置，不要放在照片文件夹里")
        p.add_argument("-j", type=int, default=min(4, os.cpu_count() or 1), help="同时处理几张，内存不够就调小")
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except UserError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
