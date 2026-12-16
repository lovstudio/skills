# Skill Group Composition

本记录说明 `lov-wdb-export` 与相邻 Skill 的边界，避免能力重复或出现隐藏依赖。检查日期 2026-11-16，
依据是各 Skill 的路由说明与实际的输入输出，不是名称。

## Nearby Skills Inspected

| Skill | 它负责什么 | 与本 Skill 的关系 |
| --- | --- | --- |
| `lov-wdb-cli` | 准备微信密钥，经隔离副本只读查询聊天、联系人、朋友圈、任意 SQL；附带微信 4.x 图片解码器 | 上游：本 Skill 的全部数据读取和图片解码都经过它 |
| `lov-wdb-cowork` | 给定联系人或群，读会话、起草回复、追进度、把对方要的活做出来 | 常见调用方：它发现“对方要的是一张聊天记录卡片的内容”时，把导出交给本 Skill |
| `lov-share-session` | 把 Agent 会话的转录上传成官网的在线页，可按 Credits 解锁 | 相邻但不组合：对象是 Agent 会话，走登录后的上传接口和站内渲染；本 Skill 的对象是微信聊天，发布的是自包含 HTML |
| `lov-rich-export` | 把会话文本导出到本地 Markdown 或 PDF | 不组合：对象与格式都不同 |
| `lov-wechat-daily` | 把 WDB 导出的每日回顾做成日报 | 不组合：按天汇总的写作任务，不是原样导出 |
| `lov-wdb-networkx-analysis` | 分析好友与群的网络结构 | 不组合 |
| `lov-media-crawler` | 按链接下载视频号等平台的媒体 | 不组合：聊天记录卡片里的视频号条目没有可用的链接，交接不成立 |
| `lov-branding-consistency` | 读者可见文案的品牌与语境门禁 | 声明依赖：只约束页面外壳里新写的少量文字，不改聊天原文 |

## Atomic Handoffs

| 方向 | 交接物 | 由谁产出 | 验收归谁 |
| --- | --- | --- | --- |
| `lov-wdb-cli` → 本 Skill | `sql` 输出的收藏行（`content` 为 `<favitem>`），或 `record` 输出的消息行 | `lov-wdb-cli` | 本 Skill：解析失败时以 `source` 阶段报错 |
| `lov-wdb-cli` → 本 Skill | `decode_wechat_v4_dat.py` 解码出的图片文件 | `lov-wdb-cli` | 本 Skill：逐个核对 md5，对不上的弃用 |
| `lov-wdb-cowork` → 本 Skill | 用户确认要导出的那张卡片（收藏编号，或消息行的 JSON 文件） | `lov-wdb-cowork` 与用户 | 本 Skill 负责导出与核对；随成品发给对方的消息草稿仍由 `lov-wdb-cowork` 起草 |
| 本 Skill → 用户 | 自包含 HTML、核对报告、可选的分享地址 | 本 Skill | 本 Skill |

没有向下游 Skill 的交接：成品直接交给用户。

## Overlap Decisions

- **与 `lov-share-session`**：两者都产出官网上的分享页，但输入、脱敏规则、存放方式与访问控制都不同，
  合并只会让两边的规则互相干扰。保持分开；官网上的路径也分开（`/yoda/session/…` 与 `/share/wdb/session/…`）。
- **与 `lov-wdb-cowork`**：它的参考资料里记录了卡片的数据结构，用于读懂会话；本 Skill 持有导出、图片对应、
  页面外壳与发布的全部实现。结构说明两边各有一份，以各自要解决的问题为准，不互相引用文件。
- **与 `lov-wdb-cli`**：不复制它的查询或解码逻辑，只调用它的命令行入口。

## Composition Decision

**Single Skill。** 用户要的是一个结果：把一张聊天记录卡片变成可读、可分享的页面。读源数据、对应图片、
渲染、核对、发布是同一条流程里的步骤，共用同一份解析结果，单独拿出任何一步都不构成有用的独立能力，
所以不做成 Skill Kit。

`lov-wdb-cli` 是运行所需的外部能力，在 `compatibility` 与本文件里写明，不随本源码分发：它负责密钥与
数据通道，独立维护、独立授权，嵌进来会造成两份实现。找不到它时脚本以 `dependency` 阶段报错并停下。
