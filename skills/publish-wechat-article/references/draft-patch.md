# 原草稿局改与回读

用户说“改结尾，其他别动”时，先锁定公众号、草稿 ID、同组文章序号与获准的段落。只读任务止于快照。若原稿已有播放器、编辑器里的原创声明、特殊组件或空封面 ID，不要通过整篇替换试错。已发布文章不在这条流程中。

## 读取

```bash
python3 scripts/read_draft.py --media-id MEDIA_ID --index 0 --app-id APP_ID \
  --wechat-secret-locator WECHAT_SECRET_LOCATOR --gateway-key-locator GATEWAY_KEY_LOCATOR \
  --output PRIVATE/before.json
```

数据来自网关的同一篇文章，快照包含正文和素材，按私密文件保管，不覆盖旧文件，不提交或外发。标题相同不能代替 ID。网页编辑器的 appmsg_id 与网关的 media_id 属于不同标识，应从同一稿件核实映射。

## 核对改动范围

用核准的原段落和新段落写本地 `edits.json`。每项必须是按正文顺序列出的连续完整段落，保留标点、空格与大小写。前后段落数可以不同。将基线占位符换成读取结果中的 `articleSha256`。

```json
{
  "article_sha256": "BASELINE_SHA256",
  "changes": [
    {"old": ["旧结尾第一段。", "旧结尾第二段。"], "new": ["核准的新结尾。"]}
  ]
}
```

```bash
python3 scripts/draft_patch.py --before PRIVATE/before.json --edits PRIVATE/edits.json
```

返回 `prepared` 和段落位置。重复段落、跨图表、跨链接、播放器所在段落都会阻断。仅此命令不会修改微信。若需改动标题、媒体位置、图表或链接，另列允许的字段与预期值，按 [已有草稿操作](existing-draft-operations.md) 走专项核验。不要扩大局改范围来消除差异。

## 保存与验收

1. 在 ego-browser 打开同一篇稿件，按 [编辑器核对](editor-enrichment.md) 记录当前封面、原创和推荐语。再次读取原稿，核对散列未变。若有用户正在编辑的内容先停下，保护现场。
2. 获准写入后，只在编辑器内选中计划中的原段落进行替换，保留其他段落和媒体。已有素材缺失时先走 [播放器恢复](player-recovery.md)。保存为草稿，关闭并重开同一篇，核实编辑器字段。用读取命令将重载结果存为 `PRIVATE/after.json`。
3. 按以下命令核对变更。纯文本稿省略 `--media-package`。命令比较原稿身份、非目标字段、未改区域的正文及样式、图片、表格、播放器身份与前置段落。视频号临时地址可以刷新。该检查只比较快照，不判断素材授权、实际播放或原创资格。

```bash
python3 scripts/draft_patch.py --before PRIVATE/before.json --edits PRIVATE/edits.json \
  --after PRIVATE/after.json --media-package ARTICLE_DIR
```

仅检查首次插入播放器的结果时，使用 `--after PRIVATE/after.json --media-package ARTICLE_DIR`，不传局改文件。此时返回 `media_verified`，仍需核对正文、设置和手机实播。任何环节中断都先重读同一草稿，确认有没有部分生效。不要自动回滚、再次粘贴全文或另建草稿。

媒体稿获准正式发布后，在主流程的 `submit` 命令附加 `--approved-snapshot PRIVATE/after.json --media-package ARTICLE_DIR`。使用保存重载后已核准的快照。默认网关在提交前再次读取，发现版本或绑定变化立即停止。一次只核对指定文章，多图文推送须逐篇核实并取得整组发布授权。
