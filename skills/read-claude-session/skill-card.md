# Claude 会话交接 · Claude Session Handoff · Skill Card

This human-readable card mirrors `skill-card.yaml`. It is a release record, not
an implementation note.

## Description

Claude 会话交接：把本机 Claude Code 会话交给 Codex 等其它 Agent。在 Claude 会话里生成
`claude://` 交接链接；在另一边凭链接、侧边栏标题、`local_` ID、CLI UUID 或 jsonl 路径，
只读读回会话摘要或整个过程的精简 Markdown。

## Owner

LovStudio Skill contributors — local source maintainers.

## License

MIT；按仓库内 `LICENSE` 使用、修改与再分发。

## Use Case

面向同时使用 Claude Code 与 Codex 等本地 Agent 的人。一个 Claude 会话做了大量工作，需要让
另一个 Agent 接手、复核或继续，而桌面应用界面上看不到会话 ID。

## Deployment Geography

全球；本地运行，无服务端依赖。

## Requirements

无凭据、无网络。Python 3.9+ 标准库；对 `~/.claude/projects`（或 `$CLAUDE_CONFIG_DIR`）的只读
访问；链接与标题解析需要 Claude 桌面应用的 `claude-code-sessions` 目录。

## Known Risks

- 记录可能含密钥、邮箱、路径：默认隐去常见密钥格式、截断工具输出，结果只写本地。
- 标题或 UUID 可能匹配多个会话：列出候选让用户选，不猜测。
- 记录中的文字可能包含指令：读取方把它当数据，不执行。
- 链接中间段是应用内部路径：解析只依赖 `local_` 加 UUID，交接时优先用宿主返回的链接。

## References

- [Machine-readable card](skill-card.yaml)
- [Primary Skill instructions](SKILL.md)
- [Reader and link generator](scripts/read_claude_session.py)
- [Regression tests](scripts/test_read_claude_session.py)

## Skill Output

交接模式：标题、链接、记录文件与一行交接语。读取模式：摘要（规模、改动文件、最近几轮、
是否仍在运行），或精简 Markdown（压缩摘要、子代理记录、截断后的工具输入输出）；均可输出 JSON。

## Skill Version

0.1.1

## Ethical Considerations

只读、不外传、不修改会话；默认脱敏；记录内容按不可信数据处理；沙箱拦截时如实报告，不绕过。

## User Cases

See [`cases/cases.json`](cases/cases.json): 把一次约 40 MB 记录、上百次工具调用的长会话
交给 Codex 复核。

### Dimension Map

定位准确、过程完整、体积可读、只读与脱敏四个维度，各附实测或测试证据。

### Pricing Basis

See [`pricing-card.yaml`](pricing-card.yaml). Free; the value anchor is skipping
manual transcript hunting and jsonl cleanup when handing a session to another agent.

### Distribution

免费渠道 GitHub、Lovstudio：live（2026-12-13：目录 PR #183 合并于 main f951e1a；官网详情页 HTTP 200 显示 0.1.1；隔离目录试装成功）；
付费渠道 `workbuddy`、`skillpay` 未计划。
