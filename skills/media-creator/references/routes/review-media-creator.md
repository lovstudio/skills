# 路由：产品实测 → `lov-review-media-creator`

真用过一款产品，把录屏剪成有好有坏的短片。判断和核对归片型 Skill `lov-review-media-creator`（展示名「产品实测片 · Hands-on Review」）：
测什么，哪些话能说，哪些要剪掉，发布那天价格还对不对。剪辑、配乐、字幕、质检和交付仍用本 Skill 的实录精剪。

- 判别：主角是别人的产品，作者自己上手用过，片子替观众试 → 走这里。还没录、想知道该录什么，也走这里。
- 触发：「我刚录了一段某产品的体验，帮我剪成短片」；「我想实测一下这个工具，先告诉我该录什么」。
- 输入：产品名、和产品方的关系，体验录屏（MP4 或 `.screenstudio`）；还没录时只要产品名。
- 输出：还没录时一页实测单；录好后是审片版、字幕和封面，加一份实测账本，最多三件要作者定的事；状态按 [`delivery-contract.md`](../delivery-contract.md)。
  片子有原声，`subtitle_status` 只能经 `awaiting-review` 到 `approved`。
- 门禁：它的 `review_check.py check` 退出码为 0 才能交审，查片里的数字、用时、花费、价格和说满的话；发布当天加 `--publish` 再查一次。媒体与音频门禁仍按本 Skill 收尾。
- 默认：原声、真实录屏、出镜缩成左下角的小圆、不配念稿的开头。
- 不适用：介绍产品与上手方法（[单产品介绍片](../styles/product-story.md)），定稿商单（`lov-promo-media-creator`）；替一家公司说话（`lov-visit-media-creator`）；没用过、只谈看法（`lov-koubo-media-creator`）；
  教人一步步操作的录屏、探店（本 Skill 实录精剪）。
