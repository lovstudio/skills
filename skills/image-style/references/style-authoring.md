# Adding a style

The library grows one verified style at a time. A style is a reference file plus one
real case; a prompt that was never run is not a style.

## When

- The user names a look the library does not have ("做成 Bauhaus 海报风", "add a
  cyanotype style").
- The user supplies a reference image or repository and asks to turn its look into a
  reusable style. Extract the look in your own words; credit the source in the style
  file; do not copy its text wholesale, and check its license before any public release.

## Steps

1. Pick an id in kebab-case and a short bilingual display name.
2. Copy the section layout of an existing style file into
   `references/styles/<id>.md`: header (id, mode, best for, defaults, credit), Look,
   Inspect the source, Prompt template with bracketed slots, Parameters (if any),
   Style checks, Known failure modes.
3. Write the Look as 3–6 rules that a reviewer can check on the image.
4. Run it on one real input through `scripts/generate.py`, inspect with
   `references/quality-gate.md`, and regenerate once if a major check fails.
5. Record every failure you saw and its prompt fix in the failure-mode table.
6. Add the style to the library table in `SKILL.md`, add the case to
   `cases/cases.json` with a compressed artifact in `cases/artifacts/`, bump the minor
   version on every version surface, and note it in `CHANGELOG.md`.
7. Run `python3 scripts/validate_skill.py .` before calling the style done.

## Rules

- One style = one coherent look. Variants (inks, accents) are parameters, not new styles.
- A look users name after a living artist ("新海诚风格") becomes a style described in
  visual terms. The prompt never names the artist, a film, a character or a specific
  scene; the style file may mention the popular name only to route requests.
- Defaults must produce a good result with no user parameters.
- Name what must stay faithful to the source and what the style may discard.
- Never promise a capability the generator failed to show in the real case.
