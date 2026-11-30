# 动画光影 · Anime Skyscape

- **id**: `anime-skyscape`
- **Mode**: image-to-image (default) or text-to-image.
- **Best for**: ordinary street, rooftop, station, campus, riverside and town photos
  with open sky — the look users often call 新海诚风格 or "Makoto Shinkai style".
  Weak for close-up portraits (faces drift) and for interiors without windows.
- **Defaults**: keep the source aspect (usually `16:9`), size `2K`, light `blue-hour`.

## Naming boundary

The prompt describes the look in visual terms and never names a living artist, a film,
a character or a specific scene. Image models may refuse living-artist names, and the
goal is a genre look — luminous anime background art — not a copy of anyone's work.
When the user asks for "新海诚风格", route here and say in one line that the result is
this genre look.

## Look

An everyday place repainted as an anime feature-film background plate:

1. The sky is the protagonist: vast, luminous, with sculpted cumulus clouds and a
   strong gradient; it often fills a third to half of the frame.
2. Light is dramatic but motivated: low sun, blue hour, or after-rain sunlight;
   windows, shop lights and reflections glow with soft bloom.
3. Wet or reflective surfaces mirror the sky.
4. Edges are crisp; architecture and wires are detailed and stay where the source has
   them. Power lines and poles read as clean silhouettes.
5. Colors are saturated but natural, never neon; no characters and no text.

## Inspect the source

- Street layout, camera position and the named structures that must stay in place.
- How much sky the frame shows; whether the sky can grow without moving structures.
- Light sources that can glow (shops, windows, street lamps, signals).
- Surfaces that can turn reflective (asphalt, water, glass, rails).
- People: keep them small and in place, or drop them only if the user agrees.
- Text in the scene: drop it or keep it as unreadable shapes unless the user needs it.

## Light presets

| Preset | Description |
|---|---|
| `blue-hour` | just after sunset; pink-gold cumulus lit from below, deep blue zenith, first stars, warm windows, wet reflective ground |
| `golden-hour` | low warm sun raking across the scene, long shadows, lens glow near the sun, orange-edged clouds |
| `after-rain` | sun breaking through after rain; bright wet surfaces, puddle reflections, white towering clouds, crisp air |
| `summer-noon` | high summer sun, intense blue sky with tall cumulus, hard shadows, bright greenery |

## Prompt template

```text
Transform the uploaded photo into a hand-painted anime background art still in the manner of contemporary Japanese animated feature films. Keep the exact [layout], camera position and every structure in its place: [named structures].

Re-light the scene at [light preset description]. [Sky treatment: how much of the frame, cloud type, colors.] [Glowing light sources.] [Reflective surfaces and what they mirror.] [Silhouettes against the sky.]

Paint it with clean crisp edges, rich saturated but natural colors, smooth painterly gradients in the sky, carefully detailed architecture, subtle bloom around light sources, and [one optional light ray or lens glow]. Keep it a background plate: no characters, no text, no logos, no watermark. Avoid photographic noise, 3D render look, chibi or cartoon simplification, flat cel shading, and oversaturated neon.
```

For text-to-image, replace the first paragraph with a concrete description of the place
(layout, camera height, structures) and keep the rest.

## Style checks

- Reads as painted anime background art, not as a filtered photo or a 3D render.
- Layout and structures match the source; no added buildings, characters or text.
- The sky carries the image; light sources glow plausibly; reflections are consistent.
- No artist names, film titles or recognizable scenes from specific films.

## Known failure modes

| Symptom | Fix in the next prompt |
|---|---|
| Looks like a saturated photo filter | Ask for "hand-painted", "smooth painterly gradients", and "carefully detailed architecture repainted, not traced" |
| Characters or a couple appear in the frame | Repeat "background plate, no characters" at the end |
| Signs gain garbled text | Say "signs carry no legible text" |
