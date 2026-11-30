# 蓝图 · Blueprint

- **id**: `blueprint`
- **Mode**: image-to-image; the source image is required.
- **Best for**: architecture, machines, vehicles, industrial plants, bridges, products —
  subjects defined by structure. Weak for faces, food and soft natural scenes.
- **Defaults**: keep the source aspect (for example `16:9` or `4:3`), size `2K`,
  one small title block.

## Look

The scene is redrawn as a precise white and pale-cyan technical line drawing on deep
Prussian blue cyanotype paper, in the source's own perspective. Construction lines,
a faint grid and a few dimension lines make it read as an engineering sheet. The only
text lives in one tiny title block.

## Inspect the source

- Camera perspective and vanishing points; the drawing must keep them.
- Named structures and their construction details (seams, rivets, lattices, railings).
- Which 1–3 elements deserve dimension lines (the tallest, the longest, the subject).
- Soft elements (trees, people, clouds) that should become light outlines or vanish.
- Facts for the title block: subject name, view type ("PERSPECTIVE STUDY" for a
  perspective view, "ELEVATION" only for a straight-on view), sheet number. Do not
  invent dimensions as numbers; dimension lines stay unlabeled unless the user gives values.

## Prompt template

```text
Redraw the uploaded image as an architectural cyanotype blueprint of the same scene. Keep the exact [camera perspective], the composition and every major structure in its place: [named structures].

Render everything as precise white and pale cyan technical line drawing on deep Prussian blue paper with subtle cyanotype texture: crisp contour lines, [construction details], light parallel hatching for shadow sides. Add faint construction lines and perspective guide lines running to the vanishing points, a few dimension lines with arrowheads on [1-3 elements], drawn as pure lines with no numbers, units or labels, and a very faint background grid. [Soft elements] are light open outlines; the sky is empty blue paper.

Add one small title block in the lower right corner with tiny monospaced text: [2-3 lines]. Keep all text tiny. The title block is the only text in the image. No other colors besides blue paper and white/cyan lines, no photographic shading, no 3D render, no glow.
```

If the user supplies real dimensions, replace "pure lines with no numbers" with the exact
values and where each one belongs.

## Style checks

- Only Prussian blue paper and white/cyan lines; no leftover photo color.
- Perspective and structure positions match the source; nothing added or missing.
- Construction lines and dimension lines are present but faint and few.
- No numbers on dimension lines unless the user gave them.
- Title block text spelled correctly at 100% crop; no other text appeared.

## Known failure modes

| Symptom | Fix in the next prompt |
|---|---|
| Dimension lines carry invented values such as "60.0m" | Say "pure lines with no numbers, units or labels" and "the title block is the only text in the image" |
| Scene signs become blank plates | Expected; ask for the sign text explicitly only if it must stay |
