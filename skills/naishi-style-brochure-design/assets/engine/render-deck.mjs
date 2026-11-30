// 品牌介绍 deck 渲染引擎：同一份 HTML 产出逐页 PNG（3200×1800）、矢量 PDF、原生可编辑 PPTX（DOM 坐标 → 文本框 / 形状 / 图片，带演讲备注）与全稿预览。
// 页面内容在主题入口模块（deck.config.json → variants.<名称>.module）里，本文件只负责版式基础件、检查与导出。
// <img data-asset="海报帧" data-video="片段.mp4"> 在 PPTX 里写成可播放的视频对象，PDF 与预览图只显示海报帧。
// PPTX 写出后交给 fix-pptx-package.py，修掉 pptxgenjs 的两处包结构瑕疵（视频页重复的形状 id、指向不存在母版的内容类型登记）；
// PDF 写出后交给 fix-pdf-tounicode.py，把 Chrome 写进文字层的部首码位改回汉字。
// `node render-deck.mjs --variant=<名称> --lines`：只排版不导出，把每个多行文本块的实际折行写到 build/line-report-<名称>.txt，查拆词与孤字。
// `node render-deck.mjs --variant=<名称> --qa`：另存逐页单页 PPTX，用 Quick Look 渲染后与 HTML 截图比对（build/qa-<名称>/）。
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import PptxGenJS from 'pptxgenjs';
import sharp from 'sharp';

const buildDir = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(buildDir, '..');
const assetsDir = path.join(root, 'assets');
// 版本线写在 deck.config.json 的 variants 里：每条线有自己的成品文件名（base，含版本号）、页数、页面模块和输出后缀。
// 各条线共用本引擎与 assets/，输出目录各自独立，重出一条线不会覆盖另一条线；出新版时改 base 里的版本号，旧版成品保留。
const config = JSON.parse(fs.readFileSync(path.join(buildDir, 'deck.config.json'), 'utf8'));
const BRAND = config.brand || {};
const LOGO = BRAND.logo || {};
const variantName = (process.argv.find((a) => a.startsWith('--variant=')) || `--variant=${config.defaultVariant || 'brand'}`).slice('--variant='.length);
const V = (config.variants || {})[variantName];
if (!V) throw new Error(`Unknown variant: ${variantName}（在 deck.config.json → variants 里登记）`);
if (!LOGO.light && !LOGO.dark) throw new Error('deck.config.json → brand.logo 缺少官方 Logo 文件（light / dark 至少一个）');
const slidesDir = path.join(root, `slides${V.suffix}`);
const notesDir = path.join(root, `notes${V.suffix}`);
const qaDir = path.join(buildDir, `qa${V.suffix}`);
const BASE = V.base;
const TOTAL = V.total;
// 画布尺寸来自 deck.config.json → canvas（默认 1280×720）；本主题的脚手架写入 1080×1080
const W = (config.canvas || {}).w || 1280;
const H = (config.canvas || {}).h || 720;
const DPR = 2.5;
const QA = process.argv.includes('--qa');
const LINES = process.argv.includes('--lines');

fs.mkdirSync(slidesDir, { recursive: true });
fs.mkdirSync(notesDir, { recursive: true });

const mime = { '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg' };
const uriCache = new Map();
const src = (name) => {
  if (!uriCache.has(name))
    uriCache.set(name, `data:${mime[path.extname(name).toLowerCase()]};base64,${fs.readFileSync(path.join(assetsDir, name)).toString('base64')}`);
  return uriCache.get(name);
};
// data-asset 让 PPTX 导出直接读原图，不经截图
const img = (name, style, extra = '') => `<img src="${src(name)}" data-asset="${name}" alt="" style="${style}" ${extra}>`;

const css = `
@page{ size:${W}px ${H}px; margin:0; }
*{ box-sizing:border-box; }
html,body{ margin:0; padding:0; background:#FAFAF7; }
body{ font-family:"PingFang SC",sans-serif; color:#111111; -webkit-font-smoothing:antialiased; text-wrap:pretty; }
h1,h2,p{ margin:0; font-weight:inherit; }
.slide{ position:relative; width:${W}px; height:${H}px; overflow:hidden; background:#FAFAF7; color:#111111; break-after:page; page-break-after:always; }
.slide:last-child{ break-after:auto; page-break-after:auto; }
.dark{ background:#111111; }
.abs{ position:absolute; }
.eyebrow{ position:absolute; left:64px; top:40px; font-size:16px; line-height:20px; font-weight:600; letter-spacing:.12em; color:#C9582B; white-space:nowrap; }
.logo{ position:absolute; right:64px; top:38px; height:24px; }
.title{ position:absolute; left:64px; top:66px; font-size:40px; line-height:52px; font-weight:600; letter-spacing:.01em; white-space:nowrap; }
.title .hl{ color:#C9582B; }
.bar{ position:absolute; left:64px; top:132px; width:48px; height:5px; background:#E2733F; }
.foot{ position:absolute; left:64px; width:1000px; bottom:18px; font-size:14px; line-height:19px; color:#8A8A8A; }
.pageno{ position:absolute; right:64px; bottom:18px; font-family:"Helvetica Neue","PingFang SC",sans-serif; font-size:14px; line-height:19px; color:#8A8A8A; letter-spacing:.06em; }
.num{ font-family:"Helvetica Neue","PingFang SC",sans-serif; font-weight:700; }
.label{ font-size:16px; line-height:20px; font-weight:600; letter-spacing:.08em; color:#C9582B; }
.card{ background:#FFFFFF; border:1px solid #E3E1DA; }
.band{ background:#111111; border-radius:10px; }
`;

const pad = (n) => String(n).padStart(2, '0');
const head = (n, label, title) => `
  <div class="eyebrow">${pad(n)} · ${label}</div>
  ${img(LOGO.dark || LOGO.light, '', 'class="logo"')}
  <h2 class="title">${title}</h2>
  <div class="bar"></div>`;
const foot = (n, text) => `
  <div class="foot">${text}</div>
  <div class="pageno">${pad(n)} / ${TOTAL}</div>`;
const bullet = (text, size = 21, lh = 31, color = '#111111') => `
      <div style="display:flex;gap:12px;align-items:flex-start">
        <div style="flex:none;width:6px;height:6px;margin-top:${(lh - 6) / 2}px;background:#E2733F"></div>
        <div style="font-size:${size}px;line-height:${lh}px;color:${color}">${text}</div>
      </div>`;
// ● ◐ ○ 用 SVG 画，避免依赖字体字形；PPTX 里按图片嵌入
const dot = (level) => {
  const r = 10;
  const body =
    level === 2
      ? `<circle r="${r}" fill="#111111"/>`
      : level === 1
        ? `<circle r="${r}" fill="none" stroke="#111111" stroke-width="2"/><path d="M0,-${r} A${r},${r} 0 0,1 0,${r} Z" fill="#111111"/>`
        : `<circle r="${r}" fill="none" stroke="#B5B3AC" stroke-width="2"/>`;
  return `<svg width="24" height="24" viewBox="-12 -12 24 24">${body}</svg>`;
};
const fmt = (v) => v.toLocaleString('en-US');

const deck = await import(V.module);
const slides = deck.buildSlides({ img, src, head, foot, bullet, dot, pad, fmt, TOTAL, config });
const deckCss = css + (deck.css || '');
const deckTitle = deck.title || config.title || BASE;

if (slides.length !== TOTAL) throw new Error(`Expected ${TOTAL} slides, got ${slides.length}`);

// ---------- 页面内：版式检查 ----------
function inspectLayout() {
  const num = (v) => parseFloat(v) || 0;
  const report = [];
  document.querySelectorAll('.slide').forEach((slide, index) => {
    const box = slide.getBoundingClientRect();
    const issues = [];
    const sizes = {};
    const foot = slide.querySelector('.foot');
    const footTop = foot ? foot.getBoundingClientRect().top : box.bottom;
    slide.querySelectorAll('*').forEach((el) => {
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const tag = el.tagName.toLowerCase();
      const label = `<${tag}> ${(el.textContent || '').trim().slice(0, 24)}`;
      if (r.left < box.left - 1 || r.right > box.right + 1 || r.top < box.top - 1 || r.bottom > box.bottom + 1) issues.push(`off-canvas ${label}`);
      const cs = getComputedStyle(el);
      if (el.scrollWidth > el.clientWidth + 1 && cs.overflow === 'visible' && el.clientWidth) issues.push(`overflow-x ${label} (+${el.scrollWidth - el.clientWidth}px)`);
      // 只查写了固定高度的盒子（卡片、色条）；文字行高小于字形高度造成的 1–3px 不算溢出
      if (el.style.height && el.scrollHeight > el.clientHeight + 1 && cs.overflow === 'visible') issues.push(`overflow-y ${label} (+${el.scrollHeight - el.clientHeight}px)`);
      if (!el.closest('.foot') && !el.classList.contains('pageno') && r.bottom > footTop + 1 && r.top < footTop + 30) issues.push(`collides-with-footnote ${label} (+${Math.round(r.bottom - footTop)}px)`);
      const own = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.data).join('').replace(/\s/g, '');
      if (own) {
        const pt = Math.round(num(cs.fontSize) * 0.75 * 10) / 10;
        sizes[pt] = (sizes[pt] || 0) + own.length;
      }
    });
    const qrs = [...slide.querySelectorAll('img[data-qr]')].map((im) => {
      const r = im.getBoundingClientRect();
      return { id: im.dataset.qr, x: r.left - box.left, y: r.top - box.top, w: r.width, h: r.height };
    });
    report.push({ slide: index + 1, issues: [...new Set(issues)], sizes, qrs });
  });
  return report;
}

// ---------- 页面内：DOM → PPTX 模型 ----------
// 规则：一个「文本块」= 只含文字与行内元素的元素，按渲染后的真实行拆成段落，保证与 HTML 断行一致；
// 有背景或边框的元素 → 形状（细于 2.5px 的条 → 直线）；<img> → 图片；<svg> → 截图后按图片嵌入。
function extractModel() {
  const num = (v) => parseFloat(v) || 0;
  const color = (c) => {
    const m = c && c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return { hex: p.slice(0, 3).map((v) => Math.round(v).toString(16).padStart(2, '0')).join('').toUpperCase(), a: p.length > 3 ? p[3] : 1 };
  };
  const inlineOnly = (el) =>
    [...el.childNodes].every((n) => n.nodeType === 3 || (n.nodeType === 1 && (n.tagName === 'BR' || (getComputedStyle(n).display === 'inline' && inlineOnly(n)))));
  const isTextBlock = (el) => el.tagName !== 'IMG' && el.tagName.toLowerCase() !== 'svg' && el.textContent.trim() && inlineOnly(el);
  const CJK = /[⺀-鿿　-〿＀-￯]/;
  const model = [];
  let rid = 0;
  document.querySelectorAll('.slide').forEach((slide) => {
    const sb = slide.getBoundingClientRect();
    const items = [];
    const warnings = [];
    const rel = (r) => ({ x: r.left - sb.left, y: r.top - sb.top, w: r.width, h: r.height });
    const range = document.createRange();

    const addBox = (el, cs) => {
      const box = rel(el.getBoundingClientRect());
      if (box.w < 0.5 || box.h < 0.5) return;
      const fill = color(cs.backgroundColor);
      const side = (s) => ({ w: num(cs[`border${s}Width`]), style: cs[`border${s}Style`], color: color(cs[`border${s}Color`]) });
      const T = side('Top');
      const R = side('Right');
      const B = side('Bottom');
      const L = side('Left');
      const has = (s) => s.w > 0 && s.style !== 'none' && s.color && s.color.a > 0;
      const uniform = [T, R, B, L].every((s) => has(s) && s.w === T.w && s.style === T.style && s.color.hex === T.color.hex);
      const radius = Math.min(num(cs.borderTopLeftRadius), box.w / 2, box.h / 2);
      const filled = fill && fill.a > 0;
      if (filled && !uniform && !radius && (box.h <= 2.5 || box.w <= 2.5)) {
        items.push({ type: 'rule', ...box, color: fill, dash: 'solid' });
      } else if (filled || uniform) {
        const kind = radius >= Math.min(box.w, box.h) / 2 - 0.5 && Math.abs(box.w - box.h) < 1 ? 'ellipse' : radius > 0 ? 'roundRect' : 'rect';
        items.push({ type: 'shape', kind, ...box, radius, fill: filled ? fill : null, line: uniform ? { w: T.w, color: T.color, dash: T.style } : null });
      }
      if (!uniform) {
        if (has(T)) items.push({ type: 'rule', x: box.x, y: box.y, w: box.w, h: T.w, color: T.color, dash: T.style });
        if (has(B)) items.push({ type: 'rule', x: box.x, y: box.y + box.h - B.w, w: box.w, h: B.w, color: B.color, dash: B.style });
        if (has(L)) items.push({ type: 'rule', x: box.x, y: box.y, w: L.w, h: box.h, color: L.color, dash: L.style });
        if (has(R)) items.push({ type: 'rule', x: box.x + box.w - R.w, y: box.y, w: R.w, h: box.h, color: R.color, dash: R.style });
      }
    };

    const addText = (el, cs) => {
      const lh = num(cs.lineHeight) || num(cs.fontSize) * 1.2;
      const lines = [];
      let cur = null;
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        const pcs = getComputedStyle(node.parentElement);
        const base = {
          color: color(pcs.color),
          bold: num(pcs.fontWeight) >= 600,
          font: ((f) => (f === 'PingFang SC' && num(pcs.fontWeight) <= 300 ? 'PingFang SC Light' : f))(pcs.fontFamily.split(',')[0].replace(/["']/g, '').trim()),
          size: num(pcs.fontSize),
          spacing: pcs.letterSpacing === 'normal' ? 0 : num(pcs.letterSpacing),
        };
        for (let i = 0; i < node.data.length; i += 1) {
          range.setStart(node, i);
          range.setEnd(node, i + 1);
          const rects = range.getClientRects();
          if (!rects.length) continue;
          const rc = rects[0];
          const space = /\s/.test(node.data[i]);
          if (space && rc.width < 0.5) continue;
          const ch = space ? ' ' : node.data[i];
          const cy = (rc.top + rc.bottom) / 2;
          if (!cur || cy > cur.cy + lh * 0.5) {
            cur = { cy, left: rc.left, right: rc.right, runs: [] };
            lines.push(cur);
          }
          cur.left = Math.min(cur.left, rc.left);
          cur.right = Math.max(cur.right, rc.right);
          // 西文字体里的中文字符改用 PingFang，避免 PPTX 回退到未知字体
          const style = !base.font.startsWith('PingFang SC') && CJK.test(ch) ? { ...base, font: 'PingFang SC' } : base;
          const last = cur.runs[cur.runs.length - 1];
          if (last && JSON.stringify(last.style) === JSON.stringify(style)) last.text += ch;
          else cur.runs.push({ text: ch, style });
        }
      }
      lines.forEach((l) => {
        if (!l.runs.length) return;
        l.runs[0].text = l.runs[0].text.replace(/^ +/, '');
        const z = l.runs[l.runs.length - 1];
        z.text = z.text.replace(/ +$/, '');
        l.runs = l.runs.filter((r) => r.text);
      });
      const kept = lines.filter((l) => l.runs.length);
      if (!kept.length) return;
      const align = { start: 'left', left: 'left', center: 'center', right: 'right', end: 'right', justify: 'left' }[cs.textAlign] || 'left';
      const minL = Math.min(...kept.map((l) => l.left));
      const maxR = Math.max(...kept.map((l) => l.right));
      items.push({
        type: 'text',
        x: minL - sb.left,
        y: kept[0].cy - lh / 2 - sb.top,
        w: maxR - minL,
        h: lh * kept.length,
        lh,
        align,
        lines: kept.map((l) => l.runs),
      });
    };

    const walk = (el) => {
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || num(cs.opacity) === 0) return;
      if (el !== slide) addBox(el, cs);
      if (el.tagName === 'IMG') {
        // 圆角照片：PPTX 不复现 CSS 圆角，记下圆角与背后的底色，导出时把圆角烘进图片
        let backdrop = null;
        for (let a = el.parentElement; a && !backdrop; a = a.parentElement) {
          const c = color(getComputedStyle(a).backgroundColor);
          if (c && c.a > 0.99) backdrop = c.hex;
        }
        items.push({ type: 'image', ...rel(el.getBoundingClientRect()), asset: el.dataset.asset, video: el.dataset.video || null, fit: cs.objectFit, pos: cs.objectPosition, gray: /grayscale/.test(cs.filter), radius: num(cs.borderTopLeftRadius), backdrop });
        return;
      }
      if (el.tagName.toLowerCase() === 'svg') {
        const id = `r${(rid += 1)}`;
        el.setAttribute('data-raster-id', id);
        items.push({ type: 'raster', id, ...rel(el.getBoundingClientRect()) });
        return;
      }
      if (isTextBlock(el)) {
        addText(el, cs);
        return;
      }
      for (const n of el.childNodes) if (n.nodeType === 3 && n.data.trim()) warnings.push(`orphan text: ${n.data.trim().slice(0, 20)}`);
      for (const c of el.children) walk(c);
    };
    walk(slide);
    model.push({ bg: color(getComputedStyle(slide).backgroundColor).hex, items, warnings });
  });
  return model;
}

// 折行检查：与 extractModel 同样逐字取行，输出每个多行文本块的可用宽度、各行宽度与文字。
function dumpLines() {
  const num = (v) => parseFloat(v) || 0;
  const inlineOnly = (el) =>
    [...el.childNodes].every((n) => n.nodeType === 3 || (n.nodeType === 1 && (n.tagName === 'BR' || (getComputedStyle(n).display === 'inline' && inlineOnly(n)))));
  const isTextBlock = (el) => el.tagName !== 'IMG' && el.tagName.toLowerCase() !== 'svg' && el.textContent.trim() && inlineOnly(el);
  const out = [];
  document.querySelectorAll('.slide').forEach((slide, si) => {
    const range = document.createRange();
    const walk = (el) => {
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') return;
      if (el.tagName === 'IMG' || el.tagName.toLowerCase() === 'svg') return;
      if (!isTextBlock(el)) { for (const c of el.children) walk(c); return; }
      const lh = num(cs.lineHeight) || num(cs.fontSize) * 1.2;
      const lines = [];
      let cur = null;
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        for (let i = 0; i < node.data.length; i += 1) {
          range.setStart(node, i);
          range.setEnd(node, i + 1);
          const rects = range.getClientRects();
          if (!rects.length) continue;
          const rc = rects[0];
          if (/\s/.test(node.data[i]) && rc.width < 0.5) continue;
          const cy = (rc.top + rc.bottom) / 2;
          if (!cur || cy > cur.cy + lh * 0.5) { cur = { cy, left: rc.left, right: rc.right, text: '' }; lines.push(cur); }
          cur.left = Math.min(cur.left, rc.left);
          cur.right = Math.max(cur.right, rc.right);
          cur.text += node.data[i];
        }
      }
      if (lines.length < 2) return;
      const avail = el.clientWidth - num(cs.paddingLeft) - num(cs.paddingRight);
      out.push({ slide: si + 1, size: num(cs.fontSize), avail: Math.round(avail), lines: lines.map((l) => ({ w: Math.round(l.right - l.left), text: l.text.trim() })) });
    };
    walk(slide);
  });
  return out;
}

// ---------- 渲染 ----------
if (!LINES) {
  // 输出目录只属于本条版本线：整体清掉上次的分页图与讲稿，页面增删或改名后不留旧编号的文件
  for (const f of fs.readdirSync(slidesDir)) if (/\.png$/.test(f)) fs.unlinkSync(path.join(slidesDir, f));
  for (const f of fs.readdirSync(notesDir)) if (/\.md$/.test(f)) fs.unlinkSync(path.join(notesDir, f));
}

const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${deckTitle}</title><style>${deckCss}</style></head><body>${slides
  .map((s) => s.html)
  .join('\n')}</body></html>`;
fs.writeFileSync(path.join(buildDir, `deck${V.suffix}.html`), html);

const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: DPR });
await page.setContent(html, { waitUntil: 'load' });
await page.evaluate(() => document.fonts.ready);

if (LINES) {
  const blocks = await page.evaluate(dumpLines);
  const short = (s) => s.replace(/[，。、；：！？」』）》\s]/g, '').length;
  const report = blocks
    .map((b) => {
      const last = b.lines[b.lines.length - 1];
      const flag = short(last.text) <= 3 ? ' !!孤字' : '';
      return `[${String(b.slide).padStart(2, '0')}] ${b.size}px 可用 ${b.avail}${flag}\n${b.lines.map((l) => `     ${String(l.w).padStart(4)} | ${l.text}`).join('\n')}`;
    })
    .join('\n');
  fs.writeFileSync(path.join(buildDir, `line-report${V.suffix}.txt`), `${report}\n`);
  console.log(`line report: ${blocks.length} multi-line blocks → build/line-report${V.suffix}.txt`);
  await browser.close();
  process.exit(0);
}

const layout = await page.evaluate(inspectLayout);
fs.writeFileSync(path.join(buildDir, `layout-report${V.suffix}.json`), JSON.stringify(layout, null, 2));

const sections = page.locator('.slide');
for (const [index, slide] of slides.entries()) {
  await sections.nth(index).screenshot({ path: path.join(slidesDir, slide.file) });
  fs.writeFileSync(path.join(notesDir, slide.file.replace(/\.png$/, '.md')), `${slide.notes}\n`);
}
// 页码 → 分页图文件名，供 run_gates.py 找到带二维码的页
fs.writeFileSync(path.join(buildDir, `slides-index${V.suffix}.json`), JSON.stringify(slides.map((s, i) => ({ slide: i + 1, file: s.file })), null, 2));

const model = await page.evaluate(extractModel);
const rasters = new Map();
for (const s of model)
  for (const it of s.items)
    if (it.type === 'raster') rasters.set(it.id, await page.locator(`[data-raster-id="${it.id}"]`).screenshot({ omitBackground: true }));

await page.emulateMedia({ media: 'print' });
await page.pdf({ path: path.join(root, `${BASE}.pdf`), width: `${W}px`, height: `${H}px`, printBackground: true, preferCSSPageSize: true, margin: { top: 0, right: 0, bottom: 0, left: 0 } });
await browser.close();
// PingFang 的部分汉字与部首共用字形，Chrome 写进文字层的是部首码位；改回汉字，保证 PDF 可复制、可搜索
execFileSync('python3', [path.join(buildDir, 'fix-pdf-tounicode.py'), path.join(root, `${BASE}.pdf`)], { stdio: ['ignore', 'inherit', 'ignore'] });

// ---------- PPTX：原生文本框 / 形状 / 图片 + 演讲备注 ----------
const IN = (v) => Math.round((v / 96) * 10000) / 10000;
const PT = (v) => Math.round(v * 0.75 * 100) / 100;
const imageCache = new Map();
async function imageData(it) {
  const key = JSON.stringify([it.asset, Math.round(it.w), Math.round(it.h), it.fit, it.pos, it.gray, it.radius || 0, it.backdrop]);
  // 缓存只存图像数据与相对位移：同一张图同样大小出现在不同位置（比如按书页外侧交替的 Logo）时，各用各的坐标
  if (imageCache.has(key)) {
    const c = imageCache.get(key);
    return { ...c, x: it.x + c.dx, y: it.y + c.dy };
  }
  const file = path.join(assetsDir, it.asset);
  const { width: nw, height: nh } = await sharp(file).metadata();
  const [px, py] = (it.pos || '50% 50%').split(' ').map((v) => (v.endsWith('%') ? parseFloat(v) / 100 : 0.5));
  let { x, y, w, h } = it;
  let pipe = sharp(file);
  if (it.fit === 'cover') {
    const scale = Math.max(w / nw, h / nh);
    const sw = Math.min(nw, Math.round(w / scale));
    const sh = Math.min(nh, Math.round(h / scale));
    pipe = pipe.extract({ left: Math.round((nw - sw) * px), top: Math.round((nh - sh) * py), width: sw, height: sh });
  } else if (it.fit === 'contain') {
    const scale = Math.min(w / nw, h / nh);
    x += (w - nw * scale) * px;
    y += (h - nh * scale) * py;
    w = nw * scale;
    h = nh * scale;
  }
  pipe = pipe.resize({ width: Math.round(w * 3), withoutEnlargement: true });
  if (it.gray) pipe = pipe.grayscale();
  const jpg = /\.jpe?g$/i.test(file);
  let buf;
  if (it.radius > 0 && it.fit === 'cover') {
    // 圆角烘焙：先按画框裁好，再用圆角蒙版压到背后的底色上，存成 JPEG（不带透明通道，体积小）
    const sized = await pipe.png().toBuffer({ resolveWithObject: true });
    const bw = sized.info.width;
    const bh = sized.info.height;
    const rr = Math.min(it.radius * (bw / w), bw / 2, bh / 2);
    const mask = Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${bw}" height="${bh}"><rect width="${bw}" height="${bh}" rx="${rr}" ry="${rr}" fill="#fff"/></svg>`);
    const cut = await sharp(sized.data).ensureAlpha().composite([{ input: mask, blend: 'dest-in' }]).png().toBuffer();
    buf = await sharp(cut).flatten({ background: `#${it.backdrop || 'FFFFFF'}` }).jpeg({ quality: 92 }).toBuffer();
    const out = { dx: x - it.x, dy: y - it.y, w, h, data: `image/jpeg;base64,${buf.toString('base64')}` };
    imageCache.set(key, out);
    return { ...out, x, y };
  }
  buf = await (jpg ? pipe.jpeg({ quality: 90 }) : pipe.png()).toBuffer();
  const out = { dx: x - it.x, dy: y - it.y, w, h, data: `${jpg ? 'image/jpeg' : 'image/png'};base64,${buf.toString('base64')}` };
  imageCache.set(key, out);
  return { ...out, x, y };
}

async function addItem(pptx, s, it) {
  const dash = (d) => (d === 'dashed' ? 'dash' : d === 'dotted' ? 'sysDot' : 'solid');
  if (it.type === 'rule') {
    const horizontal = it.w >= it.h;
    const t = horizontal ? it.h : it.w;
    s.addShape(pptx.ShapeType.line, {
      x: IN(horizontal ? it.x : it.x + t / 2),
      y: IN(horizontal ? it.y + t / 2 : it.y),
      w: horizontal ? IN(it.w) : 0,
      h: horizontal ? 0 : IN(it.h),
      line: { color: it.color.hex, width: PT(t), dashType: dash(it.dash), transparency: Math.round((1 - it.color.a) * 100) || undefined },
    });
  } else if (it.type === 'shape') {
    const opts = { x: IN(it.x), y: IN(it.y), w: IN(it.w), h: IN(it.h) };
    if (it.fill) opts.fill = { color: it.fill.hex, transparency: Math.round((1 - it.fill.a) * 100) || undefined };
    if (it.line) opts.line = { color: it.line.color.hex, width: PT(it.line.w), dashType: dash(it.line.dash) };
    if (it.kind === 'roundRect') opts.rectRadius = IN(it.radius);
    s.addShape(it.kind === 'ellipse' ? pptx.ShapeType.ellipse : it.kind === 'roundRect' ? pptx.ShapeType.roundRect : pptx.ShapeType.rect, opts);
  } else if (it.type === 'image') {
    const d = await imageData(it);
    if (it.video) {
      // 视频对象：海报帧作封面（pptxgenjs 把封面按 PNG 写入，这里先转成 PNG），放映时点击播放
      const cover = await sharp(Buffer.from(d.data.split('base64,')[1], 'base64')).png().toBuffer();
      s.addMedia({ type: 'video', path: path.join(assetsDir, it.video), cover: `data:image/png;base64,${cover.toString('base64')}`, x: IN(d.x), y: IN(d.y), w: IN(d.w), h: IN(d.h) });
    } else {
      s.addImage({ data: d.data, x: IN(d.x), y: IN(d.y), w: IN(d.w), h: IN(d.h) });
    }
  } else if (it.type === 'raster') {
    s.addImage({ data: `image/png;base64,${rasters.get(it.id).toString('base64')}`, x: IN(it.x), y: IN(it.y), w: IN(it.w), h: IN(it.h) });
  } else if (it.type === 'text') {
    // 段落按 HTML 的真实断行写死，文本框不自动换行；左右各留余量，避免字体度量差异把末字挤出
    const padW = Math.max(8, it.w * 0.06);
    const x = it.align === 'left' ? it.x : it.align === 'right' ? it.x - padW : it.x - padW / 2;
    const runs = it.lines.flatMap((line, li) =>
      line.map((r, ri) => ({
        text: r.text,
        options: {
          fontFace: r.style.font,
          fontSize: PT(r.style.size),
          color: r.style.color.hex,
          transparency: Math.round((1 - r.style.color.a) * 100) || undefined,
          bold: r.style.bold,
          charSpacing: r.style.spacing ? PT(r.style.spacing) : undefined,
          breakLine: ri === line.length - 1 && li < it.lines.length - 1,
        },
      }))
    );
    s.addText(runs, {
      x: IN(x),
      y: IN(it.y),
      w: IN(it.w + padW),
      h: IN(it.h),
      margin: 0,
      valign: 'top',
      align: it.align,
      lineSpacing: PT(it.lh),
      paraSpaceBefore: 0,
      paraSpaceAfter: 0,
      wrap: false,
    });
  }
}

async function writePptx(file, indexes, report = false) {
  const pptx = new PptxGenJS();
  if (W === 1280 && H === 720) pptx.layout = 'LAYOUT_WIDE';
  else {
    pptx.defineLayout({ name: 'CANVAS', width: W / 96, height: H / 96 });
    pptx.layout = 'CANVAS';
  }
  pptx.author = config.author || BRAND.name || '';
  pptx.company = config.company || BRAND.name || '';
  pptx.title = deckTitle;
  pptx.subject = config.subject || '品牌介绍';
  for (const i of indexes) {
    const s = pptx.addSlide();
    s.background = { color: model[i].bg };
    for (const it of model[i].items) await addItem(pptx, s, it);
    s.addNotes(slides[i].notes);
  }
  await pptx.writeFile({ fileName: file });
  // 包结构修正：视频页的形状 id 去重、删掉多余的母版登记；逐页 QA 稿不打印结果，出错时照常报错中止
  execFileSync('python3', [path.join(buildDir, 'fix-pptx-package.py'), file], { stdio: ['ignore', report ? 'inherit' : 'ignore', 'inherit'] });
}

await writePptx(path.join(root, `${BASE}.pptx`), slides.map((_, i) => i), true);

// ---------- 全稿预览：15 页以内 5 列，更多页 6 列 ----------
async function contactSheet(files, out) {
  const cols = W === H ? 4 : files.length > 15 ? 6 : 5;
  const tw = W === H ? 400 : 512;
  const th = Math.round((tw * H) / W);
  const gap = 20;
  const rows = Math.ceil(files.length / cols);
  const thumbs = await Promise.all(files.map((f) => sharp(f).resize(tw, th).png().toBuffer()));
  await sharp({ create: { width: cols * tw + (cols + 1) * gap, height: rows * th + (rows + 1) * gap, channels: 3, background: '#DCDAD3' } })
    .composite(thumbs.map((input, i) => ({ input, left: gap + (i % cols) * (tw + gap), top: gap + Math.floor(i / cols) * (th + gap) })))
    .png()
    .toFile(out);
}
await contactSheet(
  slides.map((s) => path.join(slidesDir, s.file)),
  path.join(root, `${BASE}-preview.png`)
);

// ---------- QA：逐页单页 PPTX → Quick Look 渲染，与 HTML 截图比对 ----------
if (QA) {
  fs.rmSync(qaDir, { recursive: true, force: true });
  fs.mkdirSync(qaDir, { recursive: true });
  const decks = [];
  for (const i of slides.keys()) {
    const f = path.join(qaDir, `slide-${pad(i + 1)}.pptx`);
    await writePptx(f, [i]);
    decks.push(f);
  }
  execFileSync('qlmanage', ['-t', '-s', '1600', '-o', qaDir, ...decks], { stdio: 'ignore' });
  const diffs = [];
  for (const [i, s] of slides.entries()) {
    const ql = path.join(qaDir, `slide-${pad(i + 1)}.pptx.png`);
    const a = await sharp(path.join(slidesDir, s.file)).resize(320, Math.round((320 * H) / W)).grayscale().raw().toBuffer();
    const b = await sharp(ql).resize(320, Math.round((320 * H) / W)).grayscale().raw().toBuffer();
    let sum = 0;
    for (let k = 0; k < a.length; k += 1) sum += Math.abs(a[k] - b[k]);
    diffs.push({ slide: i + 1, meanAbsDiff: Math.round((sum / a.length) * 100) / 100 });
  }
  await contactSheet(
    slides.map((_, i) => path.join(qaDir, `slide-${pad(i + 1)}.pptx.png`)),
    path.join(qaDir, 'pptx-quicklook-preview.png')
  );
  fs.writeFileSync(path.join(qaDir, 'diff.json'), JSON.stringify(diffs, null, 2));
  console.log(`qa: ${diffs.map((d) => `${d.slide}:${d.meanAbsDiff}`).join(' ')}`);
}

// ---------- 汇总 ----------
const flagged = layout.filter((s) => s.issues.length);
console.log(`layout issues on ${flagged.length} slide(s)`);
for (const s of flagged) console.log(`  slide ${s.slide}: ${s.issues.slice(0, 8).join(' | ')}`);
const warned = model.map((s, i) => ({ slide: i + 1, w: s.warnings })).filter((s) => s.w.length);
for (const s of warned) console.log(`  slide ${s.slide} warnings: ${s.w.join(' | ')}`);
const total = {};
for (const s of layout) for (const [pt, n] of Object.entries(s.sizes)) total[pt] = (total[pt] || 0) + n;
console.log(`text chars by pt: ${Object.entries(total).sort((a, b) => a[0] - b[0]).map(([pt, n]) => `${pt}pt×${n}`).join(' ')}`);
console.log(`pptx items: ${model.map((s) => s.items.length).join(' ')}`);
console.log('done');
