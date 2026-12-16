export type Shot = {
  id: string;
  kind: 'video' | 'photo';
  src: string; // path under public/
  from: number; // first film frame
  dur: number; // frames, including the overlap with the next shot
  trimStart?: number; // video: first frame inside the mezzanine
  fadeIn?: number; // crossfade frames, overlapping the previous shot
  zoomFrom?: number;
  zoomTo?: number;
  focusX?: number; // 0–1, centre of the slow push
  focusY?: number;
  fit?: 'cover' | 'blur-fit';
  posX?: number; // photo objectPosition (0–1), converted by build_cut.py from the crop centre
  posY?: number;
  stamp?: boolean; // overlay the date stamp
  freezeFrom?: number; // video: freeze from this frame of the shot on (sound keeps playing)
  freezeAt?: number; // video: mezzanine frame to hold
  freezeUntil?: number; // video: hold from the start of the shot until this frame, to skip a blurred whip pan on the first frame
};

// q: someone else's question, drawn as lov-interview-media-creator's question card; hl: the one highlighted word of an answer;
// en: the English line under the Chinese one (bilingual captions)
export type Sub = {from: number; to: number; text: string; q?: boolean; hl?: string; en?: string};
// Location tag at the upper right, under the date stamp.
export type Location = {from: number; to: number; text: string};
// Explanatory graphics, the same four kinds as lov-interview-media-creator. Frames are film frames; equation step at is a film frame.
export type Callout =
  | {kind: 'equation'; from: number; to: number; top?: number; steps: {at: number; text: string; op: string; hl?: boolean}[]}
  | {kind: 'stamp'; from: number; to: number; text: string}
  | {kind: 'number'; from: number; to: number; value: string; unit: string; label: string}
  | {kind: 'arrow'; from: number; to: number; src: string; dst: string; label: string; size?: number};
// Inserts under the captions: a picture-in-picture concept reference card over the speaker, or a full-screen product clip, album of the
// guest's own photos, or one photo card.
export type Insert = {kind: 'ref' | 'broll' | 'album' | 'photo'; from: number; to: number; img: string; trimStart?: number; flash?: boolean;
  focus?: [number, number]; side?: 'left' | 'right'; ref?: {name: string; sub?: string; desc: string; credit: string; ar: number};
  album?: {img: string; ar: number; focus?: [number, number]}[]};
export type Tag = {from: number; to: number; name: string; note?: string; pos?: 'left' | 'right'; top?: number};
// One photo of the title collage: at is the drop frame relative to the card, x/y the centre, crop the normalized source crop [x0, y0, x1, y1]
export type Print = {src: string; at: number; x: number; y: number; w: number; h: number; rot: number; crop: number[]};
// One line of a beat card: at is relative to the card. slam drops in large and shakes the screen; fadeAt dims the line to make room
// for the next one; strikeAt draws a line through that part.
export type BeatPart = {text: string; size: number; accent?: boolean; dx?: number; strikeAt?: number};
export type Beat = {at: number; style?: 'pop' | 'slam'; parts: BeatPart[]; fadeAt?: number; fadeTo?: number};
export type CardSfx = {name: string; db: number; at: number}; // at is a film frame
// sting: the lov-logo-sting brand outro; spec and timing are that Skill's spec.json and timing.json, embedded by build_cut.py.
export type Card = {kind: 'title' | 'end' | 'clip-title' | 'beat' | 'sting'; from: number; dur: number; lines?: string[]; prints?: Print[];
  pos?: 'low' | 'lower'; beats?: Beat[]; dim?: number; spec?: unknown; timing?: unknown;
  // Read by the mix scripts only, never rendered here.
  sfx?: CardSfx[]; musicDb?: number};

export type Timeline = {
  version: string;
  fps: number;
  width: number;
  height: number;
  durationInFrames: number;
  audio?: string;
  shots: Shot[];
  subs: Sub[];
  tags: Tag[];
  cards: Card[];
  stampText: string;
  location?: Location;
  callouts?: Callout[];
  inserts?: Insert[];
};
