# Agent 空间管家 · Agent Storage Butler · Skill Card

## Description

按图片、视频或文档筛选 Codex 和 Claude 的本机文件，从大到小查看，预览内容并核对来源。

## Owner

Lovstudio.AI · [官方网站](https://lovstudio.ai)

## License

[MIT](LICENSE)。工具许可不包含用户素材的权利。

## Use Case

在工作区增长时先按体积定位候选，预览和核对后决定保留哪些文件。

## Deployment Geography

全球，本机运行。以 macOS 为主要验证环境。

## Requirements

Python 3.9+、本地浏览器。可选 FFmpeg、zstd。移动需安装 Send2Trash。

## Known Risks

素材可能仍被别的项目引用。默认只读，管理模式要求核对清单。会话、Git 项目和硬链接保持只读。文件逻辑体积无法精确代表可释放空间。

## References

[使用说明](README.md) · [机器可读卡片](skill-card.yaml)

## Skill Output

中英文双语本机图库、JSON 文件清单、统计摘要和移后回执。支持按来源、类型和大小筛选，按需比对重复内容。

## Skill Version

0.2.0

## Ethical Considerations

只处理已授权目录，避免共享本机地址、绝对路径、记录或预览内容。

## User Cases

[脱敏案例](cases/cases.json) 记录了跨工作区的大文件核对条件与结果。

## Dimension Map

文件身份、来源覆盖和操作边界均有本地测试，未进行外部评分。

## Pricing Basis

本机工具免费提供。[定价依据](pricing-card.yaml) 说明交付范围和复评条件。

## Distribution

2026-12-15，[GitHub 目录](https://github.com/lovstudio/skills/tree/main/skills/agent-media) 已收录 0.2.0。[Lovstudio.AI 详情页](https://lovstudio.ai/skills/agent-media) 返回 200，显示 Agent Storage Butler 及 0.2.0。隔离安装后，两个启动入口均可用，12 项回归测试通过。未提交 WorkBuddy 或 SkillPay。
