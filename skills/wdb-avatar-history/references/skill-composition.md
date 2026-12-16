# Skill Group Composition

本记录说明 `lov-wdb-avatar-history` 与相邻 Skill 的边界，避免能力重复或出现隐藏依赖。检查日期 2026-12-07，
依据是各 Skill 的路由说明与实际的输入输出，不是名称。

## Nearby Skills Inspected

| Skill | 它负责什么 | 与本 Skill 的关系 |
| --- | --- | --- |
| `lov-wdb-cli` | 准备微信密钥，经隔离副本只读查询本地微信数据 | 上游：本 Skill 的数据都经它的 `sql` 命令读取 |
| `lov-branding-consistency` | 审读者可见的文字 | 依赖：总览图标题、年份行和文件名 |
| `lov-wdb-export` | 把聊天记录卡片导出成网页 | 不组合：读的是聊天内容，产物也不同 |
| `lov-wdb-cowork` | 读会话、起草回复、做对方要的活 | 不组合：用户在会话里问起自己的旧头像时，转到本 Skill |
| `lov-wdb-networkx-analysis` | 分析好友和群的关系网络 | 不组合：同样用到群成员名单，但问题和产物都不同 |

## Atomic Handoffs

| 交接 | 输入 | 负责方 | 输出 | 验收 |
| --- | --- | --- | --- | --- |
| 取数 | 一条只读查询 | `lov-wdb-cli` | JSON 行 | 密钥可用、查询成功 |
| 找回头像 | 群名单、群头像 | 本 Skill | 总览图、单张文件 | `verify` 全部通过 |

## Overlap Decisions

没有重叠。`lov-wdb-cli` 能查到任何人现在的头像地址，但没有历史；从群头像还原历史头像只有本 Skill 做。

「拿小图在本机找原图」以后可能单独成为 Skill，目前只在头像上试过，先作为本 Skill 的可选步骤。

## Composition Decision

Single Skill：一个结果、一条流程，各步共用同一个工作目录。`lov-wdb-cli` 自带密钥和平台二进制，按已安装的独立
Skill 调用，不打包进来；找不到时报 `dependency` 错误并停下。
