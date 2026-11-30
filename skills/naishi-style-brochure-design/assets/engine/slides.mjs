// 入口（品牌色）：强调色取 deck.config.json → theme.accent。页面登记在 pages.mjs。
import { makeTheme } from './theme-naishi.mjs';

export const { C, css, buildSlides } = makeTheme('brand');
