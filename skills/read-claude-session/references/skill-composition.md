# Skill Group Composition

## Nearby Skills Inspected

- `lov-read-codex-session`: reads a Codex thread from Claude Code and other
  hosts. Mirror image of this Skill; it owns Codex rollouts, this Skill owns
  Claude Code transcripts. Not composed.
- `lov-open-codex-session`: opens a Codex task in the Codex window. Navigation
  only. Not composed.
- `lov-claude-session-stat`: statistics (time, turns, tokens, cost) for one
  Claude Code session. Shares the same resolution inputs (title, `local_` ID,
  CLI UUID, path) and desktop metadata. Overlap is limited to resolution; this
  Skill carries its own copy of that logic so neither depends on the other.
- `lov-share-session`: turns a session into a public or paid online page.
  Optional downstream consumer.
- `lov-search-chat`: recalls past sessions by topic from the local index and
  returns a session ID. Optional upstream when the user has no link or title.
- `session-logs`: third-party jq recipes for another agent's log folder
  (`~/.clawdbot`). Different data layout. Not composed.

## Atomic Handoffs

- Upstream: `lov-search-chat` → stable session ID → this Skill reads it. The
  user confirms the hit before reading.
- Core: this Skill → `claude://` link plus handoff line (handoff mode); summary
  or condensed Markdown file (read mode). The reading agent owns acceptance of
  how it uses the content.
- Downstream: the condensed Markdown or session ID may be given to
  `lov-share-session` when the user separately asks to publish; publishing is
  never implied by this Skill.

## Overlap Decisions

Statistics stay in `lov-claude-session-stat`; content handoff stays here.
Codex sessions stay in the Codex Skills. Resolution logic is duplicated on
purpose to keep both Skills self-contained.

## Composition Decision

Single Skill. Handoff and read are two modes of one outcome (another agent can
see what a Claude session did) and share the same resolver and parser.
