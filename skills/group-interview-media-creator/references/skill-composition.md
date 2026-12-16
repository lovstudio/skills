# Skill Group Composition

本 Skill 属于 `lov-film` 片型套件（约定见 `lov-motion-media-creator` 的 `references/suite.md`）。分流键是**按人组织**：每个人都要出现，或每人一条。人数和“饭局”这个词只是线索。

## Nearby Skills Inspected

| Skill | 输入 → 输出 | 关系 | 交接的产物 | 最终验收归谁 |
| --- | --- | --- | --- | --- |
| `lov-group-interview-media-creator`（本 Skill） | 一场多人实录的录像与照片、逐人要求 → 1 条主片、N 条单人片、N+1 份字幕、封面、逐人约束表、耳听清单、嘉宾确认清单、交付报告 | core atom | 自有：`casting/<人>.json`、`privacy.json`、`photo-privacy.json`、`clips/<人>.design.json`、EDL、时间线 | 全员覆盖、逐人约束、字幕与剪口、片内文字、封面事实、交付报告 |
| `lov-video-studio`（混音、门禁、共享规则） | `voice.json` + `cues.json` + `tracks.json` → `final-mix.wav`、`smr.json`、`cue-check.json`；`cards.json` + SRT → `card-timing.json` | core atom 的运行时依赖，写进 `depends_on`，原地调用不拷贝 | 上述 JSON 与 WAV；`assets/overlay-cards/BeatCard.tsx` 克隆进工程；规则文档 `overlay-cards`、`cover-and-title`、`audio-mix`、`delivery-contract` | 门禁定义、阈值、状态字段语义归它；跑门禁、解释结果、写报告归本 Skill |
| `lov-video-studio` independent-clips | 单个原片 + 全覆盖取舍计划 → 每条 `final.mp4`、封面、`delivery.json` | overlap，按组织单位分流 | 无 | 各管各的 |
| `lov-video-studio` narrative-vlog | Vlog、旅行、访谈长片 | overlap | 无 | 各管各的 |
| `lov-interview-media-creator` | 一位被访者的采访录像 → 1 条 2–4 分钟竖版 | 片型上 overlap，按被访主体数分流；另有**工具依赖**，见下 | 不交接文件。只原地调用与 EDL 无关的工具 | 各管各的 |
| `lov-roundtable-clip` | 单个长视频 → `analysis.json`、`topics.json`、剪映草稿或时间码 | overlap，按交付形态分流 | 无 | 选题理由归它；后期留给人工 |
| `lov-media-preprocessor` | 原始实录 → 增强分段、`creator-handoff.json` | upstream atom，可选 | 增强片段 + 原片时间映射。第一版不接，昏暗素材要用时再加 | 增强归它 |
| `lov-channels-cover` | 标题钩子、人像、背景 → 3:4、4:3 封面、`wall.png` | 只用整墙预览时是 downstream atom，可选；锁定版式和钩子公式 not composed（它明写饭局、活动回顾不走这两档，现场原话也过不了公式门禁） | `wall_preview.py` 的预览图 | 文案门禁用本 Skill 的 `copy_check.py`；封面事实、人脸、授权、目视归本 Skill |
| `lov-media-publisher` | 本地视频、文案、封面 → 字段回读、终稿确认、提交、列表回读 | downstream atom | 见 [publish-handoff.md](publish-handoff.md) | 账号、字段、提交、回读归它；状态写进报告归本 Skill |
| `lov-wdb-cli` | 本地微信数据 + 联系人或群 + 日期 → 聊天 JSONL、联系人、朋友圈 | upstream atom，可选 | 聊天导出留在 `work/`，不进交付；从中提取逐人约束表与期数依据 | 查询正确性归它；取哪些、怎么落实、路径和账号不外露归本 Skill |
| `lov-voice2srt` | 音视频 + 词库 → SRT、JSON | upstream atom，可选 | SRT/JSON。多人饭局录音上传第三方要先问作者，默认本地转写 | 时间轴合法归它；剪口与字幕批准归本 Skill |
| `lov-logo-sting` | 官方 Logo SVG、fps、拍点 → `spec.json`、`sting.wav`、Sequence | downstream atom，片尾可选 | Sequence 或 clip；`sting.wav` 并进母带前混音 | 动画与音效归它；整条混音、响度、真峰归本 Skill |
| `lov-branding-consistency` | 读者可见文字 → 受众、品牌角色、组件惯例的审阅结论 | core atom 的必需依赖 | 短标题、描述、片名卡、封面文字过一遍；字幕和人名条的原话不改写 | 文案判断归它；事实和原话归本 Skill |
| `lov-koubo-media-creator` | 主题 → 脚本、提词器、成片 | not composed：它先写脚本再拍，本 Skill 从实录里找结构 | 无 | 各管各的 |
| `lov-video-moments` | 视频 → 朋友圈照片 | not composed | 无 | 各管各的 |
| `lov-event-curator` | 嘉宾材料 → 活动策划案 | not composed：它在活动之前 | 无 | 各管各的 |
| `interview-designer` | 招聘面试设计 | not composed，只是“群面”这个词相近 | 无 | 各管各的 |

## Atomic Handoffs

1. 作者点名的联系人与群 → `lov-wdb-cli` 只读查询 → 聊天导出留在 `work/` → 逐人约束表（要求原话、来源、落实办法）。数据库路径、账号、表名不进交付。
2. 逐人约束表 → `privacy.json`、`photo-privacy.json`、`banned_terms`。构建时相交即报错。
3. 录像 → `lov-interview-media-creator` 的 `transcribe.py`，两个模型本地转写 → 素材目录 → 每人候选 → `roster.json` 全员对账。
4. 候选 → 主片 EDL；`clips/<人>.design.json` → `build_clips.py` → 单人 EDL。两者共用 `build_cut.py` 和同一个 Remotion 工程，一条时间线一个 Composition。
5. `voice.json` + `cues.json` + `tracks.json` → lov-video-studio 的脚本 → `final-mix.wav`、`smr.json`、`cue-check.json`。
6. 时间线 + EDL 的 `trigger` → `card_gate.py` → lov-video-studio 的 `card_timing.py` → `card-timing.json`。
7. 现场原话 → `copy_check.py` 查反转句和禁用词 → 招牌封面 → 270×360 缩略检查与隐私框检查。
8. 字幕批准、`platform-ready`、封面批准的成片 → `lov-media-publisher` → 列表回读 → 写回报告。主片和单人片的状态分开记。

## 以采访短片为底（0.2.0 起）

作者 2026-11-15：「group interview 应该 based on /lov-interview-media-creator，该有的细节应该都要有，类似组合」。所以片型语法以采访短片为基线（style-grammar 第 0 节），屏幕层按组合的方式接进来：

- 组件：`assets/starter/src/InterviewLayers.tsx` 移植自 lov-interview-media-creator 起步工程 0.9.1 的 `Caption`、`LocationTag`、`CalloutLayer`、`RefCard`、`BrollInsert`、`AlbumInsert`、`PhotoInsert`，文件头写明出处。采访短片的 `Film.tsx` 没有导出这些组件，所以没有原地引用；改样式时先改采访短片，再移植到这里，两类片子保持一个家族。唯一的差异是概念参考卡：作者 2026-11-15 要求「资料卡片应该使用画中画形式而非替换全屏画面」，本片型的 `ref` 画成压在说话人胸口的画中画，采访短片仍是整屏卡，两边要统一时先改采访短片。
- 偏好：读 `skills.lov-interview-media-creator.records`（`subtitles`、`question_card`、`concept_references`、`outro`），作者在采访短片里定过的不再问。
- 片尾：`setup_project.py` 从 lov-logo-sting 克隆 `LogoSting.tsx`（没装时写空组件）；`sting` 卡读它的 `spec.json`、`timing.json`，`sting.wav` 走卡片音效进最终混音。
- 仍然不调用采访短片依赖 EDL 的脚本（`build_timeline.py`、`decorate.py` 等）：两边 EDL 格式不同，群访的门禁（逐人隐私、全员对账）在本 Skill 的 `build_cut.py` 里。

## Overlap Decisions

- **不扩展 independent-clips。** 它按传播价值选片，没有全员覆盖的概念，`privacyMasks` 是逐条的固定坐标，CLI 把源规范化成 1920×1080。把“按人”和逐人约束塞进去，要改选片标准和计划格式。
- **不扩展 lov-interview-media-creator 的范围，但继承它的语法。** 它的范围是“一场采访 → 一条”，门禁和起步工程都假设一位被访者，所以多人片仍是独立 Skill。0.2.0 起本片型以它的语法为基线（见上一节）；首个案例作者不要的“接话 · 某人”标签仍然不用，提问卡不写标签，所以两者不冲突。时长不按它的 2–4 分钟，服从“每人一段完整内容”。
- **不扩展 lov-roundtable-clip。** 它是无人值守形态，后期明确留给人工；本 Skill 要交付到可发布。
- **单人片不交给 lov-interview-media-creator。** 观测 42–121 秒、不分章、无提问卡，不符合它的语法。
- **`build_cut.py`、`Film.tsx` 不能复用采访短片的。** 它的 `build_timeline.py` 只接受单一素材，没有照片段、叠化、插入镜头。两边 EDL 格式不同。

### 对 lov-interview-media-creator 的工具依赖

转写、配乐生成、人声判定、单帧坏帧扫描这几个工具已经存在于 lov-interview-media-creator，并且都不读 EDL，CLI 只吃通用文件：

`transcribe.py`、`gen_bgm.py`、`bgm_check.py`、`glitch_scan.py`，以及起步工程的 `render-stills.mjs`（比静帧用，建工程时克隆）。

取舍：

- 拷第三份（koubo 已有一份 `gen_bgm.py`）会漂移；不拷就多一条片型之间的运行时依赖。
- 选了原地调用，并写进 `depends_on`，因为这几个工具带账本、dry-run 和人声分离判定，比项目里的一次性脚本完整；配套 Skill 可以一起免费安装。
- **依赖只限这几个工具。** 依赖 EDL 格式的 `build_timeline.py`、`decorate.py`、`seam_check.py`、`check_timeline.py`、`music_plan.py` 不调用。`finalize_platform.py` 也不调用：它总会再编码一次，而实际发布、作者验收过的路径是画面只编码一次。
- 这是过渡做法，也改变了提炼时“不跨 Skill 调用”的初步结论：那条结论针对依赖 EDL 的脚本，这几个工具不依赖。它们应该提升到 lov-video-studio，到时候把调用路径换过去，并从 `depends_on` 移除。作者可以决定是否接受这条片型之间的依赖。

## Composition Decision

**Single Skill，不做 Kit。**

- 主片和单人片输入相同：同一份录像、转写、素材目录、每人候选、约束表。
- 实现上是一条流水线：`build_clips.py` 调同一个 `build_cut.py`，EDL 同一个 schema，时间线挂在同一个 Remotion 工程里。
- 隐私门禁只能有一份。拆成两个模块，禁用区间、照片框和禁用词就要跨模块同步，一处漏了就是出镜事故。
- 只要单人片时，全员名单、约束表、转写一样要做，是模式不是产品。

什么情况要重新判断：单人片开始接受主片以外的独立输入（比如嘉宾自己发来的素材为主），或它要作为独立产品单独售卖。
