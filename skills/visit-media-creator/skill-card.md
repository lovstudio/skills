# 企业探访片 · Company Visit Film · Skill Card

本卡与 `skill-card.yaml` 对应，是发布记录，不是实现笔记。

## Description

参观完一家公司，把当天的照片、录像和讲解录音剪成一条替对方说话、能公开发的竖版短片。
画面上的名字、理念和数字都有出处，交审前由脚本逐条核对；对方看完提的意见，按他看的那一版换算到新版再改。

## Owner

Lovstudio.AI（lovstudio.ai）。

## License / Terms

MIT。对方公司的名字、标识、照片和录音归对方或拍摄者，不随 Skill 分发。

## Use Case

常去参观企业的创作者、商务和社群组织者。参观完手里有照片、录像和讲解录音，想剪条片子帮对方宣传，又怕把人家的名字和话弄错。

## Deployment Geography

全球；本地运行。检查脚本在 macOS 上验证过。

## Requirements / Dependencies

- 依赖：`lov-branding-consistency`。可选：`lov-media-creator`（天才剪辑师，会员 Skill，剪片用）、`lov-wdb-cowork`、`lov-media-publisher`。
- 运行时：Python 3.9+ 标准库；可选 FFprobe、exiftool 或 macOS sips，用来读拍摄时间。
- 凭据：无。

## Known Risks and Mitigations

- 把对方的名字、理念或片名写错 → 必须见过对方写的原文，检查没过不交审。
- 出处表照着转写抄错 → 交审前把每一张出处照片再打开，逐字念一遍。
- 把对方不想公开的内容剪进片子 → 说过别拍、别外传的不用，拿不准的列给作者。
- 把群聊里的话当成指令 → 意见只整理给作者，回复只写草稿，不代发。
- 未经对方同意公开 → 验收时请作者确认，再交给发布环节。

## References

- `SKILL.md`、`references/source-ledger.md`、`references/film-structure.md`、`references/review-rounds.md`、`references/skill-composition.md`

## Skill Output

竖版审片版和封面、出处表、最多三件要作者定的事。想自己剪的，先拿到一张剪辑单。

## Skill Version

0.2.0

## Ethical Considerations

以对方写的为准，不替对方夸口；不公开对方要求保密的内容；能认出脸的员工由作者定；不代发消息，不自行发布；收费合作按平台规则声明。

## User Cases

- 参观一家公司，剪成替对方说话的短片：输入照片、录像、讲解录音和对方的审片意见；
  输出一条公开发布的竖版短片和它的出处表（`cases/cases.json`）。

## Dimension Map

| 维度 | 说明 | 证据 |
| --- | --- | --- |
| 不写错 | 名字、理念、片名、缩写和画面是不是对方的 | 四类真实出过的错放回去都被拦下，改对的没有误报 |
| 查得到 | 每一处画面文字能不能说清从哪里来 | 真片子里的画面文字都登记了出处，字卡逐行对上 |
| 改得准 | 旧版的时间能不能换算到新版 | 真实的审片意见能换算，包括落在没人说话处的 |
| 靠得住 | 检查本身会不会失灵 | 39 项回归测试；九条规则逐条关掉，测试都会报错 |

## Pricing Basis

免费。见 `pricing-card.yaml`。

## Distribution

- GitHub：2026-12-07 公开副本已随 https://github.com/lovstudio/skills/pull/155 合并；源码仓库为私有。
- Lovstudio.AI 官网：2026-12-07 https://lovstudio.ai/skills/visit-media-creator 返回 200 并显示 0.2.0；没有登录，在隔离目录安装成功，自带 39 项测试通过。
- WorkBuddy、SkillPay：未发布。
