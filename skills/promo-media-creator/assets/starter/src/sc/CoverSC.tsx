// Cover in the product's palette (light grid stage, ink headline, primary-gradient accent line and tag). Selected by
// cover.json "style": "sc"; the theme comes from cover.json "theme" (same tokens as the film).
import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import type { CoverSpec } from '../types';
import { SANS, T, applyTheme, tint } from './kit';
import type { Theme } from './kit';

const ems = (s: string) => [...s].reduce((n, ch) => n + (/[\u0000-ÿ]/.test(ch) ? 0.58 : 1), 0);

export const CoverSC: React.FC<{ spec: CoverSpec & { theme?: Partial<Theme> }; ratio: '34' | '169' }> = ({ spec, ratio }) => {
  applyTheme(spec.theme);
  const wide = ratio === '169';
  const Wd = wide ? 1920 : 1080, Hd = wide ? 1080 : 1440;
  const lines = spec.headline ?? [];
  const textW = wide ? 1000 : Wd - 120;
  const size = Math.min(wide ? 190 : 176, Math.floor(textW / Math.max(1, ...lines.map(ems))));
  const cards = (spec.cards ?? []).slice(0, 2);
  const cardPos = wide
    ? [{ l: 1120, t: 120, w: 700, r: 4 }, { l: 1060, t: 560, w: 640, r: -3 }]
    : [{ l: 60, t: 830, w: 560, r: -4 }, { l: 470, t: 900, w: 560, r: 4 }];
  return (
    <AbsoluteFill style={{ background: T.panel, overflow: 'hidden' }}>
      <AbsoluteFill style={{ backgroundImage: `linear-gradient(${T.grid} 1px, transparent 1px), linear-gradient(90deg, ${T.grid} 1px, transparent 1px)`, backgroundSize: '56px 56px' }} />
      <div style={{ position: 'absolute', left: -Wd * 0.2, top: -Hd * 0.2, width: Wd * 0.9, height: Wd * 0.9, borderRadius: '50%',
        background: `radial-gradient(circle, ${tint(T.glow, 0.7)} 0%, ${tint(T.glow, 0)} 65%)` }} />
      <div style={{ position: 'absolute', right: -Wd * 0.25, bottom: -Hd * 0.25, width: Wd, height: Wd, borderRadius: '50%',
        background: `radial-gradient(circle, ${tint(T.accent, 0.22)} 0%, ${tint(T.accent, 0)} 62%)` }} />
      {cards.map((c, i) => (
        <div key={c} style={{ position: 'absolute', left: cardPos[i].l, top: cardPos[i].t, width: cardPos[i].w, height: cardPos[i].w * 0.74,
          borderRadius: 22, overflow: 'hidden', border: '8px solid #fff', boxShadow: T.shadowLift, transform: `rotate(${cardPos[i].r}deg)` }}>
          <Img src={staticFile(c)} style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: '50% 40%' }} />
        </div>
      ))}
      <div style={{ position: 'absolute', left: wide ? 90 : 60, top: 150, width: textW }}>
        {lines.map((ln, i) => {
          const accent = (spec.accent ?? []).includes(i);
          return (
            <div key={i} style={{ fontFamily: SANS, fontWeight: 900, fontSize: size, lineHeight: 1.12, whiteSpace: 'nowrap', letterSpacing: '0.02em',
              color: accent ? 'transparent' : T.ink, backgroundImage: accent ? `linear-gradient(90deg, ${T.accent} 0%, ${T.primary} 60%, ${T.primaryDeep} 100%)` : undefined,
              WebkitBackgroundClip: accent ? 'text' : undefined, backgroundClip: accent ? 'text' : undefined }}>{ln}</div>
          );
        })}
        {spec.tag ? (
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 14, marginTop: size * 0.22, padding: wide ? '16px 36px' : '14px 32px', borderRadius: 999,
            background: T.primary, color: '#fff', fontFamily: SANS, fontWeight: 800, fontSize: wide ? 60 : 54, boxShadow: T.shadowLift }}>{spec.tag}</div>
        ) : null}
      </div>
      {spec.logo ? <Img src={staticFile(spec.logo)} style={{ position: 'absolute', height: wide ? 70 : 64, right: wide ? undefined : 56,
        left: wide ? 90 : undefined, top: wide ? undefined : 56, bottom: wide ? 70 : undefined }} /> : null}
    </AbsoluteFill>
  );
};
