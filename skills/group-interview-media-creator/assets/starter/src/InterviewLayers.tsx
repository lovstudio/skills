// The on-screen grammar of lov-interview-media-creator, for the group film: big answer captions with one highlighted word and an
// English line, the question card, the location tag, the four explanatory graphics, the picture-in-picture concept reference, and the
// full-screen inserts (product clip, album, photo card). Ported from lov-interview-media-creator assets/starter/src/Film.tsx 0.9.1
// (Caption, LocationTag, CalloutLayer, RefCard, BrollInsert, AlbumInsert, PhotoInsert). Restyle there first, then port here, so the
// two film types keep reading as one family.
// Differences from the source: each layer is one Sequence (frames local to its own start), captions stay anchored on the group
// film's caption floor, the palette comes from layout.ts, and the concept reference is a picture-in-picture card over the speaker
// instead of a full-screen card (author feedback 2026-11-15: the speaker stays on screen while the reference is up).
import React from 'react';
import {AbsoluteFill, Img, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {C, FONT_SANS, FONT_SERIF, V} from './layout';
import {Callout, Insert, Location, Sub} from './types';

const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;
const ink = '#0A0D24';

// ---------- captions: answers big with one highlight; someone else's question in a question card, without a "提问" label ----------
export const CaptionView: React.FC<{s: Sub}> = ({s}) => {
  const f = useCurrentFrame();
  const len = s.to - s.from;
  const pop = interpolate(f, [0, 4], [0.9, 1], clamp);
  const op = interpolate(f, [len - 3, len], [1, 0], clamp);
  const floor: React.CSSProperties = {position: 'absolute', left: (V.width - V.subtitleMaxWidth) / 2, width: V.subtitleMaxWidth,
    bottom: V.height - V.subtitleBottom, display: 'flex', flexDirection: 'column', alignItems: 'center', opacity: op};
  if (s.q) {
    return (
      <div style={floor}>
        <div style={{display: 'flex', alignItems: 'stretch', gap: 20, maxWidth: V.subtitleMaxWidth, padding: '18px 30px 18px 20px', borderRadius: 26,
          background: C.card, border: `3px solid ${C.blue}`, transform: `scale(${pop})`, boxShadow: '0 10px 30px rgba(0,0,0,0.35)'}}>
          <div style={{flex: 'none', width: 8, borderRadius: 4, background: C.glow, boxShadow: `0 0 14px ${C.glow}`}} />
          <div style={{display: 'flex', flexDirection: 'column', gap: 4}}>
            <div style={{fontFamily: FONT_SANS, fontWeight: 800, fontSize: V.questionSize, color: '#fff', lineHeight: 1.25}}>{s.text}</div>
            {s.en && <div style={{fontFamily: FONT_SANS, fontWeight: 600, fontSize: V.questionEnSize, color: 'rgba(255,255,255,0.85)', lineHeight: 1.2}}>{s.en}</div>}
          </div>
        </div>
      </div>
    );
  }
  const parts = s.hl && s.text.includes(s.hl) ? s.text.split(s.hl) : null;
  return (
    <div style={floor}>
      <div style={{fontFamily: FONT_SANS, fontWeight: 900, fontSize: V.subtitleSize, color: '#fff', textAlign: 'center', lineHeight: 1.22,
        WebkitTextStroke: `11px ${ink}`, paintOrder: 'stroke fill', textShadow: '0 6px 14px rgba(0,0,0,0.45)', transform: `scale(${pop})`,
        letterSpacing: 1, whiteSpace: 'nowrap'}}>
        {parts && parts.length === 2 ? (
          <>{parts[0]}<span style={{color: C.ember, display: 'inline-block', transform: `scale(${interpolate(f, [0, 5, 9], [1, 1.12, 1.06], clamp)})`}}>{s.hl}</span>{parts[1]}</>
        ) : s.text}
      </div>
      {s.en && (
        <div style={{marginTop: 6, maxWidth: V.subtitleMaxWidth, fontFamily: FONT_SANS, fontWeight: 700, fontSize: V.subtitleEnSize, color: '#fff',
          textAlign: 'center', lineHeight: 1.2, WebkitTextStroke: `7px ${ink}`, paintOrder: 'stroke fill', textShadow: '0 4px 10px rgba(0,0,0,0.45)'}}>{s.en}</div>
      )}
    </div>
  );
};

// ---------- location tag: upper right, under the date stamp ----------
export const LocationView: React.FC<{l: Location}> = ({l}) => {
  const f = useCurrentFrame();
  const len = l.to - l.from;
  const op = interpolate(f, [0, 8, len - 8, len], [0, 1, 1, 0], clamp);
  return (
    <div style={{position: 'absolute', right: V.safe.right, top: V.locationTop, opacity: op, display: 'flex', alignItems: 'center', gap: 12,
      background: 'rgba(10,13,36,0.78)', padding: '10px 20px 10px 16px', borderRadius: 30}}>
      <div style={{width: 16, height: 16, borderRadius: 8, background: C.ember, boxShadow: `0 0 12px ${C.ember}`}} />
      <div style={{fontFamily: FONT_SANS, fontWeight: 800, fontSize: 30, color: '#fff', letterSpacing: 3}}>{l.text}</div>
    </div>
  );
};

// ---------- explanatory graphics: equation chips at the top; stamp, number and arrow on the chest ----------
export const CalloutView: React.FC<{c: Callout}> = ({c}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const len = c.to - c.from;
  const out = interpolate(f, [len - 8, len], [1, 0], clamp);
  if (c.kind === 'equation') {
    return (
      <div style={{position: 'absolute', top: c.top ?? V.equationTop, left: V.safe.left, right: V.safe.right, display: 'flex', justifyContent: 'center',
        flexWrap: 'wrap', gap: 12, opacity: out}}>
        {c.steps.filter((st) => f >= st.at).map((st, k) => {
          const s = spring({frame: f - st.at, fps, config: {damping: 13, stiffness: 220}});
          const last = st.op === '=' || !!st.hl;
          return (
            <div key={k} style={{display: 'flex', alignItems: 'center', gap: 12, transform: `scale(${0.6 + 0.4 * s})`, opacity: s}}>
              {st.op && <div style={{fontFamily: FONT_SANS, fontWeight: 900, fontSize: 48, color: '#fff', textShadow: '0 2px 8px rgba(0,0,0,0.8)'}}>{st.op}</div>}
              <div style={{fontFamily: FONT_SANS, fontWeight: 900, fontSize: 42, color: last ? ink : '#fff', background: last ? C.ember : 'rgba(21,26,74,0.92)',
                border: `3px solid ${last ? C.ember : C.blue}`, borderRadius: 18, padding: '10px 22px',
                boxShadow: last ? `0 0 26px ${C.ember}99` : '0 0 22px rgba(76,125,255,0.55)'}}>{st.text}</div>
            </div>
          );
        })}
      </div>
    );
  }
  if (c.kind === 'stamp') {
    const s = spring({frame: f, fps, config: {damping: 11, stiffness: 260}});
    return (
      <div style={{position: 'absolute', top: V.calloutTop + 70, left: 0, right: 0, display: 'flex', justifyContent: 'center', opacity: out}}>
        <div style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: 112, color: C.ember, padding: '8px 34px', border: `8px solid ${C.ember}`, borderRadius: 22,
          background: 'rgba(10,13,36,0.72)', transform: `rotate(-5deg) scale(${1.5 - 0.5 * s})`, opacity: Math.min(1, s * 1.4), textShadow: `6px 7px 0 ${ink}`}}>{c.text}</div>
      </div>
    );
  }
  if (c.kind === 'number') {
    const s = spring({frame: f, fps, config: {damping: 12, stiffness: 200}});
    return (
      <div style={{position: 'absolute', top: V.calloutTop, left: 0, right: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', opacity: out}}>
        <div style={{display: 'flex', alignItems: 'baseline', transform: `scale(${0.7 + 0.3 * s})`, opacity: s}}>
          <span style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: 190, color: C.ember, WebkitTextStroke: `10px ${ink}`, paintOrder: 'stroke fill', textShadow: `8px 10px 0 ${ink}`}}>{c.value}</span>
          <span style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: 96, color: '#fff', WebkitTextStroke: `8px ${ink}`, paintOrder: 'stroke fill', marginLeft: 6}}>{c.unit}</span>
        </div>
        <div style={{marginTop: 4, fontFamily: FONT_SANS, fontWeight: 800, fontSize: 38, color: '#fff', background: 'rgba(10,13,36,0.85)', padding: '8px 22px', borderRadius: 12,
          opacity: interpolate(f, [6, 12], [0, 1], clamp)}}>{c.label}</div>
      </div>
    );
  }
  const s = spring({frame: f, fps, config: {damping: 14, stiffness: 180}});
  const s2 = spring({frame: f - 8, fps, config: {damping: 14, stiffness: 180}});
  const fs = c.size ?? 150; // check_timeline.py estimates the width and prints the size that fits
  return (
    <div style={{position: 'absolute', top: V.calloutTop + 40, left: 0, right: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10, opacity: out}}>
      <div style={{display: 'flex', alignItems: 'center', gap: 26}}>
        <span style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: fs, color: '#fff', opacity: s, WebkitTextStroke: `9px ${ink}`, paintOrder: 'stroke fill', whiteSpace: 'nowrap'}}>{c.src}</span>
        <div style={{width: interpolate(s2, [0, 1], [0, (170 * fs) / 150]), height: 14, background: C.ember, borderRadius: 7, position: 'relative'}}>
          <div style={{position: 'absolute', right: -6, top: -15, width: 0, height: 0, borderTop: '22px solid transparent', borderBottom: '22px solid transparent',
            borderLeft: `34px solid ${C.ember}`, opacity: s2}} />
        </div>
        <span style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: fs, color: C.ember, opacity: s2, WebkitTextStroke: `9px ${ink}`, paintOrder: 'stroke fill', whiteSpace: 'nowrap'}}>{c.dst}</span>
      </div>
      <div style={{fontFamily: FONT_SANS, fontWeight: 800, fontSize: 36, color: '#fff', background: 'rgba(10,13,36,0.85)', padding: '8px 22px', borderRadius: 12, opacity: s2}}>{c.label}</div>
    </div>
  );
};

// ---------- inserts. The concept reference is picture-in-picture; product clip, album and photo card cover the frame. Captions stay on top. ----------
// Faces in these phone shots sit in the upper half, so the reference card owns the band between the chest and the caption floor:
// its bottom edge stays above a one-line answer with its English line, on the right unless the insert says side: 'left'.
// check_timeline.py keeps stamps, numbers, arrows and other inserts off the same band while a card is up.
const PIP = {bottom: 1400, side: 52, maxW: 560, maxH: 400, pad: 10, minW: 380};
const ALBUM = {top: 300, bottom: 1290, maxW: 840, pad: 14};
const TILT = [-4, 3, -2.5, 4, -3];
const NUDGE = [[-16, 8], [18, -6], [-10, 12], [14, 2], [-4, -8]];

export const InsertView: React.FC<{ins: Insert}> = ({ins}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = ins.to - ins.from;
  const op = interpolate(f, [0, 4, dur - 4, dur], [0, 1, 1, 0], clamp);
  if (ins.kind === 'broll') {
    return (
      <AbsoluteFill style={{opacity: op, overflow: 'hidden', backgroundColor: '#000'}}>
        <OffthreadVideo src={staticFile(ins.img)} startFrom={ins.trimStart ?? 0} muted
          style={{width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${1.02 + 0.04 * (f / dur)})`}} />
      </AbsoluteFill>
    );
  }
  if (ins.kind === 'ref' && ins.ref) {
    const r = ins.ref;
    const s = spring({frame: f, fps, config: {damping: 16, stiffness: 180}});
    // The picture keeps its aspect ratio up to maxH; a narrow picture widened to minW is cropped around focus instead of growing taller.
    const boxW = Math.max(Math.min(PIP.maxW, PIP.maxH * r.ar) + 2 * PIP.pad, PIP.minW);
    const iw = boxW - 2 * PIP.pad;
    const ih = Math.min(PIP.maxH, iw / r.ar);
    const left = ins.side === 'left';
    const [fx, fy] = ins.focus ?? [0.5, 0.5];
    const dir = left ? -1 : 1;
    return (
      <AbsoluteFill style={{opacity: op}}>
        <div style={{position: 'absolute', bottom: V.height - PIP.bottom, [left ? 'left' : 'right']: PIP.side, width: boxW,
          display: 'flex', flexDirection: 'column', alignItems: left ? 'flex-start' : 'flex-end', gap: 10,
          transform: `translateX(${dir * (1 - s) * 90}px) rotate(${dir * (1 - s) * 3}deg)`, transformOrigin: left ? '0% 100%' : '100% 100%'}}>
          <div style={{display: 'flex', alignItems: 'baseline', gap: 14, flexWrap: 'wrap', justifyContent: left ? 'flex-start' : 'flex-end'}}>
            <span style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: 54, color: C.ember, lineHeight: 1.05, whiteSpace: 'nowrap',
              WebkitTextStroke: `7px ${ink}`, paintOrder: 'stroke fill'}}>{r.name}</span>
            {r.sub && <span style={{fontFamily: FONT_SANS, fontWeight: 800, fontSize: 30, color: '#fff', whiteSpace: 'nowrap',
              WebkitTextStroke: `5px ${ink}`, paintOrder: 'stroke fill'}}>{r.sub}</span>}
          </div>
          <div style={{width: boxW, background: '#fff', padding: PIP.pad, borderRadius: 14, boxShadow: '0 22px 48px rgba(0,0,0,0.5)'}}>
            <div style={{width: iw, height: ih, overflow: 'hidden', borderRadius: 6}}>
              <Img src={staticFile(ins.img)} style={{width: '100%', height: '100%', objectFit: 'cover', objectPosition: `${fx * 100}% ${fy * 100}%`,
                transform: `scale(${1 + 0.04 * (f / dur)})`, transformOrigin: `${fx * 100}% ${fy * 100}%`}} />
            </div>
            <div style={{fontFamily: FONT_SANS, fontWeight: 700, fontSize: 27, color: ink, lineHeight: 1.3, padding: '10px 6px 2px'}}>{r.desc}</div>
            <div style={{fontFamily: FONT_SANS, fontWeight: 500, fontSize: 17, color: 'rgba(10,13,36,0.55)', padding: '2px 6px 0'}}>{r.credit}</div>
          </div>
        </div>
      </AbsoluteFill>
    );
  }
  if (ins.kind === 'album' && ins.album?.length) {
    const album = ins.album;
    const step = dur / album.length;
    const shown = album.slice(0, Math.min(album.length, Math.floor(f / step) + 1));
    const maxH = ALBUM.bottom - ALBUM.top;
    return (
      <AbsoluteFill style={{opacity: op}}>
        {shown.map((p, k) => (
          <AbsoluteFill key={`bg${k}`} style={{overflow: 'hidden', opacity: interpolate(f - k * step, [0, 5], [0, 1], clamp)}}>
            <Img src={staticFile(p.img)} style={{width: '100%', height: '100%', objectFit: 'cover', filter: 'blur(40px) brightness(0.5)', transform: 'scale(1.2)'}} />
          </AbsoluteFill>
        ))}
        {shown.map((p, k) => {
          const since = f - k * step;
          const s = spring({frame: since, fps, config: {damping: 15, stiffness: 170}});
          const iw = Math.min(ALBUM.maxW, (maxH - 2 * ALBUM.pad) * p.ar);
          const ih = iw / p.ar;
          const [nx, ny] = NUDGE[k % NUDGE.length];
          const [fx, fy] = p.focus ?? [0.5, 0.4];
          return (
            <div key={`card${k}`} style={{position: 'absolute', left: (V.width - iw) / 2 - ALBUM.pad + nx, top: ALBUM.top + (maxH - ih) / 2 - ALBUM.pad + ny,
              background: '#fff', padding: ALBUM.pad, borderRadius: 10, boxShadow: '0 30px 60px rgba(0,0,0,0.5)', opacity: Math.min(1, s * 1.6),
              transform: `translateY(${(1 - s) * 90}px) rotate(${TILT[k % TILT.length] + (1 - s) * 6}deg) scale(${0.92 + 0.08 * s})`}}>
              <div style={{width: iw, height: ih, overflow: 'hidden', borderRadius: 4}}>
                <Img src={staticFile(p.img)} style={{width: '100%', height: '100%', objectFit: 'cover',
                  transform: `scale(${1 + 0.04 * Math.min(1, since / (step * 1.5))})`, transformOrigin: `${fx * 100}% ${fy * 100}%`}} />
              </div>
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  const s = spring({frame: f, fps, config: {damping: 15, stiffness: 170}});
  const flash = ins.flash ? interpolate(f, [0, 2, 9], [0, 0.9, 0], clamp) : 0;
  const [fx, fy] = ins.focus ?? [0.5, 0.5];
  return (
    <AbsoluteFill style={{opacity: op}}>
      <AbsoluteFill style={{overflow: 'hidden'}}>
        <Img src={staticFile(ins.img)} style={{width: '100%', height: '100%', objectFit: 'cover', filter: 'blur(40px) brightness(0.55)', transform: 'scale(1.2)'}} />
      </AbsoluteFill>
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
        <div style={{width: 1000, background: '#fff', padding: 16, borderRadius: 10, boxShadow: '0 30px 60px rgba(0,0,0,0.5)',
          transform: `translateY(${(1 - s) * 60 - 120}px) rotate(${(1 - s) * 4 - 1.5}deg)`, opacity: s}}>
          <div style={{width: '100%', aspectRatio: '16 / 9', overflow: 'hidden', borderRadius: 4}}>
            <Img src={staticFile(ins.img)} style={{width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${1 + 0.05 * (f / dur)})`,
              transformOrigin: `${fx * 100}% ${fy * 100}%`}} />
          </div>
        </div>
      </AbsoluteFill>
      <AbsoluteFill style={{backgroundColor: '#fff', opacity: flash}} />
    </AbsoluteFill>
  );
};
