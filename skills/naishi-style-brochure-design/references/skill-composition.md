# Skill Group Composition

Inspected on 2026-11-30 against the local Skill source root and the installed Skill list.

## Nearby Skills Inspected

| Skill | Routing contract | Relation |
|---|---|---|
| `lov-branding-deck-creator` | 16:9 brand deck for partners in a rate-card or classic theme; can redo a deck after a reference | overlap in engine and gates, different outcome |
| `lov-iris-style-card-design`, `lov-jessy-style-card-design` | Clone one named business-card design for the current subject | same pattern (one named reference, one output type), different output |
| `lov-branding-consistency` | Audience, brand role and visibility gate for reader-visible copy | declared dependency |
| `lov-any2deck` | Slides as full-page images or a mono PPTX from text | not composed |
| `lov-bp` | Investor deck outline, draft and polish | not composed |
| `lov-event-poster`, `lov-product-onepage` | Single poster or one-page sheet | not composed |
| `lov-any2pdf` | Markdown to typeset PDF | not composed |

## Atomic Handoffs

- Upstream, optional: any source of confirmed brand facts (brand profile, website capture,
  an earlier deck made with `lov-branding-deck-creator`). Artifact: text, numbers with
  dates, photos. This Skill owns the evidence ledger and the acceptance gates.
- Core: this Skill owns the square brochure: pages, PPTX, PDF, preview and manifest.
- Downstream, optional: none required. The PDF and PPTX are final files.
- `lov-branding-consistency` reviews audience-visible copy; it does not render anything.

## Overlap Decisions

`lov-branding-deck-creator` shares the render engine and gate scripts. It stays separate
because the outcome differs: that Skill produces a 16:9 presentation in its own themes and
chooses structure from the user's outline or another reference; this Skill reproduces one
fixed visual theme on a square page and keeps that theme unchanged. The engine copy here
carries four additions made for this format (configurable canvas, rounded photo corners
baked into PPTX pictures, light-weight font mapping, per-occurrence picture positions).
Engine fixes should be ported between the two sources by hand; neither imports the other.

## Composition Decision

Single Skill. One outcome (a brand brochure in one fixed style), one pipeline (brief,
evidence, scaffold, pages, render, gates). The engine, theme, scaffold and gates ship inside
this source, so no sibling Skill is required at run time.
