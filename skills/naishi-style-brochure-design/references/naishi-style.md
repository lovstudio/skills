# Naishi brochure style contract

The style was distilled from one reference: a 12-page square brand brochure by 奈势 AI
(page size 566.9 pt square). Colours were sampled from rasterised pages; fonts were read
from the PDF. Only layout and visual language are taken. The reference's text, numbers,
pictures, logo and mascot are not part of this Skill and must never appear in a brochure
made with it.

## What defines the style

| Trait | Value in this Skill |
|---|---|
| Format | Square page, 1080 × 1080 px canvas (prints at 285.75 mm, exports at 810 pt) |
| Page | Pure white `#FFFFFF`, no texture, no gradient |
| Cards | Cool grey `#F6F6F8`, radius 20, no border, no shadow |
| Dark blocks | Near black `#262626` for the stats bar, the conclusion bar and pills |
| Text | Headline and body `#262626`; secondary `#6C6C70`; notes `#9C9CA2` |
| Headline | Regular weight, 48/66, two lines, the second in the accent colour |
| Cover headline | Regular weight, 50/66, one line, second half in the accent, then white space |
| Numbers | Bold Avenir Next, unit in semibold at 44% of the number size |
| Photos | Brand's own, rounded 20 (cover 24), captions under the photo, dark chip on the photo |
| White space | Header band and the space under the cover headline stay empty |

## Colours

Neutral colours never change. Accent colours come from one of two sources.

| Token | Reference violet | From a brand colour |
|---|---|---|
| `o`, `oh` accent, headline accent | `#6854E4` | the brand colour as given |
| `ot` small accent text, number blocks | `#6854E4` | same hue and saturation, lightness lowered until contrast with white is at least 4.5 |
| `ol` accent on dark blocks | `#B4B4F4` | lightness 75% |
| `tint` light accent card | `#F1F0FD` | lightness 95.5% |
| `deep` emphasis card | `#3C207C` | same as `ot` |
| `deepLab` label on the emphasis card | `#B4B4F4` | lightness 90% |

`theme-naishi.mjs → paletteOf()` does the derivation. A brand colour that is very light
(yellow, for example) gives a much darker `ot`; look at the number blocks before delivery.

Choosing the accent: the brand colour keeps the brochure recognisably the brand's; the
reference violet is the closest match to the reference. When the user has not chosen,
render both and let them pick.

## Type

PingFang SC for text, Avenir Next Bold for numerals. The reference uses MiSans in six
weights; it is not bundled, and the PPTX exporter maps CJK text to PingFang SC, so say so
when reporting differences.

| Role | Size / line height | Weight | Colour |
|---|---|---|---|
| Cover headline | 50 / 66 | 400 | ink + accent |
| Page headline `hd()` | 48 / 66 | 400 | ink + accent |
| Lead `lead()` | 18 / 31 | 400 | `sub` |
| Paragraph | 17 / 30 | 400 | `sub` |
| Card label `lab()` | 14 / 20, tracking .04em | 600 | `ot` |
| Card title `ct()` | 21 / 30 | 600 | ink |
| Card body `cb()` | 15 / 24 | 400 | `sub` |
| Number `stat()` | 44 / 52 | 700 | ink, unit in `ot` |
| Section label `sec()` | 18 / 26 | 600 | ink |
| Footer `.foot` | 13 / 19 | 400 | `mute` |

Minimum text size is 13 px. White text on `ot` or `deep` is allowed at any size because
both pass contrast 4.5.

## Grid

- Margins `M` = 70, content width `CW` = 940.
- Three columns: 302 wide at x = 70, 389, 708 (gutter 17).
- Two columns: 462 wide at x = 70, 548 (gutter 16).
- Four columns: 223 wide, step 239.
- Logo: top 56, height 38, on the outer edge of the spread (odd pages right, even pages left).
- Headline top 136; content starts at 286–292; the last block ends by 1010; footer sits 30
  from the bottom.

## Page archetypes

The starter module shows six; the first real brochure made with this style added three more.

| Archetype | Structure |
|---|---|
| Cover | Brand line, one-line two-tone headline, empty band, site pill + tagline + logo, one large photo 940 × 458 |
| Photo wall | 3 × 3 photos 302 × 240 with chips and one-line captions; the centre cell holds a number and a sentence |
| Overview | Two-line headline, lead, three one-line facts, photo, dark stats bar with four numbers, five service cards (one tint, one deep) |
| Method | Headline, lead, four step cards, section label, 2 × 2 principle cards, dark conclusion bar |
| Offer | Headline, lead, three price cards (card, tint, deep), numbered process rows, dark note bar |
| Back cover | Headline, lead, numbered channel rows, QR cards, dark brand card |
| Timeline | Portrait card on tint at the left, eight 52-high year rows at the right, dark honours card, photo |
| People | Cards with a round 112 px portrait, name, role and two lines; unconfirmed people stay off the page |
| Partner wall | Logos on white cards with a hairline border, grouped under section labels |

## Helpers (`ctx` passed to every page module)

| Helper | Use |
|---|---|
| `page({ n, file, notes, body, src, withPill, logo })` | Page shell: alternating logo, optional site pill and tagline, source footer |
| `hd(l1, l2, { y, acc, size, lh })` | Two-tone headline; `acc` picks the accent line |
| `lead(text, y, w)` | Grey lead paragraph |
| `t(text, x, y, w, size, lh, style, cls)` | Positioned text block |
| `f(text, size, lh, style, cls)` | Flow text block inside a card |
| `card(x, y, w, h, inner, { bg, pad, r })` | Rounded card; `bg` is `C.card`, `C.tint`, `C.deep` or `C.ink` |
| `lab`, `ct`, `cb` | Card label, title and body |
| `stat(num, unit, cap, opts)` | Number, unit and caption |
| `row(x, y, w, h, no, title, desc)` | Numbered row |
| `ph(name, x, y, w, h, pos, r)` | Rounded photo; the corner is baked into the PPTX picture |
| `pill(text)`, `chip(text, x, y)`, `tag(text)` | Dark pill, dark chip on a photo, light tag |
| `sec(text, x, y)` | Section label |
| `qrCard(x, y, id, file, title, text)` | White QR card with a hairline border; `id` is a key of `brand.qr` |
| `C`, `M`, `CW`, `brand`, `logoDark` | Colours, margin, content width, brand config, logo file |

Classes: `lt` regular weight, `sb` semibold, `n` numerals, `nw` no wrap.

## Rules that keep it in style

- Do not tint the page or the cards with the brand's own palette; the brand shows through
  the logo, the photos and the accent only.
- One deep card and one dark bar per page at most; the tint card marks one item in a row.
- Headlines stay regular weight. Emphasis comes from colour and size, not from bold.
- Keep the empty band on the cover and the header band on content pages.
- A white card on the white page needs the 1 px `C.line` border (QR cards, partner logos);
  set `box-sizing:content-box` on it so the border does not eat the content width.

## Not taken from the reference

- The 3D mascot that appears on most reference pages. A brand without its own character
  goes without; never generate a look-alike.
- The reference's logo, wording, product names, numbers, screenshots and photos.
- MiSans (see Type).
- Soft shadows and gradients, which do not export to editable PowerPoint shapes.
