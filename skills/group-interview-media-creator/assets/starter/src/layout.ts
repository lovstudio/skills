// The one set of layout constants for the 1080x1920 film: captions, tags and cards all read from here.
// Brand values come from theme.json, which setup_project.py writes from project.json. They stay out of the
// timelines, so a timeline JSON stays byte-comparable across brands and builds.
import rawTheme from './theme.json';

export type Theme = {
  series: string;
  issue: string;
  stamp: string;
  logo: string; // path under public/
  fontSans: string; // path under public/
  fontSerif: string; // path under public/
  palette: {paper: string; ink: string; ember: string; logo: string; stamp: string; issue: string};
};

export const THEME = rawTheme as unknown as Theme;

export const V = {
  width: 1080,
  height: 1920,
  fps: 30,
  safe: {top: 160, right: 46, bottom: 260, left: 46},
  // Lower edge of the caption block: the bottom 260 px belong to the platform's description, progress and action bar, plus 20 px of slack.
  subtitleBottom: 1920 - 280,
  // Answers are lov-interview-media-creator's big captions: heavy white with a dark stroke, one highlighted word, an English line under them.
  // check_timeline.py measures lines with these numbers: 14 CJK characters at 66 px fit 980 px.
  subtitleMaxWidth: 980,
  subtitleSize: 66,
  subtitleEnSize: 36,
  questionSize: 48, // someone else's question, in the question card
  questionEnSize: 30,
  stampTop: 196,
  stampRight: 70,
  locationTop: 262, // location tag, under the date stamp on the right; name tags own the upper left
  equationTop: 300, // equation chips; keep them off the time a name tag is up
  calloutTop: 1010, // stamp, number and arrow sit on the chest, above the captions
};

export const FONT_SANS = 'FilmSans';
export const FONT_SERIF = 'FilmSerif';

export const C = {
  paper: THEME.palette.paper,
  ink: THEME.palette.ink,
  ember: THEME.palette.ember,
  logo: THEME.palette.logo,
  stamp: THEME.palette.stamp,
  issue: THEME.palette.issue,
  // The question card's edge and glowing bar (lov-interview-media-creator Profile records.question_card: dark card, blue edge, glowing bar).
  blue: '#4C7DFF',
  glow: '#7FA3FF',
  card: 'rgba(10, 13, 36, 0.84)',
  shade: (a: number) => `rgba(18, 12, 6, ${a})`,
};
