# Line breaks, layout and visual review

## Line report

`node render-deck.mjs --variant=<name> --lines` writes every multi-line text block with its
available width, the measured width of each line, and `!!孤字` when the last line holds three
characters or fewer (punctuation excluded).

Fix in this order:

1. Put a `<br>` at a natural break (after a comma or semicolon, before a clause). The engine
   keeps browser line breaks in the PPTX, so the break carries over.
2. Join Latin phrases that must stay together with a no-break space (` `), for example
   `AI Native`, and keep numbers with their units (`300 余人`).
3. Only then shorten copy, and log each wording change in the manifest. Do not leave less
   than about 10px of slack on a line; PowerPoint's metrics differ slightly from Chrome's.
4. Widen a text box only when it does not collide with neighbouring columns.

## Layout report

- `overflow-y` on a card: raise the card height, move the content up, or shorten one line.
- `overflow-x` on a `nowrap` number: lower the size or widen the cell.
- `off-canvas`: something sits outside the 1080×1080 canvas.
- Leave at least 20px between the last card and the source footer.

## Visual checklist (look at the images)

- Every page shows the official logo; light logo on dark pages, dark logo on white pages.
- Text never sits on a busy part of a photo; captions sit under their photo.
- Photos are not stretched, faces are not cut at the eyes, and crops show the intended part.
- QR codes are large enough to scan from a phone and sit on a white box.
- Accent colour carries white text only for bold 19px and larger; minimum text size 14px.
- The preview reads as one family: same title positions, page-number style and spacing.
- Quick Look renders (`build/qa-<variant>/pptx-quicklook-preview.png`) match the browser
  renders; a mean difference above about 12 on a page deserves a closer look.

## Versions and outputs

- Bump the version inside `variants.<name>.base` for each revision delivered to the user;
  never re-render an earlier version's file name.
- When the user drops a page "for now", gate it with a flag in the page module and lower
  `total`; keep its code and assets so it can come back.
- Each variant writes its own `slides-<variant>/` and `notes-<variant>/`, which the engine
  clears before rendering.
