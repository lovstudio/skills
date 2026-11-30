---
name: lov-image-style
description: >
  用内置风格库把照片或参考图重绘成指定风格（Zine 撕纸构图、Riso 孔版、蓝图、水墨、新海诚式动画光影等），也可文生图，并按风格逐项质检。Use when 用户说“把这张图风格化”“换成 zine 风”或 “stylize this photo”。
license: MIT
compatibility: "Portable Agent Skills format. Requires Python 3.8+, network access to OpenRouter with OPENROUTER_API_KEY, and an agent that can view images."
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.2.0"
  card_standard: lovstudio/skill-card/v1
  content_class: microcopy
  tags:
    - image-generation
    - style-transfer
    - image-to-image
    - zine
    - riso
    - blueprint
    - ink-wash
    - anime-skyscape
---

# 图像风格工坊 · Image Style Studio

把一张照片或参考图按风格库里的一种风格重新做一遍：画面仍然认得出来，风格是重建出来的，
不是叠在照片上的滤镜。每种风格自带 Prompt 模板、参数、质检项和已知失败的修法；库可以
一次加一种风格地长大。

## Triggers

### Activate when

- 用户说“把这张图风格化”“按 zine 风格做一版”“做成孔版印刷/蓝图/水墨风”“做成新海诚风格”“换个风格再出一版”。
- 用户给出照片和一种风格名（或一个风格仓库、参考样图），要一张风格化的成图。
- 用户要比较风格：“几种风格都试一下”“做一张风格对比图”“原图和成品放一起看”。
- 用户要往风格库里加新风格：“把这个风格加进去”“新增一种风格”。
- The user asks to “stylize this photo”, “turn this into a zine poster”, “make a
  blueprint / Riso / ink-wash version”, “compare a few styles”, or “add a new style
  to the library”.

### Do not activate when

- 单人照片要做身份保真的头像：用 `lov-riso-portrait`、`lov-bw-portrait` 或 `lov-professional-portrait`。
- 只要从参考设计里提炼视觉 DNA 和复刻 Prompt，不出图：用 `lov-visual-clone`。
- 按用途生成没有指定风格的配图、图文布局：用 `lov-image-creator`。
- 带真实文案层级的活动海报、封面：用 `lov-event-poster`、`lov-channels-cover` 等设计 Skill。
- 给现有图片加说明底栏或 Logo：用 `lov-image-decorator`。
- 文章文风模仿：用 `lov-style-clone`（文字，不是图像）。

## Style library

| id | 名称 | 适合的输入 | 默认比例 | 风格文件 |
|---|---|---|---|---|
| `zine-composition` | Zine 构图 | 建筑、街道、工业、桥梁、风景 | 2:3 | [zine-composition.md](references/styles/zine-composition.md) |
| `riso-print` | Riso 孔版 | 街景、静物、旅行照片 | 4:5 | [riso-print.md](references/styles/riso-print.md) |
| `blueprint` | 蓝图 | 建筑、机械、工业设施、产品 | 保持原图 | [blueprint.md](references/styles/blueprint.md) |
| `ink-wash` | 水墨 | 山水、古建、树木、工业遗址 | 4:3 / 3:4 | [ink-wash.md](references/styles/ink-wash.md) |
| `anime-skyscape` | 动画光影（常被称作新海诚风格） | 街道、天台、车站、河岸等带天空的日常场景 | 保持原图 | [anime-skyscape.md](references/styles/anime-skyscape.md) |

Every style in the table has at least one real case in `cases/cases.json`. To add one,
follow [style-authoring.md](references/style-authoring.md).

## User Profile (cross-session)

Read the `user-profile/v1` contract declared in `skill.yaml` on every run. Resolve in
this order: current request, project context, `skills.lov-image-style.records`, shared
preferences, shared user/brand Profile, safe defaults.

Skill records this Skill understands: `records.default_style`, `records.default_accent`,
`records.label_language`, `records.output_dir`, `records.filename_pattern`. When the
user directly states one of these as a lasting preference ("以后 zine 都用克莱因蓝"),
save it with:

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" record \
  --skill-id lov-image-style --path records.default_accent --value '"klein-blue"' --confirm
```

and report the saved path. Source images, prompts, results and API keys never go into
the Profile. See `references/user-profile.md`.

## Skill Group Composition

Read `references/skill-composition.md` before handing work to an adjacent Skill. This
Skill owns "a styled image from a source image and a named style"; neighbors are
optional handoffs by file, never hidden dependencies.

## Workflow (MANDATORY)

### Step 0: Resolve root and runtime

1. Resolve `SKILL_DIR` (environment, or the installed Skill directory).
2. Confirm `scripts/generate.py`, `references/quality-gate.md` and the chosen style file exist.
3. Confirm `OPENROUTER_API_KEY` is set by checking the variable name only; never print it.
   If it is missing and the host offers no equivalent top-quality image-to-image tool,
   stop and say what is missing. Never substitute a filter, a lower-tier model or a
   prompt-only answer without saying so.

### Step 1: Pick the style

- The user named a style in the table → use it.
- The user named a look that is not in the table, or gave a style repository or sample
  → follow `references/style-authoring.md` (extract the look in your own words, credit
  the source, run one real case) before producing the requested image.
- No style named → choose from the "适合的输入" column, say which one and why in one line.
- Read the chosen style file to the end.

### Step 2: Inspect the source

Do the style file's "Inspect the source" list on the actual image: named structures,
perspective, source medium, lighting, existing text, and the facts available for any
labels. Use only what the image or the user gives; do not invent places, dates,
coordinates or dimensions.

### Step 3: Write the prompt

Fill every bracket of the style's prompt template with concrete observations and the
resolved parameters (accent, inks, labels, aspect). Save the final prompt as a UTF-8
file beside the output, named like the output with `.prompt.txt`. User extras go at the
end as a short creator note; they never remove the style's faithfulness rules.

### Step 4: Generate

```bash
python3 "$SKILL_DIR/scripts/generate.py" \
  --prompt-file <out-base>.prompt.txt \
  --image <source-image> \
  --out <out-base> \
  --aspect <style default or user choice> \
  --size 2K
```

- Omit `--image` only for text-to-image requests; the style still applies.
- Output location: the user's or project's convention, else `records.output_dir`, else
  `./output/images/`. Name: `records.filename_pattern`, else
  `<topic>-<style>-<YYYY-MM-DD>-v0.N`. Never overwrite an earlier version.
- `2K` is the verified size: 2:3 → 1664×2496, 4:5 → 1792×2240, 4:3 → 2304×1728,
  16:9 → 2560×1440. Without it the model returns about 1K (832×1248 at 2:3).
  Each 2K call has cost USD 0.28–0.40.
- The script retries network errors, stops on 4xx, and prints one JSON line with the
  saved path, pixel size and cost. It never opens a viewer.

### Step 5: Check

Run `references/quality-gate.md`, then the style's own checks. One failed major check →
tighten the prompt with the style's failure-mode fix and regenerate once. Report any
defect that remains.

### Step 6: Deliver

Show the image, then report: path and pixel size, style and parameters, what stayed
faithful to the source, check results, cost, and the prompt file path. For another
variant ("换成克莱因蓝再出一版"), change only that parameter in the saved prompt, write
it as the next version, and keep earlier files.

## Compare mode

Use it when the user wants to see styles side by side, or whenever two or more results
of the same source exist and the user is choosing between them.

1. Run Steps 2–5 once per requested style on the same source (default: every style in
   the table whose "适合的输入" fits the source). Generations are independent and may run
   in parallel; check each result on its own before comparing.
2. Lay out the source and the accepted results with `scripts/compare_sheet.py`. Each
   image is shown whole in an equal cell, labeled with its style name; labels are real
   text typeset by a local Chrome/Chromium/Edge, never drawn by the image model.

   ```bash
   python3 "$SKILL_DIR/scripts/compare_sheet.py" --out <out-base>-compare.png \
     --size 2390x1000 --label-size 52 \
     --item "原图=<source>" --item "Zine 构图=<zine.png>" --item "水墨=<ink.png>"
   ```

   - `--size 2390x1000 --label-size 52`: one wide card or slide; labels stay legible
     when the sheet is shown about 500 px wide.
   - `--size 2400x1600 --cols 3`: a larger review sheet; add `--title` when useful.
   - Before/after for one style: two items, source first.
3. Read the labels on the rendered sheet, then deliver the sheet first and the
   individual images after it, with each style's parameters and check result. Without
   a local browser, pass `--html-only --html <path>` and deliver the HTML.

## Completion Criteria

- The output exists at the reported path with the requested aspect and size.
- The source scene is recognizable; nothing is duplicated or invented.
- The style's own checks pass, or the remaining defect is stated.
- All visible text was read at 100% crop.
- The final prompt file is saved next to the image.

## Dependencies

- Python 3.8+ (standard library only) for `scripts/generate.py` and `scripts/compare_sheet.py`
- A local Chrome, Chromium or Edge to render comparison sheets (`--browser` or
  `CHROME_PATH` to point at one)
- `OPENROUTER_API_KEY` with credit for `openai/gpt-5.4-image-2` (override with
  `--model` or `IMAGE_STYLE_MODEL`)
- An agent runtime that can view images for the quality gate
- Model calls are billed by the provider; the Skill itself is free
