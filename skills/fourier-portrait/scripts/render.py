"""Render the Fourier epicycle portrait as a cinematic vertical video (skia raster -> ffmpeg pipe).

Shots: photo intro with a scan into glowing line art, staged passes N = 1 ... with counter roll and
pulse, an optional slow-motion zoom that follows the pen, an impact reveal with a photo / line-art
split and the series formula, and an optional call-to-action card. Text overlays (title, HUD,
captions, logo) stay in screen space; everything else goes through one camera.
"""
from __future__ import annotations

import hashlib
import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib
import numpy as np
import skia
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

import fourier
from timeline import Timeline, ramp

matplotlib.rcParams["mathtext.fontset"] = "cm"
CM_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"

BG_EDGE, BG_MID = (5, 6, 9), (21, 23, 31)
CYAN = (96, 226, 255)
AMBER = (255, 198, 96)
EMBER = (255, 108, 58)
HOT = (255, 238, 210)
CREAM = (245, 239, 229)
GUIDE = (150, 160, 178)
MUTED = (150, 156, 170)


def c4(rgb, a=1.0):
    return skia.Color4f(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, max(0.0, min(1.0, a)))


def hexrgb(c):
    return "#%02x%02x%02x" % c


def stroke(width, rgb, a, blur=0.0, cap=True):
    p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=width, Color4f=c4(rgb, a))
    if cap:
        p.setStrokeCap(skia.Paint.kRound_Cap)
        p.setStrokeJoin(skia.Paint.kRound_Join)
    if blur > 0:
        p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return p


def fill(rgb, a, blur=0.0):
    p = skia.Paint(AntiAlias=True, Color4f=c4(rgb, a))
    if blur > 0:
        p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return p


def hash01(*keys):
    h = hashlib.blake2b(repr(keys).encode(), digest_size=8).digest()
    return int.from_bytes(h, "little") / 2 ** 64


def math_image(parts, px, gap=0.0):
    """Mathtext (Computer Modern) rendered to a cropped skia image; parts = [(tex, rgb), ...]."""
    dpi = 100
    fig = Figure(figsize=(24, 4), dpi=dpi)
    fig.patch.set_alpha(0)
    canvas = FigureCanvasAgg(fig)
    renderer = canvas.get_renderer()
    x = 20.0
    for tex, rgb in parts:
        t = fig.text(x / (24 * dpi), 0.45, tex, color=hexrgb(rgb), fontsize=px * 72 / dpi, va="baseline")
        x = t.get_window_extent(renderer=renderer).x1 + gap * px
    canvas.draw()
    rgba = np.asarray(canvas.buffer_rgba()).copy()
    ys, xs = np.nonzero(rgba[..., 3])
    rgba = np.ascontiguousarray(rgba[max(0, ys.min() - 4): ys.max() + 5, max(0, xs.min() - 4): xs.max() + 5])
    return skia.Image.fromarray(rgba, colorType=skia.kRGBA_8888_ColorType)


def wrap_caption(text, limit=15):
    """One or two caption rows, split at punctuation near the middle; no trailing full stop."""
    text = text.strip().rstrip("。.")
    if len(text) <= limit:
        return [text]
    mid = len(text) / 2
    cut = None
    for marks in ("，、：；？！", " "):  # prefer punctuation; fall back to spaces, then the middle
        cuts = [i + 1 for i, ch in enumerate(text[:-1]) if ch in marks and abs(i + 1 - mid) <= limit / 2]
        if cuts:
            cut = min(cuts, key=lambda i: abs(i - mid))
            break
    cut = cut or int(mid)
    return [text[:cut].strip().rstrip("，、"), text[cut:].strip()]


@dataclass
class CTA:
    name: str
    name_en: str = ""
    line: str = ""
    badge: str = ""
    url: str = ""
    qr: str = ""


@dataclass
class Style:
    width: int = 1080
    height: int = 1920
    fps: int = 30
    safe_top: int = 160
    safe_bottom: int = 260
    safe_side: int = 46
    title: str = ""
    logo: Path | None = None
    title_font: str = "Songti SC"
    ui_font: str = "PingFang SC"
    cta: CTA | None = None
    captions: list = field(default_factory=list)  # [(start, end, text)]


class Scene:
    def __init__(self, z, sp, ink, cutout, style: Style, tl: Timeline):
        self.z, self.sp, self.st, self.tl = z, sp, style, tl
        self.m = len(z)
        self.tgrid = 2 * np.pi * np.arange(self.m) / self.m
        self.errors = [fourier.relative_error(z, fourier.reconstruct(sp, n, self.tgrid)) for n in tl.stages]
        self.decay = fourier.decay_exponent(sp)
        self._recon = {}
        self.hud_n = style.height - style.safe_bottom - 290     # baseline of "N = ..."
        self.hud_err = self.hud_n + 66
        self.cap_y = self.hud_err + 82                           # first caption baseline
        self.logo_h = 46
        self.logo_top = style.height - style.safe_bottom - 16 - self.logo_h
        self._layout(ink.shape)
        self._assets(ink, cutout)

    # ---------- geometry ----------
    def chains(self):
        if self.sp.mode == "xy":
            return [(self.sp.terms[0], 1.0, CYAN), (self.sp.terms[1], 1j, AMBER)]
        return [(self.sp.terms[0], 1.0, CYAN)]

    @staticmethod
    def joints(terms, rot, n, t):
        v = terms.amp[:n] * np.exp(1j * (terms.freq[:n] * t + terms.phase[:n]))
        return np.concatenate([[0], np.cumsum(v * rot)])

    def _layout(self, ink_shape):
        st, tl = self.st, self.tl
        d = self.z - self.sp.center
        h, w = ink_shape
        # world = data - center; the ink image spans this box (pixel centres at integer data coords)
        self.ink_offset = complex(-0.5, -0.5) - self.sp.center
        self.box = (self.ink_offset.real, self.ink_offset.real + w, self.ink_offset.imag, self.ink_offset.imag + h)
        n = tl.stages[-1]
        ts = np.linspace(0, 2 * np.pi, 360, endpoint=False)
        boxes = []
        for terms, rot, _ in self.chains():
            pts = np.concatenate([self.joints(terms, rot, n, t) for t in ts])
            r1 = terms.amp[0]
            boxes.append((min(pts.real.min(), -r1), max(pts.real.max(), r1), min(pts.imag.min(), -r1), max(pts.imag.max(), r1)))
        top, bottom = st.safe_top + 135, self.hud_n - 110
        left, right = st.safe_side, st.width - st.safe_side
        dbox = (d.real.min(), d.real.max(), d.imag.min(), d.imag.max())
        gap = 28
        if self.sp.mode == "xy":
            bx, by = boxes
            span_w = max(dbox[1], bx[1]) - (dbox[0] - by[1] + by[0])
            span_h = max(dbox[3], by[3]) - (dbox[2] - bx[3] + bx[2])
            s = min((right - left - gap) / span_w, (bottom - top - gap) / span_h)
            ox = left + (right - left - gap - s * span_w) / 2 + gap + s * (by[1] - by[0]) - s * dbox[0]
            oy = top + (bottom - top - gap - s * span_h) / 2 + gap + s * (bx[3] - bx[2]) - s * dbox[2]
            self.centers = [complex(ox, oy + s * dbox[2] - gap - s * bx[3]), complex(ox + s * dbox[0] - gap - s * by[1], oy)]
        else:
            (b,) = boxes
            box = (min(dbox[0], b[0] * 0.85), max(dbox[1], b[1] * 0.85), min(dbox[2], b[2] * 0.85), max(dbox[3], b[3] * 0.85))
            s = min((right - left) / (box[1] - box[0]), (bottom - top) / (box[3] - box[2]))
            ox = (left + right) / 2 - s * (box[0] + box[1]) / 2
            oy = (top + bottom) / 2 - s * (box[2] + box[3]) / 2
            self.centers = None  # the chain starts at the drawing origin
        self.draw_pose = (complex(ox, oy), s)
        bw, bh = self.box[1] - self.box[0], self.box[3] - self.box[2]
        s2 = min((st.width - 2 * 70) / bw, (bottom - top - 140) / bh)  # leave room for the formula
        self.hero_pose = (complex(st.width / 2 - s2 * (self.box[0] + self.box[1]) / 2, top + 10 - s2 * self.box[2]), s2)
        self.hero_bottom = top + 10 + s2 * bh
        s3 = min(500 / bw, 480 / bh)
        self.cta_pose = (complex(st.width / 2 - s3 * (self.box[0] + self.box[1]) / 2, st.safe_top + 70 - s3 * self.box[2]), s3)
        self.cta_bottom = st.safe_top + 70 + s3 * bh

    def recon(self, n):
        if n not in self._recon:
            zn = fourier.reconstruct(self.sp, n, self.tgrid) - self.sp.center
            self._recon[n] = [skia.Point(float(p.real), float(p.imag)) for p in zn]
        return self._recon[n]

    def pen_world(self, sec):
        tl = self.tl
        k = min(max(tl.stage_at(sec), 0), len(tl.stages) - 1)
        p = tl.progress(k, sec) if tl.stage_at(sec) >= 0 else 0.0
        return fourier.reconstruct(self.sp, tl.stages[k], np.array([2 * np.pi * p]))[0] - self.sp.center

    def base_pose(self, sec):
        tl = self.tl
        lerp = lambda a, b, u: (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
        if sec < tl.draw_end:
            return lerp(self.hero_pose, self.draw_pose, ramp(sec, 2.7, 3.7))
        r = sec - tl.draw_end
        pose = lerp(self.draw_pose, self.hero_pose, ramp(r, 1.0, 2.2))
        if tl.cta and sec >= tl.cta_start:
            pose = lerp(self.hero_pose, self.cta_pose, ramp(sec - tl.cta_start, 0.0, 0.9))
        return pose

    def camera(self, sec):
        """(origin, scale) after the push-in and the zoom shot."""
        tl = self.tl
        o, s = self.base_pose(sec)
        push = 1 + 0.035 * ramp(sec, tl.intro, tl.draw_end) * (1 - ramp(sec, tl.draw_end, tl.draw_end + 1.2))
        env = tl.zoom_env(sec) if self.sp.mode == "complex" else 0.0
        focus = o
        target = o
        if env > 0:
            samples = [o + s * self.pen_world(sec - j / 30) for j in range(12)]
            pen = sum(samples) / len(samples)
            focus = o + (pen - o) * env
            target = o + (complex(self.st.width / 2, self.st.safe_top + 520) - o) * env
        k = push * (1 + (tl.zoom - 1) * env)
        return target + k * (o - focus), k * s

    # ---------- assets ----------
    def _assets(self, ink, cutout):
        st = self.st
        W, H = st.width, st.height
        yy, xx = np.mgrid[0:H, 0:W]
        cx, cy = W / 2, self.draw_pose[0].imag
        r = np.sqrt(((xx - cx) / W) ** 2 + ((yy - cy) / H) ** 2 * 0.6)
        t = np.clip(r / 0.75, 0, 1)[..., None] ** 1.4
        bg = (np.array(BG_MID) * (1 - t) + np.array(BG_EDGE) * t).astype(np.uint8)
        self.bg = skia.Image.fromarray(np.ascontiguousarray(np.dstack([bg, np.full((H, W), 255, np.uint8)])),
                                       colorType=skia.kRGBA_8888_ColorType)

        def tint(rgb):
            a = np.zeros((*ink.shape, 4), np.uint8)
            a[..., :3] = rgb
            a[..., 3] = ink
            return skia.Image.fromarray(a, colorType=skia.kRGBA_8888_ColorType)
        self.ink_cream, self.ink_guide = tint(CREAM), tint(GUIDE)
        self.photo = skia.Image.fromarray(np.ascontiguousarray(cutout[..., [2, 1, 0, 3]]), colorType=skia.kRGBA_8888_ColorType)

        self.cmr = skia.Typeface.MakeFromFile(str(CM_DIR / "cmr10.ttf"))
        self.cmmi = skia.Typeface.MakeFromFile(str(CM_DIR / "cmmi10.ttf"))
        self.cmtt = skia.Typeface.MakeFromFile(str(CM_DIR / "cmtt10.ttf"))
        bold = skia.FontStyle(700, skia.FontStyle.kNormal_Width, skia.FontStyle.kUpright_Slant)
        semibold = skia.FontStyle(600, skia.FontStyle.kNormal_Width, skia.FontStyle.kUpright_Slant)
        self.title_tf = skia.Typeface(st.title_font, bold)
        self.ui_tf = skia.Typeface(st.ui_font, semibold)
        self.ui_regular = skia.Typeface(st.ui_font, skia.FontStyle.Normal())
        self.logo = skia.Image.open(str(st.logo)) if st.logo else None
        dark = [c4(BG_EDGE, 0.82), c4(BG_EDGE, 0.0)]
        self.scrim_top = skia.Paint(Shader=skia.GradientShader.MakeLinear(
            [skia.Point(0, st.safe_top + 40), skia.Point(0, st.safe_top + 190)], [c.toColor() for c in dark]))
        self.scrim_bottom = skia.Paint(Shader=skia.GradientShader.MakeLinear(
            [skia.Point(0, self.hud_n - 40), skia.Point(0, self.hud_n - 120)], [c.toColor() for c in dark]))
        if self.sp.mode == "xy":
            self.formulas = [
                math_image([(r"$x(t)$", CYAN), (r"$=\,{\sum}_k\,a_k\,\cos kt+b_k\,\sin kt$", CREAM)], 50, gap=0.25),
                math_image([(r"$y(t)$", AMBER), (r"$=\,{\sum}_k\,c_k\,\cos kt+d_k\,\sin kt$", CREAM)], 50, gap=0.25),
                math_image([(rf"$r_k\sim k^{{-{self.decay:.2f}}}$", MUTED)], 44)]
        else:
            self.formulas = [math_image([(r"$z(t)$", CYAN), (r"$=\,{\sum}_k\,c_k\,e^{ikt}$", CREAM)], 64, gap=0.25),
                             math_image([(rf"$|c_k|\sim k^{{-{self.decay:.2f}}}$", MUTED)], 46)]
        self.qr = None
        if st.cta and st.cta.qr:
            import segno
            self.qr = [list(row) for row in segno.make(st.cta.qr, error="m").matrix]

    # ---------- frame ----------
    def draw(self, canvas, sec):
        st, tl = self.st, self.tl
        canvas.drawImage(self.bg, 0, 0)
        o, s = self.camera(sec)
        stage = tl.stage_at(sec)
        drawing = 0 <= stage < len(tl.stages)
        r = sec - tl.draw_end
        last = len(tl.stages) - 1

        def world(paint_fn):
            canvas.save()
            canvas.translate(o.real, o.imag)
            canvas.scale(s, s)
            paint_fn()
            canvas.restore()

        def image(img, alpha, blur=0.0, clip=None):
            if alpha <= 0:
                return
            paint = skia.Paint(Alpha=int(255 * min(1, alpha)))
            if blur:
                paint.setImageFilter(skia.ImageFilters.Blur(blur / s, blur / s))
                paint.setBlendMode(skia.BlendMode.kPlus)

            def go():
                if clip:
                    canvas.clipRect(skia.Rect.MakeLTRB(*clip))
                canvas.drawImage(img, self.ink_offset.real, self.ink_offset.imag,
                                 skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear), paint)
            world(go)

        bx0, bx1, by0, by1 = self.box
        # --- intro: photo, scan into line art, line art dims into the tracing guide
        if sec < tl.intro + 0.5:
            scan = by0 + (by1 - by0) * ramp(sec, 0.8, 2.6)
            photo_a = ramp(sec, 0.0, 0.6)
            image(self.photo, photo_a, clip=(bx0, scan, bx1, by1))
            art_a = 1 - ramp(sec, 2.7, 3.6)
            if art_a > 0 and sec > 0.8:
                image(self.ink_cream, art_a * 0.55, blur=6, clip=(bx0, by0, bx1, scan))
                image(self.ink_cream, art_a, clip=(bx0, by0, bx1, scan))
            if 0.8 < sec < 2.7:
                y = o.imag + s * scan
                x0, x1 = o.real + s * bx0, o.real + s * bx1
                a = ramp(sec, 0.8, 1.0) * (1 - ramp(sec, 2.5, 2.7))
                canvas.drawLine(x0, y, x1, y, stroke(10, CYAN, 0.45 * a, blur=9))
                canvas.drawLine(x0, y, x1, y, stroke(2.2, (220, 250, 255), a))
        guide_a = 0.11 * ramp(sec, 2.7, 3.6) * (1 - ramp(r, 0.0, 0.6))
        image(self.ink_guide, guide_a)

        # --- trails
        if drawing or (0 <= r < 1.4):
            k = stage if drawing else last
            prog = tl.progress(k, sec) if drawing else 1.0
            pts = self.recon(tl.stages[k])
            if drawing and k > 0:
                fade = 1 - ramp(sec - tl.stage_start[k], 0.0, 0.6)
                if fade > 0:
                    self._trail(world, self.recon(tl.stages[k - 1]), self.m, s, 0.4 * fade, glow=False)
            a = 1 - ramp(r, 0.6, 1.3) if r >= 0 else 1.0
            self._trail(world, pts, max(2, int(prog * self.m) + 1), s, a, glow=True)

        # --- reveal: line art bloom, then the photo / line-art split
        if r >= 0:
            art = ramp(r, 0.55, 0.9)
            wipe = ramp(r, 2.2, 3.2)
            xd = bx0 + ((bx0 + bx1) / 2 - bx0) * wipe  # photo left of the divider, line art right
            bloom = 0.25 + 0.9 * math.exp(-max(0.0, r - 0.6) / 0.8)
            if art > 0:
                image(self.photo, art * wipe, clip=(bx0, by0, xd, by1))
                image(self.ink_cream, art * bloom * 0.6, blur=8, clip=(xd, by0, bx1, by1))
                image(self.ink_cream, art, clip=(xd, by0, bx1, by1))
            if wipe > 0:
                x = o.real + s * xd
                y0, y1 = o.imag + s * by0, o.imag + s * by1
                a = min(1.0, wipe * 4) * (1 - ramp(r, 3.4, 4.2) * 0.6)
                canvas.drawLine(x, y0, x, y1, stroke(10, CYAN, 0.4 * a, blur=8))
                canvas.drawLine(x, y0, x, y1, stroke(2, (220, 250, 255), a))

        # --- chains, pen, sparks
        chain_a = ramp(sec, 3.0, 3.8) * (1 - ramp(r, 0.0, 0.5))
        if chain_a > 0:
            k = stage if drawing else (last if r >= 0 else 0)
            prog = tl.progress(k, sec) if drawing else (1.0 if r >= 0 else 0.0)
            shrink = (1 - 0.7 * ramp(r, 0.0, 0.5)) * (0.4 + 0.6 * ramp(sec, 3.0, 3.6))
            self._chains(canvas, tl.stages[k], 2 * np.pi * prog, o, s, chain_a, shrink, sec, drawing)

        # --- impact flash
        if r >= 0.6:
            flash = 0.22 * math.exp(-(r - 0.6) / 0.14)
            if flash > 0.003:
                canvas.drawRect(skia.Rect.MakeWH(st.width, st.height), fill((255, 248, 236), flash))

        # --- scrims keep the title, HUD and captions readable while trails and the zoom pass under them
        scrim = ramp(sec, tl.intro - 0.6, tl.intro) * (1 - ramp(r, 0.0, 1.0))
        if scrim > 0:
            for paint, rect in ((self.scrim_top, skia.Rect.MakeLTRB(0, 0, st.width, st.safe_top + 190)),
                                (self.scrim_bottom, skia.Rect.MakeLTRB(0, self.hud_n - 120, st.width, st.height))):
                paint.setAlphaf(scrim)
                canvas.drawRect(rect, paint)

        # --- formula under the hero portrait
        if r >= 0:
            a = ramp(r, 2.6, 3.4) * (1 - (ramp(sec - tl.cta_start, 0.0, 0.4) if tl.cta else 0.0))
            y = self.hero_bottom + 40
            for i, img in enumerate(self.formulas):
                self._blit(canvas, img, st.width / 2, y, a * ramp(r, 2.6 + 0.3 * i, 3.4 + 0.3 * i))
                y += img.height() + 22

        # --- screen-space overlays
        hud_a = ramp(sec, 3.0, 3.8) * (1 - ramp(r, 0.0, 0.6))
        if hud_a > 0:
            self._hud(canvas, sec, hud_a)
        if tl.cta and sec >= tl.cta_start:
            self._cta(canvas, sec - tl.cta_start)
        if st.title:
            a = ramp(sec, 0.2, 0.9) * (1 - (ramp(sec - tl.cta_start, 0.0, 0.5) if tl.cta else 0.0))
            font = skia.Font(self.title_tf, 60)
            w = font.measureText(st.title)
            canvas.drawString(st.title, (st.width - w) / 2, st.safe_top + 84, font, fill(CREAM, a))
        self._captions(canvas, sec)
        if self.logo:
            lw = self.logo_h * self.logo.width() / self.logo.height()
            canvas.drawImageRect(self.logo, skia.Rect.MakeXYWH((st.width - lw) / 2, self.logo_top, lw, self.logo_h),
                                 skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear),
                                 skia.Paint(Alpha=int(255 * 0.85 * ramp(sec, 0.2, 0.9))))

    def _trail(self, world, pts, n, s, alpha, glow):
        path = skia.Path()
        path.addPoly(pts[:n], False)

        def go():
            if glow:
                canvas_ = self._canvas
                canvas_.drawPath(path, stroke(11 / s, EMBER, 0.26 * alpha, blur=7 / s))
                canvas_.drawPath(path, stroke(4.5 / s, EMBER, 0.55 * alpha, blur=1.8 / s))
                canvas_.drawPath(path, stroke(1.9 / s, HOT, alpha))
            else:
                self._canvas.drawPath(path, stroke(2.0 / s, EMBER, alpha))
        world(go)

    def _chains(self, canvas, n, t, o, s, alpha, shrink, sec, drawing):
        tl = self.tl
        pen = o + s * (fourier.reconstruct(self.sp, n, np.array([t]))[0] - self.sp.center)
        for idx, (terms, rot, rgb) in enumerate(self.chains()):
            if self.sp.mode == "xy":
                # chain centres were laid out for the drawing pose; follow the camera with them
                c0 = self.centers[idx]
                center = o + (c0 - self.draw_pose[0]) * (s / self.draw_pose[1])
            else:
                center = o
            j = center + s * shrink * self.joints(terms, rot, n, t)
            radii = s * shrink * terms.amp[:n]
            big, small = skia.Path(), skia.Path()
            for i in range(n):
                if radii[i] < 0.6:
                    break
                (big if i < 3 else small).addCircle(float(j[i].real), float(j[i].imag), float(radii[i]))
            canvas.drawPath(big, stroke(6, rgb, 0.18 * alpha, blur=5, cap=False))
            canvas.drawPath(big, stroke(1.8, rgb, 0.7 * alpha, cap=False))
            canvas.drawPath(small, stroke(1.2, rgb, 0.4 * alpha, cap=False))
            arms = skia.Path()
            arms.addPoly([skia.Point(float(p.real), float(p.imag)) for p in j], False)
            canvas.drawPath(arms, stroke(1.4, rgb, 0.85 * alpha))
            tip = j[-1]
            if self.sp.mode == "xy":
                line = skia.Path()
                line.moveTo(float(tip.real), float(tip.imag))
                line.lineTo(float(pen.real), float(pen.imag))
                p = stroke(1.5, MUTED, 0.55 * alpha, cap=False)
                p.setPathEffect(skia.DashPathEffect.Make([10.0, 8.0], 0.0))
                canvas.drawPath(line, p)
                canvas.drawCircle(float(tip.real), float(tip.imag), 4.5, fill(rgb, alpha))
        # stage pulse ring
        k = tl.stage_at(sec)
        if drawing and k > 0:
            u = (sec - tl.stage_start[k]) / 0.6
            if u < 1:
                canvas.drawCircle(float(pen.real), float(pen.imag), 12 + 150 * u, stroke(3, CYAN, 0.55 * (1 - u) ** 1.5 * alpha, blur=2))
        if drawing:
            self._sparks(canvas, sec, o, s, alpha)
        canvas.drawCircle(float(pen.real), float(pen.imag), 16, fill(EMBER, 0.55 * alpha, blur=10))
        canvas.drawCircle(float(pen.real), float(pen.imag), 4.6, fill((255, 250, 242), alpha))

    def _sparks(self, canvas, sec, o, s, alpha):
        tl = self.tl
        life, rate = 0.55, 48
        start = tl.stage_start[0]
        j0 = int(sec * rate)
        for j in range(j0, j0 - int(life * rate), -1):
            e = j / rate
            if e < start:
                break
            age = sec - e
            if age < 0 or age > life:
                continue
            u = age / life
            ang = 2 * math.pi * hash01("a", j)
            spd = 70 + 190 * hash01("v", j)
            p = o + s * self.pen_world(e) + complex(math.cos(ang), math.sin(ang)) * spd * age + complex(0, 40 * age * age)
            col = HOT if hash01("c", j) > 0.5 else AMBER
            canvas.drawCircle(float(p.real), float(p.imag), 0.6 + 1.8 * (1 - u), fill(col, alpha * 0.85 * (1 - u) ** 2))

    def _hud(self, canvas, sec, a):
        st, tl = self.st, self.tl
        k = tl.stage_at(sec)
        k = min(max(k, 0), len(tl.stages) - 1)
        n, err = tl.stages[k], self.errors[k]
        if k > 0:
            u = ramp(sec, tl.stage_start[k], tl.stage_start[k] + 0.45)
            n = int(round(math.exp(math.log(tl.stages[k - 1]) + (math.log(n) - math.log(tl.stages[k - 1])) * u)))
            err = math.exp(math.log(self.errors[k - 1]) + (math.log(err) - math.log(self.errors[k - 1])) * u)
        f_n, f_eq, f_num = skia.Font(self.cmmi, 86), skia.Font(self.cmr, 86), skia.Font(self.cmr, 86)
        f_err = skia.Font(self.cmr, 50)
        num = str(n)
        widths = [f_n.measureText("N"), f_eq.measureText(" = "), f_num.measureText(num)]
        x = (st.width - sum(widths)) / 2
        y = self.hud_n
        canvas.drawString("N", x, y, f_n, fill(CREAM, a))
        canvas.drawString(" = ", x + widths[0], y, f_eq, fill(CREAM, a))
        nx = x + widths[0] + widths[1]
        pop = 1 - ramp(sec, tl.stage_start[k], tl.stage_start[k] + 0.6) if k > 0 else 0.0
        canvas.drawString(num, nx, y, f_num, fill(EMBER, a * 0.6 * pop, blur=10))
        canvas.drawString(num, nx, y, f_num, fill(EMBER, a))
        text = f"error = {err * 100:.2f}%"
        w = f_err.measureText(text)
        canvas.drawString(text, (st.width - w) / 2, self.hud_err, f_err, fill(MUTED, a))

    def _captions(self, canvas, sec):
        st = self.st
        font = skia.Font(self.ui_tf, 50)
        for start, end, text in st.captions:
            if not (start - 0.15 <= sec <= end + 0.25):
                continue
            a = ramp(sec, start - 0.15, start + 0.05) * (1 - ramp(sec, end + 0.05, end + 0.25))
            rows = wrap_caption(text)
            y = self.cap_y + (0 if len(rows) == 2 else 30)
            for row in rows:
                w = font.measureText(row)
                x = (st.width - w) / 2
                canvas.drawString(row, x, y + 3, font, fill((0, 0, 0), 0.75 * a, blur=6))
                canvas.drawString(row, x, y, font, fill((255, 255, 255), a))
                y += 64

    def _cta(self, canvas, c):
        st = self.st
        cta = st.cta
        cx = st.width / 2
        y0 = self.cta_bottom + 40

        def item(i):
            u = ramp(c, 0.9 + 0.28 * i, 1.35 + 0.28 * i)  # after the portrait settles
            return u, (1 - u) * 28

        u, dy = item(0)
        if u > 0:
            f = skia.Font(self.title_tf, 96)
            w = f.measureText(cta.name)
            canvas.drawString(cta.name, cx - w / 2, y0 + 90 + dy, f, fill(CREAM, u))
            if cta.name_en:
                f2 = skia.Font(self.cmr, 42)
                w2 = f2.measureText(cta.name_en)
                canvas.drawString(cta.name_en, cx - w2 / 2, y0 + 148 + dy, f2, fill(MUTED, u))
        u, dy = item(1)
        if u > 0 and cta.line:
            f = skia.Font(self.ui_regular, 42)
            w = f.measureText(cta.line)
            canvas.drawString(cta.line, cx - w / 2, y0 + 222 + dy, f, fill(CREAM, 0.92 * u))
        u, dy = item(2)
        if u > 0 and cta.badge:
            f = skia.Font(self.ui_tf, 34)
            w = f.measureText(cta.badge)
            rect = skia.Rect.MakeXYWH(cx - w / 2 - 26, y0 + 252 + dy, w + 52, 58)
            canvas.drawRoundRect(rect, 29, 29, fill(AMBER, 0.12 * u))
            canvas.drawRoundRect(rect, 29, 29, stroke(2, AMBER, 0.9 * u, cap=False))
            canvas.drawString(cta.badge, cx - w / 2, y0 + 293 + dy, f, fill(AMBER, u))
        u, dy = item(3)
        if u > 0 and (self.qr or cta.url):
            y = y0 + 340 + dy
            if self.qr:
                size, n = 196, len(self.qr)
                cell = (size - 24) / n
                canvas.drawRoundRect(skia.Rect.MakeXYWH(cx - size / 2, y, size, size), 14, 14, fill((255, 255, 255), u))
                ink = skia.Path()
                for rr, row in enumerate(self.qr):
                    for cc, on in enumerate(row):
                        if on:
                            ink.addRect(skia.Rect.MakeXYWH(cx - size / 2 + 12 + cc * cell, y + 12 + rr * cell, cell + 0.4, cell + 0.4))
                canvas.drawPath(ink, skia.Paint(AntiAlias=False, Color4f=c4((8, 9, 12), u)))
                y += size + 48
            if cta.url:
                f = skia.Font(self.cmtt, 34)
                w = f.measureText(cta.url)
                canvas.drawString(cta.url, cx - w / 2, y, f, fill(CYAN, u))

    def _blit(self, canvas, img, cx, y, alpha):
        if alpha > 0:
            canvas.drawImage(img, cx - img.width() / 2, y, skia.SamplingOptions(skia.FilterMode.kLinear),
                             skia.Paint(Alpha=int(255 * min(1, alpha))))


def render(scene: Scene, out: Path | None, *, stills_dir: Path | None = None, still_times=(), crf=17):
    st = scene.st
    info = skia.ImageInfo.Make(st.width, st.height, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
    surface = skia.Surface.MakeRaster(info)
    canvas = surface.getCanvas()
    scene._canvas = canvas
    if stills_dir:
        stills_dir.mkdir(parents=True, exist_ok=True)
        for sec in still_times:
            scene.draw(canvas, sec)
            surface.makeImageSnapshot().save(str(stills_dir / f"still_{sec:05.2f}.png"), skia.kPNG)
    if out is None:
        return
    frames = int(math.ceil(scene.tl.duration * st.fps))
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{st.width}x{st.height}",
           "-r", str(st.fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(frames):
        scene.draw(canvas, f / st.fps)
        proc.stdin.write(surface.toarray().tobytes())
        if f % (st.fps * 5) == 0:
            print(f"[render] {f}/{frames} frames", flush=True)
    proc.stdin.close()
    if proc.wait() != 0:
        raise SystemExit("ffmpeg failed")
    print(f"[render] wrote {out} ({frames} frames, {scene.tl.duration:.1f}s)")
