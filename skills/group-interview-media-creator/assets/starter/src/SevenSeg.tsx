// Orange seven-segment date stamp in the style of a film camera ('26 01 15).
import React from 'react';

const SEGS: Record<string, string> = {
  '0': 'abcdef', '1': 'bc', '2': 'abged', '3': 'abgcd', '4': 'fgbc', '5': 'afgcd',
  '6': 'afgedc', '7': 'abc', '8': 'abcdefg', '9': 'abcdfg',
};

const Digit: React.FC<{ch: string; w: number; h: number; t: number; color: string}> = ({ch, w, h, t, color}) => {
  const on = SEGS[ch] ?? '';
  const hw = w - t, hh = (h - 3 * t) / 2;
  const r = t / 2;
  const seg: Record<string, [number, number, number, number]> = {
    a: [t / 2, 0, hw, t], g: [t / 2, t + hh, hw, t], d: [t / 2, 2 * t + 2 * hh, hw, t],
    f: [0, t / 2 + 1, t, hh + t / 2 - 1], b: [w - t, t / 2 + 1, t, hh + t / 2 - 1],
    e: [0, t + hh + t / 2 + 1, t, hh + t / 2 - 1], c: [w - t, t + hh + t / 2 + 1, t, hh + t / 2 - 1],
  };
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{overflow: 'visible'}}>
      {Object.entries(seg).map(([k, [x, y, sw, sh]]) => (
        <rect key={k} x={x} y={y} width={sw} height={sh} rx={r} fill={color} opacity={on.includes(k) ? 1 : 0} />
      ))}
    </svg>
  );
};

export const SevenSeg: React.FC<{text: string; height: number; color: string; opacity?: number}> = ({text, height, color, opacity = 1}) => {
  const w = height * 0.5, t = Math.max(3, height * 0.12);
  return (
    <div style={{display: 'flex', alignItems: 'flex-end', gap: height * 0.14, opacity, transform: 'skewX(-6deg)',
      filter: `drop-shadow(0 0 ${height * 0.12}px ${color}) drop-shadow(0 0 ${height * 0.04}px rgba(255,180,120,0.8))`}}>
      {text.split('').map((ch, i) =>
        ch === ' ' ? <div key={i} style={{width: w * 0.55}} /> :
        ch === "'" ? <div key={i} style={{width: t, height: height * 0.28, background: color, borderRadius: t / 2, alignSelf: 'flex-start'}} /> :
        <Digit key={i} ch={ch} w={w} h={height} t={t} color={color} />)}
    </div>
  );
};
