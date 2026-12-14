# Jam 数字分身 · Jam Digital Twin · Skill Card

## Description

整理 OpenAgents Jam 的知识、开场与示例，帮助维护者确认实际对外展示的内容。

## Owner

Lovstudio.AI · [问题反馈](https://github.com/lovstudio/skills/issues)

## License

[MIT](LICENSE) 适用于本工具。输入材料与平台服务沿用各自许可。

## Use Case

创作者挑选允许公开的文章，准备一个可试问的分身。维护者也可直接检查已有链接。

## Deployment Geography

可在支持 Agent Skills 的本地环境运行。网络功能依赖当地 OpenAgents 服务可用性。

## Requirements

Python 3.9+、lov-branding-consistency。源校验用 PyYAML。管理操作要求对应的账号权限。

## Known Risks

公网发布可能使历史对话可被阅读和复制。人工审阅材料和访客权限，单独验证回答。自动检查无法确认所有隐私风险。

## References

[工作流](SKILL.md) · [交付步骤](references/delivery.md) · [机器可读卡片](skill-card.yaml)

## Skill Output

输入经授权的资料或访客链接，输出 Markdown 和 JSON。核对账号、话题、云端及发布状态。无权限的项目标为未测。

## Skill Version

0.1.0

## Ethical Considerations

说明分身身份。重要事实保留出处，未经授权不确认商务承诺。不要把受保护的材料交给云端。

## User Cases

[脱敏验收记录](cases/cases.json) 展示如何区分两个同名入口。

## Dimension Map

身份按账号核对，内容按话题顺序和正文核对，访问按实际发布状态核对。当前没有跨用户评分。

## Pricing Basis

[免费提供](pricing-card.yaml)，积累更多可回读的使用记录。平台额度和人工服务不在其中。

## Distribution

2026-12-14 · [GitHub 公开目录](https://github.com/lovstudio/skills/tree/main/skills/init-jam) 与 [Lovstudio.AI 详情页](https://lovstudio.ai/skills/init-jam) 已收录 v0.1.0。独立安装后，十五项离线测试与公开页核验均已通过。WorkBuddy 和 SkillPay 未计划发布。
