# 路由：参观公司 → `lov-visit-media-creator`

参观完一家公司，替对方剪一条讲理念的竖版短片。判断和核对归片型 Skill `lov-visit-media-creator`（展示名「企业探访片 · Company Visit Film」）：
谁是主角，哪些素材能用，画面上的名字、理念和数字从哪里来，对方审片后怎么改。剪辑、配乐、字幕、质检和交付仍用本 Skill 的实录精剪。

- 判别：主角是别人的公司，素材是参观时拍的照片、录像和讲解录音，片子替对方说话 → 走这里。作者同时要「讲他们厉害」和「讲我们怎么逛的」，也走这里。
- 触发：「今天参观了一家公司，帮他们剪条宣传短片」；「对方看完探访片，说 50 秒那段不要」。
- 输入：照片或录像、讲解录音、公司名，以及至少一样对方自己的材料（展板、演示屏、官网）；可选对方在微信里的意见（`lov-wdb-cowork`，只读）。
- 输出：9:16 审片版、字幕和封面，一张出处表，最多三件要作者定的事；状态按 [`delivery-contract.md`](../delivery-contract.md)。片子有讲解原声，
  `subtitle_status` 只能经 `awaiting-review` 到 `approved`。
- 门禁：它的 `visit_check.py check` 退出码为 0 才能交审，查片名、名字、理念、数字、缩写和片名底下的画面。媒体与音频门禁仍按本 Skill 收尾。
- 默认：两三分钟、竖版、一首配乐从头放到尾、画面上少写字。
- 不适用：宣传自己的产品（`lov-promo-media-creator`）；只采访一个人（`lov-interview-media-creator`）；自己的旅行和日常、要讲好坏的探店（本 Skill 实录精剪）；产品实测（`lov-review-media-creator`）；
  没有实拍素材（`lov-motion-media-creator`）。
