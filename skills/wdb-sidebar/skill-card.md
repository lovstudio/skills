# 微信会话侧栏 · WDB Sidebar · Skill Card

## Description

把微信聊天绑定到 Codex 项目会话。新来信到达后，侧栏列出可编辑的回复和下一步建议。

## Owner

由 LovStudio 维护，可在[问题追踪页](https://github.com/lovstudio/skills/issues)提交已脱敏的使用反馈。

## License / Terms

使用 [MIT 许可](LICENSE)。分发时保留版权和许可声明，另见 [WDB 许可](references/WDB-LICENSE)。

## Use Case

活动群临时调整时间。负责场地的会话可以提醒你核对预约，负责文案的会话可以列出邀请卡上需要同步修改的地方。

## Deployment Geography

在 macOS 本机运行，所在地区需可用对应模型服务。网页只监听本机地址。

## Requirements / Dependencies

需要 Python 3.9 或更高版本。正式使用需配置本机微信 4.x 数据源和支持 app-server 的 Codex CLI，加密数据另需 SQLCipher。演示可直接运行。依赖声明见 [SKILL.md](SKILL.md)。

## Known Risks and Mitigations

- 来信进入已绑定会话的上下文和模型服务。逐项确认目标，需要时暂停或解绑。
- 来信可能包含不可信指令。生成建议使用只读会话，采用前由用户复核。
- 最新记录不完整时暂停处理并提示核对。已回复或过期的结果会被丢弃。

## References

- [机器可读说明](skill-card.yaml)
- [操作步骤](SKILL.md)
- [运行环境与限制](README.md)

## Skill Output

每个绑定可以设置关注重点。以消息游标、目标会话和草稿版本核对结果。侧栏显示纯文字，命令行返回 JSON 状态。

## Skill Version

0.1.0

## Ethical Considerations

仅绑定本人有权处理且允许交给对应模型的聊天。解绑无法撤回已进入 Codex 的内容。发送微信由用户完成。

## LovStudio Evidence

### User Cases

[案例](cases/cases.json)记录两次使用虚构来信的验证，包括独立测试会话与真实 Codex 的联调。

### Dimension Map

按分发准确性、建议可用性和事件触发验证。可复现的测试见 [test_sidebar.py](scripts/test_sidebar.py)。

### Pricing Basis

与同系列微信工具一样免费安装，模型费用由使用者承担。详见[定价说明](pricing-card.yaml)。

### Distribution

GitHub 与 LovStudio 官网免费分发。2026-12-23 状态为 live。[官网详情页](https://lovstudio.ai/skills/wdb-sidebar)返回 HTTP 200，显示 0.1.0。隔离目录安装通过，核心脚本与发布副本一致。未开通付费渠道。
