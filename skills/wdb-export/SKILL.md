---
name: lov-wdb-export
description: >
  微信聊天导出：把微信里的聊天记录卡片（含嵌套记录）导出成带图片、可点链接和侧边目录的 HTML，导出后自动核对；发布分享链接目前仅站点所有者可用。Use when: “把这个聊天记录导成 html”“导出聊天记录并分享”“export this WeChat chat record”。
license: MIT
compatibility: "macOS 本地微信 4.x，需已完成密钥准备的 lov-wdb-cli；Python 3.9+；内嵌图片的压缩与宽高需要 Pillow（缺少时原样内嵌）；发布分享链接需要 Node.js 22.6+ 与官网仓库检出。"
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.1.4"
  card_standard: lovstudio/skill-card/v1
  content_class: verbatim
  tags:
    - wechat
    - chat-export
    - html
    - share-link
---

# 微信聊天导出 · WeChat Chat Export

把微信里的一张“聊天记录”卡片（合并转发的记录，可以层层嵌套）导出成一个自包含的 HTML 文件：
每条消息的发送人、时间、原文都在，本机已下载的图片直接内嵌，链接可以点开，左侧有随滚动高亮的目录。
需要时再把它发布成一条只有拿到链接的人才能打开的分享地址。

## Triggers

### Activate when

- “把这个聊天记录导成 html”“对方发来的聊天记录卡片帮我导出来”“我要把这段转发的记录喂给别的工具”。
- “导出聊天记录，图片也要能看、链接要能点”“给这份导出加个目录”。
- “把导出的聊天记录发到分享链接”“把刚才那个分享下线”。
- "Export this WeChat chat record to HTML" / "turn the forwarded chat history card into a shareable page".

### Do not activate when

- 要查某天的聊天、联系人、朋友圈或跑 SQL：交给 `lov-wdb-cli`。
- 要读懂一段会话并起草回复、追进度：交给 `lov-wdb-cowork`；它发现对方要的是一张聊天记录卡片的内容时，再转到本 Skill。
- 要分享的是 Agent 会话而不是微信聊天：交给 `lov-share-session`。
- 要把整个微信会话（不是一张记录卡片）按时间导出：本 Skill 还不支持，用 `lov-wdb-cli` 的 `chats` 取数据。
- 只有聊天截图、没有本地数据：先用图片理解读截图。

## Hard Rules

1. **只读。** 数据只经 `lov-wdb-cli` 的隔离副本读取；不打开微信数据库，不在微信目录里写东西，不操作微信界面，不发送消息。
2. **原文保真。** 消息文字、人名、时间、链接标题逐字保留，不改写、不摘要、不补全。只有页面外壳（页眉说明、目录、占位标记）是新写的文字。
3. **不写猜测的地址。** 卡片里没有、或验证过打不开的地址不进成品。视频号只导出封面、作者、描述、时长。
4. **核对不过不交付。** `export` 退出码为 2（`status: mismatch`）时，说明成品与源数据不一致：报告差异，不要把文件交给用户。
5. **发布要当次明确同意。** 分享页里是私人聊天，常常还有别人的发言。只有用户在本次对话里明确要求发布时才执行 `publish`，并在交付时说清：拿到链接的人都能看，如何下线。
6. **成品不含标识。** 交付物里不出现 `wxid_`、群号、公众号原始 ID、头像地址、媒体下载地址、数据库路径、本机工具名。`export` 与 `publish` 都会扫描，命中即失败。
7. **同名不猜。** 收藏里有多条可能的记录时，把标题、收藏时间、消息条数列给用户选。

## User Profile (cross-session)

`skill.yaml` 声明 `user-profile/v1`。每次运行先读：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-wdb-export --pretty
```

用到的长期记录（都在 `skills.lov-wdb-export.records` 下）：

| 记录 | 用途 |
| --- | --- |
| `account` | 默认微信账号片段，传给 `--account` |
| `web_dir` | 官网仓库检出的位置，传给 `--web-dir`（只在发布时需要） |
| `output_dir` | 导出文件默认放在哪里 |

优先级：当前请求 > 环境变量 > Skill 记录 > 共享 Profile > 默认值。用户直接说出要长期记住的值时，用
`profile_store.py record ... --confirm` 写入并报告保存路径；不保存聊天内容、分享地址或任何推断出来的值。
详见 `references/user-profile.md`。

## Skill Group Composition

读 `references/skill-composition.md`：`lov-wdb-cli` 是只读数据通道与图片解码器（上游），`lov-wdb-cowork`
是常见的调用方（它读会话，发现要导出的卡片），本 Skill 负责“卡片 → HTML → 分享链接”。

## Workflow (MANDATORY)

**按顺序执行。** 入口统一为：

```bash
EXPORT="python3 $SKILL_DIR/scripts/wdb_export.py"
```

`SKILL_DIR` 未设置时，从当前 Skill 的安装目录解析。所有命令输出 JSON；退出码 0 成功，1 出错（看
`error.stage` 与 `error.debug`），2 回读核对不一致。

### Step 0: 运行环境

确认 `scripts/wdb_export.py` 存在。`lov-wdb-cli` 找不到、或没有可用账号时，命令会以 `dependency` /
`account` 阶段报错：请用户确认本人授权的本地数据源已配置后再继续。多账号时用 `--account`，不凭昵称猜。

### Step 1: 读取 Profile

按上一节读取，记下 `account`、`web_dir`、`output_dir`。

### Step 2: 让记录“读得到”和“图片在本机”

这是两件独立的事，都要用户在微信里动一下手。先读 `references/record-format.md` 的“两个前提”一节。

1. **正文读得到。** 请用户在微信里右键那张卡片，选“收藏”。收藏库有密钥，嵌套记录的正文完整保存在
   收藏条目里。不要为此让用户退出微信重新登录。
   - 卡片所在的消息分库本来就能解密时，也可以不收藏：用 `lov-wdb-cli` 的 `record` 取出那一行，
     把 JSON 存成文件，后面用 `--source-json` 代替 `--favorite`。
2. **图片在本机。** 请用户在聊天里点开这张卡片，把里面的每份嵌套记录和要导出的图片都点开一遍。
   图片只有点开后才会下载到本机。点开不会让文字变得可读，那是第 1 步的事。

然后列出候选：

```bash
$EXPORT sources [--account 片段] [--limit 10]
```

每条给出 `favoriteId`、收藏时间、标题、消息条数、图片数、嵌套记录数和消息时间范围。用户刚收藏的通常是
第一条；对不上时把候选列给用户选。

### Step 3: 导出

```bash
$EXPORT export --favorite latest --out "<输出路径>.html" [--account 片段]
# 指定某一条收藏：
$EXPORT export --favorite <favoriteId> --out "<输出路径>.html"
# 源是消息库里的一行：
$EXPORT export --source-json record.json --out "<输出路径>.html"
```

输出路径按用户或项目的交付约定；没有约定时用 `output_dir`，再没有就放当前目录的 `output/data/`。
文件名按用户的命名约定，不含空格。

脚本会按文件名在最近变动的记录文件夹里找到这张卡片的图片，解码后逐个核对 md5，只内嵌对得上的；
默认把体积控制在 4 MiB 以内（分享页的上限），超出时逐级压缩图片。读 JSON 时看：

| 字段 | 怎么处理 |
| --- | --- |
| `status: ok` | 回读核对通过，可以交付 |
| `status: mismatch`（退出码 2） | 不交付；把 `verification` 里不为 0 的项报告给用户 |
| `export.imagesMissing > 0` | 这些图片本机没有：请用户在微信里点开后重跑，或说明只留了占位 |
| `export.imagesFromThumbnail > 0` | 原图没下载，用了缩略图：同上 |
| `media.mismatched > 0` | 有同名文件但内容对不上，已弃用；通常是别的记录的文件，不需要处理 |
| `media.folderFound: false` | 没找到这张卡片的图片文件夹：确认用户是在聊天里点开的，或用 `--media-dir` 指定 |
| `shrinkTier > 0` | 图片被重新编码（JPEG 或 WebP，取较小者）才放得下；数字越大压得越狠，交付时说明。读者的查看器不支持 WebP 时加 `--no-webp` |
| `error.stage: size` | 压到最低档也放不下：用 `--max-bytes 0` 导出不限体积的本地文件（不能发布），或 `--no-images` |
| `fitsShareLimit` | 是否满足发布的体积上限 |

### Step 4: 验收

1. `verification` 各计数为 0、`leaks` 全为 0，是文字层面的验收依据：发送人、时间、文字、链接地址与源数据
   逐条一致，目录锚点有效，页面不引用任何外部资源。
2. 页面外观与交互（图片显示、目录高亮、折叠、窄屏抽屉）需要在浏览器里看。按用户约定的浏览器工具打开
   成品检查；没看就在交付时写明“未在浏览器里查看”。细则见 `references/export-page.md`。
3. 之后想重新核对一份已有的导出：

```bash
$EXPORT verify --html "<导出文件>.html" --favorite <favoriteId>
```

### Step 5: 发布（仅在用户当次明确要求时）

先读 `references/publishing.md`。发布需要官网仓库的检出（含 `scripts/publish-wdb-session.mjs`）和其中带
服务端密钥的环境文件，目前只有站点所有者能做。

```bash
$EXPORT publish --html "<导出文件>.html" --web-dir "<官网检出>" [--env-file "<.env.local>"] [--dry-run]
# 更新已有分享（保持链接不变）：
$EXPORT publish --html "<导出文件>.html" --web-dir "<官网检出>" --id <已有 ID>
# 下线：
$EXPORT unpublish --id <ID> --web-dir "<官网检出>"
```

- 新分享不要传 `--id`：脚本会生成 24 位随机 ID 并交给发布脚本。不接受用户想要的短名字或好记的名字。
- 发布脚本没给出结果就退出（多为连接被重置）时，会用同一个 ID 自动重试，最多共 5 次；仍失败时错误里的
  `debug.id` 就是这次尝试的 ID，可以据此重跑（带 `--id`）。更新已有分享失败时，线上仍是旧内容。
- `status: live` 才算上线：线上页面已回读且内容哈希一致。`uploaded-not-verified` 表示文件已上传但
  线上没读到一致的内容（路由未部署、或存储的 CDN 还没刷新），如实报告，不要说成已上线。
- 交付时给出 URL，并写明：拿到链接的人都能打开；页面不会被搜索引擎收录；下线用 `unpublish`。
- 页面体积就是打开它要下载的量：几 MB 的分享在慢网络上要几十秒才能打开。读者网络不确定时，用更小的
  `--max-bytes`（例如 1300000）重新导出，再带着原来的 `--id` 发布，链接不变。

### Step 6: 交付

1. 先给结论：导出了什么（几份记录、多少条消息、时间范围）、文件在哪、是否已发布。
2. 列出各类内容的数量与状态：文字、图片（内嵌 / 缩略图 / 缺失）、链接、视频号、分享卡片。
3. 写明没导出的部分和原因，按 `references/record-format.md` 的“导不出什么”一节，不夸大也不省略。
4. 写明核对了什么、没核对什么。
5. 提醒用户：为导出而收藏的那条可以从微信收藏里删掉。

## Interpretation Rules

- 只给核对过内容特征的类型起名字：文字、图片、语音、视频、链接、位置、文件、视频号。带网页摘要的分享
  卡片用卡片自带的来源名作标签（例如“AI搜索”）；其余写“其他内容”，不猜语义。
- 嵌套记录里再嵌套的那一层（记录里的记录里的消息）文字照常导出；那一层的图片文件命名规则没有核对过，
  目前不内嵌。
- 图片与缩略图靠“位置文件名 + md5”对应。同名但 md5 对不上的文件不会被当成这条消息的图。
- 分享卡片（如 AI搜索）的“在微信中打开完整内容”链接在浏览器里只是跳转页；卡片里保存的摘要文字已全部
  写入，但它是否等于完整内容无法核对。
- 数据来自本机：在别的设备上发的、已撤回或未同步的消息看不到。

## Dependencies

- `lov-wdb-cli`（已完成密钥准备）：提供隔离副本读取。
- Python 3.9+，标准库即可运行；可选 `Pillow`，用于图片压缩与宽高。
- 发布：Node.js 22.6+、官网仓库检出与其服务端密钥。

## 通用反馈闭环

用户在本 Skill 驱动的任务中提出修改意见时，先判断是只改这一次的成品，还是以后每次导出都该这样。
前者只改当前成品；后者先改本 Skill 的脚本或规则、升版本、跑测试，再把修改应用到当前成品。
