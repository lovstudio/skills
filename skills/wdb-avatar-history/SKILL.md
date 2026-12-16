---
name: lov-wdb-avatar-history
description: >
  微信头像时光机：从本机微信的群头像里找回你用过的旧头像，按年份排成一张总览图，每张另存一个文件。Use when: “找回我以前的微信头像”“把历年头像排成一张图”“recover my old WeChat avatars”。
license: MIT
compatibility: "macOS 本地微信 4.x，需已完成密钥准备的 lov-wdb-cli；Python 3.9+、Pillow、NumPy；能访问微信的头像服务器。"
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.1.0"
  card_standard: lovstudio/skill-card/v1
  content_class: microcopy
  tags:
    - wechat
    - avatar
    - timeline
    - photo-wall
---

# 微信头像时光机 · WeChat Avatar Time Machine

找回你微信用过的旧头像，按年份排成一张总览图，每张另存一个文件。

微信只能看到上一张头像，但群头像会把成员当时的头像拼进去。很多老群后来没再更新，旧头像就留在里面。
本 Skill 把这些群头像取回来，切出你那一格，去重、核对、定日期。

## Triggers

### Activate when

- “能不能找回我微信以前用过的头像”“我换过哪些微信头像”。
- “把我历年的微信头像排成一张图”。
- Use this when the user says "recover my old WeChat avatars" or "show my WeChat profile picture history".

### Do not activate when

- 找别人用过的头像：不做，见硬性规则 1。
- 只想看上一张：微信里就有，依次点「我 → 头像 → 头像 → 右上角… → 查看上一张头像」。
- 查聊天、联系人、朋友圈，或下载好友现在的头像：交给 `lov-wdb-cli`。
- 导出聊天记录：交给 `lov-wdb-export`。

## Hard Rules

1. **只找本人的。** 同样的办法也能翻出同群其他人的旧头像，所以脚本没有指定别人的参数，也不要改脚本去做。
2. **只读，不碰聊天。** 数据只经 `lov-wdb-cli` 的隔离副本读取，只用到联系人库和头像缓存；不打开微信原库，
   不在微信目录里写东西。
3. **只连微信的头像服务器。** 用来下载群头像。头像、账号、群名不发给任何别的服务。
4. **不看脸认人。** 检查结果时只看切得对不对、有没有重复；拿不准是不是本人的，交给用户看。
5. **产物不带标识。** 图片和文件名里不出现账号、群号、群名、本机路径；`verify` 没过不交付。
6. **用完就删。** 工作目录里有下载来的群头像，含别人的头像；交付后运行 `clean`。

## User Profile (cross-session)

`skill.yaml` 声明 `user-profile/v1`。每次运行先读：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-wdb-avatar-history --pretty
```

用到的长期记录都在 `skills.lov-wdb-avatar-history.records` 下：`account`（默认微信账号片段）、
`output_dir`（产物放哪）、`photo_dirs`（找清晰版的照片文件夹）。用户直接说出要长期记住的值时，用
`profile_store.py record ... --confirm` 写入并报告保存路径。头像和找回的结果不保存。
详见 `references/user-profile.md`。

## Skill Group Composition

读 `references/skill-composition.md`：取数交给 `lov-wdb-cli`，图上和文件名里的文字过 `lov-branding-consistency`，
其余由本 Skill 完成。

## Workflow (MANDATORY)

**按顺序执行。** `SKILL_DIR` 是本 Skill 的安装目录，没设置就换成实际路径。每个命令打印一份 JSON；
退出码 0 成功，1 出错（看 `error.stage`），2 核对没过。

| `error.stage` | 怎么处理 |
| --- | --- |
| `dependency` | 按提示装 Pillow、NumPy，或先安装 `lov-wdb-cli` |
| `account` | 交给 `lov-wdb-cli` 准备密钥；有多个账号时问用户用哪个，传 `--account` |
| `read` | 按 `cause` 和 `reason` 用 `lov-wdb-cli` 排查 |
| `recover` | 这个办法在这个账号上用不了，把 `message` 告诉用户 |
| `work`、`wall`、`font`、`photos` | 按 `message` 改参数 |

### Step 1: 先估能找回多少

```bash
python3 "$SKILL_DIR/scripts/avatar_history.py" check
```

看 `outlook`（按「本人排在名单前 9 位」的群数算）：

- `good`：100 个以上，直接往下做。
- `few`：10 到 99 个，先告诉用户可能只有几张，再往下做。
- `veryFew`：不到 10 个，说明情况，问用户还要不要做。

### Step 2: 找回

```bash
python3 "$SKILL_DIR/scripts/avatar_history.py" recover --work <工作目录>
```

工作目录用一个新的空目录，不要放在会被同步或提交的地方。耗时大约是 `check` 里的 `aboutMinutes` 分钟，
放后台跑，或把命令超时放宽到 10 分钟；中断了原样重跑，会接着做。

| 字段 | 怎么处理 |
| --- | --- |
| `currentAvatar: newest` | 群头像里最近出现的就是账号现在的头像，结果可信 |
| `currentAvatar: added` | 群头像里还没有现在这张，已补在最前面。刚换头像属正常；用户说这张用了很久，就是这个办法在这个账号上不准，停下来说明 |
| `currentAvatar: older` | 停下来说明：最近的群头像里切出来的不是现在这张 |
| `currentAvatar: null` | 没取到现在的头像，少核对一项，交付时说明 |
| `skipped.unknownSize` 占了大半 | 微信换了拼图样式，见 `references/how-it-works.md` 的「尺寸没见过」 |
| `downloadProblems` 里 `network`、`http429`、`http5xx` 很多 | 网络不通或被限流，过一会儿原样再跑一遍 |

### Step 3: 看一遍

```bash
python3 "$SKILL_DIR/scripts/avatar_history.py" wall --work <工作目录> --out <工作目录>/review.jpg --ids
```

打开 `review.jpg`，每张下面标着编号：

- 同一张头像出现两次：归组的界线太严，`recover` 加 `--threshold`，比上次打印的 `threshold` 大 2 左右，重跑。
- 某一张像两张叠在一起：界线太松，调小 2 左右，重跑。
- 某一张明显切歪了、是空白或默认头像：在 `avatars.json` 里把它的 `status` 改成 `drop`。

`avatars.json` 从新到旧排列，可以直接改：`status` 取 `confirmed`、`unsure`、`drop`；`date` 写
`YYYY-MM-DD` 或 `null`；`precision` 的含义见下面的「日期的含义」。改完直接出图；再跑 `recover` 会重新生成
这个文件，手工改的和换上的清晰版都会丢，所以要调 `--threshold` 就先调。

### Step 4: 找清晰版（可选）

用户给了照片文件夹才做。找回的头像只有 39 到 63 像素，能对上原照片就换成清晰版。

```bash
python3 "$SKILL_DIR/scripts/find_originals.py" --work <工作目录> --photos <照片文件夹>...
```

1,500 张照片约 40 秒，照片多就放后台。`adopted` 是已自动换上的；`maybe` 是差一点的，看
`originals/review.jpg` 左右对比，是同一张就把那一条的 `candidate.image` 抄到 `original`。
`takenAfterDate` 里的照片拍摄日期比头像还晚：对得上就说明推算的日期早了，改 `date`；
另存过的照片日期不准，不能当依据。

### Step 5: 出图并核对

```bash
python3 "$SKILL_DIR/scripts/avatar_history.py" wall --work <工作目录> --out <总览图>.jpg --files <存单张的空目录>
python3 "$SKILL_DIR/scripts/avatar_history.py" verify --work <工作目录> --wall <总览图>.jpg --files <存单张的目录>
```

文件名和位置按用户的约定；没有约定就放当前目录的 `output/images/`。标题默认「微信头像」，用 `--title` 改；
用户用英文就加 `--lang en`。`verify` 退出码为 2 时不交付，先解决没过的那一项；某一项的 `ok` 是 `null`，是没法核对，
交付时说明。最后自己打开总览图看一眼。

### Step 6: 交付

先说找回多少张、总览图和单张在哪，再说这几点，别的不用展开：

- **时间**：标了月日的准到几天；写着「前后」的年份是推算的。
- **清晰度**：有几张清晰，其余放大会糊。
- **待确认**：最后一行请用户看看是不是自己的。是就把 `status` 改成 `confirmed`，不是就改成 `drop`，重新出图。
- **不保证一张不漏**：没有任何群头像留住的，找不回来。

可以请用户在手机上核对一下：微信「查看上一张头像」里的那张，应该是总览图上的第二张。

### Step 7: 清理

用户确认没有要改的之后：

```bash
python3 "$SKILL_DIR/scripts/avatar_history.py" clean --work <工作目录>
```

## 日期的含义

日期来自微信服务器返回的群头像生成时间，是这张头像在群头像里**最早出现**的那天，真正换头像可能早几天。

| `precision` | 图上怎么写 | 含义 |
| --- | --- | --- |
| `day` | `09-20` | 前后两张头像相隔不到一周，准到几天 |
| `month` | `9月` | 相隔不到一个月 |
| `year` | 只在年份那一行 | 只能确定年份；最早的那一张还可能更早 |
| `about` | 年份下面写「前后」 | 没有可信日期，按群的先后推算 |
| `none` | 「年份不明」 | 排不出来，不硬猜 |

原理、实测数字和出错时的处理见 `references/how-it-works.md`。

## Dependencies

- `lov-wdb-cli`，已完成密钥准备。
- Python 3.9+、Pillow、NumPy：`python3 -m pip install --user pillow numpy`。
- 找清晰版时，HEIC 照片用 macOS 自带的 `sips` 转换。

## 通用反馈闭环

用户在本 Skill 驱动的任务中提出修改意见时，先判断是只改这一次的成品，还是以后每次都该这样。
前者只改当前成品；后者先改本 Skill 的脚本或规则、升版本、跑自测，再把修改应用到当前成品。
