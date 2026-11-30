# Zine 构图 · Zine Composition

- **id**: `zine-composition`
- **Mode**: image-to-image; the source image is required.
- **Best for**: architecture, streets, industrial scenes, bridges, landscapes, interiors —
  anything with strong lines that can continue past a torn edge. Weak for close-up
  portraits with no surrounding structure.
- **Defaults**: aspect `2:3` (vertical), size `2K`, one accent color, three tiny labels.
- **Credit**: the aesthetic follows the sparse zine poster approach shown in
  `github.com/ink7011/zine-composition-beauty`. The wording and the failure-mode rules
  below are this Skill's own, learned from real runs.

## Look

The source image is printed, torn by hand, and laid on warm ivory paper. The scene's
own geometry continues past the tear as thin black ink line art. One saturated accent
color and a few tiny typewriter labels finish the page. Negative space dominates.

1. The torn fragment stays the visual anchor and keeps the source's own medium: a photo
   stays photographic, a painting keeps its brushwork. Never re-render it as etching or
   colored pencil.
2. Every structure appears exactly once — either inside the fragment or as line art
   outside it. Line art continues what the tear cut off; it never redraws what is still
   visible.
3. 60–75% of the canvas is empty paper. The fragment does not touch the canvas edges.
4. One accent color only, as a hairline element plus at most one small solid shape.
5. Labels are tiny, monospaced, secondary. No title.

## Inspect the source

Record these before writing the prompt:

- Main subject and the 4–8 named structures that make the scene recognizable.
- Camera height and perspective; where the vanishing points sit.
- Source medium (photo, digital painting, render) and lighting direction.
- Which structures reach the frame top or sides — these are the best candidates to be
  cut by the tear and continued as line art.
- Ground lines (curbs, paving, rails, horizon) that can extend below the fragment.
- Any existing text in the scene (signs, plates) and whether it must stay legible.
- Facts available for labels: what the scene shows, user-provided place/date. Do not
  invent coordinates, times or locations.

## Tear plan

Design the tear around the subject's silhouette instead of a straight line:

- Keep the iconic part of the subject complete inside the fragment.
- Let the tear cut through 1–3 secondary structures that rise toward the frame edge
  (masts, pipes, towers, branches, roof lines). Those become the line-art extension.
- Cut the bottom just below the foreground band so ground lines can continue.

## Prompt template

Fill every bracket with concrete observations; delete nothing else.

```text
Create an image-to-image real-scene zine composition poster from the uploaded image. Preserve the recognizable scene: [named structures, left to right]. Inside the fragment keep the original's [source medium and rendering], its colors, [lighting], and the spatial relationships exactly as in the source. Do not redraw the scene as etching, engraving or colored pencil. Keep the [camera perspective].

Canvas: tall vertical [aspect] editorial paper poster with at least 65% warm ivory negative space, no clean rectangular frame, no glossy mockup. Place the source image as one irregular hand-torn paper fragment about 78% of the canvas width, centered horizontally and sitting slightly above the vertical middle, with clear empty paper margins on the left and right; the fragment must not touch any canvas edge.

Tear shape: [tear plan — where the top edge rises and drops, which structures stay complete, which are cut]. The bottom edge is torn just below [foreground band].

Fragment texture: white paper-fiber deckled edges, slight boundary dissolve into the surrounding paper, restrained risograph or halftone grain, subtle ink misregistration, matte paper surface. The image stays the visual anchor.

Geometry extension in sparse thin black ink line art (fine single-weight outlines, open and airy, almost no hatching, never a fully rendered sketch):
1. [structure cut by the tear] continues upward from exactly where the tear cuts it, [how it rises/ends].
2. [second cut structure, optional].
3. Below the bottom tear, continue [ground lines] as long thin perspective lines receding toward [direction].
Strict rule: every structure appears exactly once, either as image inside the fragment or as line drawing outside it, never both. Do not draw [complete subject] in line art. Do not redraw anything that is still visible in the fragment. No other drawn elements, no doodles, no decoration. Leave large calm areas of empty paper, especially [empty zones].

Accent: one high-saturation [accent name and hex] only. A single hairline-thin [accent] vertical plumb line drops from [top of the tallest line-art element], passes through the image fragment, and continues down into the lower negative space, ending at a small solid [accent] square marker. Nothing else uses this color; the natural colors inside the image stay exactly as they are.

Typography: tiny monospaced typewriter labels stacked to the left of the lower part of the accent line, each with a short hairline tick: [2–4 labels]. Keep text very small and secondary. No other text, no title.

Overall mood: sparse independent art zine, contemporary editorial collage, quiet physical paper, intentional negative space. Avoid large titles, marketing poster hierarchy, multiple bright colors, gradients, 3D effects, cinematic lighting effects, cute cartoon, dense scrapbook decoration, stickers, generic AI poster aesthetics, heavy vintage aging, sepia wash.
```

The plumb line is one proven accent form. Alternatives that keep a single color: a thin
horizon rule extending one ground line, a small solid circle on the vanishing point, or
a short vertical bar marking the tallest structure. Use one form, not several.

## Parameters

| Parameter | Default | Options |
|---|---|---|
| accent | vermilion `#E34234` | International Klein Blue `#002FA7`, cobalt `#0047AB`, acid green `#B0BF1A`, or one user color |
| labels | three labels from visible facts | user caption, place, date — Latin text renders reliably |
| aspect | `2:3` | `3:4` for a calmer page; keep vertical |

Klein blue tends to render a little brighter than `#002FA7`; say so when delivering.
For Chinese labels, generate without labels and set the Chinese text afterward with a
layout tool, because the model is unreliable at typesetting new CJK text.

## Style checks

- The scene is recognizable at thumbnail size and keeps its source medium.
- No structure is drawn twice (look for stacked domes, doubled towers, repeated pipes).
- Line art starts exactly at the tear and follows the source's real geometry.
- Negative space ≥ 60%; nothing decorative fills it.
- Exactly one accent color; the scene's own colors are unchanged.
- Labels spelled correctly at 100% crop; existing scene text still correct.

## Known failure modes

| Symptom | Fix in the next prompt |
|---|---|
| Line art redraws the whole subject above the fragment (doubled structures) | Move the tear so the subject stays complete; add the "exactly once" rule and name the structures that must not be drawn |
| Fragment spans the full canvas width, little paper left | State fragment width (~78%) and "must not touch any canvas edge" |
| Fragment re-rendered as etching / pencil | Name the source medium and forbid etching, engraving, colored pencil |
| Line art too dense, reads as a full sketch | Ask for "sparse, single-weight, almost no hatching, never a fully rendered sketch" |
| Fragment still bleeds off one edge | Acceptable if negative space ≥ 60%; otherwise regenerate once |
