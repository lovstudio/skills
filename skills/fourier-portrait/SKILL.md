---
name: lov-fourier-portrait
description: >
  把一张人像照片做成带配乐、旁白、音效和片尾引流的傅里叶本轮绘图竖版短片：旋转圆逐级画出整张脸。
  Use when 用户说“用傅里叶画出我的照片”或 “turn my selfie into a Fourier epicycle video”。
license: MIT
compatibility: "Portable Agent Skills format. Requires uv (or Python 3.10+ with numpy, opencv-python-headless, scipy, skia-python, matplotlib, segno) and ffmpeg/ffprobe. Optional: VOICENGINE_API_KEY (Seed-TTS narration), OPENROUTER_API_KEY (Lyria music), macOS 14+ with Swift (Vision segmentation and face crop)."
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.2.2"
  card_standard: lovstudio/skill-card/v1
  content_class: deterministic-output
  tags:
    - fourier-series
    - epicycles
    - math-animation
    - portrait
    - vertical-video
    - sound-design
---

# 傅里叶画像 · Fourier Portrait

把一张人像照片做成一条可以直接发的竖版短片：照片被扫描成发光线稿，一串旋转的圆（傅里叶
本轮）把整张脸一笔画出来，圆的数量从 1 逐级加到 1024；中途慢镜头推近笔尖，看越小的圆转得
越快；音乐重拍处揭晓线稿与原照片的对照和级数公式，最后是可选的引流卡。配乐按内容生成，
旁白由 TTS 合成并配字幕，音效按镜头卡点。所有数字都来自真实计算。

## Triggers

### Activate when

- 用户说“用傅里叶级数画出我的照片”“把这张自拍做成旋转圆画脸的视频”“做一个傅里叶本轮画像”。
- 用户转来一条“无数旋转圆环画出任意轮廓”类视频，要求“基于我的照片也做一个，要酷炫，有配乐和旁白”。
- 用户对已出的傅里叶画像提出调整，例如“线条再干净点”“换成双链那种”“片尾引流到我的产品”。
- The user asks to “turn my selfie into a Fourier epicycle drawing video” or
  “draw my portrait with rotating circles, with music and narration”.

### Do not activate when

- 用户只要静态线稿、黑白头像或风格化头像；使用 `lov-bw-portrait`、`lov-riso-portrait` 等头像类 Skill。
- 用户要交互式网页算法演示（可暂停、逐步）；使用 `lov-algo-viz-creator`。
- 用户只要下载那条参考视频；使用 `lov-media-crawler`。
- 用户要把成片剪进长视频或做口播包装；成片交给 `lov-media-creator`。

## User Profile (cross-session)

Read the shared `user-profile/v1` context declared in `skill.yaml`. Durable records live under
`skills.lov-fourier-portrait.records`: `photo`, `logo`, `title`, `output_dir`, `mode`, `speaker`,
`cta_name`, `cta_url`. Shared fallbacks: `brand.logo`, `workspace.output_dir`. When the user directly
states a durable choice (“以后都用这张照片”“片尾固定引流到……”), persist it and report the path:

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" record --skill-id lov-fourier-portrait \
  --path records.photo --value '"/abs/path/photo.jpg"' --confirm
```

Never store photos, inferred values or credentials. See `references/user-profile.md`.

## Skill Group Composition

Read `references/skill-composition.md`. A reference link may come from `lov-media-crawler`; the
finished MP4 may go to `lov-media-publisher` only on a separate publish request.

## Workflow (MANDATORY)

### Step 0: Resolve root and runtime

- Use `SKILL_DIR`, else the installed directory of this Skill. Verify `scripts/fourier_portrait.py`,
  `lineart.py`, `fourier.py`, `timeline.py`, `render.py`, `audio.py`, `tts.py`, `bgm.py` and
  `subject_mask.swift`; stop and name any missing path.
- Check `uv` and `ffmpeg`. `uv run` reads the inline dependency block of `fourier_portrait.py`.
- Note which optional keys exist (`VOICENGINE_API_KEY`, `OPENROUTER_API_KEY`) without printing them.

### Step 1: Resolve inputs

Order: current request → project context → Skill records → shared Profile → defaults.

1. **Photo**: one clear face, front or three-quarter view; HEIC and WebP work on macOS. Ask once if
   none resolves. Use only photos the user may process.
2. **Mode**: `complex` (default, one chain, portrait fills the width, enables the zoom shot) or
   `xy` (x and y chains like the classic reference clips, smaller portrait, no zoom).
3. **On-screen copy**: title, narration lines and call-to-action card are audience-visible. Draft
   them from `references/narration.md`, pass them through `lov-branding-consistency`, and keep every
   number consistent with the computed result (the final error is filled in by the script). Keep
   commercial information (membership, price, paid-only labels) out of the video, and point the
   card's link at a domain the target audience can open quickly. Decide the card per target
   platform: Xiaohongshu forbids pointing viewers elsewhere, so its cut has no card, URL, QR code
   or “search for X” line (`references/narration.md`, “One cut per diversion policy”).
4. **Logo**: optional light PNG; never draw a substitute.
5. **Output**: explicit path, else `records.output_dir`, else `./output/videos/`; never overwrite.

### Step 2: QC stills first

```bash
uv run "$SKILL_DIR/scripts/fourier_portrait.py" --photo PHOTO --workdir WORK --stills-only [same options]
```

View `WORK/stills_sheet.jpg` and `WORK/lineart.png`. The face must be recognizable (eyes or
glasses, nose, mouth, jaw, hairline) without noise fields. Tune with `references/tuning.md` and
repeat; stills take seconds.

### Step 3: Sound

1. **Music**: say the unit price (about $0.08 per track), then generate two candidates from one
   brief whose energy curve follows the shots (`references/sound.md`):
   `python3 "$SKILL_DIR/scripts/bgm.py" --prompt "..." --out WORK/music/a --ledger WORK/costs.jsonl`.
   Pick the one with a clear drop in its later half; the script lands the reveal on it
   (`--impact-at auto`). Never synthesize music in code.
2. **Narration** (optional, needs `VOICENGINE_API_KEY`): write `narration.json` with anchors
   `intro, idea, detail, zoom, final, reveal, cta`; `--narration default` uses the built-in lines.
3. **Effects** are synthesized from the timeline automatically.

### Step 4: Render

```bash
uv run "$SKILL_DIR/scripts/fourier_portrait.py" --photo PHOTO --workdir WORK --out OUT.mp4 \
  --title "TITLE" --logo LOGO --music WORK/music/a.mp3 --narration narration.json \
  --cta-name "NAME" --cta-name-en "EN" --cta-line "LINE" --cta-badge "BADGE" \
  --cta-url "short.url/path" --cta-qr "https://full.url/path"
```

About 50–55 s at 1080×1920, 30 fps; renders in about a minute on Apple silicon. For the no-card
cut, drop every `--cta-*` flag and keep the same `narration.json`: the `cta` line is skipped.

### Step 5: Verify

Read `WORK/report.json` and view `WORK/video_sheet.jpg`. Acceptance:

- ffprobe shows h264 1080×1920 plus an AAC track; duration matches the report.
- `audio.voice_over_rest_db` is at least 10 dB for every line; integrated loudness about −14 LUFS,
  true peak ≤ −1.5 dBTP; `silent_tail_seconds` ≤ 1.
- `impact_at` equals the music drop when music is used; the final-stage error is under 1 %.
- Sheet: intro scan, passes N = 1…1024, zoom shot, reveal split with formula, card; title, HUD and
  captions readable and outside the top 160 px and bottom 260 px.
- Narration and captions match `report.narration` word for word.

### Step 6: Report

Lead with the output path and status. Then duration, mode, final N and error, decay exponent,
music choice and why, narration lines, paid calls and cost from `costs.jsonl`, and what was not
verified (for example listening on a phone speaker).

## Dependencies

- `uv`, or Python 3.10+ with numpy, opencv-python-headless, scipy, skia-python, matplotlib, segno
- ffmpeg and ffprobe
- Optional: `VOICENGINE_API_KEY` (Seed-TTS 2.0), `OPENROUTER_API_KEY` (Lyria 3 Pro), macOS 14+ Swift
- Fonts with CJK glyphs for title, captions and card (`--title-font`, `--ui-font`)
