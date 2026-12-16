# Agent Master · Skill Card

## Description

检查 Codex 启用入口。通过 Agent Storage Butler 查看工作区文件。

## Owner

[Lovstudio.AI](https://lovstudio.ai)

## License

[MIT](LICENSE)，用户文件权属不变。

## Use Case

需要核对同名入口，或想查清 Agent 工作区的大文件。

## Deployment Geography

本机运行，主要验证环境为 macOS。

## Requirements

Python 3.9+。检查启用项需 Codex，扫描需 Agent Storage Butler。

## Known Risks

本机路径可能包含个人信息。发现错误时无法确认列表完整。

## References

[使用说明](README.md) · [功能分工](references/skill-composition.md)

## Skill Output

JSON 摘要、重名报告和只读文件预览。

## Skill Version

0.1.1

## Ethical Considerations

只处理授权范围，保留用户安装与文件。

## User Cases

[两次本机核对](cases/cases.json) 仅记录统计结果。

## Dimension Map

核对启用状态、覆盖范围与只读转交。未做外部评分。

## Pricing Basis

[免费](pricing-card.yaml)，无需托管服务。

## Distribution

2026-12-16 已核对 [GitHub 公开副本](https://github.com/lovstudio/skills/tree/main/skills/agent-master)、[国际站](https://lovstudio.ai/skills/agent-master) 和 [国内站](https://lovstudio.cn/skills/agent-master) 的 0.1.1。空项目安装通过六项测试，并通过同目录的空间管家完成文件扫描。
