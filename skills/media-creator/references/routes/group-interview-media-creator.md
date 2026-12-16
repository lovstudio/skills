# 路由：群访短片 → `lov-group-interview-media-creator`

一场多人饭局、沙龙或群访的实录，按人组织成一条串起全员的竖版主片，可再给每位嘉宾各出一条单人短片，风格判断归片型 Skill
`lov-group-interview-media-creator`（展示名「群访短片 · Group Interview Short」）；本 Skill 只承担共享的音频母带、双画幅、媒体质检与交付契约，
片型 Skill 原地调用本 Skill 的 `bgm_tracks.py`、`validate_cues.py`、`smr_check.py`、`score_mix.py`、`card_timing.py`、`audio_qc.py`、`intelligibility.py`，并把 `assets/overlay-cards/BeatCard.tsx` 克隆进工程。

- 判别：按人组织（每个人都要出现，或每人一条）走这里；按话题或传播价值选片段走 [`independent-clips.md`](../independent-clips.md)；主体只有一位被访者走
  `lov-interview-media-creator`（多家媒体围访一个人也算，见 [`interview-media-creator.md`](interview-media-creator.md)）。请求里没有片型词时（“短视频”“剪一下”这类泛称不算），先看文件和请求：
  多条竖拍长录像、现场合影、作者点名两位及以上嘉宾或群聊；再看录像：三位及以上出镜人轮流发言；或作者提到「有些人是不是漏了」「每个人单独一条」。命中就走这里；两种读法都说得通时只问一句「要串起所有人，还是挑最有传播价值的几段」。
- 接手已交过的一版：作者看了别的流程剪的片子说「有些人漏了」时是补人，不是重做。片型 Skill 的 Step 1–4 照做，普查和禁用区间要覆盖旧选段，认可的选段按源秒迁进主片 EDL 作骨架，只为漏掉的人找候选。
- 素材是横拍时片型 Skill 不支持：告诉作者，作者同意后走 independent-clips，并说明它没有全员覆盖和逐人门禁，不再交回片型 Skill。
- 未发现 `lov-group-interview-media-creator` 时：告诉作者这一片型需要它，并给安装命令 `npx lovstudio skills add group-interview-media-creator -g -y`；作者同意后才改走 independent-clips，并说明它没有全员覆盖和逐人门禁。
- 多人整场按交付形态分：要剪映草稿、选题卡或无人值守批量出片 → `lov-roundtable-clip`；要逐条精包装、可直接发布的独立切片 → 本 Skill 的
  [`independent-clips.md`](../independent-clips.md)；要一条主片串起全员，或每位嘉宾各一条 → 这里。
- 触发：手机竖拍的多人实录（轮流拿麦自我介绍、桌上接话），要做成可发布的视频号主片，或给嘉宾各出一条愿意自己转发的短片。
- 输入：实录录像（全程静音的录像只作 B-roll）；现场照片与合影；聊天记录里的要求（可选 `lov-wdb-cli`）；Profile 里的官方 Logo 与栏目名。
- 输出：9:16 1080×1920 主片平台成片；每位嘉宾一条单人片（先交审阅版，要发时再出平台版并逐条过隐私扫描）；3:4 封面（栏目名做招牌，见
  [`cover-and-title.md`](../cover-and-title.md)「栏目、饭局、活动类封面」）；每条一份批准字幕；逐人约束表、耳听清单、嘉宾确认清单与交付报告；
  状态按 [`delivery-contract.md`](../delivery-contract.md)，主片与单人片分开记。片子有对白，`subtitle_status` 只能经 `awaiting-review` 到 `approved`。
- 必问：出镜名单与每人的要求先从聊天记录查，查不到问作者一次；付费 AI 配乐先说明单价。单人片默认只发主片并说清楚，发布确认时一次问全。
- 默认：全员都要出场；主片不设时长上限；不分章，不用提问卡与说话人标签，必要时写成字幕「名字：台词」；30fps、9:16；母带 −16 LUFS / −3 dBTP；出镜人物自然美颜。
- 不适用：一位被访者的采访短片（`lov-interview-media-creator`）；按话题切多条（见上方按交付形态分）；一个人主讲的课程或分享（independent-clips）；
  Vlog、旅行、纪录片（narrative-vlog）；活动前的策划与主持问题（`lov-event-curator`）；招聘群面（`interview-designer`）。
