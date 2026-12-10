# 纪录短片 · Documentary Short

![Version](https://img.shields.io/badge/version-0.1.7-CC785C)

`lov-documentary-media-creator` · Documentary Short

把一个真实的人，或者一段反复发生的历史，做成 1.5 到 5 分钟的纪录短片：画面以真实影像为主，关键的话由当事人自己说，旁白听得出是一个人在讲，每个数字和每句引语都有出处。

规矩来自两部已发布的人物片、作者在制作中留下的 26 条反馈，以及一条播放 10 万以上的参考片的拆解。那两部片制作过关，播放没有走远，所以这里多了一层传播设计和发布后的记数。它去掉已知的拖累，不承诺爆款。

## 安装

本地源码安装（共享入口加宿主相对链接）：

```bash
ln -s "$(pwd)" "$HOME/.agents/skills/lov-documentary-media-creator"
ln -s ../../.agents/skills/lov-documentary-media-creator \
  "$HOME/.claude/skills/lov-documentary-media-creator"
```

上架到目录之后可以用：

```bash
npx lovstudio skills add documentary-media-creator -g -y
```

## 用法

做新片：

> 做一条何以某某，用他自己的话讲。

> 以历次听证会的回顾为主题做一条短片。

Skill 先回答选题五问，建证据账本，然后把节拍表、旁白全文、素材清单和花费写成一份方案给你批。你同意之后它才下载素材、合成声音，发来整段试听；试听确认之后才进画面，出审片版。发布之后记数复盘。

只检查：

```bash
python3 scripts/script_lint.py script.json                 # 旁白写法
python3 scripts/voice_liveliness.py narration.wav          # 旁白念得平不平
python3 scripts/voice_liveliness.py --same-voice lines/*.wav  # 切好的各句像不像同一个人念的
python3 scripts/check_timeline.py timeline.json            # 时间线
python3 scripts/final_check.py review.mp4                  # 编码后的成片
python3 scripts/retro.py report --file metrics.jsonl       # 发布读数
```

## 两种片型

| 片型 | 讲什么 | 必须有的拍子 |
|---|---|---|
| 人物片 `portrait` | 一个人：受过什么，怎么过来的 | 钩子、转折、峰、结尾 |
| 编年回顾 `chronicle` | 一类事反复发生，直到有一次不一样 | 钩子、至少三个回合、转折、回答、结尾 |

## 检查什么

- 时间线：第一拍是不是钩子、钩子是不是真实影像；真实影像占比；音乐是不是一条床、只换一次；旁白有没有压原声；结尾是不是停在字卡上；争议事实有没有进旁白；未清权素材有没有被标成可发布；敏感题材。
- 旁白：口号短句、反转句、对仗排比、冒号揭晓、套话、替人物说心里话、对观众喊话、设问、过长的句子。
- 成片：开头三秒的黑场、定格、静音；正片里的黑场与长定格；静音段数；响度、真峰和逐十分之一的走势。

检查通过只说明没有违反规则，不说明片子好看，也不说明有人看过。

## 规则文档

- [保留与扬弃](references/keep-and-drop.md)：每条做法的结论和依据。
- [传播设计](references/spread-design.md)：选题五问、开头、编号与加码、停留、转折、结尾、复盘。
- [片型与节拍表](references/archetypes-and-beats.md)
- [旁白稿、原声与音色](references/script-and-voice.md)
- [画面、音乐与成片检查](references/picture-and-sound.md)
- [证据账本、权利与敏感题材](references/evidence-and-rights.md)
- [时间线格式](references/timeline-format.md)

## 用户 Profile（跨 session）

`skill.yaml` 声明 `user-profile/v1`。除了共享的用户与品牌资料，这个 Skill 会读写十项自己的记录：默认画幅、默认片型、声音来源、片名位置、黑底字卡、片尾方式、交付响度、上一部的旁白音色、合成服务、上一部片的项目位置。你直接说出的长期偏好由 `scripts/profile_store.py` 写回 Profile。

详见 [`references/user-profile.md`](references/user-profile.md)。

## 原子组合

渲染、发布、封面、转写各有独立的 Skill，通过文件交接，都是可选的。和励志短片 Skill 的分工、为什么不做成 Kit，见 [`references/skill-composition.md`](references/skill-composition.md)。

## 可信度卡与用户案例

- `skill-card.yaml` / `skill-card.md`：用途、依赖、风险、输出与维度。
- `cases/cases.json`：两个真实案例。其中[复查一部已发布的人物片](cases/why-buffett-recheck/README.md)附转换脚本、时间线和两份检查报告；时间线保留结构与时间，文字换成了等长占位符。
- `pricing-card.yaml`：免费，以及重新评估的条件。

## 质量门

```bash
python3 scripts/validate_skill.py .
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```

## 依赖

- Python 3.8+ 标准库
- FFmpeg 与 ffprobe（`final_check.py` 和它的测试）
- numpy（`voice_liveliness.py`；没装时它的测试跳过）
- PyYAML（`validate_skill.py`）
- `lov-branding-consistency`

## License

MIT。只涵盖本 Skill 的指令、脚本、模板和测试，不授予任何第三方素材的使用权。
