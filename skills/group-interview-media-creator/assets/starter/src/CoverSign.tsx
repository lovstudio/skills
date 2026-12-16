// Sign cover (3:4, 1080x1440): the series name is the main visual, on a sign in the same paper and edge colour as the name tags in the film.
// The large type carries only what someone actually said, never a summary line. window is the normalized source crop [x0, y0, x1, y1];
// make_sign_covers.py runs it through the privacy gate before rendering.
import React from 'react';
import {AbsoluteFill, Img, staticFile} from 'remotion';
import {useFonts} from './fonts';
import {C, FONT_SANS, FONT_SERIF, THEME} from './layout';
import {SevenSeg} from './SevenSeg';

export type SignCoverProps = {
  bg: string;
  window: number[];
  layout: 'top' | 'side';
  name: string; // sign text
  issue: string;
  context?: string; // one line of fact under the sign
  quote?: string[]; // what someone actually said, line by line
  quoteTop?: number;
  quoteSize?: number;
  fade?: [number, number]; // bottom fade: y where it starts, y where it reaches fadeMax
  fadeMax?: number; // deepest opacity at the bottom (only use 1 to hide content)
  sideX?: number; // left margin of the vertical sign
  stamp?: string;
};

const W = 1080, H = 1440;
const INK = '#1A120B';
const SIGN_SIZE = 146;

// A longer series name shrinks to stay on the sign. room is the sign's run in px: its width in the top layout, the height left above the bottom row in the side layout.
const signSize = (name: string, room: number) => Math.min(SIGN_SIZE, Math.floor(room / (Array.from(name).length * 1.03)));

export const CoverSign: React.FC<SignCoverProps> = ({bg, window: win, layout, name, issue, context, quote, quoteTop = 860, quoteSize = 150, fade = [900, 1250], fadeMax = 0.8, sideX = 56, stamp}) => {
  useFonts();
  const [x0, y0, x1, y1] = win;
  const iw = W / (x1 - x0), ih = H / (y1 - y0);
  return (
    <AbsoluteFill style={{backgroundColor: '#120c06', overflow: 'hidden'}}>
      {bg ? <Img src={staticFile(bg)} style={{position: 'absolute', width: iw, height: ih, left: -x0 * iw, top: -y0 * ih}} /> : null}
      <AbsoluteFill style={{background: `linear-gradient(180deg, ${C.shade(0)} ${(fade[0] / H) * 100}%, ${C.shade(fadeMax)} ${(fade[1] / H) * 100}%)`}} />
      {layout === 'top' ? (
        <div style={{position: 'absolute', left: 56, right: 56, top: 84, background: C.paper, borderTop: `12px solid ${C.logo}`, borderRadius: 8,
          boxShadow: `0 14px 34px ${C.shade(0.5)}`, transform: 'rotate(-1deg)', padding: '14px 0 20px', textAlign: 'center', color: C.ink}}>
          <div style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: signSize(name, 968), letterSpacing: '0.03em', lineHeight: 1.14, whiteSpace: 'nowrap'}}>{name}</div>
          <div style={{fontFamily: FONT_SANS, fontWeight: 800, fontSize: 44, letterSpacing: '0.12em', color: C.issue, marginTop: 2}}>{issue}</div>
        </div>
      ) : (
        <div style={{position: 'absolute', left: sideX, top: 76, width: 232, background: C.paper, borderTop: `14px solid ${C.logo}`, borderRadius: 8,
          boxShadow: `0 16px 38px ${C.shade(0.5)}`, transform: 'rotate(-1.2deg)', padding: '22px 0 26px', textAlign: 'center', color: C.ink}}>
          <div style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: signSize(name, 942), lineHeight: 1.06, writingMode: 'vertical-rl', margin: '0 auto', whiteSpace: 'nowrap', letterSpacing: '0.01em'}}>{name}</div>
          <div style={{fontFamily: FONT_SANS, fontWeight: 800, fontSize: 40, lineHeight: 1.2, letterSpacing: '0.04em', color: C.issue, marginTop: 14}}>{issue.split(' ').map((w, i) => <div key={i}>{w}</div>)}</div>
        </div>
      )}
      {quote && (
        <div style={{position: 'absolute', left: 0, right: 0, top: quoteTop, textAlign: 'center', transform: 'rotate(-2.5deg)'}}>
          {quote.map((l, i) => (
            <div key={i} style={{fontFamily: FONT_SANS, fontWeight: 900, fontSize: quoteSize, lineHeight: 1.12, letterSpacing: '0.02em', whiteSpace: 'nowrap',
              color: i === quote.length - 1 ? C.ember : '#fff', WebkitTextStroke: `${quoteSize * 0.07}px ${INK}`, paintOrder: 'stroke fill',
              textShadow: `${quoteSize * 0.06}px ${quoteSize * 0.07}px 0 ${INK}`}}>{l}</div>
          ))}
        </div>
      )}
      {/* Bottom row: logo, one line of fact, date stamp. It sits above the 169 px the profile grid covers at the bottom. */}
      <div style={{position: 'absolute', left: 76, right: 76, bottom: 178, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 24}}>
        <Img src={staticFile(THEME.logo)} style={{height: 72, filter: `drop-shadow(0 2px 6px ${C.shade(0.8)})`}} />
        {context && <div style={{fontFamily: FONT_SANS, fontWeight: 700, fontSize: 34, letterSpacing: '0.04em', color: '#fff', whiteSpace: 'nowrap', textShadow: `0 2px 8px ${C.shade(0.8)}`}}>{context}</div>}
        {stamp && <SevenSeg text={stamp} height={40} color={C.stamp} />}
      </div>
    </AbsoluteFill>
  );
};
