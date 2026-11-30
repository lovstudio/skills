# Skill Group Composition

## Nearby Skills Inspected

| Skill | Routing contract | Relation |
|---|---|---|
| `lov-image-creator` | Purpose-driven image generation, designed graphics, image prompts | overlap at the edge: owns "an image for a purpose" without a named style library; this Skill owns "this image in that named style" |
| `lov-riso-portrait` | Identity-preserving single-person Riso avatar via gpt-image-2 | not composed: portraits route there; `riso-print` here covers scenes |
| `lov-bw-portrait` | Identity-preserving B&W studio avatar | not composed: portrait-specific identity checks live there |
| `lov-professional-portrait`, `lov-spectacular-ps` | Retouched or cinematic portraits of a real person | not composed: person-centric outcome |
| `lov-visual-clone` | Extracts visual DNA from a reference design into a reusable prompt | upstream atom: its replication prompt can seed a new style file through `references/style-authoring.md` |
| `lov-nano-banana-pro` | Structures an image request into a generation or edit prompt | not composed: this Skill's style templates already own prompt structure |
| `lov-image-decorator` | Adds a caption bar and logo to an existing image | downstream atom: takes the finished PNG when the user wants a caption or brand mark |
| `lov-event-poster`, `lov-channels-cover` | Posters and covers with real copy hierarchy | downstream atom: a styled image can be their background art; copy stays theirs |
| `lov-style-clone` | Clones a writing style for text | not composed: text, not images |
| `baoyu-image-gen` | Multi-provider image generation backend | not composed: this Skill ships its own standard-library OpenRouter client |

## Atomic Handoffs

| Direction | Artifact | Owner of acceptance |
|---|---|---|
| upstream `lov-visual-clone` → this Skill | replication prompt or style notes for a new style | this Skill, after one real case passes the quality gate |
| this Skill → `lov-image-decorator` | finished PNG plus caption text from the user | `lov-image-decorator` |
| this Skill → poster/cover Skills | finished PNG used as background art | the poster/cover Skill owns copy and layout |

All handoffs are optional and happen through files. No sibling Skill is required to
produce a styled image.

## Overlap Decisions

`lov-image-creator` could have gained a style option, but it is organized by output
purpose (illustration, layout, prompt). A style library needs per-style templates,
failure-mode tables and a growth workflow, which would crowd that controller. Kept as a
separate Skill; route "an image for X" there and "make this look like style Y" here.

Portrait styles stay in their own Skills because identity preservation needs face,
hand and crop checks that scene styles do not.

## Composition Decision

Single Skill. All styles share one input contract (source image + style + parameters),
one generator script and one quality gate; a style is a mode, not an independent stage.
A Skill Kit would add module boundaries without separate inputs or outputs.
