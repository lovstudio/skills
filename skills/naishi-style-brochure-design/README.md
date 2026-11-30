# 奈势风格宣传册设计 · Naishi Style Brochure Design

![Version](https://img.shields.io/badge/version-0.1.1-CC785C)

把奈势 AI 宣传册的方形册页主题迁移到你的品牌：纯白底、冷灰圆角卡片、常规字重的双色大标题、深色数字条。
文字、数字、照片、Logo 与二维码全部是你自己的。交付原生可编辑的 PPTX、矢量 PDF、全稿预览和一份记录
版本、来源与校验结果的 manifest。

本 Skill 与奈势 AI 没有关联，只迁移版式与配色手法，不附带它的任何素材。

![案例：总览页与理念页，上排品牌色、下排参考紫](cases/shougongchuan-2026-11-30/output-pages.jpg)

## 安装

```bash
npx lovstudio skills add naishi-style-brochure-design -g -y
```

本地开发时，在本仓库根目录把源目录链接到 Agent 的 Skills 目录：

```bash
ln -s "$(pwd)" "${LOVSTUDIO_SKILLS_INSTALL_DIR:?请设置本地 Skills 目录}/lov-naishi-style-brochure-design"
```

## 使用

- 「按奈势宣传册的风格，给我们工作室做一份品牌手册，强调色用我们的品牌色。」
  输入：品牌资料、提纲、现场照片、白底用官方 Logo、公开二维码。输出：一套方形品牌手册（PPTX、PDF、预览）。
- 「强调色我拿不准，品牌色和原来的紫色各出一版。」
  输出：同一份页面的两套成品，并排预览供选择。

直接运行脚手架：

```bash
python3 scripts/new_deck.py --out <输出目录> --slug <品牌>-品牌手册-YYYY-MM-DD \
  --brand-name <品牌名> --logo <白底用官方 Logo> --accent '#RRGGBB' --with-reference --npm-install
cd <输出目录>/<slug>/build && node render-deck.mjs --variant=brand --qa
python3 scripts/run_gates.py <输出目录>/<slug> --variant=brand
```

起步页只演示六种页型；正式页面写进新的 `pages-*.mjs` 并在 `pages.mjs` 里替换起步模块，门禁才会通过。

## 风格要点

- 1080 × 1080 方形册页，纯白底，冷灰卡片 `#F6F6F8`，近黑色块 `#262626`。
- 大标题常规字重、两行、第二行用强调色；封面一行双色，下面留白。
- 强调色两种来源：品牌主色，或参考册的紫 `#6854E4`。
- 没有吉祥物；字体是 PingFang SC 与 Avenir Next，参考册用的 MiSans 不随 Skill 提供。

完整的风格契约见 [`references/naishi-style.md`](references/naishi-style.md)。

## 用户 Profile（跨 session）

`skill.yaml` 声明了 `user-profile/v1`：品牌名、标语、官网、白底用 Logo、品牌主色与公开二维码从共享
Profile 读取；强调色默认选择与禁用词表位置存在本 Skill 的记录里。用户直接说出的长期偏好由
`scripts/profile_store.py` 写回。详见 [`references/user-profile.md`](references/user-profile.md)。

## 原子组合

[`references/skill-composition.md`](references/skill-composition.md) 记录了相邻 Skill 的检查结果：本 Skill 自带
渲染引擎、主题与门禁，不隐式依赖其他 Skill；16:9 的品牌介绍交给 `lov-branding-deck-creator`。

## 可信度卡与用户案例

- `skill-card.yaml` / `skill-card.md`：用途、依赖、风险、输出与维度地图。
- `cases/cases.json`：手工川工作室品牌手册案例，含门禁记录与证据图。
- `pricing-card.yaml`：价值锚点、交付边界与复评条件。

## 质量门

```bash
python3 scripts/validate_skill.py .
```

## 依赖

- `lov-branding-consistency`
- Node.js 18+（playwright、pptxgenjs、sharp），已安装的 Google Chrome
- Python 3.8+（pypdf、fontTools；校验脚本需要 PyYAML）
- PingFang SC 与 Avenir Next；macOS 的 `qlmanage` 与 `swift` 用于 Quick Look 对比和二维码解码

## License

MIT
