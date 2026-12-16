# 实录精剪 · Video Studio 内置片型

> SKILL.md「选片型并加载模块」选中实录精剪后完整读取。开工（Step 0、Step 1、Step 1.5）已在 SKILL.md 完成；
> 本文件是 Step 2–5：扫描、剪辑清单、叙事与封面、剪辑与配乐、Studio 预览和字幕门禁；做完回到 SKILL.md「总 · 收尾」的 Step 6–7。
> 文中的 `$SKILL_DIR` 是 Video Studio 根目录，链接相对本文件。

## 先按素材分支

**先按素材和成片目标分支。** 整场课程、活动或多人分享要独立切片时，执行 [`references/independent-clips.md`](../independent-clips.md) 与 `scripts/clip_batch.py`：全片取舍 → 精确区间 → 字幕复核 → 连续混音 → 锁定 → 批量包装 → 实际 MP4 验收。
**课程、对谈类录屏默认交两种形态（作者 2026-11-26 定）**：一条整篇 16:9 成片发视频号、B 站、YouTube（视频号另需 3:4 封面），加一组按问题拆的 16:9 切片发小红书、抖音（作者 2026-11-27 把视频号从切片改到整篇）；两种形态共用同一份转写、术语表和打码数据，整篇不拿切片拼接，切片也不从整篇成片二次裁剪。只做了一种形态时交付报告写明缺哪一种，不让发布端拿另一种顶替。该分支不强制系列编号、章节卡、官网卡或片尾资源页；全片增强可交给 `lov-media-preprocessor` 并复用其已验证 handoff，不重复提亮。已有明确全自动审校授权时，记录真实代理审核与依据后继续，不能写成用户逐条听审；发布授权与平台回读仍交给发布能力。其他录屏/Screen Studio 流程按以下步骤执行。

**实测一款产品的片子**先加载 `review` 模块（`python3 "$SKILL_DIR/scripts/load_module.py" load review`），按它的 `SKILL.md` 做：定立场、定任务、记账、脱敏都在动刀之前；到剪片那一步再回到本文件。判别见 [`references/routes/review-media-creator.md`](../routes/review-media-creator.md)。

**参观公司、替对方说话的片子**先加载 `visit` 模块（`python3 "$SKILL_DIR/scripts/load_module.py" load visit`），按它的 `SKILL.md` 做：定主角、分素材、列出处都在动刀之前；到剪片那一步再回到本文件。已经剪完、对方提了意见的，也从它的「按意见改」接着做。判别见 [`references/routes/visit-media-creator.md`](../routes/visit-media-creator.md)。

开工时按题材补读（Step 0 已验证文件存在）：

- 持续栏目或已有多期素材时，另外验证并读取 `$SKILL_DIR/references/project-workspace.md`；Vlog / 旅行 / 纪录 / 访谈长片等叙事片读 [`references/narrative-vlog.md`](../narrative-vlog.md)（一场采访剪成一条约 4 分钟以内的竖版短片时按 [`references/routes/interview-media-creator.md`](../routes/interview-media-creator.md) 交给 `lov-interview-media-creator`），素材多、跨设备、跨多天的长片另读 [`references/review-page.md`](../review-page.md)；作者第一人称讲产品或 Skill、引用已发布成片的讲解片读 [`references/explainer-film.md`](../explainer-film.md)；含 360 素材读 [`references/360-reframe.md`](../360-reframe.md)，派生第二个平台画幅读 [`references/platform-variants.md`](../platform-variants.md)，Remotion / FFmpeg / ASR 管线踩坑见 [`references/remotion-pipeline-pitfalls.md`](../remotion-pipeline-pitfalls.md)。

## Screen Studio 源工程是一等输入

输入是 `.screenstudio` 时，不先压成一个扁平 MP4。先只读解析 `project.json`、`recording-markers.json`、
`transcripts/`、`recording/channel-*-*.m4s`、`mouseclicks-*.json` 与 `keystrokes-*.json`，按 channel 重建：

- display：屏幕内容；
- webcam：独立摄像头，可逐段选全屏、右下角、侧栏、并排或隐藏；
- microphone：口播权威音轨；
- system-audio：系统反馈与演示原声；
- pointer/events：鼠标位置、点击与快捷键，用于 Remotion 的聚焦、缩放和提示动画。

先把工程事实写入 source manifest，再生成工作区内的可重建代理轨；源工程包保持原位。任何 channel 缺失、近乎静音、时间戳异常或事件不完整都要记为源素材事实，不用其他轨伪造。

**这是系列片的第 N 期（N>1）时，先读 [`references/platform-variants.md`](../platform-variants.md)，
再读前一期留下的工程代码。** 那份文件是每期都要过的成片标准（开场策略、片尾资源卡、
章节进度条、字幕位置、气口处理、重点词、配乐同源、响度口径）。复用前一期的版式常量、
进度条实现；BGM 不沿用前一期，按本期内容重新选用或生成（见 Step 4 第 6 条）；**早期程序合成 BGM 已废弃**，不得 import 前作的配乐合成器。
不做这一步的后果是可预期的：只做「删空档 + 烧字幕」就交付，会被判为粗糙初剪，然后整期重做。
默认 `opening_still=false`：封面独立制作并与渲染并行，不再询问。只有用户主动要求视频内静态
首帧时，才将 `opening_still=true` 写入运行记录，并在渲染前确认同画幅素材与适配方式。

## 开场静帧：默认跳过，仅在用户主动要求时启用

**封面和开场静帧是两个交付物，不是同一张图的两种用法。** 视频号把它们分给了不同场景：
封面服务主页九宫格与分享卡片（2026-08-17 实测创建页只有一个槽，标签「个人主页和分享
卡片(3:4)」），视频画面服务信息流全屏播放（竖版普遍 1080×1920）。平台本就不期待两者
同比例。
封面默认是**并列交付物**，应与渲染并行，互不阻塞。但用户要求「开头停一下再进
正片」时，那一帧变成**渲染的前置条件**——它就是成片的第一帧，没定稿就没法渲染，改它
等于重渲染。
默认不询问并直接跳过；用户主动提出后再记录选择：

| 用户选择 | 后果 |
| --- | --- |
| 未主动要求开场静帧（默认） | 封面只做卡片，可与渲染并行，改封面不重渲染；不询问 |
| 要 | 需另做一张与成片同画幅的图，先定稿；每次改它都要重渲染 |

把 3:4 封面直接当 9:16 首帧要裁掉左右 25%，标题组必然被切到。这不是工具缺一个比例档，
而是**拿错了素材**——`lov-channels-cover` 只负责封面，不该为此长出 9:16 档。三条路，
按代价从低到高：

1. 另做一张与成片同画幅的开场静帧，与封面共用视觉语言但各自适配安全区；
2. 接受裁切，但裁完必须目视确认标题组完整，并把裁掉的比例写进交付报告；
3. 放弃开场静帧，只交封面（默认，多数情况下是对的——封面已经承担了让人停下来的职责）。

**不要在本 Skill 里用 scale/pad 硬凑**：补边或拉伸会毁掉第一印象，而且渲染完才看得出来。

### Step 2: 扫描素材并建立编辑清单
先运行：

```bash
python3 "$SKILL_DIR/scripts/media_probe.py" \
  --input SOURCE_VIDEO \
  --output WORK_DIR/source-probe.json \
  --pretty
```

读取时长、分辨率、帧率、编码、音频声道、采样率和字幕流。长录屏先按真实内容找出“结果/承诺、问题、关键操作、证据、最终结果”几个节点，再写入 [`references/edit-manifest.md`](../edit-manifest.md) 所定义的 EDL；不要按固定时长机械切段。

`.screenstudio` 不能把目录直接传给 `media_probe.py`：先为 EDL 命中区间建立只随源素材失效的低码率代理分片，
再逐轨 probe，并校验它们的起点、终点和时钟一致。麦克风编辑必须先解码为 48kHz PCM/WAV，随后从
PCM 样本级寻址；禁止在每个片段上对 AAC/M4S 做 input-side seek，它会把切点吸附到压缩包边界，
造成口水词重新出现、完整词被截断或说话卡顿。

#### 口水词、重说与口误门禁

先做保留语气的逐字转写，再识别独立的“啊 / 呃 / 嗯 / 额 / 那个”、未完成起句、同词回滚和
“说错后立刻重说”的修正。只删不承载语义的部分；若一个音节同时可能是完整词的首尾，默认保留，
直到相邻 PCM 片段和句义都证明可以删除。每个微切点至少检查：

1. 前段结尾是完整词或自然停顿；
2. 后段开头没有残留填充音，也没有丢失完整词；
3. 拼接后的短窗逐字转写不再出现重复起句；
4. 长窗 ASR 若与两个相邻短窗冲突，以可听原声和短窗证据为准，避免把模型幻觉当成口误。

```bash
python3 "$SKILL_DIR/scripts/timeline_check.py" \
  --input WORK_DIR/edit-manifest.json \
  --duration SOURCE_DURATION \
  --output WORK_DIR/timeline-check.json \
  --pretty
```

上传弹窗、等待、卡住的文件选择器等低信息段应被压缩到能交代状态的长度；若它们遮挡了真实结果，直接跳过。为最终结果和原声设置 `protected_audio: true`，后续所有剪辑与混音都不得误删。

#### Step 2.5: 先规划本轮失效范围

每轮先更新 `iteration-current.json` 的 `draft / locked / approved` 阶段和八类 revision token，再运行
`iteration_plan.py plan`。只执行 `run`，复用 `skip`，尊重 `blocked`；字幕、布局、BGM、平台或封面微调
不得重建无关媒体。状态格式与失效矩阵见 [`references/iteration-performance.md`](../iteration-performance.md)。

### Step 3: 设计叙事、标题与封面
阅读 [`references/media-workflow.md`](../media-workflow.md) 与 [`references/cover-and-title.md`](../cover-and-title.md)：

- 主角是工作流解决的实际问题，以及“终于跑通”的证据；工具名称只在确实帮助理解时出现。
- 保留信息差和悬念，但不虚构速度、权限、成功率或发布状态；“一键”“秒发”“完全自动”只有在有对应证据时才能使用。
- 用户给出封面主标题时原样尊重；封面只保留这个钩子与系列标识，不再补解释型副标题或泄底说明。片名优先级：用户逐字给定的片名 > 改编来源（已发表文章）的标题 > brief 主题句（「主题《…》」默认是创作方向，首次交付列为待确认）；改编作品封面先用作者已公开选用的图，征求意见时直接发 2–3 张图并排，见 [`references/cover-and-title.md`](../cover-and-title.md)「改编作品与叙事片封面」。
- 封面需要人物时优先复用用户指定或 Profile/品牌资产中已确认的职业照；录屏摄像头抽帧只作回退，
  且必须避开表情整理、半闭眼和口型中的帧。屏幕截图是可选辅助层，不为信息量强行加入。
- 系列标识遵循版式模板并进入手机安全区，活跃度低于主标题；满宽底条可轻斜，但栏目文字保持
  稳定字体与基线。主标题可按语义异字号破调，但须保持 Z 形阅读顺序，缩小后仍一眼读清。
- 章节标题必须从该段真实口播、画面与结果证据中归纳，并在分幕数据里保留一句命名依据；
  不用“参与开源”“共创风格”这类过程词代替该幕真正讲的“背景”“自定义 Prompt”等主题。
- 避免模板化的 AI 句式、空泛的“重新定义效率”和过量大字。封面优先展示状态、界面证据或前后对照。
- 剪辑节奏先服务理解，再服务刺激；成果段出现后，隐藏解释性字幕和多余顶栏，让真实画面与原声完成收束。
- 访谈长片、纪录片被要求「从专业导演角度策划」，或一版被判「不像一部片子」时，先按 narrative-vlog「访谈长片：先写导演阐述，再动刀」写阐述，获批后再重剪；一场采访剪成约 4 分钟以内的竖版短片时，按 [`references/routes/interview-media-creator.md`](../routes/interview-media-creator.md) 交给片型 Skill 写阐述；任何片子都不以「对话之后」「先看结果」「尾声」这类解释性元字卡开场，成果「提前」只做冷开场里的闪前，完整揭晓放在兑现点。

#### 开场先判别，再走自动或用户覆盖两条路径
先审计清理后的原始开场，不默认加 Highlights 或片名卡。把决定写入 manifest 的 `opening`：
1. **自动判别（默认 `strategy=auto`）**：第一句或第一个完整意群已经直接抛出具体问题、结果、冲突或代价，且没有试讲、寒暄或必要铺垫时，解析为 `direct`。从第一句有效语音开始，问题说清前不插 Highlights、片名卡或特效字幕；需要方向感时，只在完整问题后插短的 `post_problem_title`。短视频更偏向这条路径。原开场偏泛、铺垫长，且后文存在更强闭环时，才解析为 `highlights`，使用 2–4 个完整短句。
2. **用户覆盖**：用户可显式设为 `direct` / `highlights`，并独立开关、改写或移动问题后标题。当前请求优先于 Profile 与自动判断；记录 `resolved_strategy`、`decision_origin` 和 `decision_reason`。
走 `highlights` 时按语义与声学显著性选 6–15 秒闭环。SRT cue 只作**语义锚点，不是剪点**；用 PCM 保留完整词头和句尾，并对渲染片段跑短窗 ASR 与首尾试听；完整门禁见 QC reference。
封面走 `lov-channels-cover` 时，标题钩子由那个 Skill 的门禁判定；走回退路径时沿用同一标题、系列与事实约束。本 Skill 负责**封面声称的事实与成片是否一致**——封面上的数字、平台状态、结果承诺必须在片子里真的出现过。标题钩子与人像/界面素材稳定后即并行出图，不等发布交接才补。Step 1.5 选了要开场静帧时，那张图
必须在进入 Step 5 之前定稿。

**`cover-brief.md` 只是计划，不是封面交付。** 一旦目标包含发布或 `platform-ready`，必须拿到
当前平台实际槽位需要的 PNG/JPEG，并逐张核对尺寸、四边条带、安全区和目视构图；只有 brief、
prompt、方向稿或生成脚本时，`creative_status` 仍是 `blocked-on-cover-render`。不得因为视频、
字幕和文案都已通过，就把缺封面的交付写成完成。

### Step 4: 编辑画面并保护关键原声

系列片在这一步逐条对照 [`references/platform-variants.md`](../platform-variants.md) 的硬性清单；
以下是通用部分。

**节奏：气口不是重点，死气才是。** 用户说「剪掉语气词」时，真正拖节奏的通常不是那些词。
实测账目（EP.02）：语气词 + 句尾拖音合计 9.0s，而没人说话、屏幕也没动的段落有 216s。
所以停顿检测要用 **10ms 粒度扫整条包络**，不要只枚举「≥1.2s 的大空档」。处置分两类：
静止停顿剪到 0.14s（章节交界留 0.40s），**有画面动作的停顿抽帧不删**——演示片删掉就断了。

拼接密度上去之后（几百处人声拼接），淡入淡出要跟着缩短到 ~6ms，30ms 的斜坡会磨掉短句的
首尾辅音；前提是每个切点已吸附到附近最静的 10ms 窗口。

1. 先按 EDL 做粗剪，再做一次连贯性检查；转场、加速和裁切都要服务信息密度。
2. 上传弹窗只保留必要的进入、选择和完成信号；卡顿段短暂呈现即可，不让等待成为视频主体。
3. BGM 是氛围层，不是主角。有人声、点击反馈或最终视频播放时，降低 BGM；成果段需要听清原声时可暂时只保留原声（叙事片按 6a 保持配乐连续）。
4. BGM 采用淡入淡出和 ducking，避免循环接缝、突兀起音与尾部截断。具体滤镜和参数见 [`references/audio-mix.md`](../audio-mix.md)。
5. 若源素材本身没有可用原声，标记这一事实，不用 BGM 冒充真实反馈。
6. **BGM 每条按内容重新选用或生成，不固定同一首**：先从本片内容写一句音乐简报（节奏、情绪、能量曲线、是否纯器乐、在哪个画面收住），再从作者曲库或已授权曲库重新选曲，或用 AI 音乐模型按简报生成 2–3 个候选，挑一首并写明理由；不默认沿用上一期或任何固定曲目，作者点名或要求系列主题曲时才复用。前作的手写程序合成器、`make_music.py` 或同类生成脚本仍然废弃；选曲与生成都不可用时报告缺口并给候选，记录 `audio_status=blocked-on-bgm-source`，不静默回退到固定曲目。来源、授权或生成方式与费用写进报告，做法见 [`references/audio-mix.md`](../audio-mix.md)「按内容选曲或生成」。
6a. **Vlog、旅行、纪录、宣传等叙事片按多曲配乐处理**：用户给的曲库整体可用，不按其顺口点名的几首收窄；作者点名的曲目先按其建议位置试，按章节与当时的真实心境混合多首，每条 cue 写明叙事理由。配乐默认从头连到尾、一首放到下一首接手，口播只压低不停歌（叙事片不适用上文第 3 条与 audio-mix「基本策略」的暂时静音），静默只给作者要求的段落，交付前扫音乐 stem 上 2 秒以上的断档；同语种歌词默认不压对白，只有作者明确点名该曲垫对白或明确说不为口播停歌时有条件放行，cue 上用 `lyric_override` 记理由与作者原话，放行句按组求 CER 均值对比纯人声底线、逐句只排抽听顺序；字卡下默认避开歌词；人声与音乐不必互斥，按时刻选 clear / blend / feature，段落过渡留足气口；以场景为单位、少换曲，agent 自发的修改只做减法，用 `cut_metrics.py` 量碎片化。字卡、照片、口播剪点与人物口径见 [`references/narrative-vlog.md`](../narrative-vlog.md)。
   `validate_cues.py --preset narrative`、`smr_check.py`、`intelligibility.py` 三道防听不清的客观门禁（数值是校准参考；人声做过分离、降噪或增强时 `intelligibility.py` 加 `--source` 对比未处理源）与 `score_mix.py` 线性母带（`-3 dBTP`）见 [`references/audio-mix.md`](../audio-mix.md) 的「叙事片多曲配乐」。
6b. **片中念到的重点产品要做 research 再贴回画面，自研产品优先**（检索 → 官网 → 提炼当前定位
   → 截 hero/品牌资产 → 画中画按 overlay-cards 的读速停留，上限约 5.5 秒）。流程、位置怎么量、以及 `$ego-browser` 的坑见 [`references/pip-research.md`](../pip-research.md)。
7. **重点词强调要设上限**：同一个词有次数上限、每行最多一处、半数句子都出现的高频词不进表；配套音效按「每 N 秒最多一次」稀释。满屏都是重点等于没有重点。
8. **系列长视频的章节卡服从开场策略**：知识传播类推荐 1.8–2.4s，显示“第 N 章 + 语义标题”；卡片必须落在口播句界或 EDL 片段边界，期间暂停人声，可延续低声配乐和轻转场声。`highlights`
   路径可把第一章卡放在总片名卡之后；`direct` 路径可跳过第一章卡，避免打断已成立的开场，后续章卡照常。
   插卡会改变后续字幕与章节时间码，必须由同一映射函数累计偏移。
9. **字卡、信息卡、悬浮提示和人名条按 [`references/overlay-cards.md`](../overlay-cards.md)**：入场跟着触发句，读完就走，不跨到下一句；交代背景用压暗 + 居中大字并配音效，手机外放要听得到；渲染前跑 `scripts/card_timing.py`。**默认三件事**：超过约 3 分钟的成片加顶部分幕进度条（series-template 第 4/4c 条，纪录片也适用）；有现场人声做人声清理：采访、对谈默认只留对话双方（人声分离 + 逐词门限，句间静音由配乐垫，不铺底噪），vlog、口播外录走谱门限降噪 + 人声链，拼接空隙铺不含人声、不循环的舒适噪声，采访只在作者要自然环境声时加（audio-mix「人声清理与环境底噪」）；出镜人物自然美颜（narrative-vlog「人物与隐私口径」），作者说不要时关闭并记进 Profile。

#### Screen Studio + Remotion 分阶段媒体架构

`draft` 按 EDL 懒生成 source-scoped 低码率代理分片，不预转完整长源轨；字幕、布局和卡片只更新上层数据。
`locked` 后才按 EDL 生成等长的 display、webcam、microphone、system-audio 连续母版；Remotion 每轨
只挂一个连续媒体元素。`approved` 后才跑平台终版。长任务前先跑接缝、视觉或音频 canary，失败即停在局部。

本期口播明显偏慢时，默认从 1.08×–1.15× 试剪并保持原音高；以句子可懂、辅音不损失和演示动作仍可跟上为门禁。横版锁定后用同一数据时间轴派生竖版，不另复制剪辑事实。

**口播变速不得通过重采样实现。** `resample` / `resample_poly` 会同时改变时长和音高；对白与真实系统声只用 FFmpeg `atempo` / Rubber Band 等保音高 time-stretch，并按 `output_frames × samples_per_frame` 锁定样本数。验收要与 1.0× 源声 A/B，响度报告不能替代音高听感。

竖版安全区按最终发布容器而非裸画布定义；视频号 1080×1920 首轮预留顶部约 160px 并以真机截图校准，章节栏、正文舞台和调试框共用一份常量，详见 [`references/screen-studio-remotion-qc.md`](../screen-studio-remotion-qc.md)。
**BGM 永远最后挂载。** 先锁定画面、口播、系统声、字幕与章节，再把本片按内容选定或生成的 BGM
扩展为一条与最终时间轴
等长、无缝交叉淡化的连续音乐床，最后在 Remotion 根层只挂一次并全局 ducking。不得让 BGM 跟着 EDL
逐片段裁切、重复 mount 或在转场处重启。手写程序合成器是已废弃路径；选曲与生成来源都不可用时，
记录 `audio_status=blocked-on-bgm-source` 并给候选，不回退到固定曲目。

Remotion 同时负责按开场策略启用的动画标题、章节进度条、摄像头 B-roll 布局、可视化解释、专业字幕、转场、横竖版和封面 Composition。动画必须由 `useCurrentFrame()` 等时间轴驱动，不使用运行时 CSS 动画；最终时长、fps 和画幅由数据/Composition 注册统一计算。

### Step 5: 以 Studio 为主预览；按阶段升级证据

`draft` 先启动或复用 Studio，以代理、当前 EDL/字幕/布局和预览混音快速审片；只跑本轮受影响的
局部 canary，不等待最终连续母版、最终混音、全片 ASR 或全轨完整解码。`locked` 后才切换到连续母版
与最终混音，执行完整解码、全片 ASR、关键帧和响度检查。`approved` 后才渲染平台文件并做全量 QC。
Remotion Studio 始终是画面、节奏、声音和字幕的主预览；MKV 只用于 Subtitle Edit 字幕交接。作者在线审片时由主 agent 直接改剪辑表、只重渲变动镜头并推进 Studio，不默认启动多 agent 各出一版再评审的长工作流、不每轮渲染预览；交链接前确认服务在跑且加载的是本轮数据（见 [`references/iteration-performance.md`](../iteration-performance.md)「作者在线快速迭代」）。
完整矩阵见 [`references/screen-studio-remotion-qc.md`](../screen-studio-remotion-qc.md)。

**Studio 通过不等于最终编码画面通过。** `OffthreadVideo` 预览可为 `<video>`、终版为 `<img>`；样式应落
稳定 wrapper 或同时覆盖 `video, img`。终版须从**编码成片本身**抽摄像头代表帧联系表；详见 QC reference。

**锁定后的主预览音频不得重新拼原始 stems。** 画面与对白锁定、BGM ducking 和整体响度处理完成后，先生成
一条最终混音；主 Studio Composition 只挂载这一条，并与批准母版的音频同源或从中 stream copy。
`microphone`、`system-audio` 与独立 BGM 轨只保留作诊断，不得同时留在主预览里重复混音。验收须
记录最终混音的 SHA-256、LUFS-I、dBTP，并在 Studio 组件树确认只有一个音频实例。

字幕存在时先在 Studio 中预览；需要作者用 Subtitle Edit 修正时才执行两道字幕门。批准前不生成
平台 MP4，也不把文件称为最终成片。作者返回 SRT 后，必须在不覆盖作者文件的前提下将其同步回
Remotion 字幕数据，刷新现有 Studio 并复核字幕、画面和声音。

#### Step 5A: 生成无旁白硬字幕的画面母版

使用 FFmpeg 统一重编码一次，避免多次有损导出。片名卡、章标题卡、章节条、身份块和非字幕图形可以留在
画面中；需要作者校对的旁白字幕不得烧入这一版。常用画面母版参数：

```bash
ffmpeg -y -hide_banner \
  -i SOURCE_VIDEO \
  -vf "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:black,fps=30" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p \
  -an WORK_DIR/video-master-no-subs.mp4
```

若涉及多段画面、原声与 BGM，使用 `filter_complex` 显式映射视频与音频；不要依赖默认流选择。源素材保持原位。

#### Step 5B: 按需封装 Subtitle Edit 字幕修正 MKV

只有需要 Subtitle Edit 修正字幕时，才把无旁白硬字幕的画面母版、最终音频和成片时间轴 SRT
封装为 MKV，同时把同一份 SRT 单独放在
`deliverables/`。Subtitle Edit 可直接打开 MKV；外置 SRT 让作者无需抽轨就能校对。两者的
SHA-256 必须同时写入报告。这个 MKV 是字幕修正交换件，不是 Remotion 主预览，也不用于画面审片。

```bash
python3 "$SKILL_DIR/scripts/subtitle_gate.py" review \
  --video WORK_DIR/video-master-no-subs.mp4 \
  --audio WORK_DIR/audio-master.wav \
  --srt DELIVERABLE_DIR/review-v0.1.srt \
  --output DELIVERABLE_DIR/review-v0.1.mkv \
  --report DELIVERABLE_DIR/subtitle-review.json
```

此时只能记录：

```yaml
render_status: review-ready
subtitle_status: awaiting-review
delivery_status: blocked-on-subtitle-approval
```

不得生成或交接平台 MP4，不得写 `final`、`approved` 或 `publish-ready`。用户可以在 Subtitle Edit
中改文字、断句和时间码；保存后的 UTF-8 SRT 是后续唯一权威字幕源。

**作者所有权门禁（强制）**：审校 MKV/SRT 一旦交给作者，就成为不可变的作者输入。自动化不得再向
同一路径导出字幕，也不得从 transcript、旧 timeline 或 ASR 结果重建并覆盖它；重跑审校包装必须换
新的 review 版本号。作者校对后如果又插入章标题卡、片头或删改 EDL，必须把作者 SRT 通过显式时间
映射迁移到新时间轴，输出新的 approved SRT，并报告迁移前后文字是否逐字保留。禁止用重新转写替代迁移。

#### Step 5C: 字幕批准后封装归档母版与平台文件

只有用户明确确认字幕通过后，才运行批准门禁：

```bash
python3 "$SKILL_DIR/scripts/subtitle_gate.py" approve \
  --review DELIVERABLE_DIR/review-v0.1.mkv \
  --srt DELIVERABLE_DIR/subs-approved-v0.2.srt \
  --expect-edits \
  --output DELIVERABLE_DIR/master-v0.2.mkv \
  --report DELIVERABLE_DIR/subtitle-approved.json
```

用户明确说“字幕已经改过”时，`--expect-edits` 是必选项：若批准 SRT 与审校 MKV 内嵌字幕逐条完全
相同，门禁必须失败，先查 Subtitle Edit 自动备份或作者保存路径，不得把相同文件复制成 `approved`。
批准报告必须记录 review MKV、approved SRT 的路径、mtime、SHA-256、条数和
`changed_from_review`；有时间轴迁移时还要附迁移报告。即使作者只改了断句或时间码，也属于有效差异。

脚本验证 UTF-8、时间码、正时长、顺序、无重叠、成片边界和内嵌字幕回抽一致性，并以 stream copy
替换字幕轨；视频和音频不再有损编码。`master.mkv` 是归档母版，不自动等于平台上传文件。

平台容器每次以当前上传界面为准。默认策略：

- B 站即使允许 MKV，也优先交 H.264/AAC MP4：直接交渲染出的原码率 H.264/AAC MP4，不为码率二次压制；并把批准 SRT 作为平台 CC 字幕上传；如果用户要求字幕始终可见，则从无字幕画面母版烧录一次。
- 微信视频号优先交 H.264/AAC MP4；平台没有明确承诺保留 MKV 内嵌字幕轨时，使用批准 SRT 烧录的 MP4；视频码率按平台建议 ≤ 10 Mbps 一次出（CRF + maxrate 约 9M + `+faststart`，见 platform-variants），不等上传预检再重压。
- 只需要换容器且视频/音频已是 H.264/AAC 时使用 `-c copy -movflags +faststart`，不要把 MKV 再转码一次；只有烧字幕才重编码视频。

平台“接受 MKV”不等于“保留 MKV 里的字幕轨”。报告必须分别记录容器支持证据、字幕交付方式
（`embedded` / `platform-cc` / `burned-in`；`subtitle_status=not-applicable` 时为 `none`）和验证日期。有字幕时每个派生平台文件还必须记录
`subtitle_source_sha256`，并与本次 approved SRT 的 SHA-256 相同；视频号烧录版须从最终文件抽取
至少三张命中作者修改点的实帧，目视确认修改文字和字幕样式后才可交给发布 Skill。

#### 开场静帧：先判画幅，再渲染

Step 1.5 选了要开场静帧时，渲染前必须跑一次只读判定，**不要直接 `-loop 1` 拼上去**：

```bash
# --still 传的是与成片同画幅的静帧图，不是主页卡片用的 3:4 封面
python3 "$SKILL_DIR/scripts/check_opening_still.py" \
  --still DELIVERABLE_DIR/opening-still-1080x1920.png \
  --video WORK_DIR/body.mp4 \
  --hold 1.5 --json
```

画幅一致时它返回 `ok: true` 和可直接执行的 `ffmpeg_command`。画幅不一致时**默认退出码 1**，
必须由你显式选一条路：`--allow-crop`（裁掉画面边缘）或 `--allow-pad`（首帧带黑边）。
这个门禁的意义是把「裁掉多少」变成一个写进交付报告的决定，而不是渲染几分钟之后才
从画面里发现。裁切损失超过 12% 或需要放大超过 1.05x 时它会另外告警——此时标题组
很可能已经被切到，裁完必须目视确认第一帧，不能只看退出码。

音频侧要垫一段与首帧等长的静音，否则 `concat` 之后整条声画会前移，成果段的原声会
和画面错开；脚本给出的命令已经包含 `anullsrc`。成片无音轨时改成 `-an` 并删掉音频链。

首帧停留默认 1.5s，低于 0.6s 会告警：观众来不及读完标题，等于白留一帧。
