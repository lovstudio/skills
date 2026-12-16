# User Profile contract

Every Skill created by Skill Creator declares `user-profile/v1` in `skill.yaml`.
The contract connects independent sessions to one user-owned JSON Profile while
keeping the Skill source portable across users and brands.

## Shared shape

The host supplies the Profile through `SKILL_PROFILE_PATH` (or the runtime's
configured profile path). The stable shared scopes are:

- `user`: user identity, language, timezone, and other personal working defaults.
- `brand`: public brand facts, site, logo, tone, profile, and design guidance.
- `workspace`: project roots and output locations.
- `preferences`: shared preference values when the host stores them in the Profile.
- `skills.<skill_id>.profile`: Skill-specific defaults.
- `skills.<skill_id>.records`: durable decisions and preferences learned from
  direct user statements for this Skill.

The Profile may also use the runtime's canonical `identity` fields. Manifest
field aliases bridge `identity.*` and the portable `user.*` / `brand.*` names.

## Read on every run

1. Read the current request and project context.
2. Read the shared Profile and the `skills.<skill_id>` namespace.
3. Resolve values in this order: current request, project context, Skill records,
   shared preferences, shared user/brand Profile, safe defaults.
4. Keep `profile_scope` and field provenance available for the final result.

Do not copy resolved personal paths, brand values, or private records into the
committed Skill source.

## Persist directly stated values

When the user explicitly gives a value meant to survive later sessions, save it
immediately after the user statement and report the canonical path:

```bash
python3 scripts/profile_store.py record \
  --skill-id lov-example \
  --path records.subtitle_level \
  --value '"cet4"' \
  --confirm
```

For shared facts, use `--path brand.<field>` or `--path user.<field>`. The
script writes JSON atomically, preserves unrelated Profile data, increments a
numeric Profile revision when present, and never echoes the stored value.

Inferred information, credentials, tokens, cookies, and secret-like fields stay
out of durable records. If the user has not stated that a value should persist,
keep it in the current request context.

## Read the connected context

```bash
python3 scripts/profile_store.py read \
  --skill-id lov-example \
  --pretty
```

The result contains `user`, `brand`, `workspace`, `preferences`, `skill`, and
`records` scopes. A host using `skill-runtime/v1` also returns the same binding
as `profile_scope` and `profile_contract`.

## Compatibility

`--user-config` remains accepted by the Creator as a compatibility flag for old
invocations. The Profile contract is now always generated; users do not choose
an initialization mode.

## lov-wdb-cowork records

All values live under `skills.lov-wdb-cowork.records` and are written only after
the user states them directly.

| Path | Type | Example statement | Use |
| --- | --- | --- | --- |
| `records.account` | string | “默认用我的主号” plus the account fragment | passed to `--account` |
| `records.reply_style` | string | “回复短一点，不用感叹号” | voice rules when drafting; overrides chat samples when they conflict |
| `records.self_names` | list of strings | “群里大家叫我川哥” | each passed to `--self-name` for `@我` text matching |
| `records.default_limit` | integer | “默认看最近 300 条” | `context --limit` |
| `records.target_notes` | object: display name → note | “张三是客户，回他要正式” | tone and relationship context for that conversation |
| `records.whisper_model` | string (local file path) | “语音转写用我下好的 large-v3，在 ~/models/ggml-large-v3.bin” | `voice --model` |

`target_notes` is one object. Read it, merge the new entry, and write the whole
object back:

```bash
python3 scripts/profile_store.py record --skill-id lov-wdb-cowork \
  --path records.target_notes \
  --value '{"张三": "客户，回复用您，正式一些"}' --confirm
```

Never store message text, drafts, contact lists, attachment paths, or inferred
relationship judgments in the Profile.

## Records read from the brand gate

`read --skill-id lov-wdb-cowork` returns only this Skill's records. When the
output puts the user's own name, title, organization, or bio in front of a third
party (a sign-up form filled on the user's behalf, a roster, a signature, a bio,
an outward-facing document), also read the brand gate's records:

```bash
python3 scripts/profile_store.py read --skill-id lov-branding-consistency --pretty
```

| Source | Use |
| --- | --- |
| `skills.lov-branding-consistency.records` (for example a public-name policy or a public bio) | followed as written, including the scope the record states |
| `user.public_name`, `user.public_bio` | used when the brand gate has no matching record |
| `user.name` | last fallback for a name |

Resolution order: current request, brand gate records, `user.public_*`,
`user.name`; ask the user one question when none of them answers it. How the
other party addresses the user in the chat is not a source for the
outward-facing form: do not put it in a name field, and do not write two names
side by side or one in parentheses after the other.

This Skill reads these records and never writes them. A public-name or bio
preference the user states belongs to `lov-branding-consistency`, which persists
it in its own namespace.
