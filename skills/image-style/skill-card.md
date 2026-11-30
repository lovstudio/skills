# 图像风格工坊 · Image Style Studio · Skill Card

This human-readable card mirrors `skill-card.yaml`. It is a release record, not
an implementation note.

## Description

Restyles a photo or reference image with one style from a built-in library — zine
composition, Riso print, blueprint, ink wash, anime skyscape — or generates from text
in that style,
then checks the result against the style's own rules. New styles join the library one
verified case at a time.

## Owner

LovStudio — https://lovstudio.ai

## License / Terms

MIT for the Skill source. Users remain responsible for source-image rights, provider
terms, model charges and the final use of generated images. The zine-composition style
credits the public repository `ink7011/zine-composition-beauty`, which carries no
license file; this Skill's wording is original and copies none of its text.

## Use Case

Creators, designers and editors supply a photo or painting and name a style, or ask for
another variant of an earlier result ("换成克莱因蓝再出一版"). The Skill inspects the
source, fills the style's prompt template, generates, checks and reports.

## Deployment Geography

Global; runs wherever the agent can reach OpenRouter.

## Requirements / Dependencies

- `OPENROUTER_API_KEY` with credit for `openai/gpt-5.4-image-2`
- Python 3.8+ standard library
- An agent runtime that can view images

## Known Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Duplicated structures or invented facts (e.g. dimension values) | Exactly-once and no-invented-numbers rules in templates; quality gate; one targeted regeneration |
| Garbled CJK text, seals, long copy | Generated without them; exact text added afterward; all text read at 100% crop |
| Filter-like result | Style checks require the look to be rebuilt |
| Third-party rights in source images | No public upload; rights stay with the user |

## References

- [Machine-readable card](skill-card.yaml)
- [Primary Skill instructions](SKILL.md)
- [Quality gate](references/quality-gate.md)
- [Adding a style](references/style-authoring.md)

## Skill Output

One PNG per run (size per aspect at 2K, e.g. 1664×2496 at 2:3) saved next to its
`.prompt.txt`, with pixel size and cost reported. Parameters: style id, aspect, size,
and style parameters such as accent color, ink set and labels.

## Skill Version

0.2.0

## Ethical Considerations

Use only images the user may transform. Styles describe a look in general visual terms;
prompts never name a living artist or reproduce a specific film, artwork, scene or
character. Do not present generated scenes as documentary photographs. Credit external style sources and check their license before
redistributing derived material.

## LovStudio Evidence

### User Cases

See [`cases/cases.json`](cases/cases.json): one industrial scene run through four
styles, including the two first passes that failed and how they were fixed, plus a
synthetic street photo re-lit as an anime skyscape.

### Dimension Map

Source recognizability 0.9, style fidelity 0.85, factual integrity 0.75, run
efficiency 0.8 — each with its evidence in `skill-card.yaml`.

### Pricing Basis

Free. See [`pricing-card.yaml`](pricing-card.yaml).

### Distribution

| Channel | Status | Evidence |
|---|---|---|
| local | installed | 2026-11-30: host skill entries resolve to this source |
| github | private-source | 2026-11-30: private repository; the public copy comes from the `lovstudio/skills` mirror |
| lovstudio | live | 2026-11-30: lovstudio/skills#135 merged (268b461); lovstudio.ai/skills/image-style returns 200 with 0.2.0; isolated install of 0.2.0 and a compare sheet render passed. lovstudio.cn waits for the domestic mirror job |
| workbuddy, skillpay | not-published | — |
