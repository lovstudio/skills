# 水墨 · Ink Wash

- **id**: `ink-wash`
- **Mode**: image-to-image; the source image is required.
- **Best for**: landscapes, mountains, water towns, old buildings, trees, industrial
  ruins — scenes that can surrender detail to empty paper. Weak for screenshots,
  products and anything that needs exact text.
- **Defaults**: aspect `4:3` (handscroll feel) or `3:4` (hanging-scroll feel), size `2K`,
  monochrome ink with at most one light mineral wash.

## Look

The scene is repainted with brush and ink on xuan paper: dense-to-pale ink tones, dry
brush for rough surfaces, wet washes for shadow, calligraphic lines for branches and
frames, and generous liubai (empty paper) for sky, water and mist. Color is limited to
one light wash such as ochre (zheshi) or indigo (huaqing).

## Inspect the source

- The 3–6 masses that must stay recognizable, and their left-to-right order.
- Surfaces: rough (rock, rust, bark) vs smooth (water, sky, glass) — they map to dry
  brush vs wash.
- What can dissolve into paper: sky, ground, background clutter, signs.
- The one color worth keeping as a light wash, if any.

## Prompt template

```text
Reinterpret the uploaded image as a Chinese ink wash painting (shuimo) on xuan paper. Keep the scene recognizable and the composition faithful: [named masses, left to right].

Use the full range of ink tones from dense black to pale grey wash. Paint [rough surfaces] with dry-brush strokes that suggest [texture], and [frames/structures] with confident linear brushwork. [Trees/foliage treatment]. Add only a light [ochre/indigo] wash on [areas] to hint at [reason]; everything else is monochrome ink. [Sky/water] becomes empty paper (liubai) with large calm negative space; let [ground/background] dissolve into mist and paper.

Show natural ink bleeding into the paper fibers and visible xuan paper texture. No seal, no calligraphy, no text, no frame. Avoid photographic detail, digital gradients, 3D rendering, Western watercolor look, and saturated colors.
```

Seals and calligraphy are excluded by default: the model writes unreliable characters.
If the user supplies the exact text, generate without it and add the seal or inscription
afterward with a layout tool.

## Style checks

- Reads as brush and ink, not as a filtered photo or a Western watercolor.
- The named masses are recognizable and in the source order.
- Liubai is generous; color is limited to one light wash.
- No seal, characters or text appeared unless the user asked and supplied them.

## Known failure modes

| Symptom | Fix in the next prompt |
|---|---|
| Structures stay very detailed and read as pen-and-wash illustration rather than brushwork (seen on dense industrial scenes) | Add "fewer, bolder brushstrokes; suggest detail instead of describing it; let secondary frames and railings dissolve into wash" |
| Stray seal or garbled characters | Repeat "no seal, no calligraphy, no text" at the end of the prompt |
