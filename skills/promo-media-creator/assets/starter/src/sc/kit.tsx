// Visual kit of the product-promo cut. Tokens are injected per episode from the product's own site
// (timeline.sc.theme, see references/tokens.md); the defaults below are a neutral placeholder palette.
// Motion primitives ported from video-shotcraft (Apache-2.0, https://github.com/Vincentwei1021/video-shotcraft):
// the PageCam layout-scale zoom, DigitRoll and mulberry32. See NOTICE. Everything is a pure function of the frame.
import React from 'react';
import { Easing, Img, interpolate, staticFile } from 'remotion';
import { FONT } from '../layout';

export type Theme = {
  bg: string; panel: string; grid: string; ink: string; body: string; muted: string; line: string;
  primary: string; primaryDeep: string; accent: string; glow: string; alert: string; alertInk: string; capInk: string;
  radius: number; gradient: string;
};
const DEFAULT_THEME: Theme = {
  bg: '#FFFFFF', panel: '#F6F7F9', grid: 'rgba(40,48,60,0.06)', ink: '#1F2933', body: '#52606D', muted: '#8A94A3', line: '#E4E7EB',
  primary: '#2563EB', primaryDeep: '#1D4ED8', accent: '#06B6D4', glow: '#BFDBFE', alert: '#F97316', alertInk: '#C2410C', capInk: '#111827',
  radius: 12, gradient: 'linear-gradient(46deg, #EEF2FF 0%, #BFDBFE 20%, #06B6D4 78%, #2563EB 100%)',
};
// mutable on purpose: applyTheme() runs at the top of every render with the same tokens, so frames stay deterministic
export const T: Theme & { shadow: string; shadowLift: string } = {
  ...DEFAULT_THEME,
  shadow: '0 1px 2px rgba(17,24,39,0.06), 0 12px 32px -10px rgba(17,24,39,0.18)',
  shadowLift: '0 2px 4px rgba(17,24,39,0.06), 0 30px 60px -18px rgba(17,24,39,0.28)',
};
export const applyTheme = (th?: Partial<Theme> | null) => { Object.assign(T, DEFAULT_THEME, th ?? {}); };
const hexA = (hex: string, a: number) => {
  const h = hex.replace('#', '');
  if (h.length !== 6) return hex;
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
};
export const tint = (hex: string, a: number) => hexA(hex, a);

export const SANS = FONT.sans;
export const clamp = { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' } as const;
export const E = {
  pro: Easing.bezier(0, 0, 0.2, 1), // "professional & trustworthy" preset: no overshoot
  inout: Easing.bezier(0.33, 0, 0.15, 1), // PageCam default
  demote: Easing.bezier(0.6, 0, 0.18, 1),
  land: Easing.bezier(0.34, 1.4, 0.44, 1), // landing must overshoot (y1 > 1)
  stack: Easing.bezier(0.45, 0.05, 0.25, 1.12),
  fall: Easing.bezier(0.5, 0, 0.8, 0.75),
  roll: Easing.bezier(0.25, 0.8, 0.25, 1),
  outCubic: Easing.out(Easing.cubic),
};
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const ramp = (t: number, a: number, b: number, ease: (v: number) => number = E.pro) =>
  interpolate(t, [a, b], [0, 1], { ...clamp, easing: ease });

export const mulberry32 = (seed: number) => {
  let a = seed | 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
};

// ---------- stage: light grid with two soft glows in the product's colours ----------
export const Stage: React.FC<{ w: number; h: number; dim?: number; children?: React.ReactNode }> = ({ w, h, dim = 0, children }) => (
  <div style={{ position: 'absolute', inset: 0, width: w, height: h, overflow: 'hidden', background: T.panel }}>
    <div style={{ position: 'absolute', inset: 0,
      backgroundImage: `linear-gradient(${T.grid} 1px, transparent 1px), linear-gradient(90deg, ${T.grid} 1px, transparent 1px)`,
      backgroundSize: '48px 48px', backgroundPosition: '-1px -1px' }} />
    <div style={{ position: 'absolute', left: -w * 0.25, top: -h * 0.2, width: w * 0.9, height: w * 0.9, borderRadius: '50%',
      background: `radial-gradient(circle, ${hexA(T.glow, 0.55)} 0%, ${hexA(T.glow, 0)} 65%)` }} />
    <div style={{ position: 'absolute', right: -w * 0.3, bottom: -h * 0.25, width: w, height: w, borderRadius: '50%',
      background: `radial-gradient(circle, ${hexA(T.accent, 0.16)} 0%, ${hexA(T.accent, 0)} 62%)` }} />
    {dim > 0 ? <div style={{ position: 'absolute', inset: 0, background: hexA(T.capInk, dim) }} /> : null}
    {children}
  </div>
);

// ---------- 2.5D camera over a texture (PageCam generalised to any viewport) ----------
export type Key = { f: number; cx: number; cy: number; zoom: number; rotX?: number; rotY?: number; persp?: number };
export const camAt = (keys: Key[], t: number, ease: (v: number) => number = E.inout) => {
  let a = keys[0], b = keys[keys.length - 1];
  for (let i = 0; i < keys.length - 1; i++) {
    if (t >= keys[i].f && t <= keys[i + 1].f) { a = keys[i]; b = keys[i + 1]; break; }
  }
  const k = a.f === b.f ? 1 : interpolate(t, [a.f, b.f], [0, 1], { ...clamp, easing: ease });
  return {
    cx: lerp(a.cx, b.cx, k), cy: lerp(a.cy, b.cy, k), zoom: lerp(a.zoom, b.zoom, k),
    rotX: lerp(a.rotX ?? 0, b.rotX ?? 0, k), rotY: lerp(a.rotY ?? 0, b.rotY ?? 0, k), persp: lerp(a.persp ?? 1600, b.persp ?? 1600, k),
  };
};
// texture of css size tw×th; (cx,cy) in texture px lands at the viewport centre. CSS `zoom` keeps text sharp under 3D.
export const Cam: React.FC<{ vw: number; vh: number; tw: number; th: number; keys: Key[]; t: number; src?: string;
  children?: React.ReactNode; bg?: string }> = ({ vw, vh, tw, th, keys, t, src, children, bg }) => {
  const c = camAt(keys, t);
  return (
    <div style={{ position: 'absolute', inset: 0, width: vw, height: vh, overflow: 'hidden', perspective: `${c.persp}px`,
      perspectiveOrigin: `${vw / 2}px ${vh / 2}px`, background: bg }}>
      <div style={{ position: 'absolute', left: 0, top: 0, width: tw, height: th, zoom: c.zoom,
        transform: `translate(${vw / 2 / c.zoom - c.cx}px, ${vh / 2 / c.zoom - c.cy}px) rotateX(${c.rotX}deg) rotateY(${c.rotY}deg)`,
        transformOrigin: `${c.cx}px ${c.cy}px`, transformStyle: 'preserve-3d' }}>
        {src ? <Img src={staticFile(src)} style={{ position: 'absolute', left: 0, top: 0, width: tw, height: th }} /> : null}
        {children}
      </div>
    </div>
  );
};
// texture point -> panel point for a flat (unrotated) camera state
export const toScreen = (keys: Key[], t: number, px: number, py: number, vw: number, vh: number) => {
  const c = camAt(keys, t);
  return { x: vw / 2 + (px - c.cx) * c.zoom, y: vh / 2 + (py - c.cy) * c.zoom };
};

// ---------- cursor + click ripple (texture or panel space) ----------
export const Cursor: React.FC<{ x: number; y: number; press?: number; scale?: number }> = ({ x, y, press = 0, scale = 1 }) => (
  <svg width={44 * scale} height={52 * scale} viewBox="0 0 44 52" style={{ position: 'absolute', left: x - 6 * scale, top: y - 4 * scale,
    transform: `scale(${1 - 0.12 * press})`, transformOrigin: '6px 4px', filter: 'drop-shadow(0 6px 10px rgba(0,0,0,0.25))' }}>
    <path d="M6 4 L6 40 L15 31 L22 47 L29 44 L22 28 L35 28 Z" fill="#1C2621" stroke="#FFFFFF" strokeWidth={3} strokeLinejoin="round" />
  </svg>
);
export const Ripple: React.FC<{ x: number; y: number; t: number; color?: string; size?: number }> = ({ x, y, t, color, size = 90 }) => {
  if (t < 0 || t > 18) return null;
  const k = t / 18;
  return <div style={{ position: 'absolute', left: x - size / 2, top: y - size / 2, width: size, height: size, borderRadius: '50%',
    border: `4px solid ${color ?? T.primary}`, transform: `scale(${0.3 + 0.9 * E.outCubic(k)})`, opacity: 1 - k }} />;
};
export const cursorAt = (t: number, pts: number[][]) => {
  if (!pts.length) return { x: -999, y: -999 };
  if (t <= pts[0][0]) return { x: pts[0][1], y: pts[0][2] };
  for (let i = 0; i < pts.length - 1; i++) {
    const [fa, xa, ya] = pts[i], [fb, xb, yb] = pts[i + 1];
    if (t <= fb) { const k = ramp(t, fa, fb, E.inout); return { x: lerp(xa, xb, k), y: lerp(ya, yb, k) }; }
  }
  const l = pts[pts.length - 1];
  return { x: l[1], y: l[2] };
};
export const press = (t: number, at: number) => interpolate(t, [at, at + 2, at + 6], [0, 1, 0], clamp);

// ---------- odometer digits (position-driven: a stepped count never restarts from 0) ----------
const DIGITS = '01234567890123456789';
export const Roll: React.FC<{ pos: number; size: number; color?: string; weight?: number }> = ({ pos, size, color, weight = 800 }) => {
  const lineH = size * 1.12;
  const digits = Math.max(1, String(Math.floor(Math.max(0, pos) + 0.0001)).length, String(Math.ceil(Math.max(0, pos))).length);
  const cols = [];
  for (let d = digits - 1; d >= 0; d--) {
    const unit = 10 ** d;
    const base = Math.floor(pos / unit);
    const frac = d === 0 ? pos - Math.floor(pos) : Math.max(0, (pos % unit) - (unit - 1));
    const v = (base % 10) + frac;
    cols.push(
      <span key={d} style={{ display: 'inline-block', height: lineH, overflow: 'hidden' }}>
        <span style={{ display: 'block', transform: `translateY(${-v * lineH}px)` }}>
          {DIGITS.split('').map((ch, j) => (
            <span key={j} style={{ display: 'block', height: lineH, lineHeight: `${lineH}px`, fontSize: size, fontWeight: weight, color: color ?? T.ink,
              fontFamily: SANS, fontVariantNumeric: 'tabular-nums', textAlign: 'center' }}>{ch}</span>
          ))}
        </span>
      </span>,
    );
  }
  return <span style={{ display: 'inline-flex', verticalAlign: 'bottom' }}>{cols}</span>;
};
export const stepPos = (t: number, cues: number[], dur = 8, start = 0) =>
  start + cues.reduce((s, c) => s + interpolate(t, [c, c + dur], [0, 1], { ...clamp, easing: E.roll }), 0);

// ---------- honesty primitives: nothing the real run has not shown is drawn as done ----------
export const Pending: React.FC<{ text?: string; style?: React.CSSProperties }> = ({ text = '待实测', style }) => (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, padding: '5px 16px', borderRadius: 999,
    border: `2px dashed ${T.alert}`, color: T.alertInk, background: hexA(T.alert, 0.08), fontFamily: SANS, fontWeight: 700,
    letterSpacing: '0.04em', ...style, fontSize: Math.max(28, typeof style?.fontSize === 'number' ? style.fontSize : 28) }}>{text}</span>
);
export const Slot: React.FC<{ size?: number }> = ({ size = 38 }) => (
  <span style={{ display: 'inline-block', width: size, height: size, borderRadius: 999, border: `3px dashed ${T.muted}`, flexShrink: 0 }} />
);
// re-typeset a screenshot's key word that is too small for a phone: white pill + leader to the spot
export const Callout: React.FC<{ x: number; y: number; text: string; ax: number; ay: number; k: number; color?: string }> = ({ x, y, text, ax, ay, k, color }) => {
  const len = Math.hypot(ax - x, ay - y);
  const ang = (Math.atan2(ay - y, ax - x) * 180) / Math.PI;
  return (
    <>
      <div style={{ position: 'absolute', left: x, top: y, width: len * k, height: 3, background: T.primary, transform: `rotate(${ang}deg)`, transformOrigin: '0 50%' }} />
      <div style={{ position: 'absolute', left: ax - 9, top: ay - 9, width: 18, height: 18, borderRadius: 99, background: T.primary, opacity: k, boxShadow: `0 0 0 6px ${hexA(T.primary, 0.2)}` }} />
      <div style={{ position: 'absolute', left: x, top: y, transform: `translate(-50%, -50%) scale(${0.9 + 0.1 * k})`, opacity: k, padding: '12px 26px', borderRadius: 999,
        background: '#fff', border: `2px solid ${T.primary}`, boxShadow: T.shadowLift, fontFamily: SANS, fontWeight: 800, fontSize: 38, color: color ?? T.ink, whiteSpace: 'nowrap' }}>{text}</div>
    </>
  );
};
// source note: top-right under the watermark (split) or at the panel top (full) — never in the caption band
export const SourceTag: React.FC<{ text: string; w: number; h: number }> = ({ text, w, h }) => (
  <div style={{ position: 'absolute', right: 24, top: h < 1000 ? 140 : 22, padding: '5px 14px', borderRadius: 10, background: 'rgba(255,255,255,0.92)',
    border: `1px solid ${T.line}`, color: T.body, fontFamily: SANS, fontWeight: 600, fontSize: 28, maxWidth: w - 48, whiteSpace: 'nowrap' }}>{text}</div>
);
export const Card: React.FC<{ style?: React.CSSProperties; children?: React.ReactNode; lift?: number }> = ({ style, children, lift = 0 }) => (
  <div style={{ position: 'absolute', background: '#fff', borderRadius: T.radius, border: `1px solid ${T.line}`,
    boxShadow: lift > 0.5 ? T.shadowLift : T.shadow, fontFamily: SANS, color: T.ink, ...style }}>{children}</div>
);
// a docs screenshot as a floating UI card (its own grey ground never fills a tall panel)
export const DocImg: React.FC<{ src: string; tw: number; th: number }> = ({ src, tw, th }) => (
  <Img src={staticFile(src)} style={{ position: 'absolute', left: 0, top: 0, width: tw, height: th, borderRadius: 18, border: `1px solid ${T.line}`,
    boxShadow: '0 2px 4px rgba(17,24,39,0.06), 0 40px 80px -24px rgba(17,24,39,0.32)' }} />
);
export const Flash: React.FC<{ t: number; at: number; dur?: number }> = ({ t, at, dur = 5 }) => {
  const o = interpolate(t, [at - 1, at, at + dur], [0, 0.35, 0], clamp); // a soft dissolve, never a full-panel slam
  return o > 0 ? <div style={{ position: 'absolute', inset: 0, background: '#FFFFFF', opacity: o }} /> : null;
};
