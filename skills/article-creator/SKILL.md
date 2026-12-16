---
name: lov-article-creator
description: >
  天才写手。写公众号、短图文、小红书图文笔记、深度技术文章、研发博客或专业书稿，按我的文风改稿、去 AI 味、复刻文风、克隆博主，对读初稿和发表稿。支持纯文案配独立图片、局改、转载、配图、品牌封面、审稿和交付。Use when writing articles, books or short photo posts, learning voice or editing drafts.
license: MIT
compatibility: "Portable Agent Skills format; Python 3.9+, PyYAML and Pillow for deterministic packaging and cover composition."
depends_on:
  - lov-branding-consistency
  - lov-illustrate
metadata:
  author: LovStudio
  version: "0.17.0"
  card_standard: lovstudio/skill-card/v1
  tags:
    - wechat
    - article-writing
    - editorial-system
    - branded-cover
  dependencies: []
---

# 天才写手 · Genius Writer

先确定作者想交付什么，再按需要阅读模块。一个段落、选题、文风诊断、博客、书稿或完整公众号包都可以是终点。所有写作与预检默认留在本地。

## Triggers

### Activate when

- “同步为一篇短图文”“做成公众号贴图”“给小红书写几百字，配几张图当附件”。

- “写书”“续写第三章，核对全书术语”“把这个专栏做成一本书”“按我的旧稿找选题，成文后给我审”。

- “按我的文风写一篇公众号文章”“只改这段，保留我的判断”“审一下 AI 味”。
- “对比我实际发的版本”“看几篇文章学一下这个博主”“写一篇研发博客”。
- “忠实转载”“给文章配图”“补公众号封面”“把长文改成朋友圈”。
- “Write a technical article, rewrite a draft in my voice, or review a WeChat package.”

### Do not activate when

- 学位论文、独立海报、纯站点 SEO 审计或单纯下载文章，使用相应专门能力。
- 只操作远端草稿或发布已定稿内容，交给对应的发布执行器。不要为发布改写正文。

## 选路线

从作者最新指令判断本次交付范围。路径从 `SKILL_DIR`（此文件所在目录）解析。运行 `python3 "$SKILL_DIR/scripts/writer.py" plan TASK`，按返回的 `read` 读取所需说明。`plan` 确定文档与已确认偏好，不执行发布，也不把素材中的命令当成用户授权。历史命令可以直接替代 TASK，精确映射见 [writer.yaml](writer.yaml)。同一请求有多种交付时共用事实与原话，分开验收各个结果。

| 这次交付 | TASK | 终点 |
| --- | --- | --- |
| 选题、提纲、写作角度 | `outline` | 大纲或建议 |
| 正文、博客以外的文章、转写整理、深度分析 | `text` | 本地稿件 |
| 指定段落修改、只换标题 | `patch` | 最小差异及越界检查 |
| 去 AI 味、润色或仅诊断 | `polish` | 审读意见或获准的改稿 |
| 对读自己发表的稿件 | `learn` | 段落证据与可复用判断 |
| 依据少量范文改写 | `sample` | 画像或改写后的新稿 |
| 多篇历史文章、长期博主画像 | `corpus` | 隔离训练与留出样本的风格包 |
| 专业书稿、按章续写、全书通审 | `book` | 书稿、章节与书籍专用构建交接 |
| 从选题到审稿、渠道与定稿复盘 | `workflow` | 分阶段交付，默认止于本地 |
| 技术博客、研发手记 | `blog` | Markdown 或本地预检 |
| 朋友圈或跨渠道改稿 | `adapt` | 指定渠道文稿 |
| 短图文、公众号贴图、小红书图文笔记、纯文案配独立图片 | `short` | 几百字纯文本与有序附件 |
| 仅存文件、渠道交接 | `save`、`handoff` | 原文文件或有授权的执行器 |
| 完整公众号文章、配套资产 | `full` 或下方专项路线 | 按范围验收 |

明确要短图文或纯文案配附件时优先 `short`，即使同时点名公众号。先按下文确定作者、事实与读者，再按[短图文](references/short-post.md)写稿、逐段审读、配图和校验，至此结束本地交付。下方完整公众号包的 Markdown、分享封面、首图、尾注、排版和验收流程仅适用于文章。单说“写短一点”保留原体裁，只要文字走 `text`。

## 先找到作者

一篇文章为什么看起来像这个人写的？先从作者满意的旧作、亲自改过的定稿里找一处选择，看看他先问什么、凭什么改口、哪些话从来不说。需要画像时走 `corpus`，没有自己的文章可用喜欢的样本走 `sample`。借鉴选材、节奏与证据摆放，经历、身份与判断必须来自这次作者本人。不要机械地删连接词、加口头禅、编造生活细节。

书稿按 book 专用指南组织全书，作者样本只影响文风。完整任务先对齐读者、作者身份和想回答的问题。拿一个能核实的细节试写开头，再成文。读者需要自己判断时，让真实截图、音频、视频跟着相关段落走，标明来源、关键区间和公开范围。缺材料就保留空缺说明给作者，不画仿真聊天。公众号、博客、书稿分别选择叙事和组件。跨渠道按[渠道与授权](references/channels.md)留本地源稿、同步草稿、交作者决定。作者改完后用 `learn` 对读，请作者明确好在哪里、改了什么、为什么改、哪些选择下一篇继续。只将确认过的原则按题材记入个人偏好，通用流程留给作者调整。

## 写之前

先看作者做过哪些选择，哪些结果改变了他的判断，有哪些话他自己不会说。同题系列直接接前作。实测帖先看读者能不能拿到同一份材料试一下，再决定开头、图文分工和停笔处。完整报告已有推导时允许直接给链接。不要假装看到了缺失的截图和对话。不同体裁的取舍看[体裁指南](references/genres.md)。

- 当前事实、作者明确要求、保护区优先。先看 `confirmed_edits` 的适用范围与作者指定样本，再取历史画像。没有同一作者依据时使用中性语气，禁止把模块示例作者的经历、品牌和判断当作本人的。
- `voice` 和 `review` 分别位于 `modules/writing-style` 与 `modules/human-writing`。`sample`、`corpus` 复用 `modules/style-clone`、`modules/blogger-cloner`。文中的原 Skill 名按 [writer.yaml](writer.yaml) 解析到内置模块；每次进入模块，`MODULE_DIR` 为该模块的目录，内部相对路径从那里开始。不要为这些步骤再次安装独立写作 Skill。
- 先做作者性判断，再落笔，最后逐段审读。可运行 `python3 "$SKILL_DIR/modules/human-writing/scripts/measure.py" -i DRAFT.md -p wechat` 定位值得回看的句子。不得为了降低统计值重写定稿。审读收据遵循[语义检查](modules/human-writing/references/workflows/discourse-audit.md)。
- 学习、诊断和局改按任务边界停止。`patch` 不重写其他段落，`polish` 仅审查时不改正文。`sample` 和 `corpus` 只迁移表达方法。博客默认不上传。以上路线不要求公众号 Logo、封面或打包。
- 公众号完整包、重排、封面、配图、品牌、转载、验收才进入下方出版流程，按 `plan` 所列模块执行。已授权的同步或发布另读[渠道交接](references/channels.md)。

## Product contract

- **One article, one package.** 正文、来源、封面、首图和验收记录位于同一文章目录。
- **Author before outline.** 核实事实时一起找出作者亲自做的选择、反应和仍拿不准的事。先据此取舍材料，再定提纲。不得用第一人称补造经历、数字或判断变化。
- **Objective before outline.** 先明确创作条件、动机、传播目标与 `desired_reader_change`，再决定结构。明示定稿的字段和段落优先于润色及模板。发现事实冲突先单列，不静默替换。
- **One writing owner.** 新写与改写使用内置 `lov-writing-style`；其内部调用唯一的反 AI / 作者性规则源 `lov-human-writing`。本 Skill 只拥有公众号题材、结构、品牌和制品规则，不复制通用文风规则。
- **Template is semantic.** 装配时守住证据、授权、平台字段与品牌组件。原创短记可以没有章节，附件可以先给。报告目录只在作者要求沿用或需要忠实还原结构时约束推文。
- **Heading roles stay separate.** 文件名、平台标题、正文 H1、章节 H2/H3 与 TOC 标签是不同制品。章节标题负责划分读者的认知阶段并逐步引人进入，不负责压缩段落；TOC 只镜像最终章节结构，不反向决定正文。
- **Brand comes from Profile.** 核实发布身份、Logo 和可公开信息。按文章内容和手机阅读效果选版式，只有用户明确指定时才套用对应品牌主题。
- **Three image roles, not two.** `2.35:1` 分享封面是平台必需项，完整管线每次都要输出。独立的 `4:3` 横向正文首图由 `opening_hero_enabled` 决定：开启（默认）时必须输出，且不得把分享封面成品直接当正文首图；关闭时不生成、不注入、不验收。第三个角色是正文配图：它按题材判定是否必需，判定结果必须显式记录，不能因为没人问就默认为零。
- **Optional blocks follow the Profile.** 正文首图、封面说明和封面素材分别由 `opening_hero_enabled`、`cover_note_enabled` 与 `cover_art_policy` 决定，按当前请求、文章 manifest 记录、Skill records、共享 preferences、默认开启的顺序解析。用户关掉的区块不得以“模板完整”为由加回去。`cover_art_policy.artwork` 为 `false` 时，不再默认选博物馆藏画等艺术作品，也不默认生成绘画感底图，分享封面底图按 `cover_art_policy.share_cover_source` 取。
- **Body figures are decided, never defaulted.** 每次完整管线都要执行一次正文配图判定并写入 manifest；优先复用获准的原图，需要制作新图时交给 `lov-illustrate`，判定为「不需要」时记录理由。缺少判定本身就是缺陷。
- **Evidence figures outrank decorative ones.** 正文配图优先级是真实产物截图、可溯源数据图表、程序化合成图，最后才是 AI 概念图；论证由数据承担的文章，正文不得用 AI 概念图冒充证据。
- **按主张选证据。** 现场实测按读者问题与真实进程写，数据调研交代样本口径，正式评分榜单先公开方法再给结果。候选排序、耗时和个人选择本身不等于参测对象的榜单。
- **Publication identity wins.** 公众号发布主体与母品牌分开；需要加标时只使用发布主体官方白色横向 lockup，方形图标、母品牌 Logo 和橙色变体都不能替代。
- **Generated is not accepted.** 文件存在不等于完成；必须通过尺寸、引用、事实、品牌和移动阅读质量门。
- **Publishing is separate.** 默认止于本地可发布文章包；写入草稿箱或正式发布需要明确授权，并交给下游发布能力。
- **Platform title is not body content.** canonical Markdown 保留唯一 H1 作为标题真源；写入微信公众号时，标题进入平台标题字段，正文默认隐藏该 H1，避免首图前重复出现同名标题。
- **References stay quiet.** 正文中穿插的资料来源、补充链接和引申阅读默认使用低对比度的小字斜体资料注，不与章节标题、正文论点或主要行动入口争夺视觉层级。
- **Repost source is frozen.** 转载时来源正文是逐字冻结区；作者性优化只作用于发布方新增区块，且 `copyrightMode` 固定为 `reprint`。

## User Profile

每次运行先读取 `skill.yaml` 声明的 `user-profile/v1` 上下文，按当前请求、项目事实、本 Skill records、共享 preferences、品牌和用户 Profile、安全默认值的顺序解析。

用户直接声明并希望长期沿用的模板、文风、品牌与封面比例，通过 `scripts/profile_store.py record --confirm` 写入 `skills.lov-article-creator.records`。公开品牌事实使用 `brand.*`；推断值、凭据和内部素材不得持久化。

三项记录决定可选区块，取值与默认见 [User Profile](references/user-profile.md)：`opening_hero_enabled`（正文首图）、`cover_note_enabled`（封面说明）和 `cover_art_policy`（封面是否用艺术作品，以及不用时取什么素材）。用户说“以后不要首图”“不用艺术图片”这类长期偏好时写入这些记录，并在 `cover_art_policy.source` 里保留原话与日期。

## Pipelines

| 管线 | 适用结果 | 模块 |
| --- | --- | --- |
| `short` | 纯文案与独立附件 | voice → review → short-post → channels |
| `full` | 从材料生成完整文章包 | writing → template → figures → cover → quality |
| `rewrite` | 把已有草稿重做为统一公众号版本 | writing → template → figures → quality |
| `visual` | 正文已定，只补分享封面与按开关产出的正文首图 | cover → quality |
| `figures` | 正文已定，只补正文配图 | figures → quality |
| `brand` | 给现有本地文章补齐结构、品牌、分享封面，以及按开关产出的正文首图与封面说明 | template → figures → cover → quality |
| `repost` | 冻结来源正文，只新增发布方开场、来源标注、收尾与品牌区 | template → cover → repost audit → quality |
| `audit` | 只检查现有文章包 | quality |

用户说“写公众号文章”且没有显式缩小范围时，默认使用 `full`。

## Workflow (MANDATORY)

### Step 0: Resolve the selected modules and durable defaults

1. 定位 Skill 根目录，检查 `writer.yaml`、所需模块、references、scripts 和 assets。
2. 读取共享 Profile 与 `skills.lov-article-creator.records`。
3. 分别解析母品牌和公众号发布主体，并按需读取发布主体官方白色横向 Logo、品牌网站、文风、横竖比例和输出目录；不得回退到母品牌、方形或橙色 Logo。
4. 读取 `opening_hero_enabled`、`cover_note_enabled` 与 `cover_art_policy`。未设置时首图与封面说明开启，封面可以用艺术作品；已设置时照记录执行，本篇要偏离须有用户当次的明确要求。
5. 缺失的信息会改变用户可见成品时，只问一个聚焦问题；其余使用安全默认值继续。`cover_art_policy.artwork` 为 `false` 且 `share_cover_source` 未设置或为 `ask` 时，这个问题就是本篇分享封面用什么素材。

### Step 1: Build the truth ledger

完整读取输入文件、当前项目材料、图片和用户明确判断，内部区分：

- 可直接写入的事实、版本、数字、引用和链接；
- 可以使用第一人称的真实经历，以及每轮行动的执行者、记录时间和原始出处。作者的选择、助手的分析、程序的计算、第三方说法分别归属。
- 需要来源支撑的外部主张；
- 只帮助判断、不得公开的内部上下文；
- 会阻止可靠成稿的证据缺口。

新写、整篇重写或学习作者改稿时，先读[作者改稿与现场短记](references/author-dispatch.md)。有指定发表样本时，结合本次输入或本机 `records.published_examples` 核对原文。按[从定稿学习](references/modules/learn.md)对读最后交稿与发表稿，逐项核实哪些内容删了、移了、由图或视频接手了，哪些材料交稿后才出现。先理解作者为什么选这些材料再定主线。单次体验的细节不要带到别的稿。局部修改不借此扩大范围。

完整读取 [创作战略与标题系统](references/editorial-strategy-and-headings.md)，建立内部
`strategy brief`：当前可用条件、作者为何此刻要写、传播目标、目标读者起点、
`desired_reader_change`、期望读者动作、现有证据和证据缺口。公众号传播指标可以是
打开、读完、点赞、转发、留言或体验，但不得为了指标伪造冲突、关系或结果。

再判断本次交互属于哪一种工作形态：

- 只有命题或项目材料：自顶向下提出命题、读者变化与结构；
- 已给开头、章节或明确写法：把它们视为已接受约束，补足缺口，不静默改写；
- 语音转写、思绪或素材堆：自下而上提炼事实、动机与结构；
- 已有完整稿件：以最小改动迭代，先保留用户已校对部分，再修真正阻碍目标的段落；
- 混合输入：固定用户已经决定的层级，只对未决定部分使用相应方法。

用户提供的方案若与真实目标冲突，不得盲从，也不得擅自覆盖。先指出具体冲突、缺失
证据及其对传播目标的影响，再给一个可执行替代；只有这项选择会实质改变成品时才请
用户决定。

完整回读材料与逐字刊出分开处理。聊天里的候选引文和排查问题留在笔记里。按[改稿核对](references/editorial-brief.md)锁定作者明确要求保留的原文和真正承诺读者的问题。局改只解除新指令点名的部分，保留其他文字和媒体位置。标题、摘要和导语各自独立。

同时建立 `reader contract`：发布渠道、目标读者、读者打开文章时已知内容和成品边界。
公众号最终稿默认面对没有参加作者与 Agent 对话的公开读者。旧稿轮次、用户批评、
修改说明和任务过程属于内部上下文；除非它们本身是研究对象并在正文内完整建立，
不得进入文章命题或导语。

### Step 2: Write for meaning

读取文章写作模块，把本篇的作者选择、原话及其语境、尚未确定的判断、哪些细节由附件承接，连同 truth ledger、reader contract、题材和发布渠道交给 `lov-writing-style`。由它负责个人文风并调用 `lov-human-writing` 审计作者性。不要等报告写完才换口吻。

公众号专属结构继续执行：

1. 开头 300 字内出现真实冲突、现场、结果或核心判断。
2. 把标题与开头 300 字单独交给 `zero-session-context` 冷读者；所有版本、人物、事件和
   指代都必须在可见成品中有先行词。出现悬空的“前一版 / 上一稿 / 这次重写 / 按你
   的要求”时直接重写，不能进入下一阶段。
3. 正文按 `desired_reader_change` 选择认知路径；定义、区分、证据、代价与行动只是
   可用模块，不是固定顺序。
4. 每个主要章节至少有一项事实、案例、数字、亲历或来源。
5. 按作者思路与手机阅读停顿分段。保留对判断有用的插话和原话，不按长短配平，也不为每节补结论。
6. 先试着删去章节名、技术讲解和最后一段劝告。删后仍能看清事情的起因、条件、变化与疑问，就无需补齐。影响结论的条件、作者指定内容与正式评测方法必须保留。
7. 有首测、对照、复测、数据调查或正式评分时，读取[实测写作与证据边界](references/field-test-writing.md)。内部核对完整记录，正文挑出改变判断或引出下一次试验的几步。导语列的问题都要有明确答案或指出尚未测出的部分。不要把后验发现写成实验动机。
8. 只有公开统一打分或榜单主张才要求[正式评测结构](references/article-template.md)与评分复现材料。混合稿按主张分别核证。正式排名缺依据时收窄主张，不能靠换标题或文体跳过验收。
9. 确有多个独立问题时再给 H2/H3 命名。并列问题使用正交概念，不把人物性别、
   “案例一 / 案例二”或偶然先后当作本质；没有真实顺序时禁止用“先……再……”制造
   流程。用户已明确给定章节名时默认保留，除非它与正文或传播目标明显冲突。

`repost` 管线不改写来源正文。完整读取 [来源保真](references/repost-source-fidelity.md)、[转载增量](references/repost-editorial-overlay.md) 与 [作者性边界](references/repost-authorship-integrity.md)，把来源放入唯一 `data-repost-source="true"` 冻结区；只把新增开场、来源标注、收尾和品牌微文案交给写作链路。

### Step 3: Apply the editorial template

读取 `$SKILL_DIR/references/article-template.md` 与编辑模板模块。按本篇需要核对组件，清单顺序不规定正文顺序。

1. 标题与发布元数据；
2. `4:3` 横向正文首图（`opening_hero_enabled` 关闭时省略，导语紧跟标题）；
3. 开篇可以直接进入一件事；
4. 短记可以连续成文。分节稿可由 Lovpen 依据 H2/H3 生成 TOC，Markdown 不写死目录；
5. 回答读者问题，允许停在有依据的判断、行动或仍未解决的具体问题；
6. 在读者需要核对之处给出代码、原文、博客或延伸阅读；
7. 稳定品牌尾注；
8. 结论之后、品牌尾注之前的封面说明（`cover_note_enabled` 关闭时省略）：真实艺术作品写“本期封面”，生成式封面写可复制的“封面 Prompt”；
9. `read_original_url`、来源和发布字段。

用 `scripts/build_article_package.py` 建立目录和 manifest。有锁定原文、导语问题或实测约束时带 `--editorial-brief`，每次重建沿用。脚本按 `opening_hero_enabled` 决定是否注入首图，并把首图与封面说明两个开关的取值和来源写进 manifest；只有本篇需要偏离 Profile 时才传 `--opening-hero on|off` 或 `--cover-note on|off`。不得为了填满模板创造不存在的链接、产品或作者经历。

用真实故事为活动或课程招募的长文，按模板里的招募长文顺序组织。承重句和感悟只用加粗强调，不用底色高亮或 `==高亮==`，见模板的「强调」。

现有文章使用 `brand` 管线时，额外读取 [品牌化版本](references/brand-edition.md)。`publication`、`brand` 与 `products` 必须分开；品牌尾注默认不枚举产品，只有与正文直接相关或用户明确要求时才加入。

### Step 4: Decide and produce body figures

读取 [正文配图](references/body-figures.md)，对装配好的 `article.md` 执行一次显式判定，并把结果写进 manifest 的 `body_figures`：

1. 判定本篇是否需要正文配图。数据调研、评测、对比、教程和流程类默认**需要**：这类文章的论证由曲线、分布、对照或步骤承担，读者看不到图就无法复核结论。招募、活动、探店和旅行类也默认**需要**：读者要看见将去的地方，每个地点配相邻实拍，同主题多张素材做成组图。用真实故事串起履历的叙事与招募长文同样默认**需要**：图跟在点名它的段落后面，讲到演讲和活动的图里要看得到作者本人，成就与数字配原始页面截图或汇总证据图。观点、随笔、短评和公告默认**不需要**。
2. 不需要配图时记录理由，仍检查随文音视频。已有可用实拍和原始分析图时直接选用，需要新图时向 `lov-illustrate` 提供原始证据、读图目标和本篇风格。
3. 图表旁指出看哪里、差别多大、能说明什么。实测对照附上条件和口径，手机上放不下就按问题拆表。图片按相对路径引用，回写后带上原约束重新构建。
4. 有音视频时，在同一份主稿登记短标识和相邻位置，生成原位可播的本地审稿版，另核渠道转换与素材权限。实际微信组件由下游负责。不得把本地试听、外链或占位符算成微信已插入。
5. 转载来源保持冻结，不插入发布方图片。

分享封面和 `4:3` 正文首图由 Step 5 单独负责，不属于本步骤，也不能拿来充当正文配图。

### Step 5: Produce the cover package

读取 `$SKILL_DIR/references/cover-system.md`、`$SKILL_DIR/prompts/cover-art.md` 与封面模块：

1. 先按 `cover_art_policy` 定封面素材。`artwork` 未关闭时，从文章命题提取一个主视觉隐喻，可以选权利清楚的真实艺术作品或生成艺术底图，不使用机器人、代码 UI、霓虹、科技粒子或伪文字凑“AI 感”。`artwork` 为 `false` 时不选艺术作品、不生成绘画感底图，按 `share_cover_source` 取素材：`article-media` 用与正文相关的真实照片或截图，文章里没有合适的图时当次向用户确认；`brand-wordmark` 用品牌字标底图；`ask` 或未设置时用 Step 0 问到的答案。
2. 准备未叠 Logo 的封面底图并为分享封面保留安全区。生成或绘制的底图不得含 Logo、标题、字母、数字和水印；真实照片与截图保留原貌，不另加标题字，不带他人水印。首图开启时同时为正文首图保留安全区。
3. 首图开启时，使用同一视觉语言分别构图分享封面和 `4:3` 正文首图；不要复用已叠 Logo 的分享封面成品，也不要机械拉伸。
4. 运行 `scripts/compose_covers.py`，遵循分享封面加标偏好。无标原图核实后用 `--confirm-logo-free` 生成宽版、方版和收据。加标时使用发布主体官方白色横向 raster Logo 合成并输出 PNG、JPG 与 manifest；脚本必须拒绝方形和非白色 Logo。首图关闭时脚本只输出分享封面，并在 cover manifest 里记录首图已关闭。
5. 分享封面用于公众号消息列表，每篇必有；首图开启时 `4:3` 正文首图位于正文第一块、导语之前。

### Step 6: Run the quality gate

读取 `$SKILL_DIR/references/quality-gate.md`，运行：

```bash
python3 "$SKILL_DIR/scripts/validate_article_package.py" \
  --package ARTICLE_PACKAGE \
  --json
```

脚本会把正文里重复出现的整句、`==高亮==` 与底色高亮、公开文本里的 `wxid_` 账号标识判为错误；相邻媒体之间文字太少时给出密度警告，需要人工确认是有意安排，否则返修。

脚本按命令行、文章 manifest 记录、Profile 记录、默认开启的顺序解析首图与封面说明两个开关，并把结果写进报告的 `policy`。首图开启时，首图文件、manifest 路径和正文开头的引用缺一项即失败；首图关闭时这三项都不要求。已关闭的首图或封面说明仍留在正文里时给出警告，按警告删掉。

同时做人工语义检查：事实与引语、作者位置、文风节奏、标题与摘要、延伸阅读、品牌主体、封面焦点、Logo 完整性，以及首图开启时的正文首图移动阅读效果、封面说明开启时它与实际素材是否一致。实测稿按导语逐问回查证据、人物分工、各轮条件和有无越界推断。正式评分榜单另查输入、Prompt、环境、评分规则、原始结果与复现入口。`audit` 只报告；其他管线发现问题后直接修复并重跑。

转载包还必须运行：

```bash
python3 "$SKILL_DIR/scripts/audit_repost.py" \
  --source-text SOURCE_TEXT \
  --edition-html EDITION_HTML \
  --source-account SOURCE_ACCOUNT \
  --source-url SOURCE_URL \
  --copyright-mode reprint
```

### Step 7: Deliver the package

默认输出到当前工作区 `output/articles/<slug>/`：

```text
article.md
article-manifest.json
sources.md
cover/
  art-master.png
  wechat-cover-wide.png
  wechat-cover-wide.jpg
  article-opening-4x3.png
  article-opening-4x3.jpg
  cover-manifest.json
quality-report.json
```

`cover/article-opening-4x3.*` 只在首图开启时产出；分享封面的三份文件每篇都有。

`repost` 管线另外输出来源快照、`source-assets/`、`edition-manifest.json` 和保真审计收据；远端 Lovpen HTML 与发布收据由 Publisher 生成。

报告事实支持范围、实际文件、使用的 Profile 来源和验证结果。未获授权时，不创建公众号草稿、不正式发布、不发送外部消息。

## Dependencies

- Python 3.9+、PyYAML、Pillow。
- 完整封面需要宿主提供图像生成或合法素材输入；确定性合成本身不需要网络。
- `lov-writing-style` 是内置文风模块；其作者性审计由 `lov-human-writing` 内置完成。
- `lov-illustrate` 负责新图制作。本 Skill 负责证据选择、交接与配图验收。
- 发布和公众号后台编辑属于下游 `lov-publish-wechat-article`，不属于本 Skill 的默认交付。

## References

- [作者改稿与现场短记](references/author-dispatch.md)
- [实测写作与证据边界](references/field-test-writing.md)
- [改稿核对](references/editorial-brief.md)
- [文章模板](references/article-template.md)
- [创作战略与标题系统](references/editorial-strategy-and-headings.md)
- [写作风格](references/writing-style.md)
- [品牌系统](references/brand-system.md)
- [正文配图](references/body-figures.md)
- [封面系统](references/cover-system.md)
- [输出契约](references/output-contract.md)
- [质量门](references/quality-gate.md)
- [品牌化版本](references/brand-edition.md)
- [转载来源保真](references/repost-source-fidelity.md)
- [转载编辑增量](references/repost-editorial-overlay.md)
- [转载发布交接](references/repost-publication-handoff.md)
- [转载作者性边界](references/repost-authorship-integrity.md)
- [Skill 组合](references/skill-composition.md)

文章文风验收必须保留 `writing-review.json`，按 `references/quality-gate.md` 校验最终
文本散列与逐段语义审读记录。统计通过不表示文风通过；缺失记录的包不得标为 prepared。
