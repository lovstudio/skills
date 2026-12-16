# promo.json 与镜头库

## promo.json

```jsonc
{
  "schema": "promo-spec/v1",
  "theme": { "primary": "#…", "ink": "#…", "…": "…" },          // references/tokens.md
  "logo": "img/logo-dark.png",                                   // 作者水印（Profile 的浅底版本）
  "badge": "样片 · 配音与出镜为占位",                              // 可选，animatic 角标
  "sfxDir": "promo/sfx",
  "sounds": { "whoosh": "fs-127197.mp3", "click": "fs-687107.mp3" },
  "chapterSound": "wipe", "chapterGain": -10,                     // 每个章节降格时的音效（可选）
  "chapters": [ { "line": "L04", "big": "第一道", "title": "开机", "sub": "副标题" },
                { "line": "L20", "big": "第五道", "title": "重点功能", "panel": true } ],   // panel：大字由该句镜头自己画
  "chaptersEndAt": "L28",                                        // 最后一个门牌在这句开始时退场
  "callouts": { "L03": "出镜句的强调语" },                          // 只用于非章节的出镜句
  "shots": {
    "L01":   { "scene": "maskWord", "topBand": false, "props": { … } },
    "L07#1": { "scene": "outlineWord", "props": { … } },         // 「#1」= 该句第二个分镜
    "L32":   { "scene": "groupPhoto", "merge": true, "props": { … } },
    "L32#1": { "scene": "groupPhoto", "merge": true }            // merge：并入上一段，一镜到底
  },
  "sfx": [ { "at": "L05", "offset": 44, "sound": "whoosh", "gain": -10, "align": "peak" },
           { "at": "ch:L04", "offset": 0, "sound": "wipe", "align": "start" } ]
}
```

- 没写进 `shots` 的出镜句保持出镜；没写进 `shots` 的 split / broll 句退回口播静图（`still`），make_timeline 会报 `unmapped`。
- 坐标单位：`texCam` 的 `keys / cursor / clicks / box / dim / callout.ax,ay` 用纹理像素；`callout.y`、`chip.y` 用面板像素
  （split 面板 1080×910，broll 面板 1080×1180）；时间都是该镜头的相对帧。

## 镜头库（assets/starter/src/sc/scenes.tsx）

| 组件 | 对应镜头卡（video-shotcraft） | 用途 | 主要 props |
| --- | --- | --- | --- |
| `maskWord` | text-as-mask | 开场：一个词或版本号里透出产品视频；可冲入字形接管全屏 | `word, eyebrow, sub, video, zoomAt[x,y], size, top` |
| `stackList` | list-stack-press | 总览：≤ 6 张卡加速摞起，计数器逐张跳 | `unit, items[[标题, 副标题]]` |
| `texCam` | PageCam + cursor-flyover | 真实页面、示意图、文档截图的 2.5D 推拉；多段之间柔和溶接 | `phases[{from, src, tw, th, keys, float, cursor, clicks, rings, dim, box, callout, chip, window, source}]` |
| `clipChecklist` | ClipCard + row-embed | 产品动画在上，未勾选的结果清单在下 | `video, videoNote, title, rows[], pending` |
| `outlineWord` | outline-word-fill | 一个关键词空心落定后一帧填实，配「待实测」 | `word, label, fillAt` |
| `timeTravel` | timeline-travel | 时间推移（关机过夜、跨天、跨版本） | `ticks[[标题, 副标题]], night, card{src, tw, th, crop, scale}, checkTitle, rows[], rowNote` |
| `cardStack` | research-card-stack-scroll | 数据规模：N 张纸卡加速堆叠 | `count, unit, note, cardLabel` |
| `glassType` | glass-pill-dictation-typing | 目标、需求一句话（光随打字熄灭） | `label, text, chips[]` |
| `chartStream` | chart-live-moves · oscilloscope-stream | 走势示意（必须标示意） | `title, xLabel, yLabel, shape: fall|rise, pending` |
| `docWrite` | document-typewriter-reveal | 生成内容的版位 | `title, pending` |
| `docReview` | scanline-annotate-focus | 对生成内容的标注版位 | `title, blocks[2], pending` |
| `chargeWord` | gradient-word-sweep | 全片重点词充能，再推出产品资料截图并高亮两行 | `eyebrow, word, image{src, w, h, crop, scale, header, boxes, source}` |
| `formRoll` | DigitRoll + 克隆卡 | 按文档字段名搭的表单：步进器加一、卡片分身、提交 | `title, fields[[k, v]], roll{key, prefix, from, to}, counter{label, from, to}, node{…}, button, clickPlus, clickGo, source` |
| `retype` | typewriter-moves · error-retype | 命令或参数被改写（AI 改参数） | `title, prefix, before, after, suffix, status, agent` |
| `trackCompare` | — | 同一任务的多条轨道，结果全部待实测 | `title, tracks[[a, b]], metric, note` |
| `bento` | wall-reveal-moves · bento-light-up（浅底版） | 面板、资源格逐格点亮 | `groups[[标题, 副标题]], tiles, tileLabel, metric, pending` |
| `tearCards` | tear-streak-transitions · glitch-displace | 作者停掉某个对象：条带撕裂后熄灭 | `cards[[标题, 角色]], target, label` |
| `lockOn` | fui-hud-moves · reticle-lock-on | 诊断指向某个对象，原因待实测 | `cards, target, label, pending` |
| `rowTable` | row-embed | 结果总表：行加速落位，结果列待实测 | `title, column, rows[[a, b]]` |
| `groupPhoto` | outro-group-photo-launch | 收场：全片道具围住产品字标 | `word, accent, line, pending, video, props[{kind: tex|chip|stat|power|pair|reticle, x, y, r, …}]` |
| `still` | — | 未映射句的退路：口播静图慢推 | `src, fit` |

公共件（kit.tsx）：`Stage`（网格舞台）、`Cam`（PageCam，CSS zoom 保证 3D 下文字锐度）、`Cursor` / `Ripple` / `cursorAt` / `press`、
`Roll` / `stepPos`（里程计数字）、`Pending` / `Slot`（诚实占位）、`Callout`（重排关键字标注）、`SourceTag`、`DocImg`（悬浮截图卡）、
`Flash`（0.35 柔和溶接，不算全画面冲击）、`applyTheme`。

## 选镜原则

- 每个必须展示的功能至少一个清楚的镜头；同一手法全片只当一次主角（`texCam` 是地基，可多次，但每次的动作要不同：推近、点击、溶接）。
- 能量曲线：低开（maskWord）→ 总览（stackList）→ 中低交替 → 重点功能峰值（chargeWord）→ 冲击（tearCards）→ 回落（rowTable）
  → 判断句留白 → 收场峰值（groupPhoto）。全画面级冲击 ≤ 3 处。
- 信息密集的镜头（表单、表格、清单）正视；风格化倾斜只给入场。
- 新镜头类型：先读 video-shotcraft 对应卡片与 demo 源码，按卡片参数实现，并在本表补一行。
