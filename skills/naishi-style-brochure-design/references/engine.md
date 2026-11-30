# Render engine contract

The engine (`assets/engine/render-deck.mjs`, copied into each workspace's `build/`) lays out
one HTML document of 1080×1080 `.slide` sections in the installed Google Chrome and writes
from the same DOM:

- `slides<suffix>/<file>.png` at 2700×2700 and `notes<suffix>/<file>.md`;
- `<base>.pdf` (vector, 810×810 pt, text layer repaired by `fix-pdf-tounicode.py`);
- `<base>.pptx` with native text boxes, shapes, pictures and speaker notes on a square
  custom layout (package repaired by `fix-pptx-package.py`);
- `<base>-preview.png` (4 columns);
- `build/layout-report<suffix>.json`, `build/slides-index<suffix>.json`, and with `--qa`
  per-page PPTX files plus `build/qa<suffix>/diff.json` and a Quick Look montage.

`--lines` only lays out and writes `build/line-report<suffix>.txt`. `<suffix>` is the
variant's `suffix` in `deck.config.json` (empty for the default variant). Each output
directory belongs to one variant and is cleared before every render.

## Workspace

```text
<deck>/
├── assets/                 logo, QR codes, photos
├── build/
│   ├── deck.config.json    title, brand, theme, canvas, variants, gates
│   ├── render-deck.mjs     engine
│   ├── theme-naishi.mjs    colours, helpers, page shell
│   ├── slides.mjs          entry: brand accent
│   ├── slides-ref.mjs      entry: reference violet
│   ├── pages.mjs           PAGES registry shared by both entries
│   ├── pages-*.mjs         page modules
│   └── node_modules/
└── deck-manifest.md
```

## deck.config.json

| Field | Meaning |
|---|---|
| `title`, `subject`, `author`, `company` | PDF/PPTX document properties |
| `edition` | Edition text such as `2026.11` |
| `variants.<name>` | `base` (file stem with version), `total` (page count), `module`, `suffix` |
| `defaultVariant` | Variant used when `--variant` is omitted |
| `brand` | `name`, `tagline`, `site`, `logo.dark` (logo for white pages), `qr.<id>` (file names in `assets/`) |
| `theme.accent` | Brand primary colour as `#RRGGBB`; the `brand` variant derives its accents from it |
| `canvas` | `{ "w": 1080, "h": 1080 }`; the theme's coordinates assume this size |
| `gates` | `requiredKeywords`, `bannedWords`, `denyFile`, `acceptedHits` |

The engine stops when a module returns a page count different from `variants.<name>.total`.

## Page module contract

Both entries export `buildSlides(h)` and `css` from `makeTheme()`. Page modules export
`default (ctx) => [...]`, each item `{ file, notes, html }` (use `page({...})`), and are
listed in `PAGES` of `pages.mjs` in page order. `ctx` carries the engine helpers (`img`,
`config`, …) and the theme helpers listed in `naishi-style.md`.

- Always insert pictures with `img(name, style, extra)` or `ph(...)`; they embed the file
  and tag `data-asset` so the PPTX reads the original image instead of a screenshot.
- `file` names start with the two-digit page number, for example `07-offer.png`.
- `n` in `page({ n })` decides the logo side: odd pages right, even pages left.

## DOM → PowerPoint rules

- An element whose children are only text, `<br>` and inline elements becomes one text box;
  its lines are split exactly where the browser wrapped them. Wrap every run of text in its
  own element; never mix text with block children.
- Bold means `font-weight` 600 or more; weights of 300 or less map to PingFang SC Light.
  CJK characters in a Latin font switch to PingFang SC.
- Elements with a fill or a uniform border become shapes; only the top-left radius is read,
  so use uniform radii. Bars thinner than 2.5px become lines.
- `*{ box-sizing:border-box }` applies: a 1px border narrows the content box, so a bordered
  card with fixed inner coordinates needs `box-sizing:content-box`.
- `<img>` becomes a picture cropped by `object-fit` and `object-position`; make the image
  box the same size as the visible frame, because overflow clipping is not exported.
- Rounded photos: an `<img>` with `object-fit:cover` and a `border-radius` has its corners
  baked into the exported picture on top of the nearest opaque background colour. Put the
  photo on a solid-colour parent.
- The same image at the same size may appear at different positions (the alternating logo);
  each occurrence keeps its own position.
- `<svg>` is screenshotted and embedded as a picture.
- Not exported: gradients, shadows, rotation, element opacity (fill alpha is kept),
  backgrounds on inline spans, overflow clipping.
- Z-order follows DOM order.

### Data attributes

- `data-qr="<id>"` on a QR `<img>`: `<id>` must be a key of `brand.qr`; `run_gates.py`
  decodes that page and compares it with the source file. `qrCard()` sets it.

### Layout checks

`layout-report<suffix>.json` lists, per page, `off-canvas`, `overflow-x`, `overflow-y`
(only for elements with an inline `height`), plus text sizes and QR positions.

## Known fixes already wired in

- pptxgenjs 4.0.1 registers an extra master; `fix-pptx-package.py` drops stale overrides
  and renumbers duplicate shape ids.
- Chrome writes some PingFang characters into the PDF text layer as Kangxi radicals;
  `fix-pdf-tounicode.py` maps them back so the PDF copies and searches correctly.
- Quick Look draws only the first page of a PPTX, so `--qa` writes one PPTX per page.
