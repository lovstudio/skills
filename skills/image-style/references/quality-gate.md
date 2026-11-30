# Quality gate

Run these checks on every result, then the style file's own checks. Look at the image;
a successful API call is not evidence.

## How to look

1. Make a viewing copy with the long edge ≤ 1600 px (for example
   `sips -Z 1400 in.png --out preview.jpg -s format jpeg` on macOS) and inspect the whole page.
2. Crop every piece of text — scene signs, labels, title blocks — at 100% and read it
   character by character.
3. Read the output's pixel size from the script's JSON line; report it.

## Common checks

| Check | Pass when |
|---|---|
| Recognizable | The scene or subject is identifiable at thumbnail size |
| Faithful | Structures, order, perspective and key details match the source; nothing duplicated, nothing invented |
| Real style | The style is rebuilt in the image, not a filter laid over a photo |
| Text | Every visible text is spelled correctly; no stray text appeared |
| Palette | Only the colors the style allows |
| Spec | Aspect and size match the request |

## Regeneration rule

- A failed major check → name the failure, tighten the prompt with the matching fix from
  the style's failure-mode table, regenerate once.
- Still failing after one regeneration → deliver the best version, state the remaining
  defect plainly, and offer a targeted next step. Do not loop.
- Fix one fact per regeneration and restate that everything else stays unchanged.

## Text the model should not typeset

The model is unreliable at writing new CJK text, seals and long copy. Generate without
them and add exact text afterward with a layout tool (HTML/CSS render, design app).
Existing text inside the source image may be preserved; verify it by crop.

## Report

Deliver: the image, its path and pixel size, the final prompt file path, the parameters
used, the check results (pass / known defect), and the API cost the script printed.
