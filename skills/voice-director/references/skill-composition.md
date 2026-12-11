# Skill Group Composition

本 Skill 只负责一件事：给定的文字，用作者认可的声音念出来，前后一致，并留下逐句文件和测量。
写稿、混音、播报都不在这里。

## Nearby Skills Inspected

2026-12-10 按各自的路由描述和实际输入输出看过（不只看名字）：

| Skill | 和声音有关的部分 | 关系 |
| --- | --- | --- |
| `lov-documentary-media-creator` 纪录短片 | 旁白稿、音色试听、整段一次合成、`voice_liveliness.py` 量起伏与漂移 | 上游：交来旁白稿和原声片段；它自带的起伏检测与本 Skill 重叠，保留不动，以后可以改成交给本 Skill |
| `lov-media-creator` 天才剪辑师（含 narrative-vlog、混音） | 合成旁白的验收（回转写、每秒字数）、别家服务的坑、混音和响度 | 上游（旁白稿）与下游（混音）；混音、响度归它 |
| `lov-koubo-media-creator`、`lov-promo-media-creator`、`lov-motion-media-creator`、`lov-3d-motion-media-creator`、`lov-fourier-portrait` | 各自写了一部分配音规则，写法和门槛不统一 | 上游：做到“声音”这一步可以交给本 Skill，不强制 |
| `lov-media-publisher` 视频分发助手 | `notify_user.py` 用云端音色播报交接提醒 | 下游：拿走选定的提醒音色 ID，写进它自己的 `records.notify_tts`；播报、失败只发通知由它负责 |
| `lov-voice2srt` 人人字幕 | 语音转文字、字幕 | 不组合：方向相反；本 Skill 的回听用本机转写，只为核对念对没有 |
| `lov-human-writing`、片型 Skill 的写稿步骤 | 改稿、去 AI 味 | 上游：稿子在那边定，本 Skill 不改一个字 |
| `lov-podcast-media-creator` | 真人录音的播客剪辑 | 不组合：没有合成声音 |

## Atomic Handoffs

| 方向 | 交来 / 交出 | 负责验收的一方 |
| --- | --- | --- |
| 片型 Skill → 本 Skill | 定稿的旁白稿（一句一行，`id`、`text`），可选前后原声片段、指定候选、费用上限 | 片型 Skill 对文字负责 |
| 本 Skill → 作者 | 试听包 `audition.wav` 与对比表 | 作者听了选定 |
| 本 Skill → 剪辑 Skill | 整段 `full.wav`、逐句 `lines/<id>.wav`、`takes.json`、一致性报告 | 本 Skill 对“前后一致、没切丢、念对了”负责；混音、响度、和画面对位归剪辑 Skill |
| 本 Skill → 播报提醒的 Skill | 选定的音色 ID，按对方的 Profile 记录写入 | 对方负责播报和失败处理 |

## Overlap Decisions

- 纪录短片 Skill 的 `voice_liveliness.py` 和本 Skill 的 `voice_check.py` 量法相同；判“平”从纪录短片 0.1.8 起
  也一致：音高、音量两项都不到 10 才算平，只有一项不到的标偏平（理由见 [检查与门槛](checks.md)），切开的单句
  只查漂移、不判平。纪录短片的声音这一步还用自己的脚本，以后改成交给本 Skill 时再删掉那边的重复。
- 剪辑 Skill 里关于合成旁白的验收（回转写、每秒字数）在本 Skill 里有对应检查：回听 0.9 和每秒字数的下限
  一致；每秒字数的上限这里缺省不判（一条认可并发布的旁白多数句子都超过它）。混音部分不搬。
- 视频分发助手的云端播报保留在它自己那边：它每次现合成一句提醒，本 Skill 只负责帮作者选声音。

## Composition Decision

Single Skill。试听、整段合成、切句、检查服务同一个结果（一个作者认可、前后一致的声音），共用同一份稿子、
同一个音色和同一条指令，拆成几个能单独触发的模块没有好处。脚本是同一流程里的几步，不是 Kit 模块。
相邻 Skill 都是按文件交接的可选关系，没有隐藏依赖。
