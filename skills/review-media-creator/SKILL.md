---
name: lov-review-media-creator
description: >
  产品实测片：把真用过一款产品的录屏剪成有好有坏的短片，录之前给实测单，交审前逐句核对片里的结果、用时、花费和价格。
  Use when making a hands-on product review video from a screen recording.
license: MIT
compatibility: >
  Portable Agent Skills format. The check runs on Python 3.9+ with the standard library.
  Editing, mixing, subtitles and delivery run in lov-video-studio (written against 0.42.0).
depends_on:
  - lov-branding-consistency
  - lov-video-studio
dependencies:
  - name: "lov-video-studio（剪辑、配乐、字幕、质检与交付；缺失时停在剪片前）"
    check: 'test -f "${MEDIA_CREATOR_DIR:-$HOME/.agents/skills/lov-video-studio}/references/styles/footage.md"'
    install: "npx -y lovstudio@latest skills add media-creator -y"
  - name: "lov-media-publisher（可选：定稿后发布；只做片子不需要）"
    check: 'test -f "$HOME/.agents/skills/lov-media-publisher/SKILL.md"'
    install: "npx -y lovstudio@latest skills add media-publisher -y"
metadata:
  author: lovstudio
  version: "0.1.0"
  card_standard: lovstudio/skill-card/v1
  content_class: microcopy
  suite: lov-film
  tags:
    - video
    - product-review
    - hands-on
    - screen-recording
    - film-style
---

# 产品实测片 · Hands-on Review

把你真用过一款产品的录屏，剪成一条有好有坏的短片。片里每个结果，都能在录屏里找到。

最要紧的一条：**没测过的，不说测过。** 宣传片替产品说话，实测片替观众试。

本 Skill 管判断和核对：测什么、哪些话能说、哪些要剪掉。
剪辑、配乐、字幕、质检和交付都用 `lov-video-studio`（天才剪辑师），不另做一套。

## Triggers

### Activate when

- 「我刚录了一段某产品的体验，帮我剪成短片」。
- 「我想实测一下这个工具，先告诉我该录什么」。
- 「做一期产品实测」「这两款工具拿同一个任务比一比，做成片子」。
- Turn this hands-on recording into a product review video.
- Tell me what to record before I review this app.

### Do not activate when

- 自己的产品，或者只想说好话：交给 `lov-promo-media-creator`。
- 参观一家公司，替对方剪片：交给 `lov-visit-media-creator`。
- 教人一步步操作：交给 `lov-video-studio` 的实录精剪。
- 没用过产品，只谈看法：交给 `lov-koubo-media-creator`。
- 写实测文章，不做视频：交给 `lov-writing-style`。
- 片子已经定稿，只要上传：交给 `lov-media-publisher`。

## User Profile (cross-session)

每次运行读取 `skill.yaml` 声明的 `user-profile/v1`：语言、品牌名与官方 Logo、工作区，
以及 `skills.lov-review-media-creator.records`（栏目名、出镜怎么放）。当前请求优先。
作者直接说出的长期偏好立即写回，并报告保存路径：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" record --skill-id lov-review-media-creator --path records.presenter --value '"small-circle"' --confirm
```

推断出来的值只留在本次。产品名、账号、合作条件一律不写进 Profile。完整契约见 [references/user-profile.md](references/user-profile.md)。

## Skill Group Composition

动手前读 [references/skill-composition.md](references/skill-composition.md)：哪些步骤交给天才剪辑师，发布交给谁。

## Hard gates

1. **账本没过，不交审。** `review_check.py check` 退出码为 0，才能把审片版交给作者。找不到出处的话剪掉，不为了过检查去改账本，也不在画面上贴「待确认」。
2. **没跑完任务，不叫实测。** 录屏里没有一个从开始到结果的真实任务，片子只能叫「体验」。
3. **不替作者编评价。** 好和坏都用作者录屏里说过、做过的；没说过的不补，真没有缺点就写明原因。
4. **关系要说清。** 朋友做的、对方送的、收费合作的，在口播、字卡或发布文案里说出来。自己的产品不做实测。
5. **先脱敏，再剪。** 账号、余额、邀请码、二维码这些，打码烧进素材里再上时间线。
6. **不自行发布，不碰账号。** 登录、付费、注册由作者自己做；公开发布要作者同意。

## Workflow (MANDATORY)

### Step 0: 接上天才剪辑师

- 由天才剪辑师加载进来的：它的「开工」已经做完，从 Step 1 开始。
- 单独调用的：先完整读取 `$HOME/.agents/skills/lov-video-studio/SKILL.md`，做完「总 · 开工」，片型按实录精剪，再回到这里。
  没安装就给出上面的安装命令，停在剪片前；Step 1–4 不依赖它，可以先做。

### Step 1: 定立场

问清作者和产品方的关系：自己买的、免费版、朋友做的、对方送的、收费合作、自己的产品。会话里说过就不再问。

- 自己的产品，或者只许说好话：改用 `lov-promo-media-creator`。
- 其余的往下走，把关系记进账本。

### Step 2: 定任务

**还没录**：复制 [assets/templates/test-sheet.md](assets/templates/test-sheet.md)，替作者填好上半页，交给作者去录。

- 任务只要一个，是作者手上真要做的事，十几分钟能看到结果。
- 写清怎样算做成。开始、结果、前后余额各录一眼，等待和报错也录着。
- 比两款产品时，同一个任务、同一份素材各跑一遍。

**已经录好**：从头看一遍，找出有没有跑完的任务。

- 有：记下开始、结束、结果和花费，片子叫「实测」。
- 没有：告诉作者这是「体验」，想叫「实测」要补录哪一段。作者不补，就按「体验」往下做。

### Step 3: 记账

```bash
cp -n "$SKILL_DIR/assets/templates/review.example.json" work/review.json
```

按 [references/claims-ledger.md](references/claims-ledger.md) 填。片里要说的每句结论和数字都归进四类：

| 类型 | 要求 |
| --- | --- |
| 亲测结果 | 录屏里有从开始到结果的时间 |
| 界面原文 | 录屏第几分几秒，画面上的字逐字抄 |
| 产品方的说法 | 片里说清是对方说的 |
| 个人看法 | 不用出处，里面不能有数字 |

### Step 4: 脱敏

从头到尾看录屏，处理账号名、头像、手机号、余额、邀请码、二维码、密钥、别人的信息和过期的活动横幅。
做法见 [references/editing.md](references/editing.md)「脱敏」，结果写进账本的 `privacy`。

### Step 5: 剪片

先读 [references/editing.md](references/editing.md)，再按天才剪辑师的实录精剪做：`$HOME/.agents/skills/lov-video-studio/references/styles/footage.md`。没有特别要求时这样定：

- 原声，按体验的顺序走，不另配念稿的开头。
- 画面用真实录屏，不重画界面；出镜缩成左下角的小圆。
- 口误、算错的数、没出处的话剪掉。等待剪短；说到快慢，就说出实际用了多久。
- 至少留一处不满意或不适合的地方。

做完它的收尾质检，得到审片版、字幕和封面。

### Step 6: 交审前检查

```bash
python3 "$SKILL_DIR/scripts/review_check.py" check work/review.json --subs SUBTITLES.srt --cards work/cards.txt
```

`--cards` 是画面上除字幕以外的全部文字：片名、章节、标注、封面，一行一句；画面上没有别的字就用 `--no-cards`。

脚本过了，再自己做两件事：

1. 它抽出的三条说法，回录屏看一眼对不对。
2. 把成片看一遍，账号、余额和二维码有没有漏。

然后导出账本（文件名照作者的习惯），和审片版、封面一起交给作者。要作者定的事最多三件：

```bash
python3 "$SKILL_DIR/scripts/review_check.py" table work/review.json -o deliverables/claims.md
```

作者提了意见，改完重跑这一步。

### Step 7: 发布前复查

作者要发布时，当天打开产品页，把片里的价格和活动再看一次，日期写进 `checked_on`，然后：

```bash
python3 "$SKILL_DIR/scripts/review_check.py" check work/review.json --subs SUBTITLES.srt --cards work/cards.txt --copy work/post.txt --publish
```

`--copy` 只放标题和简介。过了再交给 `lov-media-publisher`，并告诉作者两件事：

- 收费合作的，按平台规则声明。
- 整片都在介绍别的平台时，小红书限流过一次，删网址、剪片段都没用。发不发由作者定。

## Dependencies

- Python 3.9+ 标准库；`validate_skill.py` 另需 PyYAML。
- `lov-video-studio`：剪辑、配乐、字幕、质检与交付。
- `lov-branding-consistency`：字卡、标题和封面文字交付前过一遍。
- 可选：`lov-media-publisher` 发布。
