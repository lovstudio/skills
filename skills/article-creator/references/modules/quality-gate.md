# 文章验收 · Article Quality Gate

确认文章包不仅“生成了”，而且在内容、模板、品牌、图片和状态上真的能交付。自动校验处理确定性规则，人工审阅处理事实与品味。

## Triggers

### Activate when

- “验收这套公众号文章和封面。”
- “只检查，不要改文章。”
- “Review this WeChat article package before publishing.”

### Do not activate when

- 输入仍是主题或资料，尚未形成文章包；先执行 `full` 管线。
- 用户明确要求发布；本模块只能验收，不能代替外部发布授权。
- 只检查一个普通 Markdown 文件且没有公众号结构要求；使用普通文档审查能力。

## Workflow

1. 读取 主目录 `references/quality-gate.md` 与 `references/output-contract.md`。
2. 运行 `scripts/validate_article_package.py --package PACKAGE --json`。
3. 人工核对关键数字、引语、链接、第一人称、标题承诺与正文证据。
4. 只保留标题与开头 300 字做 cold-reader test；若必须依赖聊天或旧稿才能理解，直接
   判为内容失败，不得用其他指标抵消。
5. 按[实测写作与证据边界](../field-test-writing.md)核对主张。实测回查条件、执行者、答案和限制，数据调研查样本与口径，正式评分榜单才核对完整 Prompt、评分示例及复现材料。混合稿逐项审。
6. 人工回读分享封面：焦点、Logo、裁切、文字污染与缩略图；首图开启时同样回读 `4:3` 正文首图和手机首屏。先看报告的 `policy`，确认首图与封面说明两个开关的取值和来源。
7. 核对平台标题、H1、H2/H3 与 TOC 的职责没有混淆；目录由最终 HTML 根据章节生成，
   canonical Markdown 没有重复写死一份呈现型 TOC。
8. `audit` 管线只报告；`full`、`rewrite`、`visual` 管线发现问题后修复并重跑。
9. 只有机器规则与人工语义检查都通过，才把结果标记为 `prepared`。

## Machine checks

- 必需文件与 JSON schema 可读。
- `article.md` 唯一 H1；`opening_hero_enabled` 开启（默认）时 `4:3` 正文首图位于开头区域，关闭时不要求首图文件、manifest 路径和正文引用。
- 标题、摘要、状态和相对路径满足输出契约。
- 分享封面的尺寸、比例、文件散列与 manifest 一致；首图开启时正文首图同样核对。
- 首图与封面说明两个开关按命令行、文章 manifest 记录、Profile records、共享 preferences、默认开启的顺序解析，结果写进报告的 `policy`；已关闭的区块仍出现在正文时给出警告。
- 有 `editorial_review` 时按[改稿核对](../editorial-brief.md)验证正文、标题、摘要仍与核对时相同。正式评分榜单另查方法章节顺序和 Prompt 原文块。
- 包内不泄露 `/Users/...`、`C:\\Users\\...` 等私有绝对路径，公开文本不含 `wxid_` 微信账号标识。
- 正文没有重复出现的整句（10 个字符以上；标题、代码、表格和图片除外）。
- 强调只用加粗，正文不含 `==高亮==`、`<mark>` 或底色内联样式。表格分组底色除外，样式表单独审查渲染结果。
- 相邻媒体之间可见文字过少时给出密度警告：中位数低于 60 字，或连续 3 处少于 40 字。

## Human checks

- 对照作者原文逐字核查，回读引子每个问题和所在章节。核对每轮参与者、控制条件、耗时与费用口径，有明确证据才写能力归因。图表就近可读，原位核对音视频与使用范围。
- 关键结论有材料支持，推断被明确标出。
- 文风像真实作者，而不是统一腔调的 AI 说明书。
- 标题、摘要、开头与结论承诺一致。
- H2/H3 形成清楚的认知推进；同级标题按同一轴区分，没有用人物属性或虚假先后替代本质。
- 目标读者无需知道旧稿、用户反馈或 Agent 工作过程，开头的所有指代都有可见先行词。
- 母品牌与发布主体分开，加标时 Logo 为发布主体官方白色横向 lockup，产品和延伸链接不冒充品牌。
- 分享封面适合消息列表；首图开启时 `4:3` 正文首图适合文章第一屏，二者角色独立且视觉语言一致。
- `cover_note_enabled` 开启时，结论与品牌尾注之间只有一种封面说明且与实际素材一致；关闭时正文没有这一节。
- `cover_art_policy.artwork` 为 `false` 时，分享封面没有用艺术作品或绘画感底图，素材与 `share_cover_source` 或当次确认的结果一致。
- 叙事与招募长文：图都跟在点名它的段落后面，讲到经历的图里看得到作者本人，成就和数字有原始来源截图；有密度警告时逐处确认是有意安排。

## Dependencies

Python 3.9+ and Pillow 10+. The module validates artifacts and does not publish them.

机器规则同时校验 `writing-review.json` 的正文散列与已完成的逐段语义审读。
记录必须由 `lov-human-writing` 工作流产生，不能由文章构建器默认填入通过状态。
