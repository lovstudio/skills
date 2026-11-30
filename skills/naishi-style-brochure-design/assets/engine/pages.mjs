// 页面登记处：两个入口（slides.mjs、slides-ref.mjs）共用这一份顺序。
// 正式页面写在新的 pages-*.mjs 里，每个模块 export default (ctx) => [page({...}), …]，在 PAGES 里按出场顺序登记。
// pages-starter.mjs 只演示页型写法；run_gates.py 发现它仍在 PAGES 里时判为不通过。
import starter from './pages-starter.mjs';

export const PAGES = [starter];
