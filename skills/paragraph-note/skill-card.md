# 一段笔记 · Take Note · Skill Card

## Description
把材料里最值得记住的一件事写成一个自然段，留下具体场景、解释和必要证据。

## Owner
Lovstudio.AI · [问题反馈](https://github.com/lovstudio/skills/issues)

## License
[MIT](LICENSE)。保留原有许可和版权声明。原始材料的权利归属不变。

## Use Case
读完一段问答、观察记录或文章摘录后，想把一个发现单独收进笔记本。

## Deployment Geography
全球。适用于支持 Agent Skills 的文本宿主。

## Requirements
依赖 `lov-branding-consistency` 审校。使用共享 Profile 需要 Python 3.8+，校验需要 PyYAML，无专用账号要求。

## Known Risks
压缩文字可能混淆局部与整体，或者把相关写成因果。交付前逐个核对读数及其条件，留下能改变结论的疑点。

## References
[使用说明](SKILL.md) · [机器可读卡片](skill-card.yaml) · [示例](references/examples.md)

## Skill Output
一段 Markdown 或纯文本。可指定主题、篇幅和语言。检查能否脱离原对话读懂，并逐项核对事实。

## Skill Version
0.2.0 · `lov-take-note`

## Ethical Considerations
不把转述当亲历，不披露无关身份和路径，不自动保存或公开原文。

## User Cases
[匿名记录和公开复测](cases/cases.json) 展示了怎样从一次追问中留下解释，以及两个看似相同的词为什么无法直接去重。

## Dimension Map
准确性可用 Python 实验复核。独立性可单读示例检查。取舍可对照书店练习中的未决原因。没有独立评测分数。

## Pricing Basis
[免费](pricing-card.yaml)。仅从已有材料写成一段，通用模型也可承担，尚无独立省时数据。扩展为托管或批量服务时复评。

## Distribution
目录短名保留 `paragraph-note`，安装后使用 `lov-take-note`。

2026-12-16 · [GitHub 公开副本](https://github.com/lovstudio/skills/tree/main/skills/paragraph-note) 和[官网](https://lovstudio.ai/skills/paragraph-note)已上线。详情页返回 HTTP 200，显示 v0.1.0 和 Unicode 示例。隔离安装包含审校依赖，源校验通过。WorkBuddy、SkillPay 未列入本次发布。
