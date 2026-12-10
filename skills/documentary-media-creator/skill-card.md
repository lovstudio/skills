# 纪录短片 · Documentary Short · Skill Card

`lov-documentary-media-creator`

This human-readable card mirrors `skill-card.yaml`.

## Description

把一个真实的人或一段反复发生的历史做成 1.5 到 5 分钟的纪录短片：选题先过传播五问，建证据账本，节拍表、旁白稿和素材清单合成一份方案送审，文字与整段试听确认后才进画面；时间线、旁白写法和编码后的成片各有一个可复跑的检查，发布后记数复盘。渲染交给用户自己的剪辑执行器。

它不承诺播放量。

## Owner

本地 Skill 维护者；通过源目录的维护记录反馈。

## License / Terms

MIT。只涵盖本 Skill 的指令、脚本、模板和测试；不授予任何影像、录音、音乐、Logo 或第三方素材的使用权。

## Use Case

- 受众：做人物片、历史回顾片的内容创作者与剪辑协作者。
- 场景：有一个观众叫得出名字的人或一类反复发生的事，有公开的影像和当事人的原话，想做成有出处、看得下去的短片；或想知道一条已经做好的片子按这些规矩哪里可以改。
- 任务：选题五问与命题；证据账本；一份方案；旁白写法检查与时间线检查；整段试听、审片版与成片检查；发布后的读数台账。

## Deployment Geography

Global；本地 Agent Skills 宿主。

## Requirements / Dependencies

- Python 3.8+ 标准库；FFmpeg 与 ffprobe 用于成片检查；PyYAML 只用于 Skill 校验。
- `lov-branding-consistency`：读者可见文字的品牌门禁。
- 渲染执行器、语音合成服务、素材与音乐由用户提供。
- 本 Skill 不需要凭据，也不读取、保存或展示用户环境里的凭据。

## Known Risks and Mitigations

| 风险 | 缓解 |
|---|---|
| 把“容易做出爆款”理解成保证播放量 | 写明不承诺；传播设计逐条标注实测、作者意见或推断；发布后记数复盘 |
| 引用了没有出处的话或数字 | 证据账本先于节拍表；原话只认录音并逐句核；争议事实进旁白时判错 |
| 使用未清权的影像或音乐 | 逐条记权利状态；未清权最高到审片版；用不用、发不发只听作者本人 |
| 剪辑造成误导 | 一段原声只取一句完整的话；拼接要标记；作者性约定写明剪辑也是陈述 |
| 对公众人物不公平 | 指控与结论分开；保留被质问一方的回应；不拿外貌、口音、表情做文章 |
| 敏感题材处理不当 | 四类标记，缺少要求的处理时判错或提示 |
| 把机器检查当作看过片 | 状态分开报告，没人看过就写“未经人审” |
| 制作成本失控 | 默认不开子 Agent；三道确认一次送齐；先报价；成本台账 |

## References

- [Machine-readable card](skill-card.yaml)
- [Primary Skill instructions](SKILL.md)
- [保留与扬弃](references/keep-and-drop.md)
- [传播设计](references/spread-design.md)
- [时间线格式](references/timeline-format.md)

## Skill Output

方案、证据账本、时间线与检查报告、旁白写法检查报告、成片检查报告与状态报告、发布读数台账；Markdown、JSON 与 JSON Lines。不含渲染好的视频。

校验：`check_timeline.py` 的 52 个单元测试（含一部已发布成片的回归）；`script_lint.py` 的 21 个单元测试（回归样例是按一退一批两稿的句式另写的虚构稿）；`final_check.py` 与 `retro.py` 的 8 个单元测试，`voice_liveliness.py` 的 6 个单元测试；`scripts/validate_skill.py`。

## Skill Version

0.1.7

## Ethical Considerations

不编造引语、内心活动和因果；外语原声的字幕是翻译而不是改写；不模仿真人声音；引用他人影像只取讲清事情所需的长度并写明来源，能不能用由作者决定；对公众人物把质问与认定分开并保留其回应；涉及自杀自伤、近期去世、未成年人和未结诉讼时按标记处理；来源要求登录、验证或付费时不绕过。

## LovStudio Evidence

### User Cases

见 [`cases/cases.json`](cases/cases.json)。第一个案例是用新规矩复查一部已发布的人物片，说明在 [`cases/why-buffett-recheck/README.md`](cases/why-buffett-recheck/README.md)。

### Dimension Map

| 维度 | 证据 | 评分状态 |
|---|---|---|
| 证据来源 | 26 条反馈记录归并出的扬弃与保留清单；传播设计逐条标注依据种类 | 无用户评分 |
| 门禁有效 | 51 个测试；已发布成片上 1 项判错、6 项提示 | 创建时自测 |
| 旁白写法检查 | 真实两稿：被退回的一稿 19 处命中，获批准的一稿 0 处；随包样例是同句式的虚构稿 | 只在一对稿子上校准过 |
| 成片诊断 | 对已发布成片的响度、走势与开头的测量 | 机器测量，未经真人听感确认 |
| 传播效果 | 尚无；之前两部片的公开播放读数留在作者的项目里，作为基线 | 第一条按本 Skill 做完的片子 2026-12-10 才发布，读数未满 7 天 |

### Pricing Basis

免费。见 [`pricing-card.yaml`](pricing-card.yaml)：第一条按它从头做完的片子 2026-12-10 才发布，还没有复盘读数，效果未经数据验证；不含素材与音乐授权、语音合成、渲染、封面与发布；第一条片子发布满 7 天有复盘读数、累计 5 次外部完整使用或交付范围变化时重新评估。

### Distribution

| 渠道 | 状态 |
|---|---|
| 本地 | 已安装（2026-12-08） |
| github | 私有源码仓库 `lovstudio/documentary-media-creator-skill`（2026-12-08 推送）；公开副本由 `lovstudio/skills` 目录镜像提供 |
| lovstudio | 待上线（pending，免费，2026-12-10）：0.1.7 的目录条目待合并，详情页版本、隔离目录安装与 lovstudio.cn 副本还没有核实。上一版已上线（2026-12-08）：0.1.1 的目录条目已合并（`lovstudio/skills` 1c853cd）；lovstudio.ai 详情页显示 v0.1.1；隔离目录项目级安装得到 0.1.1，与源码提交 79ed3c2 逐文件一致。lovstudio.cn 的副本同日更新到同一次目录提交，详情页显示 v0.1.1 |
| workbuddy、skillpay | 未发布 |
