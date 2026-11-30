// 奈势式册页主题：1080×1080 方形册页，纯白底、冷灰圆角色块拼版、常规字重的双色大标题、粗体数字。
// 中性色取样自参考宣传册；强调色两种来源：品牌自己的主色（deck.config.json → theme.accent），或参考册原本的紫。
// 入口文件：slides.mjs（品牌色）与 slides-ref.mjs（参考紫）；页面登记在 pages.mjs。
// 约定同引擎：图片走 img()（带 data-asset）；一个文本块里只放文字 / <br> / 行内元素；不用渐变、阴影、旋转与元素透明度。
import fs from 'node:fs';
import { PAGES } from './pages.mjs';

const config = JSON.parse(fs.readFileSync(new URL('./deck.config.json', import.meta.url), 'utf8'));

// 中性色：不随强调色变化
const NEUTRAL = {
  bg: '#FFFFFF', // 页面底
  card: '#F6F6F8', // 浅卡片
  ink: '#262626', // 标题、正文与深色卡片
  sub: '#6C6C70', // 次级文字
  mute: '#9C9CA2', // 注释与页脚
  white: '#FFFFFF',
  dim: '#B9B9BE', // 深色卡片上的次级文字
  rule: '#3E3E41', // 深色卡片里的分隔线
  line: '#E6E6EA', // 白底上白卡片的描边
};
// 参考册原色
const REFERENCE = {
  o: '#6854E4', // 强调色
  oh: '#6854E4', // 大标题强调
  ot: '#6854E4', // 小号强调字与编号块
  ol: '#B4B4F4', // 深色卡片上的强调字
  tint: '#F1F0FD', // 强调浅底
  deep: '#3C207C', // 重点卡片
  deepLab: '#B4B4F4', // 重点卡片上的小标签
};

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const toHex = (c) => `#${c.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('')}`.toUpperCase();
const toHsl = (hex) => {
  const [r, g, b] = rgb(hex).map((v) => v / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const d = max - min;
  if (!d) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1));
  const hh = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [(hh * 60 + 360) % 360, s, l];
};
const fromHsl = ([hh, s, l]) => {
  const c = (1 - Math.abs(2 * l - 1)) * s;
  const x = c * (1 - Math.abs(((hh / 60) % 2) - 1));
  const m = l - c / 2;
  const [r, g, b] = hh < 60 ? [c, x, 0] : hh < 120 ? [x, c, 0] : hh < 180 ? [0, c, x] : hh < 240 ? [0, x, c] : hh < 300 ? [x, 0, c] : [c, 0, x];
  return toHex([r, g, b].map((v) => (v + m) * 255));
};
// 同色相、同饱和度，只改明度
const shade = (hex, l) => {
  const [hh, s] = toHsl(hex);
  return fromHsl([hh, s, l]);
};
const lum = (hex) => {
  const [r, g, b] = rgb(hex).map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const contrast = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (hi + 0.05) / (lo + 0.05);
};
// 小号强调字和白字编号块要读得清：保持色相与饱和度，把明度逐步压低，直到与白色的对比度不低于 4.5
const readable = (c) => {
  let out = c;
  for (let l = toHsl(c)[2]; l > 0.15 && contrast(out, '#FFFFFF') < 4.5; l -= 0.01) out = shade(c, l);
  return out;
};
// 由一个品牌主色推出整套强调色
export const paletteOf = (accent) => {
  if (!/^#[0-9a-fA-F]{6}$/.test(accent || '')) throw new Error(`theme.accent 需要 #RRGGBB 形式的品牌主色，当前是 ${JSON.stringify(accent)}`);
  const ot = readable(accent);
  return { o: accent, oh: accent, ot, ol: shade(accent, 0.75), tint: shade(accent, 0.955), deep: ot, deepLab: shade(accent, 0.9) };
};

export const M = 70; // 左右边距
export const CW = 940; // 版心宽

const cssOf = (C) => `
html,body{ background:${C.bg}; }
body{ color:${C.ink}; }
.slide{ background:${C.bg}; color:${C.ink}; }
.foot{ left:${M}px; width:${CW}px; bottom:30px; font-size:13px; line-height:19px; color:${C.mute}; }
.lt{ font-weight:400; }
.sb{ font-weight:600; }
.n{ font-family:"Avenir Next","PingFang SC",sans-serif; font-weight:700; }
.nw{ white-space:nowrap; }
`;

const builderOf = (C) => function buildSlides(h) {
  const { img } = h;
  const brand = h.config.brand || {};
  const logoDark = (brand.logo || {}).dark || (brand.logo || {}).light;

  // 定位文本块
  const t = (text, x, y, w, size, lh, style = '', cls = '') =>
    `<div class="abs ${cls}" style="left:${x}px;top:${y}px;width:${w}px;font-size:${size}px;line-height:${lh}px;${style}">${text}</div>`;
  // 流式文本块（放在卡片里，自上而下排）
  const f = (text, size, lh, style = '', cls = '') => `<div class="${cls}" style="font-size:${size}px;line-height:${lh}px;${style}">${text}</div>`;
  // 圆角卡片：内容自上而下排；写了固定高度，溢出会进版式报告
  const card = (x, y, w, hh, inner, { bg = C.card, pad = '22px 24px', r = 20, extra = '' } = {}) =>
    `<div class="abs" style="left:${x}px;top:${y}px;width:${w}px;height:${hh}px;background:${bg};border-radius:${r}px;padding:${pad};${extra}">${inner}</div>`;
  // 照片：画框与图片同尺寸，圆角由引擎在 PPTX 里烘进图片
  const ph = (name, x, y, w, hh, pos = '50% 50%', r = 20, extra = '') =>
    img(name, `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${hh}px;object-fit:cover;object-position:${pos};border-radius:${r}px`, extra);
  // 深色胶囊：网址、照片上的标注
  const pill = (text, style = '') =>
    `<div class="sb nw" style="height:32px;padding:0 15px;border-radius:16px;background:${C.ink};color:${C.white};font-size:14px;line-height:32px;${style}">${text}</div>`;
  const chip = (text, x, y) =>
    `<div class="abs nw" style="left:${x}px;top:${y}px;height:28px;padding:0 12px;border-radius:14px;background:${C.ink};color:${C.white};font-size:13px;line-height:28px">${text}</div>`;
  // 浅色标签
  const tag = (text, bg = C.white, color = C.ot) =>
    `<div class="sb nw" style="height:30px;padding:0 13px;border-radius:15px;background:${bg};color:${color};font-size:14px;line-height:30px">${text}</div>`;
  // 双色大标题：常规字重；acc 指定第几行用强调色
  const hd = (l1, l2 = '', { y = 136, acc = 2, size = 48, lh = 66 } = {}) =>
    `<h2 class="abs lt nw" style="left:${M}px;top:${y}px;width:${CW}px;font-size:${size}px;line-height:${lh}px;letter-spacing:.01em"><span style="color:${acc === 1 ? C.oh : C.ink}">${l1}</span>${l2 ? `<br><span style="color:${acc === 2 ? C.oh : C.ink}">${l2}</span>` : ''}</h2>`;
  const lead = (text, y, w = 760) => t(text, M, y, w, 18, 31, `color:${C.sub}`);
  // 卡片里的三级文字：小标签、卡片标题、卡片正文
  const lab = (text, color = C.ot) => f(text, 14, 20, `color:${color};letter-spacing:.04em`, 'sb');
  const ct = (text, color = C.ink, mt = 6) => f(text, 21, 30, `color:${color};margin-top:${mt}px`, 'sb');
  const cb = (text, color = C.sub, mt = 8) => f(text, 15, 24, `color:${color};margin-top:${mt}px`);
  // 数字 + 单位 + 说明
  const stat = (num, unit, cap, { color = C.ink, ucolor = C.ot, ccolor = C.sub, size = 44, pre = '' } = {}) =>
    `<div class="nw" style="font-size:${size}px;line-height:${size + 8}px;color:${color}">${pre ? `<span class="sb" style="font-size:${Math.round(size * 0.44)}px">${pre}</span>` : ''}<span class="n">${num}</span><span class="sb" style="font-size:${Math.round(size * 0.44)}px;color:${ucolor}"> ${unit}</span></div>${f(cap, 14, 20, `color:${ccolor};margin-top:4px`)}`;
  // 编号行：编号块 + 标题 + 一行说明
  const row = (x, y, w, hh, no, title, desc = '', { bg = C.card, tc = C.ink, dc = C.sub } = {}) => {
    const top = desc ? (hh - 50) / 2 : (hh - 26) / 2;
    return `<div class="abs" style="left:${x}px;top:${y}px;width:${w}px;height:${hh}px;background:${bg};border-radius:14px">
      <div class="abs n" style="left:16px;top:${(hh - 36) / 2}px;width:36px;height:36px;border-radius:10px;background:${C.ot};color:${C.white};font-size:15px;line-height:36px;text-align:center">${no}</div>
      <div class="abs sb nw" style="left:68px;top:${top}px;font-size:18px;line-height:26px;color:${tc}">${title}</div>
      ${desc ? `<div class="abs" style="left:68px;top:${top + 28}px;width:${w - 88}px;font-size:14px;line-height:22px;color:${dc}">${desc}</div>` : ''}
    </div>`;
  };
  const sec = (text, x, y) => t(text, x, y, 600, 18, 26, '', 'sb nw');
  // 二维码卡片：白底描边，二维码下面一行标题一行说明；id 对应 brand.qr 里的键，门禁会解码核对
  const qrCard = (x, y, id, file, title, text) =>
    `<div class="abs" style="box-sizing:content-box;left:${x}px;top:${y}px;width:174px;height:234px;background:${C.white};border:1px solid ${C.line};border-radius:20px">
      ${img(file, 'position:absolute;left:15px;top:15px;width:144px;height:144px', `data-qr="${id}"`)}
      ${t(title, 0, 169, 174, 15, 22, 'text-align:center', 'sb nw')}
      ${t(text, 0, 195, 174, 13, 19, `text-align:center;color:${C.sub}`, 'nw')}
    </div>`;

  // 页面外壳：Logo 按书页外侧交替（单数页在右、双数页在左）；withPill 为 true 时左上放网址胶囊与口号
  const page = ({ n, file, notes, body, src = '', withPill = false, logo = true }) => {
    const right = n % 2 === 1;
    const lg = logo ? img(logoDark, `position:absolute;top:56px;height:38px;${right ? 'right' : 'left'}:${M}px`) : '';
    const pl = withPill
      ? `<div class="abs" style="left:${M}px;top:59px;display:flex;align-items:center;gap:14px">${brand.site ? pill(brand.site) : ''}<div class="nw" style="font-size:16px;line-height:32px;color:${C.sub}">${brand.tagline || ''}</div></div>`
      : '';
    return { file, notes, html: `<section class="slide">${lg}${pl}${body}${src ? `<div class="foot">${src}</div>` : ''}</section>` };
  };

  const ctx = { ...h, C, M, CW, brand, logoDark, t, f, card, ph, pill, chip, tag, hd, lead, lab, ct, cb, stat, row, sec, qrCard, page };
  return PAGES.flatMap((p) => p(ctx));
};

// name: 'brand' 用 deck.config.json → theme.accent；'reference' 用参考册原本的紫
export const makeTheme = (name) => {
  const accent = name === 'reference' ? REFERENCE : paletteOf((config.theme || {}).accent);
  const C = { ...NEUTRAL, ...accent };
  return { C, css: cssOf(C), buildSlides: builderOf(C) };
};
