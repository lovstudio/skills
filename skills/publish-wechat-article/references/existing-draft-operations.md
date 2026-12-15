# 已有公众号草稿操作

本流程用于读取、局部编辑、替换封面、保存或核验已有公众号草稿。它属于 Publisher 的远端持久化职责，不负责重新创作整篇文章。

## Operating contract

- **Read before write.** 写入前取得同一草稿的标题、摘要、正文、封面、区块与保存状态快照。
- **Minimum mutation.** 只修改用户授权的字段或区块，其他可见内容列入保持不变集合。
- **Persisted truth.** DOM 变化、上传成功或接口 `ret=0` 都不是完成；保存并重新加载后的状态才是事实。
- **Single remote owner.** 新草稿、已有草稿、编辑器字段和正式发布共享 Publisher 的授权门、状态和收据，不再调用独立 Operator。

## Workflow

1. 解析精确草稿目标：优先使用 `media_id` / `appmsgid`；只有当前已登录编辑页时，仅记录无令牌的稿件标识，在页面核实所属账号。无法唯一定位时不写入。
2. 按 [文章状态契约](article-state-contract.md) 记录 before snapshot；Cookie、token、账号 ID 与未公开 URL 不进入收据。
3. 写 mutation plan：`operation`、目标路径、锚点、`allowed_changes`、保持不变字段和 `required_results`。
4. 使用当前已授权 transport 做最小修改。富文本先用可撤销探针确认落点；大段内容走编辑器真实粘贴或支持的 API，不只改 DOM。
5. 保存后重新加载同一草稿，记录 after snapshot；封面还要核对实际素材 URL 和平台裁切。
6. 网关更新由 `update_existing_draft.py` 的 `verify_update` 检查元数据、正文保真与图片顺序；编辑器路径用 `enrich_via_wechat_web_api.py snapshot` / `verify` 取得前后快照，并按 `verify_article_state.py` 的同一规则检查允许路径与 required results。
7. 只有保存、重载与状态差异全部通过时报告 `draft_saved`；读取任务止于 `draft_read`。失败时保留目标、阶段和 before/after 差异，不扩大修改范围。

## Verification command

```bash
python3 <skill-dir>/scripts/verify_article_state.py BEFORE.json AFTER.json \
  --allow 'body.word_count' \
  --allow 'blocks.prompt*' \
  --expect 'blocks.prompt.count=1' \
  --expect 'observed.saved=true' \
  --expect 'observed.reloaded=true'
```

删除草稿、覆盖整篇正文或改变共享权限属于高影响操作；即使技术上可执行，也必须取得明确授权并再次核对精确目标。

## 网关编辑入口

仅在授权同步普通图文全文时使用 `scripts/update_existing_draft.py`。先读取并传回 `--expected-sha256`。如果有原生播放器、需保留的原创声明或只改文字，请走 [局改回读](draft-patch.md)。GET 返回指定文章的 `article_sha256`；UPDATE 使用该散列拒绝过期编辑，并在原 media_id/index 上合并明确字段。更新响应不是完成证据，必须再次 GET 和验证。命令与限制见 SKILL.md 的 2.1 节。普通图文草稿编辑不要求 Computer Use。

## 空 `thumb_media_id`、40007 与原创重置

- 在公众号助手里改过的草稿，`draft/get` 仍正常，但 `thumb_media_id` 变为空。封面还在，以编辑页页面数据里的 `cdn_url` 保存，不得据此报告封面丢失；要确认封面，用 `enrich_via_wechat_web_api.py snapshot` 读编辑页的 `cdn_url`。
- 网关把空 `thumb_media_id` 原样并进更新请求，`draft/update` 就返回 40007 invalid media_id；在测试稿上显式提交空值复现了同一错误。只在网页编辑器里保存（含声明原创）不会清空 `thumb_media_id`，`draft/update` 照常可用，所以不要把 40007 归因成“网页端编辑过”。
- `update_existing_draft.py` 读到空 `thumb_media_id` 就在上传图片前停止；若仍收到 40007，会再 `draft/get` 一次，按回读结果写 `diagnosis.cause`：`blank_thumb_media_id`（封面 ID 为空）、`invalid_thumb_media_id`（补丁自带的素材无效）或 `unknown`。回读确认内容未变时，状态回到 `draft_read`。
- 恢复办法二选一：在 `--metadata-json` 里显式给出有效的 `thumb_media_id`（封面会换成该素材；原封面的素材 ID 可经网关 /material/list 按封面图比对找回，复用后封面不变），或按 [编辑器补全契约](editor-enrichment.md) 走界面流程：`snapshot` → 编辑器内修改并「保存为草稿」→ `verify --allow <计划路径>`，通过才记 `draft_saved`。不要 `draft/add` 新建替代稿。
- `draft/update` 会把网页端声明的原创重置为未声明，并重写编辑页的封面 `cdn_url`。需要原创的草稿，API 更新后要重新声明并 `verify`。
- 编辑器保存会去掉 class 和空 span、保留内联样式，Lovpen class 保真回读不再适用，以可见文字与图片顺序为准。
