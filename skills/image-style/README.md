# 图像风格工坊 · Image Style Studio

![Version](https://img.shields.io/badge/version-0.2.0-CC785C)

把一张照片或参考图按风格库里的一种风格重新做一遍：画面认得出来，风格是重建出来的，
不是滤镜。每种风格都带 Prompt 模板、参数、质检项和实跑出来的失败修法；风格库可以一次
加一种地长大。

## 内置风格

![同一张图，五种风格：原图、Zine 构图、Riso 孔版、蓝图、水墨、动画光影](https://raw.githubusercontent.com/lovstudio/skills/main/skills/image-style/cases/artifacts/compare-five-styles.jpg)

| id | 名称 | 适合 | 默认比例 |
|---|---|---|---|
| `zine-composition` | Zine 构图：手撕照片 + 结构线延伸 + 单一强调色 | 建筑、街道、工业、风景 | 2:3 |
| `riso-print` | Riso 孔版：2–3 色套印、网点、错版 | 街景、静物、旅行照片 | 4:5 |
| `blueprint` | 蓝图：普鲁士蓝晒图上的白色工程线稿 | 建筑、机械、工业设施 | 保持原图 |
| `ink-wash` | 水墨：浓淡墨色、干笔、留白 | 山水、古建、工业遗址 | 4:3 / 3:4 |
| `anime-skyscape` | 动画光影：发光的大天空、积云、倒影，常被称作新海诚风格 | 街道、天台、车站等带天空的日常场景 | 保持原图 |

同一张首钢二高炉图跑过全部五种风格；动画光影另外用一张文生图生成的普通街景测试。见
[`cases/cases.json`](cases/cases.json) 与 [`cases/artifacts/`](cases/artifacts/)。
风格只用画面特征描述，生成 Prompt 不写在世艺术家的名字，也不复刻具体作品、场景或角色。

## 安装

本地源码安装（在本仓库根目录执行）：

```bash
mkdir -p "${LOVSTUDIO_SKILLS_INSTALL_DIR:?请设置本地 Skills 目录}"
ln -s "$(pwd)" "$LOVSTUDIO_SKILLS_INSTALL_DIR/lov-image-style"
```

从 Lovstudio 官网安装（详情页：https://lovstudio.ai/skills/image-style）：

```bash
npx lovstudio skills add image-style -g -y
```

## 使用

- “把这张照片做成 zine 构图海报” → `zine-composition`，2:3，默认朱红强调色。
- “换成克莱因蓝再出一版” → 只改强调色参数，另存为下一个版本。
- “这张厂房做成蓝图风” → `blueprint`，保持原图比例，只有右下角标题栏有字。
- “几种风格都试一下，放一起对比” → 对比模式：每种风格各跑一次，再用
  `scripts/compare_sheet.py` 把原图和成品排成一张对比图，每张都完整显示。
- “把这个仓库的风格加进风格库” → 按 [`references/style-authoring.md`](references/style-authoring.md)
  提炼、实跑一次、登记案例。

直接调用生成脚本：

```bash
export OPENROUTER_API_KEY=...   # 只在当前 shell 设置
python3 scripts/generate.py --prompt-file out/poster.prompt.txt \
  --image photo.jpg --out out/poster-v0.1 --aspect 2:3 --size 2K
python3 scripts/generate.py --prompt-file out/poster.prompt.txt \
  --image photo.jpg --out out/poster-v0.1 --dry-run   # 不调用 API，只检查请求
```

拼对比图（需要本机有 Chrome、Chromium 或 Edge）：

```bash
python3 scripts/compare_sheet.py --out out/compare.png --size 2390x1000 --label-size 52 \
  --item "原图=photo.jpg" --item "Zine 构图=out/poster-v0.1.png" --item "水墨=out/ink-v0.1.png"
```

两个脚本都只用 Python 标准库。生成脚本网络错误自动重试，4xx 直接停；输出一行 JSON（路径、像素尺寸、
费用），不会自动打开图片。2K 实测尺寸：2:3 → 1664×2496，4:5 → 1792×2240，
4:3 → 2304×1728，16:9 → 2560×1440；单次费用约 USD 0.28–0.40。

## 用户 Profile（跨 session）

`skill.yaml` 声明了 `user-profile/v1`。本 Skill 认识这些长期记录：
`records.default_style`、`records.default_accent`、`records.label_language`、
`records.output_dir`、`records.filename_pattern`。用户明确说“以后都这样”时，用
`scripts/profile_store.py record ... --confirm` 写回并报告路径。详见
[`references/user-profile.md`](references/user-profile.md)。

## 原子组合

相邻 Skill 的分工记录在 [`references/skill-composition.md`](references/skill-composition.md)：
人像头像走 `lov-riso-portrait` / `lov-bw-portrait`，提炼参考设计的视觉 DNA 走
`lov-visual-clone`，加说明底栏走 `lov-image-decorator`。全部是可选的文件交接。

## 致谢

`zine-composition` 的审美方向参考了公开仓库
[ink7011/zine-composition-beauty](https://github.com/ink7011/zine-composition-beauty)。
该仓库没有 LICENSE 文件，本 Skill 的文字均为重写，没有复制其原文。

## 质量门

```bash
python3 scripts/validate_skill.py .
```

## 依赖

- Python 3.8+（生成脚本只用标准库；校验脚本需要 PyYAML）
- `OPENROUTER_API_KEY`
- `lov-branding-consistency`（成图里的少量标注文字属于读者可见文本）

## License

MIT
