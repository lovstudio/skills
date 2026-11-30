---
name: lov-naishi-style-brochure-design
description: >
  克隆奈势 AI 宣传册的方形册页设计：纯白底、冷灰圆角卡片、常规字重双色标题，换成当前品牌的资料与照片，输出可编辑 PPTX、矢量 PDF 与预览。Use when “奈势式品牌手册”“clone the Naishi brochure design”.
license: MIT
compatibility: >
  Portable Agent Skills format. Node.js 18+ with playwright, pptxgenjs and sharp;
  installed Google Chrome; Python 3.8+ with pypdf and fontTools; PingFang SC and
  Avenir Next fonts. macOS qlmanage and swift for the Quick Look comparison and QR decoding.
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.1.1"
  display_name: 奈势风格宣传册设计 · Naishi Style Brochure Design
  card_standard: lovstudio/skill-card/v1
  content_class: authored-prose
  tags:
    - brand-brochure
    - design-cloning
    - square-layout
    - pptx
    - pdf
---

# 奈势风格宣传册设计 · Naishi Style Brochure Design

把奈势 AI 宣传册的版式与主题迁移到当前品牌：1080 × 1080 方形册页，纯白底、冷灰圆角卡片、
常规字重的双色大标题、粗体数字、深色数字条。文字、数字、照片、Logo 与二维码全部是当前品牌自己的。
交付原生可编辑的 PPTX（文字都是文本框，带演讲备注）、矢量 PDF、全稿预览图，以及记录版本、
素材出处和校验结果的 `deck-manifest.md`。本 Skill 与奈势 AI 没有关联，也不附带它的任何素材。

## Triggers

### Activate when

- 「按奈势宣传册的风格，给我们做一份品牌手册」「做一份奈势风格的宣传册」。
- 「做一份方形册页的品牌手册，白底、灰卡片、双色标题那种」。
- 「手册的主题要和奈势那份宣传册对齐，强调色用我们自己的」。
- "Make a square brand brochure in the Naishi style."
- "Clone the Naishi brochure design for our brand."

### Do not activate when

- 16:9 的品牌介绍 PPT、刊例式介绍，或参考另一份稿件重做结构：交给 `lov-branding-deck-creator`。
- 投资人 BP、融资路演：交给 `lov-bp`。
- 单张海报、长图或一页纸：交给 `lov-event-poster` 或 `lov-product-onepage`。
- 名片：交给 `lov-iris-style-card-design` 或 `lov-jessy-style-card-design`。
- 只要整页图片式的幻灯片：交给 `lov-any2deck`。

## User Profile (cross-session)

Every run reads the shared `user-profile/v1` contract declared in `skill.yaml`: the user,
brand, workspace, preferences, and this Skill's `skills.lov-naishi-style-brochure-design`
namespace. Brand name, tagline, site, the official logo for white backgrounds, the brand's
primary colour and public QR codes come from the `brand` scope; the output root comes from
`workspace`; the accent choice (`brand`, `reference` or `both`) and the deny-list location
live in this Skill's records. Keep the source portable: resolved personal values belong in
the shared profile, never here.

When the user directly states a durable preference or brand fact (for example "以后手册的
强调色都用我们的品牌色"), persist it through `scripts/profile_store.py record ... --confirm`
and report the saved path. Do not persist inferred values, secrets or credentials. See
[user-profile.md](references/user-profile.md).

## Skill Group Composition

Read [skill-composition.md](references/skill-composition.md) before invoking any adjacent
Skill. Sibling Skills are optional, artifact-level handoffs; this Skill ships its own render
engine, theme and gates and never depends on them silently.

## Authorship Integrity

Page copy and speaker notes are authored prose. Read
[authorship-integrity.md](references/authorship-integrity.md) before drafting: every claim
on a page comes from the evidence ledger, people's titles come from their latest confirmed
source, and nothing is invented to fill a card. Apply `lov-branding-consistency` to all
audience-visible copy; leave quotations, names, URLs and source data as supplied.

## Workflow (MANDATORY)

**Follow these steps in order.**

### Step 0: Resolve the Skill and runtime

- Use `SKILL_DIR` if provided; otherwise resolve the installed directory of this Skill.
- Confirm `assets/engine/render-deck.mjs`, `theme-naishi.mjs`, `slides.mjs`, `slides-ref.mjs`,
  `pages.mjs`, `pages-starter.mjs` and `scripts/new_deck.py`, `run_gates.py`, `verify_deck.py`,
  `pptx_lint.py`, `qr_check.swift` exist. If one is missing, name it and stop.
- Check the runtime once: `node --version` (18+), Google Chrome installed,
  `python3 -c "import pypdf, fontTools"`, and on macOS `qlmanage` plus `swift`. Report
  anything missing before writing pages.
- Read the Profile (`scripts/profile_store.py read --skill-id lov-naishi-style-brochure-design --pretty`).

### Step 1: Pin down the brief and the accent

- Audience, purpose (sent as a file, printed, or both) and the chapter spine. Keep the
  user's outline wording as the spine.
- **The theme stays the reference's.** White page, cool-grey cards, near-black blocks, grey
  body text, regular-weight headlines and the generous white space are the style; do not
  swap them for the brand's own design system. Only brand-owned things change: logo, copy,
  numbers, photos, QR codes and, by choice, the accent colour.
- Accent colour has two sources: the brand's primary colour (`--accent '#RRGGBB'`) or the
  reference violet. When the user has not said which, scaffold both (`--with-reference`),
  render both and let them choose from the previews; record the decision in the manifest.
- File naming: `{brand}-品牌手册-{YYYY-MM-DD}-v0.x`, absolute date, no spaces; follow the
  user's own convention when they give one.

### Step 2: Build the evidence ledger

Read [content-gates.md](references/content-gates.md) completely before collecting material.

- Collect facts from the brand profile, the website (note the capture date), event archives
  and earlier decks. Each page gets a footer naming its source and date.
- People appear only with titles and photos from their latest confirmed source; anything
  they have not confirmed goes on the open-items list.
- Keep internal figures, non-public client names and personal contact details out. Put a
  deny list of internal names outside the workspace and point `gates.denyFile` at it.
- Photos are the brand's own. The scaffold already bans the reference brochure's brand
  words in the finished PDF.

### Step 3: Scaffold the workspace

```bash
python3 "$SKILL_DIR/scripts/new_deck.py" \
  --out <workspace output root>/slides \
  --slug <brand>-品牌手册-YYYY-MM-DD \
  --brand-name <name> --tagline <tagline> --site <site> \
  --logo <official logo for white backgrounds> \
  --accent '#RRGGBB' --with-reference \
  --qr-official <official account QR> --qr-personal <public contact QR> \
  --npm-install            # or --node-modules <existing node_modules>
```

- `--accent` alone gives one variant `brand`; with `--with-reference` a second variant
  `reference` renders the same pages in the reference violet; without `--accent` only
  `reference` is scaffolded.
- The scaffold never overwrites an existing workspace and refuses to run without an official
  logo file. Copy the brand's own photos into `assets/`.

### Step 4: Write the pages

Read [naishi-style.md](references/naishi-style.md) and [engine.md](references/engine.md)
before writing HTML.

- Write real pages in new `pages-*.mjs` modules with the theme helpers, list them in `PAGES`
  of `pages.mjs` in order, remove the starter module from `PAGES`, and set `total` of every
  variant to the page count.
- One conclusion per title: two lines with the second in the accent, or one line whose second
  half is in the accent. Evidence goes into cards; each page ends with a source footer and
  has speaker notes. Every page carries the official logo.
- At most one deep card and one dark bar per page. Only fills, uniform borders, images and
  text export to PowerPoint: no gradients, shadows, rotation or element opacity, and every
  run of text sits in its own element.

### Step 5: Render and look

```bash
cd <deck>/build
node render-deck.mjs --variant=<name> --lines   # line report only
node render-deck.mjs --variant=<name> --qa      # PNG, PDF, PPTX, preview, Quick Look comparison
```

- Fix every `!!孤字` in `build/line-report<suffix>.txt` with a `<br>` at a natural break
  before shortening copy; see [layout-qa.md](references/layout-qa.md).
- Open the preview and the changed pages (the image files, not only the reports). Put the
  cover and one content page next to the style contract's description and check the theme:
  white page, cool-grey cards, regular-weight headline, white space.
- Look at the Quick Look montage in `build/qa<suffix>/` as well: the logo alternates sides
  by page, and a misplaced picture shows there first.

### Step 6: Run the gates

```bash
python3 "$SKILL_DIR/scripts/run_gates.py" <deck> --variant=<name>
```

- Every gate must pass for each delivered variant: finished files, starter pages replaced,
  no orphan lines, no layout overflow, slide/notes/page counts, no EXIF, clean PDF text
  layer, required keywords present, banned words absent, sweep hits removed or reviewed and
  listed in `gates.acceptedHits`, PPTX package lint, and every `data-qr` page decoding to the
  source QR payload.
- Record the result, accepted hits and their reasons in `deck-manifest.md`.

### Step 7: Deliver and report

- Send the PPTX, PDF and preview of each variant; when two accents were rendered, show them
  side by side and ask which one to keep.
- Say plainly what differs from the reference: there is no mascot (the reference has a 3D
  character on most pages; this Skill does not draw one), and the type is PingFang SC with
  Avenir Next numerals where the reference uses MiSans.
- Report open items: people who still need to confirm names, titles or photos, and that the
  files were not opened in PowerPoint, Keynote or WPS unless someone did.
- For each later revision, bump the version inside every `variants.<name>.base` so earlier
  outputs stay untouched, and log each version in the manifest.

## Dependencies

- `lov-branding-consistency` (declared) for audience-visible copy.
- Node.js 18+ with `playwright`, `pptxgenjs` and `sharp` (pinned in
  `assets/engine/package.json`); Google Chrome; Python 3.8+ with `pypdf` and `fontTools`;
  PingFang SC and Avenir Next; macOS `qlmanage` and `swift` for the Quick Look comparison
  and QR decoding.

## Validation

```bash
python3 scripts/validate_skill.py .
```

A brochure is done only when `run_gates.py` exits 0 for every delivered variant, the pages
were looked at, and the manifest lists versions, the accent decision, sources, gates and
open items.
