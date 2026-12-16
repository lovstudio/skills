import React from 'react';
import {AbsoluteFill, Audio, Freeze, Img, OffthreadVideo, Sequence, interpolate, staticFile, useCurrentFrame, useRemotionEnvironment} from 'remotion';
import {BeatCard} from './BeatCard'; // setup_project.py clones it from lov-media-creator
import {useFonts} from './fonts';
import {CalloutView, CaptionView, InsertView, LocationView} from './InterviewLayers';
import {C, FONT_SANS, FONT_SERIF, THEME, V} from './layout';
import {LogoSting} from './LogoSting'; // setup_project.py clones it from lov-logo-sting, or writes a stub when that Skill is missing
import {SevenSeg} from './SevenSeg';
import {Card, Print, Shot, Tag, Timeline} from './types';

const fill: React.CSSProperties = {position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover'};
const ease = (x: number) => (x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x));

// One shot: video or photo, crossfaded in, with a slow push. Media styles sit on the wrapper so they cover both tags (Studio and the final render use different ones).
const ShotView: React.FC<{s: Shot}> = ({s}) => {
  const f = useCurrentFrame();
  const op = s.fadeIn ? ease(f / s.fadeIn) : 1;
  const z = interpolate(f, [0, s.dur], [s.zoomFrom ?? 1, s.zoomTo ?? 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  // A photo zooms around the centre of the frame, so zoom can only shrink the visible window and never reveals anything past the crop.
  // privacy.py computes its windows with this same geometry; change one and the other must follow.
  const origin = s.kind === 'photo' ? '50% 50%' : `${(s.focusX ?? 0.5) * 100}% ${(s.focusY ?? 0.45) * 100}%`;
  const pos = `${(s.posX ?? 0.5) * 100}% ${(s.posY ?? 0.5) * 100}%`;
  const video = <OffthreadVideo src={staticFile(s.src)} startFrom={s.trimStart ?? 0} muted style={fill} />;
  // A freeze holds the picture only: sound comes from the mix at the root and keeps playing.
  const frozen = s.freezeAt !== undefined && ((s.freezeFrom !== undefined && f >= s.freezeFrom) || (s.freezeUntil !== undefined && f < s.freezeUntil));
  const media = s.kind === 'video'
    ? (frozen ? <Freeze frame={(s.freezeAt ?? 0) - (s.trimStart ?? 0)}>{video}</Freeze> : video)
    : <Img src={staticFile(s.src)} style={{...fill, objectFit: s.fit === 'blur-fit' ? 'contain' : 'cover', objectPosition: pos}} />;
  return (
    <AbsoluteFill style={{opacity: op, backgroundColor: '#000'}}>
      {s.kind === 'photo' && s.fit === 'blur-fit' && (
        <AbsoluteFill style={{transform: 'scale(1.15)', filter: 'blur(38px) brightness(0.62) saturate(1.1)'}}>
          <Img src={staticFile(s.src)} style={fill} />
        </AbsoluteFill>
      )}
      <AbsoluteFill className="media" style={{transform: `scale(${z})`, transformOrigin: origin}}>{media}</AbsoluteFill>
    </AbsoluteFill>
  );
};

// Captions are InterviewLayers.CaptionView: lov-interview-media-creator's answer captions and question card.

// Short Latin or digit runs (AI, IP, 03) sit upright in one cell of vertical text; longer words stay sideways.
const vert = (text: string) => text.split(/([A-Za-z0-9]{1,3}(?![A-Za-z0-9]))/).map((p, i) =>
  i % 2 ? <span key={i} style={{textCombineUpright: 'all'}}>{p}</span> : p);

// Name tag: a small vertical sign at the upper left, in the words the person used for themselves.
const TagView: React.FC<{t: Tag}> = ({t}) => {
  const f = useCurrentFrame();
  const len = t.to - t.from;
  const op = Math.min(ease(f / 5), ease((len - f) / 5));
  const y = (1 - ease(f / 6)) * 14;
  const side: React.CSSProperties = t.pos === 'right' ? {right: 64} : {left: 64};
  const top = (t.top ?? 300) + y;
  return (
    <div style={{position: 'absolute', ...side, top, opacity: op, display: 'flex', flexDirection: t.pos === 'right' ? 'row-reverse' : 'row',
      gap: 14, alignItems: 'flex-start'}}>
      <div style={{background: C.paper, color: C.ink, borderRadius: 6, padding: '20px 12px', boxShadow: `0 6px 18px ${C.shade(0.35)}`,
        writingMode: 'vertical-rl', fontFamily: FONT_SERIF, fontWeight: 800, fontSize: 46, letterSpacing: '0.12em',
        borderTop: `6px solid ${C.logo}`}}>{t.name}</div>
      {t.note && (
        // The dark plate keeps the note readable over pale walls and doors.
        <div style={{writingMode: 'vertical-rl', fontFamily: FONT_SANS, fontWeight: 500, fontSize: 32, color: '#fff',
          letterSpacing: '0.1em', marginTop: 10, background: C.shade(0.55), padding: '12px 8px', borderRadius: 6}}>{vert(t.note)}</div>
      )}
    </div>
  );
};

// One print of the title collage: a white-bordered photo that settles with a slight scale as it lands.
const PrintView: React.FC<{p: Print; f: number}> = ({p, f}) => {
  const t = f - p.at;
  if (t < 0) return null;
  const k = ease(t / 6);
  const [x0, y0, x1, y1] = p.crop;
  const W = p.w / (x1 - x0), H = p.h / (y1 - y0);
  return (
    <div style={{position: 'absolute', left: p.x - p.w / 2 - 14, top: p.y - p.h / 2 - 14, padding: 14, background: '#fbf8f1',
      boxShadow: `0 14px 38px ${C.shade(0.55)}`, transform: `rotate(${p.rot}deg) scale(${1.12 - 0.12 * k})`, opacity: Math.min(1, t / 2 + 0.34)}}>
      <div style={{position: 'relative', width: p.w, height: p.h, overflow: 'hidden'}}>
        <Img src={staticFile(p.src)} style={{position: 'absolute', width: W, height: H, left: -x0 * W, top: -y0 * H}} />
      </div>
    </div>
  );
};

const CardView: React.FC<{c: Card}> = ({c}) => {
  const f = useCurrentFrame();
  // An end card only fades in and holds to the last frame: fading out would flash the undimmed picture before the player loops.
  const op = c.kind === 'end' ? ease(f / 12) : Math.min(ease(f / 12), ease((c.dur - f) / 12));
  if (c.kind === 'title') {
    const lines = c.lines ?? [];
    const prints = c.prints ?? [];
    // A shutter flash as each print lands: brightest on the first, weaker after that, so it does not strobe.
    const flash = prints.reduce((m, p, i) => {
      const t = f - p.at;
      return t < 0 || t > 5 ? m : Math.max(m, (i === 0 ? 0.85 : 0.3) * (1 - t / 5));
    }, 0);
    return (
      <AbsoluteFill style={{opacity: prints.length ? ease(f / 12) : op}}>
        {/* The gradient is this deep on purpose: at 0.55, lettering in the photo behind the second line showed through between its words. */}
        <AbsoluteFill style={{background: `linear-gradient(180deg, ${C.shade(0.0)} 25%, ${C.shade(0.72)} 100%)`}} />
        {prints.length > 0 && <AbsoluteFill style={{background: C.shade(0.55 * ease((f - prints[0].at) / 6))}} />}
        {prints.map((p, i) => <PrintView key={i} p={p} f={f} />)}
        <div style={{position: 'absolute', left: 0, right: 0, top: prints.length ? 1190 : 1010, textAlign: 'center', color: '#fff'}}>
          <div style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: 118, letterSpacing: '0.16em', lineHeight: 1.1,
            textShadow: `0 6px 24px ${C.shade(0.6)}`, transform: `translateY(${(1 - ease(f / 14)) * 18}px)`}}>{lines[0]}</div>
          {lines.slice(1).map((l, i) => (
            // Line two gives strangers the context, so it is a size up from the date and bold. The date stays small.
            <div key={i} style={i === 0
              ? {marginTop: 30, fontFamily: FONT_SANS, fontWeight: 700, fontSize: 54, letterSpacing: '0.1em', opacity: ease(f / 10),
                textShadow: `0 2px 12px ${C.shade(0.7)}`}
              : {marginTop: 16, fontFamily: FONT_SANS, fontWeight: 500, fontSize: 34, letterSpacing: '0.3em', opacity: ease((f - 8) / 12),
                textShadow: `0 2px 10px ${C.shade(0.7)}`}}>{l}</div>
          ))}
        </div>
        {flash > 0 && <AbsoluteFill style={{background: `rgba(255,255,255,${flash})`}} />}
      </AbsoluteFill>
    );
  }
  if (c.kind === 'clip-title') {
    // Single-guest title card. lines are [series, guest name, date]. It clears the face and the captions: use pos 'lower' (lower third) when the face is high in the frame.
    const [series, name, date] = c.lines ?? [];
    const lower = c.pos === 'lower';
    return (
      <AbsoluteFill style={{opacity: op}}>
        <AbsoluteFill style={{background: lower
          ? `linear-gradient(0deg, ${C.shade(0.72)} 0%, ${C.shade(0.4)} 30%, ${C.shade(0)} 48%)`
          : `linear-gradient(180deg, ${C.shade(0.7)} 0%, ${C.shade(0.35)} 22%, ${C.shade(0)} 38%)`}} />
        <div style={{position: 'absolute', left: 0, right: 0, top: lower ? 1130 : 200, textAlign: 'center', color: '#fff',
          transform: `translateY(${(1 - ease(f / 12)) * 14}px)`}}>
          <div style={{fontFamily: FONT_SERIF, fontWeight: 700, fontSize: 40, letterSpacing: '0.32em', opacity: 0.92}}>{series}</div>
          <div style={{fontFamily: FONT_SERIF, fontWeight: 900, fontSize: 104, letterSpacing: '0.12em', lineHeight: 1.15, marginTop: 10,
            textShadow: `0 6px 24px ${C.shade(0.6)}`}}>{name}</div>
          {date && <div style={{fontFamily: FONT_SANS, fontWeight: 500, fontSize: 30, letterSpacing: '0.3em', marginTop: 14, opacity: 0.85}}>{date}</div>}
        </div>
      </AbsoluteFill>
    );
  }
  if (c.kind === 'beat') return <BeatCard beats={c.beats ?? []} dur={c.dur} fontFamily={FONT_SANS} dim={c.dim ?? 0.7} accent={C.ember} />;
  // Brand outro (lov-logo-sting): its sound is a card sfx in the final mix, so no audioSrc here.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if (c.kind === 'sting') return <LogoSting spec={c.spec as any} timing={c.timing as any} intro="black" />;
  // End card: dim plus logo. With pos 'low' the text sits on the lower part of the frame and only that part is dimmed, so faces above stay bright.
  const low = c.pos === 'low';
  return (
    <AbsoluteFill style={{opacity: op}}>
      <AbsoluteFill style={{background: low
        ? `linear-gradient(180deg, ${C.shade(0)} 0%, ${C.shade(0)} 50%, ${C.shade(0.7)} 64%, ${C.shade(0.8)} 100%)`
        : C.shade(0.62)}} />
      <div style={{position: 'absolute', left: 0, right: 0, top: low ? 1180 : 760, textAlign: 'center', color: '#fff'}}>
        {(c.lines ?? []).map((l, i) => (
          <div key={i} style={{fontFamily: FONT_SERIF, fontWeight: 700, fontSize: i === 0 ? 64 : 34, letterSpacing: '0.2em',
            marginBottom: 26, opacity: ease((f - i * 8) / 14)}}>{l}</div>
        ))}
        <Img src={staticFile(THEME.logo)} style={{width: 420, marginTop: 70, opacity: ease((f - 16) / 14)}} />
      </div>
    </AbsoluteFill>
  );
};

export const Film: React.FC<{tl: Timeline; showSafe?: boolean}> = ({tl, showSafe}) => {
  useFonts();
  const {isRendering} = useRemotionEnvironment();
  const frame = useCurrentFrame();
  const stampOn = tl.shots.some((s) => s.stamp && frame >= s.from && frame < s.from + s.dur) &&
    !tl.cards.some((c) => frame >= c.from && frame < c.from + c.dur);
  return (
    <AbsoluteFill style={{backgroundColor: '#000'}}>
      {tl.shots.map((s) => (
        <Sequence key={s.id} from={s.from} durationInFrames={s.dur} name={s.id}><ShotView s={s} /></Sequence>
      ))}
      {/* A warm vignette ties the photos and the video together. */}
      <AbsoluteFill style={{background: 'radial-gradient(ellipse 85% 70% at 50% 46%, rgba(0,0,0,0) 60%, rgba(20,10,0,0.28) 100%)'}} />
      {(tl.inserts ?? []).map((ins, i) => (
        <Sequence key={`ins${i}`} from={ins.from} durationInFrames={ins.to - ins.from} name={`insert ${ins.kind}`}><InsertView ins={ins} /></Sequence>
      ))}
      <div style={{position: 'absolute', top: V.stampTop, right: V.stampRight, opacity: stampOn ? 0.92 : 0}}>
        <SevenSeg text={tl.stampText} height={40} color={C.stamp} />
      </div>
      {(tl.callouts ?? []).map((c, i) => (
        <Sequence key={`co${i}`} from={c.from} durationInFrames={c.to - c.from} name={`callout ${c.kind}`}><CalloutView c={c} /></Sequence>
      ))}
      {tl.location && (
        <Sequence from={tl.location.from} durationInFrames={tl.location.to - tl.location.from} name="location"><LocationView l={tl.location} /></Sequence>
      )}
      {tl.tags.map((t, i) => (
        <Sequence key={`tag${i}`} from={t.from} durationInFrames={t.to - t.from} name={`tag ${t.name}`}><TagView t={t} /></Sequence>
      ))}
      {tl.cards.map((c, i) => (
        <Sequence key={`card${i}`} from={c.from} durationInFrames={c.dur} name={`card ${c.kind}`}><CardView c={c} /></Sequence>
      ))}
      {tl.subs.map((s, i) => (
        <Sequence key={`sub${i}`} from={s.from} durationInFrames={s.to - s.from} name={`sub ${i + 1}`}><CaptionView s={s} /></Sequence>
      ))}
      {/* The preview mix is only for Studio. --muted still downloads a mounted Audio, and renders take their sound from the approved mix, so a missing preview must not stop one. */}
      {tl.audio && !isRendering && <Audio src={staticFile(tl.audio)} />}
      {showSafe && (
        <AbsoluteFill style={{pointerEvents: 'none'}}>
          <div style={{position: 'absolute', left: 0, right: 0, top: 0, height: V.safe.top, background: 'rgba(255,0,0,0.25)'}} />
          <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: V.safe.bottom, background: 'rgba(255,0,0,0.25)'}} />
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
