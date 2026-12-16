# Authorship Integrity Contract

Use this contract when `metadata.content_class` is `authored-prose`. It governs
essays, articles, reports, scripts, letters, and other prose where the writer's
reasoning and editorial choices are part of the deliverable.

## Authorship ledger

Before drafting, record:

- `source_question`: the real question or tension behind the piece;
- `author_positions`: claims explicitly supplied or approved by the user;
- `firsthand_evidence`: experiences, observations, decisions, and emotions that
  are safe to write in the first person;
- `editorial_decisions`: what to foreground, omit, defer, or leave unexplained;
- `counterevidence`: facts and interpretations that complicate the main claim;
- `open_questions`: uncertainty that should survive the draft;
- `preserve_verbatim`: quotations, transcripts, legal text, names, numbers, and
  identifiers that must not be paraphrased;
- `forbidden_inventions`: experiences, motives, facts, quotations, and causal
  links the Skill must not add.

## Discourse audit

Inspect the draft before surface polishing:

1. thesis provenance — trace each major claim to evidence or an explicit author
   decision;
2. causal compression — reject neat explanations that collapse a complex process
   without support;
3. counterevidence survival — preserve meaningful exceptions and alternatives;
4. closure pressure — do not resolve more than the evidence permits;
5. reader inference budget — leave room for readers to connect supported ideas;
6. structural asymmetry — let the material determine section size and order;
7. author decision trace — show why a fact, example, or boundary mattered.

## Boundaries

- Do not fabricate personal noise, false starts, typos, memories, or emotional
  confession to simulate humanity.
- Do not force every piece into conflict, reversal, open ending, or human-values
  uplift. Those are options only when the material supports them.
- Do not treat surface metrics or detector scores as authorship proof.
- For `verbatim`, preserve source text. For `microcopy`, optimize clarity and
  brand fit. For `deterministic-output`, validate correctness and completeness.

## Chat replies and cowork output

This Skill drafts text the user will send under their own name to a real person,
so the ledger is stricter than for an essay:

- `author_positions` may only come from the user's own messages in this
  conversation, statements the user makes in the current request, or Profile
  records. A reply must not agree, refuse, quote a price, set a time, or promise
  delivery unless one of those sources supports it; otherwise use a visible
  placeholder such as 【待确认：周几几点】.
- The user's own name, title, organization, and bio in anything handed to a
  third party (a form filled on the user's behalf, a roster, a signature, a
  bio) follow the outward-facing form recorded in the Profile:
  `skills.lov-branding-consistency.records`, then `user.public_name` /
  `user.public_bio`, then `user.name`. How the other party addresses the user
  in the chat is quoted speech, not an `author_position` on what the user calls
  themselves in public.
- `firsthand_evidence` about the user's skills or experience requires a cited
  message (`m<id>` and time) or user confirmation. Evidence from another chat is
  allowed only when the user's message there was public to that group, and the
  draft must not reveal private details from a different conversation.
- `preserve_verbatim`: quoted lines, 接龙 lists, amounts, file names, dates, and
  names of people are copied, not paraphrased.
- `counterevidence`: voice messages, images, unreadable shards, and truncated
  previews are listed as unseen inputs whenever they could change the answer.
- Voice matching imitates the user's observed length, punctuation, and register
  in this chat; it does not invent catchphrases, emotions, or personal stories
  the user never used.
- Summaries (`catch-up`) keep disagreements and unresolved items visible instead
  of collapsing a thread into a single conclusion.
