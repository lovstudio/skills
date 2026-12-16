import {Composition} from 'remotion';
import {Cover, CoverProps} from './Cover';
import {CoverSign, SignCoverProps} from './CoverSign';
import {Film} from './Film';
import {THEME} from './layout';
import {timelines} from './timelines';
import {Timeline} from './types';

const all = timelines as unknown as Record<string, Timeline>;
// A project may have no main film yet, or only single-guest films.
const main: Timeline | undefined = all.main;

// Composition ids may not contain underscores, and timeline keys may. Render scripts have to apply the same mapping.
const clipId = (name: string) => `Clip-${name.replace(/_/g, '-')}`;

// Real covers always arrive through --props. These defaults only keep the compositions listed and openable in Studio.
const coverDefault: CoverProps = {
  bg: '', focusX: 0.5, focusY: 0.5, zoom: 1, titleTop: 300, series: THEME.series, stamp: THEME.stamp,
  lines: [[{text: '标题', size: 160}]],
};
const signDefault: SignCoverProps = {bg: '', window: [0, 0, 1, 1], layout: 'top', name: THEME.series, issue: THEME.issue};

export const Root = () => (
  <>
    {Object.entries(all).map(([name, tl]) => (
      <Composition key={name} id={name === 'main' ? 'MainVertical' : clipId(name)} component={Film}
        defaultProps={{tl, showSafe: false}} durationInFrames={tl.durationInFrames} fps={tl.fps} width={tl.width} height={tl.height} />
    ))}
    {main && (
      <Composition id="MainVerticalSafeArea" component={Film} defaultProps={{tl: main, showSafe: true}}
        durationInFrames={main.durationInFrames} fps={main.fps} width={main.width} height={main.height} />
    )}
    <Composition id="Cover3x4" component={Cover} durationInFrames={1} fps={30} width={1080} height={1440}
      defaultProps={coverDefault} />
    <Composition id="CoverSign3x4" component={CoverSign} durationInFrames={1} fps={30} width={1080} height={1440}
      defaultProps={signDefault} />
    <Composition id="Cover4x3" component={Cover} durationInFrames={1} fps={30} width={1440} height={1080}
      defaultProps={{...coverDefault, titleTop: 200}} />
  </>
);
