// Portrait cover (3:4, 1080x1440) and share card (4:3, 1440x1080): photo strip, flat heavy type with one stroke and a hard shadow,
// series bar, logo and date stamp. The series bar uses the project serif rather than a system font, so a render looks the same on any machine.
import React from 'react';
import {AbsoluteFill, Img, staticFile} from 'remotion';
import {useFonts} from './fonts';
import {C, FONT_SANS, FONT_SERIF, THEME} from './layout';
import {SevenSeg} from './SevenSeg';

export type CoverWord = {text: string; size: number; accent?: boolean; dx?: number; rotate?: number};
export type CoverProps = {
  bg: string; // path under public/
  focusX: number; // 0–1
  focusY: number;
  zoom?: number;
  lines: CoverWord[][]; // words per line, sized by meaning
  series: string;
  stamp: string;
  titleTop: number; // y of the title block
  shade?: number; // darkening of the picture, 0–1
};

export const Cover: React.FC<CoverProps> = ({bg, focusX, focusY, zoom = 1, lines, series, stamp, titleTop, shade = 0.25}) => {
  useFonts();
  return (
    <AbsoluteFill style={{backgroundColor: '#120c06', overflow: 'hidden'}}>
      {/* focusX/focusY are objectPosition directly. Zoom is around the centre, so it can only shrink the window the privacy gate checked. */}
      {bg ? (
        <AbsoluteFill style={{transform: `scale(${zoom})`, transformOrigin: '50% 50%'}}>
          <Img src={staticFile(bg)} style={{width: '100%', height: '100%', objectFit: 'cover', objectPosition: `${focusX * 100}% ${focusY * 100}%`}} />
        </AbsoluteFill>
      ) : null}
      <AbsoluteFill style={{background: `linear-gradient(180deg, rgba(18,12,6,${shade + 0.35}) 0%, rgba(18,12,6,${shade}) 38%, rgba(18,12,6,${shade}) 62%, rgba(18,12,6,${shade + 0.45}) 100%)`}} />
      <div style={{position: 'absolute', left: 70, right: 70, top: titleTop, display: 'flex', flexDirection: 'column', gap: 6, transform: 'rotate(-3deg)', transformOrigin: 'left top'}}>
        {lines.map((ln, i) => (
          <div key={i} style={{display: 'flex', alignItems: 'baseline', flexWrap: 'nowrap'}}>
            {ln.map((w, j) => (
              <span key={j} style={{
                fontFamily: FONT_SANS, fontWeight: 900, fontSize: w.size, lineHeight: 1.08, letterSpacing: '0.02em',
                color: w.accent ? C.ember : '#FFFFFF', marginLeft: w.dx ?? 0, display: 'inline-block',
                transform: w.rotate ? `rotate(${w.rotate}deg)` : undefined,
                WebkitTextStroke: `${Math.max(6, w.size * 0.07)}px #1A120B`, paintOrder: 'stroke fill',
                textShadow: `${w.size * 0.06}px ${w.size * 0.07}px 0 #1A120B`,
              }}>{w.text}</span>
            ))}
          </div>
        ))}
      </div>
      {stamp ? <div style={{position: 'absolute', right: 64, top: 72}}><SevenSeg text={stamp} height={44} color={C.stamp} /></div> : null}
      {/* Series bar: full width, dark, with a slanted bright edge. Raised to clear what phones cover at the bottom. */}
      <div style={{position: 'absolute', left: 0, right: 0, bottom: 92, height: 118, background: 'rgba(20,14,8,0.86)',
        clipPath: 'polygon(0 14%, 100% 0, 100% 100%, 0 100%)', borderTop: `4px solid ${C.ember}`}} />
      <div style={{position: 'absolute', left: 0, right: 0, bottom: 116, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 26}}>
        <Img src={staticFile(THEME.logo)} style={{height: 54}} />
        <div style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: 50, color: C.paper, letterSpacing: '0.18em'}}>{series}</div>
      </div>
    </AbsoluteFill>
  );
};
