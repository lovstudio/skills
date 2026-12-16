# 输出契约

完整文章包位于 `output/articles/<slug>/`。`slug` 使用 ASCII lowercase kebab-case。

## 必需文件

```text
article.md
article-manifest.json
sources.md
cover/art-master.png
cover/wechat-cover-wide.png
cover/wechat-cover-wide.jpg
cover/cover-manifest.json
quality-report.json
```

分享封面是平台必需项，上面的文件每篇都要有。`cover/art-master.png` 是未叠 Logo 的封面底图，素材可以是艺术作品、照片、截图或品牌字标底图。

Profile 的 `opening_hero_enabled` 开启（默认）时还必须有：

```text
cover/article-opening-4x3.png
cover/article-opening-4x3.jpg
```

`cover_note_enabled` 开启（默认）时，品牌化完整版本还必须在结论与品牌尾注之间包含且仅包含一种封面说明：真实作品使用“本期封面”，生成式底图使用“封面 Prompt”。来源、权利或实际 Prompt 必须能回到本次封面制作记录。关闭时正文不写这一节。

`repost` 管线另外输出：

```text
source-page.html
source-content.html
source-text.txt
source-meta.json
source-assets/
edition-manifest.json
repost-audit.json
```

其中 `edition-manifest.json` 至少记录来源 URL、来源账号、冻结正文散列、来源图片数、`copyrightMode: reprint` 与新增区块。远端 HTML 和 publication receipt 不属于本地创建完成条件。

`article.md` 引用的本地正文图片必须按原相对路径复制进文章包，默认放在包内 `figures/`，例如 `figures/retention.svg`。构建器拒绝不存在、包含 `..` 或使用本机绝对路径的图片；远程图片保留给下游获取与上传流程处理。

## article-manifest.json

必需字段：

- `schema`: `lovstudio/wechat-article-package/v2`
- `title`, `slug`, `excerpt`, `author`, `language`
- `article_path`
- `opening_image`：`enabled` 与 `decided_by`，记录正文首图是否开启及决定来源（`cli`、`profile:…` 引用或 `default`）
- `opening_image_path`：首图开启时为 `cover/article-opening-4x3.jpg`，关闭时为空字符串
- `cover_note`：`enabled` 与 `decided_by`，记录封面说明是否开启及决定来源
- `wide_cover_path`
- `read_original_url`
- `source_items`
- `body_image_paths`：已复制进包内的本地正文图片相对路径
- `body_figures`：正文配图判定，含 `decision`（`required` / `not-required`）、`reason` 与 `count`；`undecided` 表示配图环节未执行，属于缺陷
- `brand.name`, `brand.logo_source`, `brand.site`
- `created_at`

可选 `editorial_review` 按[改稿核对](editorial-brief.md)保存本篇的模式、逐字保护片段数、问题数和绑定正文、标题、摘要的 SHA-256。原始约束不随包分发。旧包无此项时继续自动判断。

本地 Profile 路径、密钥、Cookie、未公开账号标识和内部工作备注不得进入 manifest。

`article-manifest.json` 必须分开记录 `brand` 与 `publication`。`cover-manifest.json` 必须将 `publication.logo_variant` 记录为 `horizontal-lockup`、`publication.logo_color` 记录为 `white`，并记录宽高比与白色像素比例；私有 Logo 文件路径只以 Profile 引用表示。首图关闭时，`cover-manifest.json` 的 `opening` 只记录 `enabled: false` 与 `decided_by`。

`quality-report.json` 的 `policy` 记录验证时两个开关的取值与来源。早于这两项记录的旧包没有 `opening_image` 与 `cover_note`，验证时按 Profile 解析。

## sources.md

每项来源记录标题、URL 或公开仓库路径、版本或检查日期、在文章中支持的结论。私人研究路径只用于当前任务，不写入公开 sources。

## 状态

- `pending_validation`：文章与视觉文件已生成，尚未通过本地质量门；这是内部过渡状态。
- `prepared`：本地文章包完整并通过质量门。
- `draft_created`：下游发布 Skill 已在公众号远端草稿箱回读到 `media_id`。
- `published`：下游发布 Skill 已查询到公开文章标识或 URL。

本 Skill 默认只报告 `prepared`，不能把本地生成写成已进入草稿箱或已发布。

## Writing review

文章包另含 `writing-review.json`，来自 `lov-human-writing` 篇章审读校验器，schema 为
`lov-human-writing/discourse-gate/v1`，必须 accepted 且 input_sha256 对应最终 article.md。
该文件记录审读者、逐段决定与理由，不包含私有路径；全文修改后重新生成。旧包缺少
记录时须补做语义审读再验收，不能自动填一份通过报告。
