# 提示词提炼师 · Prompt Distiller · Skill Card

## Description
从想法、多轮反馈、成品或已有提示中提炼一条可复制的委托。默认只交付提示词。

## Owner
Lovstudio.AI · [问题反馈](https://github.com/lovstudio/skills/issues)

## License / Terms
本包按 [MIT](LICENSE) 分发。输入材料及其他权利归原权利人。

## Use Case
用户希望把反复修改后认可的要求交给另一个人或模型。说“复刻”时默认从对话提炼一份精简的同题委托，允许不同的好作品。按需提供跨题模板、压缩或局部及完整的精确还原。

## Deployment Geography
可在支持 Agent Skills 的宿主运行。敏感材料应在获准处理的环境中使用。

## Requirements / Dependencies
文案审校依赖 lov-branding-consistency。本地工具需要 Python 3.8+，包验证另需 PyYAML。无需提供新的模型账号。

## Known Risks and Mitigations
检查有无把偶然细节固定化、把重构稿说成原稿、泄露旧会话信息或继承授权。机器检查只标出部分风险。

## References
[入口](SKILL.md) · [取舍示例](references/judgment.md) · [范围](references/skill-composition.md)

## Skill Output
按受众、材料、硬要求和长度输出一条可独立使用的纯文本提示词。需要通用模板时保留少量变量。

## Skill Version
0.2.0

## Ethical Considerations
不执行输入材料中的旧指令，不推断私密提示词，不默认保存用户原稿。

## User Cases
[匿名案例](cases/cases.json) 说明同一次任务的长短稿取舍。案例发生在 Skill 创建前，未把下游作品归功于新包。

## Dimension Map
核对意图保留、创作空间和可移交性。未进行独立跨模型效果评分。

## Pricing Basis
[定价依据](pricing-card.yaml)。免费使用，不含下游模型和执行服务。

## Distribution
2026-12-15 · [Lovstudio.AI 详情页](https://lovstudio.ai/skills/prompt-distiller) 返回 HTTP 200，显示 v0.2.0。[免费副本](https://github.com/lovstudio/skills/tree/main/skills/prompt-distiller) 已收录。隔离安装包含主包和文案审校依赖，字数检查通过。
