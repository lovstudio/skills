---
name: lov-wdb-cowork
description: >
  微信工作搭子：给定联系人或群名，读本地微信会话，帮你起草回复、追进度、整理待办，并把对方要的活做出来。Use when: “帮我回一下张三”“看看XX群有没有人找我”“draft a WeChat reply”。
license: MIT
compatibility: "macOS 本地微信 4.x，需已完成密钥准备的 lov-wdb-cli；Python 3.9+；识别群里 @我 需 zstandard 模块或 zstd 命令（缺少时退回文字匹配）；语音转文字需 whisper.cpp 的 whisper-cli 与 ggml 模型，SILK 语音另需 Python 包 pilk，OPUS 语音另需 ffmpeg。"
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.4.2"
  card_standard: lovstudio/skill-card/v1
  content_class: authored-prose
  tags:
    - wechat
    - reply-drafting
    - cowork
    - agent-context
---

# 微信工作搭子 · WeChat Cowork

给一个聊天对象（人名、备注、群名或账号），读出这段微信会话里谁说了什么、哪些在等你
回应、你平时在这里怎么说话，然后帮你把事办了：起草回复、补上漏看的进度、整理对方要
的东西并直接做出来。数据只经 `lov-wdb-cli` 的隔离副本读取，**本 Skill 从不发送消息**。

## Triggers

### Activate when

- “帮我回一下张三”“这条怎么回比较好”“用我的语气回 XX 一句”。
- “看看产品群里最近有没有人找我 / @我”“XX 群这两天聊了啥，我该接哪些话”。
- “根据我和李总的聊天，把他要的方案 / 报价 / 清单整理出来”“他发的文件帮我过一遍”。
- “他转来的那份聊天记录帮我理一下”“把群里那张聊天记录卡片里说的事列出来”。
- “她发了好几条语音，帮我听一下说了啥”“把这几条语音转成文字，再按她的意思出方案”。
- “我微信上有哪些消息还没回”“哪些人在等我回复”。
- “Draft a reply to my WeChat chat with Alex” / “catch me up on the WeChat group and tell me what needs my answer”.

### Do not activate when

- 只要原始聊天记录、联系人资料、朋友圈、统计或 SQL：交给 `lov-wdb-cli`。
- 分析两个人的感情、“他爱不爱我”：交给 `lov-do-they-love-me`。
- 分析整个好友与群的网络结构：交给 `lov-wdb-networkx-analysis`。
- 把 WDB 导出的每日回顾 Markdown 做成日报：交给 `lov-wechat-daily`。
- 只要把一张聊天记录卡片原样导出成 HTML 页面或分享链接，且已安装 `lov-wdb-export`：交给它。会话里先要读懂、
  确认是哪一张卡片时由本 Skill 做到交接为止（见 Step 4）。
- 要求自动发送、定时群发或做自动回复机器人：本 Skill 只起草，不发送，也不操作微信界面。
- 只给了聊天截图、没有本地数据：先用图片理解读截图，再按本 Skill 的回复规则起草。

## Hard Rules

1. **只读，不发送。** 交付的回复永远是草稿；不点微信、不模拟键鼠、不调用任何发送接口。
2. **不替用户承诺。** 时间、价格、交付物、是否答应，聊天里没有依据就写成【待确认：…】，不编。
3. **先确认看到的是新的。** `context` 报 `coverageGap` 时看 `coverageGap.recovery.status`：
   `recovered` 表示最新一段已从搜索索引补回，但只有文字，照常工作，交付时写明“这段只有文字，
   N 条图片、语音等看不到”；`empty` / `unavailable` 时先告诉用户“最新消息没读到”，
   不把旧状态当成“现在谁在等谁”。
4. **同名不合并。** `resolve` / `context` 返回 `ambiguous` 时，列候选让用户选，不猜。
5. **私密内容按需返回。** 回答里只引用完成任务所需的原话；不输出 `wxid_`、数据库路径、表名、密钥。
6. **上下文文件是私密的。** `context`、`record` 与 `voice` 写在私有临时目录（`voice` 还有解码出的语音原音）；
   用完用 `clean` 删除，不提交、不上传、不放进交付物。语音只在本机识别，不交给任何在线转写服务。
7. **原话保真。** 引用别人说的话、接龙名单、金额、文件名保持原样；品牌门禁只约束你新写的文字。

## Workflow (MANDATORY)

**按顺序执行。** 脚本入口统一为：

```bash
COWORK="python3 $SKILL_DIR/scripts/cowork_context.py"
```

`SKILL_DIR` 未设置时，从当前 Skill 的安装目录解析。所有命令输出 JSON；退出码 0 成功，
1 出错（看 `error.stage` 与 `error.debug`），3 有同名候选（`record`：收藏对不上或有几条都对得上），4 没找到。

### Step 0: 运行环境与数据就绪

```bash
$COWORK doctor
```

- `status: ready`：继续。
- `status: degraded`：通常是微信新建了消息分库、还没有它的密钥（`messageDatabases` 里为
  false 的库）。
  - `searchIndex.readable: true`：`context` / `inbox` 会自动从已有密钥的搜索索引补回带文字的消息。
    告诉用户“最新一段只能看到文字，图片、语音等看不到”即可继续，**不要为此让用户退出微信重新登录**；
    只有用户需要那些非文字内容时，才建议用 `lov-wdb-cli` 的 `wdb_init.py status → scan / capture`
    补齐密钥（要退出微信、重新扫码登录）。
  - `searchIndex.readable: false`：告诉用户“最新的消息可能读不到”，并建议补齐密钥；用户仍要继续时照常进行，
    每次交付都标明覆盖范围。
- `status: blocked` 或找不到 `lov-wdb-cli`：停下，请用户确认本人授权的本地数据源已配置。
- `voice.ready` 说明能不能转写语音：`whisperCli`、`model`（模型文件名）、`silk`（pilk 可用）、`opus`（ffmpeg 可用），
  `mediaDatabases` 是存语音的媒体库能不能读。`model` 为 null 时另有 `brokenModels`（常见目录里断掉的软链接）、
  `otherModels`（其他应用自带、可用 `--model` 指定的模型）与 `hint`（为什么找不到、怎么办）。只在要用语音时才看；
  缺什么在 Step 4 第 5 条处理。
- 多账号时按 `--account` 指定；不要凭昵称猜账号。

### Step 1: 读取用户 Profile

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-wdb-cowork --pretty
```

用到的长期记录（都在 `skills.lov-wdb-cowork.records` 下）：

| 记录 | 用途 |
| --- | --- |
| `account` | 默认微信账号片段，传给 `--account` |
| `reply_style` | 用户明说过的回复风格，例如“短句、不用感叹号、称呼用老师” |
| `self_names` | 别人 @ 用户时可能用的名字，逐个传给 `--self-name` |
| `default_limit` | 默认取多少条消息 |
| `target_notes` | 对象，按会话显示名记录用户明说的关系备注，例如“客户，正式一点” |
| `whisper_model` | 用户指定过的 whisper.cpp 模型文件路径，传给 `voice --model` |

优先级：当前请求 > Skill 记录 > 共享 Profile > 默认值。

成果里要写用户自己的姓名、称谓、机构或简介，并且会交到第三方手里时（代填报名表或表单、名单、署名、简介、
对外文档），再读一次品牌门禁的记录。上面那条命令只返回本 Skill 自己的 records，看不到它们：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-branding-consistency --pretty
```

- 对外的用名、称谓、简介按这里的记录（例如 `public_name_policy`、`public_bio`）原文写，记录写明了适用范围的照它的
  范围用；没有对应记录时用共享 Profile 的 `user.public_name` / `user.public_bio`，再没有才用 `user.name`。用户在
  当前请求里指定了写法的，以用户说的为准；都没有就问用户一句。
- 对方在聊天里怎么称呼用户，只说明对方的习惯，不是用户对外写法的依据：不把它填进姓名栏，也不把两个名字并列
  或加括号写在一起。
- 只读。这些记录归 `lov-branding-consistency`，用户新说的对外用名或简介偏好交给它保存，本 Skill 不代写。

### Step 2: 拆解请求

确定四件事，缺一个且会改变结果时才问用户一个问题：

1. **对象**：人 / 群 / 账号；用户说“群”时加 `--kind group`，说“私聊”时加 `--kind private`。
2. **模式**：

   | 模式 | 用户在要什么 | 典型说法 |
   | --- | --- | --- |
   | `reply` | 一条或几条可以直接发的回复 | 帮我回、怎么回、接一句 |
   | `catch-up` | 我没看的那段发生了什么、哪些要我接 | 群里聊了啥、有没有人找我 |
   | `work` | 把对方要的东西做出来（文档、清单、方案、答复、表格） | 帮我把他要的整理出来 |
   | `inbox` | 哪些会话在等我 | 哪些没回、谁在等我 |

   一个请求可以组合模式，例如 `work` 完成后再起草一条交付消息（`reply`）。
3. **时间窗**：默认取最新 200 条（Profile 有 `default_limit` 时用它）；用户说“这周”“昨天”
   时用 `--days` / `--from` / `--date`；群消息很多时可加大 `--limit`。
4. **约束**：语气、目的（推进 / 婉拒 / 安抚 / 确认）、用户补充的事实与底线。

### Step 3: 找到会话

`inbox` 模式先跑：

```bash
$COWORK inbox --limit 20            # 默认按“等我回复 → 未读群 → 其他”排序
$COWORK inbox --kind private --limit 20
```

- `state: awaiting-me` 只表示私聊最后一条非系统消息来自对方；`latestSource: search-index` 表示这条
  在读不到的分库里、由搜索索引补上。`unknown` 多半是最新一条读不到、索引里也没有（图片、语音等，
  `latestMessageReadable: false`）。
- 群的 `unread` 不等于要你回，需要对重点群再跑 `context` 看 `@我`。

有明确对象时：

```bash
$COWORK resolve --target "张三"
```

`ambiguous` 时把候选的显示名、类型、最近活跃时间列给用户选（必要时加备注），再用
`--pick <username>`。

### Step 4: 生成会话上下文

```bash
$COWORK context --target "张三" --limit 200 [--days 3] [--self-name 名字] [--out DIR]
# 选过候选后：
$COWORK context --pick <username> --limit 200
```

不传 `--out` 时自动在系统临时目录建私有目录。完成后：

1. 看标准输出的 `hints`、`signals.coverageGap`（含 `recovery`）、`errors`，先处理覆盖问题。
2. **完整读取** `files.transcript`（transcript.md）。需要链接地址、原始字段或长消息全文时再读
   `files.context`（context.json），按 `m<序号>` 定位。
3. 需要文件内容时读 `attachments[].localPath`；显示“未下载到本机”时请用户先在微信里点开下载。
   显示“本机有 N 个同名文件，大小不同”时文件在本机，只是分不出这条消息对应哪一份：读
   `attachments[].candidateFiles` 里的每一份，按内容和 `modifiedAt`（紧跟在消息之后落盘的那份多半就是）
   判断，交付里写明依据；判断不了就把几份的差别告诉用户。
4. `[聊天记录]` 卡片只有标题和前几条预览（全文在 context.json 的 `record.desc`），里面的消息不在
   transcript 里。对方要的就是这份记录时，用 `record` 把里面的消息读出来：

   ```bash
   $COWORK record --context "<files.dir>" --id m12
   ```

   - 分库读得到（`origin: message-db`）时直接读这条消息。读不到（`origin: search-index`）时读用户收藏的同一张
     卡片：先请用户在微信里右键这张卡片选“收藏”，不要为此让用户退出微信重新登录。
   - 退出码 4（`not_found`）：这条消息之后还没有收藏过聊天记录，请用户收藏后重跑。退出码 3（`unmatched` /
     `ambiguous`）：之后收藏的聊天记录与这张卡片对不上，或有几条内容不同的都对得上。把 `candidates` 的收藏时间、
     标题、条数告诉用户，由用户指认后加 `--favorite <localId>` 重跑；**不要拿候选直接顶替**。
   - 成功后完整读取 `files.markdown`（`record-m12.md`），需要结构化字段时读 `files.record`。先看 `hints`：
     `selection.evidence` 为 `placeholders` 时，卡片预览里没有可比对的文字，要向用户确认读到的是不是这一份。
   - 写出的文件只带白名单字段：发言人、时间、文字、文件名与大小、链接的标题与说明和地址、来源名、视频号的作者
     与描述和时长。分享卡片的地址（`link.wechatOnly`）在微信外打不开，成品里要标注“仅在微信中可打开”；带分享参数
     的地址（`link.shareParams`）能指向分享的人，保留时告诉用户、由用户决定；视频号不带任何链接，不要自己拼。
   - 用户要图片时加 `--images`：把里面的原图和缩略图解码到 `files.mediaDir`，每个文件都用记录里的 md5 校验过，
     对不上的不采用。图片只有用户在微信里点开过这张卡片才在本机：`counts.media.status` 为 `not-found`，或有
     `missing` 时，请用户点开卡片、等图片加载完再跑一次。让用户“点开一下”读不到文字，取图片却必须点开，
     两件事互不替代。
   - 用户要把这份记录原样导出成给别人看的页面（图片内嵌、带目录，或要分享链接）时，先完整读取
     `references/chat-record-card.md`：已安装 `lov-wdb-export` 就交给它，备好交接物（收藏编号
     `selection.localId`，或这条消息在消息库里的那一行），导出完成后回来起草随成品发出的消息；没有安装时按其中
     “导出成 HTML”的做法自己做。自己写整理稿、摘要、清单时，按同一文件的“每类内容能导到什么程度”
     “给第三方的成品不能带什么”和“验收”。
5. transcript 里的 `[语音]` 只有时长；“（这里有 N 条非文字消息看不到）”的断档里也常有语音。用户要语音内容，
   或任务要靠这些语音（对方用语音提的需求、做的决定）时，在本机转成文字：

   ```bash
   $COWORK voice --context "<files.dir>" [--id m12] [--prompt "人名，术语"]
   ```

   - 语音存在媒体库（`media_N.db`）里，消息分库读不到时它通常仍读得到，所以断档里的语音也能转写。
   - 每条按时间对齐：`anchor.placement` 为 `message` 时就是 transcript 里那条 `[语音]`，发言人可信；
     `hidden-gap` 落在读不到的断档里，**看不到是谁发的**，按内容和前后文判断，判断不了写“发言人看不到”；
     `unmatched` 对不上任何消息，可能已撤回或删除，引用前先问用户。
   - 会话里常出现的人名、品牌、术语用 `--prompt` 传进去（例如用户自己的名字），能减少同音字错误；不要塞长段落。
   - 退出码 1、`error.stage: voice-runtime`：缺 whisper-cli 或模型。缺模型时把 `debug.readiness.hint` 的原因告诉用户
     （常见的是模型软链接断了）；`otherModels` 里有模型时，可征得用户同意后用 `--model` 先转写，并说明用的是哪个模型
     （base、small 这类小模型更容易听错人名和术语），用户认可的路径存进 Profile 的 `whisper_model`。不要自动下载模型。
     条目 `status: decoder-missing`：SILK 缺 pilk、
     OPUS 缺 ffmpeg。安装任何依赖前先征得用户同意，pilk 默认装在 `~/.cache/lov-wdb-cowork/voice-venv`
     （`uv venv` 后 `uv pip install pilk`）。退出码 4：这段窗口里没有语音数据，多半是还没下载到本机，请用户在微信里
     点开播放一次。
   - 成功后完整读取 `files.markdown`（`voice.md`），需要字段时读 `files.voice`。语音条数多时识别要一会儿（本机
     large-v3 模型实测 11 条约 9 分钟音频 72 秒），超过两分钟的放后台跑。
6. 读取 `references/context-contract.md` 理解各字段；读取 `references/cowork-playbooks.md`
   中当前模式的做法。

### Step 5: 按模式完成任务

细则见 `references/cowork-playbooks.md`，核心要求：

- **reply**：先说清这条回复要完成什么（回答哪个问题、推进哪件事），再起草。语气以
  transcript 末尾的“说话样本”为准，其次是 `reply_style` 与 `target_notes`；没有样本时问用户
  要什么语气。给一条推荐稿，必要时再给一条更短或更正式的备选。群里回复说明是否需要
  @ 某人（用“发言人”里的 @ 名）或引用哪条（`m<序号>`）。
- **catch-up**：按“需要你回应的 → 决定与结论 → 进行中的事 → 其他”组织，每条带时间与
  `m<序号>`，`@我` 和直接问你的问题排最前。未读超过窗口时说明只覆盖了最新多少条。
- **work**：先列对方的要求（谁、要什么、期限、已谈定的条件），再交付成果本身；成果里
  每个关于用户能力、经历、价格、承诺的判断都要有聊天原话或用户确认作为依据，否则标
  【待确认】。成果里要写用户自己的姓名、称谓、机构或简介时（代填报名表、表单、名单、署名），
  按 Step 1 读到的对外写法写，不按对方在聊天里的称呼写。交付后附一条可以随成果一起发出的消息草稿。
- **inbox**：按紧急程度给出待回列表，每项一句话说明为什么需要回，再问用户先处理哪个。

### Step 6: 交付

1. 先给结论：要回什么 / 发生了什么 / 做好了什么。
2. 回复草稿放进代码块，方便复制；多条消息按发送顺序分行或分块。明确写“未发送”。
3. 列出依据（`m<序号>`、语音的 `v<序号>` 与时间）和覆盖范围（读到哪个时间点、有没有缺口、哪段来自搜索索引只有
   文字、哪些内容来自语音机器识别、断档里语音的发言人是怎么判断的）。
4. 用户要求复制时可以用 `pbcopy` 放进剪贴板；仍然不发送。
5. 交付物（文档、表格、对外消息）里不出现 `wxid_`、数据库路径、表名或本机工具名。从聊天记录卡片导出给
   第三方的成品另外不带头像地址、`gh_` 账号、`@chatroom`、`@finder` 和带 `encfilekey` 的媒体下载地址，
   交付前用 `$COWORK leakcheck <成品文件>` 查一遍（退出码 0 才算干净；它只报类别与行号），并按
   `references/chat-record-card.md` 的“验收”逐项核对。`record` 写出的文件已按同一组规则过滤，但成品是你另写的，
   仍要查。

### Step 7: 清理

```bash
$COWORK clean --out "<files.dir>"
```

用户说要继续追同一个会话时可以保留目录到本次任务结束；`clean` 只删除带本 Skill 标记的目录。`record` 与 `voice`
的文件（含 `voice-media/` 里的原音）默认写在同一个目录里，一并删除。

## Interpretation Rules

- `isOwn: null` 表示判断不了，不等于对方发的；`othersAfterLastOwn` 只统计 `isOwn: false`。
- 引用回复的 `text` 只是回复者写的字，被引用原话在 `quoted`；判断“+1”“好的”在同意什么时必须看 `quoted`。
- `@我` 优先来自消息的 `atuserlist`，退回文字匹配时可能漏掉用别名的提及。
- transcript 里的语音只有时长，要内容先跑 `voice`；图片、视频没有内容。没转写的语音和图片、视频，涉及它们的
  结论要写明“看不到内容”。
- `voice.md` 是机器识别：人名、品牌、数字常有同音字（例如把“川”听成“船”），偶尔凭空多出“某某：”这样的人名或
  重复句子。引用原话时标明“语音转写”，关键数字、承诺请用户回听 `voice-media/` 里的原音；按意思转述时修正明显的
  同音字即可，不要把识别错误当成对方的原话。
- `[文件] …（上传未完成）` 是发送方没传完的文件（还在传、失败或取消），这条消息里没有可下载的文件，
  也不在 `attachments` 里。同一个文件可能由另一条 `[文件]` 送达（例如随后重发成功）；没有时告诉用户
  对方没传完、要请对方重发，不要让用户去微信里点开下载。
- `[聊天记录]` 是转发来的一份聊天记录：显示的是标题和前几条预览，不是全部内容，不能据此总结整份记录；
  要内容先跑 `record`。来自搜索索引的这类卡片在 context.json 里 `appType` 是 40（大聊天记录入库时的类型），
  含义与 19 相同。
- `record` 读出的消息按 `r<序号>` 编号，嵌套记录里的是 `r3.2` 这样的多级编号；引用时写编号。时间是微信的显示
  字符串（`2026-11-08 10:05`、`下午9:05`、`9:05 PM` 都有），原样引用，不要据此排序，顺序以编号为准。数条数时
  嵌套记录不算消息，按“几层、几条消息、几份嵌套记录”说。`[未识别的消息·datatype N]` 是没核对过的类型，内容
  没有读出来：告诉用户，不猜。`[账号已隐去]`、`[地址已隐去]` 这类占位是脚本换掉的，不是原话。
- `record --images` 取到的图片在每条消息的 `image`（原图，只有图片消息有）和 `thumb`（缩略图：链接的配图、
  视频号的封面、分享卡片的图标）里；为 null 表示本机没有或校验没过，成品里写成占位，不要拿别的图顶替。
- transcript 里“以下来自搜索索引，仅文字”之后的消息（context.json 里 `origin: search-index`）只有文字：
  引用回复没有被引用的原话，卡片只有标题和说明，文件只有文件名，`@我` 只按文字匹配。
  “（这里有 N 条非文字消息看不到）”按本地编号断档推算，看不到内容也不知道是谁发的；
  “（之后还有消息…）”表示最后一条是看不到的消息，此时 `lastMessageFromMe` 为 null。
- 会话列表预览 `session.lastPreview` 可能被截断，只能当提示，不能当完整原话引用。
- 消息与样本只来自本机数据库；在别的设备上发的、已删除的或未同步的消息看不到。

## User Profile (cross-session)

`skill.yaml` 声明 `user-profile/v1`。用户直接说出要长期记住的偏好（例如“以后给客户回复都用
您”“我在群里叫川哥”）时，立即写入并报告保存路径：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" record --skill-id lov-wdb-cowork \
  --path records.reply_style --value '"短句，不用感叹号"' --confirm
```

`target_notes` 是对象：先 `read` 取出现有值，合并后整体写回。不保存聊天内容、草稿、
联系人列表或任何推断出来的关系判断。详见 `references/user-profile.md`。

## Skill Group Composition

读取 `references/skill-composition.md`：`lov-wdb-cli` 是只读数据通道（上游），本 Skill 负责
理解会话与起草；把聊天记录卡片原样导出成页面优先交给 `lov-wdb-export`，长文写作、语气改写、文件格式转换等
可选交给其他下游 Skill，均通过明确的文件或文本交接。

## Authorship Integrity

回复、总结与工作成果都是作者型文本：起草前按 `references/authorship-integrity.md` 建立证据
台账（哪些来自原话、哪些来自用户确认、哪些是待确认的推断），不编造用户的经历、态度、
承诺、数字或因果。

## Dependencies

- `lov-wdb-cli`（已完成密钥准备）：提供隔离副本读取与 `chats` / `contacts` / `sql` 命令；`record --images` 另用
  它的 `decode_wechat_v4_dat.py` 解码图片。
- Python 3.9+，只用标准库；可选 `zstandard` 模块或 `zstd` 命令，用于解压 `@` 列表与本人发言样本。
- `voice` 另需：whisper.cpp 的 `whisper-cli`（`brew install whisper-cpp`）与一个 ggml 模型（`--model`、`WHISPER_MODEL`，
  或放在 `~/.cache/whisper.cpp/`，优先 large-v3）；SILK 语音需装了 `pilk` 的 Python（`--pilk-python`、
  `COWORK_PILK_PYTHON` 或 `~/.cache/lov-wdb-cowork/voice-venv`）；OPUS 语音需 `ffmpeg`。
- 读取 PDF、Office 等附件时使用宿主已有的文件读取能力。
