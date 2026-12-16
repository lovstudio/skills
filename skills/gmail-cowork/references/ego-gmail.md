# 用 ego-browser 操作 Gmail

读取与操作 Gmail 都通过 `ego-browser`（ego lite Chromium），用户已在其中登录 Gmail。开工前先
`ego-browser skill` 读当前版本指南，脚本用 `ego-browser nodejs` 跑。下面是 Gmail 这个站点特有的做法与易错点。

## 空间与收尾

- 一个用户目标用一个 TaskSpace，跨回合沿用；读取与发送分别收尾。
- 本回合浏览器工作做完后，用单独一条脚本 `await task.finish({ keep: [] })` 收尾；需要把某页留给用户
  （例如登录、或让用户亲手完成某一步）时改用 `await task.handOff()`，并结束回合说明用户要做什么。
- 登录、验证码、二次验证等只能由用户完成：`handOff()` 交给用户，不猜凭据、不绕过。

## 加载陷阱：别用 hash 深链

Gmail 是单页应用。直接 `goto` 到 `#search/<query>/<threadId>`、`#settings/accounts` 这类 hash 深链，
在自动化下经常停在 `Loading…` 不渲染（`document.body.innerText` 只有 “Compose … Loading...”）。可靠做法：

1. 先 `goto` 到 `https://mail.google.com/mail/u/0/#inbox`，轮询等 `tr.zA`（会话行）出现，确认应用已加载。
2. 再操作：改 hash 仍可能不切视图，**优先用界面**——点搜索框 `input[name="q"]`、输入查询、`Enter`；
   设置页点右上角齿轮进入，而不是 `goto #settings`。
3. `goto` 到 Gmail 常只到 `document.readyState="interactive"`、到不了 `load`，会抛导航超时；这不是失败，
   在当前页继续轮询你要的元素即可。

## 定位一封邮件

```text
点 input[name="q"] → fill 查询（如 subject:(…) 或 发件人/关键词）→ Enter → 轮询 tr.zA 出现
```

- 结果列表第一行 `tr.zA >> nth=0` 可能是**零尺寸占位行**（点它报 “zero-sized bounding box”）。改为按主题
  文字点开：`span.bog:has-text("<主题片段>")`，或 `text=<主题里的唯一片段>`。
- 打开线程后等 `h2.hP`（主题标题）可见即为进入线程。
- 同一主题多封、或长转发链：按发件人 `span.gD`（`email` 属性）与时间 `span.g3` 核对是正确的那封；拿不准
  列候选让用户选。

## 读懂线程

- 展开后的每封在 `div.adn`；正文在 `div.a3s`。用 `get_page_text` 或 `page.evaluate` 批量取：
  发件人（`span.gD` 的 `name`/`email`）、收件人（`span.g2`）、时间（`span.g3` 的 `title`）、正文
  `innerText`、附件（`.aZo` / `.aQH`）、正文链接（`div.a3s a[href]`）。
- 折叠的旧邮件要先点开才有 `div.a3s`。
- 回读 `div.adn` 数量与最后一封，确认读到的是最新；只读到部分时在交付里写明覆盖范围。
- 附件内容：不要用点击打开附件链接（链接安全）；需要内容时用宿主文件读取能力处理下载后的文件，或请用户给路径。
  正文里的外部链接先核验域名，可疑不打开。

## 起草并发送回复

**只在用户明确同意发送后执行发送；否则只把草稿交给用户。**

1. 打开目标线程（上面的定位流程），等 `h2.hP` 可见。
2. 点回复：`loc=role:button[name="Reply"]`（回退 `span.ams.bkH`、`div.amn span.ams`、`[data-tooltip="Reply"]`）。
3. 核对发件人（From）：
   - 回复框头部会显示当前 From（`aria-haspopup="true"` 的发件人按钮）。默认未必是“收到邮件的那个地址”。
   - 需要用某个别名（例如 support@域名）发时，该地址必须已在 Gmail “Send mail as” 里配好；没配好就**只报给用户**，
     不从别的地址发。设置里是否已有该别名，可去齿轮 → See all settings → Accounts and Import → “Send mail as” 查。
   - 让回复自动用收件地址发：同一节的 “Reply from the same address the message was sent to”（单选）打开即可，
     Gmail 自动保存。
4. 正文：点正文框 `div[aria-label="Message Body"]`，用 `keyboard.insertText` 填入已确认的草稿（纯文本模式下
   换行会正常保留）；回读正文字数/首尾确认填入无误。
5. 发送：点 `div[role="button"][aria-label^="Send"]`（`role:button[name*="Send"]` 可能匹配到两个，用前者）。
6. **回读确认**：页面出现 “Message sent”、回复框关闭、线程 `div.adn` 数量 +1、最后一封是这封回复。向用户报告
   实际发件地址与回读结果。
7. 用户要“先存草稿”：填好正文后不点 Send，让 Gmail 自动存草稿（或关闭回复框），告诉用户草稿在 Drafts。

## 配置发信别名（仅当用户要求，且凭据由用户本人填）

添加 “Send mail as” 别名属于改账号设置：只在用户要求时做，且 SMTP 用户名/密钥/密码由**用户本人**填（宿主禁止代填凭据）。

1. 齿轮 → See all settings → Accounts and Import 标签（经界面点击进入，不要 `goto #settings`）。
2. “Send mail as” → “Add another email address” 会开一个**弹窗 Page（popup）**：用 `waitForEvent("popup")`
   接住，在其中填 Name、Email、Treat as alias，点 “Next Step »”。
3. 经典弹窗的表单提交在自动化下常被“页面无响应”看门狗打断、退回第一屏：点 Next 后用 `waitForLoadState` 静等、
   不要在跳转中途反复 `evaluate`；必要时把弹窗 `handOff()` 给用户完成。
4. SMTP 服务器/端口可代填（非机密），**用户名与密码（API Key / Secret Key / 账号密码）必须用户本人填**。
5. 提交后 Gmail 发确认邮件到该地址；若它转发进当前收件箱，可代为**点确认链接**（点验证链接不算填凭据，
   但先核验链接是 `mail.google.com` / `accounts.google.com`）。确认后回读 “Confirmation Success” 与设置里已列出该别名。

> 自动化只能做到“把凭据外的步骤走到底、停在凭据框”；凭据、验证码这类必须用户亲自完成，别尝试代填或绕过。
