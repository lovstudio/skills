---
name: lov-video-studio
description: >
  Video Studio（天才剪辑师）剪口播、采访、录屏、旅行和纪录片，做动态图形、励志短片、产品宣传与风格复刻。可交付横竖版、字幕、混音和封面。
  Use for video editing, interviews, motion graphics, product films, showreels and Seko. Alias $lov-media-creator.
license: Commercial
compatibility: >
  Portable Agent Skills format. Requires Python 3.8+ and FFmpeg/FFprobe; narrative BGM scoring gates need numpy, and the intelligibility gate needs mlx-whisper or openai-whisper.
  Screen Studio source-project integration additionally requires Node.js and Remotion.
  Optional QR verification uses OpenCV. Publish-ready runs require an image tool or a Remotion Cover composition for cover assets.
  视频号封面优先交给可用的 `lov-channels-cover`；缺失时必须回退，开场静帧仍默认关闭。
  Style modules load on first use over HTTPS (lovstudio.cn, lovstudio.ai or Supabase Storage), pinned by version and SHA-256 in modules.json; the loader needs only the Python standard library.
depends_on:
  - lov-branding-consistency
dependencies:
  - name: "lov-media-publisher（可选：用 Ego Browser 向指定平台投稿，需登录对应创作者账号，只剪辑不需要）"
    check: 'test -f "$HOME/.agents/skills/lov-media-publisher/SKILL.md"'
    install: "npx -y lovstudio@latest skills add media-publisher -y"
  - name: "lov-logo-sting（默认片尾：所有视频 Skill 共用的作者品牌片尾 media end，读共享 Profile preferences.video_outro；作者明确不要片尾时才省略）"
    check: 'test -f "$HOME/.agents/skills/lov-logo-sting/SKILL.md"'
    install: "npx -y lovstudio@latest skills add logo-sting -y"
metadata:
  author: contributors
  version: "0.52.2"
  card_standard: lovstudio/skill-card/v1
  tags: [media-production, video-editing, video-styles, style-modules, ffmpeg, audio-mix, delivery-qc, cover-assets, opening-still, screen-studio, remotion]
  compatibility: "Python 3.8+, FFmpeg/FFprobe, numpy for narrative BGM gates, optional Whisper, Pillow or an image tool for cover assets; optional lov-media-publisher hand-off needs ego-browser and logged-in creator accounts, editing needs neither."
---

# Video Studio

用 `$lov-video-studio` 调用，也可以叫「天才剪辑师」。旧请求中的 `$lov-media-creator` 走同一套流程。一个入口做七类视频。**总 · 开工**解析环境、读 Profile、明确目标、选片型。**分 · 片型**中，实录精剪、单产品介绍片和产品创意验证随包内置，其他流程按需加载模块。**总 · 收尾**共用媒体与音频质检、交付状态、品牌片尾和发布交接。

## Triggers

### Activate when

- 用户要做一条视频但没说用哪个能力：“帮我做个口播”“把这段采访剪成短片”“给产品做个宣传片”“用动画讲讲这个主题”“学这个博主的剪法做一条”。
- 用户点名 Video Studio 或天才剪辑师，或要一个各种风格都能做的剪辑能力。
- 用户参观完一家公司，说“帮他们剪条宣传短片”，给的是当天的照片、录像和讲解录音。
- 用户录了一段产品体验，要剪成短片；或者想实测一款产品，先问该录什么。
- 用户说“帮这个产品做个介绍视频”“给这个 App、硬件或 Skill 做条宣传片”“用上次那个产品片的做法”。只给产品名、网址、仓库或一段经历也能开始。
- 用户说“想做一个产品发布的视频”“给新产品做条发布片”“按这套 SOP 在 Seko 生成画布”。直接从需求开始，无需用户指定工具名或准备分镜表。
- 用户说“还没打样，先用 AI 视频验证产品创意”“功能还没开发，拍条概念片看看谁愿意试”。也适合已有产品想用短片验证最初的需求。
- 用户要用公开的档案影像和当事人的原话，给一个人做纪录短片，或者把一段反复发生的历史做成回顾短片。
- 用户说“从整场实录选出全部有传播价值的独立切片，剪得流畅并精包装”，包括未完整录下的分享与多人交流。
- 用户说“把这段录屏剪成视频号成片，保留最后有声音的成果段”。
- 用户说“压缩上传卡顿、加 BGM、做 16:9 封面，并给我质检报告”，或嫌 Vlog “bgm 太单一，按叙事混合多首配乐”，或“把全景相机和手机拍的旅行素材剪成 vlog，先发视频号竖版再出 B 站横版”。
- 用户希望把长录屏整理成有开场、问题、操作证据和最终结果的短视频。
- 用户提供 `.screenstudio` 源工程，希望重新控制摄像头位置、鼠标/快捷键、背景、音乐和画面包装。
- 用户要求结合 Remotion 做动画、转场、可视化解释、专业字幕、横竖版和封面。
- 用户要做一条第一人称讲自己产品或 Skill 的讲解片，片中引用已发布成片作佐证。
- 用户说“把已经录了几期的素材、work 和成片按期整理，后面还要持续做这个栏目”。
- 用户说“先给我内嵌 SRT 的 MKV，我用 Subtitle Edit 改完再出最终成片”。
- 用户明确说“把封面当第一帧”或“开头停一下再进正片”时，才启用可选开场静帧；否则直接跳过，不再提问。
- User asks to create a publish-ready video from a screen recording while preserving the original result audio.
- User asks for an opening still frame before the video body starts.

### Do not activate when

- 只做市场调研、可行性分析或开发原型，没有视频需求。
- 用户只要生成标题、正文或社交平台文案；交给文案或内容策略能力。
- 用户只要学习字幕、词汇注释或 ASS 人物卡；交给 `lov-subtitle-freedom-skill`。
- 用户只要章节进度条、透明章节层或剪映章节包；交给 `lov-video-chapter`。
- 用户已经有字幕批准后的平台成片，只要求上传并回读发布状态；交给 `lov-media-publisher`。
- 用户要把多人圆桌或长对谈切成剪映草稿、选题卡，或无人值守批量出片；交给 `lov-roundtable-clip`。要逐条精包装、可直接发布的独立切片时仍由本 Skill 的 independent-clips 负责。

## 剪完以后

用户询问自动发布、配套工具或发布前复核时，按需读[剪辑后的工具与发布步骤](references/publishing-tools.md)。网页投稿推荐视频分发助手搭配 Ego Browser。Mac 用户需要一起检查本地成片时，可以推荐 Skydive，用语音或文字安排窗口、对照封面和片尾。它是独立的桌面工具，不作为安装依赖，也不接管分发助手的表单。只问如何搭配时给出对应示例，保持本地交付，不上传、不发布。工具推荐留在使用指引里，用户另有要求时才写入成片或发布文案。

## User Profile (cross-session)

用 `python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-video-studio` 读取偏好。新版记录优先，缺失的字段从旧记录继承，不改动旧数据。每次运行都读取 `skill.yaml` 声明的 `user-profile/v1`：用户语言与时区、品牌语气、工作区输出位置、共享偏好，以及 `skills.lov-video-studio` 下的 Skill 专属记录。解析顺序是当前请求、项目上下文、Skill 记录、共享偏好、用户/品牌 Profile、默认值。

用户直接说出的长期剪辑偏好或品牌事实，通过 `scripts/profile_store.py record --confirm` 写回 Profile，并在结果中报告保存路径。源代码保持可移植，不写入个人绝对路径、凭据或临时素材位置。完整契约见 [`references/user-profile.md`](references/user-profile.md)。

## Skill Group Composition
运行前阅读 [`references/skill-composition.md`](references/skill-composition.md)。相邻 Skill 只通过文件、JSON、字幕或成品视频交接，不作为此 Skill 的隐藏运行依赖。片型模块（口播、采访、群访、企业探访、产品实测、动态图志、三维图志、傅里叶画像、励志、纪录短片、宣传片、风格复刻）组成片型套件：风格规则归模块，共享的音频母带、双画幅、媒体质检与交付契约留在本 Skill；模块怎么锁定、下载、校验和发布见 [`references/modules.md`](references/modules.md)。

## 总 · 开工（MANDATORY）

### Step 0: 解析运行环境
- 使用环境中的 `SKILL_DIR`；没有时从当前 Skill 上下文推断安装目录。
- 先验证 `$SKILL_DIR/scripts/media_probe.py`、`timeline_check.py`、`audio_qc.py`、`check_opening_still.py`、`subtitle_gate.py`、`profile_store.py` 与 `iteration_plan.py` 是否存在；叙事片多曲配乐另验证 `bgm_tracks.py`、`validate_cues.py`、`smr_check.py`、`score_mix.py`、`intelligibility.py`、`cut_metrics.py`。
- 再验证 media workflow、edit manifest、audio mix、cover/title、delivery contract 与 [`references/iteration-performance.md`](references/iteration-performance.md)；Screen Studio / Remotion 项目还要读取 [`references/screen-studio-remotion-qc.md`](references/screen-studio-remotion-qc.md)。
- 片型模块由 `scripts/load_module.py` 按 `modules.json` 加载，选定片型前不下载任何模块；实录精剪的补充读物见 [`references/styles/footage.md`](references/styles/footage.md)「先按素材分支」。
- 视频检查或渲染需要 `ffprobe` 与 `ffmpeg`。发布或 `platform-ready` 且没有已批准封面时，新图是必需项：立即启动封面分支。
- 永远不覆盖源视频、源音频或原字幕；输出先落到独立的 `deliverables` 或用户指定目录。
- `.screenstudio` 是只读源工程包：不得原地改写 `project.json`、`recording/*.m4s`、transcript 或事件文件。

手工运行脚本时：

```bash
export SKILL_DIR="/path/to/lov-video-studio"
```

每次调用都解析 `context.profile`。若用户明确提出要长期保留的剪辑原则、音频偏好或品牌事实，调用 `scripts/profile_store.py record` 并带 `--confirm`，随后简短报告保存路径。

### Step 1: 明确输入与成片目标
如果工作区混有多期素材、根级 `work` / `output` 或不明归属的旧成片，先按 [`references/project-workspace.md`](references/project-workspace.md) 做只读盘点，再移动文件。
默认结构是**顶层按期、每期内按生命周期分层**；不要在“全部按期”和“全部按媒介”之间二选一。
移动后必须更新工程代码、交付报告与质检 JSON 里的旧路径，并对现有成片做可读/解码回读。

记录以下事实，不替用户臆造内容：

1. 源视频、补充片段、原声轨、BGM、截图和已有封面。产品创意验证可从一句设想起步，记录产品现状、目标用户和要观察的行为，无需样机、官网或实拍。
2. 目标平台、画幅、预期时长、受众、发布标题、封面文案和字幕是否需要烧录或平台 CC。
3. 必须保留的证据段，尤其是最终结果播放、真实声音、状态回读或失败反馈。
4. 交付文件：Remotion Studio 主预览、批准后的归档母版、平台成片、封面、剪辑清单、音频/编码质检报告，以及可选的发布交接信息；只有需要 Subtitle Edit 修正字幕时，才增加审校 MKV + 外置 SRT。

目标包含发布或 `platform-ready` 时默认 `cover_required=true`；复用匹配当前平台且已批准的封面，否则在标题钩子与素材稳定后并行生成。仅预览任务可暂缓；只有用户明确不要才记 `waived-by-user`。这与 `opening_still=false` 相互独立。

跨平台任务默认以视频号为首个 production target：先制作、渲染并完整质检 9:16、1080×1920、
30fps、H.264、AAC 48kHz 竖版，首发前按 [`references/delivery-contract.md`](references/delivery-contract.md)「发布前隐私扫描」扫完编码成片（检测器逐帧、人工联系表 ≥ 5 fps）；
达到 `platform-ready` 后先核对交付约定，把“按约定派生”与“复用现有版本”连同工时交作者选，再从同一锁定时间轴派生并质检
B 站 16:9、1920×1080 横版（见 [`references/platform-variants.md`](references/platform-variants.md)）。两个全片渲染默认顺序执行，只有短窗 benchmark 证明并行能缩短总墙钟时才并行。两个画幅共用场景代码时的双画幅自检、已发布画幅静帧门禁与音频原样复制，见 platform-variants「同一条时间线，只换画面与版式」。
已发布版本发现瑕疵时按 delivery-contract 同节告知作者、给选项。明确请求或 Profile 有其他设置时，以当前请求为准。

### Step 1.5: 读取相邻能力与交接边界
先看 `references/skill-composition.md`，判断是否需要可选交接：

- 章节条：交给 `lov-video-chapter`，输入为已确认的成品或字幕，输出为章节项目/透明层。
- 学习字幕：交给 `lov-subtitle-freedom-skill`，输入为成片或原字幕，输出为保持原时间轴的 SRT/ASS。
- 视频号封面：发现 `lov-channels-cover` 时优先交接；未发现则用当前图像能力、`lov-image-creator` 或项目 Remotion `Cover` composition 生成实际槽位图片，不得跳过。
- 通用配图或其他平台封面：交给 `lov-image-creator` 或当前图像能力，输入为封面方向 JSON 或文字 brief，输出为 PNG/可编辑 HTML。
- 视频来源获取：交给 `lov-media-fetch` / `lov-media-crawler`（平台旧视频先只解析元信息，作者同意再下载），本地社交缓存原图交给 `lov-wdb-cli`，输出为经过核验的本地素材；云端转写可交 `lov-voice2srt`，上传与计费先向作者说明。
- 按指定平台发布：发现 `lov-media-publisher` 且作者要求发布时交接，输入为 `subtitle_status=approved`（无旁白片为 `not-applicable`）、`delivery_status=platform-ready`、`cover_status=approved` 的平台成片与交付报告，按各平台的授权和确认偏好执行，输出为发布状态与列表回读证据；未发现则停在 `platform-ready`、不启动交接（`publish_status` 保持 `not-requested`），作者要求过发布时在报告里写明「未发现发布能力」并给出安装命令 `npx lovstudio skills add media-publisher -g -y`。
本 Skill 负责最终成片的编辑判断、音频完整性和交付门禁；可选下游不得替代这些验收。

### 选片型并加载模块

Step 1 记下素材与成片目标后，按下表选片型。片型的剪法归各自的文档或模块；本 Skill 的开工和收尾对所有片型都适用。

| 片型 | 什么时候选 | 素材 → 成片 | 走哪里 |
| --- | --- | --- | --- |
| 口播短片 | 一个人对着镜头讲一个观点、一个工具或一条资讯 | 一个主题 → 上素材下出镜的竖版短片 | 模块 `koubo` |
| 采访短片 | 一场采访剪成约 4 分钟内的竖版；多人饭局、沙龙、群访要按人组织 | 采访或饭局实录 → 2–4 分钟竖版 | 模块 `interview`；按人组织用 `group-interview` |
| 实录精剪 | 录屏、Screen Studio 源工程、整场课程切片、Vlog 与旅行、访谈长片、第一人称讲解片；参观一家公司，替对方剪宣传短片；实测一款产品 | 长录屏、整场课程、全景与手机素材 → 横竖双版成片与封面 | 内置，读 [`references/styles/footage.md`](references/styles/footage.md)；参观公司加载模块 `visit`，产品实测加载 `review` |
| 动态设计 | 没有实拍：编年、地图巡游、图鉴、工序、尺度；三维产品片质感；一张人像画成傅里叶线条 | 一个主题或一张人像 → 带旁白与配乐的动态设计短片 | 模块 `motion`；三维用 `3d-motion`；人像用 `fourier-portrait` |
| 励志纪录 | 讲一个人或一支团队真实的倒下与起来；用公开的档案影像和当事人原话做人物片或编年回顾 | 真实经历与授权素材 → 有节奏、有出处的励志短片 | 模块 `motivational`；按参考片实测节奏排节拍或给成片做节奏体检用 `motivational-rhythm`；人物片与编年回顾用 `documentary` |
| 产品宣传片 | 介绍一个产品、发布新品、验证想法或精剪商单 | 按目标展示一次决策或多种成果 → 可用入口 | 新做介绍或发布片先读[单产品介绍片](references/styles/product-story.md)，接[Seko 制作流程](references/styles/seko-native.md)。概念验证、定稿商单见下 |
| 风格复刻 | 学一位博主的剪法，讲自己的内容 | 博主的公开作品，加上自己的选题或录像 → 风格包、剪辑计划与竖版成片 | 模块 `cloner` |

先看目的。用户想看一套工具的能力范围时，走[作品集式介绍](references/styles/product-story.md#作品集式介绍)。已有具体产品，想让人看懂并开始使用，默认走内置的单产品介绍片，包括开发者工具、服务、硬件与 App。它也适用于已有实拍或产品早已上线的情况。只精剪原片、按定稿做口播商单或指定官网片模板时用 `promo`。验证设想走[产品创意验证](references/styles/product-concept.md)。指定 Seko 时走原生画布。只要文案、另选工具、只做本地或只交画布时按指定范围执行。单凭“产品”“AI 视频”或“没素材”不能触发。其他需求按以下顺序判断。

1. 素材是一场多人饭局、沙龙或群访的实录时，不管请求里有没有片型词，先读 [`references/routes/group-interview-media-creator.md`](references/routes/group-interview-media-creator.md)：按人组织（一条串起全员，或每位嘉宾各一条）走 `group-interview`；按话题切独立片段留在实录精剪的 independent-clips。作者后续问「有些人是不是漏了」「每个人单独一条」时回到这一步。
2. 一场采访：竖版 4 分钟内走 `interview`；横版深度访谈、访谈长片、访谈纪录片留在实录精剪（narrative-vlog「访谈长片」），见 [`references/routes/interview-media-creator.md`](references/routes/interview-media-creator.md)。
3. 没有实拍、靠设计讲主题的片子走动态设计，见 [`references/routes/motion-media-creator.md`](references/routes/motion-media-creator.md)。
4. 参观完一家公司，替对方剪宣传短片：加载 `visit`，见 [`references/routes/visit-media-creator.md`](references/routes/visit-media-creator.md)。单产品介绍按内置流程做，已有宣传片剪辑走 `promo`；探店要讲好坏，留在实录精剪。
5. 上手用过别人的产品，要讲好坏：加载 `review`，见 [`references/routes/review-media-creator.md`](references/routes/review-media-creator.md)。介绍用途和上手方法走单产品介绍片，定稿商单走 `promo`。
6. 讲一个公众人物，或回顾一段反复发生的历史，画面和声音主要来自公开的档案影像与当事人的原话：加载 `documentary`，见 [`references/routes/documentary-media-creator.md`](references/routes/documentary-media-creator.md)。讲自己或自己团队的倒下与起来、素材是自己拍的或对方授权的，走 `motivational`。
7. 一条片子跨两类时按成片目标选主片型（宣传片里的口播由 `promo` 自己调用 `koubo`）。表里对不上、或两类都说得通时，只问作者一个问题：成片要像哪一条片子。

单产品介绍、产品创意验证和常规实录精剪直接读随包文档。需要模块的流程（含参观公司、产品实测）先运行：

```bash
python3 "$SKILL_DIR/scripts/load_module.py" load <模块>
```

- 宿主已经装了同名 Skill（`~/.agents/skills/`、`~/.claude/skills/`、`~/.codex/skills/`，或 `LOV_SKILLS_DIRS` 列出的目录）就直接用它；否则按 `modules.json` 锁定的版本下载，SHA-256 对得上才解包，依赖的模块（品牌片尾、品牌门禁、口播、采访等）一并就绪。下载源依次是 lovstudio.cn、lovstudio.ai、Supabase Storage；缓存在 `~/.cache/lovstudio/media-creator/modules`（`LOV_MODULE_CACHE` 可改），之后同一版本不再联网。
- 成功时完整读取输出里的 `skill_md`，按它的流程做这一片型；它写的 `$SKILL_DIR` 指输出的 `env.SKILL_DIR`，它调用的本 Skill 脚本和兄弟模块已改成本机实际位置。
- `status: error` 时把 `error.stage` 和尝试过的源告诉作者，不凭片型名自己编剪法：`download` 多半是网络，稍后重试或用 `--source` 指定可用镜像；`resolve` 是模块名写错，用 `list` 查。
- `python3 "$SKILL_DIR/scripts/load_module.py" list` 列出全部片型、模块与本机状态（installed / cached / remote）。

模块管这一类片子的叙事结构、版式、节奏和片型门禁；混音母带、双画幅、媒体质检、交付状态和片尾归本 Skill 的收尾。两边写法不同时，片型规则以模块为准，状态字段与发布门禁以本 Skill 为准。

## 分 · 片型

- **实录精剪（内置）**：完整读取 [`references/styles/footage.md`](references/styles/footage.md)，按其中 Step 2–5 做扫描与剪辑清单、叙事与封面、剪辑与配乐、Studio 预览和字幕门禁，再回到下方收尾。参观公司的片子先按加载出的 `visit` 模块做，产品实测先按 `review` 做，剪片那一步它们会带回这里。
- **单产品介绍与发布**　完整读取[单产品介绍片](references/styles/product-story.md)。先分清要讲一次具体使用，还是要展示多种成品。综合工具做总览时走多案例作品集，按真实素材、剪辑选择和结果逐段展示，再核对使用入口，再写逐字稿与分镜。以 `goal: launch` 进入下方原生流程。要成片时做完演示、上手引导、横竖重排与编码文件核对。开发者片默认英文旁白、英文画面、上英下简中双语字幕。创作者署名仅放在末镜，服从产品片约定和共享片尾开关。此流程优先于通用片尾默认值。
- **Seko 原生画布与创意验证**　先读[原生工作流](references/styles/seko-native.md)，验证需求时另读[产品创意验证](references/styles/product-concept.md)。用户提到瑞哥那、验证产品创意或产品发布片时，由 Agent 理清场景，备好脚本和原型，运行 `seko_workflow.mjs`。在 Seko 左侧复用主体与场景，横排分镜、纵排同镜版本，核对引用和入选行，再将选片送入原生编辑器。只交画布时不进入成片门禁。需要成片时继续按用户目标制作，再走收尾。
- **模块流程**：按加载出的模块 `SKILL.md` 做到它的成片、封面和交付报告；模块自己的质检照做，同时满足下方收尾的共同门禁。`documentary` 自己不渲染：按它的流程走到时间线检查通过，审片版和正式版用本 Skill 的工程与脚本出（作者项目里已有工程时用作者的），再回到下方收尾。

## 总 · 收尾（所有片型）

每个片型做完都回到这里。以下两条对所有片型都适用：

- 片尾默认用所有视频 Skill 共用的作者品牌片尾（`lov-logo-sting` 的 media end，配置只在共享 Profile `preferences.video_outro` 登记一次；作者 2026-11-17 定为统一模板）：成片、切片、审校版都接在最后，不再问要不要；只有作者明确说本片不要片尾时才省略，宿主没装时报出安装命令。`python3 "$HOME/.agents/skills/lov-logo-sting/scripts/media_end.py" make --out work/sting --fps <本片 fps>` 生成规格、帧表、音效与 `outro.json`，有配乐时加本片拍点网格（`--beats`，三笔落在拍上）；Remotion 挂 `<LogoSting>` Sequence（`intro` 取 `outro.json`），非 Remotion 管线用 `render_sting.py` 取回 clip 拼到片尾。主预览仍只挂一条最终混音：`sting.wav` 按 `outro.json` 的增益（默认 0.40）在起点帧并进母带前的混音，片尾下不垫配乐，Sequence 不传 `audioSrc`；没有母带前混音入口时用同一脚本的 `mix` 子命令。混音、响度与真峰质检仍归本 Skill，加入后整条母带连同 AAC 编码成片重测（≤ −3 dBTP）；观测实例：参考成片以 0.95 增益加入后编码成片一度超过 0 dBFS，改用 0.40 增益与 −3 dBTP 上限后通过。宿主没装 `lov-logo-sting` 时先运行 `python3 "$SKILL_DIR/scripts/load_module.py" load logo-sting`，用输出的 `env.SKILL_DIR` 代替文中的 `$HOME/.agents/skills/lov-logo-sting`。

### Step 6: 做媒体与音频质检
```bash
python3 "$SKILL_DIR/scripts/media_probe.py" \
  --input REVIEW_OR_APPROVED_OUTPUT \
  --output DELIVERABLE_DIR/final-probe.json \
  --pretty

python3 "$SKILL_DIR/scripts/audio_qc.py" \
  --input REVIEW_OR_APPROVED_OUTPUT \
  --output DELIVERABLE_DIR/audio-qc.json \
  --pretty

ffmpeg -v error -i REVIEW_OR_APPROVED_OUTPUT -f null -
```

逐项回看开头、每张章标题卡、每个关键切点、最终结果连续播放和结尾。至少确认：章标题概括实际内容、
黑幕卡没有切进一句话、卡片之后音画与字幕同步、最终段仍有声音、BGM 没盖住人声、画面没有非设计黑帧
或意外静帧、上传弹窗没有占据主体、正式封面缩略图仍能读出主题。封面必须打开实际图片目视检查；
`spec.json`、生成日志、文件名和 `cover-brief.md` 都不能替代看图。审校版还要确认 MKV 中恰有一个默认
SubRip 字幕轨，并回抽与外置 SRT 逐条一致。目标响度参考 `-16 LUFS-I ±1.5`，True Peak 控制在
`-1 dBFS` 以下；实际值以报告为准。口播加配乐、留有纯配乐段的片子，母带用静态增益加峰值限制器，不用会退回动态模式的 `loudnorm`；单条音乐床的录屏不受此限，见 [`references/audio-mix.md`](references/audio-mix.md)「通用线性母带」。

最终 MP4 / MKV 另抽覆盖实际开场策略、`camera-full`、画中画、并排和收尾的代表帧联系表，确认脸部主体、
裁切与 `object-position` 正确，无胡须或额头异常局部；证据必须来自编码文件，不来自 Studio / DOM。

做了开场静帧时另外抽出第一帧目视确认，**不能以脚本退出码 0 代替看图**：

```bash
ffmpeg -y -v error -i REVIEW_OR_APPROVED_OUTPUT -vframes 1 DELIVERABLE_DIR/first-frame.png
```

看三件事：标题组完整没被裁掉、四边没有黑条、首帧到正片的切换不突兀。另外确认音频
没有整体前移——首帧那一段应当是静音，正片第一句话的位置与 `body.mp4` 里一致。

### Step 7: 交付与发布交接
持续栏目中，交付物落到本期 `deliverables/`，过程文件落到本期 `work/`，原始素材留在
本期 `sources/`；跨两期以上复用的背景、字体说明或栏目级模板才提升到根级 `shared/`。
报告优先写相对本期目录的路径，避免工作区改名或迁移后证据链接整体失效。

按 [`references/delivery-contract.md`](references/delivery-contract.md) 生成交付报告，分别写清：

- `render_status`：成片是否导出且通过解码与参数检查；
- `subtitle_status`：`awaiting-review` / `approved` / `not-applicable`（无旁白、无对白）；只有用户确认后才能写 `approved`；
- `delivery_status`：是否仍被字幕批准门禁阻塞，或已经 `platform-ready`；
- `audio_status`：原声、BGM、响度和峰值是否通过；
- `creative_status`：标题、封面、叙事和证据段是否完成；
- `publish_status`：是否交给发布 Skill、是否已发布、是否有线上回读。

产品创意验证另列 `validation_status`。成片、发布成功都不能证明需求，收到目标用户的可核对反馈后才按事先写下的标准复盘。

“审校版已渲染”“字幕已批准”“平台文件已生成”“已上传”“已发布”“已回读”是六个不同状态。只有出现真实平台回读证据时，才把 `publish_status` 写成 `published`。

发布型交付另外记录 `cover_status`：`missing` / `brief-only` / `rendered` / `approved`。
`creative_status=passed` 只能与 `cover_status=approved` 同时出现；`rendered` 仅表示图片已生成，
还没有完成尺寸、安全区、四边条带和目视检查。用户明确表示本期不要封面时才可记
`cover_status=waived-by-user`，不得由执行者自行豁免。

做了开场静帧时，`creative_status` 另外记三项，因为它们决定了这版成片还能不能改那一帧：

| 字段 | 内容 |
| --- | --- |
| `opening_still` | `true` |
| `opening_still_source` | 静帧图的文件路径与版本号 |
| `opening_still_fit` | `match` / `crop:<裁掉比例>` / `pad`，以及停留秒数 |

写清一条前提：**这版成片的第一帧绑定了这一版静帧图**，换图必须重渲染。静帧与封面是两个文件，应共用同一套视觉语言，否则观众在列表页看到的封面和点开后的第一帧像两个来源。
## Dependencies

- Seko 原生画布依赖 Node.js 18+、ego-browser、网络与 Seko 登录状态。授权和生成积分按平台提示核对。其余本地剪辑不依赖 Seko。
- Python 3.8+ 标准库；`PyYAML` 用于 Skill 结构验证；叙事片配乐门禁与混音需要 `numpy`，可懂度门禁另需 `mlx-whisper` 或 `openai-whisper`，优先用已有的持久 venv 运行（见 audio-mix「运行环境」）。
- FFmpeg 与 FFprobe 用于视频解码、转码、帧提取和音频质检。
- 片型模块首次使用时需要联网下载（每个约 35–340 KB），之后走本机缓存；各模块自己的依赖（Node/Remotion、Whisper 等）在模块的 `compatibility` 里写明。
- 单产品介绍片的二维码抽检选用 OpenCV，时长与音轨检查仅需 FFmpeg 和 FFprobe。
- 可选 Pillow、Playwright 或图像生成能力，用于新封面资产；已有封面时不强制安装。
- Screen Studio 源工程工作流需要 Node.js 与 Remotion；Remotion 只读取工作区代理轨，不修改源工程包。可选的字幕、章节和媒体发布 Skill 只通过交付文件交接，不是本 Skill 的安装依赖；`npx lovstudio skills add video-studio` 会用 frontmatter 的 `dependencies:` 提示可选的 `lov-media-publisher` 与 `lov-logo-sting`，加 `--with-deps` 才安装，`npx skills add` 路径不读此项。
