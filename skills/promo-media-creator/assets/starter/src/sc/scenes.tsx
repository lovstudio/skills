// Evidence-panel scene library of the product-promo cut. Each scene is a pure function of the shot-local frame `t`
// and reads all copy, coordinates and media from its `p` props (work/promo.json → timeline.sc.scenes[].props).
// Recipes follow video-shotcraft shot cards (named per scene; see references/scene-catalog.md).
// Honesty rule: results only the real run can show are drawn as Slot / Pending, never as done.
/* eslint-disable @typescript-eslint/no-explicit-any */
import React from 'react';
import { Img, OffthreadVideo, interpolate, staticFile } from 'remotion';
import type { Layout } from '../types';
import {
  Callout, Card, Cam, Cursor, DocImg, E, Flash, Pending, Ripple, Roll, SANS, Slot, SourceTag, Stage, T, clamp, cursorAt, lerp,
  mulberry32, press, ramp, stepPos, tint, toScreen,
} from './kit';
import type { Key } from './kit';

export type P = { w: number; h: number; t: number; len: number; layout: Layout; p: any };
const ring = (t: number, at: number, x: number, y: number, size = 70) => <Ripple x={x} y={y} t={t - at} size={size} />;
const rowIn = (k: number) => interpolate(k, [0.4, 0.85], [0, 1], clamp); // row-embed: hidden while it still overlaps the row above

// ===== text-as-mask: a video seen through a giant word; optional takeover zoom into a stroke =====
export const MaskWord: React.FC<P> = ({ w, h, t, len, p }) => {
  const fs = p.size ?? 470;
  const top = p.top ?? 250;
  const takeover = Array.isArray(p.zoomAt);
  const zEnd = Math.min(len - 18, p.zoomEnd ?? len - 18); // keep ≥18 f on the full-frame video
  const zStart = zEnd - 22, inS = zStart - 6;
  const rise = ramp(t, 2, 20, E.outCubic);
  const inhale = takeover ? interpolate(t, [inS, zStart], [1, 0.965], clamp) : 1;
  const zoom = takeover ? inhale * Math.exp(Math.log(46) * Math.pow(ramp(t, zStart, zEnd, (v) => v), 1.8)) : 1;
  const vb = p.videoBox ?? { left: -360, top: -330, width: 2420, height: 1361 };
  const fade = takeover ? 1 - ramp(t, inS - 2, zStart) : 1;
  return (
    <div style={{ position: 'absolute', inset: 0, width: w, height: h, background: '#FFFFFF', isolation: 'isolate', overflow: 'hidden' }}>
      <div style={{ position: 'absolute', left: vb.left - (p.drift ?? 3.8) * t, top: vb.top, width: vb.width, height: vb.height, filter: 'saturate(1.35) contrast(1.08)' }}>
        <OffthreadVideo src={staticFile(p.video)} muted style={{ width: vb.width, height: vb.height }} />
      </div>
      <div style={{ position: 'absolute', inset: 0, background: tint(T.accent, 0.16), mixBlendMode: 'multiply' }} />
      {/* white stage with a black word; screen blend keeps white and shows the video through black. The stage is padded with a
          same-colour spread so the inhale (scale < 1) never exposes the video at the panel edges. */}
      <div style={{ position: 'absolute', inset: 0, background: '#FFFFFF', mixBlendMode: 'screen', boxShadow: '0 0 0 900px #FFFFFF',
        transform: `scale(${zoom})`, transformOrigin: takeover ? `${p.zoomAt[0]}px ${p.zoomAt[1]}px` : '50% 50%' }}>
        <div style={{ position: 'absolute', left: 0, right: 0, top: top + (1 - rise) * 0.38 * fs, textAlign: 'center', fontFamily: SANS, fontWeight: 900,
          fontSize: fs, lineHeight: 1, color: '#000000', letterSpacing: p.tracking ?? -22, opacity: rise, filter: `blur(${(1 - rise) * 18}px)`, whiteSpace: 'nowrap' }}>{p.word}</div>
      </div>
      {p.eyebrow ? <div style={{ position: 'absolute', left: 0, right: 0, top: top - 82, textAlign: 'center', fontFamily: SANS, fontWeight: 700, fontSize: 44,
        color: T.ink, letterSpacing: '0.24em', opacity: ramp(t, 6, 18) * fade }}>{p.eyebrow}</div> : null}
      {p.sub ? <div style={{ position: 'absolute', left: 0, right: 0, top: top + fs * 1.08, textAlign: 'center', fontFamily: SANS, fontWeight: 600,
        fontSize: 34, color: T.body, letterSpacing: '0.12em', opacity: ramp(t, 16, 28) * fade }}>{p.sub}</div> : null}
    </div>
  );
};

// ===== list-stack-press: up to six cards stack up on an accelerating beat, the counter steps on every landing =====
export const StackList: React.FC<P> = ({ w, h, t, p }) => {
  const items: string[][] = p.items ?? [];
  const gaps = [10, 9, 8, 7, 6, 6, 5, 5];
  const cues = items.map((_, i) => 6 + gaps.slice(0, i).reduce((a, b) => a + b, 0));
  const fly = 16;
  const lands = cues.map((c) => c + fly);
  const last = lands[lands.length - 1] ?? 0;
  const pos = stepPos(t, lands, 8);
  const ant = interpolate(t, [0, 3, 7], [1, 0.96, 1], clamp);
  const pressOf = (i: number) => lands.reduce((s, l, j) => (j > i ? s + interpolate(t, [l, l + 4, l + 8], [0, 6, 0], clamp) : s), 0);
  const glazeX = interpolate(t, [last + 1, last + 13], [-500, 1500], clamp);
  const step = Math.min(146, (h - 330) / Math.max(1, items.length));
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', left: 70, top: 70, display: 'flex', alignItems: 'flex-end', gap: 18, transform: `scale(${ant})`, transformOrigin: 'left bottom' }}>
        <Roll pos={pos} size={190} color={T.primary} weight={900} />
        <div style={{ fontFamily: SANS, fontWeight: 900, fontSize: 76, color: T.ink, paddingBottom: 28, letterSpacing: '0.04em' }}>{p.unit}</div>
      </div>
      {items.map(([a, b], i) => {
        if (t < cues[i]) return null;
        const k = ramp(t, cues[i], cues[i] + fly, E.stack);
        const y = 290 + i * step + (1 - k) * 640 + pressOf(i);
        const hl = ramp(t, lands[i] + 3, lands[i] + 10);
        return (
          <Card key={i} lift={1 - k} style={{ left: 70, top: y, width: w - 140, height: step - 18, overflow: 'hidden',
            transform: `rotate(${(i % 2 ? 2 : -2) * (1 - k)}deg) scale(${lerp(1.06, 1, k)})`, display: 'flex', alignItems: 'center', gap: 28, padding: '0 34px' }}>
            <div style={{ width: 72, height: 72, borderRadius: 999, background: T.primary, color: '#fff', fontWeight: 900, fontSize: 32,
              display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{String(i + 1).padStart(2, '0')}</div>
            <div style={{ position: 'relative', fontWeight: 900, fontSize: 50, color: T.ink, whiteSpace: 'nowrap' }}>
              <span style={{ position: 'absolute', left: -6, right: -6, bottom: 4, height: 18, borderRadius: 4, background: tint(T.primary, 0.28),
                transform: `scaleX(${hl})`, transformOrigin: 'left', mixBlendMode: 'multiply' }} />
              <span style={{ position: 'relative' }}>{a}</span>
            </div>
            <div style={{ fontWeight: 600, fontSize: 34, color: T.body, whiteSpace: 'nowrap' }}>{b}</div>
            <div style={{ position: 'absolute', top: -60, left: glazeX - 70, width: 360, height: 260, transform: 'rotate(14deg)',
              background: 'linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.85) 50%, rgba(255,255,255,0) 100%)', mixBlendMode: 'soft-light' }} />
          </Card>
        );
      })}
    </Stage>
  );
};

// ===== texture camera: one or more phases of PageCam over real product media (site art, docs screenshots, captures) =====
// phase: { from, src, tw, th, keys, float?, cursor?, clicks?, rings?, dim?, box?, callout?, chip?, window?, source? }
const Phase: React.FC<{ w: number; h: number; t: number; ph: any }> = ({ w, h, t, ph }) => {
  const keys: Key[] = ph.keys;
  const c = cursorAt(t, ph.cursor ?? []);
  const clicks: number[][] = ph.clicks ?? []; // [at, x, y] in texture px
  const pr = clicks.reduce((s, k) => s + press(t, k[0]), 0);
  const win = ph.window ? ramp(t, ph.window.from, ph.window.from + 18, E.pro) : 0;
  const typed = ph.window ? Math.max(0, Math.min(ph.window.text.length, Math.floor((t - ph.window.from - 12) / 1.6))) : 0;
  const co = ph.callout;
  const a = co ? toScreen(keys, t, co.ax, co.ay, w, h) : null;
  return (
    <>
      <Cam vw={w} vh={h} tw={ph.tw} th={ph.th} t={t} src={ph.float ? undefined : ph.src} keys={keys} bg={ph.bg}>
        {ph.float ? <DocImg src={ph.src} tw={ph.tw} th={ph.th} /> : null}
        {ph.dim ? <div style={{ position: 'absolute', left: ph.dim.box[0], top: ph.dim.box[1], width: ph.dim.box[2], height: ph.dim.box[3], borderRadius: 22,
          background: 'rgba(236,239,238,0.72)', opacity: ramp(t, ph.dim.at, ph.dim.at + 9) }} /> : null}
        {ph.box ? (() => { const k = ramp(t, ph.box.at, ph.box.at + 10, E.land); return (
          <div style={{ position: 'absolute', left: ph.box.rect[0], top: ph.box.rect[1], width: ph.box.rect[2], height: ph.box.rect[3], borderRadius: 12,
            border: `5px solid ${T.primary}`, opacity: k, transform: `scale(${lerp(1.12, 1, k)})`, boxShadow: `0 0 0 6px ${tint(T.primary, 0.15)}` }} />); })() : null}
        {ph.cursor ? <Cursor x={c.x} y={c.y} press={pr} scale={ph.cursorScale ?? 0.9} /> : null}
        {clicks.map((k, i) => <React.Fragment key={i}>{ring(t, k[0], k[1], k[2])}</React.Fragment>)}
        {(ph.rings ?? []).map((k: number[], i: number) => <React.Fragment key={`r${i}`}>{ring(t, k[0], k[1], k[2])}</React.Fragment>)}
      </Cam>
      {co && a ? <Callout x={w / 2} y={co.y ?? 680} ax={a.x} ay={a.y} k={ramp(t, co.at, co.at + 8, E.pro)} text={co.text} color={co.alert ? T.alertInk : undefined} /> : null}
      {ph.chip ? <div style={{ position: 'absolute', left: 0, right: 0, top: ph.chip.y ?? 720, display: 'flex', justifyContent: 'center', opacity: ramp(t, ph.chip.at, ph.chip.at + 10) }}>
        <span style={{ padding: '14px 34px', borderRadius: 999, background: T.ink, color: '#fff', fontFamily: SANS, fontWeight: 800, fontSize: 38 }}>{ph.chip.text}</span>
      </div> : null}
      {ph.window ? (
        <>
          <div style={{ position: 'absolute', inset: 0, background: tint(T.panel, 0.55), opacity: win }} />
          <Card lift={1 - win} style={{ left: 60, top: lerp(h + 40, 360, win), width: w - 120, height: 420, overflow: 'hidden' }}>
            <div style={{ height: 64, display: 'flex', alignItems: 'center', gap: 12, padding: '0 24px', borderBottom: `1px solid ${T.line}`, background: '#FAFBFA' }}>
              {['#F87171', '#FBBF24', '#34D399'].map((c2) => <span key={c2} style={{ width: 16, height: 16, borderRadius: 99, background: c2 }} />)}
              <span style={{ marginLeft: 14, fontSize: 28, fontWeight: 600, color: T.muted }}>{ph.window.title}</span>
              <span style={{ marginLeft: 'auto', fontSize: 28, fontWeight: 700, color: T.muted, border: `1px solid ${T.line}`, borderRadius: 8, padding: '2px 10px' }}>示意</span>
            </div>
            <div style={{ padding: '30px 34px', display: 'flex', flexDirection: 'column', gap: 22 }}>
              <span style={{ alignSelf: 'flex-start', padding: '6px 18px', borderRadius: 999, background: tint(T.primary, 0.12), color: T.primaryDeep, fontSize: 28, fontWeight: 800 }}>{ph.window.label}</span>
              <div style={{ minHeight: 190, borderRadius: 14, border: `2px solid ${T.primary}`, padding: '22px 26px', fontSize: 42, fontWeight: 700, lineHeight: 1.45, color: T.ink }}>
                {ph.window.text.slice(0, typed)}
                <span style={{ display: 'inline-block', width: 4, height: 46, background: T.primary, marginLeft: 4, verticalAlign: 'middle',
                  opacity: Math.floor(t / 8) % 2 === 0 || typed < ph.window.text.length ? 1 : 0 }} />
              </div>
            </div>
          </Card>
        </>
      ) : null}
      {ph.source ? <SourceTag text={ph.source} w={w} h={h} /> : null}
    </>
  );
};
export const TexCam: React.FC<P> = ({ w, h, t, p }) => {
  const phases: any[] = p.phases ?? [];
  let cur = phases[0];
  for (const ph of phases) if (t >= (ph.from ?? 0)) cur = ph;
  return (
    <Stage w={w} h={h}>
      {cur ? <Phase w={w} h={h} t={t} ph={cur} /> : null}
      {phases.slice(1).map((ph, i) => <Flash key={i} t={t} at={ph.from} />)}
    </Stage>
  );
};

// ===== ClipCard + row-embed checklist: a product clip above, unchecked result slots below =====
export const ClipChecklist: React.FC<P> = ({ w, h, t, p }) => {
  const rows: string[] = p.rows ?? [];
  const cues = rows.map((_, i) => 20 + [0, 11, 20, 28, 35][i]);
  return (
    <Stage w={w} h={h}>
      <Card style={{ left: 60, top: 130, width: w - 120, height: 430, overflow: 'hidden', background: p.clipBg ?? '#E9EDF0' }}>
        <OffthreadVideo src={staticFile(p.video)} muted style={{ position: 'absolute', left: -60, top: -50, width: w, height: w * 0.5625 }} />
        {p.videoNote ? <div style={{ position: 'absolute', left: 22, top: 18, fontSize: 28, fontWeight: 700, color: T.muted }}>{p.videoNote}</div> : null}
      </Card>
      <Card style={{ left: 60, top: 580, width: w - 120, height: 270, padding: '18px 30px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', height: 44 }}>
          <span style={{ fontSize: 30, fontWeight: 800 }}>{p.title}</span>
          <Pending text={p.pending ?? '待实测'} style={{ padding: '3px 12px' }} />
        </div>
        {rows.map((b, i) => {
          if (t < cues[i]) return null;
          const k = ramp(t, cues[i], cues[i] + 12, E.fall);
          const seam = interpolate(t, [cues[i] + 12, cues[i] + 17, cues[i] + 25], [0, 1, 0], clamp);
          return (
            <div key={b} style={{ position: 'absolute', left: 30, right: 30, top: 74 + i * 62, height: 56, display: 'flex', alignItems: 'center', gap: 18,
              transform: `perspective(900px) translateY(${-120 * (1 - k)}px) rotateX(${16 * (1 - k)}deg) scale(${lerp(1.06, 1, k)})`, opacity: rowIn(k),
              fontSize: 34, fontWeight: 700, color: T.ink, borderBottom: `1px solid ${T.line}` }}>
              <Slot size={36} />{b}
              <div style={{ position: 'absolute', left: '50%', bottom: -1, height: 2, width: 880 * seam, transform: 'translateX(-50%)', background: T.primary, boxShadow: `0 0 7px ${T.primary}`, opacity: seam }} />
            </div>
          );
        })}
      </Card>
    </Stage>
  );
};

// ===== outline-word-fill: a hollow word lands (11 f), the ring closes in after it, then a one-frame hard fill =====
const outline = (px: number) => Array.from({ length: 16 }, (_, i) => { const a = (i / 16) * Math.PI * 2; return `${(px * Math.cos(a)).toFixed(2)}px ${(px * Math.sin(a)).toFixed(2)}px 0 ${T.ink}`; }).join(', ');
export const OutlineWord: React.FC<P> = ({ w, h, t, p }) => {
  const k = ramp(t, 4, 15, E.outCubic);
  const ck = ramp(t, 16, 60, E.outCubic);
  const filled = t >= (p.fillAt ?? 62);
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', left: w / 2 - 320, top: 430 - 320, width: 640, height: 640, borderRadius: '50%',
        border: `3px dashed ${T.primary}`, opacity: 0.85 * ck, transform: `scale(${lerp(2.8, 1, ck)}) rotate(${t * 0.5}deg)` }} />
      {/* hollow = fill in the stage colour + a 16-way ink shadow: a stroke would draw the variable font's overlapping contours */}
      <div style={{ position: 'absolute', left: 0, right: 0, top: 430 - (p.size ?? 280) * 0.54, textAlign: 'center', fontFamily: SANS, fontWeight: 500, fontSize: p.size ?? 280,
        lineHeight: 1.05, color: filled ? T.ink : T.panel, textShadow: filled ? 'none' : outline(3), transform: `scale(${lerp(3.2, 1, k)})`, opacity: Math.min(1, k * 2), whiteSpace: 'nowrap' }}>{p.word}</div>
      <div style={{ position: 'absolute', left: 0, right: 0, top: 790, display: 'flex', justifyContent: 'center', gap: 16, alignItems: 'center', opacity: ramp(t, (p.fillAt ?? 62), (p.fillAt ?? 62) + 8) }}>
        <span style={{ fontFamily: SANS, fontWeight: 800, fontSize: 44, color: T.ink, letterSpacing: '0.06em' }}>{p.label}</span>
        <Pending text={p.pending ?? '待实测'} />
      </div>
    </Stage>
  );
};

// ===== timeline-travel: three ticks with accelerate-then-brake travel; a texture card and unchecked rows after the brake =====
export const TimeTravel: React.FC<P> = ({ w, h, t, p }) => {
  const ticks: string[][] = p.ticks ?? [];
  const tx = ticks.map((_, i) => 300 + i * 1000);
  const camK = ramp(t, 6, 66, (v) => (v < 0.5 ? 16 * v ** 5 : 1 - (-2 * v + 2) ** 5 / 2));
  const camX = lerp(tx[0], tx[tx.length - 1], camK);
  const nightIdx = p.night ?? -1;
  const night = nightIdx >= 0 ? interpolate(camX, [tx[0], tx[nightIdx], tx[tx.length - 1]], [0, 0.42, 0], clamp) : 0;
  const card = ramp(t, 70, 84, E.pro);
  const rows: string[] = p.rows ?? [];
  return (
    <Stage w={w} h={h} dim={night}>
      <div style={{ position: 'absolute', left: 0, top: 0, width: tx[tx.length - 1] + 400, height: 560, transform: `translateX(${w / 2 - camX}px)` }}>
        <div style={{ position: 'absolute', left: 0, right: 0, top: 380, height: 4, background: T.line }} />
        {tx.map((x, i) => {
          const near = 1 - Math.min(1, Math.abs(camX - x) / 420);
          const k = i === tx.length - 1 ? ramp(t, 60, 72, E.land) : Math.max(near, 0.45);
          return (
            <div key={i} style={{ position: 'absolute', left: x - 170, top: 160, width: 340, textAlign: 'center' }}>
              <div style={{ margin: '0 auto', width: 330, padding: '28px 0', borderRadius: 20, background: '#fff', boxShadow: T.shadow,
                transform: `translateY(${(1 - k) * 30}px) scale(${0.9 + 0.1 * k})`, opacity: 0.4 + 0.6 * k }}>
                <div style={{ fontFamily: SANS, fontSize: 70, fontWeight: 900, color: T.ink }}>{ticks[i][0]}</div>
                <div style={{ fontFamily: SANS, fontSize: 36, fontWeight: 700, color: T.body, marginTop: 8 }}>{ticks[i][1]}</div>
              </div>
              <div style={{ margin: '28px auto 0', width: 28, height: 28, borderRadius: 99, background: i === nightIdx ? T.muted : T.primary, border: '6px solid #fff', boxShadow: T.shadow }} />
            </div>
          );
        })}
      </div>
      {p.card ? (
        <div style={{ position: 'absolute', left: 60, top: 560, width: w - 120, height: 268, borderRadius: 22, overflow: 'hidden', background: '#fff', boxShadow: T.shadowLift,
          opacity: card, transform: `translateY(${(1 - card) * 120}px)` }}>
          <div style={{ position: 'absolute', left: -p.card.crop[0] * p.card.scale, top: -p.card.crop[1] * p.card.scale, width: p.card.tw * p.card.scale, height: p.card.th * p.card.scale }}>
            <Img src={staticFile(p.card.src)} style={{ width: p.card.tw * p.card.scale, height: p.card.th * p.card.scale }} />
          </div>
        </div>
      ) : null}
      <Card style={{ left: 60, top: 860, width: w - 120, height: 290, padding: '20px 30px', opacity: card }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ fontSize: 32, fontWeight: 800 }}>{p.checkTitle}</span>
          <Pending style={{ padding: '3px 12px' }} />
        </div>
        {rows.map((r, i) => {
          const c0 = 88 + i * 9;
          const k = ramp(t, c0, c0 + 12, E.fall);
          return t < c0 ? null : (
            <div key={r} style={{ position: 'absolute', left: 30, right: 30, top: 80 + i * 66, height: 58, display: 'flex', alignItems: 'center', gap: 18,
              fontSize: 36, fontWeight: 700, transform: `perspective(900px) translateY(${-100 * (1 - k)}px) rotateX(${16 * (1 - k)}deg)`, opacity: rowIn(k), borderBottom: `1px solid ${T.line}` }}>
              <Slot size={38} />{r}{p.rowNote ? <span style={{ marginLeft: 'auto', fontSize: 30, color: T.muted }}>{p.rowNote}</span> : null}
            </div>
          );
        })}
      </Card>
    </Stage>
  );
};

// ===== research-card-stack-scroll: N paper cards fly in on an accelerating beat, only the top one is legible =====
export const CardStack: React.FC<P> = ({ w, h, t, p }) => {
  const N = Math.max(1, p.count ?? 10);
  const cues = Array.from({ length: N }, (_, i) => 4 + i * 4.2 - ((i * (i - 1)) / 2) * (2.3 / Math.max(1, N - 2)));
  const lands = cues.map((c) => c + 10);
  const pos = stepPos(t, lands, 5);
  const rnd = mulberry32(N);
  const widths = Array.from({ length: 9 }, () => 0.55 + 0.4 * rnd());
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', left: 64, top: 230 }}>
        <Roll pos={pos} size={230} color={T.primary} weight={900} />
        <div style={{ fontFamily: SANS, fontWeight: 900, fontSize: 64, color: T.ink, marginTop: -6 }}>{p.unit}</div>
        {p.note ? <div style={{ fontFamily: SANS, fontWeight: 600, fontSize: 36, color: T.body, marginTop: 14, opacity: ramp(t, lands[N - 1] - 8, lands[N - 1] + 4) }}>{p.note}</div> : null}
      </div>
      {cues.map((c, i) => {
        if (t < c) return null;
        const k = ramp(t, c, c + 10, E.outCubic);
        const top = i === N - 1 || t < cues[i + 1] + 4;
        const squash = interpolate(t, [c + 10, c + 11, c + 13], [1, 0.985, 1], clamp);
        return (
          <div key={i} style={{ position: 'absolute', left: 600 - i * 1.6, top: 210 - i * 2.4, width: 400, height: 560, borderRadius: 14, background: '#fff',
            border: `1px solid ${T.line}`, boxShadow: i > N - 4 ? T.shadow : 'none',
            transform: `translate(${(1 - k) * 520}px, ${(1 - k) * 640}px) rotate(${(1 - k) * 8 + ((i % 3) - 1) * 0.8}deg) scaleY(${squash})`,
            filter: top ? 'none' : 'blur(0.6px)', padding: '34px 30px', fontFamily: SANS }}>
            {top ? (
              <>
                <div style={{ fontSize: 28, fontWeight: 700, color: T.primaryDeep }}>{p.cardLabel ?? ''} {String(i + 1).padStart(2, '0')} / {N}</div>
                <div style={{ marginTop: 14, height: 30, width: '82%', borderRadius: 6, background: T.ink, opacity: 0.85 }} />
                {widths.map((ww, j) => <div key={j} style={{ marginTop: 20, height: 14, width: `${ww * 100}%`, borderRadius: 4, background: '#DDE3E0' }} />)}
              </>
            ) : null}
          </div>
        );
      })}
    </Stage>
  );
};

// ===== glass-pill-dictation-typing: the warm light dies down as the words fill in =====
export const GlassType: React.FC<P> = ({ w, h, t, p }) => {
  const text: string = p.text ?? '';
  const pop = ramp(t, 2, 18, E.pro);
  const n = Math.max(0, Math.min(text.length, Math.floor((t - 20) / 2.2)));
  const glow = 1 - n / Math.max(1, text.length);
  return (
    <Stage w={w} h={h}>
      {p.label ? <div style={{ position: 'absolute', left: 0, right: 0, top: 280, textAlign: 'center', fontFamily: SANS, fontWeight: 700, fontSize: 36, color: T.muted,
        letterSpacing: '0.2em', opacity: ramp(t, 4, 14) }}>{p.label}</div> : null}
      <div style={{ position: 'absolute', left: 50, top: 350, width: w - 100, height: 180, borderRadius: 999, overflow: 'hidden',
        background: 'rgba(255,255,255,0.62)', backdropFilter: 'blur(14px)', border: '2px solid rgba(255,255,255,0.95)', boxShadow: T.shadowLift,
        transform: `scale(${lerp(1.25, 1, pop)})`, opacity: Math.min(1, pop * 2), display: 'flex', alignItems: 'center', padding: '0 56px' }}>
        <div style={{ position: 'absolute', inset: 0, background: `linear-gradient(90deg, ${tint(T.accent, 0)} 0%, ${tint(T.accent, 0.3 * glow * pop)} 100%)` }} />
        <span style={{ position: 'relative', fontFamily: SANS, fontWeight: 800, fontSize: p.fontSize ?? 56, color: T.ink, whiteSpace: 'nowrap' }}>
          {text.slice(0, n)}
          <span style={{ display: 'inline-block', width: 5, height: 62, background: T.primary, marginLeft: 6, verticalAlign: 'middle',
            opacity: n < text.length || Math.floor(t / 9) % 2 === 0 ? 1 : 0 }} />
        </span>
      </div>
      {(p.chips ?? []).length ? <div style={{ position: 'absolute', left: 0, right: 0, top: 600, display: 'flex', justifyContent: 'center', gap: 18, opacity: ramp(t, 60, 72) }}>
        {(p.chips as string[]).map((s) => <span key={s} style={{ padding: '10px 26px', borderRadius: 999, background: '#fff', border: `1px solid ${T.line}`, fontFamily: SANS, fontWeight: 700, fontSize: 32, color: T.body }}>{s}</span>)}
      </div> : null}
    </Stage>
  );
};

// ===== chart-live-moves oscilloscope-stream: an illustrative curve writing in, labelled as such =====
export const ChartStream: React.FC<P> = ({ w, h, t, p }) => {
  const rnd = mulberry32(p.seed ?? 17);
  const N = 120;
  const dir = p.shape === 'rise' ? -1 : 1;
  const pts = Array.from({ length: N }, (_, i) => {
    const x = i / (N - 1);
    const base = dir > 0 ? 0.12 + 0.78 * Math.exp(-3.4 * x) : 0.9 - 0.78 * Math.exp(-3.4 * x);
    return { x, y: base + 0.05 * (rnd() - 0.5) * (1 - 0.6 * x) };
  });
  const head = ramp(t, 8, 72, (v) => v);
  const cw = w - 260, ch = 470, ox = 110, oy = 320;
  const shown = pts.filter((q) => q.x <= head);
  const d = shown.map((q, i) => `${i ? 'L' : 'M'}${ox + q.x * cw},${oy + (1 - q.y) * ch}`).join(' ');
  const last = shown[shown.length - 1];
  return (
    <Stage w={w} h={h}>
      <Card style={{ left: 50, top: 150, width: w - 100, height: 690 }}>
        <div style={{ position: 'absolute', left: 36, top: 26, fontSize: 40, fontWeight: 900 }}>{p.title}</div>
        <Pending text={p.pending ?? '示意曲线 · 待实测'} style={{ position: 'absolute', right: 30, top: 26, padding: '3px 12px' }} />
      </Card>
      <svg width={w} height={h} style={{ position: 'absolute', left: 0, top: 0 }}>
        <line x1={ox} y1={oy - 10} x2={ox} y2={oy + ch} stroke={T.line} strokeWidth={3} />
        <line x1={ox} y1={oy + ch} x2={ox + cw + 20} y2={oy + ch} stroke={T.line} strokeWidth={3} />
        {[0.25, 0.5, 0.75].map((g) => <line key={g} x1={ox} x2={ox + cw} y1={oy + g * ch} y2={oy + g * ch} stroke={T.grid} strokeWidth={2} />)}
        <text x={ox - 14} y={oy - 24} fontFamily={SANS} fontWeight={700} fontSize={30} fill={T.muted}>{p.yLabel}</text>
        <text x={ox + cw + 20} y={oy + ch + 44} fontFamily={SANS} fontWeight={700} fontSize={30} fill={T.muted} textAnchor="end">{p.xLabel}</text>
        {shown.length > 1 ? <path d={d} fill="none" stroke={T.primary} strokeWidth={6} strokeLinejoin="round" strokeLinecap="round" /> : null}
        {last && t < 76 ? <circle cx={ox + last.x * cw} cy={oy + (1 - last.y) * ch} r={11} fill="#fff" stroke={T.primary} strokeWidth={5} /> : null}
      </svg>
    </Stage>
  );
};

// ===== document-typewriter-reveal / scanline-annotate-focus: a sample document with grey placeholder lines =====
const docLines = () => { const rnd = mulberry32(18); return Array.from({ length: 10 }, (_, i) => (i === 4 ? 0.42 : 0.62 + 0.36 * rnd())); };
const DocWindow: React.FC<{ w: number; reveal: number; title: string; pending: string; scale?: number; children?: React.ReactNode }> = ({ w, reveal, title, pending, scale = 1, children }) => {
  const lines = docLines();
  const per = 1 / lines.length;
  return (
    <div style={{ position: 'absolute', left: 60, top: 90, width: w - 120, height: 1000, transform: `scale(${scale})`, transformOrigin: '50% 30%' }}>
      <Card style={{ left: 0, top: 0, width: w - 120, height: 1000, overflow: 'hidden' }}>
        <div style={{ height: 70, display: 'flex', alignItems: 'center', gap: 12, padding: '0 28px', borderBottom: `1px solid ${T.line}`, background: '#FAFBFA' }}>
          {['#F87171', '#FBBF24', '#34D399'].map((c) => <span key={c} style={{ width: 16, height: 16, borderRadius: 99, background: c }} />)}
          <span style={{ marginLeft: 12, fontSize: 28, fontWeight: 700, color: T.muted }}>{title}</span>
          <Pending text={pending} style={{ marginLeft: 'auto', padding: '2px 12px' }} />
        </div>
        <div style={{ position: 'absolute', left: 50, top: 130, right: 50 }}>
          {lines.map((ww, i) => {
            const k = Math.max(0, Math.min(1, (reveal - i * per) / per));
            return (
              <div key={i} style={{ position: 'relative', height: 26, marginBottom: 46 + (i === 4 ? 70 : 0), width: `${ww * 100}%` }}>
                <div style={{ height: 26, width: `${k * 100}%`, borderRadius: 6, background: '#D5DCD9' }} />
                {k > 0 && k < 1 ? <div style={{ position: 'absolute', left: `${k * 100}%`, top: -8, width: 5, height: 42, background: T.primary }} /> : null}
              </div>
            );
          })}
        </div>
        {children}
      </Card>
    </div>
  );
};
export const DocWrite: React.FC<P> = ({ w, h, t, p }) => (
  <Stage w={w} h={h}>
    <DocWindow w={w} title={p.title} pending={p.pending ?? '实测样例待替换'} reveal={ramp(t, 4, 60, (v) => v)} scale={lerp(1.08, 1, ramp(t, 0, 66, E.inout))} />
  </Stage>
);
const BLOCK_Y = [[118, 262], [498, 642]];
export const DocReview: React.FC<P> = ({ w, h, t, p }) => {
  const scanY = lerp(90, 1000, ramp(t, 6, 66, (v) => v));
  const blocks: string[] = p.blocks ?? [];
  return (
    <Stage w={w} h={h}>
      <DocWindow w={w} title={p.title} pending={p.pending ?? '实测样例待替换'} reveal={1}>
        {blocks.slice(0, 2).map((text, i) => {
          const [y0, y1] = BLOCK_Y[i];
          const at = 6 + ((y1 - 90) / 910) * 60;
          if (t < at) return null;
          const k = ramp(t, at, at + 10, E.land);
          const col = T.accent;
          const corner = (s: React.CSSProperties) => <div style={{ position: 'absolute', width: 34, height: 34, ...s }} />;
          return (
            <div key={i} style={{ position: 'absolute', left: 30, right: 30, top: y0, height: y1 - y0, transform: `scale(${lerp(1.12, 1, k)})`, opacity: Math.min(1, k * 2) }}>
              <div style={{ position: 'absolute', inset: 0, background: tint(T.accent, 0.06), borderRadius: 10 }} />
              {corner({ left: 0, top: 0, borderLeft: `6px solid ${col}`, borderTop: `6px solid ${col}` })}
              {corner({ right: 0, top: 0, borderRight: `6px solid ${col}`, borderTop: `6px solid ${col}` })}
              {corner({ left: 0, bottom: 0, borderLeft: `6px solid ${col}`, borderBottom: `6px solid ${col}` })}
              {corner({ right: 0, bottom: 0, borderRight: `6px solid ${col}`, borderBottom: `6px solid ${col}` })}
              <div style={{ position: 'absolute', right: 20, bottom: -36, padding: '8px 22px', borderRadius: 999, background: col, color: '#fff', fontFamily: SANS, fontWeight: 800, fontSize: 32 }}>{text}</div>
            </div>
          );
        })}
        {t < 72 ? <div style={{ position: 'absolute', left: 0, right: 0, top: scanY - 90, height: 90,
          background: `linear-gradient(to bottom, ${tint(T.accent, 0)} 0%, ${tint(T.accent, 0.16)} 100%)`, borderBottom: `3px solid ${T.accent}` }} /> : null}
      </DocWindow>
    </Stage>
  );
};

// ===== gradient-word-sweep: one selling word charges up (no trailing light), then a cropped product image with highlights =====
export const ChargeWord: React.FC<P> = ({ w, h, t, p }) => {
  const sweep = ramp(t, 8, 26, (v) => v);
  const away = p.image ? ramp(t, 46, 60, E.demote) : 0;
  const list = ramp(t, 54, 74, E.pro);
  const im = p.image;
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', left: 0, right: 0, top: 210, textAlign: 'center', opacity: 1 - away, transform: `translateY(${-160 * away}px) scale(${1 - 0.6 * away})` }}>
        {p.eyebrow ? <div style={{ fontFamily: SANS, fontWeight: 800, fontSize: 42, color: T.primaryDeep, letterSpacing: '0.16em', opacity: ramp(t, 2, 10) }}>{p.eyebrow}</div> : null}
        <div style={{ position: 'relative', display: 'inline-block', marginTop: 18, fontFamily: SANS, fontWeight: 900, fontSize: p.size ?? 180, lineHeight: 1.1, letterSpacing: '0.04em' }}>
          <span style={{ color: T.ink, opacity: 0.2 }}>{p.word}</span>
          <span style={{ position: 'absolute', left: 0, top: 0, whiteSpace: 'nowrap', backgroundImage: `linear-gradient(90deg, ${T.accent} 0%, ${T.primary} 55%, ${T.primaryDeep} 100%)`,
            WebkitBackgroundClip: 'text', backgroundClip: 'text', color: 'transparent', clipPath: `inset(0 ${100 - sweep * 100}% 0 0)`,
            filter: `drop-shadow(0 0 ${18 * ramp(t, 20, 34)}px ${tint(T.accent, 0.35)})` }}>{p.word}</span>
        </div>
      </div>
      {im ? (
        <Card lift={1 - list} style={{ left: (w - 560) / 2, top: lerp(h + 20, 232, list), width: 560, height: 610, overflow: 'hidden' }}>
          <div style={{ height: 66, display: 'flex', alignItems: 'center', padding: '0 26px', borderBottom: `1px solid ${T.line}`, background: '#FAFBFA', fontSize: 28, fontWeight: 800, color: T.ink }}>{im.header}</div>
          <div style={{ position: 'relative', margin: '8px 0 0 40px', width: 480, height: 520, overflow: 'hidden' }}>
            <div style={{ position: 'absolute', left: -im.crop[0] * im.scale, top: -im.crop[1] * im.scale }}>
              <Img src={staticFile(im.src)} style={{ width: im.w * im.scale, height: im.h * im.scale }} />
            </div>
            {(im.boxes ?? []).map((b: number[], i: number) => {
              const k = ramp(t, 80 + i * 6, 90 + i * 6, E.land);
              return <div key={i} style={{ position: 'absolute', left: (b[0] - im.crop[0]) * im.scale, top: (b[1] - im.crop[1]) * im.scale - 4, width: b[2] * im.scale, height: b[3] * im.scale,
                border: `5px solid ${T.primary}`, borderRadius: 10, opacity: k, transform: `scale(${lerp(1.15, 1, k)})`, boxShadow: `0 0 0 6px ${tint(T.primary, 0.16)}` }} />;
            })}
          </div>
        </Card>
      ) : null}
      {im && list > 0 && im.source ? <SourceTag text={im.source} w={w} h={h} /> : null}
    </Stage>
  );
};

// ===== a form whose fields come from the product docs: a stepper rolls, a node card clones, then submit =====
type NodeState = 'run' | 'stop' | 'idle' | 'sent';
const NodeCard: React.FC<{ x: number; y: number; title: string; role?: string; state?: NodeState; style?: React.CSSProperties; w?: number; hh?: number; labels?: Record<string, string> }> = ({ x, y, title, role, state = 'run', style, w = 440, hh = 300, labels }) => {
  const look: Record<NodeState, { fg: string; bg: string; dot: string; cell: string; edge: string; dashed: boolean }> = {
    run: { fg: T.primaryDeep, bg: tint(T.primary, 0.12), dot: T.primary, cell: tint(T.primary, 0.22), edge: tint(T.primary, 0.5), dashed: false },
    stop: { fg: T.alertInk, bg: tint(T.alert, 0.12), dot: T.alert, cell: '#E5E7EB', edge: '#D1D5DB', dashed: false },
    idle: { fg: T.muted, bg: 'rgba(138,146,157,0.12)', dot: T.muted, cell: 'transparent', edge: '#D1D5DB', dashed: true },
    sent: { fg: T.ink, bg: 'rgba(56,65,60,0.08)', dot: T.ink, cell: 'transparent', edge: '#D1D5DB', dashed: true },
  };
  const L = look[state];
  const text = { run: '运行中', stop: '已停止', idle: '待发起', sent: '已提交', ...(labels ?? {}) }[state];
  return (
    <Card style={{ left: x, top: y, width: w, height: hh, padding: '24px 28px', ...style }}>
      <div style={{ fontSize: 38, fontWeight: 900, color: state === 'stop' ? T.muted : T.ink }}>{title}</div>
      {role ? <div style={{ fontSize: 28, fontWeight: 600, color: T.muted, marginTop: 4 }}>{role}</div> : null}
      <div style={{ marginTop: 18, display: 'inline-flex', alignItems: 'center', gap: 10, padding: '6px 16px', borderRadius: 999, background: L.bg, color: L.fg, fontSize: 28, fontWeight: 800 }}>
        <span style={{ width: 14, height: 14, borderRadius: 99, background: L.dot }} />{text}
      </div>
      <div style={{ position: 'absolute', left: 28, right: 28, bottom: 26, display: 'flex', gap: 12 }}>
        {[0, 1, 2, 3].map((g) => <div key={g} style={{ flex: 1, height: 40, borderRadius: 8, background: L.cell, border: `2px ${L.dashed ? 'dashed' : 'solid'} ${L.edge}` }} />)}
      </div>
    </Card>
  );
};
export const FormRoll: React.FC<P> = ({ w, h, t, p }) => {
  const fields: string[][] = p.fields ?? [];
  const rowY = (i: number) => 150 + 86 + i * 72;
  const ri = p.roll?.row ?? fields.length;
  const plus = { x: w - 140, y: rowY(ri) + 36 };
  const button = { x: w - 186, y: 150 + 400 - 57 }; // centre of the submit button (card right/bottom insets 36/24)
  const clickPlus = p.clickPlus ?? 58, clickGo = p.clickGo ?? 104;
  const c = cursorAt(t, [[30, 700, 760], [clickPlus - 4, plus.x, plus.y], [clickPlus + 14, plus.x, plus.y + 14], [clickGo - 6, button.x, button.y]]);
  const roll = interpolate(t, [clickPlus + 4, clickPlus + 12], [p.roll?.from ?? 0, p.roll?.to ?? 1], { ...clamp, easing: E.roll });
  const count = interpolate(t, [clickPlus + 8, clickPlus + 16], [p.counter?.from ?? 1, p.counter?.to ?? 2], { ...clamp, easing: E.roll });
  const split = ramp(t, clickPlus + 8, clickPlus + 28, E.land);
  const go = interpolate(t, [clickGo, clickGo + 3, clickGo + 10], [1, 0.94, 1], clamp);
  const ns: NodeState = t >= clickGo + 2 ? 'sent' : 'idle';
  return (
    <Stage w={w} h={h}>
      <Card style={{ left: 50, top: 150, width: w - 100, height: 400 }}>
        <div style={{ position: 'absolute', left: 36, top: 24, fontSize: 38, fontWeight: 900 }}>{p.title}</div>
        {[...fields, ...(p.roll ? [[p.roll.key, p.roll.prefix]] : [])].map(([k, v], i) => (
          <div key={i} style={{ position: 'absolute', left: 36, right: 36, top: 86 + i * 72, height: 72, display: 'flex', alignItems: 'center', borderBottom: `1px solid ${T.line}` }}>
            <span style={{ width: 190, fontSize: 30, fontWeight: 600, color: T.muted }}>{k}</span>
            <span style={{ fontSize: 34, fontWeight: 800, color: T.ink, display: 'flex', alignItems: 'center', gap: 10 }}>
              {v}{p.roll && i === fields.length ? <Roll pos={roll} size={34} color={T.primaryDeep} weight={900} /> : null}
            </span>
          </div>
        ))}
        {p.roll ? <span style={{ position: 'absolute', left: plus.x - 50 - 24, top: plus.y - 150 - 24, width: 48, height: 48, borderRadius: 10, border: `2px solid ${T.line}`,
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontSize: 34, color: T.ink, transform: `scale(${1 - 0.1 * press(t, clickPlus)})` }}>＋</span> : null}
        <div style={{ position: 'absolute', right: 36, bottom: 24, padding: '14px 34px', borderRadius: 10, background: T.primary, color: '#fff', fontSize: 32, fontWeight: 800, transform: `scale(${go})` }}>{p.button ?? '提交'}</div>
      </Card>
      {p.counter ? <div style={{ position: 'absolute', left: 60, top: 600, display: 'flex', alignItems: 'flex-end', gap: 8 }}>
        <span style={{ fontFamily: SANS, fontWeight: 800, fontSize: 40, color: T.muted, paddingBottom: 26 }}>{p.counter.label}</span>
        <Roll pos={count} size={170} color={T.primary} weight={900} />
      </div> : null}
      {p.node ? <>
        <NodeCard x={lerp(560, 300, split)} y={590} w={340} hh={250} title={p.node.cloneTitle} role={p.node.cloneRole} state={ns} style={{ opacity: split }} />
        <NodeCard x={lerp(560, 690, split)} y={590} w={340} hh={250} title={p.node.title} role={p.node.role} state={ns} />
      </> : null}
      <Cursor x={c.x} y={c.y} press={press(t, clickPlus) + press(t, clickGo)} scale={0.8} />
      {ring(t, clickPlus, plus.x, plus.y)}
      {ring(t, clickGo, button.x, button.y)}
      {p.source ? <SourceTag text={p.source} w={w} h={h} /> : null}
    </Stage>
  );
};

// ===== typewriter error-retype in a terminal: one value is backspaced and retyped; the outcome stays pending =====
export const Retype: React.FC<P> = ({ w, h, t, p }) => {
  const val = t < 30 ? p.before : t < 40 ? '' : p.after;
  const run = ramp(t, 58, 70, E.land);
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', left: 50, top: 170, width: w - 100, height: 360, borderRadius: 16, background: '#1C2621', boxShadow: T.shadowLift, overflow: 'hidden' }}>
        <div style={{ height: 56, display: 'flex', alignItems: 'center', gap: 10, padding: '0 22px', background: '#24302A' }}>
          {['#F87171', '#FBBF24', '#34D399'].map((c) => <span key={c} style={{ width: 14, height: 14, borderRadius: 99, background: c }} />)}
          <span style={{ marginLeft: 12, fontFamily: SANS, fontSize: 28, fontWeight: 600, color: '#9FB3A9' }}>{p.title}</span>
          <span style={{ marginLeft: 'auto', fontFamily: SANS, fontSize: 28, fontWeight: 700, color: '#9FB3A9', border: '1px solid #3B4A42', borderRadius: 8, padding: '2px 10px' }}>示意</span>
        </div>
        <div style={{ padding: '60px 40px', fontFamily: 'Menlo, monospace', fontSize: p.fontSize ?? 48, color: '#E6F4EE', whiteSpace: 'nowrap' }}>
          <span style={{ color: '#3DDC97' }}>$ </span>{p.prefix}
          <span style={{ position: 'relative', color: val === p.after ? '#3DDC97' : '#E6F4EE', fontWeight: 700 }}>
            {val}
            <span style={{ display: 'inline-block', width: 4, height: 52, background: '#3DDC97', verticalAlign: 'middle', opacity: t > 18 && t < 52 ? 1 : 0 }} />
            {t > 18 && t < 52 ? <span style={{ position: 'absolute', left: -6, top: -58, padding: '2px 12px', borderRadius: 8, background: T.primary, color: '#fff', fontFamily: SANS, fontSize: 28, fontWeight: 800 }}>{p.agent ?? 'AI'}</span> : null}
          </span>
          {p.suffix}
        </div>
      </div>
      {p.status ? <div style={{ position: 'absolute', left: 0, right: 0, top: 620, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 16, opacity: run, transform: `scale(${lerp(0.8, 1, run)})` }}>
        <span style={{ fontFamily: SANS, fontWeight: 800, fontSize: 44, color: T.ink }}>{p.status}</span>
        <Pending />
      </div> : null}
    </Stage>
  );
};

// ===== two or more tracks of the same run, all equal length: results are pending, no implied ratio =====
export const TrackCompare: React.FC<P> = ({ w, h, t, p }) => {
  const tracks: string[][] = p.tracks ?? [];
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', left: 60, top: 110, fontFamily: SANS, fontWeight: 900, fontSize: 56, color: T.ink, opacity: ramp(t, 0, 10) }}>{p.title}</div>
      {tracks.map(([a, b], i) => {
        const k = ramp(t, 10 + i * 8, 26 + i * 8, E.pro);
        return (
          <Card key={a} style={{ left: 60, top: 270 + i * 330, width: w - 120, height: 280, padding: '30px 36px', opacity: k, transform: `translateY(${(1 - k) * 60}px)` }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 18 }}>
              <span style={{ fontSize: 50, fontWeight: 900 }}>{a}</span>
              <span style={{ fontSize: 30, fontWeight: 600, color: T.muted }}>{b}</span>
            </div>
            <div style={{ position: 'relative', marginTop: 34, height: 56, borderRadius: 12, border: `3px dashed ${T.line}`, overflow: 'hidden' }}>
              <div style={{ position: 'absolute', inset: 0, backgroundImage: `repeating-linear-gradient(115deg, ${tint(T.primary, 0.16)} 0 18px, ${tint(T.primary, 0.04)} 18px 36px)`, backgroundPosition: `${t * 2.4}px 0` }} />
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginTop: 24 }}>
              <span style={{ fontSize: 32, fontWeight: 700, color: T.body }}>{p.metric ?? '结果'}</span>
              <Pending />
            </div>
          </Card>
        );
      })}
      {p.note ? <div style={{ position: 'absolute', left: 0, right: 0, top: 960, textAlign: 'center', fontFamily: SANS, fontWeight: 600, fontSize: 32, color: T.muted, opacity: ramp(t, 50, 62) }}>{p.note}</div> : null}
    </Stage>
  );
};

// ===== wall-reveal bento-light-up (light-ground variant): tiles light up in place on an accelerating cascade, readings empty =====
export const Bento: React.FC<P> = ({ w, h, t, p }) => {
  const groups: string[][] = p.groups ?? [['A', ''], ['B', '']];
  const per = Math.min(4, p.tiles ?? 4);
  const tiles = Array.from({ length: groups.length * per }, (_, i) => i);
  const tw = 215, th = 230, gx = 20;
  const gaps = [8, 7, 6, 5, 5, 4, 4, 4, 4];
  const at = (i: number) => 18 + gaps.slice(0, i).reduce((a, b) => a + b, 0);
  const pos = (i: number) => {
    const g = Math.floor(i / per), j = i % per;
    return { x: 50 + g * 500 + (j % 2) * (tw + gx), y: 270 + Math.floor(j / 2) * (th + gx) };
  };
  return (
    <Stage w={w} h={h}>
      {groups.map(([a, b], n) => (
        <div key={n} style={{ position: 'absolute', left: 50 + n * 500, top: 186, fontFamily: SANS, fontWeight: 900, fontSize: 40, color: T.ink, opacity: ramp(t, 4, 14) }}>
          {a}<span style={{ fontSize: 28, color: T.muted, fontWeight: 600, marginLeft: 12 }}>{b}</span>
        </div>
      ))}
      {tiles.map((i) => {
        const q = pos(i);
        const draw = ramp(t, at(i), at(i) + 8, (v) => v);
        const pop = ramp(t, at(i) + 6, at(i) + 14, E.land);
        return (
          <div key={i} style={{ position: 'absolute', left: q.x, top: q.y, width: tw, height: th }}>
            <div style={{ position: 'absolute', inset: 0, borderRadius: 14, border: `2px dashed ${T.line}`, opacity: 1 - pop }} />
            <div style={{ position: 'absolute', inset: 0, borderRadius: 14, background: '#fff', boxShadow: T.shadow, opacity: pop, padding: '20px 20px', fontFamily: SANS }}>
              <div style={{ fontSize: 32, fontWeight: 900, color: T.ink }}>{p.tileLabel ?? '单元'} {i % per}</div>
              <div style={{ marginTop: 16, fontSize: 28, fontWeight: 600, color: T.muted }}>{p.metric ?? '读数'}</div>
              <div style={{ marginTop: 14, height: 70, borderRadius: 10, border: `2px dashed ${T.line}`, backgroundImage: `repeating-linear-gradient(115deg, ${tint(T.primary, 0.12)} 0 10px, ${tint(T.primary, 0.03)} 10px 20px)` }} />
            </div>
            {draw > 0 && draw < 1 ? (
              <svg width={tw} height={th} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
                <rect x={1} y={1} width={tw - 2} height={th - 2} rx={14} fill="none" stroke={T.accent} strokeWidth={5} pathLength={100}
                  strokeDasharray="22 78" strokeDashoffset={-draw * 100 + 22} style={{ filter: `drop-shadow(0 0 6px ${T.accent})` }} />
                <rect x={1} y={1} width={tw - 2} height={th - 2} rx={14} fill="none" stroke={T.primary} strokeWidth={1.5} pathLength={100} strokeDasharray={`${draw * 100} 100`} />
              </svg>
            ) : null}
          </div>
        );
      })}
      <Pending text={p.pending ?? '读数 · 待实测'} style={{ position: 'absolute', left: 50, top: 785, opacity: ramp(t, 18, 26) }} />
    </Stage>
  );
};

// ===== tear-streak glitch-displace on one card (the author's own action, not a result), it goes dark =====
const STRIPS = 16;
export const TearCards: React.FC<P> = ({ w, h, t, p }) => {
  const cards: string[][] = p.cards ?? [];
  const target = p.target ?? 1;
  const env = t < 34 ? 0 : t < 40 ? ramp(t, 34, 40, E.outCubic) : t < 46 ? 1 : 1 - ramp(t, 46, 56, (v) => v);
  const pre = t >= 28 && t < 31 ? 1 : 0;
  const stopped = t >= 46;
  const rnd = mulberry32(26);
  const amp = Array.from({ length: STRIPS }, () => { const r = rnd(); return r < 0.2 ? 0 : r < 0.5 ? 1 : 0.35; });
  const dir = Array.from({ length: STRIPS }, () => (rnd() < 0.5 ? -1 : 1));
  const punch = interpolate(t, [46, 47, 52], [1, 1.016, 1], clamp);
  const cw = 450, ch = 380, cy = 300;
  const xs = [60, 570];
  const tc = (state: NodeState) => <NodeCard x={0} y={0} w={cw} hh={ch} title={cards[target][0]} role={cards[target][1]} state={state} />;
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', inset: 0, transform: `scale(${punch})` }}>
        {cards.map(([a, b], i) => i === target ? null : <NodeCard key={i} x={xs[i]} y={cy} w={cw} hh={ch} title={a} role={b} />)}
        <div style={{ position: 'absolute', left: xs[target], top: cy, width: cw, height: ch }}>
          {env === 0 && !pre ? tc(stopped ? 'stop' : 'run') : Array.from({ length: STRIPS }, (_, i) => {
            const sh = ch / STRIPS;
            const dx = pre ? (i === 5 ? 12 : i === 11 ? -12 : 0) : dir[i] * 70 * Math.pow(amp[i], 0.6) * env * (0.6 + 0.4 * Math.sin(t * 1.7 + i));
            const clip = `inset(${i * sh}px 0 ${ch - (i + 1) * sh}px 0)`;
            return (
              <React.Fragment key={i}>
                <div style={{ position: 'absolute', inset: 0, clipPath: clip, transform: `translateX(${dx}px)` }}>{tc(stopped ? 'stop' : 'run')}</div>
                {Math.abs(dx) > 25 ? <div style={{ position: 'absolute', inset: 0, clipPath: clip, transform: `translateX(${dx + 12}px)`, mixBlendMode: 'multiply', opacity: 0.5,
                  filter: 'sepia(1) hue-rotate(-30deg) saturate(4)' }}>{tc('run')}</div> : null}
              </React.Fragment>
            );
          })}
        </div>
      </div>
      {stopped && p.label ? <div style={{ position: 'absolute', left: xs[target], top: cy + ch + 34, width: cw, textAlign: 'center', fontFamily: SANS, fontWeight: 800, fontSize: 34,
        color: T.alertInk, opacity: ramp(t, 52, 60) }}>{p.label}</div> : null}
    </Stage>
  );
};

// ===== fui-hud reticle-lock-on: a reticle flies in and locks on the target card; the finding stays pending =====
export const LockOn: React.FC<P> = ({ w, h, t, p }) => {
  const cards: string[][] = p.cards ?? [];
  const target = p.target ?? 1;
  const cw = 450, ch = 380, cy = 300;
  const xs = [60, 570];
  const fly = ramp(t, 6, 18, E.outCubic);
  const sc = interpolate(t, [18, 22, 26], [1, 0.94, 1], clamp);
  const lock = t >= 22;
  const flash = interpolate(t, [22, 23, 28, 34], [0, 0.55, 0.28, 0], clamp);
  const pad = 26, L = 60, col = T.alert;
  const corner = (s: React.CSSProperties) => <div style={{ position: 'absolute', width: L, height: L, ...s }} />;
  return (
    <Stage w={w} h={h}>
      {cards.map(([a, b], i) => <NodeCard key={i} x={xs[i]} y={cy} w={cw} hh={ch} title={a} role={b} state={i === target ? 'stop' : 'run'} style={{ opacity: lock && i !== target ? 0.55 : 1 }} />)}
      <div style={{ position: 'absolute', left: xs[target], top: cy, width: cw, height: ch, borderRadius: T.radius, background: '#fff', opacity: flash }} />
      <div style={{ position: 'absolute', left: xs[target] - pad + (1 - fly) * 1100, top: cy - pad, width: cw + 2 * pad, height: ch + 2 * pad, transform: `scale(${sc})`, opacity: fly }}>
        {corner({ left: 0, top: 0, borderLeft: `7px solid ${col}`, borderTop: `7px solid ${col}` })}
        {corner({ right: 0, top: 0, borderRight: `7px solid ${col}`, borderTop: `7px solid ${col}` })}
        {corner({ left: 0, bottom: 0, borderLeft: `7px solid ${col}`, borderBottom: `7px solid ${col}` })}
        {corner({ right: 0, bottom: 0, borderRight: `7px solid ${col}`, borderBottom: `7px solid ${col}` })}
      </div>
      {lock ? <div style={{ position: 'absolute', left: 60, right: 60, top: cy + ch + 50, display: 'flex', justifyContent: 'center', gap: 16, alignItems: 'center',
        transform: `scale(${interpolate(t, [22, 26], [0.9, 1], clamp)})` }}>
        <span style={{ padding: '12px 28px', borderRadius: 999, background: T.alert, color: '#fff', fontFamily: SANS, fontWeight: 800, fontSize: 36 }}>{p.label}</span>
        <Pending text={p.pending ?? '原因 · 待实测'} />
      </div> : null}
    </Stage>
  );
};

// ===== row-embed results table: rows drop into their slots on an accelerating beat; the result column is pending =====
export const RowTable: React.FC<P> = ({ w, h, t, p }) => {
  const rows: string[][] = p.rows ?? [];
  const cues = [10, 20, 29, 37, 44, 50, 55, 60].slice(0, rows.length);
  const camY = lerp(0, -18, ramp(t, 0, 100, E.inout));
  const rh = Math.min(158, 950 / Math.max(1, rows.length));
  return (
    <Stage w={w} h={h}>
      <div style={{ position: 'absolute', inset: 0, transform: `translateY(${camY}px) scale(${lerp(1, 1.025, ramp(t, 0, 100, E.inout))})`, transformOrigin: '50% 40%' }}>
        <Card style={{ left: 50, top: 70, width: w - 100, height: 1060, overflow: 'hidden' }}>
          <div style={{ height: 110, display: 'flex', alignItems: 'center', padding: '0 36px', borderBottom: `1px solid ${T.line}`, background: '#FAFBFA' }}>
            <span style={{ fontSize: 44, fontWeight: 900 }}>{p.title}</span>
            <span style={{ marginLeft: 'auto', fontSize: 30, fontWeight: 700, color: T.muted }}>{p.column ?? '结果'}</span>
          </div>
          {rows.map(([a, b], i) => {
            const k = ramp(t, cues[i], cues[i] + 12, E.fall);
            const seam = interpolate(t, [cues[i] + 12, cues[i] + 17, cues[i] + 25], [0, 1, 0], clamp);
            return (
              <div key={i} style={{ position: 'absolute', left: 0, right: 0, top: 110 + i * rh, height: rh }}>
                <div style={{ position: 'absolute', inset: '14px 24px', border: `2px dashed ${T.line}`, borderRadius: 12, opacity: 1 - k }} />
                {t >= cues[i] ? (
                  <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', gap: 22, padding: '0 36px', borderBottom: `1px solid ${T.line}`,
                    transform: `perspective(900px) translateY(${-120 * (1 - k)}px) rotateX(${16 * (1 - k)}deg) scale(${lerp(1.06, 1, k)})`, opacity: rowIn(k), background: '#fff' }}>
                    <span style={{ width: 60, height: 60, borderRadius: 99, background: T.primary, color: '#fff', fontWeight: 900, fontSize: 28, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{String(i + 1).padStart(2, '0')}</span>
                    <span style={{ fontSize: 40, fontWeight: 900 }}>{a}</span>
                    <span style={{ fontSize: 28, fontWeight: 600, color: T.muted }}>{b}</span>
                    <Pending style={{ marginLeft: 'auto', padding: '4px 14px' }} />
                    <div style={{ position: 'absolute', left: '50%', bottom: 0, height: 2, width: 900 * seam, transform: 'translateX(-50%)', background: T.primary, boxShadow: `0 0 7px ${T.primary}`, opacity: seam }} />
                  </div>
                ) : null}
              </div>
            );
          })}
        </Card>
      </div>
    </Stage>
  );
};

// ===== outro-group-photo-launch: the film's props fly in around the product wordmark, crane + stage light + dust =====
// props: { kind: 'tex' (src, tw, th, crop:[x,y,w,h]) | 'chip' (text) | 'stat' (value, unit) | 'power' | 'pair' | 'reticle', x, y, r }
const GroupProp: React.FC<{ q: any }> = ({ q }) => {
  const box: React.CSSProperties = { width: 250, height: 150, borderRadius: 16, background: '#fff', boxShadow: T.shadowLift, border: `1px solid ${T.line}`,
    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10, fontFamily: SANS, fontWeight: 800, fontSize: 30, color: T.ink, overflow: 'hidden', position: 'relative' };
  if (q.kind === 'tex') {
    const s = 250 / q.crop[2];
    return <div style={box}><div style={{ position: 'absolute', left: -q.crop[0] * s, top: -q.crop[1] * s, width: q.tw * s, height: q.th * s }}><Img src={staticFile(q.src)} style={{ width: q.tw * s, height: q.th * s }} /></div></div>;
  }
  if (q.kind === 'power') return <div style={{ ...box, width: 150, borderRadius: 999 }}><svg width={70} height={70} viewBox="0 0 24 24"><path d="M12 3v9M6.3 6.8a8 8 0 1 0 11.4 0" fill="none" stroke={T.primary} strokeWidth={2.4} strokeLinecap="round" /></svg></div>;
  if (q.kind === 'chip') return <div style={{ ...box, width: 230 }}><span style={{ padding: '10px 22px', borderRadius: 10, border: `2px solid ${T.primary}`, color: T.primaryDeep, fontSize: 30 }}>{q.text}</span></div>;
  if (q.kind === 'stat') return <div style={{ ...box, width: 170, height: 200, flexDirection: 'column' }}><span style={{ fontSize: 64, color: T.primary, fontWeight: 900 }}>{q.value}</span><span style={{ fontSize: 28, color: T.muted }}>{q.unit}</span></div>;
  if (q.kind === 'pair') return <div style={{ ...box, width: 230 }}>{[0, 1].map((i) => <div key={i} style={{ width: 86, height: 86, borderRadius: 14, background: tint(T.primary, 0.18), border: `3px solid ${T.primary}` }} />)}</div>;
  return <div style={{ ...box, width: 170 }}><div style={{ width: 90, height: 90, border: `6px solid ${T.alert}`, borderRadius: 10,
    clipPath: 'polygon(0 0,35% 0,35% 12%,65% 12%,65% 0,100% 0,100% 35%,88% 35%,88% 65%,100% 65%,100% 100%,65% 100%,65% 88%,35% 88%,35% 100%,0 100%,0 65%,12% 65%,12% 35%,0 35%)' }} /></div>;
};
export const GroupPhoto: React.FC<P> = ({ w, h, t, p }) => {
  const crane = ramp(t, 0, 40, E.inout);
  const push = ramp(t, 40, 144, E.inout);
  const word: string = p.word ?? '';
  const stage = interpolate(t, [42, 50, 58], [0, 0.5, 0.25], clamp);
  const dim = ramp(t, 42, 50);
  const rnd = mulberry32(32);
  const dust = Array.from({ length: 20 }, () => ({ x: rnd() * w, y: 120 + rnd() * 720, s: 2.4 + rnd() * 1.8, ph: rnd() * 6.28, o: 0.35 + rnd() * 0.35 }));
  const rule = ramp(t, 56, 66, E.pro);
  const props: any[] = p.props ?? [];
  return (
    <div style={{ position: 'absolute', inset: 0, width: w, height: h, background: '#FFFFFF', overflow: 'hidden' }}>
      {p.video ? <div style={{ position: 'absolute', left: -700, top: 330, width: 2420, height: 1361, opacity: 0.85 }}>
        <OffthreadVideo src={staticFile(p.video)} muted style={{ width: 2420, height: 1361 }} /></div> : null}
      <div style={{ position: 'absolute', inset: 0, background: 'linear-gradient(to bottom, rgba(255,255,255,0.92) 0%, rgba(255,255,255,0.55) 60%, rgba(255,255,255,0.1) 100%)' }} />
      <div style={{ position: 'absolute', inset: 0, transform: `perspective(1400px) rotateX(${4 * (1 - crane)}deg) scale(${lerp(1.06, 1, crane) + 0.035 * push})`, transformOrigin: '50% 60%' }}>
        <div style={{ position: 'absolute', left: w / 2 - 420, top: 230, width: 840, height: 560, borderRadius: '50%',
          background: `radial-gradient(ellipse, rgba(255,255,255,0.95) 0%, ${tint(T.glow, 0.45)} 45%, rgba(255,255,255,0) 72%)`, opacity: stage * 2 }} />
        {props.map((q, i) => {
          const c = 4 + i * 3;
          if (t < c) return null;
          const k = ramp(t, c, c + 12, E.land);
          const sx = q.x < w / 2 ? -480 : 480, sy = q.y < 450 ? -380 : 380;
          return (
            <div key={i} style={{ position: 'absolute', left: q.x, top: q.y, transform: `translate(-50%, -50%) translate(${(1 - k) * sx}px, ${(1 - k) * sy}px) rotate(${(q.r ?? 0) * (2 - k)}deg) scale(${lerp(1.12, 1, k)})`,
              opacity: 1 - 0.12 * dim, filter: `saturate(${1 - 0.08 * dim})` }}><GroupProp q={q} /></div>
          );
        })}
        {dust.map((d, i) => <div key={i} style={{ position: 'absolute', left: d.x, top: d.y, width: d.s * 2, height: d.s * 2, borderRadius: 99, background: i % 3 ? T.glow : '#F5C77E',
          boxShadow: `0 0 ${d.s * 3}px ${i % 3 ? tint(T.accent, 0.6) : 'rgba(245,199,126,0.7)'}`, opacity: ramp(t, 20, 34) * d.o * (0.7 + 0.3 * Math.sin(t / 6 + d.ph)) }} />)}
        <div style={{ position: 'absolute', left: 0, right: 0, top: 360, textAlign: 'center', whiteSpace: 'nowrap' }}>
          {[...word].map((c, i) => {
            const k = ramp(t, 30 + i * 1.8, 38 + i * 1.8, E.land);
            return <span key={i} style={{ display: 'inline-block', fontFamily: SANS, fontWeight: 900, fontSize: p.size ?? 120, color: T.ink, letterSpacing: '0.06em', transform: `translateY(${(1 - k) * -40}px) scale(${lerp(1.3, 1, k)})`, opacity: k }}>{c}</span>;
          })}
          {p.accent ? <span style={{ display: 'inline-block', marginLeft: 22, fontFamily: SANS, fontWeight: 900, fontSize: p.size ?? 120, backgroundImage: T.gradient, WebkitBackgroundClip: 'text',
            backgroundClip: 'text', color: 'transparent', transform: `scale(${lerp(1.4, 1, ramp(t, 40, 48, E.land))})`, opacity: ramp(t, 40, 44) }}>{p.accent}</span> : null}
        </div>
        <div style={{ position: 'absolute', left: w / 2 - 300 * rule, top: 530, width: 600 * rule, height: 3, background: T.primary, borderRadius: 2 }} />
        {p.line ? <div style={{ position: 'absolute', left: 0, right: 0, top: 556, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 18,
          opacity: ramp(t, 58, 68), transform: `translateY(${(1 - ramp(t, 58, 68, E.pro)) * 16}px)` }}>
          <span style={{ fontFamily: SANS, fontWeight: 800, fontSize: 50, color: T.primaryDeep, letterSpacing: '0.08em' }}>{p.line}</span>
          {p.pending ? <Pending text={p.pending} /> : null}
        </div> : null}
      </div>
    </div>
  );
};

// ===== fallback: the base koubo still (a split/broll line the promo spec did not map) with a slow push =====
export const Still: React.FC<P> = ({ w, h, t, len, p }) => (
  <Stage w={w} h={h}>
    <Img src={staticFile(p.src)} style={{ position: 'absolute', inset: 0, width: w, height: h, objectFit: p.fit ?? 'cover', transform: `scale(${1 + 0.06 * (t / Math.max(1, len))})` }} />
  </Stage>
);

export const SCENES: Record<string, React.FC<P>> = {
  maskWord: MaskWord, stackList: StackList, texCam: TexCam, clipChecklist: ClipChecklist, outlineWord: OutlineWord, timeTravel: TimeTravel,
  cardStack: CardStack, glassType: GlassType, chartStream: ChartStream, docWrite: DocWrite, docReview: DocReview, chargeWord: ChargeWord,
  formRoll: FormRoll, retype: Retype, trackCompare: TrackCompare, bento: Bento, tearCards: TearCards, lockOn: LockOn, rowTable: RowTable,
  groupPhoto: GroupPhoto, still: Still,
};
