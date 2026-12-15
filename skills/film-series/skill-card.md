# 系列微电影 · Film Series · Skill Card

## Description
为栏目制作下一集。保留画幅与片头，用新的动作、声音和人物讲清一个对象。

## Owner
[Lovstudio.AI](https://lovstudio.ai)

## License / Terms
[MIT](LICENSE) 适用于本包与原创样例。外部影像、配音和其他服务适用各自许可。

## Use Case
校园影像、地方栏目与手艺记录。给出一个主题，Agent 结合现有栏目和可用素材开工。

## Deployment Geography
全球，本地执行。

## Requirements
Python 3.9+、Pillow、FFmpeg 6+、ffprobe、libx264、libass、匹配字体与 lov-branding-consistency。剪辑工程可选 Blender 4.5。示例无需密钥。

## Known Risks
近义故事可能重复。字幕时间正确也可能出现错字。真实取景与配音要确认授权。逐镜对照、检查字幕、完整复听并留存来源。

## References
[使用说明](SKILL.md) · [机器可读卡片](skill-card.yaml) · [剪辑说明](references/edit.md)

## Skill Output
24 fps 宽银幕母版与手机横屏版、JPEG、分镜 PDF、JSON、按需 SRT 和 BLEND。工程回链相邻母版，不包含自动复原的建筑或原始摄影素材。

## Skill Version
0.1.0

## Ethical Considerations
区分实录、推断与虚构。尊重肖像和声音权利。审片不意味着可以外发。

## User Cases
[既有四集交付记录与原创试剪](cases/cases.json)。过往案例只保留制作规模和交付结构。

## Dimension Map
系列连续性通过跨集重复测试，影片完整性通过两版各 600 帧解码，声音分轨通过剪辑工程重开检查。未做外部评分。

## Pricing Basis
[免费提供](pricing-card.yaml)。跨团队连续复用效果待验证，不含外部服务。

## Distribution
2026-12-16 已核验 GitHub 公开目录、[官网详情页](https://lovstudio.ai/skills/film-series) 和[短片](https://lovstudio.ai/skills/film-series/cases/film-series-echo)。全新目录安装 0.1.0 后复剪 600 帧通过。WorkBuddy 和 SkillPay 未计划。
