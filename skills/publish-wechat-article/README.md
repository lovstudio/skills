# 公众号发布助手 · WeChat Publisher

![Version](https://img.shields.io/badge/version-0.14.0-CC785C)

微信公众号远端操作的唯一入口：读取或局部编辑已有草稿，也可从 Markdown、HTML 或纯文本创建草稿并通过统一网关回读核验。正式发布与草稿创建使用不同状态，只有微信返回公开文章标识时才报告已发布。

## 同步原草稿，保留原生播放器

改结尾时，先读原稿，只动核准段落，保存重载后逐项核对音频、视频和视频号的身份、顺序与位置。有媒体缺失时先定位原因，已有绑定的素材可按授权从素材库补回。整个流程默认停在草稿。

- [制作可播放的审稿页并转换到微信](references/article-media.md)
- [核对视频素材库，按授权上传新视频](references/video-library.md)
- [读取原稿，验证局部修改](references/draft-patch.md)
- [核对和恢复原生播放器](references/player-recovery.md)
- [按发布账号设置核对加标或无标封面](references/share-cover.md)

## 主要能力

- 按已审文件核对视频，在公众号后台选取推荐封面并保存素材。上传前核实文件与协议授权，保存后通过网关和后台交叉核对。图文内播放单独验收。

- 读取已有草稿；按 mutation plan 做最小修改，保存重载后比较 before/after 状态
- 预检标题、作者、摘要、封面、正文与图片限制
- 经 LovStudio 统一网关上传正文图片、创建草稿并执行 `draft/get` 回读
- 解析 `lov-env-management` locator，不在参数、日志或收据中暴露密钥
- 直接接收 `lovpen-cli --format wechat` 复制态 HTML，只替换图片 URL，并对微信存储后的正文逐节点回读版式
- 在 Lovpen 渲染前调用 `lov-image-decorator`，只为需要证据说明、必要归属或解释的图片生成带 Caption 的派生文件与收据
- canonical Markdown 只维护 H2/H3，Lovpen 微信 HTML 按最终章节生成唯一 TOC 与阅读时间；资料小字就地、低调并逐项换行
- 读取公众号品牌 Profile，验收永久品牌尾注、个人介绍卡片与仍开放且未满员的活动组件
- 核对分享封面收据和实际上传件，按策略验证官方 Logo 或独立裁切的宽版与方版
- 在 ego-browser 已登录的公众号网页编辑器里声明原创：脚本做写前快照与保存后重载回读，确认页面数据 `copyright_type=1` 与可见的「文字原创 · 作者」后，才把草稿标记为完整可用
- 将公开 API 的 `digest` 作为摘要/文章推荐语处理并回读，避免和原创字段混为一谈
- 校验写作阶段的审稿记录，区分候选答案排序和正式的量化评测
- 按品牌 Profile 的 `blocks.opening_hero.enabled` 决定是否验收正文首图：启用（或未设置）时正文第一块必须是独立的 `4:3` 横向首图，`3:4` 竖图或复用分享封面成品会在远端写入前失败；关闭时跳过首图检查，收据记录判定来源
- 研究评测类文章在发布前必须公开方法、实际 Prompt、指标、评分规则、评分示例、复现方法与局限性，避免只有排名和雷达图却没有证据链
- 提交既有草稿并轮询正式发布状态

## 安装

```bash
npx lovstudio skills add publish-wechat-article -g -y
```

## 必需的上游产物

常规草稿创建必须先完成五步：

1. 从当前品牌 Profile 应用永久 endcap、个人卡片，以及状态仍开放且未满员的活动组件。
2. Profile 启用正文首图（`blocks.opening_hero.enabled` 为真或未设置）时，确认 canonical Markdown 第一块是独立的 `4:3` 横向正文首图；关闭时不加首图。研究评测类文章的方法、Prompt、评分与复现链完整。
3. 按封面策略生成成品和 `cover-composition.json`。无标流程使用 `scripts/prepare_cover.py`。
4. 逐图判断 Caption 是否承担真实阅读任务；需要者用 `lov-image-decorator` 和显式 Caption 生成派生文件，不需要者保持原样。
5. 确认 Markdown 没有写死呈现型 TOC；多项资料小字逐项分行，再用 `lovpen-cli` 渲染
   `--format wechat` 产物，回读 HTML 中唯一目录、阅读时间和小字换行，最后把同一品牌
   Profile 传给预检和 `publish_via_gateway.py --brand-profile`。

活动满员、暂停、关闭或过期后只更新 Profile 状态，不修改通用 Skill，也不继续要求新文章携带该活动。图片装饰不允许调用默认 `Powered by ...` fallback 代替编辑判断，也不能把 alt、邻接正文和 Caption 写成同一句。独立网页格式 `--format standalone` 不属于微信公众号复制态。缺少必需上游产物时，发布脚本会在远端写入前失败关闭；`--allow-*` 开关只用于显式诊断旧链路；Profile 已关闭正文首图时，传 `--brand-profile` 即可，不需要 `--allow-unverified-body-hero`。

## 许可证

MIT

## 编辑已有草稿

`update_existing_draft.py` 使用官方草稿更新接口，经固定出口同步正文与图片，在原草稿 ID 上回读验证。默认仅预检；仅对普通图文确认整篇同步时使用 `--apply --expected-sha256 BEFORE_ARTICLE_SHA256`。完整命令、冲突处理和 metadata-json 参数见 SKILL.md 2.1 节。

草稿的 `thumb_media_id` 被清空后（例如在公众号助手里改过），官方更新接口返回 40007。脚本会说明原因并停在写入前；可以显式提供有效的封面素材，或改走编辑器界面（见 `references/editor-enrichment.md`）。注意 `draft/update` 会把网页端声明的原创重置为未声明。
