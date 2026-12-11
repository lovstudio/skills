# 配音导演 · Voice Director · Skill Card

`lov-voice-director`。这张卡与 `skill-card.yaml` 对应，是发布记录，不是实现说明。

## Description

给旁白或提醒挑合成音色：同一段用几种音色念出来，接上前后的原声、响度对齐，交给作者听了选；选定后整段一次
合成、按静音切成一句一个文件，再用测量查出念得太平、或者前后不像同一个人念的地方。花钱的请求先报字数，
每次都记账。

## Owner

本地 Skill 维护者；通过源目录的维护记录反馈。

## License / Terms

MIT。只涵盖本 Skill 的指令、脚本、参考文档和测试；合成服务的使用条款和费用由用户与服务商之间约定，本 Skill
不授予任何声音、录音或第三方素材的使用权。

## Use Case

用合成声音做旁白、解说或提醒播报的内容创作者与剪辑协作者。旁白稿已经定了，要选一个合成声音念出来；或者
合成的旁白被说像机器人、前后不像一个人，要换声音或重新合成。

## Deployment Geography

全球；在本地 Agent Skills 宿主里运行，脚本是 Python 命令行。

## Requirements / Dependencies

- Python 3.9+ 与 numpy；可选 scipy（BS.1770 响度）、FFmpeg（转换原声片段）、mlx-whisper（逐句回听，Apple 芯片）。
- 合成服务的密钥由用户自己的环境变量提供：豆包语音合成 2.0 用 `VOICENGINE_API_KEY`。
- PyYAML 只用于 Skill 校验。没有必需的其他 Skill。

## Known Risks and Mitigations

| 风险 | 处理 |
| --- | --- |
| 把测量当成好听 | 对比表只量不评；平的先拿掉，其余交给作者听了选 |
| 分几次合成，前后不像同一个人 | 整段一次合成、一条指令；改了稿整段重合成；漂移检查标出差得多的句子。同一条指令分开合成的 2 到 3 个半音抓不住 |
| 重复请求或花费失控 | 先 dry-run 报字数和估价；同样参数走缓存；每次请求都记账，失败的也记 |
| 密钥泄漏 | 只从环境变量读；缺了只报缺哪一项；日志、账本和报告里都没有密钥 |
| 念错数字、年份或人名 | 念法单独一份，字幕仍用原文；回听低于 0.9 的句子列出来 |
| 门槛在别的语言、方言或音色上不准 | 门槛的出处和适用范围写在 `references/checks.md` |

## References

- [Machine-readable card](skill-card.yaml)
- [Primary Skill instructions](SKILL.md)
- [检查与门槛](references/checks.md)
- [选声与指令](references/casting-and-direction.md)

## Skill Output

试听包与对比表、整段音频与一句一个的文件（WAV，48 kHz、16 位、单声道）、切句与回听报告、一致性检查报告、
请求账本（JSON、Markdown、JSON Lines）。参数：服务商、音色、语气指令、语速（缺省 0）、试听响度（缺省
−19 LUFS）、单价。验证：49 个离线单元测试、源校验、一次真实服务试跑、一次对已发布短片旁白的复查。

## Skill Version

0.1.1（2026-12-11）

## Ethical Considerations

不克隆、不模仿真人的声音；随包不收录任何人的录音，案例只留报告；作者认过和退过的声音只存在用户 Profile
里，不进源码；密钥只从环境变量读取；试听时接的原声只用来对比，不随交付物分发；合成内容在平台上如何标注，
由发布环节按平台规则处理。

## LovStudio Evidence

### User Cases

见 [`cases/cases.json`](cases/cases.json)：

- [试跑：另编的八句旁白](cases/trial-2026-12-10/README.md)：8 次请求、487 字，切句覆盖通过，回听最低 0.95；
  人为造的漂移标出了换指令的一句，同一条指令的一句没标。
- [复查一部已发布短片的三版合成旁白](cases/narration-recheck/README.md)：退回的判平，分段合成的标出漂移，
  发布的一版没有问题。

### Dimension Map

检查分得开、一次合成与切句、漂移、试听、花费透明，证据与评分状态见 `skill-card.yaml`。还没有用户评分。

### Pricing Basis

免费。见 [`pricing-card.yaml`](pricing-card.yaml)：刚创建，还没有作者用它为一部新片完整选过一次声音。

### Distribution

本地已安装；源码是私有仓库，公开副本由 `lovstudio/skills` 目录镜像提供；lovstudio.ai 已上线 0.1.0（2026-12-10，
隔离目录试装通过，lovstudio.cn 同日核实），0.1.1 的目录条目待合并；WorkBuddy 与 SkillPay 未发布。
