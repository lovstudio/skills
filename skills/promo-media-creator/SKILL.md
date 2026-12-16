---
name: lov-promo-media-creator
description: >
  产品宣传片：给产品官网、文档与定稿口播脚本，用产品自己的配色和真实素材做运镜镜头，结果位诚实留空，配音效并经独立终检。
  Use for 产品宣传片、商单视频、product promo video.
license: MIT
compatibility: >
  Portable Agent Skills format. Builds on a lov-koubo-media-creator episode (its Remotion starter, timeline, finish.py and
  persistent venv); Node 20+ with Remotion 4; Python 3.9+ with numpy and pillow; FFmpeg/FFprobe; ego-browser for reading the
  product site and capturing pages; network access to freesound.org for CC0 sound effects (downloads only after user approval).
depends_on:
  - lov-branding-consistency
  - lov-koubo-media-creator
dependencies:
  - name: "lov-koubo-media-creator（竖版口播的脚本门禁、提词器、TTS 占位、对齐、build/mix/finish 与持久 venv）"
    check: 'test -f "$HOME/.agents/skills/lov-koubo-media-creator/scripts/finish.py"'
    install: "npx -y lovstudio@latest skills add koubo-media-creator -y"
  - name: "lov-logo-sting（共享品牌片尾与 media_end.py mix 母带工具）"
    check: 'test -f "$HOME/.agents/skills/lov-logo-sting/scripts/media_end.py"'
    install: "npx -y lovstudio@latest skills add logo-sting -y"
metadata:
  author: lovstudio
  version: "0.1.1"
  card_standard: lovstudio/skill-card/v1
  content_class: microcopy
  suite: lov-film
  tags:
    - video
    - product-promo
    - remotion
    - sponsored-content
---

# 产品宣传片 · Product Promo

给一个产品（官网、公开文档、作者自己登录的控制台）和一份已定稿的口播脚本，交付一支「视觉从产品自己长出来」的竖版宣传片：
配色、圆角、字重取自产品官网；上屏是产品方的真实素材加 2.5D 运镜和镜头配方动效；凡是没实测的结果一律留空标「待实测」；
按动作钉帧的 CC0 音效；带配乐与无配乐两版；交付前由独立审查 Agent 终检，复核通过才放行。

口播本身（脚本门禁、提词器、配音或录像对齐、字幕、出镜、片尾、母带与质检）沿用 `lov-koubo-media-creator` 的集目录与脚本；
本 Skill 只替换上屏素材区的镜头语言、全片配色与封面，并加上音效、两版封装和终检回路。

## Triggers

### Activate when

- 「给这个产品做一支宣传片 / 商单视频，画面要用它自己的界面和品牌色」。
- 「这条口播商单的上屏素材太硬，按产品宣传片的方式重做一版」。
- 「把官网和文档里的产品素材做成有运镜的镜头，配好音效，出带配乐和无配乐两版」。
- Make a product promo video from this product's site, docs and my script.
- Re-cut this sponsored talking-head short in the product's own visual language.

### Do not activate when

- 没有具体产品、只是 AI 工具类泛口播 → `lov-koubo-media-creator`。
- 采访剪辑 → `lov-interview-media-creator`；无实拍的编年、地图动画 → `lov-motion-media-creator`；录屏长教程 → `lov-media-creator`。
- 只给已有成片配音效或换配乐：直接做声音设计，不走整片流程。
- 冒充产品方发布、伪造客户数据、伪造实测结果或成绩：拒绝这部分。

## User Profile (cross-session)

每次运行读取 `skill.yaml` 声明的 `user-profile/v1`：作者名、浅色与深色 Logo、头像与形象照、共享片尾设置
（`preferences.video_outro`）、命名规则、输出目录，以及 `skills.lov-promo-media-creator.records`（默认画幅、音效总线增益、
终检是否必做等）。作者直接说出的长期偏好用 `scripts/profile_store.py record --confirm` 写回并报告路径；推断值只用于本次。
作者品牌只从 Profile 读，产品品牌只从产品官网读，二者都不写进 Skill 源码。完整契约见 [references/user-profile.md](references/user-profile.md)。

## Skill Group Composition

动手前读 [references/skill-composition.md](references/skill-composition.md)：口播技能是上游与运行底座（集目录、时间线、finish），
共享片尾技能提供片尾与母带工具，品牌门禁审受众可见文案；发布交给 `lov-media-publisher`，且只在产品方审核通过后进行。

## Hard gates

1. **结果诚实。** 实测才知道的东西（耗时、数值、勾选、状态、读数、生成样例、诊断原因、排名）只给版式：虚线空圈 `Slot`、
   「待实测」`Pending`、等长占位；不画数值、不画暗示比例的长短、不提前显示「运行中 / 已完成 / ✓」。待确认事实（日期、正式产品名、
   可公开的资料）在画面上标「待确认」。细则见 [references/honesty-gate.md](references/honesty-gate.md)。
2. **视觉来自产品。** 字幕、标题、标签、按钮、封面只用从产品官网提取的 tokens（[references/tokens.md](references/tokens.md)）；
   警示色只用于故障与提醒。偏离要写进 spec 的「刻意偏离」。
3. **真实素材、先报批、先脱敏。** 上屏的产品画面只来自产品方公开素材、公开文档截图或作者本人的实录；下载前逐项报文件名、来源、
   体积，用户批准后再下载；控制台由用户本人登录，Agent 不代填凭据。截图在入片前脱敏（账号名、手机号、余额、价格、内部链接），
   改动写进 `SOURCES.json`。项目内部资料上屏前标「需产品方确认可公开」。
4. **可读。** 1080 宽画面里待实测与来源标签 ≥ 28px，截图原字太小就加重排关键字标注；来源标签不进字幕带；左上章节门牌与右上水印不被压。
5. **声音可追溯。** 只用 CC0 / CC BY（附署名）音效；中央音效表按镜头相对钉帧；处理记录写进 manifest 与 credits；
   两版成片用原混音流复制封装，音画与两版之间无偏移。
6. **独立终检放行。** 自检之外，交付前必须由一个干净上下文的审查 Agent 按 [references/review.md](references/review.md) 逐项检查并附帧号；
   首轮问题修完由同一审查 Agent 复核，通过才算放行。本 Skill 明确允许这一个只读审查子 Agent。放行只代表可作内部样片；
   对外发布另走产品方审核与 `lov-branding-consistency`。
7. **状态分明。** `animatic`（占位配音与出镜）只用于预审；对外文案、标题、口播未经产品方确认只能标草稿。

## Workflow (MANDATORY)

命令与产物见 [references/pipeline.md](references/pipeline.md)。

### Step 0: 解析环境

- `SKILL_DIR` = 本 Skill 目录；确认 `scripts/*.py`、`assets/starter/src/sc/*.tsx`、`assets/templates/promo.example.json` 都在。
- 解析依赖：口播技能（`finish.py`、持久 venv）与共享片尾（`media_end.py`）缺失时按 frontmatter 的 install 命令提示，停在这里。
- 集目录 `EPISODE/` 必须已是口播技能的集（`work/script.json`、`work/remotion`）；还没有就先按口播技能建集、写脚本、过门禁。

### Step 1: 产品检查与 tokens

- 用 `ego-browser` 读产品官网的 CSS 变量与关键元素计算样式，按 [references/tokens.md](references/tokens.md) 写成 `theme`。
- 列出可用素材：首页与产品页的视频、示意图、产品动画，文档里的控制台截图；需要登录的控制台交给用户登录。
- 写 `work/promo-spec.md`：产品简报、需求到执行决策表、tokens、数据口径（什么必须脱敏、什么待确认）。

### Step 2: 素材报批、下载与脱敏

- 一次性向用户列出要下载的文件（文件名、来源、体积）与音效候选，获批后下载到 `work/remotion/public/promo/`。
- 截图走 `scripts/redact.py`（`blur` / `erase` / `decolor` / `crop` / `grid`），记录到 `promo/SOURCES.json`。

### Step 3: 功能到镜头映射与分镜

- 每句台词对应一个镜头类型与参数，写进 `work/promo.json`（格式与镜头库见 [references/scene-catalog.md](references/scene-catalog.md)，
  模板 `assets/templates/promo.example.json`）。同一手法全片只当一次主角（章节结构除外），全画面级冲击 ≤ 3 处。
- 结果位按硬门禁 1 设计；章节句用章节标题，判断句可加 `callouts`。

### Step 4: 安装外壳并生成时间线

```bash
python3 "$SKILL_DIR/scripts/setup_promo.py" EPISODE
python3 "$SKILL_DIR/scripts/make_timeline.py" EPISODE
```

- `unmapped` 非空表示有 split/broll 句还在用口播静图，补进 `promo.json` 或确认保留。

### Step 5: 自检

- `npx remotion still` 抽每个镜头的入场、峰值、落定三帧，看构图、小字、门牌与水印、截图留白、字幕带。
- 坐标类参数（冲入落点、光标、框、标注锚点）一律在静帧上实测后再定，不凭估算。

### Step 6: 声音与混音

- 按 [references/sound.md](references/sound.md) 搜索并在获批后下载 CC0 音效（`scripts/sfx_source.py`），写中央音效表。
- 口播技能 `mix.py` 出带配乐母带后：`python3 "$SKILL_DIR/scripts/promo_audio.py" EPISODE`。

### Step 7: 渲染、封装与质检

- 口播技能 `finish.py EPISODE --name … --version v0.x`（用它的持久 venv）渲染成片、封面并质检；
  `python3 "$SKILL_DIR/scripts/package.py" EPISODE --name … --version v0.x --preview` 封装两版并复核响度与帧数。
- 逐页看 `qc/sheet-*.jpg`；封面 `cover.json` 设 `"style": "sc"` 与同一 `theme`。

### Step 8: 独立终检与交付

- `python3 "$SKILL_DIR/scripts/review_brief.py" EPISODE --name … --version v0.x` 生成终检输入，交给干净上下文的审查 Agent
  （只读、只给帧号证据、不给制作理由）；修完由同一 Agent 复核；记录写进 `work/promo-review-<版本>.md`。
- 交付说明列：状态、两版成片与封面、素材来源与脱敏、音效来源与处理、质检、终检结论、未验证项（试听、实录替换、待确认事实）。

踩过的坑见 [references/pitfalls.md](references/pitfalls.md)。

## Dependencies

- `lov-koubo-media-creator`（集目录、Remotion 起步件、`finish.py`、持久 venv）与 `lov-logo-sting`（`media_end.py`）。
- Node 20+、Remotion 4；Python 3.9+（numpy、pillow）；FFmpeg/FFprobe；`ego-browser`。
- 网络：产品官网与文档（只读）、freesound.org（检索；下载需用户批准）。

## Runtime context (shared)

运行前读取本 Skill 包的 `skill.yaml`，由宿主提供 `skill-runtime/v1` 上下文。字段解析顺序为：当前请求、项目上下文、Skill 专属记录、个人 Preferences、品牌/用户 Profile、通用默认值。

- 只使用 Manifest 声明的字段；Profile 保存用户与品牌的共享资料，`skills.<skill_id>.records` 保存本 Skill 的持久化记录。
- 用户直接说出的长期偏好或品牌事实，通过 `scripts/profile_store.py` 原子写回 Profile，并在结果中报告保存路径。
- `required: true` 字段缺失时，按 Manifest 的问题配置向用户提出一个聚焦问题。
- 报错提供可复制的 `context_id`、字段路径与来源，诊断内容避开秘密、完整私人路径和原始配置。

## 通用反馈闭环

用户在 Skill 驱动任务中提出修改意见时，继续当前产物前必须执行：

1. 先判断意见是 `task-specific`（仅本次）还是 `reusable`（可跨任务复用）。
2. `task-specific` 只修改当前任务，不改 Skill。
3. `reusable` 先确定作用域：领域规则先更新对应 canonical Skill；适用于所有 Skill 的规则先更新共享规范。
4. 完成规则更新、版本、lint 与分发核验后，再把修改应用到当前任务。
5. `reusable` 修改会使此前的“确认”“继续”“发吧”失效；完成当前产物修改和回读后必须停下，等待用户下一步指示，不自动进入发布、提交或其他外部写入。
