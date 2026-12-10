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
  --skill-id lov-voice-director \
  --path records.target_lufs \
  --value '-19' \
  --confirm
```

For shared facts, use `--path brand.<field>` or `--path user.<field>`. The
script writes JSON atomically, preserves unrelated Profile data, increments a
numeric Profile revision when present, and never echoes the stored value.

Inferred information, credentials, tokens, cookies, and secret-like fields stay
out of durable records. If the user has not stated that a value should persist,
keep it in the current request context.

## 本 Skill 的记录

都在 `skills.lov-voice-director.records` 下：

| 路径 | 类型 | 说明 |
| --- | --- | --- |
| `voices.approved` | 列表 | 认过的音色。每项：`name`（显示名）、`id`（服务商的音色 ID）、`provider`、`purpose`（`narration` 或 `reminder`）、`rate`、`date`、`where`（哪部片或哪类提醒）、`said`（作者原话） |
| `voices.rejected` | 列表 | 退过的音色，字段同上，另加 `reason`（例如“像机器人”“不像同一个人”“不适合这个题材”） |
| `provider` | 字符串 | 默认服务商，缺省 `doubao-seed-tts-2` |
| `price_per_10k_chars` | 对象 | 服务商 → 每万字符单价；写明从哪读的、哪天读的（`{"doubao-seed-tts-2": {"price": 0, "source": "", "date": ""}}`） |
| `target_lufs` | 数字 | 试听对齐的响度，缺省 −19 |

只有作者亲口说的才写：“就用第二个”写进 `approved`（记下第二个是哪个音色），“这版听着像机器念的”写进 `rejected`，
并带上当时的语速和有没有指令。`record` 会整项覆盖，追加前先 `read` 出原列表。音色偏好不写进源码。

## Read the connected context

```bash
python3 scripts/profile_store.py read \
  --skill-id lov-voice-director \
  --pretty
```

The result contains `user`, `brand`, `workspace`, `preferences`, `skill`, and
`records` scopes. A host using `skill-runtime/v1` also returns the same binding
as `profile_scope` and `profile_contract`.

## Compatibility

`--user-config` remains accepted by the Creator as a compatibility flag for old
invocations. The Profile contract is now always generated; users do not choose
an initialization mode.
