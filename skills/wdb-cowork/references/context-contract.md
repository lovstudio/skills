# 上下文构建器契约（`scripts/cowork_context.py`）

脚本只调用 `lov-wdb-cli`：`wdb_init.py status`（定位账号与数据目录）、`wdb_cli.py contacts`
（解析对象）、`wdb_cli.py chats`（取消息）与 `wdb_cli.py sql`（会话表、联系人表、群信息、
`@` 列表、本人发言样本、私聊最后发送者、新分库缺密钥时的搜索索引 `message_fts.db`，聊天记录卡片
所在的那一行消息和收藏库 `favorite.db`，以及存语音的媒体库 `media_N.db`）。语音转文字在本机完成：解码用
`pilk` 或 `ffmpeg`，识别用 whisper.cpp 的 `whisper-cli`，都是子进程，不联网。
所有读取都经 `lov-wdb-cli` 的隔离副本（只复制库文件与 WAL，不碰 `-shm`），脚本本身不打开
任何微信数据库，也不读取密钥文件。

## 命令

| 命令 | 作用 | 典型耗时（2,400 张消息表、约 7 GB 的账号） |
| --- | --- | --- |
| `doctor` | 依赖、账号、各消息分库能否解密；有分库读不到时再看搜索索引能否兜底（`searchIndex`） | 约 5 秒 |
| `inbox` | 最近会话、未读、私聊最后一条是谁说的 | 约 10 秒（priority 排序，含最后发送者） |
| `resolve --target X` | 名称 → 候选会话 | 约 1 秒 |
| `context --target X` | 写 transcript.md 与 context.json | 约 15–20 秒 |
| `record --context DIR --id mN` | 读出一张聊天记录卡片里的每条消息，写 record-mN.json 与 record-mN.md；`--images` 另把图片解码到 record-mN-media/ | 约 1–2 秒（消息库 0.8–2.3 秒，收藏库约 0.5 秒）；`--images` 每个文件另加约 0.15 秒（60 个文件 9 秒） |
| `voice --context DIR` | 把窗口里的语音在本机转成文字，写 voice.json、voice.md 与 voice-media/ 里的原音 | 11 条、约 9 分钟音频共 72 秒（large-v3 模型，Apple Silicon，含两次媒体库快照） |
| `leakcheck FILE…` | 检查给第三方的成品里有没有账号、头像或媒体地址、本机路径 | 即时 |
| `clean --out DIR` | 删除 context 目录（连同里面的 record、voice 文件与图片、原音） | 即时 |

全局参数：`--account`（多账号）、`--keys`（传给 lov-wdb-cli）、`--wdb-cli`（指定 wdb_cli.py）。
退出码：0 成功；1 出错（`error.stage`、`error.message`、`error.debug`）；3 `ambiguous`（`record` 另有 `unmatched`）；
4 `not_found`（`voice`：窗口里没有语音）；5 `leakcheck` 查到了不该出现的内容。

`lov-wdb-cli` 的查找顺序：`--wdb-cli`、`WDB_CLI`、`~/.agents/skills/lov-wdb-cli/…`、
`~/.claude/skills/lov-wdb-cli/…`、`~/.codex/skills/lov-wdb-cli/…`；`wdb_init.py` 取同一个 Kit 内的
`skills/wdb-init/scripts/wdb_init.py`，也可用 `WDB_INIT` 指定。

## 对象解析

- `contacts --match` 做子串匹配；同一账号来自多张联系人表时合并，优先 `contact` 表那一行。
- 匹配等级：备注、昵称、微信号、账号或显示名**完全相同**为 `exact`，前缀为 `prefix`，包含为 `contains`。
- 只有一个 `exact`，或总共只有一个候选时自动选中；否则返回 `ambiguous` 与最多 15 个候选
  （显示名、类型、是否有会话、未读、最近活跃时间）。
- 原值是完整账号（`…@chatroom`、`wxid_…`、`gh_…`）时也作为候选，覆盖已删除好友与旧账号。
- 类型：`group`（`@chatroom`）、`private`、`work-contact`（`@openim`，企业微信）、`official`（`gh_`）、`system`。

## 取消息

`chats --contact Msg_<md5(username)>`：用完整聊天表名精确命中一个会话，避免 `--contact`
的子串匹配把别人的会话混进来；结果再按 `source.tableName` 过滤一次。默认取最新 200 条，
可用 `--days`、`--from`、`--to`、`--date`、`--query` 缩小。

## 输出文件

`context` 默认在系统临时目录新建 `lov-wdb-cowork-*` 私有目录（0700），文件权限 0600，
目录内放 `.lov-wdb-cowork` 标记；`clean` 只删除有这个标记的目录。`record` 默认把文件写进 `--context`
所在的这个目录（同样 0600，图片在其中的 `record-<序号>-media/`），`clean` 一并删除；见“record：聊天记录卡片里的消息”。

### transcript.md

1. 头部：覆盖缺口警告（如有）、会话类型与人数、我在窗口内的发言数与最近一次发言、窗口
   起止、未读、我最后发言之后别人发了几条、`@我` / `@所有人`、未发送草稿、群公告。
2. `## 消息`：按天分组，每行 `m<序号> HH:MM 说话人[ ★@我][ ★@所有人]：内容`；多行内容缩进
   四格；超过 800 字截断并指向 context.json。插入两条分隔线：“以下为未读”“以上是我最后一次发言”。
3. `## 会话里的文件`：每个文件的消息序号、发送人，以及“本机可读”“未下载到本机”或“本机有 N 个同名文件，
   大小不同”（见“文件定位”）；没传完的占位不列（见“消息渲染”的 74）。
4. `## 发言人`：窗口内其他人的发言条数；群里 @ 名与显示名不同时写出 @ 名。
5. `## 我在这个会话里的说话样本`：最多 `--style-samples` 条（默认 20）本人文字发言，新→旧，
   附中位长度、带表情比例、结尾习惯。
6. `## 未覆盖的数据`：读取过程中的错误。

### context.json

| 字段 | 含义 |
| --- | --- |
| `target` | `displayName`、`kind`、`username`、备注、昵称、`isMuted`；群另有 `memberCount`、`owner`、`announcement` |
| `self` | 本人在本会话的昵称、群昵称、用于文字匹配 `@我` 的名字 |
| `window` | `start`、`end`、`count`、`limit`、`truncated`（更早的消息没取：读到的条数达到 `--limit`，或并入补回的行后裁掉了更早的）、过滤条件 |
| `session` | `unreadCount`、`hasDraft`、`draft`、`lastActiveAt`、`lastPreview`、`lastPreviewSender` |
| `signals` | 见下节 |
| `participants` | 窗口内其他发言人：显示名、条数、@ 名 |
| `ownStyle` | 样本统计与 `samples[]`（时间、原文） |
| `messages[]` | `id`、`time`、`speaker`、`senderId`、`isOwn`、`type`、`appType`、`text`、`display`、`quoted`、`link`、`record`（聊天记录卡片的 `title` 与 `desc`，`desc` 是前几条预览的全文、一行一条；其他消息为 null；卡片里的消息用 `record` 命令读）、`file`、`finder`、`mentionsMe`、`atAll`、`origin`（`message-db` 或 `search-index`）、`hiddenBefore`（这条之前有几条看不到的非文字消息）、`source` |
| `errors` | 读取错误，含 `stage`；`coverage` 表示有分库无法解密，`search-index` 表示搜索索引也读不到 |

`senderId` 与 `source` 只用于本机回读，不得出现在交付物里。

## signals

| 字段 | 含义 |
| --- | --- |
| `unreadCount` | 微信会话表记录的未读数 |
| `unreadCoveredByWindow` | 未读是否都在窗口内；false 时只能说“最新 N 条” |
| `unreadStartId` | 第一条未读的序号（按“最新 unreadCount 条”推算） |
| `lastOwnId` / `lastOwnAt` | 窗口内我最后一条发言；窗口内没有时 `lastOwnAt` 取自说话样本 |
| `othersAfterLastOwn` | 我最后发言之后 `isOwn: false` 的条数；窗口内没有我的发言时统计整个窗口 |
| `lastMessageFromMe` | 窗口最后一条是不是我发的 |
| `mentionsMe` / `atAll` | `@我` / `@所有人` 的消息序号 |
| `mentionMethod` | `atuserlist`（解压消息 `source` 中的 `<atuserlist>`）、`text`（只按 `@名字` 文字匹配）或 `atuserlist+text`（窗口里有来自搜索索引的行，这些行只能按文字匹配） |
| `coverageGap` | 只在“取最新消息”模式下判断：会话最后活动时间比消息库读到的最后一条晚 5 分钟以上（且不早于 `--from` / `--days` 的起点）时给出 `sessionLastActiveAt`、`windowEnd`（消息库读到的最后一条，补回的行不算）、`unreadableDatabases`、`recovery` |

最常见的原因是微信新建了消息分库（如 `message_4.db`），而密钥清单还没有它的 key；
`lov-wdb-cli` 的 `chats` 会跳过没有 key 的库而不报错，所以必须由本脚本比较时间来发现。
读不到的分库名优先取 `chats` 返回的 `meta.uncoveredDatabases`；没有这个字段时才逐库探测。

`coverageGap.recovery`（见下节“搜索索引兜底”）：

| 字段 | 含义 |
| --- | --- |
| `status` | `recovered` 补回了行；`empty` 索引读得到，但这之后没有带文字的消息；`unavailable` 索引也读不到 |
| `source`、`textOnly`、`since` | 固定为 `search-index`、true；`since` 是补读的起点（消息库读到的最后一条，或窗口起点） |
| `recoveredCount`、`firstId`、`lastId` | 补回几条、在窗口里的序号范围 |
| `hiddenCount` | 按本地编号断档算出的、补回的行之间（及之前）看不到的非文字消息条数 |
| `hiddenAfterLastOwn` | 其中位于我最后一条可见发言之后的条数 |
| `hiddenTail` | 会话最后活动晚于补回的最后一条：之后还有看不到的消息，条数未知 |
| `truncated` | 索引里这段时间的行多于 `--limit`，只补了最新的，更早的没补，也算不出第一条之前的断档 |
| `error` | `unavailable` 时的原因（不含路径与账号） |

信号按合并后的窗口重算：`othersAfterLastOwn` 只数看得到的行，看不到的条数另见
`hiddenAfterLastOwn` / `hiddenTail`；`hiddenTail` 为 true 时 `lastMessageFromMe` 与 `unreadStartId`
记为 null（最后一条看不到，未读也数不准）；`unreadStartId` 往前数时把断档的条数也算进去。
`status: unavailable` 时与旧版一致：`othersAfterLastOwn`、`unreadStartId`、`lastMessageFromMe` 都记为 null。

## 发言人姓名

`显示名 = 备注 > 群昵称 > 昵称 > 引用里出现过的名字 > 微信号 > 账号`；`@ 名 = 群昵称 > 昵称`。
群昵称来自 `contact.db` 的 `chat_room.ext_buffer`：顶层字段 1 是成员，成员字段 1 是账号、字段 2
是群昵称。不同账号的显示名相同时追加账号末 4 位区分，不合并。

## 本人发言样本

对每个消息分库执行：`Msg_<md5>` 关联 `Name2Id`，取 `user_name` 等于本人账号、`local_type`
为 1（文字）或引用回复的消息，按时间倒序取 N 条后合并。本人账号取自账号目录名
`<账号>_<4 位十六进制>` 去掉后缀；目录名不是这个形状时不取样本。正文是 zstd 压缩的 BLOB
时用 `zstandard` 模块解压，没有模块时用 `zstd -dcq`，两者都没有时跳过。

## 搜索索引兜底（message_fts.db）

新分库没有密钥时，不必让用户退出微信、重新扫码登录去抓密钥：微信的全文搜索索引
`message/message_fts.db` 已在密钥清单里，并且实时更新。以下结构在 2026-11-09（macOS 微信
4.1.15）真实库上核对过：

- 虚表 `message_fts_v4_{0..3}` 用微信自带的分词器（`MMFtsTokenizer`），隔离副本里打不开；
  正文在 FTS5 内容影子表 `message_fts_v4_{0..3}_content`，列 `c0..c6` 依次是 `acontent`、
  `message_local_id`、`sort_seq`、`local_type`、`session_id`、`sender_id`、`create_time`（秒）。
- `name2id` 用 rowid 对应 `username`；`session_id` 与 `sender_id` 都靠它换成账号。
- `message_local_id` 就是消息表的 `local_id`（= rowid），`sort_seq` 与消息表完全一致；
  每个分库里会话的编号从 1 连续递增。
- 带文字的消息才进索引：文本（`local_type` 1）、名片 42（昵称）、位置 48（`地址 \x08 地点名`），
  以及几乎所有 appmsg（`appType << 32 | 49`），正文是 `标题 \x08 说明`：文件只有文件名、引用回复只有
  回复的字、视频号是 `作者 \x08 描述`、接龙是完整名单、转账红包是“微信转账 \x08 收到转账 X 元”。
  图片 3、语音 34、视频 43、表情 47、系统消息 10000 都不在索引里。
- 索引里的 `local_type` 是消息入库时的类型，之后被原地改写的行不会更新：文件传完之前是 74，
  传完后消息库里改成 6，索引里仍是 74；大聊天记录入库时是 40，下载完后消息库里改成 19，索引里仍是 40
  （见“消息渲染”）。

`context` 的做法：

1. 四张内容表合成一条 `WITH … UNION ALL` 查询（每次 `sql` 调用都要复制约 1 GB 的隔离副本，
   查询必须合并），取会话里 `create_time ≥ since` 的行，按时间倒序取 `--limit` + 1 条以判断截断。
   `since` 是消息库读到的最后一条的时间；窗口为空时是 `--from` / `--days` 的起点，没有起点就从头取。
2. 按（时间, 本地编号）去掉与已读到的消息重复的行，转成与 `chats` 同形的消息（`origin:
   search-index`，`source` 只有 `localId` 与 `sortSeq`，不含路径），交给同一套渲染：卡片按 appType
   标签显示，引用回复显示“↩ 回复（被引用的原话看不到）”，文件只按文件名找本机副本（没有字节数可核对，
   同名多份的处理见“文件定位”）。
3. 按本地编号排序数断档：相邻两条之间缺的编号就是看不到的非文字消息，写在后一条的
   `hiddenBefore`；补读从新分库第一条开始（窗口里有读到的消息，或没有起点过滤）且没截断时，
   第一条之前缺的编号也算。会话最后活动晚于补回的最后一条时 `hiddenTail: true`。
4. 合并后超过 `--limit` 时只保留最新的 `--limit` 条（`window.truncated: true`）。
5. 补回的本人文字发言并进说话样本。

`transcript.md` 里，第一条补回的行之前写“—— 以下来自搜索索引，仅文字 ——”，断档处写
“（这里有 N 条非文字消息看不到）”，`hiddenTail` 时末尾写“（之后还有消息，非文字，看不到）”，
头部说明补回的条数、序号范围与看不到的条数。

局限：只有带文字的消息；同一秒内的非文字消息、几个新分库同时缺密钥时编号重叠，断档会少算；
`--date`、`--to`、`--query` 不走“取最新消息”模式，不检测缺口，也不补读。微信一直在写索引，
拿不到稳定副本时重试一次；磁盘剩余空间要能放下约 1 GB 的副本。

## 私聊最后发送者（inbox）

微信会话表对私聊不记录最后发送者。脚本在每个可读消息分库里列出存在的 `Msg_<md5>` 表，
用一条 `UNION ALL` 取每张表最后一条非系统消息的发送者与时间，再跨库取最新。得到的时间比
会话最后活动早 5 分钟以上（或哪个分库里都没有）时，视为最新消息在读不到的分库里。

有分库读不到时，这些私聊再用一条查询问搜索索引：每个会话取不早于会话最后活动时间的最后一行
（`row_number() OVER (PARTITION BY session_id …)`）。查到了说明最新一条是带文字的消息，
据此判断发送者：`latestSource: search-index`、`latestMessageReadable: true`。查不到说明最新一条
是图片、语音等非文字消息，发送者看不到：`latestMessageReadable: false`，状态记为 `unknown`。
这里不放宽 5 分钟：放宽会把“文字之后对方又发了一张图”误判成我最后发言。`meta.searchIndex`
给出查了几个、补上几个与失败原因。

## 消息渲染

`messageType` 来自 `lov-wdb-cli`。appmsg 的真实类型在 `appType`（`local_type = appType << 32 | 49`）。
下表的标签都在真实载荷里核对过内容特征（2026-11-09，微信 4.1.15；74 核对于 2026-11-10，40 核对于 2026-11-16）：

| appType | 标签 | 核对特征 | 显示 |
| --- | --- | --- | --- |
| 3 | 音乐 | title 为歌名、des 为歌手 | 标题｜说明 |
| 4 | 视频链接 | B 站等视频分享，带播放量 | 标题｜说明 |
| 5 | 链接 | 公众号文章，`url` 为 mp.weixin | 标题｜说明，`link.url` 进 JSON |
| 6 | 文件 | title 为文件名，带 `totallen` | 文件名 + 本机可读 / 未下载 |
| 19 | 聊天记录 | 带 `recorditem`，des 为前几条预览 | 标题｜预览（transcript 里截到 80 字，全文在 `record.desc`） |
| 24 | 笔记 | 无 title、des 为正文、带 `recorditem` | 正文 |
| 33、36 | 小程序 | 带 `weappinfo` | 标题｜说明 |
| 40 | 聊天记录 | 大聊天记录入库时的类型：索引正文是 `标题 \x08 说明`，说明是多行的 `发送人: 内容` 预览，嵌套的记录写成 `发送人: [聊天记录]` | 来自搜索索引：同 19；消息库里的 40 没见过，显示为 `[卡片·40] 标题` |
| 51 | 视频号 | `finderFeed` 内含 `nickname`、`desc` | 作者：描述 |
| 53 | 接龙 | title 以 `#接龙` 开头、含完整名单 | 全文，不截断到 120 字 |
| 57 | 引用回复 | 由 `lov-wdb-cli` 解析为 `quote` | ↩ 回复 某人「原话」：回复 |
| 62 | 拍一拍 | 由 `lov-wdb-cli` 解析为 `pat` | [拍一拍] 文本 |
| 74 | 文件 | 文件传完之前的占位：title 为文件名，带 `totallen`、`fileuploadtoken`、`status` 0，没有 `attachid` / `cdnattachurl` / `aeskey` | 来自搜索索引：同 6；消息库里仍是 74：文件名（上传未完成），不算附件 |
| 2000 | 转账 | 带 `wcpayinfo`，des 为“收到转账 X 元” | des（去掉“如需收钱…”） |
| 2001 | 红包 | 带 `wcpayinfo` | des |

74 的两种来源要分开看（在同一账号 2025-10 起 13 个月的记录上核对）：

- 同一行（会话、本地编号、时间都相同）在搜索索引里标 74、在消息库里是 6：这条消息入库时是 74，传完后微信
  把它原地改成 6，补上 `attachid`、`cdnattachurl`、`aeskey`、`overwrite_newmsgid`，索引里的类型没有跟着改。
  索引里标 74 的 5,353 行标题全是文件名；落在可解密分库的 5,325 行里，5,302 行在消息库已是 6，23 行仍是 74。
  同一条消息在索引里只有一行，没有同一会话、同一编号同时标 74 和 6 的。
- 所以**来自搜索索引的 74 按文件处理**：显示 `[文件] 文件名`，按文件名找本机副本（没有字节数可核对）。
  2026-11-08 至 11-10 没有密钥的新分库里，这样的消息有 27 条，26 条定位到了本机文件。索引分不出其中
  极少数没传完的占位（约 0.4%），它们会显示成“未下载到本机”。
- **消息库里仍是 74 的行没传完**（还在传、失败或取消，库里分不出）：载荷里没有可下载的附件，显示
  `[文件] 文件名（上传未完成）`，`file` 为 null，不进 `attachments` 与“会话里的文件”。这 23 行里有 13 行在
  同一会话另有同名、同字节数、同 md5 的 6，都是另一次发送（`fileuploadtoken` 不同）：4 行是同一人随后重发
  成功，9 行是别人更早发过。占位不算附件，同一个文件也就不会列两次。

40 与 74 是同一种模式（2026-11-16 在同一账号上核对）：

- 搜索索引里 `local_type = 40 << 32 | 49` 的行共 212 条（91 个会话）。2026-11-08 之前的 199 条都落在可解密
  分库，按会话、本地编号、时间在消息库里全部找到了同一行：197 条已是 19 且 `download_status = 2`，另 2 条是
  57。这些消息入库时是 40，记录下载完后微信把它原地改成 19，索引里的类型没有跟着改。之后的 13 条在没有密钥的
  新分库里。
- 所以**来自搜索索引的 40 按聊天记录处理**：显示 `[聊天记录] 标题｜说明`，`record` 里带标题和说明全文；
  `appType` 仍是索引里的 40。212 条用这套渲染过了一遍：210 条有说明（一行一条 `发送人: 内容`，44 条的预览里
  有嵌套的 `[聊天记录]`），2 条只有标题。索引分不出其中极少数别的类型（199 条里 2 条），它们也会显示成聊天记录。
  这类消息在会话表里的预览是 `[Chat History]`。
- 消息库里仍是 40 的行没有见过（上面 199 条里一条也没有），载荷没核对过，所以不起名，仍显示 `[卡片·40] 标题`。
- 索引里只有标题和前几条预览，记录里的每条消息不在索引里。`context` 也不展开卡片里的消息，要内容用
  `record`（见下一节）。

其他 appType 显示为 `[卡片·编号] 标题`，不猜语义。本地类型：3 图片、34 语音（`voicelength`
毫秒换算成秒）、43 视频、47 表情、42 名片（`nickname`）、48 位置（`poiname` + `label`）、
50 通话（“通话时长 mm:ss”）、10000 系统消息。

## record：聊天记录卡片里的消息

```bash
python3 scripts/cowork_context.py record --context <files.dir 或 context.json> --id m12 \
  [--source auto|message-db|favorite] [--favorite LOCAL_ID] [--images] [--out DIR]
```

`--id` 是 `context.json` 里一条 `record` 非空的消息。按这条消息的 `origin` 走两条路，写出的结构相同：

| 路 | 什么时候走 | 读哪里 |
| --- | --- | --- |
| 消息库 | `origin: message-db`（分库读得到） | 这条消息自己：按 `source` 的 `databasePath`、`tableName`、`rowid` 读 `message_content`，内容在 `recorditem` 里 |
| 收藏库 | `origin: search-index`（分库读不到）；或加了 `--source favorite`、`--favorite` | `<dbDir>/favorite/favorite.db` 的 `fav_db_item`（`type = 14`）：用户在微信里右键收藏的同一张卡片 |

消息库这一行读不出内容时（没有 `recorditem`，或 XML 残缺）报错并提示改走收藏库；来自搜索索引的消息加
`--source message-db` 会被拒绝。两条路都只读，经 `lov-wdb-cli` 的隔离副本。

### 选哪条收藏

收藏库里没有能把一条收藏对回原消息的记录，只能比对内容：40 条收藏里只有 10 条的 `source` 带 `createtime`，
都对不上任何一张卡片消息的时间（最新一条收藏的 `createtime` 只比收藏时间早 10 秒，卡片却是几小时前收到的）。
`record` 取最新 50 条 `type = 14` 的收藏，按下面的规则选，**对不上就不选**：

1. 收藏时间（`update_time`）早于这条消息 5 分钟以上的不算：卡片要先收到才能收藏。
2. 卡片预览（`record.desc`）要与收藏的第一层条目逐条对上：预览一行一条 `发言人: 内容`，依次对应前几条；多行文字
   占几行，过长的文字以 `...` 截断；非文字条目在预览里是 `[图片]`、`[聊天记录]`、`[文件] 文件名` 这类标签
   （随发送方的系统语言变化，见到 `[Photo]`、`[圖片]`、`[Link]` 等），只要求以 `[` 开头。
3. 收藏带标题时（从卡片收藏的带，多选消息收藏的不带），标题要与卡片的标题相同。
4. 通过 1–3 的收藏里，有文字对上或标题相同的才算数。都没有时（预览里全是标签、收藏也没有标题）证据只有发言人和
   消息类型：只认这条消息之后最新的那条收藏，`selection.evidence` 记为 `placeholders`，`hints` 要求向用户确认。
5. 算数的收藏只有一条，或几条的第一层内容完全相同（同一张卡片收藏了几次，取最新）时选中；内容不同的有几条时不选。

| 结果 | 退出码 | 标准输出 |
| --- | --- | --- |
| 选中 | 0 | 见“输出” |
| `not_found`：这条消息之后没有收藏过聊天记录 | 4 | `hint`：请用户右键收藏这张卡片后重跑 |
| `unmatched`：之后的收藏都对不上 | 3 | `candidates`（最多 5 条）、`candidateCount`、`hint` |
| `ambiguous`：几条内容不同的收藏都对得上 | 3 | 同上 |

`candidates[]` 每项：`localId`、`favoritedAt`、`title`、`messages`、`records`、`firstSpeakers`（第一层前三位发言人）、
`previewMatches`、`titleMatches`。把收藏时间、标题、条数告诉用户，用户指认后用 `--favorite <localId>` 读那一条
（`selection.method: user-picked`；它与卡片对不上时 `hints` 要求在交付里写明；编号不存在时报错，退出码 4）。
没选中时不写任何文件。

规则 2 的依据（2026-11-16，同一账号四个可解密分库）：9,678 张带预览的卡片与自己的第一层条目比对，9,376 张对上
（其中 1,490 张的预览里没有文字、只有标签），302 张对不上（约 3%，结果是多问用户一次）。规则 3 的依据少：
搜索索引里的卡片与之后的收藏按规则 2 对上的共 11 对，其中 5 对标题相同，另 6 对标题不同（预览全是标签）、
被规则 3 排除；标题相同是否总能代表同一张卡片，没有更多样本可核对。

### 输出

默认写进 `--context` 所在的私有目录（没有标记时新建一个），文件权限 0600，`clean` 一并删除：
`record-<序号>.md` 给人读，`record-<序号>.json` 是同一份内容的结构化版本。

`record-<序号>.json`：

| 字段 | 含义 |
| --- | --- |
| `origin` | `message-db` 或 `favorite` |
| `target` | 这张卡片在会话里的 `id`、`time`、`speaker` |
| `title` | 卡片标题 |
| `selection` | 怎么确定读的是这张卡片。消息库：`method: source-row`，`preview` 是预览与内容的比对结果（对不上为 null）。收藏库：`method`（`preview-match` / `user-picked`）、`localId`、`favoritedAt`、`newest`、`preview`（`lines`、`items`、`texts`：预览几行、对上几条、其中几条是文字）、`titleMatches`、`evidence`（`text` / `title` / `placeholders` / `none`）、`sameContentFavorites` |
| `counts` | `levels`（层数）、`messages`（消息条数，不含嵌套记录本身）、`records`（嵌套记录份数）、`byType`、`unrecognized`（未识别的 `datatype` → 条数）、`emptyRecords`（只有标题、没读出内容的嵌套记录）、`redacted`（被换成占位的处数）、`urls`（`links` 带地址的链接数、`shared` 其中带分享参数的、`wechatOnly` 其中仅在微信中可打开的、`dropped` 因含账号类内容没输出的、`strippedParams` 去掉的登录态参数个数）、`media`（没加 `--images` 时为 null，见“图片”） |
| `items[]` | 第一层的消息，见下 |

`items[]` 每项的键是固定的：

| 键 | 含义 |
| --- | --- |
| `id` | `r<序号>`；嵌套记录里的消息是 `r3.2`、`r3.2.1` |
| `level` | 层级，从 1 开始 |
| `speaker` | 发言人显示名；没有时为 null |
| `time` | 微信的显示字符串，原样保留（`2026-11-08 10:05`、带秒、`下午9:05`、`9:05 PM` 都有），不要据此排序，顺序以 `items` 的先后为准 |
| `type`、`datatype` | 类型名与原始编号，见“条目类型” |
| `text` | 文字消息的原文（保留换行） |
| `quote` | 引用回复：`speaker`、`text`。被引用的是卡片、图片等时原始内容是一整段 XML，只取其中的标题，取不出写 `[引用了一条非文字消息]` |
| `file` | `name`、`bytes` |
| `link` | `title`、`desc`、`source`（公众号名或来源名）、`url`（没有或不能输出时为 null）、`wechatOnly`（分享卡片的地址，在微信外只是跳转壳页面）、`shareParams`（地址里带的分享参数名，没有为空数组） |
| `finder` | `author`、`desc`、`durationSeconds`；不带任何地址 |
| `record` | 嵌套的聊天记录：`title`、`desc`（预览）、`items`（结构相同） |
| `image` | 加了 `--images` 且取到原图时：`file`（相对输出目录的路径）、`bytes`、`format`；否则为 null。只有图片消息有 |
| `thumb` | 同上，缩略图：图片的小图、链接的配图、视频号的封面、分享卡片的图标 |

`record-<序号>.md` 的头部写来源、对应的会话消息、层数与条数、只有占位的类型及条数、链接地址与图片的条数、
未识别与被隐去的条数；`## 记录` 之下每条一行 `r<序号> [时间] 发言人：内容`，嵌套记录的消息缩进四格，多行文字、
链接的地址和缩略图的路径写在后续行，再缩进四格。

### 白名单、地址与占位

写出的文件只带上表的字段，与 `chat-record-card.md` 的“给第三方的成品不能带什么”一致。头像地址、
`wxid_` / `gh_` / `@finder` 账号、`@chatroom`、带 `encfilekey` 的媒体下载地址、本机路径所在的字段一概不读。

链接地址（2026-11-16，消息库 2,567 条链接、收藏库 60 条）：

- 字段两边叫法不同：收藏库是 `weburlitem/clean_url`、`link`、`stream_weburl`，消息库是 `link`、`weburlitem/link`、
  `streamweburl`、`weburlitem/url`。同一条里有几个字段时内容全部相同（消息库 1,768 条、收藏库 31 条都是），取第一个。
  消息库 2,559 条有地址，收藏库 51 条有；没有的只给标题。
- 只收 `http://`、`https://`。地址两次 URL 解码后仍有账号类内容的不输出（`counts.urls.dropped`，上面这些链接里是 0）。
- 公众号文章地址偶尔带着当时的登录态：`key`、`uin`、`pass_ticket`、`exportkey` 这四个参数去掉，其余原样
  （消息库里去掉了 9 个，`counts.urls.strippedParams`）。
- 分享参数（`srcid`、`sharer_shareinfo`、`sharer_shareinfo_first`、`share_code`、`sharer_shareid`、
  `sharer_sharetime`）不是账号，但能指向分享的人：留在地址里，名字列在 `link.shareParams`，`hints` 要求告诉用户、
  由用户决定去不去掉（消息库 1,466 条、收藏库 23 条带）。
- 带 `liteappshareditem` 的分享卡片（36）的地址是 `search.weixin.qq.com`（或 `weixin.qq.com`）的跳转地址，在微信外
  只是一个壳页面：照常输出，`link.wechatOnly: true`，成品里要标注“仅在微信中可打开”；参数里带搜索的问题文字。
- 视频号（22、23）不输出任何地址：`finderFeed` 里的媒体地址带 `encfilekey`，也没有在微信外能用的地址
  （见 `chat-record-card.md`）。

发言人自己写进正文的网址属于原话，保留；但正文、标题、发言人名里出现上述不能带的内容时，整段换成
`[账号已隐去]`、`[群账号已隐去]`、`[地址已隐去]`、`[本机路径已隐去]` 并计入 `counts.redacted`（四个分库 104,599 个
条目里有 2 处）。写文件前脚本对两份成品再查一遍这组内容（与 `leakcheck` 是同一组正则），查到就报错、不写。

### 图片（--images）

图片不在数据库里。用户在微信里点开过卡片之后，文件落在
`<账号目录>/msg/attach/<会话用户名的 md5>/<YYYY-MM>/Rec/<16 位十六进制 id>/Img/`，是微信 4.x 的加密图片
（开头 6 字节 `07 08 56 32 08 07`）。`--images` 找到这个目录，用 `lov-wdb-cli` 的
`skills/wdb-query/scripts/decode_wechat_v4_dat.py` 逐个解码到输出目录的 `record-<序号>-media/`（0700，文件 0600），
并用记录里的 md5 校验；**对不上的不采用**。核对于 2026-11-16（同一账号：606 个会话有 `Rec` 目录，1,054 个目录里
有图片，共 6,874 个文件，开头全是这 6 个字节）：

- 文件名按位置：第 i 条（从 0 数，嵌套记录也占一个位置）是 `i`，它是嵌套记录时里面第 j 条是 `i_j`，缩略图再加
  `_t`。6,874 个文件里 `i` 2,579 个、`i_t` 3,713 个、`i_j` 269 个、`i_j_t` 312 个；再深一层只见到 1 个文件，名字是
  `i_j_k`，解码后 md5 对上。脚本按同一规则读任意层，第三层及更深只有这 1 个文件的依据。
- 校验值：原图是 `fullmd5`，缩略图是 `thumbfullmd5`；字节数在收藏库里叫 `fullsize`、`thumbfullsize`，在消息库里叫
  `datasize`、`thumbsize`。原图只有图片消息有；缩略图在图片、链接、视频号、分享卡片、视频上都有。没有 md5 的
  （消息库里视频号、位置的缩略图）没法校验，不取。
- 认目录：`Rec/<id>` 从文件名看不出是哪张卡片的，脚本按内容找，即加密文件比明文多 15 字节的头和 1–16 字节的填充，
  在这个会话的各个 `Rec/*/Img` 里数“大小差在 16–31 字节”的文件，取最多的那个（并列取最近改动的），再逐个解码
  校验。最新一条收藏：15 张原图全部对上的目录只有一个。消息库里 1,951 张带字节数、会话里有图片目录的卡片：960 张
  认出了目录（934 张目录里的文件全部符合，14 张有两个并列的目录），991 张没有（多半没点开过）。
- 消息库的卡片其实有直接的对应：`Rec/<id>` 的 id 以 ASCII 写在这条消息的 `packed_info_data` 里（上面 960 张里
  928 张）。脚本没有用它：读不到的分库里的卡片拿不到这一列，两条路统一按内容找；目录月份与消息月份不同的有 20 张，
  所以各个月份都找。
- 校验结果：最新一条收藏对应的目录 60 个文件（15 张原图、45 张缩略图）全部通过，另有 7 张缩略图记录里有 md5、
  本机没有文件；消息库抽 3 张卡片共 37 个文件全部通过；探针抽样里消息库第一层原图 10 个有 2 个 md5 对不上（不采用）。
  解码出来的都是 JPEG 或 PNG；解码器会把 `wxgf`（HEVC）转码，转码后 md5 必然对不上、不会被采用，这种情况没有见到。

`counts.media`：`status`（`ok` 找到了目录；`not-found` 本机没有这张卡片的图片，要请用户在微信里点开卡片、等图片
加载完再跑；`none` 卡片里没有带校验值的图片）、`dir`（相对输出目录）、`images` 与 `thumbs` 各有 `expected`、
`verified`、`missing`（目录里没有这个文件）、`mismatch`（解码后 md5 对不上）、`failed`（解不开）。每次重跑先清空
`record-<序号>-media/`。`files.mediaDir` 是它的绝对路径。

### 消息库里的卡片

2026-11-16 在同一账号四个可解密分库的 9,720 条 appType 19 消息上核对（微信 4.1.15）；0.2.3 写下的字段名成立，
`<?xml …?>` 的说法要修正：

- 正文是 `<msg><appmsg>…<recorditem>`，群聊里前面带 `发送人账号:\n` 前缀。`recorditem` 的文本是
  另一段 XML：`<recordinfo><datalist><dataitem datatype="…">`，一个 `dataitem` 是记录里的一条消息。
- `<?xml …?>` 声明 6,325 条写在最前面（去掉前缀后可以直接解析），220 条写在 `<msg>` 里面、直接解析会报错，
  其余没有声明。另有 3 条的内层 XML 带 XML 不允许的字符引用。脚本只在 CDATA 之外去掉声明和非法字符引用，
  CDATA 里是别人写的原话，不动；遇到 DTD 声明拒绝解析。
- 9,720 条里 9,717 条读得出来，共 104,599 个 `dataitem`（103,844 条消息、755 份嵌套记录）；1 条没有
  `recorditem`，2 条的内层 XML 残缺（CDATA 没有结尾）。
- 文字在 `datadesc`，发言人在 `sourcename`（69 个条目没有），时间在 `sourcetime`（都有）。收藏库里同一张卡片的
  字段名不同：发言人 `datasrcname`、时间 `datasrctime`，链接的标题与说明是 `weburlitem/pagetitle`、`pagedesc`
  （消息库里是 `weburlitem/title`、`desc`）；`record` 两组都认。
- 嵌套的聊天记录是 `datatype="17"`，内容内联在这个 `dataitem` 的 `recordxml/recordinfo` 里，结构相同，递归读：
  9,717 张里 432 张有 2 层，40 张有 3 层；1 份嵌套记录没有内容。脚本最多读 12 层。
- 引用回复在 `refermsgitem` 下：`displayname`、`type`（被引用消息的类型，1 是文字）、`content`。被引用的不是
  文字时 `content` 是一整段 XML（可能带 `账号:\n` 前缀），里面有账号和媒体地址，只取其中的标题；7,964 条引用里
  有 1,041 条取不出文字，写成 `[引用了一条非文字消息]`。

### 条目类型

只给核对过的 `datatype` 起名。依据有两条：条目里有这类消息的特征元素；微信在卡片预览里给这条消息写的标签
（卡片的预览列出前几条消息，非文字的写成 `[图片]` 这样的标签，在上面这些卡片的预览里逐类统计过）。条数是消息库
104,599 个条目 / 收藏库 1,095 个条目里的个数。

| datatype | `type` | 条数 | 预览里的标签、特征元素 | 写出的内容 |
| --- | --- | --- | --- | --- |
| 1 | `text` | 76,358 / 889 | `datadesc` | `text`、`quote` |
| 2 | `image` | 20,285 / 50 | `[图片]`；只有云端引用 | 占位 `[图片]` |
| 4 | `video` | 993 / 0 | `[视频]`；`duration`，`datafmt` 为 mp4 | 占位 `[视频]` |
| 5 | `link` | 2,558 / 46 | `[链接]`；`weburlitem` | `link`：标题都有，说明、来源名与地址不一定有 |
| 6 | `location` | 93 / 0 | `[位置]`；`locitem` | 占位 `[位置]` |
| 8 | `file` | 1,442 / 81 | `[文件]`；`datatitle` 是文件名 | `file`：文件名与字节数（都有） |
| 16 | `namecard` | 27 / 0 | `[公众号名片]`、`[名片]`；`datadesc` 里见到公众号账号 | 占位 `[名片]` |
| 17 | `record` | 755 / 9 | `[聊天记录]`；`recordxml` | `record`，递归 |
| 19 | `miniprogram` | 62 / 1 | `[小程序]`；`appbranditem` | `link`：标题 `datatitle`、来源名 `appbranditem/sourcedisplayname` |
| 21 | `note` | 42 / 0 | `[笔记]`；`recordxml` 里是另一组条目（文字、图片、文件） | 占位 `[笔记]` |
| 22 | `finder` | 955 / 4 | `[视频号]`；`finderFeed` | `finder`：`nickname`、`desc`，时长 `mediaList/media/videoPlayDuration`（秒；消息库 841 条有） |
| 23 | `finder-live` | 29 / 0 | `[视频号]`；`finderLive` | `finder`：`nickname`、`desc` |
| 29、32 | `music` | 22、34 / 0 | `[音乐]` | 占位 `[音乐]` |
| 36 | `link` | 9 / 14 | `[链接]`；`weburlitem` 加 `liteappshareditem` | `link`：标题、说明、来源名、地址（`wechatOnly`） |
| 37 | `sticker` | 912 / 1 | `[动画表情]`；`emojiitem` | 占位 `[表情]` |
| 38 | `product` | 7 / 0 | `[商品]`；`finderproductshare` | 占位 `[商品]` |
| 其他 | `unrecognized` | 16 / 0 | 见到 7、26、42、0 和没有 `datatype` 的条目 | `[未识别的消息·datatype N]`，内容不读 |

只给占位的类型，是内容不在记录里（图片、视频只有云端引用）或不在白名单里（位置、名片、笔记、音乐、商品）。
样本少的几类（16、21、23、29、32、38 各不到 50 条）只核对了标签和特征元素，没有逐条看内容。

## voice：语音转文字

```bash
python3 scripts/cowork_context.py voice --context <files.dir 或 context.json> [--id mN …] [--max 50] \
  [--language zh] [--prompt "人名，术语"] [--model ggml-*.bin] [--whisper-cli PATH] [--pilk-python PATH] [--out DIR]
```

### 语音在哪

语音不在消息表里。每条语音的原始数据在 `<dbDir>/message/media_N.db` 的 `VoiceInfo`：`chat_name_id`（指向同库
`Name2Id` 的 rowid，即会话用户名）、`create_time`（与消息的 `create_time` 同一秒）、`local_id`（这条消息在它所在分库里
的本地编号）、`svr_id`、`voice_data`、`data_index`。媒体库与消息分库各有密钥：消息分库还没有密钥时，媒体库常常读得到，
所以搜索索引断档里看不到的语音也能转写。2026-11-19 在一个账号上核对：两个媒体库 5,002 条语音，`data_index` 全是
`'0'`（没有分段存的），脚本按单条处理。

按 `context.json` 的窗口取：从第一条消息到 `max(最后一条消息, session.lastActiveAt)`，前后各放 1 秒；只取最新
`--max` 条（默认 50），多了 `counts.truncated: true`。

### 两种格式

| 格式 | 文件头 | 核对（同上账号） | 解码 |
| --- | --- | --- | --- |
| SILK | `\x02#!SILK_V3`（也认没有前导 `\x02` 的） | 4,998 条，2025-10 至 2026-11-18 | 装了 `pilk` 的 Python：`pilk.decode(silk, pcm, pcm_rate=16000)`，再用标准库 `wave` 写 16 kHz 单声道 WAV |
| OPUS_RAW_V1 | `#!OPUS_RAW_V1` 后接 3 字节头 `02 01 00` | 4 条，都在 2026-11-18 晚 | 头之后是「2 字节小端长度 + 一个 Opus 包」逐个排列，4 条都正好排到文件末尾；TOC 全是 `0xb8`（CELT 宽带 20 ms、单声道）。脚本封成 Ogg Opus（RFC 7845，页 CRC 自算）后交给 `ffmpeg` 转 16 kHz WAV，4 条实测时长 2.5–13 秒、识别出中文 |

其他文件头、OPUS 头不是 `02 01 00`、帧长度越界的都记为 `unknown-format`，不转写、不猜。

### 对齐到 transcript

每条语音按 `create_time` 放回 `context.json` 的消息之间（`anchor`）：

| `placement` | 含义 | 发言人 |
| --- | --- | --- |
| `message` | 同一秒（±1 秒）恰好有一条 `type: voice` 的消息，`messageId` 就是它 | 取那条消息的 `speaker` / `isOwn` |
| `hidden-gap` | 后一条消息的 `hiddenBefore > 0`（搜索索引断档），或在窗口末尾且 `recovery.hiddenTail` | 看不到：`speaker` 与 `isOwn` 为 null |
| `unmatched` | 落在读得到的一段里却对不上任何 `[语音]`，可能已撤回或删除 | null |

同一秒有两条 `[语音]` 时不硬配，按断档规则处理。`after` / `before` 是前后两条消息的序号。2026-11-19 在一个私聊上
核对：11 条语音全部落在断档里，各断档的条数与 transcript 标出的“看不到的消息”条数一致（2、3、1、5），另一处断档
（1 条）是图片，没有语音。

### 识别

`whisper-cli -m <模型> -l <语言> -np -nt -otxt --prompt <提示> -f v1.wav -f v2.wav …`：一次调用识别全部文件，模型只加载
一次，每个文件的结果写在 `<文件>.txt`，读完即删。提示默认是“以下是普通话的语音消息，使用简体中文和标点。”
（不给时 whisper 偶尔输出繁体），`--prompt` 追加在后面。不要把整段上下文塞进提示：提示里出现过的词会被凭空
写进结果，2026-11-18 一次带人名的长提示让一条语音开头多出了一个对话里不存在的“某某：”。

whisper 会写出没写完的多字节字符（2026-12-02 用 `ggml-base.bin` 带中文 `--prompt` 时实测：全角逗号 `ef bc 8c` 只写了
`ef bc`），stdout、stderr 和 `<文件>.txt` 里都有。子进程输出按 UTF-8 解码、坏字节换成替换符（只用于报错）；
`.txt` 里的残缺字节解不出任何字，直接丢掉，`voice.md` 里不会夹着 `�`。此前严格解码让整条 `voice` 抛出
`UnicodeDecodeError`、不输出 JSON。脚本里其他读子进程文本输出的地方（`lov-wdb-cli`、`wdb_init.py status`、
图片解码器）同样按 UTF-8 宽松解码。

工具查找顺序：

| 工具 | 顺序 |
| --- | --- |
| whisper-cli | `--whisper-cli`、`WHISPER_CLI`、PATH 里的 `whisper-cli`、`whisper-cpp` |
| 模型 | `--model`、`WHISPER_MODEL`，再在 `~/.cache/whisper.cpp`、`~/.cache/whisper-cpp`、`~/.local/share/whisper.cpp`、`~/whisper.cpp/models`、`/opt/homebrew/share/whisper-cpp`、`/usr/local/share/whisper-cpp` 里找 `ggml-*.bin`：按 large-v3 → large-v3-turbo → turbo → large-v2 → large → medium → small → base → tiny 取第一个（量化后缀 `-q5_0` 等不影响排序），跳过名字带 test 的；语言不是 en 时跳过 `.en` 模型。断掉的软链接（指向的文件已不存在）不算模型，单独报出 |
| pilk | `--pilk-python`、`COWORK_PILK_PYTHON`、`~/.cache/lov-wdb-cowork/voice-venv/bin/python`、当前 Python；逐个用 `-c "import pilk"` 探测 |
| ffmpeg | PATH |

缺 whisper-cli 或模型时整条命令退出码 1（`error.stage: voice-runtime`，`debug.readiness` 列出缺什么）；缺 pilk 或
ffmpeg 只影响对应格式的条目（`status: decoder-missing`）。`doctor` 的 `voice` 报同样的就绪情况（只报模型文件名，
不报路径）和 `mediaDatabases`（每个媒体库能不能读）。

找不到模型时，`readiness`（`doctor` 的 `voice` 与 `voice` 报错的 `debug.readiness` 相同）另带三项，路径以 `~` 开头、
不带用户名，也不报断链原来指向哪里（目标路径里常有私人项目名）：

| 字段 | 内容 |
| --- | --- |
| `brokenModels` | 上表目录里断掉的软链接，例如 `~/.cache/whisper.cpp/ggml-large-v3.bin` 指向的目录被删或搬走了 |
| `otherModels` | `~/Library/Application Support/*/models/` 里其他应用自带的 `ggml-*.bin`（例如 Screen Studio 的 `ggml-base.bin`），按上表顺序排；只列出来，不自动用，用户同意后经 `--model` 指定 |
| `hint` | 为什么找不到、怎么办；`voice` 的报错信息也带这一句 |

`--model` 或 `WHISPER_MODEL` 指向断掉的软链接时，报错写明“是断掉的软链接”，不再只说“不存在”。脚本从不下载模型。

### 输出

写进 `--context` 所在的私有目录（或 `--out`）：

- `voice.json`：`target`（显示名、类型）、`engine`（`asr`、`model` 文件名、`language`）、`items`。每条：`id`（`v<序号>`，
  按时间）、`time`、`seconds`、`format`（`silk` / `opus` / null）、`status`（`ok`、`decoder-missing`、`decode-failed`、
  `unknown-format`、`asr-failed`）、`text`、`audio`（`voice-media/v<序号>.wav`）、`anchor`、`speaker`、`isOwn`、`localId`。
- `voice.md`：每条一行，`- v3 2026-11-18 23:36（53.3 秒｜在 m43 之后、m44 之前，断档里看不到的消息，发言人看不到）：…`。
- `voice-media/`：解码后的 16 kHz WAV（0600），供用户回听核对；中间的 .silk、.pcm、.ogg 用完即删。

标准输出给 `counts`（`voices`、各 `status` 条数、各 `placement` 条数、`truncated`）、`files`（`dir`、`voice`、
`markdown`、`mediaDir`）与 `hints`。窗口里没有语音（或 `--id` 指定的那条在媒体库里找不到，多半是还没下载到本机）
时退出码 4。`--id` 只接受 `type: voice` 的消息序号。

## leakcheck：成品泄露检查

```bash
python3 scripts/cowork_context.py leakcheck <成品文件> [<成品文件> …]
```

查 Agent 另写的成品（文本、Markdown、HTML）里有没有不能给第三方的内容，类别与 `chat-record-card.md` 的清单一致：

| `category` | 查什么 |
| --- | --- |
| `wxid` | `wxid_` 账号 |
| `gh` | `gh_` 加 6 位以上十六进制的账号 |
| `chatroom` | `@chatroom` |
| `finder` | `@finder` |
| `media-url` | `encfilekey`（视频号等媒体的下载地址） |
| `avatar` | `qlogo.cn`（头像地址） |
| `local-path` | `xwechat_files`（本机微信目录的路径） |

查之前先去掉内嵌图片的 data URI（`dataUrisRemoved`），否则 base64 里碰巧出现的字符串会干扰结果。输出每个文件的
`status`（`clean` / `leaks`）、`hits`，以及每个类别的 `count`、`lineCount`、`lines`（前 20 个行号）；**只报类别与行号，
不回显原文**。全部干净时退出码 0，有命中时 5。PDF、docx、图片等不是文本的文件直接拒绝（查不到里面的字，会得出
假的“干净”）：先导出成文本或 HTML 再查。

## 文件定位

收到的文件在 `<账号目录>/msg/file/<YYYY-MM>/`，按消息所在月份存放，重名时追加 `(1)`、`(2)`。
脚本先查消息月份与下一个月，找不到再查全部月份，得到同名候选（`file.candidates` 是个数），再按大小判断：

1. 消息有 `totallen`（来自消息库）且有候选的字节数与它一致：选它，`sizeMatches: true`。
2. 否则候选只有一种大小（只有一个文件，或同一个文件存了几份）：选它，`sizeMatches: false`。
3. 否则候选大小不同。消息有 `totallen` 时是都对不上：`localPath` 为 null，显示“未下载到本机”。
   消息没有字节数（来自搜索索引）时分不出是哪一个：`localPath` 为 null，候选放进 `file.candidateFiles`
   （每项 `path`、`bytes`、`modifiedAt`），显示“本机有 N 个同名文件，大小不同”，`attachments` 里也带这份候选。

同一个文件存了几份很常见（2026-11-10 在一个分库 3,026 条带 `totallen` 的文件消息上核对）：865 条在本机有
2 个以上同名文件，其中 737 条候选大小全相同（733 条与 `totallen` 一致，另 4 条是本人发出的文件，本机文件比
`totallen` 小 31 字节）；只有一个候选的 1,901 条里，1,894 条字节数一致。把这些消息当作没有字节数来检验第 2 步，
选中的 2,638 条里 2,627 条字节数一致。只在候选唯一时才选的旧逻辑，会把这 865 条报成“未下载到本机”。

候选大小不同的 128 条里，126 条的真文件在候选之中。按落盘时间选最接近消息的那份只有 92% 正确，所以脚本
不替 Agent 选。但“消息之后 2 分钟内只有一份候选落盘”时，这一份全是该消息的文件（能对答案的 88 条里有 57 条
符合，全部正确）：Agent 可以据此判断，并在交付里写明是按落盘时间判断的。

脚本只列目录、不打开文件；Agent 读取附件时只读，不在微信目录里写任何东西。
