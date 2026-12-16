# 聊天记录卡片：读内容、取图片、交给导出

对方转来一张“聊天记录”卡片（transcript 里是 `[聊天记录] 标题｜预览`），要的就是里面的内容：整理、摘要，或者
原样导出成一份给别人看的页面。`context` 只给标题和前几条预览，本文件说明怎么把里面的消息和图片读出来、每类内容
在成品里能放到什么程度、成品里不能带什么，原样导出时怎么交给 `lov-wdb-export`，以及没有它时一版做过并验收的 HTML 做法。

除注明“待核实”的以外，以下都在微信 4.1.15 上核对过（2026-11-16）。

## 先判断走哪条路

| 情况 | 文字 | 图片 |
| --- | --- | --- |
| 卡片在读得到的分库里（`origin: message-db`） | `record` 直接读这条消息，见下一节 | 见“图片与缩略图” |
| 卡片在读不到的分库里（`origin: search-index`） | 请用户在微信里右键这张卡片，选“收藏”，再跑 `record`：它读收藏库里的同一张卡片 | 见“图片与缩略图” |

- 不要为此让用户退出微信、重新扫码登录：收藏库是老库，密钥清单里一般已有它的 key。
- 让用户“点开一下再试”读不到文字：点开只会把里面的图片下载到本机，文字不会出现在任何读得到的位置。
- 但要导出图片时，点开正是前提：图片只有用户点开过卡片才落盘。所以要图片就请用户点开，要文字就请用户收藏，
  两件事互不替代。

## 读文字：record

```bash
$COWORK record --context "<context 的 files.dir>" --id m12
```

两条路写出同一种结构，文件在 context 的私有目录里：`record-m12.md`（可读）和 `record-m12.json`（结构化），
每条消息有编号、层级、发言人、时间（原样字符串）、类型和白名单内的内容：文字、文件名与大小、链接的标题与说明和
地址、来源名、视频号的作者与描述和时长，嵌套的记录逐层展开。命令参数、输出字段、选哪条收藏的规则（预览与标题
对不上就不选，返回候选让用户指认）、地址的处理和各 `datatype` 的核对依据，见 `context-contract.md` 的
“record：聊天记录卡片里的消息”。要图片时加 `--images`，见“图片与缩略图”。

导出文档需要的内容 `record` 都给了，一般不必再读原始 XML。确实要看它没带出来的字段时，读取经 `lov-wdb-cli` 的
隔离副本，只读；`WDB_CLI` 是它的 `skills/wdb-query/scripts/wdb_cli.py`（位置见 `context-contract.md` 的查找顺序），
`<dbDir>` 是 `wdb_init.py status` 的 `accounts[].dbDir`，`<localId>` 用 `record` 输出的 `selection.localId`
（它已按预览和标题对过，不要另取最新一条）：

```bash
python3 "$WDB_CLI" sql --database "<dbDir>/favorite/favorite.db" \
  --query "SELECT local_id, update_time, content FROM fav_db_item WHERE type = 14 AND local_id = <localId>"
```

查询结果里有整份聊天原文，只留在本次任务的私有目录里，用完删除。

## 收藏库里的结构

在一个账号的 40 条 `type = 14` 收藏、1,095 个 `dataitem` 上核对，`content` 是明文 XML，全部能直接解析：

- 根是 `<favitem type="14">`，记录里的消息直接在根下的 `datalist/dataitem`，一个 `dataitem` 一条消息；
  根下的 `title`、`desc` 不一定有。
- 每个 `dataitem` 都有发言人 `datasrcname` 和时间 `datasrctime`。字段名与消息库不同（那边是 `sourcename`、
  `sourcetime`）。`datasrctime` 是显示用的字符串，格式不统一（`2026-11-08 10:05`、带秒、不补零、
  `下午9:05`、`9:05 PM` 都有），原样保留，不要按固定格式解析或排序；顺序以 `dataitem` 的先后为准。
- 按 `datatype` 取内容：

  | datatype | 是什么 | 内容在哪 | 核对条数 |
  | --- | --- | --- | --- |
  | 1 | 文字 | `datadesc`；引用回复另有 `refermsgitem` 下的 `displayname`、`type`（被引用消息的类型，1 是文字）、`content` | 889（118 条带引用） |
  | 2 | 图片 | 收藏库里只有云端引用和校验值（`fullmd5`、`fullsize`、`thumbfullmd5`、`thumbfullsize`），没有图片本身 | 50 |
  | 5 | 链接 | `weburlitem/pagetitle`（都有）、`pagedesc`；地址在 `weburlitem/clean_url`、`link` 或 `stream_weburl`（各 17、18、31 条有，9 条三个都没有）；公众号名在 `weburlitem/appmsgshareitem/srcdisplayname`（15 条有）或 `sourcedisplayname`（11 条有） | 46 |
  | 8 | 文件 | 文件名 `datatitle`，字节数 `fullsize`；内容不在收藏库里 | 81 |
  | 17 | 嵌套的聊天记录 | 标题 `datatitle`、预览 `datadesc`，内容内联在 `recordxml/recordinfo/datalist`，结构相同，递归读（见到过 3 层） | 9 |
  | 22 | 视频号 | `finderFeed/nickname`、`desc`，时长 `finderFeed/mediaList/media/videoPlayDuration`（秒） | 4 |
  | 36 | 带 `liteappshareditem` 的分享卡片（见到的来源名是“AI搜索”） | 标题 `weburlitem/pagetitle`、说明 `pagedesc`，来源名 `sourcedisplayname`，跳转地址 `link` | 14 |
  | 19、37 | 小程序（带 `appbranditem`，标题 `datatitle`）、表情（带 `emojiitem`） | 收藏库里各只见过 1 条；在消息库的卡片里核对过（见 `context-contract.md`） | 各 1 |

  消息库的卡片里还见到视频、位置、笔记等类型，完整的对照表在 `context-contract.md`。表里没有的 `datatype`
  没核对过：`record` 标成“[未识别的消息]”，告诉用户，不猜。数条数时，`datatype="17"` 是一份嵌套记录，不是
  一条消息（一张卡片：542 个 `dataitem` = 535 条消息 + 7 份嵌套记录）。

## 图片与缩略图

图片不在数据库里，用户在微信里点开过卡片之后才在本机。取图片用 `record` 的 `--images`：

```bash
$COWORK record --context "<context 的 files.dir>" --id m12 --images
```

它找到这张卡片的图片目录，把原图和缩略图解码到 `files.mediaDir`（私有目录里的 `record-m12-media/`），每个文件都用
记录里的 md5 校验，对不上的不采用；每条消息取到的文件写在它的 `image`、`thumb` 里。`counts.media.status` 为
`not-found` 时本机没有这张卡片的图片：请用户点开卡片、等图片加载完，再跑一次。下面是它依据的规则，手工核对时用。

文件落在：

```text
<账号目录>/msg/attach/<会话用户名的 md5>/<YYYY-MM>/Rec/<16 位十六进制 id>/Img/
```

- 都是微信 4.x 的加密图片（开头 6 字节 `07 08 56 32 08 07`），没有扩展名。用 `lov-wdb-cli` 的
  `skills/wdb-query/scripts/decode_wechat_v4_dat.py <文件> -o <输出路径>` 解码，输出放本次任务的私有目录，
  不写回微信数据目录。
- 命名：外层第 i 项（从 0 数，嵌套记录也占一个位置）是 `i`；第 i 项是嵌套记录时，它里面的第 j 项是 `i_j`；
  缩略图再加 `_t`。原图只有图片消息有；缩略图在图片、链接、视频号、分享卡片上都有。再深一层是 `i_j_k`：
  全账号 6,874 个文件里只见到 1 个，解码后 md5 对上。
- 找对了没有可以硬校验：解码后文件的 md5 与字节数，等于该项的 `fullmd5` / `fullsize`（原图）或
  `thumbfullmd5` / `thumbfullsize`（缩略图）；消息库里字节数叫 `datasize`、`thumbsize`。一张卡片的 60 个文件
  （15 张原图、45 张缩略图）全部一致。
- `Rec/<id>` 与卡片的对应：卡片在读得到的分库里时，id 以 ASCII 写在这条消息的 `packed_info_data` 里；读不到时没有
  这一列。`record --images` 两种情况都按内容找：加密文件比明文多 16–31 字节，在这个会话的各个 `Rec/*/Img` 里取
  大小对得上的文件最多的目录，再用 md5 逐个确认（依据见 `context-contract.md` 的“图片”）。
- 缩略图是什么要看类型：视频号的缩略图就是封面（见到 405×720 到 720×540）；`datatype="36"` 的缩略图只是
  102×102 的图标，不值得放大展示。
- 目录里没有文件，说明用户还没点开过这张卡片：请用户点开并等图片加载完，再读。

## 每类内容能导到什么程度

| 内容 | 能导出的 | 导不出的 |
| --- | --- | --- |
| 文字 | 发言人、时间、原文，逐条不改 | — |
| 文字里的网址 | 可以做成可点击的链接，锚文字保持原网址，原文不变 | — |
| 图片 | 点开后可取原图，内嵌进成品 | 没点开时只有“[图片]”占位 |
| 链接（5） | 标题、说明、公众号名；有地址时做成可点击的链接 | 9/46 条没有地址，只给标题 |
| 视频号（22） | 封面（本机缩略图）、作者、描述、时长 | 没有可用的外部地址，见下 |
| 分享卡片（36） | 标题、说明、来源名，以及标注“在微信中打开”的跳转链接 | 完整回答要在微信里点开，见下 |
| 文件（8） | 文件名、大小 | 文件内容不在收藏库里 |
| 嵌套记录（17） | 递归导出，保留层级 | — |

- 链接的地址多是公众号文章，会带分享参数（`srcid`、`sharer_shareinfo`、`share_code` 等）：它们不是账号，
  但能指向分享的人，成品里保留地址时告诉用户这一点，由用户决定去不去掉。
- 视频号没有可验证的外部地址，**不要写猜出来的链接**：`finderFeed/mediaList/media/url` 直接请求返回 400
  （响应头 `X-Errno: -5103144`，缺播放令牌）；用 `objectId`、`objectNonceId` 拼出的
  `channels.weixin.qq.com/web/pages/feed?oid=…&nid=…` 在桌面浏览器里被重定向到“当前微信版本较低”的升级页。
  `coverUrl` 带 token，当时能访问但会过期，封面用本机缩略图。
- 分享卡片的 `link` 是 `https://search.weixin.qq.com/cgi-bin/newsearchweb/userclientjump?…`：在微信外打开
  只是一个约 2 KB 的跳转壳页面，没有正文。14 条链接两次 URL 解码后都没有账号类标识，可以写进成品，但要
  标注“在微信中打开”；参数 `query`、`thirdExtParam` 里带搜索的问题文字，放链接等于把问题也放了进去。
  `pagedesc` 最长见到 1,405 字，是不带排版的回答文字，是否等于完整回答无法核对（待核实），成品里按“摘要”写。
- `refermsgitem/content`（被引用的原话）118 条里有 37 条是一整段 XML（其中 2 条前面还带 `账号:\n` 前缀），
  里面有账号和媒体地址：只取其中的标题，取不出就写“[引用了一条非文字消息]”。`record` 已经这样处理。

## 给第三方的成品不能带什么

成品只带白名单字段：发言人、时间、文字、文件名与大小、链接的标题与说明和地址、公众号名或来源名、视频号的
作者与描述和时长、解码后的图片。其余字段一律不带出：

| 不能出现的内容 | 它在哪些字段里 |
| --- | --- |
| 头像地址（`wx.qlogo.cn` 等） | `sourceheadurl`、`datasrcheadurl`、`finderFeed/avatar`、`appbranditem/iconurl` |
| `wxid_`、`gh_` 账号、`@chatroom` | `dataitemsource` 下的 `fromusr`、`tousr`、`realchatname`、`brandid`，`dataitem` 的 `datasourceid` 属性与子元素 `brandid`、`chatname`，根下的 `source`，`weburlitem/srcusername`，`appbranditem/username` |
| `@finder` 账号 | `finderFeed/username`，以及被引用原话的 XML 里 |
| 带 `encfilekey` 的媒体下载地址 | `finderFeed` 里的 `url`、`coverUrl`、`thumbUrl`，`dataext` |
| 本机路径 | `sourcedatapath`、`sourcethumbpath`，以及解码时用到的微信目录 |

发言人自己发的文字里的网址属于原话，保留。`record` 写出的文件已经按这张表过滤（视频号不带地址，链接地址里
带登录态的参数已去掉；正文里出现账号、头像或媒体地址、本机路径时换成 `[账号已隐去]` 这类占位并计数），但成品是
另写的，仍要查。交付前用 `leakcheck` 查成品，退出码 0、`status: clean` 才算干净；它先去掉内嵌图片的 data URI
（否则 base64 里碰巧出现的字符串会干扰结果），只报命中的类别与行号，不回显原文：

```bash
$COWORK leakcheck <成品文件>
```

它等价于下面这条命令，手工核对时可以用：

```bash
perl -pe 's#data:[\w/+.-]+;base64,[A-Za-z0-9+/=]+##g' <成品文件> \
  | rg -n 'wxid_|gh_[0-9a-f]{6,}|@chatroom|@finder|encfilekey|qlogo\.cn|xwechat_files'
```

## 原样导出成页面：优先交给 lov-wdb-export

用户要的是把这张卡片**原样导出**成给别人看的页面（每条消息都在、图片内嵌、带目录，或要一条分享链接）时，已安装
`lov-wdb-export` 就交给它：它专门做这件事，持有导出页的渲染、图片内嵌、目录、导出后的回读核对和发布。本 Skill
负责读懂会话、确认要导出的是哪一张卡片，并起草随成品发出的消息。没有安装它时，按下一节的做法自己做，并告诉
用户有这个专门的 Skill。

交接前在本 Skill 里做完三件事：

1. **确认是哪一张卡片。** 跑 `record`，核对标题、层数、条数，必要时向用户确认（`selection.evidence` 为
   `placeholders` 时一定要问）。
2. **让内容和图片都在本机。** 卡片在读不到的分库里时请用户在微信里右键收藏；要图片时请用户在聊天里点开这张
   卡片、把里面的嵌套记录和图片都点开一遍。两件事互不替代。
3. **准备交接物**，二选一：
   - 收藏编号：`record` 输出的 `selection.localId`（走收藏库时才有）。交这个编号，不要让对方“取最新一条”，
     最新的不一定是这张卡片。
   - 这条消息在消息库里的那一行（卡片在读得到的分库里、没有收藏时）：`context.json` 里这条消息的 `source`
     给出库、表、行号，用 `lov-wdb-cli` 的 `record` 取出这一行存成 JSON 文件。

交给它时一并说明：会话里是哪条消息（`m<序号>`）、用户要不要图片、要不要分享链接。`record-*.json`、
`context.json` 是本 Skill 的私有文件，不作为交接物。导出完成后回到本 Skill：按 reply 的做法起草随成品发出的消息，
写明记录共几层、几条消息、几张图，哪些内容只有占位。它导出的页面由它自己核对，不走下面的“验收”。

## 导出成 HTML（没有 lov-wdb-export 时）

没有安装 `lov-wdb-export`、要自己做导出页时用这一节。下面是按用户要求做过三版并验收的做法（单文件 HTML，能离线
打开），可以直接沿用；用户另有要求时以用户为准。文字与结构取自 `record` 的 JSON，图片取自 `record --images`。

- **图片内嵌。** 以 data URI 写进 HTML，旁边保留“[图片]”文字标记，方便纯文本提取。原图是 PNG、超过 250 KB，
  且转成 JPEG（质量 88，透明通道用白底压平）能省三成以上时才转码，其余原样。那次 15 张原图从 4.7 MB 降到约
  2.5 MB，整份 3.7 MB，其中正文 155 KB。图片点击放大。
- **目录侧边栏。** 左侧固定侧边栏（264px），列出每份记录的编号、标题、消息时间段和条数，嵌套记录缩进一级；
  左上角一个按钮折叠或展开；滚动时高亮当前所在的记录，点击跳转。视口窄于 960px 时侧边栏变成带遮罩的抽屉，
  点条目后自动收起，正文里保留一份行内目录；打印时隐藏侧边栏、显示行内目录。
- **当前记录怎么判定。** 在视口上沿下方 96px 处画一条线，取“顶边已经到这条线或更高、底边还在这条线以下”的
  最后一节（`top ≤ 96` 且 `bottom > 96`）：这样嵌套记录优先于外层，离开嵌套记录后回到外层，页首没有高亮。
- 三个踩过的坑：
  1. 高亮只挂在 `requestAnimationFrame` 上时，标签页在后台或不出帧就不更新：加一个 `setTimeout` 兜底。
  2. 不要用 `scroll-behavior: smooth`：几万像素的长文档里平滑滚动又慢，又会被途中的布局变化打乱，落点不准。
     直接跳转，给每一节加 `scroll-margin-top`。
  3. 内嵌的图片不要加 `loading="lazy"`：为了竖图不变形，图片用 `width: auto; height: auto` 加
     `max-width` / `max-height`，加载前高度是 0，延迟加载会在滚动途中把高度撑开，把后面的锚点往下顶。

## 验收

本 Skill 自己写的成品（整理稿、摘要、清单，或按上一节自己做的导出页）交付前逐项核对，并在交付里写明核对的范围；
只适用于 HTML 导出页的条目标了出来：

1. 把成品解析回来，与源（`record` 的 JSON）逐条比对发言人、时间、文字；条数按“消息数 + 嵌套记录份数”对上
   （`counts.messages`、`counts.records`）。
2. 链接地址与源字段比对（`link.url`）；视频号没有链接；分享卡片的链接带“在微信中打开”的标注；带分享参数的地址
   留不留已问过用户。
3. 图片只用 `record --images` 取到的文件（`image` / `thumb` 不为 null 的），没取到的写成占位。导出页：内嵌图片
   逐张解码，与取到的原图比对宽高和张数。
4. 跑“给第三方的成品不能带什么”一节的 `leakcheck`，结果是 `clean`。
5. 导出页：用宿主的浏览器工具打开成品：图片全部加载，目录锚点有效，点击放大生效，折叠与抽屉可用。自动化浏览器的
   标签页可能不持续出帧，CSS 过渡会停在起点，读到的布局值是旧的：先截图强制出帧再读，或直接核对类名与
   `aria-expanded`。
6. 交付说明里写清：记录共几层、几条消息、几张图；哪些内容只有占位（没点开的图片、文件内容、视频本身、
   分享卡片的完整回答）。
