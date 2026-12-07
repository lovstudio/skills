# 企业探访片 · Company Visit Film

![Version](https://img.shields.io/badge/version-0.2.0-CC785C)

参观完一家公司，把当天的照片、录像和讲解录音剪成一条替对方说话的竖版短片。画面上的名字、理念和数字，都查得到出处。

## 安装

```bash
npx lovstudio skills add visit-media-creator -g -y
```

免费，不用开会员。剪片用你自己的剪辑软件就行；已经在用天才剪辑师（`lov-media-creator`）的，会自动接上。

本地源码安装：

```bash
ln -s "$(pwd)" ~/.agents/skills/lov-visit-media-creator
ln -s ../../.agents/skills/lov-visit-media-creator ~/.claude/skills/lov-visit-media-creator
```

## 用法

- 「今天参观了一家公司，拍了照片也录了音，帮他们剪条宣传短片」
- 「对方看完，说 50 秒那段不要，照他的意思改」

你给：参观时拍的照片或录像、讲解的录音、公司名，和至少一样对方自己的材料（展板、演示屏、官网）。

你拿到：竖版审片版和封面，一张出处表，最多三件要你定的事。想自己剪的，先拿到一张剪辑单。

## 交审前会拦住什么

替别人的公司说话，最容易出这四类错：

| 错 | 怎么发现的 |
| --- | --- |
| 片名用了自己的话，不是对方的 | 没见过对方写这句话 |
| 片名底下是别家的画面 | 照片是进对方的门之前拍的 |
| 缩写漏解释了一个字母 | 字母和公司的名字对不上 |
| 理念照着录音转写，错了一个字 | 没见过对方写的原文，或者和原文差一个字 |

单独检查一份出处表：

```bash
python3 scripts/visit_check.py check assets/templates/visit.example.json --cards assets/templates/cards.example.txt
```

对方按旧版的时间提意见，换算到新版：

```bash
python3 scripts/find_moment.py --old v0.1.srt --at 0:50-0:58 --new v0.2.srt
```

出处表的写法见 [`references/source-ledger.md`](references/source-ledger.md)。

## 用户 Profile（跨 session）

`skill.yaml` 声明 `user-profile/v1`。语言、品牌 Logo 和工作区从共享 Profile 读取；
讲解人要不要署名、开头要不要首帧这类偏好，记在 `skills.lov-visit-media-creator.records`。
对方公司的信息不写进 Profile。详见 [`references/user-profile.md`](references/user-profile.md)。

## 质量门

```bash
python3 scripts/validate_skill.py .
python3 -m unittest discover -s tests
```

## 依赖

- `lov-branding-consistency`；可选 `lov-media-creator`（会员 Skill）、`lov-wdb-cowork`、`lov-media-publisher`
- Python 3.9+ 标准库（`validate_skill.py` 另需 PyYAML）；读拍摄时间用 FFprobe，加上 exiftool 或 macOS 的 sips

## License

MIT
