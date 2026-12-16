// Product-promo shell: the talking-head layout of the koubo short (split / face / broll, captions on the seam) re-skinned with
// the product's own tokens, live scene components in the evidence panel, chapter titles that demote to a section label
// (shotcraft title-demote-to-label) and the shared brand outro. Driven by timeline.sc (scripts/make_timeline.py).
import React from 'react';
import { AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, interpolate, staticFile, useCurrentFrame } from 'remotion';
import { BADGE_Y, BROLL_FULL, CAPTION_Y, H, SAFE, SPLIT, W, outlined } from '../layout';
import { useFonts } from '../fonts';
import type { Caption, Layout, Timeline } from '../types';
import { LogoSting } from '../LogoSting';
import { E, SANS, T, applyTheme, clamp, ramp, tint } from './kit';
import type { Theme } from './kit';
import { SCENES } from './scenes';

export type ScScene = { id: string; line: string; layout: Layout; from: number; to: number; scene: string; props?: Record<string, unknown>;
  callout?: string | null; topBand?: boolean };
export type ScChapter = { line: string; from: number; to: number; demoteAt: number; labelUntil: number; n: string; no: string; title: string;
  sub: string; panel: boolean };
export type ScSpec = { schema: string; theme?: Partial<Theme>; scenes: ScScene[]; chapters: ScChapter[]; logo?: string | null;
  badge?: string | null; presenterNote?: string | null };

const panelOf = (layout: Layout) => (layout === 'split'
  ? { top: SPLIT.brollTop, h: SPLIT.brollBottom - SPLIT.brollTop }
  : { top: BROLL_FULL.top, h: BROLL_FULL.bottom - BROLL_FULL.top });

// ---------- presenter: real footage once recorded; before that a placeholder portrait in the product palette ----------
const Presenter: React.FC<{ tl: Timeline; layout: Layout; lineIndex: number; note: string }> = ({ tl, layout, lineIndex, note }) => {
  const frame = useCurrentFrame();
  const p = tl.presenter;
  if (frame >= tl.speechFrames || layout === 'broll') {
    return p.kind === 'video' ? <AbsoluteFill style={{ opacity: 0 }}><OffthreadVideo src={staticFile(p.src)} muted style={{ width: W, height: H }} /></AbsoluteFill> : null;
  }
  const top = layout === 'split' ? SPLIT.presenterTop : 0;
  const boxH = H - top;
  const punch = layout === 'face' && lineIndex % 2 === 1 ? 1.06 : 1.0;
  if (!p.placeholder) {
    const offset = layout === 'split' ? Math.min(0, Math.max(boxH - H, boxH * 0.42 - p.faceY * H)) : 0;
    const media = p.kind === 'video'
      ? <OffthreadVideo src={staticFile(p.src)} muted style={{ width: W, height: H }} />
      : <Img src={staticFile(p.src)} style={{ width: W, height: H, objectFit: 'cover', objectPosition: `50% ${p.faceY * 100}%` }} />;
    return (
      <div style={{ position: 'absolute', left: 0, top, width: W, height: boxH, overflow: 'hidden', background: '#000' }}>
        <div style={{ position: 'absolute', left: 0, top: offset, width: W, height: H, transform: `scale(${punch})`, transformOrigin: `50% ${p.faceY * 100}%` }}>{media}</div>
      </div>
    );
  }
  return (
    <div style={{ position: 'absolute', left: 0, top, width: W, height: boxH, overflow: 'hidden',
      background: `radial-gradient(circle at 50% ${layout === 'split' ? 30 : 38}%, ${tint(T.glow, 0.45)} 0%, ${T.panel} 46%, ${T.line} 100%)`,
      display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'flex-start', paddingTop: layout === 'split' ? 230 : 620, gap: 24 }}>
      <Img src={staticFile(p.src)} style={{ width: 340, height: 340, borderRadius: '50%', objectFit: 'cover', border: `8px solid ${T.primary}`, boxShadow: T.shadowLift, transform: `scale(${punch})` }} />
      <div style={{ fontFamily: SANS, fontWeight: 600, fontSize: 28, color: T.muted, letterSpacing: '0.06em' }}>{note}</div>
    </div>
  );
};

// ---------- captions: white with the product's deep ink outline, emphasis in the primary colour ----------
const CaptionView: React.FC<{ c: Caption; layout: Layout }> = ({ c, layout }) => {
  const frame = useCurrentFrame();
  const sc = interpolate(frame - c.from, [0, 3], [0.94, 1], clamp);
  const parts: { s: string; hl: boolean }[] = [];
  let rest = c.text;
  const words = [...c.hl].sort((a, b) => b.length - a.length);
  while (rest.length) {
    let best = -1, word = '';
    for (const w of words) { const i = rest.indexOf(w); if (i >= 0 && (best < 0 || i < best)) { best = i; word = w; } }
    if (best < 0) { parts.push({ s: rest, hl: false }); break; }
    if (best > 0) parts.push({ s: rest.slice(0, best), hl: false });
    parts.push({ s: word, hl: true });
    rest = rest.slice(best + word.length);
  }
  return (
    <div style={{ position: 'absolute', left: SAFE.side, right: SAFE.side, top: CAPTION_Y[layout] - 50, textAlign: 'center', fontFamily: SANS,
      fontWeight: 900, fontSize: 68, lineHeight: 1.25, color: '#FFFFFF', ...outlined(12, T.capInk), textShadow: `0 4px 0 ${tint(T.capInk, 0.35)}`, transform: `scale(${sc})` }}>
      {parts.map((p, i) => <span key={i} style={p.hl ? { color: T.primary, fontSize: 76 } : undefined}>{p.s}</span>)}
    </div>
  );
};

// ---------- chapter title: rises per character, holds ≥ 18 f, then one continuous demote into the top-left label ----------
const LABEL = { x: SAFE.side, y: SAFE.top + 22 };
const LabelPill: React.FC<{ ch: ScChapter; faded?: boolean }> = ({ ch, faded }) => (
  <div style={{ display: 'inline-flex', alignItems: 'center', gap: 12, padding: '10px 22px 10px 12px', borderRadius: 999,
    background: faded ? 'rgba(255,255,255,0.7)' : 'rgba(255,255,255,0.94)', border: `1px solid ${T.line}`, boxShadow: T.shadow,
    fontFamily: SANS, fontWeight: 800, fontSize: 32, color: faded ? T.muted : T.ink, whiteSpace: 'nowrap' }}>
    <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', minWidth: 52, height: 52, borderRadius: 999,
      background: faded ? T.line : T.primary, color: '#fff', fontSize: 26, fontWeight: 900 }}>{ch.no}</span>
    {ch.title}
  </div>
);
const Chapter: React.FC<{ ch: ScChapter; prev?: ScChapter; last: boolean }> = ({ ch, prev, last }) => {
  const frame = useCurrentFrame();
  const t = frame - ch.from;
  if (t < 0 || frame >= ch.labelUntil) return null;
  const big = { x: W / 2, y: ch.panel ? SPLIT.brollTop + 330 : 400 };
  const dem = ramp(frame, ch.demoteAt, ch.demoteAt + 24, E.demote);
  const x = big.x + (LABEL.x - big.x) * dem;
  const y = big.y + (LABEL.y + 36 - big.y) * dem;
  const chars = [...ch.n];
  const subO = 1 - ramp(frame, ch.demoteAt, ch.demoteAt + 8);
  const prefixO = ramp(frame, ch.demoteAt + 14, ch.demoteAt + 22);
  const exitO = last ? 1 - ramp(frame, ch.labelUntil - 8, ch.labelUntil) : 1;
  const prevUp = prev && frame < ch.demoteAt + 40 ? ramp(frame, ch.demoteAt, ch.demoteAt + 16) : 0;
  return (
    <>
      {prev && frame < ch.demoteAt + 40 ? (
        <div style={{ position: 'absolute', left: LABEL.x, top: LABEL.y - 54 * prevUp, opacity: (1 - prevUp) * 0.9, transform: `scale(${1 - 0.25 * prevUp})`, transformOrigin: 'left center' }}>
          <LabelPill ch={prev} faded />
        </div>
      ) : null}
      <div style={{ position: 'absolute', left: x, top: y, transform: `translate(${-(1 - dem) * 50}%, -50%) scale(${1 - 0.7 * dem})`, transformOrigin: 'left center', opacity: exitO, whiteSpace: 'nowrap' }}>
        {dem < 0.98 && !ch.panel ? (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'baseline', fontFamily: SANS, fontWeight: 900, fontSize: 150, color: T.ink, letterSpacing: '0.06em', lineHeight: 1.1, overflow: 'hidden', paddingBottom: 6 }}>
              {chars.map((c, i) => {
                const k = ramp(t, i * 1.6, i * 1.6 + 14, E.outCubic);
                return <span key={i} style={{ display: 'inline-block', transform: `translateY(${(1 - k) * 110}%)`, opacity: k }}>{c}</span>;
              })}
              <span style={{ display: 'inline-block', width: 26, height: 26, borderRadius: 6, background: T.primary, marginLeft: 12, transform: `scale(${interpolate(t, [10, 16, 20], [0, 1.25, 1], clamp)})` }} />
            </div>
            <div style={{ fontFamily: SANS, fontWeight: 700, fontSize: 56, color: T.primaryDeep, opacity: Math.min(subO, ramp(t, 8, 18)), letterSpacing: '0.08em',
              padding: '6px 26px', borderRadius: 999, background: tint(T.primary, 0.1) }}>{ch.title}</div>
            {ch.sub ? <div style={{ fontFamily: SANS, fontWeight: 600, fontSize: 40, color: T.body, opacity: Math.min(subO, ramp(t, 12, 22)) }}>{ch.sub}</div> : null}
          </div>
        ) : null}
      </div>
      {dem > 0.6 ? <div style={{ position: 'absolute', left: LABEL.x, top: LABEL.y, opacity: Math.min(prefixO, exitO) }}><LabelPill ch={ch} /></div> : null}
    </>
  );
};

// ---------- a face-line emphasis in the product style, between the portrait and the caption ----------
const FaceCallout: React.FC<{ text: string; from: number }> = ({ text, from }) => {
  const frame = useCurrentFrame();
  const k = ramp(frame - from, 2, 14, E.outCubic);
  const u = ramp(frame - from, 10, 22, E.pro);
  return (
    <div style={{ position: 'absolute', left: 0, right: 0, top: 1060, textAlign: 'center', opacity: k, transform: `translateY(${(1 - k) * 24}px)` }}>
      <span style={{ position: 'relative', display: 'inline-block', fontFamily: SANS, fontWeight: 900, fontSize: 72, color: T.ink, letterSpacing: '0.04em' }}>
        <span style={{ position: 'absolute', left: -8, right: -8, bottom: 6, height: 24, borderRadius: 6, background: tint(T.primary, 0.3), transform: `scaleX(${u})`, transformOrigin: 'left' }} />
        <span style={{ position: 'relative' }}>{text}</span>
      </span>
    </div>
  );
};

export const ShortSC: React.FC<{ tl: Timeline & { sc: ScSpec } }> = ({ tl }) => {
  useFonts();
  const sc = tl.sc;
  applyTheme(sc.theme);
  const frame = useCurrentFrame();
  const scene = sc.scenes.find((s) => frame >= s.from && frame < s.to) ?? sc.scenes.filter((s) => s.from <= frame).pop();
  const layout: Layout = scene?.layout ?? 'face';
  const lineIds = [...new Set(sc.scenes.map((s) => s.line))];
  const lineIndex = scene ? lineIds.indexOf(scene.line) : 0;
  const cap = tl.captions.find((c) => frame >= c.from && frame < c.to);
  const inSpeech = frame < tl.speechFrames;
  const Comp = scene && scene.layout !== 'face' ? SCENES[scene.scene] : undefined;
  const panel = panelOf(layout);
  const chIdx = sc.chapters.findIndex((c) => frame >= c.from && frame < c.labelUntil);
  const logo = sc.logo ?? tl.logo;
  return (
    <AbsoluteFill style={{ backgroundColor: T.panel }}>
      <Presenter tl={tl} layout={layout} lineIndex={lineIndex} note={sc.presenterNote ?? '出镜位 · 录制后替换为口播画面'} />
      {inSpeech && scene && Comp ? (
        <div style={{ position: 'absolute', left: 0, top: panel.top, width: W, height: panel.h, overflow: 'hidden',
          borderRadius: layout === 'split' ? '0 0 28px 28px' : 28, boxShadow: '0 18px 40px -20px rgba(17,24,39,0.35)' }}>
          <Comp w={W} h={panel.h} t={frame - scene.from} len={scene.to - scene.from} layout={layout} p={scene.props ?? {}} />
          {layout === 'split' && scene.topBand !== false ? (
            // a soft top band so the chapter label and the watermark sit on clean ground
            <div style={{ position: 'absolute', left: 0, right: 0, top: 0, height: 190,
              background: `linear-gradient(to bottom, ${tint(T.panel, 0.94)} 0%, ${tint(T.panel, 0.75)} 55%, ${tint(T.panel, 0)} 100%)` }} />
          ) : null}
        </div>
      ) : null}
      {inSpeech && scene && scene.layout === 'face' && scene.callout && chIdx < 0 ? <FaceCallout text={scene.callout} from={scene.from} /> : null}
      {inSpeech && chIdx >= 0 ? <Chapter ch={sc.chapters[chIdx]} prev={chIdx > 0 ? sc.chapters[chIdx - 1] : undefined} last={chIdx === sc.chapters.length - 1} /> : null}
      {inSpeech && cap ? <CaptionView c={cap} layout={layout} /> : null}
      {inSpeech && logo ? <Img src={staticFile(logo)} style={{ position: 'absolute', right: SAFE.side, top: SAFE.top + 16, height: 46, opacity: 0.92 }} /> : null}
      {tl.animatic && inSpeech ? (
        <div style={{ position: 'absolute', left: SAFE.side, top: BADGE_Y, padding: '6px 16px', borderRadius: 10, background: tint(T.capInk, 0.72), color: '#FFFFFF',
          fontFamily: SANS, fontWeight: 700, fontSize: 26 }}>{sc.badge ?? '样片 · 配音与出镜为占位'}</div>
      ) : null}
      {tl.end.sting ? (
        <Sequence from={tl.end.from} durationInFrames={tl.end.sting.timing.dur}>
          <LogoSting spec={tl.end.sting.spec} timing={tl.end.sting.timing} intro={tl.end.sting.intro} />
        </Sequence>
      ) : null}
      <Audio src={staticFile(tl.audio)} />
    </AbsoluteFill>
  );
};
