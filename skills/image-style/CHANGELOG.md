# Changelog

## 0.2.0 — 2026-11-30

- Compare mode: run several styles on one source and lay the source and results out
  with `scripts/compare_sheet.py`, which shows every image whole in equal cells with
  real-text labels rendered by a local Chrome, Chromium or Edge.
- Cases rebuilt for side-by-side reading: a five-style overview first, then one case
  per style whose cover is a source → result comparison at 2.39:1, so vertical posters
  are no longer cropped on card displays. Case titles and text are now in Chinese and
  read without file paths.
- README shows the five-style overview above the style table.

## 0.1.0 — 2026-11-30

- Initial Skill: style library with `zine-composition`, `riso-print`, `blueprint`,
  `ink-wash` and `anime-skyscape`, each with a prompt template, checks and
  failure-mode table. Styles are described in visual terms; prompts never name a
  living artist or a specific work.
- `scripts/generate.py`: standard-library OpenRouter client for image-to-image and
  text-to-image, `image_size` support (2K verified), retries, dry run, no viewer.
- Shared quality gate and a style-authoring workflow for adding styles.
- Real cases: one industrial scene through four styles, two accent variants of the
  zine style, two documented first-pass failures with their fixes, and two anime
  skyscape runs: a synthetic street photo (made through the text-to-image path) and
  the industrial painting re-lit at blue hour.
