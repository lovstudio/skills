---
name: lov-gmail-cowork
description: >
  Gmail 工作搭子：给一个发件人、主题或搜索，用 ego-browser 读懂这封邮件或整条线程里谁在等你回、
  对方要什么，按你的语气起草回复，并把对方要的材料做出来；发送、存草稿前先给你确认。
  Use when 帮我回这封邮件、这个线程要我回什么、draft a Gmail reply。
license: MIT
compatibility: "macOS/桌面宿主，需 ego-browser(ego lite Chromium) 已登录用户 Gmail；Python 3.9+（仅 Profile 读写用标准库）；只起草，发送与存草稿前需用户明确同意。"
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.1.0"
  card_standard: lovstudio/skill-card/v1
  content_class: authored-prose
  tags:
    - gmail
    - email
    - reply-drafting
    - cowork
    - ego-browser
---

# Gmail 工作搭子 · Gmail Cowork

给一个发件人、主题或一段搜索，读出这封邮件（或整条线程）里谁说了什么、哪些在等你回、
对方具体要什么，然后帮你把事办了：按你的语气起草回复、补上没跟进的进度、整理对方要的
材料并直接做出来。邮件只经 `ego-browser` 读取用户已登录的 Gmail，**本 Skill 默认只起草；
发送、存草稿、改设置等外发或持久动作，发送前必须取得用户明确同意**。

## Triggers

### Activate when

- “帮我回一下这封邮件”“这封怎么回比较好”“用我的语气回他一封”。
- “看看这个线程/这个人最近有什么要我回的”“我邮箱里有哪些还没回”。
- “根据这封邮件把他要的方案 / 报价 / 清单整理出来”“他附件里的东西帮我过一遍”。
- “这封 bug 反馈/合作邮件帮我处理一下”（读懂 + 查证 + 起草回复）。
- “gmail cowork 〈主题〉”“Draft a reply to this Gmail thread”“catch me up on my inbox”。

### Do not activate when

- 只要把邮件原文读出来、不需要起草或办事：直接用 `ego-browser` 读即可，不必走本 Skill。
- 飞书邮箱（Lark Mail）：交给 `lark-mail`；本 Skill 只处理 Gmail。
- 要做自动收信机器人、定时群发、按规则自动回复：本 Skill 只按单次请求起草，发送需用户确认，不建自动化。
- 需要驱动浏览器但用户点名用别的浏览器：先按用户指定，不默认换。
- 把一封长邮件改写成文章/公众号/PPT 等最终制品：先用本 Skill 读懂、起草，再交给对应写作/排版 Skill。

## Hard Rules

1. **只起草，发送需确认。** 交付默认是草稿。发送邮件、存成 Gmail 草稿、改账号设置、删除/归档邮件，
   都属于外发或持久动作，执行前必须有用户在本次对话里的明确同意（宿主安全规则：代发消息要确认）。
   一次同意只覆盖这一次这一封，不外溢到下一封。
2. **不替用户承诺。** 时间、价格、交付物、是否答应，邮件里没有依据就写成【待确认：…】，不编。
3. **浏览器用 ego-browser（规则 52）。** 不用宿主内置 Browser；先 `ego-browser skill` 读指南。
   ego 不可用时说明原因、征得同意再换其他方式。
4. **先确认读到的是最新、是对的那封。** 同名主题、长线程、转发链容易拿错；用搜索框定位、按发件人与
   时间核对，打开后回读线程消息数。Gmail 偶发卡 `Loading…`，处理见 `references/ego-gmail.md`。
5. **凭据与验证码留给用户本人。** 登录、密码、API Key、二次验证码、SMTP 密钥一律不代填（宿主禁止项）；
   需要时说明让用户自己操作。回答里不罗列收件箱里无关的邮箱地址，不外传。
6. **发件地址要对。** 回复默认用“收到邮件的那个地址”（若该别名已配）；不确定用哪个发件人时先报给用户。
7. **原话保真。** 引用对方邮件原文、金额、文件名、报错保持原样；品牌门禁只约束你新写的文字。

## User Profile (cross-session)

`skill.yaml` 声明 `user-profile/v1`。每次运行先读共享 `user` / `brand` / `workspace` /
`preferences` 与本 Skill 的 `skills.lov-gmail-cowork` 命名空间。用到的长期记录（都在
`skills.lov-gmail-cowork.records` 下）：

| 记录 | 用途 |
| --- | --- |
| `reply_style` | 用户明说过的回复风格，例如“简短、不用感叹号、落款用 Lovstudio 团队” |
| `signature` | 固定落款/签名文本（对外成果里用户的用名、称谓、机构按品牌门禁记录，见下） |
| `default_account` | 多账号时默认操作哪个 Gmail（多身份时传给定位与发送） |
| `self_names` | 别人在邮件里称呼用户时可能用的名字，用于判断“这封在找我” |
| `target_notes` | 对象，按发件人/域名记录用户明说的关系备注，例如“客户，正式一点” |
| `send_policy` | 用户明说过的发送偏好，例如“回复一律先存草稿，让我自己点发送” |

优先级：当前请求 > Skill 记录 > 共享 Profile > 默认值。用户直接说出要长期记住的偏好时，立即用
`scripts/profile_store.py record --skill-id lov-gmail-cowork --path records.<字段> --value '<JSON>' --confirm`
写入并报告保存路径；`target_notes` 先 `read` 取出合并后整体写回。不保存邮件内容、草稿、联系人列表、
凭据或推断出的关系判断。

成果里要写用户自己的姓名、称谓、机构或简介、并交到第三方手里时（代填表单、名单、署名、对外文档），
再读一次品牌门禁的记录（只读）：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-branding-consistency --pretty
```

按其中的对外用名/简介记录原文写；没有对应记录时用共享 Profile 的 `user.public_name` / `user.public_bio`，
再没有才用 `user.name`；都没有就问用户一句。对方在邮件里怎么称呼用户只是对方的习惯，不作为对外写法，
不填进姓名栏、不并列两个名字。详见 `references/user-profile.md`。

## Skill Group Composition

读取 `references/skill-composition.md`：`ego-browser` 是读取 Gmail 的浏览器通道（运行前提），本 Skill
负责读懂邮件与起草；长文写作、排版、格式转换等可选交给下游 Skill，均通过明确的文件或文本交接。

## Authorship Integrity

回复、总结与工作成果都是作者型文本，且会以用户名义发给真实的人。起草前按
`references/authorship-integrity.md` 建立证据台账（哪些来自邮件原文、哪些来自用户确认、哪些是待确认的
推断），不编造用户的经历、态度、承诺、数字或因果。

## Workflow (MANDATORY)

**按顺序执行。** 浏览器机制与易错点集中在 `references/ego-gmail.md`，用到时完整读取。

### Step 0: 环境就绪

- 读 `ego-browser skill` 的指南（规则 52 要求），确认 ego lite 可用且用户 Gmail 已登录。
- 未登录时按指南 `handOff()` 请用户登录，不猜凭据。
- 多账号时按 Profile 的 `default_account` 或当前请求指定，不凭昵称猜账号。

### Step 1: 读取用户 Profile

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-gmail-cowork --pretty
```

取 `reply_style`、`signature`、`self_names`、`target_notes`、`send_policy`、`default_account`。

### Step 2: 拆解请求

确定四件事，缺一个且会改变结果时才问用户一个问题：

1. **对象**：哪封邮件 / 哪条线程 / 哪个发件人 / 一段搜索关键词。
2. **模式**：

   | 模式 | 用户在要什么 | 典型说法 |
   | --- | --- | --- |
   | `reply` | 一封可以直接发的回复 | 帮我回、怎么回、回他一封 |
   | `catch-up` | 这封/这段线程说了什么、要我接什么 | 这个线程聊到哪了、有什么要我回 |
   | `work` | 把对方要的东西做出来（文档、清单、方案、答复） | 帮我把他要的整理出来 |
   | `inbox` | 哪些邮件在等我回 | 哪些没回、谁在等我 |

   一个请求可组合模式，例如 `work` 完成后再起草一封交付邮件（`reply`）。
3. **范围**：单封还是整条线程；时间窗；只读某账号。
4. **约束**：语气、目的（推进 / 婉拒 / 安抚 / 确认 / 查证后答复）、用户补充的事实与底线。

### Step 3: 定位邮件 / 线程

按 `references/ego-gmail.md` 用 ego-browser：**用搜索框输入查询回车**定位，不要依赖
`#search/...` 或 `#settings` 这类 hash 深链（常卡住）。按发件人与时间核对是正确的那封；
`inbox` 模式先列待回邮件，再让用户选先处理哪封。同一主题有多封时列出候选让用户选，不猜。

### Step 4: 读懂线程

- 打开线程后用 `get_page_text` / `read_page` 提取：每封的发件人、收件人、时间、正文、附件名、
  正文里的链接。回读线程消息数与最后一封，确认读到的是最新。
- 需要附件内容时：邮件附件链接不要用点击打开（链接安全）；若必须读附件内容，用宿主的文件读取能力
  处理已下载文件，或请用户下载后给出路径。正文里的外部链接按链接安全规则核验域名后再决定是否打开。
- 标注覆盖范围：读到了线程的哪几封、有没有更早的历史没展开、附件是否未下载。

### Step 5: 按模式完成任务

细则见 `references/gmail-cowork-playbooks.md`，核心要求：

- **reply**：先说清这封回复要完成什么（回答哪个问题、推进哪件事、查证后给结论），再起草。语气以
  `reply_style` 与该线程里用户历史回复的说话样本为准，其次 `target_notes`；没有样本时问用户要什么语气。
  给一封推荐稿，必要时再给一封更短或更正式的备选。邮件讲究主题行、称呼与落款，按对方语言与正式度写。
- **catch-up**：按“需要你回应的 → 决定与结论 → 进行中的事 → 其他”组织，`@你`、直接问你的问题排最前，
  每条带发件人与时间。线程很长时只覆盖读到的部分并说明。
- **work**：先列对方的要求（谁、要什么、期限、已谈定条件），再交付成果本身；每个关于用户能力、经历、
  价格、承诺的判断都要有邮件原文或用户确认作依据，否则标【待确认】。查证类问题（例如产品 bug）以真实
  来源（代码、文档、数据）为准，不凭通用印象答。交付后附一封可随成果发出的邮件草稿。
- **inbox**：按紧急程度给出待回列表，每项一句话说明为什么要回，再问用户先处理哪封。

### Step 6: 交付

1. 先给结论：要回什么 / 发生了什么 / 做好了什么。
2. 回复草稿放进代码块，含建议的**主题行**、正文与落款，方便复制。明确写“未发送”。
3. 列出依据（引用自哪封/哪段原文、时间）和覆盖范围（读到线程的哪几封、附件是否看过、哪些没读到）。
4. 待确认项放在用户一眼能看到的位置。

### Step 7: 发送（仅在用户明确同意后）

用户明确同意发送后，按 `references/ego-gmail.md` 的发送流程用 ego-browser：打开线程 → 点 Reply →
核对/选择发件地址 → 填入已确认的草稿正文 → 点 Send → **回读确认“Message sent”、回复框关闭、线程消息数 +1**。
用户要“先存草稿”时存成 Gmail 草稿而不发送。发送后向用户报告实际发件地址与回读结果。

## Interpretation Rules

- Gmail 的 `#search` / `#settings` 等 hash 深链在自动化下常停在 `Loading…`：先开 `#inbox` 让应用加载，
  再用搜索框输入查询回车；详见 `references/ego-gmail.md`。
- 搜索结果列表里第一行可能是零尺寸占位行，按主题文字点开那封，不要盲点第一行。
- 回复默认发件人未必是收到邮件的那个地址：核对 From；需要用别名发而该别名未配 send-as 时，告诉用户先配置，
  不擅自从别的地址发。
- 线程预览、搜索摘要可能被截断，只能当提示，不能当完整原话引用。
- 附件与外部链接默认可疑：不盲目点开邮件里的链接；要读附件内容用文件读取能力处理下载后的文件。
- 只读取用户当前已登录的账号；别的设备上、已删除或未同步的邮件看不到。

## Dependencies

- `ego-browser`（ego lite Chromium，已登录用户 Gmail）：读取与操作 Gmail 的唯一浏览器通道（规则 52）。
- `lov-branding-consistency`：读者可见文本的品牌与语境门禁（声明依赖）。
- Python 3.9+（仅标准库）：`scripts/profile_store.py` 读写共享 Profile。
- 读取 PDF、Office 等附件时使用宿主已有的文件读取能力。
