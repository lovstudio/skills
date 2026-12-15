# Changelog

All notable changes to this skill are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) · Versioning: [SemVer](https://semver.org/)

## [0.14.0] - 2026-12-16

### Added

- Check permanent video materials through the gateway, then compare video identity and moderation status with the signed-in official account.
- Support a reviewed MP4 through the official video form with explicit per-file approval, recommended cover, crop verification and a single save. Block uncertain retries.
- Hand off candidate fingerprints for human review before attaching a native player. Keep playback verification separate from library approval.
- Add 21 offline tests including a simulated upload form. No WeChat account is required for the test suite.

## [0.13.0] - 2026-12-15

### Added

- 支持可播放审稿、微信导出与原生媒体绑定，保存后核对播放器身份、顺序和段落。
- 原稿局改比对前后快照，已有原生组件时拦截整篇覆盖，正式提交前重读已确认的稿件。
- 校验写作审稿记录，区分候选答案与正式榜单，支持按策略验证加标或无标分享封面。

## [0.12.0] - 2026-12-10

### Changed

- 正文首图门禁改由品牌 Profile 决定。`preflight_article.py`、`publish_via_gateway.py` 和 `update_existing_draft.py` 从 `--brand-profile` 读取 `blocks.opening_hero.enabled`：为 `false` 时跳过 `4:3` 首图检查；为 `true`、未设置或没有传 Profile 时照旧要求首图；开关不是布尔值时在远端写入前失败。
- 预检报告、网关发布输出与收据 `technicalDetail`、`update_existing_draft.py` 的只读输出和更新收据都记录 `bodyHero.required`、`bodyHero.decidedBy`（`brand-profile`、`default-enabled` 或 `allow-unverified-body-hero`）、`brandProfile` 与 `openingHeroEnabled`。
- `--allow-unverified-body-hero` 保留，旧命令照常可用，仍只用于诊断旧链路；使用时收据记为 `decidedBy: allow-unverified-body-hero`。Profile 已关闭首图时不再需要它。
- `analyze_article()` 的 `require_body_hero` 参数改名为 `check_body_hero`，并新增 `allow_unverified_body_hero`：前者表示执行由 Profile 决定的首图检查，不再等于“必须有首图”。
- SKILL.md 输入契约、第 4 节步骤 1 与完成前检查第 8 项，以及 README、`references/skill-composition.md`、`references/result-contract.md` 改为指向 Profile 开关，不再写正文首图一律必需。

### Fixed

- `update_existing_draft.py` 写死了首图要求、也没有诊断开关，连只读模式都无法用于无首图草稿；现在按 `--brand-profile` 判定。

### Added

- 测试：首图启用且存在、启用但缺失、关闭且缺失、开关未设置时按启用处理、非布尔开关、预检 CLI 不带诊断开关按 Profile 通过、诊断开关仍可用并留痕、网关 dry-run 按 Profile 通过、`update_existing_draft.py` 只读模式处理无首图文章，以及更新收据记录首图判定。

## [0.11.3] - 2026-10-31

### Fixed

- 补上 0.11.2 唯一未验证的恢复路径：在 thumb_media_id 为空时，用 --metadata-json 显式给出原封面的永久素材 ID 后，draft/update 返回成功，回读 draft_saved，正文、图片顺序与保留字段全部一致。原封面素材 ID 可经网关 /material/list 按封面图比对找回，复用后封面不变。SKILL.md、transport-routing、existing-draft-operations 与脚本恢复提示同步改为已实测。

## [0.11.2] - 2026-10-30

### Fixed

- 按 一次性测试稿的真机结果更正 40007 诊断：成因是空的 thumb_media_id，与“网页端编辑过”无关。
- 真机实测：网页编辑器保存（含声明原创）后 thumb_media_id 保留，draft/update 照常成功；显式提交空 thumb_media_id 复现 40007 invalid media_id，草稿不变。
- update_existing_draft.py：预检与诊断改按 thumb_media_id 判断，diagnosis.cause 为 blank_thumb_media_id、invalid_thumb_media_id 或 unknown；恢复办法改为显式提供有效 thumb_media_id（尚未在被清空的草稿上实测）或改走编辑器。
- 真机实测 draft/update 会把网页端声明的原创重置为未声明，并重写编辑页封面 cdn_url：更新收据新增 warnings；SKILL.md 要求原创声明放在所有 API 写入之后，发布前不再调用 draft/update。
- enrich_via_wechat_web_api.py：声明原创后页面数据会出现空的 original_article_type，不再据此认定编辑器支持「文章类别」，传了 --original-category 也只记警告；收据去掉 originalCategorySupported。
- snapshot / verify 在真实编辑器的测试稿上跑通到 draft_ready；references 补上「文章设置」折叠按钮、按文字定位原创行再点「未声明」的写法和弹窗核对点。

## [0.11.1] - 2026-10-29

### Fixed

- `enrich_via_wechat_web_api.py` 的 `run_ego_round()` 改为在 stdout 和 stderr 中都查找 `LOV_WECHAT_EDITOR_STATE` 状态行。ego-browser 0.6.1.13 的 `nodejs` 把 `console.log` 输出写到 stderr、stdout 为空，旧逻辑只读 stdout，`snapshot` 和 `verify` 因此每次都报「ego-browser 没有返回编辑页状态（exit 0）」，实际状态 JSON 是完整的。`[ego-browser:notice]` 转发同样覆盖两个流，token 脱敏和报错文案不变。
- 新增回归测试：在 PATH 上放一个假的 `ego-browser`，把 notice 和状态行写到 stderr，走真实子进程；修复前该测试失败。

## [0.11.0] - 2026-10-29

### Changed

- `enrich_via_wechat_web_api.py` 适配 2026-10 新版 ProseMirror 编辑器：不再经 Chrome CDP 9222 向 `operate_appmsg` 提交复制表单（新版只剩约 22 个命名字段，`js_file_id`、`cdn_url0`、`data_seq` 均已消失，按保护逻辑只会停下）。改为 `snapshot` / `verify` 两个只读子命令：经 `ego-browser nodejs` 在临时页打开草稿、读完即关，写前留快照；原创声明在编辑器界面完成（文章设置 → 原创 → 确定 → 保存为草稿），保存后重新打开回读。
- 原创验收改为页面数据 `"copyright_type":1` 加可见原创行「文字原创 · 作者: X」，按可见性过滤写着「未声明」的隐藏模板；同时核对标题、作者、推荐语、正文与封面 `cdn_url` 未变。收据 transport 记为 `wechat-web-editor-ui`。
- 新版原创弹窗没有「文章类别」，`--original-category` 改为可选；编辑器无该字段时只记警告。
- 依赖从 websockets + Chrome CDP 改为 ego-browser（ego lite）。旧的单命令调用方式已移除。

### Fixed

- `update_existing_draft.py`：读到空 `thumb_media_id`（草稿已在网页编辑器或公众号助手保存过）时，在上传图片前停止并说明原因；`draft/update` 返回 40007 而同一 media_id 的 `draft/get` 正常时，回读一次并写出明确诊断（收据 `diagnosis`，状态回到 `draft_read`），指向编辑器流程，不重试、不新建替代稿。补丁显式带 `thumb_media_id` 时，先提示核对该素材。
- 封面校验不再把空 `thumb_media_id` 当成封面丢失：建稿回读逐项列出不一致原因，`verify_update` 遇到 `thumb_media_id` 被清空时说明封面改以 `cdn_url` 保存，编辑器流程直接从页面数据读封面。

### Added

- 编辑器快照解析、可见行判定、封面 `cdn_url` 归一化、40007 诊断与空封面 ID 的回归测试；ego-browser 页内提取代码已在真实 Chromium 夹具页上跑通。
- references 记录网页端保存的副作用（空 `thumb_media_id`、40007、去掉 class 与空 span），以及原创声明与正文换图的编辑器界面步骤。

## [0.10.0] - 2026-09-08

### Added

- 增加 `update_existing_draft.py` 与网关 `/draft/update`：在原草稿 ID/index 更新图文正文和明确指定的元数据。
- 先读后写、散列冲突保护、保留未修改字段、UTF-8 提交、正文图片上传与 Lovpen 远端保真回读。
- 图片回读兼容微信将 `src` 改为 `data-src`、同一 CDN 素材 `/0` 改为 `/640`；仍严格核对素材标识、域名和顺序，实际草稿更新已验证。
- 更新中断时保留目标和错误收据，不重建草稿；新增更新请求、保留字段及不确定写入的回归测试。

### Changed

- 明确官方草稿更新无需浏览器；只有原创等公开 API 未覆盖字段使用已授权编辑器。

## [0.9.1] - 2026-11-20

### Fixed

- README 的安装命令改为 `npx lovstudio skills add publish-wechat-article -g -y`：不带斜杠的名字会被 `npx skills add` 当作 git 源，报 repository does not exist，装不上。

## [0.9.0] - 2026-09-01

### Added

- 增加 Lovpen 动态 TOC、小字分行与 Caption 互斥的编辑渲染交接。

## [0.8.2] - 2026-09-01

### Changed

- 草稿创建成功后立即在回执中保存 `media_id`；后续回读失败时保留同一草稿，避免重复创建。
- 远端 Lovpen 保真校验核对视频号组件身份字段，并允许微信接管原生组件的 Shadow DOM、尺寸与签名资源。

## [0.8.1] - 2026-09-01

### Changed

- 允许微信复制态 HTML 在原生 `mp-common-videosnap` Shadow DOM 内保留视频号组件隔离样式，同时继续拒绝正文级 `<style>`、脚本和外部样式表。

### Added

- 增加视频号组件样式通过与正文级样式拒绝的发布器回归测试。

## [0.8.0] - 2026-08-31

### Added

- 将原 `lov-wechat-article-operator` 的已有草稿读取、最小修改、保存重载与状态差异验证并入 Publisher。
- 新增 `draft_read` 与 `draft_saved` 终态、文章状态契约和 `verify_article_state.py`。

### Changed

- 公众号远端创建、编辑、核验与正式发布统一由一个公开入口负责。

## [0.7.0] - 2026-08-31

### Added

- 发布预检新增研究评测内容交接门与 4:3 正文首图验证。
- 远端写入前拒绝缺少方法、实际 Prompt、评分示例、复现链或独立正文首图的文章。
- 网关发布脚本内置相同门禁，直接调用也不能绕过正文首图与 benchmark 可复现性检查。

## [0.6.0] - 2026-08-31

### Added

- add profile-driven editorial component gates
- validate permanent endcaps and personal profile cards before remote writes
- require active, available campaigns until they are full, closed, paused, or expired

## [0.5.0] - 2026-08-31

### Added

- compose `lov-image-decorator` before Lovpen rendering for article images that need reader-visible Caption
- require explicit Caption text, source-preserving derivatives, receipts, and no duplication with alt or adjacent prose
- document artwork, screenshot, table, diagram, attribution, endorsement, and no-Caption routing

## [0.4.0] - 2026-08-28

### Added

- Require branded cover composition receipts and Lovpen WeChat-copy HTML for normal draft creation
- fail closed before remote writes when either upstream artifact is missing or mismatched
- retain compact Markdown and unverified covers only behind explicit diagnostic flags

## [0.3.1] - 2026-08-27

### Fixed

- route original declarations through the logged-in `operate_appmsg` web API instead of silently ignored public draft fields
- require explicit rights confirmation and post-save reload evidence before reporting an original declaration as verified
- treat public API `digest` as the separately verifiable article recommendation/summary field

## [0.3.0] - 2026-08-27

### Added

- add verified editor-field enrichment
- require original declaration, concise recommendation copy, and branded cover readback before a draft is ready

## [0.2.1] - 2026-08-27

### Fixed

- verify Lovpen styles against the stored WeChat draft
- allow only observed anchor and position sanitization while rejecting other remote layout changes

## [0.2.0] - 2026-08-27

### Added

- preserve Lovpen WeChat copy HTML without style reconstruction
- reject standalone Lovpen documents and verify structure counts plus a normalized full-HTML fingerprint across image URL replacement

## [0.1.2] - 2026-08-27

### Fixed

- validate rendered visible text and UTF-8 HTML bytes against WeChat limits
- keep raw source-size findings as preflight warnings rather than false platform errors

## [0.1.0] - 2026-08-26

### Added

- create and verify WeChat Official Account drafts through the LovStudio gateway
- submit existing drafts for public publication and report terminal platform states
