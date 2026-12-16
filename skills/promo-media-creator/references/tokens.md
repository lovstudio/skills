# 从产品官网提取视觉 tokens

全片的字幕、标题、标签、按钮、封面只用这一套颜色。先读，再写进 `promo.json` 的 `theme` 与 `cover.json` 的 `theme`。

## 读取（ego-browser）

在 `ego-browser nodejs` 里打开官网首页（和一个主要产品页），执行：

```js
const t = await page.evaluate(() => {
  const vars = {};
  for (const sheet of [...document.styleSheets]) { try { for (const r of sheet.cssRules) {
    if (r.selectorText === ':root' || r.selectorText === ':root,:host') for (const n of r.style) if (n.startsWith('--')) vars[n] = r.style.getPropertyValue(n).trim();
  } } catch (e) {} }
  const pick = (sel) => { const e = document.querySelector(sel); if (!e) return null; const c = getComputedStyle(e);
    return { sel, font: c.fontFamily.slice(0, 60), size: c.fontSize, weight: c.fontWeight, ls: c.letterSpacing, color: c.color, radius: c.borderRadius }; };
  const btns = [...document.querySelectorAll('a,button')].filter(e => e.offsetWidth > 60 && getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)').slice(0, 6)
    .map(e => { const c = getComputedStyle(e); return { text: e.textContent.trim().slice(0, 12), bg: c.backgroundColor, bgimg: c.backgroundImage.slice(0, 160), color: c.color, radius: c.borderRadius }; });
  const freq = {};
  for (const e of [...document.querySelectorAll('*')].slice(0, 4000)) { const c = getComputedStyle(e);
    for (const k of ['color', 'backgroundColor', 'borderTopColor']) { const v = c[k]; if (v && v !== 'rgba(0, 0, 0, 0)') freq[v] = (freq[v] || 0) + 1; } }
  return { vars, h1: pick('h1'), h2: pick('h2'), p: pick('main p') || pick('p'), btns, top: Object.entries(freq).sort((a, b) => b[1] - a[1]).slice(0, 24) };
});
console.log(JSON.stringify(t));
```

同一次会话里顺手列出大图与视频（`img`、`video` 的 `currentSrc`、natural 尺寸），作为 Step 2 的素材候选；下载前先报批。

## 写成 theme

| 字段 | 来源 | 用途 |
| --- | --- | --- |
| `primary` / `primaryDeep` | `--primary`、主按钮底色；深一档用于文字 | 强调、编号、按钮、字幕强调词 |
| `accent` / `glow` | 品牌渐变里的第二色、浅色晕 | 扫光、标注、舞台光 |
| `gradient` | 主按钮或 Hero 的 `background-image` | 品牌字、封面强调行 |
| `ink` / `body` / `muted` | 标题色、正文色、弱文字色 | 全部文字 |
| `panel` / `bg` / `grid` / `line` | 页面底色、卡片底、网格线、分隔线 | 舞台与卡片 |
| `alert` / `alertInk` | 品牌里的提醒色（没有就用橙色）；文字用深一档 | 只用于故障、待实测、待确认 |
| `capInk` | 最深的文字色 | 字幕描边 |
| `radius` | `--radius` 或卡片圆角 | 卡片圆角 |

规则：

- 官网是浅色主题就做浅色片，不另造一套暗场「宣传片皮肤」；偏离要写进 spec 的「刻意偏离」。
- 字体按官网的家族族系选工程内可复现的同类字体（如 system-ui 的苹方 → Noto Sans SC 可变字体），写明理由。
- 作者的 Logo 水印选和浅底对比足够的版本（Profile 里的深色或彩色版），白色版在浅底上会消失。
