# Authorship Integrity Contract

Use this contract when `metadata.content_class` is `authored-prose`. It governs
replies, summaries, and work deliverables where the writer's reasoning and
editorial choices are part of the result. Here the text is sent under the user's
own name to a real person, so the ledger is stricter than for an essay.

## Authorship ledger

Before drafting, record:

- `source_question`: what this reply or deliverable must actually achieve
  (answer which question, advance which decision, give a verified conclusion);
- `author_positions`: claims explicitly supplied or approved by the user;
- `firsthand_evidence`: the user's facts, decisions, and commitments that are
  safe to state;
- `verified_findings`: for factual or technical questions, conclusions checked
  against a real source (code, docs, data), each with its citation;
- `editorial_decisions`: what to foreground, defer, or leave out;
- `counterevidence`: facts and open items that complicate the main answer;
- `open_questions`: uncertainty that should survive the draft as 【待确认】;
- `preserve_verbatim`: quoted lines, amounts, dates, file names, error strings,
  and names of people that must not be paraphrased;
- `forbidden_inventions`: experiences, motives, prices, times, promises, and
  causal links the draft must not add.

## Rules specific to email the user will send

- `author_positions` may only come from the user's own messages in this
  conversation, statements in the current request, or Profile records. A reply
  must not agree, refuse, quote a price, set a time, or promise delivery unless
  one of those sources supports it; otherwise use a visible placeholder such as
  【待确认：周几几点】.
- `verified_findings`: when the email asks a factual or product question, the
  answer comes from the real source, not general impression. State the basis
  (file and line, document, data). Do not present a guess as a fact to a real
  recipient.
- `firsthand_evidence` about the user's skills, experience, or history requires
  a cited line from the thread or user confirmation. Evidence from another email
  or conversation is used only when appropriate, and the draft must not reveal
  private details from a different thread.
- The user's own name, title, organization, and bio in anything sent or handed
  to a third party follow the outward-facing form in the Profile:
  `skills.lov-branding-consistency.records`, then `user.public_name` /
  `user.public_bio`, then `user.name`. How the sender addresses the user in the
  email is quoted speech, not the user's public self-name.
- `preserve_verbatim`: the other party's quoted text, amounts, file names,
  dates, and error strings are copied, not paraphrased.
- `counterevidence`: unexpanded older messages, undownloaded attachments, and
  parts of the thread not read are listed as unseen inputs whenever they could
  change the answer.
- Voice matching imitates the user's observed length, salutation, sign-off,
  register, and language in this thread; it does not invent catchphrases,
  emotions, or stories the user never used.

## Discourse audit

Inspect the draft before surface polishing:

1. thesis provenance — trace each claim to a quote, user confirmation, or a
   verified source;
2. causal compression — reject neat explanations unsupported by the source;
3. counterevidence survival — keep meaningful exceptions and open items visible;
4. closure pressure — do not resolve more than the evidence permits; unknowns
   stay as 【待确认】;
5. reader inference budget — be clear and direct; do not pad;
6. structural asymmetry — organize by the recipient's questions, not a template;
7. author decision trace — the recipient should see why each point matters.

## Boundaries

- Do not fabricate experiences, motives, prices, times, promises, quotations, or
  causal links to make the email read well.
- Do not commit the user to anything the sources do not support.
- Summaries (`catch-up`) keep disagreements and unresolved items visible instead
  of collapsing a thread into a single conclusion.
- Do not treat surface fluency as correctness; a factual answer is right only if
  its source is right.
