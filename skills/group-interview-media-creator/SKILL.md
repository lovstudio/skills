---
name: lov-group-interview-media-creator
description: >
  群访短片：把饭局、沙龙等多人轮流发言的手机实录按人组织，串成一条每个人都出场的竖版主片，或每位嘉宾各出一条单人短片，逐人落实聊天记录里的不露出与删词要求；一人受访不走这里。Use when every guest must appear in a group dinner or salon film, or each needs a short.
license: MIT
compatibility: >
  Portable Agent Skills format. macOS on Apple Silicon. Python 3.9+ in one persistent venv with numpy, opencv-python, pillow, opencc, pypinyin and mlx-whisper;
  transcription uses two local Whisper models (large-v3 about 3.1 GB, large-v3-turbo about 1.6 GB);
  FFmpeg/FFprobe; swiftc for the AVFoundation HDR reader and the Vision face and text tools; Node 20+ and Remotion 4 for the starter project.
  Mixing, card timing and audio QC call lov-video-studio scripts (0.34.0 or later); transcription, BGM and the single-frame scan call lov-interview-media-creator tools that do not read its EDL.
  Optional OPENROUTER_API_KEY for Lyria BGM (about $0.08 per track, observed 2026-11).
depends_on:
  - lov-branding-consistency
  - lov-video-studio
  - lov-interview-media-creator
dependencies:
  - name: "lov-video-studio 0.34.0 或更新（混音、母带、SMR、字卡时机与音频质检脚本；缺失时停在混音前）"
    check: 'test -f "${MEDIA_CREATOR_DIR:-$HOME/.agents/skills/lov-video-studio}/scripts/card_timing.py"'
    install: "npx -y lovstudio@latest skills add media-creator -y"
  - name: "lov-interview-media-creator（转写、配乐生成、人声判定、单帧坏帧扫描这几个通用工具）"
    check: 'test -f "${INTERVIEW_MEDIA_CREATOR_DIR:-$HOME/.agents/skills/lov-interview-media-creator}/scripts/glitch_scan.py"'
    install: "npx -y lovstudio@latest skills add interview-media-creator -y"
  - name: "lov-wdb-cli（可选：从私聊与群聊读出逐人要求和系列期数；不装时由作者直接给）"
    check: 'test -f "$HOME/.agents/skills/lov-wdb-cli/SKILL.md" || test -f "$HOME/.claude/skills/lov-wdb-cli/SKILL.md"'
    install: "npx -y lovstudio@latest skills add wdb-cli -y"
  - name: "lov-channels-cover（可选：封面整墙预览）"
    check: 'test -f "$HOME/.agents/skills/lov-channels-cover/SKILL.md" || test -f "$HOME/.claude/skills/lov-channels-cover/SKILL.md"'
    install: "npx -y lovstudio@latest skills add channels-cover -y"
  - name: "lov-media-publisher（可选：发视频号 / B 站；只剪辑不需要）"
    check: 'test -f "$HOME/.agents/skills/lov-media-publisher/SKILL.md" || test -f "$HOME/.claude/skills/lov-media-publisher/SKILL.md"'
    install: "npx -y lovstudio@latest skills add media-publisher -y"
  - name: "lov-logo-sting（默认片尾：所有视频 Skill 共用的作者品牌片尾 media end，读共享 Profile preferences.video_outro；作者明确不要片尾时才省略）"
    check: 'test -f "$HOME/.agents/skills/lov-logo-sting/SKILL.md" || test -f "$HOME/.claude/skills/lov-logo-sting/SKILL.md"'
    install: "npx -y lovstudio@latest skills add logo-sting -y"
metadata:
  author: lovstudio
  version: "0.5.0"
  card_standard: lovstudio/skill-card/v1
  content_class: microcopy
  suite: lov-film
  tags:
    - video
    - group-interview
    - wechat-channels
    - remotion
    - film-style
---

# 群访短片 · Group Interview Short

把一场多人实录（通常是手机竖拍、轮流传麦的饭局或沙龙）按人组织：一条串起全员的竖版主片，每位嘉宾可再各出一条单人短片。每个人提过的不露出、删词要求写成构建时报错的门禁。交付审阅版、字幕、招牌封面、耳听清单、嘉宾确认清单与交付报告，批准后交给发布环节。

本 Skill 是 `lov-film` 片型套件成员：这一类片子怎么剪才对归这里，共享的混音、母带、媒体质检与交付契约归 `lov-video-studio`，发布归 `lov-media-publisher`。

分流键是**按人组织**：每个人都要出现，或每人一条。

文档里的“首个案例”指这个 Skill 提炼自的那一场多人饭局。

## Triggers

### Activate when

- 「剪辑成短视频，一些注意参考 某嘉宾、某嘉宾、某群 的聊天记录」，素材是一场多人饭局的实录。
- 「剪的不错，但是有些人是不是漏了，长度我不做限制，只要传播效果好就好」。
- 「可以额外出每个人单视频的」「给这桌每位嘉宾各剪一条单人短片，让大家愿意自己转发」。
- 「这场沙龙十个人轮流拿麦，帮我串成一条竖版，每个人都要出现」。
- 「有嘉宾提过不想露出或要删词，按这些要求把饭局视频剪出来」。
- Cut this group dinner recording into one vertical film that features every guest, plus a short for each of them.
- Everyone at the salon took the mic in turn; make a WeChat Channels film with all of them and respect who asked not to appear.

请求里没有片型词时看文件和请求：多条竖拍长录像、现场合影、作者点名两位及以上嘉宾或群聊；再看录像：三位及以上出镜人轮流发言；或作者提到「有些人是不是漏了」「每个人单独一条」。命中就走这里。两种读法都说得通时只问一句：「要串起所有人，还是挑最有传播价值的几段？」

### Do not activate when

- 主体只有一位被访者（多家媒体围访一个人也算）：竖版 4 分钟内交给 `lov-interview-media-creator`；横版或长片交给 `lov-video-studio` narrative-vlog「访谈长片」。
- 按话题或传播价值切独立片段，不要求人人有份：逐条精包装交给 `lov-video-studio` independent-clips；要剪映草稿、选题卡或无人值守批量出片交给 `lov-roundtable-clip`。
- 一个人主讲的课程或分享：`lov-video-studio` independent-clips。
- 旅行、路上几顿饭的 vlog：`lov-video-studio` narrative-vlog。
- 活动前的策划、流程和主持问题：`lov-event-curator`。
- 从饭局视频里挑照片发朋友圈：`lov-video-moments`。
- 先写稿再录的口播：`lov-koubo-media-creator`。
- 成片已批准，只要发布：`lov-media-publisher`。
- 只查聊天记录：`lov-wdb-cli`。
- 招聘群面设计：`interview-designer`。

## User Profile (cross-session)

每次运行读取 `skill.yaml` 声明的 `user-profile/v1`：用户语言与时区、品牌名与官方 Logo、工作区，以及 `skills.lov-group-interview-media-creator.records`（栏目名 `column_name`、美颜 `beauty`、字体 `fonts`、默认平台 `default_platforms`、字幕语言 `subtitles`）。解析顺序：当前请求 → 项目上下文 → 本 Skill 记录 → 共享偏好 → 用户/品牌 Profile → 默认值。`lov-video-studio` 记录里的 `records.people_privacy_scope` 同样适用。

作者直接说出的长期偏好立即写回，并报告保存路径：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" record --skill-id lov-group-interview-media-creator --path records.column_name --value '"栏目名"' --confirm
```

推断的值只留在本次。嘉宾名单、逐人约束和项目配置不写进 Profile，只留在项目目录。完整契约见 [references/user-profile.md](references/user-profile.md)。

## Skill Group Composition

运行前读 [references/skill-composition.md](references/skill-composition.md)：哪些步骤原地调用 `lov-video-studio` 和 `lov-interview-media-creator` 的脚本，哪些上下文来自 `lov-wdb-cli`，发布交给谁。

## 以采访短片为底

本片型是 `lov-interview-media-creator` 的多人版：采访短片「对」的标准在这里默认都要有，多人只改组织方式（按人、全员覆盖、逐人约束），不减包装。
逐项对照见 [references/style-grammar.md](references/style-grammar.md)「0. 以采访短片为底」：原话冷开场、片名卡、他人提问用提问卡、答句大字加重点词、
中英双语字幕、人名条加地点条、讲解图形 4–6 处、概念参考卡、产品镜头、生活照相册、跳切推近、自然美颜、按内容生成的配乐与音效、
合影快门加品牌片尾（lov-logo-sting 的共享 media end，见 `preferences.video_outro`）、封面 A/B 加 4:3 分享卡、导演阐述与事实出处。某项这期用不上（没有生活照、没有产品画面），
在发片消息和报告里写明缺什么、向谁要，不默默省掉。

每次运行同时读 `skills.lov-interview-media-creator.records`：作者在采访短片里说过的长期偏好（`subtitles` 双语、`question_card` 样式、
based on /lov-interview-media-creator，该有的细节应该都要有，类似组合」「需要音乐与音效」。

## Hard gates

0. **作者点名的聊天记录先读再开剪。** 作者常常不写约束，约束都在聊天记录里。读出每个人的要求，写成约束表（原话、来源、落实办法）。
1. **逐人要求进机器门禁。** 写成 `privacy.json`、`photo-privacy.json`、`banned_terms`，构建时相交即报错，不靠人记。受保护者的名字和要避开的机构名都写进 `banned_terms`，字幕、人名条、字卡、封面里出现就停。配置写错会报错，不会静默放行。见 [references/privacy-gates.md](references/privacy-gates.md)。
2. **要求不露出的人要先指认。** 这个人可能没拿麦，也可能拿过，agent 都认不出是谁。把照片表或联系表发给作者，请作者指出，参考帧写进约束表。作者没回时第一版审阅版照发（只给作者），发片消息点明还没指认并带时间点，隐私状态写未完成；没指认之前不进终版。
3. **要求不露出的人，连手和袖口都不出现。** 隐私框包括手、手臂和衣物。身份不明且可能是这个人的画外声也不用。要求不提某个机构时，能让人猜到的描述也算，屏幕文字也要查。作者说“打码”时不删句，走音画打码：对白里的词换哔声（EDL `bleep`），字幕写成 `■■`，同一处写 `scope: audio` 的禁用区间锁住，见 [references/privacy-gates.md](references/privacy-gates.md)。
4. **全员覆盖有账。** 写 `work/project/roster.json`，每人入片与否、没进的原因都在里面，`check_timeline.py` 对账，`report_tables.py --roster` 出全员表和位置。主持人和作者写 `no_tag`。删句不删人。每位嘉宾至少一段完整、体面、能单独成立的片段。
5. **每个切点都核过。** 有声切点做短窗转写并查 3.4 kHz 以上（`band_report.py cut`）；句尾先假设是尾字声母。定不出干净切点就放弃这句。见 [references/cuts-and-subtitles.md](references/cuts-and-subtitles.md)。
6. **字幕只写磁带上说出的话。** 姓名和身份来自作者确认的人名表，不来自转写。贬义、疾病、不雅的转写词默认按听错处理，不确定就不上屏，并在发片消息里点出。
7. **屏幕文字按采访短片的语法，不贴说话人标签。** 答句大字加重点词、他人提问用提问卡（卡片本身区分说话人，不写「提问」）、人名条、地点条、讲解图形、概念参考卡（画中画，压在说话人胸口到字幕之间，不换掉整屏），见「以采访短片为底」。不写「接话 · 某人」这类标签，主持人和作者不加身份条，声学判断不能决定把谁的名字印进片子。对照表以外的新类型屏幕元素先做一处给作者看。见 [references/style-grammar.md](references/style-grammar.md)。
8. **字卡跟话走。** `card_gate.py` 过 `card_timing.py` 门禁；字卡写前提和反转，作者给了句子就用原句。
9. **声音过门禁。** `validate_cues` 0 ERROR、`smr_check` 全过、母带 −16 LUFS-I / ≤ −3 dBTP，配乐和音效按手机外放核一遍（`band_report.py phone`）。见 [references/sound.md](references/sound.md)。
10. **栏目名是封面主视觉，大字只用现场原话或朴素事实。** `copy_check.py` 拒反转句和禁用词，封面、短标题、描述都过。封面帧过隐私门禁。没有得到明确回答不算通过。
11. **编码文件过扫描，并且看过。** 检测器只挑帧。`render_film.py --mode final` 自动跑 `privacy_scan.py` 和 `text_scan.py`，agent 自己逐页看 5 fps 联系表和边缘条带表，读画面自带的字，可疑段看 1080p 原图。门禁结果不能代替这一条。报告写明谁看的。
12. **先交后查。** 540p 能看就发，说明还在查什么；复核结果作为下一版补丁；第一版之后发片前最多一轮复核。1080p 等作者确认手机版再渲。作者一催就停止扩大范围。见 [references/acceptance.md](references/acceptance.md)。
13. **AI 复核只查事实和技术。** 节奏、标签、传播、文案味道交给作者看片判断，报告写清这些没验，也写清“没有人耳”。
14. **主片和单人片分开记。** 只发什么、不发什么当场说清；状态分开写；发布确认一次问全。见 [references/publish-handoff.md](references/publish-handoff.md)。
15. **付费先报价。** AI 配乐约 $0.08 一首，3 首候选约 $0.24，作者同意再跑，每次调用记进 `ledger/costs.jsonl`。多人饭局录音上传第三方前先问作者，默认本地转写。概念参考卡找图不用先问（作者 2026-11-15 的长期授权）：只从开放许可来源（Wikimedia Commons 等，公有领域或 CC）直接下图片，放 `work/refs/`，来源、作者、许可写进 `work/facts.md`，发片消息里列出用了哪几张；商标、书封、新闻图这类没有开放许可的不用。
16. **第一版就带配乐和音效。** 配乐报价在开工确认里一起问；作者没答，第一版渲染前再问一次。无配乐版只在作者明确要求先看结构时出，不能当第一版交付。观测：首个群访第一版无配乐，作者回「需要音乐与音效」。

## Workflow (MANDATORY)

命令和产物表见 [references/pipeline.md](references/pipeline.md)，它和这里用同一套步骤编号；配置和 EDL 字段见 [references/project-schema.md](references/project-schema.md)；踩过的坑见 [references/pitfalls.md](references/pitfalls.md)。

主片轨道是 Step 1–9，单人片轨道是 Step 10，两条轨道共用一份选角和一份约束。先把主片第一版发出去，再开始单人片。作者只要单人片时，Step 1–4 照做，Step 5 只写全员表和选角，做 Step 7 第一段（选曲、报价、登记，单人片没有无配乐模式），再到 Step 10。

### Step 0: 解析运行环境

- `SKILL_DIR` 是本 Skill 目录。`$PY` 是持久虚拟环境的 Python，所有脚本都用它跑；`export PYTHONDONTWRITEBYTECODE=1`。`MEDIA_CREATOR_DIR`、`INTERVIEW_MEDIA_CREATOR_DIR` 缺省在 `~/.agents/skills/` 下。
- 确认 `$PY -c "import numpy, cv2, PIL, opencc, pypinyin, mlx_whisper"`、`ffmpeg`、`ffprobe`、`swiftc`、`node`。依赖缺失时报出路径，停在产出半成品之前。
- Whisper 模型先看 `~/.cache/huggingface/hub/models--mlx-community--whisper-large-v3-*`，缺了先报体积与网络再下载。已有本地模型目录就写进 `project.json` 的 `asr.models`。
- 看磁盘。一场观测：`work/` 占 9.8 GB（中间片 1.8 GB，`public` 1.6 GB），渲染时临时目录还要约一个 `public` 的大小。低于 15 GiB 先清理，`render_film.py` 也会拦。
- 素材原件只读；过程文件在 `work/`，交付在 `deliverables/`。

### Step 1: 开工确认

能自己查的先查。查不到的放在**一条消息**里问全，不要一条条问：

- 素材在哪；
- 聊天记录是哪个群、哪几个人、哪个 App；
- 谁要求不露出（请作者指认，见 Hard gate 2）；
- 栏目名、期数、官方 Logo（缺了渲不了片尾和封面）；
- 时长预期。作者说“短片”时问一句主片大概多长；说不限时，时长服从“每人一段完整内容”。

不用问单人片发不发：默认只发主片，并说清楚。

### Step 2: 建工程，约束先行

```bash
"$PY" "$SKILL_DIR/scripts/setup_project.py" --dir . --logo LOGO.svg --font-sans SANS.ttf --font-serif SERIF.ttf
```

然后，在转写之前做完这些，因为转写要用到真实专名：

- 读聊天记录（`lov-wdb-cli`，只读），写 `work/project/constraints.md`：每人的要求、原话、来源、落实办法。聊天正文、数据库路径、账号不进交付。
- 写 `work/project/roster.json`（模板 `assets/templates/roster.example.json`）：称呼、正式写法、身份、来源。系列期数从作者自己的公开记录查，写明依据。
- 改 `project.json`：`sources`、`brand`、`clips`、`asr.nouns`（真实人名和专名，包括要避开的机构名）、`privacy.banned_terms`（受保护者的名字、机构名，文本和拼音）。

### Step 3: 素材入口

```bash
"$PY" "$SKILL_DIR/scripts/prepare_sources.py"
"$PY" "$SKILL_DIR/scripts/prepare_photos.py"
```

- `prepare_sources.py` 探测每段录像，抽 48 kHz 和 16 kHz 单声道，标出全程数字静音的素材（只能做 B-roll），最后打印转写命令。
- 不是竖拍或不是 1920×1080 的素材它会停下。处置：4K 竖拍可以 `--allow-unsupported`，按形状缩放，渲一段看过再继续；1080×1920 没有旋转标记的，问作者方向；横拍这一版不支持，告诉作者，作者同意后走 `lov-video-studio` independent-clips，并说明它没有全员覆盖和逐人门禁。SDR、PQ 只提示，流程只在手机竖拍 HEVC HLG 上跑过。
- 看 `prepare_photos.py` 出的带格子照片表，请作者指认受保护者，把框写进 `photo-privacy.json`。框手和袖子，不只框脸。

### Step 4: 转写普查，写禁用区间

照 `prepare_sources.py` 打印的两条转写命令跑，每段有声素材一次 `v3` 一次 `turbo`。它已经把模型解析成本地路径；自己传仓库名时，走 SOCKS 代理的机器会报 ImportError，`HF_HUB_OFFLINE=1` 也挡不住。

```bash
"$PY" "$SKILL_DIR/scripts/prep_transcripts.py"
"$PY" "$SKILL_DIR/scripts/frames.py" sheets
```

读完整份逐字稿和联系表，按素材分块普查，结果写 `work/project/survey/`（格式见 `build_catalog.py --help`）。把禁用词候选和普查里的隐私条目**逐条写成 `privacy.json` 的 `zones`**；看过确认是误报的写进 `reviewed`。写完再汇总：

```bash
"$PY" "$SKILL_DIR/scripts/build_catalog.py"
```

有候选既没进 `zones` 也没进 `reviewed` 时它会停。这一步不能跳：空的 `zones` 会让后面所有构建门禁通过。同时扫逐字稿里的人名，列出“说到谁切谁”的插入点。

### Step 5: 全员表与主片结构

- 更新 `roster.json`：每人入片与否和原因。全员表进第一版说明。
- 每人出候选表，写 `work/project/casting/<人>.json`（字段见 [references/style-grammar.md](references/style-grammar.md)「选人」）。入出点电平用 `band_report.py cut` 看，这时还没有处理后的人声轨，它读原始轨，定下来的切点构建后再核一次。
- 主片第一版值得多提案：3 份独立提案，钩子、约束、可剪性 3 个视角打分，取骨架再嫁接。这一步只做这一次。结构规则见 style-grammar。
- 写 `work/project/edl-main.json`（模板 `assets/templates/edl.example.json`）。决定写进字段，不要只写在说明里。

### Step 6: 构建，核切点字幕

```bash
"$PY" "$SKILL_DIR/scripts/build_cut.py" work/project/edl-main.json --name main --strict-asr
"$PY" "$SKILL_DIR/scripts/check_timeline.py" main --before-mix
"$PY" "$SKILL_DIR/scripts/cue_timing.py" main
```

- 缺的中间片窗口 `build_cut.py` 自己补渲。想提前批量渲，写 `proxy-windows.json` 再跑 `render_windows.py`，这一步可跳过。
- 按 [references/cuts-and-subtitles.md](references/cuts-and-subtitles.md) 核切点，存疑词走固定顺序，定不了的进耳听清单。工具：`asr_window.py`、`band_report.py cut`、`frames.py at`。

### Step 7: 配乐、字卡、复查

配乐有两个来源，先定用哪个：作者给曲子；`gen_bgm.py` 生成 3 个候选（先报价，作者同意再跑）。第一版必须带配乐和音效（Hard gate 16）；无配乐审阅版（Step 8 的 `--dialogue-only`）只在作者明确要先看结构时出。

字卡、提问卡、讲解图形、参考卡、片名卡拼图、片尾 Logo 收尾都配音效：片名卡快门与照片落下，字卡弹入，讲解图形落定，片尾用 lov-logo-sting 的 `sting.wav`（`sting` 卡的 `sfx`）。配乐在 `sting` 卡起点前收住。片尾是所有视频 Skill 共用的作者品牌片尾（作者 2026-11-17 定为统一模板），由 `python3 "$HOME/.agents/skills/lov-logo-sting/scripts/media_end.py" make --out work/sting --fps <本片 fps>` 按共享 Profile `preferences.video_outro` 生成，音效增益与真峰上限取 `outro.json`（默认 0.40、≤ −3 dBTP）；只有作者明确说本片不要片尾时才省略。

- 候选用 `bgm_check.py candidates` 判人声，`band_report.py share` 选人声频段占比最低的，`beat_grid.py` 实测节拍，`band_report.py bars` 推断小节结构，登记进 `music.tracks`。小节结构是推断，标注出来，发片时请作者听一遍。
- 音效 `prep_sfx.py`，只用 CC0 或已确认授权的素材。字卡触发点写进 EDL 的 `trigger`。
- 主片写 `work/project/music-plan.main.json`（模板 `music-plan.main.example.json`）。一首曲子撑全片时写明理由，`validate_cues` 的 WARNING 要有书面理由。

```bash
"$PY" "$SKILL_DIR/scripts/main_music.py"
"$PY" "$SKILL_DIR/scripts/check_timeline.py" main
"$PY" "$SKILL_DIR/scripts/card_gate.py" main
"$PY" "$SKILL_DIR/scripts/sfx_audibility.py" main
"$PY" "$SKILL_DIR/scripts/qc_dialogue.py" main
```

`qc_dialogue.py` 回转写对白轨，算逐段字错率，扫禁用词。禁用词命中必须是 0。

### Step 8: 审阅版和封面选项，马上发

```bash
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode review main
"$PY" "$SKILL_DIR/scripts/make_sign_covers.py"
```

渲完就发，不等复核。发片消息写这些，不写别的长清单：这版改了什么；全员表；第一版附人名表（正式写法与来源），请作者扫一眼；还在查什么；不确定的贬义、疾病、不雅词单独点出；最重要的两三个问题（带时间点）；自己判断不了的东西（音效、语气，指出具体时间段）。

手机版不超过 28 MB（超了用 `package_deliverables.py` 压），每次最多发 4 个文件，读回送达结果。

封面选项写在 `covers.sign`：要有一版栏目招牌，一版“原话 + 表情特写”。文案先过 `copy_check.py`。

### Step 9: 作者看片循环

- 作者给了写法就照写。一处反馈出现后，全批同类一起查；首帧问题要把所有首帧拼表看。
- 每次修改列出受影响的全部视频，主片和单人片一起改。
- 可复用的反馈先判断归哪一层：本片的只改本片，片型规则改这个 Skill，字卡、封面这类共享规则改 `lov-video-studio`。
- 手机版阶段直接重渲 540p。已有 1080p 终版、改动集中在几秒内、时长和音频都不变时才用局部重渲，见 Step 11。局部重渲不升版本。
- 升版本时 `project.json` 的 `version`、EDL 的 `version` 和 `preview_audio` 一起改，两边不一致 `check_timeline.py` 会报错；把 `windows-<旧 tag>.lock.json` 复制成新 tag，否则窗口可能重选，刀口跟着变。
- 问“这版可以出终版吗”时，把字幕一起问掉：附上当前 SRT 的 SHA-256（`shasum -a 256 work/project/subs-<版本>-main.srt`），写明“可以”算字幕批准。`subtitle_status=approved` 只来自这个确认，否则交付和发布都停在字幕。确认后写进 `work/project/approvals.json` 的 `subtitles.<时间线名>`（`status: approved` 加 SHA-256），打包清单只在 SHA-256 一致时写“已批准”。
- 节奏目标：观测每条反馈 11–54 分钟回一版。

### Step 10: 单人片轨道

主片第一版发出去之后开始，或者作者只要单人片时从这里开始。

1. 写 `work/project/clips/<KEY>.design.json`（模板 `design.example.json`），结构见 style-grammar「单人片结构」。同一段话沿用主片已核验的切点。
2. 构建：`"$PY" "$SKILL_DIR/scripts/build_clips.py" guest_a guest_b --strict-asr`。它自动两遍构建、对齐配乐小节、混音、跑 `validate_cues` 和 `smr_check`。
3. 每条都跑一遍和主片相同的检查：`check_timeline.py`、`cue_timing.py`、`card_gate.py`、`qc_dialogue.py`。有删词要求时尤其不能跳。
4. 核切点字幕，把所有首帧拼表看。
5. `"$PY" "$SKILL_DIR/scripts/render_film.py" --mode review guest_a guest_b`，一次发 4 条以内。
6. `"$PY" "$SKILL_DIR/scripts/make_covers.py" guest_a guest_b`。

单人片默认不出终版。要发时才走 Step 11，并把封面换成招牌样式（`clips.<KEY>.cover`）。

### Step 11: 终版

作者确认手机版之后才做：

```bash
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode final main
"$PY" "$MEDIA_CREATOR_DIR/scripts/audio_qc.py" --input work/renders/final-<版本>-main-1080p.mp4 --output work/qc/audio-qc-main.json --pretty --peak-ceiling -3 --strict
```

`render_film.py --mode final` 静音渲画面，复制视频流封装已核验的混音（画面只编码一次，这是实际发布验收过的路径；AAC 有 `aac_at` 就用它，ffmpeg 自带的 `aac` 在 256k 把一份 −3.25 dBTP 的母带编到 −0.86），补 bt709 标记，量成片真峰（超过 −3 dBTP 打印峰值和秒数，成片留在 `-unverified`，审阅版同样），全片解码，再跑单帧坏帧扫描、`privacy_scan.py`（逐帧二维码、边缘颜色、5 fps 联系表、边缘条带表）和 `text_scan.py`（画面自带的字）。解码失败、没扫全、文字命中禁用词时，成片留在 `<stem>-unverified.mp4`，不进打包。

扫描只挑帧，边缘颜色命中不算失败，所以没有 `-unverified` 不等于干净。然后看：联系表全片，边缘条带表全片，三联图逐张，`text-main/text.json` 里画面自带的字，可疑段看 1080p 原图。能解码的二维码会让打包停下：剪掉，或者看过后把值写进 `delivery.accept_qr`。一个时间只跑一个重渲染。

小改动局部重渲（时长和音频都不变才行）：

```bash
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode patch main K1 K2
"$PY" "$SKILL_DIR/scripts/splice_patch.py" work/renders/final-<版本>-main-1080p.mp4 work/renders/patch-<版本>-main-K1-K2.mp4 K1 K2
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode rescan main
```

拼接校验通过后新片占用正式文件名，旧片改名 `-pre-splice-<n>`。拼完一定要 `--mode rescan`，它重跑全部扫描，再看一遍这一段。没重扫打包会停。

### Step 12: 报告与发布交接

```bash
"$PY" "$SKILL_DIR/scripts/report_tables.py" main guest_a --roster
"$PY" "$SKILL_DIR/scripts/package_deliverables.py"
```

报告用 `assets/templates/report.template.md`：状态字段按 `lov-video-studio` 的 `references/delivery-contract.md`，主片和单人片分开；区分已验、未验、已知瑕疵；AI 生成内容与费用列清单；耳听清单和嘉宾确认表单独一节。字幕在作者确认前保持 `awaiting-review`。

短标题、描述等读者可见文案过 `copy_check.py`，再按 `lov-branding-consistency` 审一遍。发布按 [references/publish-handoff.md](references/publish-handoff.md)，一次问全。

### 接手别的 Skill 已交过的一版

作者看了别的流程剪的片子说“剪的不错，但有些人漏了”时，是补人，不是重做。

- Step 1–4 照做。Step 4 的普查、禁用区间和 `build_catalog.py` 对账不能省，要覆盖旧选段：它们是在不知道逐人要求时选的。
- 旧选段从旧工程取：independent-clips 计划的 `clips[].ranges`，roundtable 的 `topics.json` 和 `analysis.json`，其他 Skill 的 EDL，都是原片秒。只有成片时先问作者要工程。旧工程占了 `work/remotion` 时另开目录。
- Step 5 跳过 3 份提案：把作者认可的选段按源秒写进 `edl-main.json` 作骨架，只为漏掉的人找候选。之后照常。

## Dependencies

- Python 3.9+（一个持久虚拟环境）：numpy、opencv-python、pillow、opencc、pypinyin、mlx-whisper。两个 Whisper 模型共约 4.7 GB。
- FFmpeg / FFprobe；macOS `swiftc`（编译 `assets/tools`，首次使用时缓存到 `paths.bin`）；Node 20+ 与 Remotion 4（`assets/starter`）。
- 字体和 Logo 由 `setup_project.py` 从作者给的文件拷入，Skill 不捆绑。音效和配乐也不捆绑。
- `lov-video-studio`、`lov-interview-media-creator`（必需，见 frontmatter；装在别处时设环境变量）。
- 默认片尾依赖 `lov-logo-sting`（共享 media end）；可选 `lov-wdb-cli`、`lov-channels-cover`、`lov-media-publisher`；可选 `OPENROUTER_API_KEY`，只从环境变量读。

## 通用反馈闭环

用户在 Skill 驱动任务中提出修改意见时，继续当前产物前必须执行：

1. 先判断意见是 `task-specific`（仅本次）还是 `reusable`（可跨任务复用）。
2. `task-specific` 只修改当前任务，不改 Skill。
3. `reusable` 先确定作用域：领域规则先更新对应 canonical Skill；适用于所有 Skill 的规则先更新共享规范。
4. 完成规则更新、版本、lint 与分发核验后，再把修改应用到当前任务。
5. `reusable` 修改会使此前的“确认”“继续”“发吧”失效；完成当前产物修改和回读后必须停下，等待用户下一步指示，不自动进入发布、提交或其他外部写入。
