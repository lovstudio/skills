# 草稿 transport 选择

## LovStudio 统一网关（默认）

所有微信公众号 API 请求都由 `https://api.lovstudio.ai/wechat/official-account` 发出：

```text
本地 Markdown
-> 当前品牌 Profile 的永久 endcap + 生效活动
-> 按分享封面策略生成最终封面及收据
-> lov-image-decorator 为必要正文图片生成 Caption 派生图 + 收据
-> lovpen-cli --format wechat
-> lov-env-management 解析密钥
-> uni-api 固定出口
-> stable_token
-> media/uploadimg + material/add_material
-> draft/add 或 draft/update + draft/get
-> freepublish/submit + freepublish/get（仅获授权公开发布时）
```

本地只访问 LovStudio 后端，不需要将当前家庭、办公或移动网络 IP 加入微信白名单。AppSecret 与网关 API Key 不作为 CLI 明文参数，也不写入文章、收据或日志。

`draft/add` 返回后必须先把 `media_id` 写入回执，再调用 `draft/get`。即使回读或保真校验失败，也要保留同一草稿的 `media_id`，不得通过再次 `draft/add` 重试。原生 `mp-common-videosnap` 回读时先核对 `data-id`、`data-nonceid`、`data-username` 等身份字段，再允许微信接管其 Shadow DOM、尺寸与签名资源；文章其他节点仍执行严格保真校验。

常规草稿创建必须由 `lovpen-cli` 直接生成 `--format wechat` 复制态 HTML。该产物来自 Lovpen 的 `wechat-browser-copy` / `extractWechatClipboardHTML` 链路，根节点是 `section.lovpen-renderer`，正文样式已内联；仅原生 `mp-common-videosnap` 的 Shadow DOM 可保留组件隔离 `<style>`，文章正文其他位置不得出现 `<style>`。发布脚本只替换本地图片 `src`，不通过 BeautifulSoup 或 Markdown 重建正文；替换前后核对 style、class、span、table 与 img 数量，并比较忽略图片 `src` 后的全文 SHA-256。`--format standalone` 是独立网页契约，必须拒绝，不能再压缩投影成微信正文。

Lovpen 渲染前先按 [Profile 驱动的出版组件](editorial-components.md) 验收永久品牌尾注、个人卡片与当前生效活动，再完成正文图片 Caption 判断。需要补充证据、归属或解释的图片通过 `lov-image-decorator` 生成派生文件；不需要 Caption 的图片保持原样。文章链只接受显式 Caption，不使用默认 fallback 代替编辑判断。详细契约见 [image-caption-preparation.md](image-caption-preparation.md)。

按 [分享封面策略](share-cover.md) 核验成品和收据。带标才需要上游 Logo 合成器。

## OneShot 旧直连链路

用于持续创作、账号连接和本地素材管理。当前真实链路为：

```text
Markdown 草稿
-> 安全存储中的公众号凭据
-> stable_token
-> material/add_material 上传封面
-> draft/add
-> mediaId + syncedAt
```

当前边界：

- 支持公众号文章与贴图草稿。
- 文章正文由 Markdown 转为微信内联样式 HTML。
- 文章只上传封面；草稿中的其他图片不会自动进入文章正文。
- payload 尚未传作者、摘要和阅读原文 URL。
- `synced` 只表示远端草稿创建成功。
- 当前应用代码没有注册 `freepublish/submit` 或 `freepublish/get`。

该链路只作为显式诊断兼容项，不再作为默认 transport。不要把 OneShot 的默认 Logo 封面或品牌文字卡带入通用文章。

## 其他直连工具（兼容）

`baoyu-post-to-wechat` 等工具可用于兼容旧流程，但其 API 直连会重新引入本机 IP 白名单，不用于默认路径。

调用前完整读取该 Skill 的 `SKILL.md`，并注意：

- API 主链实际止于 `draft/add`；日志中的 “Published successfully” 仍按 `draft_created` 解释。
- 浏览器文章脚本的 `--submit` 在当前实现中仍以保存草稿为主；以公众号后台回读为准。
- 配置路径属于该 transport，不要复制或迁移 OneShot Keychain 内容。

## 已登录公众号后台

适合需要可见编辑器、人工检查排版、API 字段不覆盖，或 `thumb_media_id` 为空、`draft/update` 返回 40007 的场景。默认浏览器是 ego-browser（ego lite），它不对外开放 CDP：

1. 复用当前已登录的 ego-browser task space；未登录时 `task.handOff()` 请用户扫码。
2. 打开公众号草稿编辑器，核对目标账号。
3. 上传封面和正文图片，填写标题、作者、摘要、正文及可选设置。核对封面成品与本次策略一致。
4. `digest` 已由公开草稿 API 写入；原创声明按 [编辑器补全契约](editor-enrichment.md) 在编辑器界面完成。未指定的设置保持平台默认。
5. 保存草稿后重载同一篇，回读标题、推荐语、原创状态、封面和非目标开关；不以单次 DOM 变化或“已保存”提示代替回读。
6. 用户明确要求公开发表时再执行发表动作，并从已发表列表重载回读。

SPA/富文本编辑器会重渲染。每次写入后重新取得元素引用；DOM 中出现内容不等于保存成功。

编辑器界面操作必须满足以下约束：

- 只复用用户已授权的登录会话，不读取、复制或持久化 Cookie/token。
- 写入前用 `enrich_via_wechat_web_api.py snapshot` 记录正文、封面 `cdn_url` 与原创状态；读不到时不写入。
- 保存后用 `verify` 在新页面重新打开同一草稿，观察目标字段；不可观测时保持 `draft_enriching`。
- 页面结构漂移时失败关闭，不回退为复制表单提交 `operate_appmsg`，也不回退为公开 `draft/update` 的伪原创字段。
- 完成后关闭编辑页，避免闲置页面自动保存，覆盖之后的修改。

## 更新现有草稿

`POST /draft/update` 经固定出口调用微信同名接口。网关请求包含 `app_id`、`app_secret`、`media_id`、`index`、`expected_article_sha256` 和对象类型的 `articles` 补丁。先通过 `/draft/get` 取得散列，不从旧收据猜测。所有未明确修改的受支持字段保持现值；返回成功后仍需 GET 回读。当前网关支持 news 图文，不处理原创声明。

`draft/update` 要求有效的 `thumb_media_id`：

- 草稿在公众号助手里改过后，`draft/get` 照常可用，但 `thumb_media_id` 变空，封面只以编辑页 `cdn_url` 保存（不是封面丢失）。网关把这个空值原样合并进更新补丁，微信返回 40007 invalid media_id；在测试稿上显式提交空 `thumb_media_id` 复现了同一错误。只在网页编辑器里保存（含声明原创）不会清空它，`draft/update` 照常可用。
- `update_existing_draft.py` 读到空 `thumb_media_id` 时，在上传图片前停止；更新仍返回 40007 时再回读一次，在错误信息和收据 `diagnosis` 里写明成因（`blank_thumb_media_id`、`invalid_thumb_media_id` 或 `unknown`）。恢复办法：在 `--metadata-json` 里显式给出有效的 `thumb_media_id`（封面会换成该素材；原封面的素材 ID 可经网关 /material/list 按封面图比对找回，复用后封面不变），或按 [编辑器补全契约](editor-enrichment.md) 在编辑器界面修改。不要 `draft/add` 新建替代稿。
- `draft/update` 会把网页端声明的原创重置为未声明，更新收据的 `warnings` 会提示。需要原创的草稿，API 更新后要重新声明并 `verify`。
