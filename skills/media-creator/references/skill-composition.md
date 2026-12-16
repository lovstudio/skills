# Skill Group Composition

这个记录把相邻媒体能力和本 Skill 的最终验收边界分开，避免因为名称相近而形成隐藏依赖。

## Nearby Skills Inspected

| Skill | 实际输入 → 输出 | 关系 |
| --- | --- | --- |
| `lov-media-preprocessor` | 原始实录 → 全片增强/内容分段 + `media-preprocess-handoff/v1` | 可选上游；本 Skill 复用增强画面与原时间映射，承担句子精剪和独立成片，不重复调色。 |
| `FFmpeg Video Editor` | 自然语言编辑请求 → 单条 FFmpeg 命令 | 可参考的上游原子；本 Skill 负责完整流程、EDL、音频门禁和报告，不只返回命令。 |
| `lov-video-chapter` | SRT/视频 → 章节项目、透明层、烧录视频和编辑包 | 下游可选能力；接收已确认的成品或字幕，不参与本 Skill 的核心剪辑判断。 |
| `lov-subtitle-freedom-skill` | 视频/SRT + 学习者 Profile → 保持时间轴的 SRT/ASS | 下游可选能力；只在明确要求学习字幕时交接。 |
| `lov-channels-cover` | 标题钩子 + 人像素材 → `cover_3x4.png`、`cover_4x3.png`、`spec.json` | 可发现时作为视频号封面的首选上游；缺失不能阻断或跳过正式封面。 |
| `lov-image-creator` | 图像 brief → PNG、HTML 或外部模型 Prompt | 通用图像回退；专用封面 Skill 缺失时也可生成实际平台槽位图片。 |
| `lov-media-fetch` | 检索需求 → 已下载并核验的本地媒体 | 上游可选能力；只负责取得素材，不负责剪辑与成片验收。 |
| `lov-media-crawler` | 视频号 / B 站 / 小红书等平台链接 → 解析信息与下载后的本地媒体、诊断报告 | 上游可选能力；叙事片回忆段要用作者在平台上的旧视频时，先只解析元信息，作者同意后再由它下载并校验。 |
| `lov-wdb-cli` | 本地微信数据的只读查询 → 朋友圈等记录与媒体线索 | 上游可选能力；作者同意取用本地社交缓存里的旧照片时，由它按帖子记录的宽高与时间范围匹配原图；本 Skill 只接收匹配出的文件。 |
| `lov-voice2srt` | 录音或视频 → SRT、JSON 与纯文本，可带热词表，付费云端 ASR 前显示成本 | 可选转写能力；云端 ASR 是 Profile 选择，上传第三方与计费先向作者说明；本 Skill 仍负责剪点回转写与字幕校对。 |
| `lov-media-publisher` | 字幕已批准的平台媒体 → 通过 Ego Browser 在指定平台填表、按授权提交、回读状态 | 下游可选能力（免费）；只接收字幕已批准（无旁白、无对白时为 `not-applicable`）、`platform-ready` 且封面已批准的文件和交付报告，最终发布状态由发布能力负责。需要在 Mac 上对照本地文件时，可选用 [Skydive 做桌面核对](publishing-tools.md)，两种工具分开操作。宿主发现它才交接，未发现时停在 `platform-ready` 并给出安装命令；安装时由 frontmatter 的 `dependencies:` 预检提示，不写进 `depends_on`。 |
| `lov-logo-sting` | 官方 Logo SVG + 本片 fps（有配乐时加拍点网格）→ logo spec、timing、`sting.wav`，以及 Remotion `<LogoSting>` Sequence 或独立 `sting.mp4` | 片尾下游可选能力；面向品牌发布的成片定片尾时提一次，切片、审校版与草稿只在作者要求时做，宿主没装或作者不要时照常用静态官方 Logo 收尾。动画、音效与时间表归它；`sting.wav` 在起点帧并进母带前的混音（Sequence 不传 `audioSrc`，主预览仍只挂一条最终混音），加入后整条母带连同 AAC 编码成片重测响度与真峰，这些质检归本 Skill（参考成片因收尾瞬态需 −2.5 dBTP、限制器 0.70）。安装时由 frontmatter 的 `dependencies:` 预检提示，不写进 `depends_on`。 |
| `lov-group-interview-media-creator` | 一场多人实录 + 逐人要求 → 串起全员的竖版主片、每位嘉宾一条单人短片、封面与交付报告 | 套件成员，判别见 [`routes/group-interview-media-creator.md`](routes/group-interview-media-creator.md)；它原地调用 `bgm_tracks.py`、`validate_cues.py`、`smr_check.py`、`score_mix.py`、`card_timing.py`、`audio_qc.py`、`intelligibility.py`，并把 `assets/overlay-cards/BeatCard.tsx` 克隆进工程。门禁定义与状态字段归本 Skill，创意判断与逐人约束归它。 |
| `lov-visit-media-creator` | 参观一家公司的照片、录像和讲解录音 → 替对方说话的竖版短片、封面与出处表 | 套件成员，判别见 [`routes/visit-media-creator.md`](routes/visit-media-creator.md)；它只管判断和核对（主角、素材、画面文字的出处、对方的意见），剪辑、配乐、字幕、质检和交付都用本 Skill 的实录精剪。 |
| `lov-review-media-creator` | 产品体验录屏 → 有好有坏的实测短片、封面与实测账本；还没录时给实测单 | 套件成员，判别见 [`routes/review-media-creator.md`](routes/review-media-creator.md)；它只管判断和核对（测什么、哪些话能说、发布当天价格还对不对），剪辑、配乐、字幕、质检和交付都用本 Skill 的实录精剪。 |
| `lov-documentary-media-creator` | 一个人或一段历史的题目，加公开的档案影像与当事人原话 → 方案包、整段试听、审片版与正式版、封面、证据账本和三份检查报告 | 套件成员，判别见 [`routes/documentary-media-creator.md`](routes/documentary-media-creator.md)；它管选题、证据、文字、声音和发布后的记数，自己不渲染，审片版和正式版用本 Skill 的工程与脚本出。成片检查两边都跑：它量纪录短片特有的几项，媒体、音频和字幕门禁与交付状态归本 Skill。和励志的两个模块按素材来源分：公开档案走它，自己的经历和授权素材走励志。 |

## Atomic Handoffs

- 已增强素材 handoff + 全片语义证据 → `clip_batch.py` 的独立切片计划、实际 MP4/封面/字幕和 `delivery.json`。增强程度与分段取舍归上游，独立传播价值、剪口流畅和成片验收归本 Skill。
- `SOURCE_VIDEO`、音频和字幕流 → `media_probe.py` → `source-probe.json`：本 Skill 自己拥有输入完整性判断。
- EDL JSON → `timeline_check.py` → `timeline-check.json`：本 Skill 自己拥有时间线不重叠和 protected segment 门禁。
- Remotion 工程 + 当前字幕 + 最终音频 → 现有 Remotion Studio → 主预览与刷新证据：本 Skill 拥有画面、声音和字幕的审片门禁。
- 需要 Subtitle Edit 时，无旁白硬字幕画面 + 音频母带 + SRT → `subtitle_gate.py review` → 字幕修正 MKV + 回抽证据：本 Skill 拥有字幕修正门禁；该 MKV 不是主预览。
- 审校 MKV + 用户批准 SRT → `subtitle_gate.py approve` → 归档 MKV：视频/音频 stream copy，不重复有损编码。
- 平台文件 → `media_probe.py`、`audio_qc.py` 和 FFmpeg decode smoke test → `final-probe.json`、`audio-qc.json`：本 Skill 自己拥有渲染与音频验收。
- `subtitle_status=approved`（无旁白、无对白时为 `not-applicable`）、`delivery_status=platform-ready` 且 `cover_status=approved` 的文件 + 交付报告 → `lov-media-publisher`（宿主可发现且作者要求发布时；否则停在 `platform-ready`、不启动交接，`publish_status` 保持 `not-requested`，作者要求过发布时报告写明「未发现发布能力」并给出 `npx skills add lovstudio/media-publisher-skill -g -y`）：发布 Skill 拥有账号交互、终稿确认、发布和线上回读；本 Skill 只记录交接状态。发布页文字字段预填只在作者同意且进入发布交接后交给它，只填文字，不上传、不提交；已发布版本的下架、替换或重发同样归它，由作者决定（见 delivery-contract「发布前隐私扫描」）。 --all
- 作者在平台上发布过的旧视频链接 → `lov-media-crawler` / `lov-media-fetch`（先只解析标题、时长，作者同意后下载并校验）→ 本地可读文件：获取归上游，本 Skill 负责取舍、模糊底、静音与时间水印。
- 本地社交缓存里的旧照片 → `lov-wdb-cli`（按帖子记录的宽高与时间范围匹配原图，临时文件用完即删）→ 原图文件：读取归上游，逐张审片、裁切与隐私处理归本 Skill。
- 作者原声 + 题材热词表 → `lov-voice2srt`（云端 ASR 由 Profile 选择，上传与计费先向作者说明）→ SRT / JSON：转写归上游，剪点定位、逐句回转写和字幕校对归本 Skill。
- 已确认成片或字幕 → `lov-video-chapter` / `lov-subtitle-freedom-skill`：这些能力拥有章节或学习字幕输出；本 Skill 不复制其专门逻辑。
- 封面方向 brief → `lov-image-creator`：图像能力拥有生图/渲染；本 Skill 负责封面在标题、主题和成片证据中的位置。
- 标题钩子 + 人像/界面素材 → 可用的 `lov-channels-cover`，否则当前图像能力、`lov-image-creator` 或 Remotion `Cover` composition → 实际平台槽位图片；专用能力缺失时记录回退路径，不得省略封面。
- 定稿开场静帧 + `body.mp4` → `check_opening_still.py` → 画幅判定与 FFmpeg 片段：**做开场静帧时方向被反转**，那张图成为渲染的输入而非产物。画幅不一致时脚本默认退出码 1，逼调用方显式选 crop / pad / 另做一张同画幅的图，不允许静默 scale-pad。

## Overlap Decisions

- [产品创意验证](styles/product-concept.md)随包内置。未实现的设想用概念片征求反馈，新做[单产品介绍片](styles/product-story.md)用内置发布流程，精剪已有宣传片与定稿商单交给 `promo`，真实上手评价交给 `review`。生图、图生视频和数字人能力按宿主选用，画布、逐字稿和反馈记录都留在同一工程。
- 整场实录的“智能分段”在上游准备素材；能独立理解的传播切片与精包装在本 Skill。二者通过原时间码交接，保留 Single Skill 结构，不新建同职能切片 Skill。按人组织的主片与每人一条不算同职能切片：覆盖要求和隐私门禁都按人，归片型 Skill `lov-group-interview-media-creator`。
- 与 `FFmpeg Video Editor` 有命令级重叠，保留其作为参考，不把本 Skill 缩减成命令生成器，因为用户要的是从素材到成片的完整闭环。
- 与 `lov-video-chapter`、`lov-subtitle-freedom-skill`、`lov-image-creator` 只在文件级交接，不复制章节、学习字幕或生图实现。
- 与 `lov-channels-cover` 的边界在「封面已定稿」：它可用时沿用其钩子与整墙门禁；不可用时由本 Skill 组织回退生成与同等交付验收。成片画幅、首帧停留时长和声画同步始终归本 Skill。
- **首帧不是封面的一个比例档。** 视频号把封面（3:4，主页九宫格与分享卡片）和视频画面（竖版普遍 9:16）分给了不同场景，本来就不期待同比例。所以不要为了首帧去给 `lov-channels-cover` 加 9:16 档——需要首帧就单独设计一张 9:16 图，也不在本 Skill 里用 `scale`/`pad` 把 3:4 硬凑成 9:16。
- 与 `lov-media-fetch`、`lov-media-crawler`、`lov-wdb-cli` 的边界在“素材已可读”；平台下载、社交缓存解析和
  媒体获取失败都交回上游，不在此 Skill 内加入下载器或缓存解析器。
- 与 `lov-voice2srt` 的边界在“有带时间戳的转写”；本 Skill 不内置云端 ASR 客户端，只决定用哪份转写、怎么校对。
- 与 `lov-media-publisher` 的边界在“字幕已批准（无旁白时为 `not-applicable`）、平台文件已通过质检、封面已批准”；审校 MKV 不得发布，发布失败或回读缺失也不得倒写成片状态。

## Composition Decision

选择 **Single Skill**。用户可见的结果是一个经过编辑、混音和质检的成片，扫描、剪辑规划、渲染、音频检查和交付报告共享同一份项目上下文；它们拆成独立 Skill 只会增加交接成本。相邻 Skill 通过明确的文件与状态交接保持可选，不作为源目录外的硬依赖。

发布能力的安装方式单独说明。目录 `skills.yaml` 的 `depends_on` 会被 lovstudio CLI 纳入安装闭包，写进去就等于强制安装，会让只剪辑的用户也背上 ego-browser、平台登录态和 macOS 通知这些前提；把 `lov-media-publisher` 作为 Kit 模块内嵌，又会多出一份需要手工同步的源码。所以目录和 SKILL.md 的 `depends_on` 都不写它，只用 frontmatter 的 `dependencies:` 做安装预检：`npx lovstudio skills add media-creator` 会列出这项可选搭配，加 `--with-deps` 才安装；`npx skills add` 路径不读这一项，靠 README 与运行时提示补足。

实录精剪、单产品介绍片和产品创意验证随包提供。独立片型模块各自维护和上架，运行时按 `modules.json` 锁定的版本和 SHA-256 加载。加载、改写路径与发布流程见 [`modules.md`](modules.md)。
