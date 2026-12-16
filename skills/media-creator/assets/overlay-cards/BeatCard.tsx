// 综艺式字卡：压暗 + 居中大字，弹入和砸入，退场 3 帧。规范见 references/overlay-cards.md。
// 用法：<Sequence from={card.from} durationInFrames={card.dur}><BeatCard dur={card.dur} beats={card.beats} fontFamily="..." /></Sequence>
// 时间都是相对字卡开头的帧。字块默认放在画面中线偏下，避开上半屏的人脸；人脸在下半屏时调 paddingTop / paddingBottom。
// 作者看过成片后确认（2026-11-06）。
import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';

export type BeatPart = {text: string; size: number; accent?: boolean; dx?: number; strikeAt?: number};
export type Beat = {at: number; style?: 'pop' | 'slam'; parts: BeatPart[]; fadeAt?: number; fadeTo?: number};
type Props = {
  beats: Beat[];
  dur: number;
  fontFamily: string;
  dim?: number; // 压暗程度，人脸要看得见时 0.6–0.7
  accent?: string; // 重点词颜色，用品牌强调色
  ink?: string; // 描边与投影色
  strike?: string; // 划掉线的颜色
  paddingTop?: number;
  paddingBottom?: number;
};

const ease = (x: number) => (x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x));

const BeatLine: React.FC<{b: Beat; f: number; fontFamily: string; accent: string; ink: string; strike: string}> = ({b, f, fontFamily, accent, ink, strike}) => {
  const {fps} = useVideoConfig();
  const t = f - b.at;
  const slam = b.style === 'slam';
  const s = t < 0 ? 0 : spring({frame: t, fps, config: slam ? {damping: 13, stiffness: 420, mass: 0.6} : {damping: 11, stiffness: 300, mass: 0.6}});
  const scale = t < 0 ? 1 : interpolate(s, [0, 1], [slam ? 2.3 : 1.45, 1]);
  const dimmed = b.fadeAt !== undefined ? interpolate(f, [b.fadeAt, b.fadeAt + 4], [1, b.fadeTo ?? 0.5], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) : 1;
  return (
    <div style={{display: 'flex', alignItems: 'baseline', justifyContent: 'center', whiteSpace: 'nowrap',
      opacity: t < 0 ? 0 : Math.min(1, (t + 1) / 2) * dimmed, transform: `scale(${scale})`}}>
      {b.parts.map((p, i) => (
        <span key={i} style={{position: 'relative', display: 'inline-block', fontFamily, fontWeight: 900, fontSize: p.size, lineHeight: 1.14,
          letterSpacing: '0.02em', whiteSpace: 'pre', color: p.accent ? accent : '#fff', marginLeft: p.dx ?? 0,
          WebkitTextStroke: `${Math.max(6, p.size * 0.07)}px ${ink}`, paintOrder: 'stroke fill', textShadow: `${p.size * 0.06}px ${p.size * 0.07}px 0 ${ink}`}}>
          {p.text}
          {p.strikeAt !== undefined && f >= p.strikeAt && (
            <div style={{position: 'absolute', left: -12, right: -12, top: '52%', height: Math.max(10, p.size * 0.12), borderRadius: 8, background: strike,
              boxShadow: `0 3px 0 ${ink}`, transform: `rotate(-9deg) scaleX(${ease((f - p.strikeAt) / 4)})`, transformOrigin: 'left center'}} />
          )}
        </span>
      ))}
    </div>
  );
};

export const BeatCard: React.FC<Props> = ({beats, dur, fontFamily, dim = 0.65, accent = '#FF8A2A', ink = '#1A120B', strike = '#FF3B30', paddingTop = 300, paddingBottom = 0}) => {
  const f = useCurrentFrame();
  const k = Math.min(ease((f + 1) / 3), ease((dur - f) / 3));
  let sx = 0, sy = 0, flash = 0;
  beats.filter((b) => b.style === 'slam').forEach((b) => {
    const t = f - b.at;
    if (t >= 0 && t < 12) {
      const d = Math.exp(-t / 3.2);
      sx += 16 * d * Math.sin(t * 2.7);
      sy += 10 * d * Math.cos(t * 3.4);
    }
    if (t >= 0 && t < 4) flash = Math.max(flash, 0.22 * (1 - t / 4));
  });
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{background: `rgba(18, 12, 6, ${dim * k})`}} />
      <AbsoluteFill style={{display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12, paddingTop, paddingBottom,
        opacity: k, transform: `translate(${sx}px, ${sy}px) rotate(-2.5deg)`}}>
        {beats.map((b, i) => <BeatLine key={i} b={b} f={f} fontFamily={fontFamily} accent={accent} ink={ink} strike={strike} />)}
      </AbsoluteFill>
      {flash > 0 && <AbsoluteFill style={{background: `rgba(255,255,255,${flash})`}} />}
    </AbsoluteFill>
  );
};
