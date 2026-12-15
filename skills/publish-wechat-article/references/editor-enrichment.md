# 公众号编辑器补全契约

当网关 `draft/add` 未覆盖用户要求的可见字段时，使用已登录的公众号网页编辑器补全。这是创建草稿后的第二阶段，不是可选的人工备忘。草稿的 `thumb_media_id` 被清空后（例如在公众号助手里改过），官方 `draft/update` 会返回 40007，这时的正文修改也可以走这里。

## 两类 API 的边界

公开 `api.weixin.qq.com/cgi-bin/draft/add` 与 `draft/update` 可写标题、正文、封面、作者、`digest`、阅读原文与评论开关。其中 `digest` 对应后台可见的摘要/文章推荐语，写入后必须经 `draft/get` 或编辑页回读。

- `draft/add` 返回 `media_id` 只能证明远端草稿存在。
- 公开接口文档没有原创声明字段。实测追加 `copyright_type`、`original_article_type`、`creation_source_type` 或 `article_type=original` 时，请求可以成功，但 `draft/get` 不返回这些字段，后台也不勾选原创。
- 旧版编辑器通过登录态私有端点 `mp.weixin.qq.com/cgi-bin/operate_appmsg` 保存原创声明，字段带文章序号后缀，例如 `copyright_type0=1`。2026-10 起的新版 ProseMirror 编辑器只剩约 22 个命名表单字段，没有 `js_file_id`、`cdn_url0`、`data_seq`。照旧复制表单提交，会丢掉表单不再携带的设置，所以本 Skill 不再直接调用该端点，写入改在编辑器界面完成。
- 回读前不得把草稿写成 `draft_ready`，也不得进入正式发布。

编辑器界面与页面数据都没有兼容性承诺，会随公众号后台版本漂移。只在用户已授权、已登录且目标草稿明确的会话里操作；Cookie 与 token 不得落盘或进入收据。

## 网页端与 API 交替修改的副作用

- 网页编辑器保存（含声明原创）：测试稿实测，`thumb_media_id` 保留，`draft/update` 照常可用。编辑器会重新序列化正文；观察到它去掉 class 属性和空 span、保留内联样式，网关的 Lovpen class 保真回读因此不再适用，改用可见文字、图片顺序与编辑页快照核对。
- 公众号助手里改标题：`draft/get` 的 `thumb_media_id` 变空，`cover_info` 多出一条全 0 的 `16_9` 裁剪。封面还在，以编辑页页面数据里的 `cdn_url`、`cdn_235_1_url`、`cdn_1_1_url`、`cdn_url_back` 保存；空 `thumb_media_id` 不等于封面丢失。网关把空值原样并进更新请求，`draft/update` 因此返回 40007 invalid media_id；在测试稿上显式提交空 `thumb_media_id` 复现了同一错误。
- `draft/update` 会把网页端声明的原创重置为未声明，并重写编辑页的封面 `cdn_url`。原创声明要放在所有 API 写入之后；之后再走 API，就要重新声明并 `verify`。

## 字段契约

```json
{
  "original": {
    "requested": true,
    "typeObserved": "文字原创",
    "copyrightTypeObserved": 1,
    "authorObserved": "示例号",
    "verified": true
  },
  "recommendation": {
    "requested": "雨落在屋檐和树叶上，声音有什么不同？",
    "observed": "雨落在屋檐和树叶上，声音有什么不同？",
    "verified": true
  },
  "cover": {
    "observedVia": "editor_page_data",
    "cdnUrlPresent": true,
    "unchanged": true,
    "verified": true
  },
  "otherFields": "platform_defaults",
  "saved": true,
  "reloaded": true
}
```

当前编辑器没有「文章类别」，不再记录目标分类。

## 推荐语写法

- 默认 8–24 个中文字符，一句即止。
- 优先用文章中的张力、反差或关键判断造一个小记忆点。
- 不复述标题，不写章节摘要，不用“干货”“必看”“一篇读懂”等泛化词。
- 有梗但不强行抖机灵；优先准确，其次才是俏皮。

## 持久化验收

1. 写入前快照包含标题、作者、推荐语、原创状态、正文与封面；未指定字段列入保持不变集合。
2. 只修改计划中的字段；`otherFields: platform_defaults` 表示其他字段不主动改变。
3. 声明原创前必须由用户明确确认其拥有原创权利；`verify --expect-original` 要求显式的 `--confirm-original-rights`，不绕过声明或协议提示。
4. 界面上出现“文字原创”或保存提示，只说明操作被接受。随后在新页面重新打开同一草稿：页面数据必须出现 `"copyright_type":1`，可见原创行必须显示「文字原创 · 作者: X」。页面里另有一个写着「未声明」的隐藏模板元素，必须按可见性过滤，既不能把它读成“未声明”，也不能把隐藏的已声明模板读成“已声明”。同时逐字比较推荐语，确认正文与封面 `cdn_url` 没变。
5. 重载丢失或无法可靠观测的字段保持 pending，不从 DOM 瞬时状态推断已保存。

## 编辑器界面流程（ego-browser）

`scripts/enrich_via_wechat_web_api.py` 只读不写。`snapshot` 与 `verify` 都在 agent 的 task space 里新开临时页打开草稿，读完立即关闭，避免闲置编辑页自动保存覆盖之后的修改。token 只在页面里用来拼编辑页 URL，不打印、不落盘；浏览器报错里出现的 token 会被脱敏。以下情况脚本失败关闭：未登录、读到的不是目标草稿、不是新版 ProseMirror 编辑器、页面数据没有 `copyright_type`。

原创声明的完整步骤：

1. 用户确认原创权利。在 ego-browser 中复用同一个 task space；未登录时 `task.handOff()` 请用户扫码，再 `takeOverTaskSpace(id)` 接回。
2. 运行 `snapshot --task-space ID --appmsg-id APPMSG_ID --output EDITOR_BEFORE.json`。快照里 `original.copyrightType` 已是 1、且可见行已显示「文字原创」时，跳过第 3 步，直接 `verify`。
3. 在工作页打开 `https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit&type=77&appmsgid=APPMSG_ID&token=TOKEN&lang=zh_CN`。TOKEN 从已登录页面的 URL 读取，不打印。然后：
   1. 点可见的「文章设置」。它是右下角的折叠按钮，点后页面滚到正文下方的设置区。
   2. 找到可见、文字以「原创」开头的 `.origined__setting-group` 行（曾用 class 是 `js_original_apply_cell`，以文字为准），点行内文字为「未声明」的元素（`.js_unset_original_title`），打开原创弹窗。不要直接用 `clickHit` 加 `.origined__setting-group` 作用域：它取最后一个可见行，会落到「赞赏」「付费」「留言」上。
   3. 弹窗 `.weui-desktop-dialog` 应只有声明类型（文字原创 / 无需声明）、作者、白名单、快捷转载和协议勾选；作者显示为纯文本。确认选中「文字原创」（`input.weui-desktop-form__radio` 为 checked）、作者等于预期，白名单与快捷转载保持平台默认。「我已阅读并同意《微信公众平台原创声明及相关功能使用协议》」（`input.weui-desktop-form__checkbox`）通常已预先勾选；没有勾选时用 `task.handOff()` 交给用户本人勾选，不得代为同意。
   4. 弹窗 DOM 里有两个「确定」，其中一个隐藏；只点能通过命中测试的那个（见下方 helper）。
   5. 等可见原创行变为「文字原创 · 作者: X」，再点能命中的「保存为草稿」。
4. 运行 `verify --before EDITOR_BEFORE.json --expect-original --confirm-original-rights --receipt RECEIPT.json`。通过才记 `draft_ready`；同目录会写出 `RECEIPT.after.json`。
5. 关闭工作页，或 `task.finish({ keep: [] })`。

ego-browser 的 `page.click("text=…")` 要求唯一匹配，遇到重复按钮会报错。按命中测试点击：

```js
const clickHit = async (page, text, scopeSelector, label) => {
  const point = await page.evaluate(({ text, scopeSelector }) => {
    const scope = scopeSelector
      ? Array.from(document.querySelectorAll(scopeSelector)).filter((e) => e.getBoundingClientRect().width > 0).pop()
      : document;
    if (!scope) return null;
    for (const element of scope.querySelectorAll("button, a, span, div")) {
      if ((element.innerText || "").trim() !== text) continue;
      const r = element.getBoundingClientRect();
      const x = r.left + r.width / 2;
      const y = r.top + r.height / 2;
      const hit = document.elementFromPoint(x, y);
      if (r.width > 0 && hit && (hit === element || element.contains(hit))) return { x, y };
    }
    return null;
  }, { text, scopeSelector });
  if (!point) throw new Error("no clickable " + text);
  await page.mouse.click(point.x, point.y, { label });
};
// await clickHit(page, "文章设置", null, "打开文章设置");
// await clickHit(page, "确定", ".weui-desktop-dialog", "确认声明文字原创");
// await clickHit(page, "保存为草稿", null, "保存为草稿");

// 「未声明」要先按文字定位原创行，再在行内命中测试。
const clickUndeclared = async (page) => {
  const point = await page.evaluate(() => {
    const row = Array.from(document.querySelectorAll(".origined__setting-group"))
      .find((e) => e.getBoundingClientRect().width > 0 && (e.innerText || "").trim().startsWith("原创"));
    for (const element of row ? row.querySelectorAll("*") : []) {
      if ((element.innerText || "").trim() !== "未声明") continue;
      const r = element.getBoundingClientRect();
      const x = r.left + r.width / 2;
      const y = r.top + r.height / 2;
      const hit = document.elementFromPoint(x, y);
      if (r.width > 0 && hit && (hit === element || element.contains(hit))) return { x, y };
    }
    return null;
  });
  if (!point) throw new Error("no clickable 未声明");
  await page.mouse.click(point.x, point.y, { label: "打开原创声明" });
};
```

保存成功后，编辑页左侧「历史版本」会新增一条「网页版 手动保存」。这只是辅助信号，完成与否仍以 `verify` 为准。

## 在编辑器里替换正文图片

1. 先 `snapshot` 记录写前状态。正文是 innerHTML 最长的 `.ProseMirror[contenteditable="true"]`；数图片时排除 `.ProseMirror-separator`。
2. 把目标图片滚动到视口中央，用鼠标点击其中心选中（出现 `.ProseMirror-selectednode`），再悬停让工具条出现。点能命中的「替换」（`.edui_mask_edit_meta`），不要点隐藏的 tooltip。
3. 在「选择图片」弹窗里，对 `input[type="file"][accept^="image/bmp"]` 调 `page.setInputFiles` 上传本地图片（单张小于 1 MiB 的 JPG/PNG）。等文件名出现在弹窗里，点这张图片的卡片，再点能命中且未禁用的「确定」。
4. 确认图片总数不变、只有目标图片的地址变了，再点「保存为草稿」。
5. 运行 `verify --before EDITOR_BEFORE.json --allow 'body.images.N' --receipt RECEIPT.json`（N 从 0 起算；需要锁定新图时再加 `--expect`）。重载后没有观察到任何变化，或变化落在计划路径之外，都会失败；通过才记 `draft_saved`。
