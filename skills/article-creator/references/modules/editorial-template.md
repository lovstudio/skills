# 文章装帧 · Article Layout

把写好的内容变成结构稳定、可继续进入视觉与发布环节的公众号文章包。固定的是语义位置和交付字段，不是每篇文章都长得一样。

## Triggers

### Activate when

- “给这篇文章套上统一的公众号模板。”
- “补齐摘要、来源、延伸阅读和品牌尾注。”
- “Package this draft as a WeChat article with metadata.”

### Do not activate when

- 输入仍是一堆未整理材料；先交给 `lov-article-writing`。
- 只需要生成图片；交给 `lov-cover-package`。
- 要把文章写进微信后台；交给下游 Operator 或 Publisher。

## Template contract

文章按实际内容核对以下组件。为原创稿装配时保留已选的阅读顺序。

1. canonical 源文件中的唯一一级标题；发布到微信时仅写入平台标题字段，正文默认隐藏；
2. `cover/article-opening-4x3.jpg` 横向正文首图；Profile 的 `opening_hero_enabled` 为 `false` 时省略；
3. 开篇可直接进入事情本身；
4. 正文需要分节时才用 H2/H3；短记无须补标题或目录。需要目录时由 Lovpen 生成；
5. 结论可收在最后一个问题的回答里，不强加独立章节；
6. 真实存在的代码、原文、博客或延伸阅读，核验入口可以在前文；
7. 封面说明（“本期封面”或“封面 Prompt”）；Profile 的 `cover_note_enabled` 为 `false` 时省略；
8. 稳定品牌尾注。

没有真实链接时删掉对应组件，不写“敬请期待”占位。`publication`、`brand` 和 `products` 必须在 manifest 中分开，不能把品牌官网冒充原文地址。

## Workflow

1. 读取 主目录 `references/article-template.md` 与 `references/output-contract.md`。
2. 确认标题、摘要、作者、slug、发布主体、来源和 `read_original_url`。
3. 首图开启（默认）时，在一级标题之后、导语之前插入独立的 `4:3` 正文首图；已有正确引用时不得重复插入。首图关闭时不插入，旧稿里留下的首图引用一并删掉。封面说明关闭时同样删掉旧稿里的“本期封面”或“封面 Prompt”一节。
4. 保留正文原有论证层级，只修复模板位置、重复标题和缺失元数据。忠实整理或作者要求沿用章节时，逐一查看原始章节标记，核实编号和命名，不凭内容大意猜测。原创稿未指定沿用结构时，不把资料目录加回正文。
5. 将正文中穿插的来源、参考资料和引申链接统一降级为小字斜体资料注；多项资料逐项
   分行或分点，不挤成一段，也不集中堆到文末。主要行动入口单独保留，不与资料链接
   混排。
6. 运行 主目录 `scripts/build_article_package.py` 建立 `article.md`、manifest 与 `sources.md`，并把正文引用的本地图片按原相对路径复制进包内。脚本读取 Profile 的 `opening_hero_enabled` 与 `cover_note_enabled`，首图关闭时不注入首图，并把两个开关的取值和来源写进 manifest；单篇要偏离 Profile 时传 `--opening-hero on|off`、`--cover-note on|off`。
7. 有逐字保留要求、导语设问或实测记录时按[改稿核对](../editorial-brief.md)传 `--editorial-brief`。配图回写与局改后沿用同一份约束。检查包里没有私有路径、内部核对文件或未解析占位符。

## Acceptance

- `article.md` 只有一个 H1；首图开启时首图位于 H1 与第一个 H2 之间，首图关闭时正文没有首图引用。
- manifest 的 `opening_image` 与 `cover_note` 如实记录两个开关；首图关闭时 `opening_image_path` 为空。
- manifest 能区分文章、品牌、产品、来源与发布状态。
- `read_original_url` 只在真实线上版本存在时填写。
- 装配后为 `pending_validation`，验收通过后才是 `prepared`。本地生成不冒充“已进草稿箱”或“已发布”。
- 包内路径均为可迁移的相对路径。
- 指定保留的章节已与来源逐一核对。短记没有被装配流程强行分节。

## Dependencies

Python 3.9+ for the Kit packaging script. No sibling Skill dependency.
