#!/usr/bin/env python3
"""宣传图：建工作目录、出草稿查版面、出成图核对扫码。

  promo.py new     目录                    建一套图的工作目录
  promo.py font    目录 noto-serif-sc      装一款开源字体
  promo.py qr      目录 网址               画二维码 a/qr.svg
  promo.py texture 目录 grain|block        画纸纹、木版墨块
  promo.py draw    目录 a/物件.png         生图（透明底物件），要 OPENROUTER_API_KEY
  promo.py shot    目录 [序号…]            出草稿，查版面
  promo.py export  目录 [序号…]            出成图，核对扫码

退出码：0 正常，1 出错，2 图有必须改的问题。
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STARTER = ROOT / "assets" / "starter"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "lov-promo-poster"

BASE = 1080          # 版面检查都换算到 1080 宽：手机上图片总是按宽度撑满
MIN_FONT = 30        # 再小，手机上就看不清了
MIN_CONTRAST = 2.6   # 字和底色的亮度对比
EDGE_X, EDGE_Y = 36, 24
QR_MODULE = 7.5      # 二维码每个小格至少这么宽；7 px 在 390 宽的小图上开始扫不出
QR_GAP = 24          # 字离二维码底板至少这么远
QR_WIDTHS = (1080, 414, 390, 360)
PHONE = 390

IMAGE_API = os.environ.get("PROMO_IMAGE_API", "https://openrouter.ai/api/v1/images")
IMAGE_MODEL = os.environ.get("PROMO_IMAGE_MODEL", "openai/gpt-image-2.6-sunburst")


class Fail(Exception):
    """要告诉用户的错误：哪里不对，怎么办。"""


def need(module: str, package: str = ""):
    try:
        return importlib.import_module(module)
    except ImportError:
        raise Fail(f"缺少 {package or module}：python3 -m pip install --user {package or module}")


def project(path: str) -> Path:
    d = Path(path).expanduser()
    if not (d / "set.html").is_file():
        raise Fail(f"{d} 里没有 set.html，先运行 promo.py new {d}")
    return d


def size_of(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d+)[x×*](\d+)", text)
    if not m:
        raise Fail(f"尺寸写成 1080x1440 这样，收到的是 {text}")
    return int(m[1]), int(m[2])


def rgb_of(text: str) -> tuple[int, int, int]:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", text)
    if not m:
        raise Fail(f"颜色写成 #16130f 这样，收到的是 {text}")
    return tuple(int(m[1][i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def set_root(d: Path, name: str, value: str) -> None:
    """改 set.html 里 :root 的一个变量，没有就加上。"""
    f = d / "set.html"
    t = f.read_text(encoding="utf-8")
    new, n = re.subn(rf"({re.escape(name)}\s*:)[^;}}]*", rf"\g<1>{value}", t, count=1)
    if not n:
        new, n = re.subn(r"(:root\s*\{)", rf"\g<1>{name}:{value};", t, count=1)
    if n:
        f.write_text(new, encoding="utf-8")


# ---------------------------------------------------------------- new

def cmd_new(a) -> int:
    d = Path(a.dir).expanduser()
    if (d / "set.html").exists():
        raise Fail(f"{d} 里已经有一套图，没有动它")
    (d / "a").mkdir(parents=True, exist_ok=True)
    for f in sorted(STARTER.iterdir()):
        if f.is_file():
            shutil.copyfile(f, d / f.name)
    w, h = size_of(a.size)
    set_root(d, "--w", f"{w}px")
    set_root(d, "--h", f"{h}px")
    print(f"已建 {d}：plan.md 写文案和出处，set.html 排版，a/ 放素材")
    return 0


# ---------------------------------------------------------------- font

def cmd_font(a) -> int:
    d = project(a.dir)
    npm = shutil.which("npm")
    if not npm:
        raise Fail("装字体要用 npm；没有就用系统字体，macOS 的宋体是 Songti SC，黑体是 PingFang SC")
    with tempfile.TemporaryDirectory() as tmp:
        for scope in ("@fontsource-variable", "@fontsource"):
            r = subprocess.run([npm, "pack", "--silent", f"{scope}/{a.name}"], cwd=tmp,
                               capture_output=True, text=True)
            if r.returncode == 0:
                break
        else:
            last = (r.stderr.strip().splitlines() or ["没有说明"])[-1]
            raise Fail(f"没装上 {a.name}：{last}。字体名在 fontsource.org 上查")
        dst = d / "a" / f"font-{a.name}"
        shutil.rmtree(dst, ignore_errors=True)
        with tarfile.open(next(Path(tmp).glob("*.tgz"))) as tar:
            for m in tar:
                rel = m.name.partition("/")[2]
                if m.isfile() and ".." not in rel and re.fullmatch(r"(index\.css|metadata\.json|LICENSE|files/[\w.\-\[\]]+\.woff2)", rel):
                    out = dst / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(tar.extractfile(m).read())  # type: ignore[union-attr]
    css = dst / "index.css"
    family = re.search(r"font-family:\s*['\"]?([^'\";]+)", css.read_text(encoding="utf-8")) if css.is_file() else None
    if not family:
        raise Fail(f"{a.name} 的包里没有能用的字体")
    try:
        lic = json.loads((dst / "metadata.json").read_text(encoding="utf-8")).get("license") or {}
        lic = lic.get("type", "") if isinstance(lic, dict) else str(lic)
    except (OSError, ValueError):
        lic = ""
    link, page = f'<link rel="stylesheet" href="a/font-{a.name}/index.css">', d / "set.html"
    html = page.read_text(encoding="utf-8")
    if link not in html:
        page.write_text(html.replace("</head>", link + "\n</head>", 1), encoding="utf-8")
    free = "，可商用" if re.match(r"OFL|Apache|UFL", lic) else "，商用前看一下许可"
    print(f"已装 {family[1]}（{lic or '许可未写明'}{free}），也接进了 set.html。用的时候写 font-family:\"{family[1]}\"")
    return 0


# ---------------------------------------------------------------- qr

def qr_svg(url: str, color: str, level: str) -> tuple[str, int]:
    qrcode = need("qrcode", "qrcode")
    q = qrcode.QRCode(error_correction=getattr(qrcode.constants, f"ERROR_CORRECT_{level}"), border=0)
    q.add_data(url)
    q.make(fit=True)
    m = q.get_matrix()
    n = len(m)
    path = []
    for y, row in enumerate(m):
        x = 0
        while x < n:
            run = 0
            while x + run < n and row[x + run]:
                run += 1
            if run:
                path.append(f"M{x} {y}h{run}v1h-{run}z")
            x += max(run, 1)
    safe = url.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<desc>{safe}</desc><path d="{"".join(path)}" fill="{color}"/></svg>'), n


def cmd_qr(a) -> int:
    d = project(a.dir)
    if not re.match(r"https?://", a.url):
        raise Fail(f"网址要带 https://，收到的是 {a.url}")
    svg, n = qr_svg(a.url, a.color, a.level)
    out = d / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    width = re.search(r"--w:\s*(\d+)px", (d / "set.html").read_text(encoding="utf-8"))
    side = round(n * QR_MODULE * (int(width[1]) if width else BASE) / BASE)
    set_root(d, "--qr", f"{side}px")
    print(f"已画 {out}（{n}×{n} 格），set.html 里 --qr 设成了 {side}px；再小，小图上可能扫不出")
    if n > 29:
        print("网址偏长，码会比较密；能换短网址就换")
    return 0


# ---------------------------------------------------------------- texture

def _noise(np, h, w, sx, sy, rng):
    """高斯模糊过的噪声，均值 0、方差 1，四边能无缝拼接。"""
    f = np.fft.rfft2(rng.standard_normal((h, w)))
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :]
    n = np.fft.irfft2(f * np.exp(-2 * np.pi ** 2 * ((fx * sx) ** 2 + (fy * sy) ** 2)), (h, w))
    n -= n.mean()
    return n / (n.std() + 1e-9)


def _step(np, lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def grain(w: int, h: int, seed: int = 7):
    """纸纹：灰度贴图，用 soft-light 叠在底色上。"""
    np, Image = need("numpy"), need("PIL.Image", "Pillow")
    ImageDraw = need("PIL.ImageDraw", "Pillow")
    rng = np.random.default_rng(seed)
    g = (.55 * _noise(np, h, w, 1, 1, rng) + .35 * _noise(np, h, w, 3, 3, rng)
         + .22 * _noise(np, h, w, 40, 26, rng) + .25 * _noise(np, h, w, 9, .8, rng))
    im = Image.fromarray(np.clip(128 + g / g.std() * 18, 0, 255).astype("uint8"))
    fibre, dr = im.copy(), None
    dr = ImageDraw.Draw(fibre)
    for _ in range(int(900 * w * h / (2160 * 2880))):
        x, y, length, t, bend = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(20, 90), rng.uniform(0, 3.14), rng.normal(0, .02)
        pts = []
        for _ in range(12):
            pts.append((x, y))
            x, y, t = x + np.cos(t) * length / 12, y + np.sin(t) * length / 12, t + bend * length / 12
        dr.line(pts, fill=int(rng.choice([104, 112, 146, 152])))
    return Image.blend(im, fibre, .45)


def block(w: int, h: int, color, seed: int = 7, streak: float = .6, calm: bool = False, scale: int = 2):
    """木版墨块：边缘毛糙，有木纹飞白。四周各留 10 px 给毛边。"""
    np, Image = need("numpy"), need("PIL.Image", "Pillow")
    rng, pad = np.random.default_rng(seed), 10
    W, H = (w + 2 * pad) * scale, (h + 2 * pad) * scale
    yy, xx = np.mgrid[0:H, 0:W] / scale
    edge = np.minimum(np.minimum(xx - pad, w + pad - xx), np.minimum(yy - pad, h + pad - yy))
    N = lambda sx, sy: _noise(np, H, W, sx * scale, sy * scale, rng)
    press = N(120, 50)
    alpha = _step(np, -.7, .7, edge + .93 * N(34, 20) + .47 * N(5, 4) + .4 * N(1.1, 1))
    thin = .6 * _step(np, 1.15 + (1 - streak) * .9, 2.6 + (1 - streak) * .9, N(150, 1.5) + .8 * N(60, .8) + .4 * press)
    if calm:  # 中间要放字：飞白只留在四周
        mx = _step(np, 0, 60, xx - pad - w * .06) * _step(np, 0, 60, w * .94 + pad - xx)
        my = _step(np, 0, 14, yy - pad - h * .2) * _step(np, 0, 14, h * .8 + pad - yy)
        thin *= 1 - .86 * mx * my
    near = 1 - _step(np, 0, 16, edge)
    speck = .9 * _step(np, 2.75 - .9 * near, 3.4 - .9 * near, N(.75, .75) + .35 * press)
    out = np.zeros((H, W, 4), "uint8")
    out[..., :3] = color
    out[..., 3] = (np.clip(alpha * (1 - thin) * (1 - speck), 0, 1) * 255).astype("uint8")
    return Image.fromarray(out)


def cmd_texture(a) -> int:
    d = project(a.dir)
    w, h = size_of(a.size) if a.size else ((1080, 1440) if a.kind == "grain" else (936, 132))
    out = d / (a.out or f"a/{a.kind}.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.kind == "grain":
        grain(w * 2, h * 2, a.seed).save(out, optimize=True)
        print(f"已画 {out}。给 section 加 class=\"p grain\" 就会叠上")
    else:
        block(w, h, rgb_of(a.color), a.seed, a.streak, a.calm).save(out, optimize=True)
        print(f"已画 {out}：墨块 {w}×{h}，四周另有 10 px 毛边。摆放时 left、top 各减 10，宽高各加 20")
    return 0


# ---------------------------------------------------------------- draw

def opaque_box(im) -> tuple[float, float, float, float] | None:
    """物件在图里的位置（占宽高的比例）：左、上、右、下。"""
    box = im.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    return None if not box else (box[0] / im.width, box[1] / im.height, box[2] / im.width, box[3] / im.height)


def cmd_draw(a) -> int:
    d = project(a.dir)
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise Fail("没有 OPENROUTER_API_KEY。用宿主自带的生图工具也行，把图存到 a/ 里")
    prompt = (a.prompt or "").strip()
    if a.prompt_file:
        f = d / a.prompt_file if (d / a.prompt_file).is_file() else Path(a.prompt_file)
        if not f.is_file():
            raise Fail(f"提示词文件不在：{a.prompt_file}")
        prompt = f.read_text(encoding="utf-8").strip()
    if not prompt:
        raise Fail("要写 --prompt 或 --prompt-file")
    out = d / a.out
    if out.exists() and not a.force:
        raise Fail(f"{out} 已经有了；换个名字，或加 --force")
    body = {"model": a.model, "prompt": prompt, "response_format": "b64_json", "output_format": "png",
            "quality": a.quality, "size": a.size.replace("×", "x")}
    if not a.opaque:
        body["background"] = "transparent"
    refs = []
    for r in a.ref:
        p = d / r if (d / r).is_file() else Path(r)
        if not p.is_file():
            raise Fail(f"参考图不在：{r}")
        kind = "jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else p.suffix.lower().lstrip(".")
        refs.append({"type": "image_url", "image_url": {
            "url": f"data:image/{kind};base64," + base64.b64encode(p.read_bytes()).decode()}})
    if refs:
        body["input_references"] = refs
    req = urllib.request.Request(IMAGE_API, data=json.dumps(body).encode(), headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=a.timeout) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        raise Fail(f"生图被拒：HTTP {e.code}，{e.read()[:300].decode('utf-8', 'replace')}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Fail(f"生图没成：{type(e).__name__} {str(e)[:200]}")
    data = [x["b64_json"] for x in res.get("data") or [] if x.get("b64_json")]
    if not data:
        raise Fail("生图接口没有返回图片")
    Image = need("PIL.Image", "Pillow")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(base64.b64decode(data[0]))
    secs, cost = round(time.time() - t0), (res.get("usage") or {}).get("cost")
    with open(d / "draw-log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"file": a.out, "model": a.model, "seconds": secs, "cost_usd": cost,
                            "refs": a.ref, "prompt": prompt}, ensure_ascii=False) + "\n")
    im = Image.open(out)
    print(f"已生成 {out}（{im.width}×{im.height}，{secs} 秒" + (f"，{cost} 美元" if cost is not None else "") + "）")
    if not a.opaque:
        im = im.convert("RGBA")
        if max(im.getpixel(p)[3] for p in ((0, 0), (im.width - 1, 0), (0, im.height - 1), (im.width - 1, im.height - 1))) > 8:
            print("注意：四角不透明，背景没抠掉")
        box = opaque_box(im)
        if box:
            print("物件占画面：左 {:.1%} 上 {:.1%} 右 {:.1%} 下 {:.1%}，摆放按这个算".format(*box))
    return 0


# ---------------------------------------------------------------- 渲染

READY = r"""async () => {
  await document.fonts.ready;
  const bad = [];
  await Promise.all([...document.images].map(async i => {
    try { await i.decode() } catch { bad.push(i.getAttribute('src') || '(没写 src)') }
  }));
  await new Promise(r => setTimeout(r, 300));
  await document.fonts.ready;
  return bad;
}"""

# 读出一张图里每个字、每张图片的位置，判断放在 Python 里做
READ = r"""(P) => {
  const R = P.getBoundingClientRect(), k = R.width / 1080;
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const cx = cv.getContext('2d', {willReadFrequently: true}), memo = {};
  const rgba = c => memo[c] ??= (cx.clearRect(0,0,1,1), cx.fillStyle = '#000', cx.fillStyle = c, cx.fillRect(0,0,1,1), [...cx.getImageData(0,0,1,1).data]);
  const inline = e => /^(inline|contents)/.test(getComputedStyle(e).display);
  const blocks = new Map(), walk = document.createTreeWalker(P, NodeFilter.SHOW_TEXT), rg = document.createRange();
  for (let n; n = walk.nextNode();) {
    const e = n.parentElement;
    if (!n.data.trim() || e.closest('[data-lint=off],script,style,title,desc')) continue;
    const cs = getComputedStyle(e);
    if (cs.visibility !== 'visible') continue;
    let op = 1; for (let x = e; x && x !== P.parentElement; x = x.parentElement) op *= +getComputedStyle(x).opacity;
    if (op < .05) continue;
    const svg = e.ownerSVGElement;
    let fs = parseFloat(cs.fontSize);
    if (svg) { const m = e.getScreenCTM(); fs *= Math.hypot(m.a, m.b); }
    let fill = svg ? cs.fill : cs.webkitTextFillColor || cs.color;
    let [r, g, b, al] = /^url|none/.test(fill) ? [0,0,0,0] : rgba(fill);
    let B = e; while (B !== P && inline(B)) B = B.parentElement;
    if (!blocks.has(B)) blocks.set(B, {vertical: getComputedStyle(B).writingMode.startsWith('vertical'), small: !!e.closest('[data-small]'), chars: []});
    for (let i = 0; i < n.data.length;) {
      const len = n.data.codePointAt(i) > 0xffff ? 2 : 1, ch = n.data.substr(i, len);
      rg.setStart(n, i); rg.setEnd(n, i + len); i += len;
      if (/\s/.test(ch)) continue;
      const q = rg.getBoundingClientRect();
      if (q.width && q.height) blocks.get(B).chars.push({ch, x: (q.left - R.left)/k, y: (q.top - R.top)/k, w: q.width/k, h: q.height/k, fs: fs/k, color: [r,g,b], alpha: op * al / 255});
    }
  }
  const plate = e => {  // 二维码连同它的底板
    for (let x = e; x && x !== P; x = x.parentElement) if (x !== e && !/^(rgba\(0, 0, 0, 0\)|transparent)$/.test(getComputedStyle(x).backgroundColor)) { e = x; break; }
    const q = e.getBoundingClientRect(); return [(q.left - R.left)/k, (q.top - R.top)/k, (q.right - R.left)/k, (q.bottom - R.top)/k];
  };
  const imgs = [...P.querySelectorAll('img')].map(i => ({
    src: i.getAttribute('src') || '', w: i.offsetWidth, h: i.offsetHeight, nw: i.naturalWidth, nh: i.naturalHeight,
    fit: getComputedStyle(i).objectFit, qr: i.classList.contains('qr'), shown: i.getBoundingClientRect().width / k,
    url: i.dataset.url || '', scan: i.dataset.scan || '', plate: i.classList.contains('qr') ? plate(i) : null}));
  return {id: P.id, name: P.dataset.name || '', w: R.width, h: R.height, k, guide: P.classList.contains('guide'), blocks: [...blocks.values()], imgs};
}"""

# 给有字的元素编号，供下面查实际用到的字体
MARK = r"""() => {
  const out = []; let n = 0;
  const loaded = new Set([...document.fonts].filter(f => f.status === 'loaded').map(f => f.family.replace(/["']/g, '')));
  for (const P of document.querySelectorAll('.p')) for (const e of P.querySelectorAll('*')) {
    if (e.closest('[data-lint=off]') || ![...e.childNodes].some(c => c.nodeType === 3 && c.data.trim())) continue;
    const want = getComputedStyle(e).fontFamily.split(',')[0].trim().replace(/["']/g, '');
    e.setAttribute('data-fontmark', n);
    out.push({n: n++, want, web: loaded.has(want)});
  }
  return out;
}"""

NO_TEXT = ".p,.p *{color:transparent!important;-webkit-text-fill-color:transparent!important}.p svg text,.p svg tspan{fill:transparent!important;stroke:transparent!important}"
GENERIC = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif", "ui-sans-serif", "-apple-system", "blinkmacsystemfont"}


@contextlib.contextmanager
def opened(d: Path, scale: float):
    api = need("playwright.sync_api", "playwright")
    html = (d / "set.html").resolve()
    with api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except api.Error:
            raise Fail("浏览器没装：python3 -m playwright install chromium")
        try:
            pg = browser.new_page(viewport={"width": 1200, "height": 1600}, device_scale_factor=scale)
            lost: list[str] = []
            pg.on("requestfailed", lambda r: lost.append(r.url))
            pg.goto(html.as_uri())
            bad = pg.evaluate(READY)
            size = pg.evaluate("[...document.querySelectorAll('.p')].reduce((m, e) => [Math.max(m[0], e.offsetWidth), Math.max(m[1], e.offsetHeight)], [0, 0])")
            if not size[0]:
                raise Fail("set.html 里一张图都没有：每张图写成 <section class=\"p\" id=\"01\">")
            pg.set_viewport_size({"width": max(size[0], 400), "height": max(size[1], 400)})
            missing = []
            for u in lost + bad:
                if u.startswith("file:"):
                    u = os.path.relpath(urllib.request.url2pathname(urllib.parse.urlparse(u).path), html.parent)
                if u not in missing:
                    missing.append(u)
            yield pg, missing
        finally:
            browser.close()


def fonts_used(pg) -> tuple[list[str], list[str]]:
    """（实际用到的字体，没生效的字体声明）"""
    marks = pg.evaluate(MARK)
    cdp = pg.context.new_cdp_session(pg)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    root = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    used: dict[str, float] = {}
    hit: dict[str, bool] = {}
    instead: dict[str, str] = {}
    for m in marks:
        node = cdp.send("DOM.querySelector", {"nodeId": root, "selector": f'[data-fontmark="{m["n"]}"]'})["nodeId"]
        fs = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
        for f in fs:
            used[f["familyName"]] = used.get(f["familyName"], 0) + f["glyphCount"]
        w = m["want"].lower()
        ok = m["web"] or w in GENERIC or any(f["familyName"].lower() == w for f in fs)
        hit[m["want"]] = hit.get(m["want"], False) or ok
        if fs and not ok:
            instead[m["want"]] = max(fs, key=lambda f: f["glyphCount"])["familyName"]
    cdp.detach()
    used_names = []
    for f in sorted(used, key=lambda f: -used[f]):
        f = re.sub(r" (Thin|ExtraLight|Light|Regular|Medium|SemiBold|Bold|ExtraBold|Black)$", "", f)
        if f not in used_names:
            used_names.append(f)
    return (used_names,
            [f"想用 {w}，实际是 {instead[w]}" for w, ok in hit.items() if not ok and w in instead])


# ---------------------------------------------------------------- 版面检查

PUNCT = "，。、；：？！,.;:?!…—·「」『』“”‘’（）()《》〈〉"


def _short(text: str, n: int = 12) -> str:
    return text if len(text) <= n else text[:n] + "…"


def _lines(chars: list[dict]) -> list[list[dict]]:
    rows: list[list[dict]] = []
    for c in sorted(chars, key=lambda c: (c["y"] + c["h"] / 2, c["x"])):
        mid = c["y"] + c["h"] / 2
        if rows and abs(mid - (rows[-1][0]["y"] + rows[-1][0]["h"] / 2)) < min(c["h"], rows[-1][0]["h"]) * .5:
            rows[-1].append(c)
        else:
            rows.append([c])
    return [sorted(r, key=lambda c: c["x"]) for r in rows]


def _luminance(np, rgb):
    c = rgb / 255.0
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4) @ np.array([.2126, .7152, .0722])


def contrast(block: dict, bg) -> float | None:
    """字和它背后画面的亮度对比，取较差的一成处。bg 是去掉字之后、1080 宽的画面。"""
    np = need("numpy")
    H, W = bg.shape[:2]
    worst = []
    for c in block["chars"]:
        if c["alpha"] < .05:
            return None  # 渐变字、镂空字，量不了
        x0, x1 = max(0, int(c["x"])), min(W, int(c["x"] + c["w"]) + 1)
        y0, y1 = max(0, int(c["y"] + c["h"] * .15)), min(H, int(c["y"] + c["h"] * .85) + 1)
        if x1 <= x0 or y1 <= y0:
            continue
        px = bg[y0:y1:2, x0:x1:2].reshape(-1, 3).astype("float32")
        ink = _luminance(np, np.array(c["color"], "float32") * c["alpha"] + px * (1 - c["alpha"]))
        back = _luminance(np, px)
        worst.append((np.maximum(ink, back) + .05) / (np.minimum(ink, back) + .05))
    return float(np.percentile(np.concatenate(worst), 10)) if worst else None


def lint(info: dict, d: Path, scale: float, bg=None) -> list[tuple[str, str]]:
    """版面问题：（哪一类，说明）。"""
    out: list[tuple[str, str]] = []
    H = info["h"] / info["k"]
    blocks = [b for b in info["blocks"] if b["chars"]]
    for b in blocks:
        cs = b["chars"]
        text = _short("".join(c["ch"] for c in cs))
        if any(c["x"] < -1 or c["x"] + c["w"] > BASE + 1 or c["y"] + c["h"] * .2 < 0 or c["y"] + c["h"] * .8 > H for c in cs):
            out.append(("出画", f"「{text}」有字在画面外"))
        elif any(c["x"] < EDGE_X or c["x"] + c["w"] > BASE - EDGE_X or c["y"] + c["h"] * .15 < EDGE_Y or c["y"] + c["h"] * .85 > H - EDGE_Y for c in cs):
            out.append(("贴边", f"「{text}」离边不到 {EDGE_X} px"))
        fs = min(c["fs"] for c in cs)
        if fs < MIN_FONT - .5 and not b["small"]:
            out.append(("字小", f"「{text}」{fs:.0f} px，手机上看不清，至少 {MIN_FONT}"))
        rows = _lines(cs)
        tail = "".join(c["ch"] for c in rows[-1])
        if len(rows) > 1 and not b["vertical"] and len(tail.strip(PUNCT)) <= 1 and len(rows[-2]) > 2:
            out.append(("孤字", f"「{text}」最后一行只剩「{tail}」"))
        if bg is not None:
            v = contrast(b, bg)
            if v is not None and v < MIN_CONTRAST:
                out.append(("看不清", f"「{text}」和背后画面的对比只有 {v:.1f}"))
    ink = [[(c["x"] + c["w"] * .1, c["y"] + c["h"] * .24, c["x"] + c["w"] * .9, c["y"] + c["h"] * .76) for c in b["chars"]] for b in blocks]
    for i in range(len(blocks)):
        for j in range(i + 1, len(blocks)):
            if any(p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3] for p in ink[i] for q in ink[j]):
                names = ["".join(c["ch"] for c in blocks[n]["chars"]) for n in (i, j)]
                out.append(("叠字", f"「{_short(names[0])}」和「{_short(names[1])}」叠在一起"))
    for im in info["imgs"]:
        if im["qr"]:
            n = qr_modules(d / im["src"])
            if n and im["shown"] / n < QR_MODULE - .3:
                out.append(("码小", f"二维码 {im['shown']:.0f} px，这个网址至少要 {n * QR_MODULE:.0f} px"))
            x0, y0, x1, y1 = im["plate"]
            for b, boxes in zip(blocks, ink):
                if any(p[0] < x1 + QR_GAP and p[2] > x0 - QR_GAP and p[1] < y1 + QR_GAP and p[3] > y0 - QR_GAP for p in boxes):
                    out.append(("太挤", f"「{_short(''.join(c['ch'] for c in b['chars']))}」贴着二维码"))
        elif im["nw"] and im["w"] and not im["src"].lower().split("?")[0].endswith(".svg"):
            rx, ry = im["w"] * scale / im["nw"], im["h"] * scale / im["nh"]
            need_x = min(rx, ry) if im["fit"] in ("contain", "scale-down") else max(rx, ry)
            if need_x > 1.35:
                out.append(("会糊", f"{im['src']} 要放大 {need_x:.1f} 倍，换一张大的"))
    return out


def qr_modules(f: Path) -> int:
    if f.suffix != ".svg" or not f.is_file():
        return 0
    m = re.search(r'viewBox="0 0 (\d+) \1"', f.read_text(encoding="utf-8")[:400])
    return int(m[1]) if m else 0


def qr_url(f: Path) -> str:
    if f.suffix != ".svg" or not f.is_file():
        return ""
    m = re.search(r"<desc>(.*?)</desc>", f.read_text(encoding="utf-8")[:4000])
    return m[1].replace("&quot;", '"').replace("&lt;", "<").replace("&amp;", "&") if m else ""


def words(info: dict) -> int:
    return sum(len([c for c in b["chars"] if c["ch"] not in PUNCT]) for b in info["blocks"])


def render(d: Path, ids: list[str], scale: float, out: Path, guides: bool):
    """每张图截一张 PNG，返回 [(信息, 文件, 问题)]、全局问题、字体。"""
    np, Image = need("numpy"), need("PIL.Image", "Pillow")
    out.mkdir(parents=True, exist_ok=True)
    result = []
    with opened(d, scale) as (pg, missing):
        els = [(e, e.evaluate(READ)) for e in pg.query_selector_all(".p")]
        have = [i["id"] for _, i in els]
        if "" in have or len(set(have)) != len(have):
            raise Fail("每张图都要有自己的 id（01、02…），现在有缺的或重复的")
        unknown = [i for i in ids if i not in have]
        if unknown:
            raise Fail(f"没有这几张：{'、'.join(unknown)}；现有 {'、'.join(have)}")
        els = [(e, i) for e, i in els if (i["id"] in ids if ids else guides or not i["guide"])]
        fonts, dead = fonts_used(pg)
        for e, info in els:
            f = out / f"{info['id']}.png"
            e.screenshot(path=str(f))
            result.append([info, f, e])
        style = pg.add_style_tag(content=NO_TEXT)
        for r in result:
            info, f, e = r
            issues = []
            if not info["guide"]:
                w = BASE
                bg = Image.open(io.BytesIO(e.screenshot())).convert("RGB")
                bg = np.asarray(bg.resize((w, round(w * bg.height / bg.width)), Image.BILINEAR))
                issues = lint(info, d, 2, bg)
            r[2] = issues
        style.evaluate("e => e.remove()")
    return result, [("缺图", f"{m} 打不开") for m in missing] + [("字体", x) for x in dead], fonts


def sheet(files: list[Path], width: int, cols: int, gap: int, bg, square: bool = False):
    """拼总览。square：只留中间的方块，朋友圈九宫格就是这么裁的。"""
    Image = need("PIL.Image", "Pillow")
    ims = []
    for f in files:
        im = Image.open(f).convert("RGB")
        if square:
            s = min(im.size)
            x, y = (im.width - s) // 2, (im.height - s) // 2
            im = im.crop((x, y, x + s, y + s))
        ims.append(im.resize((width, round(width * im.height / im.width)), Image.LANCZOS))
    rows = [ims[i:i + cols] for i in range(0, len(ims), cols)]
    hs = [max(i.height for i in r) for r in rows]
    n = max(len(r) for r in rows)
    page = Image.new("RGB", (n * width + (n + 1) * gap, sum(hs) + (len(rows) + 1) * gap), bg)
    y = gap
    for r, h in zip(rows, hs):
        for x, im in enumerate(r):
            page.paste(im, (gap + x * (width + gap), y))
        y += h + gap
    return page


def previews(files: list[Path], out: Path) -> list[Path]:
    made = [out / "看-手机宽.jpg", out / "看-朋友圈.jpg"]
    sheet(files, PHONE, 3, 24, (228, 228, 228)).save(made[0], quality=90)
    n = len(files)
    if n == 1:
        sheet(files, 480, 1, 24, (255, 255, 255)).save(made[1], quality=90)
    else:
        sheet(files[:9], 300, 2 if n in (2, 4) else 3, 8, (255, 255, 255), square=True).save(made[1], quality=90)
    return made


def show(result, common) -> bool:
    """打印每张图的问题；返回有没有必须改的。"""
    for info, f, issues in result:
        tag = f"{info['id']} {info['name']}".strip()
        print(f"{tag}：{words(info)} 字" + ("" if issues else "，没发现问题"))
        for kind, what in issues:
            print(f"  {kind}  {what}")
    for kind, what in common:
        print(f"{kind}  {what}")
    return any(k in ("出画", "缺图") for _, _, issues in result for k, _ in issues) or any(k == "缺图" for k, _ in common)


# ---------------------------------------------------------------- shot

def cmd_shot(a) -> int:
    d = project(a.dir)
    out = d / "draft"
    result, common, fonts = render(d, a.ids, a.scale, out, guides=True)
    bad = show(result, common)
    real = [f for i, f, _ in result if not i["guide"]]
    if real:
        made = previews(real, out)
        print(f"草稿在 {out}，先看 {made[0].name}，再一张张看")
    if fonts:
        print("字体：" + "、".join(fonts[:6]))
    return 2 if bad else 0


# ---------------------------------------------------------------- 扫码

SCAN_SWIFT = r"""
import Foundation; import Vision; import ImageIO
for p in CommandLine.arguments.dropFirst() {
  var got: [String] = []
  if let s = CGImageSourceCreateWithURL(URL(fileURLWithPath: p) as CFURL, nil), let im = CGImageSourceCreateImageAtIndex(s, 0, nil) {
    let r = VNDetectBarcodesRequest(); r.symbologies = [.qr]
    try? VNImageRequestHandler(cgImage: im).perform([r])
    got = (r.results ?? []).compactMap { $0.payloadStringValue }
  }
  print(String(data: try! JSONSerialization.data(withJSONObject: ["f": p, "got": got]), encoding: .utf8)!)
}
"""


def _vision():
    """macOS 自带的识别，最接近手机扫码；用不了就返回 None。"""
    if sys.platform != "darwin" or not shutil.which("swiftc"):
        return None
    exe = CACHE / ("qrscan-" + hashlib.sha256(SCAN_SWIFT.encode()).hexdigest()[:10])
    if not exe.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        src = CACHE / "qrscan.swift"
        src.write_text(SCAN_SWIFT, encoding="utf-8")
        if subprocess.run(["swiftc", "-O", str(src), "-o", str(exe)], capture_output=True).returncode:
            return None

    def scan(files):
        r = subprocess.run([str(exe), *map(str, files)], capture_output=True, text=True)
        rows = [json.loads(x) for x in r.stdout.splitlines() if x.startswith("{")]
        return {x["f"]: set(x["got"]) for x in rows}
    return scan


def _opencv():
    try:
        cv2 = importlib.import_module("cv2")
    except ImportError:
        return None

    def scan(files):
        out = {}
        for f in files:
            im = cv2.imread(str(f))
            got = set()
            for det in (cv2.QRCodeDetector(), getattr(cv2, "QRCodeDetectorAruco", cv2.QRCodeDetector)()):
                with contextlib.suppress(cv2.error):
                    ok, texts, *_ = det.detectAndDecodeMulti(im)
                    got |= {t for t in texts if t} if ok else set()
                with contextlib.suppress(cv2.error):
                    t = det.detectAndDecode(im)[0]
                    got |= {t} if t else set()
            out[str(f)] = got
        return out
    return scan


def scanners() -> dict:
    return {k: f for k, f in (("macOS", _vision()), ("OpenCV", _opencv())) if f}


def scan_check(jobs: list[tuple[str, Path, list[str]]], tools: dict) -> dict[str, dict]:
    """jobs：（序号，成图，应扫出的网址；空串表示扫得出就行）。成图缩到几种手机宽度、压一遍再扫。"""
    Image = need("PIL.Image", "Pillow")
    out: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as tmp:
        made: list[tuple[str, int, Path]] = []
        for pid, f, _ in jobs:
            im = Image.open(f).convert("RGB")
            for w in (im.width, *[w for w in QR_WIDTHS if w < im.width]):
                p = Path(tmp) / f"{pid}-{w}.jpg"
                im.resize((w, round(w * im.height / im.width)), Image.LANCZOS).save(p, quality=80)
                made.append((pid, w, p))
        seen = {name: fn([p for _, _, p in made]) for name, fn in tools.items()}
        for pid, _, want in jobs:
            fails, weak, every = [], [], set()
            for q, w, p in made:
                if q != pid:
                    continue
                each = [s.get(str(p), set()) for s in seen.values()]
                every |= set().union(*each)
                hits = sum(all((u in got) if u else got for u in want) for got in each)
                if not hits:
                    fails.append(w)
                elif hits < len(each):
                    weak.append(w)
            out[pid] = {"ok": not fails, "fails": fails, "weak": weak, "got": sorted(every), "want": [u for u in want if u]}
    return out


def open_url(url: str) -> str:
    """网址打得开返回空串，否则返回原因。"""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return "" if r.status < 400 else f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return str(getattr(e, "reason", e))[:120]


# ---------------------------------------------------------------- export

def tidy(out: Path, name: str, ids: list[str], keep: list[Path], old: Path) -> None:
    """同一张图的旧版移走，成图文件夹里只留要发的，全选就能复制。"""
    for f in sorted(out.glob("*.jpg")):
        if f in keep or not any(re.match(re.escape(f"{name}-{i}") + r"(?!\d)", f.name) for i in ids):
            continue
        old.mkdir(parents=True, exist_ok=True)
        dst, n = old / f.name, 2
        while dst.exists():
            dst, n = old / f"{f.stem}（{n}）.jpg", n + 1
        shutil.move(str(f), str(dst))
        print(f"旧的 {f.name} 移到了 {old}")


def cmd_export(a) -> int:
    d = project(a.dir)
    Image = need("PIL.Image", "Pillow")
    out = Path(a.out).expanduser() if a.out else d / "out"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        result, common, _ = render(d, a.ids, a.scale, Path(tmp), guides=False)
        names = {}
        for info, _, _ in result:
            part = re.sub(r'[\s/\\:*?"<>|]+', "", info["id"] + info["name"])
            names[info["id"]] = out / ("-".join(x for x in (a.name, part, a.suffix) if x) + ".jpg")
        old = [f.name for f in names.values() if f.exists()]
        if old and not a.force:
            raise Fail(f"已经有同名的成图：{'、'.join(old)}。换个 --suffix，或加 --force 覆盖")
        bad = show(result, common)
        files = []
        for info, png, _ in result:
            f = names[info["id"]]
            Image.open(png).convert("RGB").save(f, quality=94, subsampling=0, optimize=True)
            files.append(f)

    jobs, urls = [], set()
    for (info, _, _), f in zip(result, files):
        want = []
        for im in info["imgs"]:
            if not im["qr"]:
                continue
            if im["scan"] == "off":
                print(f"{info['id']}：有一个码没法自动核对，用手机扫一次")
                continue
            want.append(im["url"] or qr_url(d / im["src"]))
        if want:
            jobs.append((info["id"], f, want))
            urls |= {u for u in want if u.startswith("http")}
    scans: dict[str, dict] = {}
    if jobs:
        tools = scanners()
        if not tools:
            bad = True
            print("扫码  没有能用的识别工具，没核对：python3 -m pip install --user opencv-python-headless")
        else:
            scans = scan_check(jobs, tools)
            for pid, s in scans.items():
                if s["ok"] and s["weak"]:
                    print(f"扫码  {pid} 在 {'、'.join(map(str, s['weak']))} 宽时有的工具扫不出，把码放大一点更稳")
                if not s["ok"]:
                    bad = True
                    got = f"，扫出来的是 {'、'.join(s['got'])}" if s["got"] and not set(s["want"]) <= set(s["got"]) else ""
                    print(f"扫码  {pid} 在 {'、'.join(map(str, s['fails']))} 宽时扫不出{got}")
            if all(s["ok"] for s in scans.values()):
                print(f"扫码  {len(jobs)} 张在原尺寸和 {'、'.join(map(str, QR_WIDTHS))} 宽都扫得出（{'、'.join(tools)}）")
        for u in sorted(urls) if not a.offline else []:
            why = open_url(u)
            if why:
                bad = True
            print(f"网址  {u} " + (f"打不开：{why}" if why else "打得开"))

    made = previews(files, d / "draft") if (d / "draft").mkdir(exist_ok=True) is None else []
    here, there = d.resolve(), out.resolve()
    inside = here in (there, *there.parents)
    side = here if inside else there.with_name(there.name + "-源文件")
    if not inside and side != here and not a.no_source:   # 从源文件里接着改的，不用再复制
        shutil.copytree(d, side, ignore=shutil.ignore_patterns("draft", "out", "旧版", "__pycache__"), dirs_exist_ok=True)
        print(f"源文件在 {side}")
    if a.name and not bad:
        tidy(out, a.name, list(names), files, side / "旧版")
    for f in files:
        im = Image.open(f)
        print(f"{f}  {im.width}×{im.height}  {f.stat().st_size / 1e6:.1f} MB")
    print(f"再看一遍 {'、'.join(str(m) for m in made)}" if not bad else "上面有必须改的问题，改完再出一次")
    return 2 if bad else 0


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="promo.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("new", help="建一套图的工作目录")
    s.add_argument("dir")
    s.add_argument("--size", default="1080x1440", help="画布，默认 1080x1440（3:4）")
    s.set_defaults(run=cmd_new)

    s = sub.add_parser("font", help="装一款开源字体")
    s.add_argument("dir")
    s.add_argument("name", help="fontsource 上的名字，如 noto-serif-sc、noto-sans-sc")
    s.set_defaults(run=cmd_font)

    s = sub.add_parser("qr", help="画二维码")
    s.add_argument("dir")
    s.add_argument("url")
    s.add_argument("--out", default="a/qr.svg")
    s.add_argument("--color", default="#16130f")
    s.add_argument("--level", choices="LMQH", default="M", help="容错，默认 M")
    s.set_defaults(run=cmd_qr)

    s = sub.add_parser("texture", help="画纸纹或木版墨块")
    s.add_argument("dir")
    s.add_argument("kind", choices=("grain", "block"))
    s.add_argument("--out")
    s.add_argument("--size", help="grain 默认 1080x1440，block 默认 936x132")
    s.add_argument("--color", default="#16130f")
    s.add_argument("--seed", type=int, default=7, help="换个数，纹路就不一样")
    s.add_argument("--streak", type=float, default=.6, help="飞白多少，0 到 1")
    s.add_argument("--calm", action="store_true", help="中间要放字：飞白只留在四周")
    s.set_defaults(run=cmd_texture)

    s = sub.add_parser("draw", help="生图（透明底物件）")
    s.add_argument("dir")
    s.add_argument("out", help="存到哪，如 a/coin.png")
    s.add_argument("--prompt")
    s.add_argument("--prompt-file")
    s.add_argument("--ref", action="append", default=[], help="参考图，可以给多张")
    s.add_argument("--size", default="2048x2048")
    s.add_argument("--quality", default="high")
    s.add_argument("--opaque", action="store_true", help="要背景，不抠成透明")
    s.add_argument("--model", default=IMAGE_MODEL)
    s.add_argument("--timeout", type=int, default=420)
    s.add_argument("--force", action="store_true")
    s.set_defaults(run=cmd_draw)

    s = sub.add_parser("shot", help="出草稿，查版面")
    s.add_argument("dir")
    s.add_argument("ids", nargs="*", help="只出这几张；不写就全出")
    s.add_argument("--scale", type=float, default=1)
    s.set_defaults(run=cmd_shot)

    s = sub.add_parser("export", help="出成图，核对扫码")
    s.add_argument("dir")
    s.add_argument("ids", nargs="*", help="只出这几张；不写就全出")
    s.add_argument("--out", help="成图放哪，默认是工作目录里的 out/")
    s.add_argument("--name", default="", help="文件名开头，如 六爻宣传图")
    s.add_argument("--suffix", default="", help="文件名结尾，如 2026-12-07-v0.1")
    s.add_argument("--scale", type=float, default=2)
    s.add_argument("--offline", action="store_true", help="不去打开二维码里的网址")
    s.add_argument("--no-source", action="store_true", help="不复制源文件")
    s.add_argument("--force", action="store_true", help="覆盖同名成图")
    s.set_defaults(run=cmd_export)

    a = p.parse_args(argv)
    try:
        return a.run(a)
    except Fail as e:
        print(f"出错：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
