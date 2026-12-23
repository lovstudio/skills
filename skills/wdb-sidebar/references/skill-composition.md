# Skill Group Composition

## Nearby Skills Inspected

WDB CLI provides a read-only query and a single active selection. WDB Cowork resolves a named target and prepares a transcript for one-off work. WDB Export handles selected record cards. Open Codex Session navigates to a known thread without adding work to it.

## Atomic Handoffs

The optional upstream is an already authorized WDB manifest or exported SQLite file. The core owns binding, change detection, selection and response validation. Codex app-server accepts the saved thread ID and an incoming text batch, and returns a draft or a next step. For a separately requested attachment review, use Cowork with an explicitly identified chat. Export and navigation do not participate in automatic delivery.

## Overlap Decisions

The MIT snapshot and chat subset in wdb_reader.py and the base UI derive from wdb-cli-skill v0.7.1 at d1fb7a01ca367b0d64d66d37687cec7afe29756e. The accompanying WDB-LICENSE applies. Keep snapshot safety and selection behavior aligned when updating that source. The sidebar owns a separate state directory and can run alongside the older page. It does not include a key scanner, message sender, or cloud storage service.

## Composition Decision

Single Skill with an embedded reader and panel. No installed sibling is needed for the rehearsal or for an authorized, ready data source. Each real delivery is scoped by account, chat, Codex thread and current event. Optional authoring guidance applies to original prose only.
