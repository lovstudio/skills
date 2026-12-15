---
name: lov-publish-wechat-article
description: 同步微信公众号草稿，保留原生播放器。支持核对视频素材、按授权上传新视频、音视频审稿、视频号引用、原稿局改、重载核验和经授权的正式发布。Use when asked to check or upload a WeChat video, sync, patch, verify or publish WeChat Official Account drafts.
license: MIT
compatibility: Python 3.10+；图片 Caption 准备需要 lov-image-decorator 与 Pillow 9.1+；网关发布需要 beautifulsoup4 与 lov-env-management；常规草稿创建需要品牌封面收据与支持 `render --format wechat` 的 lovpen-cli；音视频转换与解码需要 FFmpeg、ffprobe；编辑器补全需要 ego-browser（ego lite）且用户已在其中登录公众号后台。
depends_on:
  - lov-image-decorator
  - lovpen-cli
  - lov-env-management
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.14.0"
  tags:
    - wechat-official-account
    - article-publishing
    - lovpen
    - draft-verification
---

# 公众号发布助手 · WeChat Publisher

把“准备内容”“写入远端草稿”“提交发布”“平台发布完成”建模为不同状态。所有微信公众号 API 请求默认经 `api.lovstudio.ai` 的统一网关发出，由后端固定出口与微信通信；本机无需进入微信 IP 白名单。

## Triggers

### Activate when

- 用户要求把 Markdown、HTML 或纯文本导入、同步或保存到微信公众号草稿箱。
- 用户要求核对图文视频的素材库身份、上传已审稿的 MP4 或检查转码审核情况。
- 用户要求为公众号草稿设置原创声明、推荐语、作者、阅读原文或品牌封面，并核验保存结果。
- 用户要求提交已有 `media_id` 正式发布，或查询既有 `publish_id` 的发布状态。
- 用户要求读取当前草稿、替换封面、插入或修改明确区块，并确认保存结果。
- English triggers include “Publish this article to WeChat”, “Save this as a WeChat Official Account draft”, “Read this existing draft”, and “Verify that this edit persisted”.

### Do not activate when

- 用户只要求设计封面、正文首图或统一品牌组件；使用对应的文章品牌或封面 Skill。
- 用户只要求生成本地文章内容，不要求写入微信公众号；使用文章创作或排版 Skill。
- 用户只要求分析本地 Markdown、但不读取公众号远端状态；使用文章创作或审计能力。

## 先选工作流

- 有原草稿，先 [读取与局改](references/draft-patch.md)。保留用户已在手机或后台改过的内容。已有原生播放器或原创声明时，在原编辑器内修改指定段落，避开整篇覆盖。
- 有新音视频，先 [制作可播放审稿页与微信版](references/article-media.md)。同一份源稿保持媒体位置，确认后再转换。只有原作者视频号引用权时仅使用原生引用，不能把对方视频上传到自己的素材库。
- 图文需要新视频时先 [只读查库，再按授权入库](references/video-library.md)。通过网关核对已有素材，用已登录的 ego-browser 操作官方视频表单。保存、审核、图文内实播分别核验。超时只回读，不重传。
- 用户要求找回播放器，先 [只读核对绑定](references/player-recovery.md)。仅在获准后复用素材库中身份、顺序和位置都明确的素材。首次上传、接受协议、公开托管、声明原创、正式发布分别核对授权范围。
- 仅需普通图文，按下方输入契约继续。若用户只要求保存，同步原草稿或创建新稿后即停止，不提交发布。

## 输入契约

收集并确认：

- 正文：一个 Markdown、HTML 或纯文本文件。用户只在会话中给出正文时，先保存为本次任务的临时 `.md` 或 `.txt` 文件。常规草稿创建必须先调用 `lovpen-cli`，并接收它通过 `--format wechat` 写出的微信复制态 HTML；不要接收 `--format standalone` 产物后再重建版式。`compact-markdown` 只保留给显式诊断旧链路。
- 读取同目录 `article-manifest.json` 的 `editorial_review`。如有记录，正文、标题、摘要须与确认版本一致，原文锁定段落不得改写。单次案例里候选答案的名次不触发排行榜要求。正式量化评测仍须公开实际 Prompt、指标、评分规则、示例、复现和局限性。数据调查单独检查样本、局限和复现入口。
- 目录与小字：canonical Markdown 提供稳定的 H2/H3，不写死呈现型 TOC；Lovpen 在微信
  HTML 中根据最终章节生成目录与阅读时间，避免正文与目录两份标题漂移。穿插资料、来源
  和引申链接就地使用低调小字；多项内容逐项分行或分点，不挤成一段，也不集中堆到底部。
  完整约定见 [Lovpen 编辑渲染交接](references/lovpen-editorial-rendering.md)。
- 正文首图：是否需要由品牌 Profile 的 `blocks.opening_hero.enabled` 决定，三个脚本都从 `--brand-profile` 读取；未传 Profile 或未设置该开关时按启用处理。启用时，Markdown 第一块内容必须是独立的 `4:3` 横向首图，位于导语之前，并与分享封面是两个不同文件；`3:4` 竖图、缺图、远程占位图或直接复用分享封面成品均不得通过预检。为 `false` 时不检查首图，也不要为通过预检而加回首图。收据的 `bodyHero.required` 与 `bodyHero.decidedBy` 记录这次判定及其来源。
- 正文图片 Caption：在 Lovpen 渲染前逐图判断读者是否需要补充证据、归属或解释。需要 Caption 的图片必须调用 `lov-image-decorator`，使用显式 Caption 生成不覆盖原图的派生文件与 JSON 收据，再把文章副本的图片引用改为派生文件；不需要 Caption 的图片保持原样，不使用 `Powered by ...` fallback 填充。
- 出版组件：每次读取当前公众号品牌 Profile。永久 `blocks.endcap` 必须包含已批准简介、链接与启用的个人卡片；`blocks.campaigns` 中仍开放、未满员且未过期的活动必须位于 endcap 之前。详细状态与字段见 [Profile 驱动的出版组件](references/editorial-components.md)。
- 标题：显式标题优先；Markdown 可从首个一级标题推断。最终不超过 32 字。
- 按 [分享封面策略](references/share-cover.md) 上传收据中 `shareCoverUpload` 指定的成品。无标时核验原图和两版独立裁切，加标时核验官方 Logo 与合成收据。正文首图独立判断。用户仅指定账号时，版式按内容和受众选择，明确要求时才套用品牌主题。
- 仅在作者身份、权利和授权均确认时声明原创。默认保留已有设置。
- 文章推荐语：默认写一句 8–24 个中文字符的简短推荐语，先给读者一个记忆点；不重复标题，不写“本文将”，不拿摘要充当推荐语。
- 其他可选字段：作者（16 字内）、摘要（120 字内）、阅读原文 URL、评论设置。用户说“其他默认”时，保留平台当前默认，不主动翻转未指定开关。
- 目标账号与动作：仅存草稿、立即公开发布，或查询既有 `publish_id`。

只把面向读者的正文交给平台。补充背景、人物关系、顾虑和其他 `privateContext` 留在本地。

先运行预检：

```bash
python3 <skill-dir>/scripts/preflight_article.py ARTICLE \
  --cover COVER \
  --cover-composition-receipt COVER_DIR/cover-composition.json \
  --lovpen-wechat-html ARTICLE.lovpen.wechat.html \
  --brand-profile BRAND_PROFILE \
  --title "TITLE" \
  --transport gateway \
  --json
```

`--allow-unverified-body-hero` 只用于显式诊断旧链路，不得用于正常交付；Profile 已关闭正文首图时不需要它，传入 `--brand-profile` 即可。为兼容旧命令仍保留，使用时收据记为 `decidedBy: allow-unverified-body-hero`。

省略可选参数时不要传空字符串。脚本退出非零时先修复 `errors`；`warnings` 需要在选择 transport 时处理。正文含本地或远程图片时，读取 [references/transport-routing.md](references/transport-routing.md)。

## 状态语义

始终使用以下状态，不用“发布”一词模糊带过：

```text
prepared
  -> draft_reading -> draft_read
  -> draft_editing -> draft_saved
  -> draft_creating
  -> draft_created
  -> draft_enriching
  -> draft_ready
  -> publish_submitted
  -> publishing
  -> published | publish_failed
```

- `draft_read`：已有草稿已取得可比快照，没有执行写入。
- `draft_saved`：已有草稿的授权修改已保存、重载，且 before/after 差异验证通过。
- `draft_created`：已取得 `media_id`。仅当回读通过且无待补字段时可交付草稿，`verificationPending=true` 时必须继续核实。
- `draft_enriching`：正在已登录的公众号网页编辑器里（ego-browser 界面操作）保存并回读公开 OpenAPI 未覆盖的原创声明，或补齐其他显式字段。
- `draft_ready`：草稿已保存并重载，原创声明、推荐语、最终封面与其他用户指定字段均已回读。
- `publish_submitted`：`freepublish/submit` 已返回 `publish_id`；任务刚被接受。
- `publishing`：`freepublish/get` 返回状态 1、状态 0 但尚无文章标识，或等待窗口结束时任务仍在进行。
- `published`：状态查询返回 0，并回读到 `article_id` 或文章 URL。
- `publish_failed`：状态查询返回 2、3、4、5 或 6；保留状态码、失败文章编号与官方详情。

完整收据字段见 [references/result-contract.md](references/result-contract.md)。

## 工作流

### 1. 识别用户意图

- “同步、导入、存到草稿箱、生成草稿”默认仅操作草稿。需原生媒体或其他编辑器字段时，补齐并验收这些字段后再交付。
- “正式发布、公开发布、立即发表”继续提交并轮询到终态。
- 用户只给 `publish_id` 时直接查询状态，不重建草稿。
- 用户要求读取或修改当前已有文章时，使用本 Skill 的 `existing-draft` 流程；不重建文章包，也不创建重复草稿。
- 创建新草稿时先读取品牌 Profile，把永久 endcap 与当前生效活动写入 canonical Markdown；再按分享封面策略生成成品和收据，按 [图片 Caption 准备契约](references/image-caption-preparation.md) 调用 `lov-image-decorator` 处理需要说明的正文图片；最后调用 `lovpen-cli` 生成微信复制态 HTML，然后回到本流程。Caption 装饰只作用于明确需要说明的图片，不把所有图片机械套入统一底栏。

### 2. 读取或局部编辑已有草稿

完整读取 [已有草稿操作](references/existing-draft-operations.md) 与 [文章状态契约](references/article-state-contract.md)：

1. 用 `media_id`、`appmsgid` 或当前编辑页唯一定位目标，读取 before snapshot。
2. 读取任务止于 `draft_read`，不得因为“检查一下”执行保存。
3. 修改任务先声明允许变化与必须保持不变的字段，再执行最小修改。
4. 保存并重新加载同一草稿，记录 after snapshot。
5. 网关更新用 `verify_update` 验证正文保真与保留字段；其他流程用 `scripts/verify_article_state.py` 验证差异。只有通过后报告 `draft_saved`。

已有草稿若需整体重写或品牌化，先由 `lov-article-creator` 生成本地 `prepared` 版本，再回到本流程执行明确替换。删除、覆盖整篇或改变权限仍需精确目标与明确授权。

### 2.1 经统一网关更新普通图文草稿

仅在用户授权整篇同步，且稿件没有原生媒体或需保留的网页专属字段时使用。先执行只读预检，确认基线和目标，再在同一命令附加 `--apply --expected-sha256 BEFORE_ARTICLE_SHA256`。脚本会在上传图片前拦截原稿变化或覆盖播放器的操作。

普通正文、图片、标题、作者、摘要、封面和评论字段优先使用官方 `draft/update`，不需要浏览器。网关与 CLI 均须已部署本版本支持；不能把本地封装缺失误判成微信没有更新接口。

```bash
python3 <skill-dir>/scripts/update_existing_draft.py ARTICLE.md \
  --media-id EXISTING_MEDIA_ID --index 0 \
  --app-id APP_ID \
  --wechat-secret-locator WECHAT_SECRET_LOCATOR \
  --gateway-key-locator GATEWAY_KEY_LOCATOR \
  --lovpen-wechat-html ARTICLE.lovpen.wechat.html \
  --cover COVER_UPLOAD.jpg \
  --cover-composition-receipt COVER_DIR/cover-composition.json \
  --brand-profile BRAND_PROFILE \
  --expected-title "CURRENT_TITLE" \
  --receipt UPDATE_RECEIPT.json
```

- 不加 `--apply` 时只读草稿并预检。`--cover` 与收据用于验证既有文章资产，不上传新封面。
- 默认只替换正文；可通过 `--metadata-json PATCH.json` 明确修改元数据。未指定的作者、摘要、封面、评论与裁剪字段由网关从当前草稿保留。
- `/draft/get` 返回指定 index 的 `article_fields` 和 `article_sha256`；更新前重新读取并比对散列，冲突返回 HTTP 409。微信未提供原子条件更新，读取与提交之间仍存在短暂并发窗口。
- 网关提交 `{media_id, index, articles: object}`，不是 articles 数组；中文按原始 UTF-8 发送。
- 本版本编辑命令支持 `news` 图文草稿；不支持修改 `newspic` 图片消息，也不写入未公开的原创字段。
- 更新后再 GET 同一 media_id/index，由 `verify_update` 核对保留字段、Lovpen 版式、文字和图片 URL 顺序；通过才写 `draft_saved`。API 流程使用此专用验证器；编辑器流程用 `enrich_via_wechat_web_api.py verify`，它复用 `verify_article_state.py` 的比较规则。
- 连接中断、写入响应不明确或回读不一致时保留原 ID、before/after/plan 与错误收据；不得盲目重试、调用 `draft/add` 创建替代稿或报告成功。
- 40007 invalid media_id 的一种可能成因是空的 `thumb_media_id`。草稿在公众号助手里改过后，`draft/get` 仍正常，但 `thumb_media_id` 变空，封面只以编辑页 `cdn_url` 保存（不是封面丢失）；网关把这个空值原样并进更新请求，微信就返回 40007。在测试稿上显式提交空 `thumb_media_id` 复现了同一错误；只在网页编辑器里保存（含声明原创）时 `thumb_media_id` 保留，`draft/update` 照常可用。
- 脚本读到空 `thumb_media_id` 时在上传图片前停止；更新仍返回 40007 时再回读一次，在错误与收据 `diagnosis` 里写明成因。之后可在 `--metadata-json` 显式给出有效的 `thumb_media_id`（封面会换成该素材；原封面的素材 ID 可经网关 /material/list 按封面图比对找回，复用后封面不变），或按第 5 节在编辑器界面修改。不要 `draft/add` 新建替代稿。
- `draft/update` 会把网页端声明的原创重置为未声明，并重写编辑页的封面 `cdn_url`，更新收据的 `warnings` 会提示。已 `draft_ready` 的草稿不要再走 API 更新；必须更新时，更新后按第 5 节重新声明原创并 `verify`。
- 原创声明等公开 API 未提供的字段仍走已授权编辑器，不能因此把普通草稿编辑也转入浏览器。

### 3. 选择草稿 transport

按以下顺序选择，详细契约见 [references/transport-routing.md](references/transport-routing.md)：

1. 默认使用 LovStudio 统一网关：正文图片、封面、草稿创建、草稿回读、正式发布与状态查询均由后端调用微信。
2. 需要声明原创，或草稿 `thumb_media_id` 为空、`draft/update` 返回 40007 时，在 ego-browser 已登录的公众号网页编辑器里操作界面，并用 `enrich_via_wechat_web_api.py` 做写前快照与保存后重载回读；需要可见排版时同样使用已登录浏览器。
3. 只有显式诊断旧链路时才使用 OneShot 直连或其他 direct transport；不得把它作为默认发布路径。

AppSecret 与网关 API Key 必须由 `lov-env-management` 的 locator 解析。不要把密钥复制到文章目录、命令参数、环境文件、日志、截图或收据。

### 4. 创建并核验草稿

媒体稿请将 `--media-package ARTICLE_DIR` 同时传给预检和网关，正文使用包内 `article.md`，HTML 使用 `article.lovpen.wechat.html`，创建时使用新的 `--receipt` 路径。预览文件只供本地审阅。`nativePlayersPending=true` 时，逐个在原稿编辑器核对上传授权、转码审核和插入位置。重载后用 `read_draft.py` 与 `draft_patch.py` 核对绑定和相邻段落，再用手机实播。报告须区分本地解码、远端组件核验与手机实播，任一缺失都不能声称全部可播。

统一网关路径：

1. 先核对 canonical Markdown 的内容交接：研究评测类方法链完整，H2/H3 稳定且没有写死一份呈现型 TOC；再用 `--brand-profile` 核对永久 endcap、个人卡片、仍开放且未满员的活动，以及 `blocks.opening_hero.enabled`：为真（或未设置）时正文第一块必须是独立的 `4:3` 横向首图，为假时跳过首图检查。任一项缺失、重复或错位时在远端写入前失败关闭。
2. 核对 Caption 准备结果：所有被选中图片都有 `lov-image-decorator` 收据，文章引用的是派生文件，未选中图片未被改写，Caption 没有与相邻正文或图注重复。
3. 用 `preflight_article.py --transport gateway` 核对标题、正文、Lovpen 微信复制态 HTML、品牌封面合成收据、图片和扩展字段。
4. 用 `publish_via_gateway.py` 传入 AppID、品牌 Profile 与两个受管密钥 locator；不要传密钥明文。
5. 脚本逐张经 `material/uploadimg` 上传正文图片，再调用 `draft/add`。
6. 脚本按渲染后的可见正文检查 20,000 字符，并按 UTF-8 HTML 检查 1,000,000 字节；不得把原始 HTML 字符数当作 20,000 字符限制。
7. 脚本立即调用 `draft/get`，核对远端标题、图片数、封面素材与正文长度；回读失败时逐项列出不一致字段。`thumb_media_id` 为空只说明接口看不到封面，不判为封面丢失，改在编辑页快照核对 `cdn_url`。Lovpen 路径还要逐节点比较远端正文：允许微信移除外链 `<a>` 包装和 `position` 属性，但其余标签顺序、class、CSS 属性与可见文字必须保留。
8. 一取得 `mediaId` 就写入本地收据防止重复创建。只有回读通过才报告草稿已核验。

先通过 `lovpen-cli` 的真实微信复制链渲染：

```bash
python3 <lovpen-skill-dir>/scripts/run_lovpen_cli.py \
  --project-root LOVPEN_PROJECT_ROOT \
  -- --json render ARTICLE.md \
  --output ARTICLE.lovpen.wechat.html \
  --format wechat \
  --template-kit typora-newsprint
```

只有 JSON 回执显示 `renderer_mode=wechat-browser-copy`、`clipboard_source` 指向 `extractWechatClipboardHTML`，且产物根节点为 `section.lovpen-renderer`、正文样式已内联时，才交给发布脚本。原生 `mp-common-videosnap` 的 Shadow DOM 可保留组件隔离 `<style>`；文章正文其他位置仍不得出现 `<style>`：

```bash
python3 <skill-dir>/scripts/publish_via_gateway.py ARTICLE.md \
  --lovpen-wechat-html ARTICLE.lovpen.wechat.html \
  --app-id APP_ID \
  --wechat-secret-locator WECHAT_SECRET_LOCATOR \
  --gateway-key-locator GATEWAY_KEY_LOCATOR \
  --brand-profile BRAND_PROFILE \
  --cover COVER_UPLOAD.jpg \
  --cover-composition-receipt COVER_DIR/cover-composition.json \
  --receipt CREATE_RECEIPT.json
```

脚本不解析重建正文，也不清除 `class`、`style`、`span` 或表格；只在原始 HTML 字符串中把本地 JPG/PNG 的 `src` 替换为上传占位符，再替换成微信 HTTPS 地址。上传前后必须核对内联样式、class、span、table 与 img 数量完全一致，并比较忽略图片 `src` 后的全文 SHA-256。`--lovpen-html` 保留为兼容别名，但输入契约同样只接受 `--format wechat` 产物。`--allow-compact-markdown` 和 `--allow-unverified-cover` 只用于显式诊断旧链路，不得用于正常交付。收据同时记录 Lovpen 产物和品牌封面合成证据。

长文存在多个稳定 H2 或 H2/H3 时，交付前人工回读 Lovpen HTML：目录位于导语和第一章
之间，包含克制的预计阅读时间，条目与最终章节一致且没有第二份 Markdown 目录；小字资料
在对应正文就地出现，多项逐条换行。目录与资料注的字号、颜色和间距不得压过正文。

浏览器或显式 direct transport 也必须返回远端 `media_id` 或提供草稿箱重载证据。一次按钮点击、进度结束或本地 HTML 生成都不是远端草稿证据。

### 5. 补齐并回读编辑器字段

当任务需要原创声明或其他当前公开 OpenAPI 不支持的字段时，`draft_created` 不是可交付终态。`digest` 是公开草稿 API 可写并能在后台回读的摘要/推荐语字段；不要因为原创字段缺失而重新改写已核验的 `digest`。

2026-10 起的新版 ProseMirror 编辑器不再暴露 `js_file_id`、`cdn_url0`、`data_seq` 等旧命名表单字段，照旧复制表单提交 `operate_appmsg` 会丢设置。因此写入改在编辑器界面完成，脚本只负责写前快照与保存后重载回读。先完整读取 [编辑器补全契约](references/editor-enrichment.md)，再执行：

1. 用户已明确确认原创权利后才开始；声明类型、作者、白名单与转载设置不得替用户猜测。
2. 在 ego-browser 中复用同一个 task space；未登录时 `task.handOff()` 请用户扫码，再 `takeOverTaskSpace` 接回。从草稿列表或编辑页 URL 取得目标草稿的 `appmsgid`。
3. 不要向 `draft/add` 或 `draft/update` 塞入 `copyright_type`、`original_article_type` 等未公开字段；接口可能返回成功但静默丢弃。
4. 写前快照。只读；脚本在临时页打开草稿、读完即关，token 不离开页面：

```bash
python3 <skill-dir>/scripts/enrich_via_wechat_web_api.py snapshot \
  --task-space SPACE_ID --appmsg-id APPMSG_ID \
  --output EDITOR_BEFORE.json
```

5. 在编辑器界面点「文章设置 → 原创 → 确定 → 保存为草稿」。新版弹窗只有声明类型、作者、白名单、快捷转载与协议勾选，没有「文章类别」；协议若没有预先勾选，交给用户本人勾选。
6. 保存后重载回读：

```bash
python3 <skill-dir>/scripts/enrich_via_wechat_web_api.py verify \
  --task-space SPACE_ID --appmsg-id APPMSG_ID \
  --before EDITOR_BEFORE.json \
  --expect-original --confirm-original-rights \
  --receipt RECEIPT.json
```

7. `verify` 重新打开同一草稿，要求页面数据出现 `"copyright_type":1`、可见原创行显示「文字原创 · 作者: X」，并核对标题、作者、推荐语、正文与封面 `cdn_url` 都没变。页面里另有一个写着「未声明」的隐藏模板，脚本只按可见行判断。全部通过才记 `draft_ready`，否则保持 `draft_enriching` 且 `verificationPending=true`。`--original-category` 只为兼容旧命令保留，编辑器没有该字段时只记警告。
8. 完成后关闭编辑页，或 `task.finish({ keep: [] })`，避免闲置编辑页自动保存，覆盖之后的修改。
9. 原创声明放在所有 API 写入之后。`draft_ready` 之后再调用 `draft/update` 会把原创重置为未声明，需要重新声明并 `verify`。

需要在编辑器里改正文时（例如 `draft/update` 因空 `thumb_media_id` 不可用），也先 `snapshot`，在编辑器界面修改并保存，再用 `verify --allow 'body.images.1'` 这类计划路径回读（需要锁定结果时加 `--expect`），通过后记 `draft_saved`。步骤见 editor-enrichment.md。

### 6. 正式发布既有草稿

媒体稿提交必须附加 `--approved-snapshot PRIVATE/after.json --media-package ARTICLE_DIR`，见 [发布前回读](references/draft-patch.md)。遇到未确认的录音或视频、平台审核中、占位符、素材不匹配或编辑器仍有未保存修改时停在草稿。

用户已明确要求公开发布时，使用刚核验的 `media_id`。若任务要求编辑器字段，必须先达到 `draft_ready`，且之后没有再调用 `draft/update`（它会重置原创声明）：

```bash
python3 <skill-dir>/scripts/publish_existing_draft.py submit \
  --media-id MEDIA_ID \
  --app-id APP_ID \
  --wechat-secret-locator WECHAT_SECRET_LOCATOR \
  --gateway-key-locator GATEWAY_KEY_LOCATOR \
  --wait-seconds 300 \
  --receipt RECEIPT.json
```

脚本默认经统一网关执行，并从 `lov-env-management` 解析两项密钥。`--transport direct` 仅为诊断保留；脚本不输出 AppSecret、网关 Key 或 access token。

等待结束仍为 `publishing` 时，保留 `publish_id`，随后查询：

```bash
python3 <skill-dir>/scripts/publish_existing_draft.py status \
  --publish-id PUBLISH_ID \
  --app-id APP_ID \
  --wechat-secret-locator WECHAT_SECRET_LOCATOR \
  --gateway-key-locator GATEWAY_KEY_LOCATOR \
  --receipt RECEIPT.json
```

如 transport 已自带经验证的正式发布与状态回读，可沿用其实现，但仍按本 Skill 的状态和收据契约报告。

### 7. 处理可恢复错误

- `40164`：默认链路中只检查后端固定出口是否仍在公众号白名单，不要求添加本机 IP；记录后端部署与微信返回详情后修复网关配置。
- `40013`：重新核对以 `wx` 开头的 AppID。
- `40001` / `40125`：重新获取或重置 AppSecret。
- `48001`：检查账号认证状态与草稿/发布接口权限。
- `40007`（`draft/update`）：同一 media_id 的 `draft/get` 仍正常时，先看 `thumb_media_id` 是否为空（公众号助手改过后会变空，网关原样提交即被拒）。显式给出有效素材，或改走第 5 节的编辑器流程；不盲目重试，也不新建替代稿。补丁自带 `thumb_media_id` 时先核对该素材。
- 正文图片被过滤：把图片保存为本地 JPG/PNG，经 `media/uploadimg` 重写 URL 后重建草稿。
- 草稿创建中途失败：检查永久素材是否已上传；重试前避免无依据地重复堆积封面素材。

错误回复必须保留阶段、错误码、接口详情、请求 ID、时间和最短恢复动作，并提供可复制内容。

## 完成前检查

1. 预检无 `errors`，标题、Lovpen 微信复制态 HTML、品牌封面合成收据和正文来自本次输入。
2. 目标公众号账号已核对，AppSecret 未进入项目文件或输出。
3. 正文图片所选 transport 能真实上传并重写 URL。
4. `media_id` 只报告为远端草稿；`publish_id` 只报告为已提交任务。
5. 只有 `freepublish/get` 状态为 0 且回读到文章标识时报告公开发布完成。
6. 收据包含输入摘要、动作、远端标识、状态、时间和可复制的错误详情。
7. Lovpen 路径同时记录提交前 `lovpenFidelityVerified=true` 和远端 `remoteFidelityVerified=true`；后者必须列出微信实际清洗的标签/属性，并证明其余标签、class、CSS 与文字不变。standalone HTML 被明确拒绝而不是静默降级。
8. 分享封面回读与本次策略和上传成品一致，正文不再写一次平台标题。收据 `bodyHero.decidedBy` 指明首图要求的来源：Profile 启用（或未设置）正文首图时，正文首块是独立的 `4:3` 横向首图且与分享封面不是同一文件；`blocks.opening_hero.enabled=false` 时 `bodyHero.required=false`，正文没有首图。
9. 研究评测类文章的方法、实际 Prompt、指标、评分规则、评分示例、复现方法和局限性已在 canonical Markdown 中通过预检；发布器未把内容问题包装成版式问题或用远端成功掩盖。
10. 需要原创声明时，收据 transport 为 `wechat-web-editor-ui`、`originalVerified=true`、`editorFieldsVerified=true`，并且保存后重新打开的编辑页回读到 `copyright_type=1` 与可见的「文字原创 · 作者: X」；界面出现过“已声明”或保存提示都不算完成。推荐语、封面 `cdn_url` 和其他指定字段同样必须回读一致，未指定设置保持平台默认。
11. 所有需要读者可见 Caption 的正文图片均已由 `lov-image-decorator` 生成派生文件并回读收据；Caption 只承担证据说明、必要归属或解释任务，不重复 alt、正文或内部制作备注，也不暗示未经授权的品牌背书。
12. `publicationComponentsVerified=true`；永久品牌尾注与个人卡片已出现，当前仍开放、未满员且未过期的活动位于其前，满员或结束的活动未被误投。
13. `lovpenEditorialRenderingVerified=true`；长文目录由最终 HTML 根据 H2/H3 生成并位于第一章
    之前，canonical Markdown 没有重复 TOC；小字资料就地、低调、多项分行，未堆在文末。

官方端点、字段限制与状态码见 [references/official-api.md](references/official-api.md)。

## References

- [已有草稿操作](references/existing-draft-operations.md)
- [文章状态契约](references/article-state-contract.md)
- [结果契约](references/result-contract.md)
- [Lovpen 编辑渲染交接](references/lovpen-editorial-rendering.md)
- [Skill 组合](references/skill-composition.md)
