---
name: lov-voice-director
description: >
  配音导演：给旁白或提醒挑合成音色。同一段用几种音色念给你听，响度对齐；选定后整段一次合成、按句切开，
  查念得太平或前后不像一个人。Use when TTS sounds robotic, to audition voices or fix voice drift.
license: MIT
compatibility: "Portable Agent Skills format. Python 3.9+ with numpy; scipy optional (BS.1770 loudness); ffmpeg optional (converting source clips); mlx-whisper optional (per-line listen-back, Apple silicon). Synthesis needs the provider key in the environment (Doubao Seed-TTS 2.0: VOICENGINE_API_KEY). PyYAML only for validate_skill.py."
metadata:
  author: lovstudio
  version: "0.1.0"
  card_standard: lovstudio/skill-card/v1
  content_class: deterministic-output
  tags:
    - tts
    - voice
    - narration
    - audition
    - voice-over
---

# 配音导演 · Voice Director

给一段旁白或一句提醒，用几种音色念同一段给你挑；按你挑的声音一次念完整段，切成一句一个文件，
再查出念得太平、或者前后不像同一个人念的地方。好不好听由你听了定，这里只负责让你听得准、
定下的声音前后一致，并把这次认了哪个、退了哪个记下来。

## Triggers

### Activate when

- “这版配音听着像机器念的，换几个声音我听听。”
- “旁白听着不像一个人念的。” / “中间那几句声音变了。”
- “提醒播报的声音不好听，换几个候选给我听听。”
- “就用第二个声音，把整段旁白念出来，切成一句一个文件。”
- "Audition a few voices for this narration." / "The TTS sounds robotic." / "The narration voice drifts between lines."

### Do not activate when

- 写稿、改稿、去 AI 味：交给写作类 Skill 或片型 Skill 的旁白稿步骤。这里不改一个字，只给合成写念法。
- 作者本人录的音：降噪、剪辑、混音和响度归剪辑 Skill。
- 克隆或模仿某个真实的人的声音：不做，也不收录真人的声音样本。
- 语音转文字、做字幕：交给转写 Skill。

## 交付什么

| 阶段 | 给作者的东西 |
| --- | --- |
| 试听 | `audition.wav`：同一段文字每个音色各念一条，响度对齐，旁白可以夹在原声中间；`audition.md` 对比表：时长、每秒字数、停顿、音高和音量起伏、估价 |
| 定稿 | 整段一次合成的 `NAME.wav`、一句一个的 `lines/<id>.wav`、`takes.json`（每句时长、停顿、位置、回听结果）、一致性报告、本次费用 |
| 记录 | Profile 里这次认了哪个、退了哪个，以及原因 |

## User Profile (cross-session)

`skill.yaml` 声明 `user-profile/v1`。每次运行先读共享的 user、brand、workspace、preferences 和本 Skill 的
`skills.lov-voice-director`。用户直接说出的长期偏好，用 `scripts/profile_store.py record ... --confirm` 写回，
并报告保存路径；推断的值、密钥和整段私人对话不落盘。本 Skill 的记录：

| 记录 | 内容 |
| --- | --- |
| `records.voices.approved` | 认过的音色：`name`、`id`、`provider`、`purpose`（`narration` / `reminder`）、`rate`、`date`、`where`、`said`（作者原话） |
| `records.voices.rejected` | 退过的音色，字段同上，多一个 `reason` |
| `records.provider` | 默认服务商，缺省 `doubao-seed-tts-2` |
| `records.price_per_10k_chars` | 每个服务商每万字符的单价（从服务商计费页或控制台读，写明日期）；没有就只报字数 |
| `records.target_lufs` | 试听对齐的响度，缺省 −19 LUFS |

完整契约见 [User Profile](references/user-profile.md)。

## Skill Group Composition

动手前读 [Skill composition](references/skill-composition.md)。片型 Skill 做到“声音”这一步交给本 Skill，
拿回整段音频和逐句文件；混音和响度归剪辑 Skill；播报提醒的 Skill 只拿走选定的音色 ID。都是按文件交接，
没有隐藏依赖。

## Workflow (MANDATORY)

**按顺序做。** 脚本都在 `$SKILL_DIR/scripts/`，参数用 `--help` 看。

### Step 0: 准备

- 确认 `SKILL_DIR`、numpy 可用；读 Profile 记录。
- 合成要服务商密钥，只从环境变量读（豆包：`VOICENGINE_API_KEY`），不打印、不写进文件、不在报告里出现。
  没有密钥：旁白停下来，报告缺这一项；提醒的试听同样停下，不退回系统语音凑数。
- 每次请求前报字数和估价（`--dry-run`）。单价没有就只报字数，并写明“没有单价”。

### Step 1: 定用途和稿子

- 用途是**旁白**还是**提醒**。旁白要带上下文试听，也要查前后一致；提醒只试听一句。
- 旁白稿一句一行：JSON `{"lines": [{"id", "text", "tts"}]}`，或一行一句的 TXT。`text` 给字幕，`tts` 给合成。
- 跑 `reading_form.py SCRIPT --out SCRIPT.tts.json` 写念法：人名去间隔号、引号去掉、数字按口语念、拆开的
  英文缩写并回去。改动列进报告；作者听出念错的字，改 `tts`，不改 `text`。规则见
  [选声与导演](references/casting-and-direction.md)「念法」。

### Step 2: 选候选

1. 读 `records.voices`：候选三到六个，至少放一个认过的；退过的不放，作者点名的除外。
2. 每部片重新选：上一部认过的只作对照，不默认沿用。
3. 一条语气指令写清像谁在讲、什么口气、不要什么，所有候选共用；语速参数用 0，不往慢里调，要慢写进指令。

写指令和挑候选的做法见 [选声与导演](references/casting-and-direction.md)。

### Step 3: 试听

```bash
python3 $SKILL_DIR/scripts/audition.py SCRIPT.tts.json --only n04,n05,n06 \
  --voice 甲=<音色ID> --voice 乙=<音色ID> --voice 丙=<音色ID> \
  --instruction "<语气指令>" --before 前面的原声.wav --after 后面的原声.wav \
  --out audition/ --ledger ledger.jsonl --dry-run
```

- 去掉 `--dry-run` 再跑一遍才真合成。试听用片子里真实的一段（约 40 秒），前后接上原声：单独念的短样
  听不出机器味，挨着真人原声才听得出来。提醒不接原声，一句就够。
- 上一部认过的录音用 `--from-wav 名字=路径` 放进来对照，不重新合成。
- 对比表里标“平”（音高和音量起伏都不到门槛）的先拿掉，不送给作者；“偏平”（只有一项不到）照常送听。
  把 `audition.wav` 和表一起给作者，问选哪个；不替作者决定好不好听。

### Step 4: 整段一次合成

```bash
python3 $SKILL_DIR/scripts/synth_passage.py SCRIPT.tts.json --voice <选定的ID> \
  --instruction "<同一条指令>" --out voice/ --name full --ledger ledger.jsonl
```

- 全部旁白一次请求，一条指令管到底；要换口气，写进同一条指令。
- 改了一句稿，整段重新合成，不单补那一句。服务超时或限流就整段重试，不拆开补；失败的请求也记账。

### Step 5: 切句

```bash
python3 $SKILL_DIR/scripts/slice_lines.py voice/full.json --out voice/lines --asr auto
```

服务的逐字时间只用来找切点附近，真正的切点在音频的静音中点；句中停顿原样保留。回听（mlx-whisper）
低于 0.9 的句子列给作者，先听再改念法。回听要用装了 mlx-whisper 的 Python 跑这一步；本机 Hugging Face 缓存里
已经有模型时直接用缓存，不联网。回听出错时切好的文件照样留下，原因写进 `takes.json`。

### Step 6: 一致性检查

```bash
python3 $SKILL_DIR/scripts/voice_check.py voice/lines/*.wav --same-voice --passage voice/full.wav \
  --takes voice/lines/takes.json --reference <上一版认过的 full.wav>
```

- 漂移：某句音高中位数离全体超过 4 个半音。查是不是分了几次合成、中途换过指令，然后整段重新合成。
- 平（在整段上判，不按句判）：退回 Step 3 换候选；偏平只提示。每秒字数低于 3：听一下是不是多念了东西；
  偏快不判。
- `--reference` 报这次整体比上一版高或低几个半音：同一个音色、同一条指令，两次整段合成之间也差过近 2 个
  半音，超过 1.5 个半音就请作者听一下，不判对错。

门槛和出处见 [检查与门槛](references/checks.md)。

### Step 7: 验收与交接

全部满足才交出去：

1. 作者听过试听并选定了音色。
2. 漂移检查没有标出句子；覆盖检查没有切丢声音；回听低于门槛的句子作者已经听过。
3. 整段旁白交给剪辑时只用一个增益，不逐句调响度。
4. 旁白：把 `full.wav`、`lines/`、`takes.json` 交给剪辑 Skill 混音。
5. 提醒：把选定的音色 ID 交给播报提醒的 Skill，按那个 Skill 自己的 Profile 记录写入（例如视频分发助手的
   `records.notify_tts.voice`），失败时按它的设置只发通知。

### Step 8: 写回 Profile

作者说了认哪个、退哪个，用原话写回：

```bash
python3 $SKILL_DIR/scripts/profile_store.py record --skill-id lov-voice-director \
  --path records.voices.approved \
  --value '[{"name": "<音色名>", "id": "<音色ID>", "provider": "doubao-seed-tts-2", "purpose": "narration", "rate": 0, "date": "YYYY-MM-DD", "where": "<哪部片>", "said": "<作者原话>"}]' \
  --confirm
```

`record` 会整项覆盖：先 `read` 出现有列表，追加后再写回。退回的写进 `records.voices.rejected`，带 `reason`
（像机器人、不像一个人、不适合这个题材……）。报告保存路径。

## 失败与恢复

| 作者说的 / 检查标的 | 先查 | 再做 |
| --- | --- | --- |
| “像机器人” | 语速是不是调慢了；有没有语气指令；起伏是不是偏低 | 换候选重做试听，指令写清口气 |
| “不像同一个人”，或标了漂移 | 是不是分几次合成；中途换过指令没有 | 整段重新合成，一条指令到底 |
| 念错字、念出了指令 | 回听低的句子；指令是不是写进了正文 | 改 `tts`；指令只放服务商给的指令字段 |
| 服务超时、限流 | 账本里已经发出的请求 | 整段重试，费用记上 |
| 没有密钥 | 环境变量 | 旁白停下报告；提醒的试听也停下 |

## 私有边界

- 密钥只放在环境变量里。
- 作者的音色偏好存在 Profile 里，不进源码。
- 示例和测试用另编的文本，不用作者没发布的稿子。
- 不收录、不克隆真人的声音。

## 脚本一览

| 脚本 | 做什么 |
| --- | --- |
| `reading_form.py` | 给旁白稿写念法（`tts`），原文不动 |
| `audition.py` | 试听包：多个音色念同一段，响度对齐，可夹原声，出对比表 |
| `synth_passage.py` | 整段一次合成，缓存、记账、估价，带回逐字时间 |
| `slice_lines.py` | 按静音中点切句，覆盖检查，可选回听 |
| `voice_check.py` | 平不平、漂移、每秒字数、和上一版比整体音高 |
| `voice_lib.py measure` | 单独量一个或几个 WAV |
| `profile_store.py` | 读写 Profile 记录 |

服务商接口、已用过的音色 ID 和别家服务的坑见 [服务商](references/providers.md)。

## Dependencies

- Python 3.9+，numpy。
- 可选：scipy（按 BS.1770 量响度，没有就用不计权的 RMS 并在结果里写明）、ffmpeg（转换原声片段）、
  mlx-whisper（逐句回听，Apple 芯片）。
- 合成：服务商密钥放环境变量；豆包语音合成 2.0 用 `VOICENGINE_API_KEY`。
- PyYAML 只用于 `validate_skill.py`。

## 通用反馈闭环

用户在 Skill 驱动任务中提出修改意见时，继续当前产物前必须执行：

1. 先判断意见是 `task-specific`（仅本次）还是 `reusable`（可跨任务复用）。
2. `task-specific` 只修改当前任务，不改 Skill。
3. `reusable` 先确定作用域：领域规则先更新对应 canonical Skill；适用于所有 Skill 的规则先更新共享规范。
4. 完成规则更新、版本、lint 与分发核验后，再把修改应用到当前任务。
5. `reusable` 修改会使此前的“确认”“继续”“发吧”失效；完成当前产物修改和回读后必须停下，等待用户下一步指示，不自动进入发布、提交或其他外部写入。
