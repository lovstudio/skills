# Tuning the line art and timeline

Always iterate with `--stills-only` and look at `stills_sheet.jpg` and `lineart.png`.

## Line art

The ink map is an adaptive threshold: a pixel becomes ink when it is darker than its local
mean minus `--offset`. Contours of the ink blobs become the drawing path. Thin bright strokes in
the eye band (metal glasses frames) are added by a white top-hat; `--no-thin-lines` turns it off.

| Symptom | Change |
| --- | --- |
| Face reads as noisy blotches, too much ink | raise `--offset` (9 → 10–12) |
| Eyes, nostrils or mouth missing | lower `--offset` (9 → 7) |
| Many tiny specks in hair, fleece, fabric or a textured background | raise `--min-area` (150 → 200–250) |
| Lines too fragmented | raise `--blur` (2.0 → 2.5) |
| Features merge into large blobs | lower `--block` (35 → 25, keep it odd) |
| Stray strokes from earbuds or skin highlights near the eyes | `--no-thin-lines` |
| Bottom edge shows fragments of a shirt print or hands | tighten the crop, e.g. `--crop 0.05,0,0.9,0.62` |
| No face detected, or not on macOS | pass `--crop x0,y0,x1,y1` as fractions of the photo |

Auto crop: 1.6 face widths either side of the face centre, 0.9 face heights above the face box and
1.8 below it, clamped to the photo. Colour casts are normalised by CLAHE; repeated bilateral
filtering removes printed halftone dots.

Path size: about 50–150 contours and 15–20 k px of contour length at the 900 px work size give a
clean drawing. Studio portraits on a dark backdrop work best; busy backgrounds need segmentation.

## Fourier terms and timing

- `--stages` and `--stage-seconds` have the same length; each stage draws one full turn. The
  default timeline is 4.2 s intro, 11 stages (N = 1…1024) and a 6.5 s reveal, about 37 s before
  the card. With music, stage durations are scaled so the impact lands on the drop.
- The zoom shot runs inside the N = 256 stage (complex mode): the pen slows to 14 % speed while the
  camera follows it at 4.2×. `--zoom-stage none` turns it off; give that stage at least 6 s.
- Final error at N = 1024 is usually 0.2–0.4 %.
- `--points` (default 8192) samples along the path; keep it above 4 × the largest N.

## Modes

- `complex` (default): one chain over the drawing; the portrait fills the width and the zoom shot
  shows the shrinking circles converging on the pen.
- `xy`: x and y chains with dashed projections, the look of the classic reference clips. In 9:16
  the portrait takes about 40 % of the width; no zoom shot.

## Copy and branding

Title: one line, at most about 14 CJK characters. Narration and the card follow
`references/narration.md`. Use a light logo variant on the dark background.
