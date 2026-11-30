# Riso 孔版 · Riso Print

- **id**: `riso-print`
- **Mode**: image-to-image; the source image is required.
- **Best for**: scenes, still life, street and travel photos with clear shapes and
  strong light. For an identity-preserving single-person avatar use `lov-riso-portrait`
  instead.
- **Defaults**: aspect `4:5`, size `2K`, three inks.

## Look

The scene is rebuilt as two or three flat spot-ink layers printed on uncoated paper.
Overprinted layers mix into new tones; tonal areas become halftone dots and grain;
layers sit slightly out of register; bare paper is the highlight. It must read as a
real print, not as a photo with a grain filter.

## Inspect the source

- Composition, camera angle and the named structures that must stay in place.
- The dominant light color and the dominant shadow color — they decide the inks.
- Large flat areas (sky, walls, water) that will carry halftone.
- Existing text: usually simplified to shapes; keep legible only when the user asks.

## Ink sets

| Set | Inks | Suits |
|---|---|---|
| warm-industrial | fluorescent orange, medium blue, black | rust, sunset, brick, metal |
| classic | fluorescent pink, blue | portraits of places, night, neon |
| botanical | green, fluorescent pink, yellow | gardens, markets, flowers |
| mono-plus | black, one user color | documents, archives, minimal scenes |

Pick from the source's light and shadow colors; never exceed three inks.

## Prompt template

```text
Transform the uploaded image into a risograph (Riso) print of the same scene. Keep the composition, camera angle and every major structure in place: [named structures]. [How to treat existing text.]

Rebuild the image as [two/three] spot-ink layers printed on warm off-white uncoated paper: [ink 1] for [areas], [ink 2] for [areas][, and ink 3 for areas]. Where layers overlap they mix into new tones by overprinting. Tonal areas are made of visible halftone dots and coarse grain, not smooth gradients. Show 1-2 mm misregistration between the layers, slightly uneven ink density, small ink-starved patches, and bare paper as the highlights. Flatten the image into bold printed shapes; it must read as a real Riso print, not a photo with a filter.

Leave a narrow margin of bare paper around the printed area. No added text, no title, no logo, no frame. Avoid photographic gradients, 3D rendering, glossy finish, neon glow, and more than [N] ink colors.
```

## Style checks

- Only the chosen inks appear (plus their overprint mixes and bare paper).
- Halftone dots and grain are visible at 100%; no smooth photographic gradients remain.
- Misregistration is visible but slight; the scene is still readable.
- Structures, perspective and composition match the source.
- A paper margin surrounds the print; no stray text was added.

## Known failure modes

| Symptom | Fix in the next prompt |
|---|---|
| Scene signs turn into blank plates | Expected under "simplified shape"; name the exact sign text if it must stay legible |
| Changing to a taller aspect than the source adds sky or ground | Acceptable when the subject stays complete; otherwise keep the source aspect |
| Result looks like a grainy photo | Ask to "flatten into bold printed shapes" and forbid smooth photographic gradients |
