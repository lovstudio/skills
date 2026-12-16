# Skill Group Composition

## Nearby Skills Inspected

| Skill | 路由合同 | 分类 | 结论 |
| --- | --- | --- | --- |
| `lov-wdb-cli`（万能微信秘钥） | 准备本地微信密钥，查询聊天、联系人、朋友圈与只读 SQL | upstream atom | 唯一的数据通道。本 Skill 只调用它的 `status`、`contacts`、`chats`、`sql`，不复制密钥、快照或解密逻辑 |
| `lov-wdb-networkx-analysis`（微信人脉网络分析） | 把全部好友与群做成网络分析报告 | not composed | 面向全网结构；本 Skill 面向单个会话的回复与协作，二者没有交接物 |
| `lov-do-they-love-me` | 把两人私聊做成恋爱指数分析与信息图 | adjacent, not composed | 同样读一段私聊，但产出是关系分析；用户要判断感情时转交，不在本 Skill 里做 |
| `lov-wechat-daily` | 把 WDB 导出的每日回顾 Markdown 做成日报 | adjacent, not composed | 输入是导出的整日 Markdown，产出是日报；本 Skill 不生成日报 |
| `lov-wdb-export`（微信聊天导出） | 把一张聊天记录卡片原样导出成带图片、目录的 HTML，可生成分享链接 | optional downstream | 用户要原样导出卡片、且已安装它时交给它。本 Skill 读懂会话、用 `record` 确认是哪一张卡片；导出页的渲染、图片内嵌、目录、回读核对与发布由它做。没有安装时本 Skill 留有一版手工做法（`chat-record-card.md`） |
| `lov-output-wechat-moment` | 把内容整理成朋友圈纯文本 | optional downstream | 用户想把会话里的成果发朋友圈时，把成稿文本交给它排版 |
| `lov-writing-style` / `lov-human-writing` | 按用户文风写长文 / 去 AI 味 | optional downstream | `work` 模式需要长文（文章、方案正文）时，把需求单与原话依据交给它们；短回复由本 Skill 自己按会话样本起草 |
| `lov-any2docx` / `lov-any2pdf` | Markdown 转 Word / PDF | optional downstream | `work` 成果要以文件交付时转换格式 |
| `lov-search-chat` | 召回过去的 AI 会话 | not composed | 面向 AI 会话记忆，与微信无关 |
| `lov-voice2srt`（语音成字幕） | 把录音、播客、视频转成 SRT 与文本，可用云端 ASR 与热词库 | adjacent, not composed | 面向长录音与字幕时间轴；微信语音每条不到 1 分钟、是私人对话，`voice` 在本机用 whisper.cpp 识别，不交给云端，也不需要字幕时间轴 |
| `lark-minutes`（飞书妙记） | 上传音视频到飞书生成妙记 | not composed | 会把音频传到第三方；私聊语音不外传，不用它 |
| `lov-branding-consistency` | 读者可见文本的品牌与语境门禁 | declared dependency | 只约束本 Skill 新写的文字；私人回复以用户在该会话里的说话方式为准，原话与数据保持原样。给第三方的成果里用户自己的用名、称谓、简介按它在 Profile 里的记录写，本 Skill 只读不写（读法见 SKILL.md Step 1） |

## Atomic Handoffs

```text
lov-wdb-cli（已完成密钥准备）
   │  status / contacts / chats / sql（隔离副本，只读）
   ▼
cowork_context.py → transcript.md + context.json（私有临时目录）
   │                 record-<序号>.md / .json / -media（一张聊天记录卡片的内容）
   │                 voice.md / .json / voice-media（语音在本机转成的文字与原音；whisper.cpp、pilk、ffmpeg 是子进程）
   ▼
Agent：reply / catch-up / work / inbox
   │  回复草稿（代码块，未发送）、进度摘要、工作成果
   ▼
可选下游：lov-wdb-export（原样导出卡片）、lov-writing-style（长文）、lov-any2docx / lov-any2pdf（文件）、
          lov-output-wechat-moment（朋友圈）
```

- 上游合同：`lov-wdb-cli` 的 JSON 输出（`schemaVersion: lov-wdb-cli/v1`），以及 `wdb_init.py status`
  的 `accounts[].dbDir` / `keyCount`。
- 本 Skill 的产物合同：`references/context-contract.md`（`lov-wdb-cowork/v1`）。
- 下游交接物是文本或 Markdown 文件，附带需求单与依据；交接时不传 `context.json`、账号或路径。
- 交给 `lov-wdb-export` 的交接物是用户确认要导出的那张卡片：收藏编号（`record` 输出的 `selection.localId`），
  或这条消息在消息库里的那一行（用 `lov-wdb-cli` 的 `record` 取出的 JSON 文件）。`record-*.json` 不作为交接物；
  导出与核对归它，随成品发给对方的消息草稿仍由本 Skill 起草。
- 最终验收归本 Skill：草稿有原话依据、待确认项标明、覆盖范围说清、没有发送任何消息。

## Overlap Decisions

- 与 `lov-wdb-cli` 的边界：它负责“读得到”，本 Skill 负责“读懂并帮你办事”。原始记录查询、
  朋友圈、统计与 SQL 仍交给它；本 Skill 不新增任何直接打开数据库的路径。
- 与 `lov-do-they-love-me` 的边界：都读私聊，但本 Skill 不给关系或情感结论；用户问“他是不是
  喜欢我”时转交。
- 与 `lov-wdb-export` 的边界：本 Skill 读卡片是为了读懂会话和把活做出来（`record` 给文字、结构与校验过的
  图片，`leakcheck` 查本 Skill 自己写的成品）；把卡片原样做成给别人看的页面、发布分享链接，已安装时归它。
  本 Skill 的 `chat-record-card.md` 里还留着 0.2.4 写下的一版 HTML 做法，作为没有它时的退路：两处内容重复，
  2026-11-16 定为先保留、不删。卡片的数据结构两边各有一份说明，以各自要解决的问题为准，不互相引用文件。
- 语音转写放在本 Skill 而不是上游或 `lov-voice2srt`：要解决的是“这段会话里对方用语音说了什么”，必须按时间对回
  transcript 的消息和断档、判断发言人能不能确定，这只有本 Skill 有上下文；语音原始数据仍经 `lov-wdb-cli` 的 `sql`
  从媒体库读出，本 Skill 不直接打开数据库。
- 覆盖缺口检测放在本 Skill 而不是上游：`lov-wdb-cli chats` 会跳过没有 key 的分库而不报错，
  只有结合会话表的最后活动时间才能发现“最新消息没读到”，这正是回复场景最需要的判断。

## Composition Decision

**Single Skill。** 上下文构建、四种协作模式与交付规则服务同一个用户结果：针对一个会话把事
办了。拆成 Kit 不会产生可独立复用的中间产物。`lov-wdb-cli` 是付费的独立产品，不嵌入本源码，
也不写进 `depends_on`；在 `compatibility` 与 Step 0 中声明为运行前提，缺失时交给它完成密钥准备。
