// The one font loader. The film and both covers use it, so a font file only has to be named in theme.json.
import {useEffect, useState} from 'react';
import {cancelRender, continueRender, delayRender, staticFile} from 'remotion';
import {FONT_SANS, FONT_SERIF, THEME} from './layout';

let loaded: Promise<void> | null = null;

const load = () => {
  if (!loaded) {
    loaded = Promise.all([
      new FontFace(FONT_SANS, `url(${staticFile(THEME.fontSans)}) format('truetype')`, {weight: '100 900'}).load(),
      new FontFace(FONT_SERIF, `url(${staticFile(THEME.fontSerif)}) format('truetype')`, {weight: '200 900'}).load(),
    ]).then((faces) => {
      faces.forEach((f) => (document.fonts as unknown as {add: (x: FontFace) => void}).add(f));
    });
  }
  return loaded;
};

// Hold each frame until the fonts are in, otherwise the first frames fall back to a system font.
// A font that fails to load stops the render: a finished film in the wrong typeface is easy to miss.
export const useFonts = () => {
  const [handle] = useState(() => delayRender('fonts'));
  useEffect(() => {
    load().then(() => continueRender(handle)).catch((err) => {
      cancelRender(new Error(`Could not load public/${THEME.fontSans} or public/${THEME.fontSerif} (${err}). Run setup_project.py with --font-sans and --font-serif.`));
    });
  }, [handle]);
};
