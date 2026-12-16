---
name: lov-promo-poster
description: >
  做一组能直接发朋友圈、微信群的宣传图：先看真实产品或活动素材，一张只讲一个点，出可扫码的高清成图。Use when: “做几张宣传图”“出一组朋友圈海报”“活动回顾图”“make promo images for WeChat Moments”。
license: MIT
compatibility: "Python 3.9+、Playwright（Chromium）、Pillow、NumPy、qrcode；宿主要能看图。生图可选：OPENROUTER_API_KEY 或宿主自带的生图工具。"
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.1.1"
  card_standard: lovstudio/skill-card/v1
  content_class: microcopy
  tags:
    - poster
    - wechat-moments
    - promotion
    - qr-code
---

# 宣传图大师 · Promo Poster Master

做一组能直接发出去的宣传图：朋友圈、微信群、私聊都能用。每张只讲一个点，单独发也看得懂；
字和二维码用代码排，放大清楚，扫得出。

## Triggers

### Activate when

- “做几张产品宣传图”“出一组图，我发朋友圈”。
- “给这个活动做几张回顾图”“这门课下周开，做几张图宣传一下”。
- “第二张换个说法”“价格改了，图跟着改”：改做过的那一组。
- Use this when the user says "make promo images for WeChat Moments" or "design a set of share posters for my product".

### Do not activate when

- 要印出来贴在现场的海报、展架、易拉宝：`lov-event-poster`。
- 一张图把产品讲全：`lov-product-onepage`；把长内容排成手机长图：`lov-mobile-infographic`。
- 视频封面：`lov-channels-cover`；宣传视频：`lov-promo-media-creator`。
- 只要朋友圈文案：`lov-output-wechat-moment`；兑换码卡片：`lov-redeem-campaign`。

## 好在哪

1. **先看真东西。** 打开产品用一遍，翻完现场照片，读完原文。图上每句话都说得出从哪看来的。
2. **画面是它自己的。** 从它的物件、结构、动作、界面、原话、数字里挑一样撑起整张图，占一半以上；
   二维码或主句最好长在上面。盖住名字，换成别家也能用，就是还没想好。
3. **一张一个点。** 主句十个字上下，副句最多两行。英文装饰、小字附注、换个说法再说一遍的话，都不放。
4. **该谁画谁画。** 字、二维码、图表、版式用代码；要看得见材质的物件才生图；界面、人、现场用真图。
5. **会变的话只放一张。** 价格、名额、免费次数变了，只重出那一张。
6. **看成图算数。** 缩到手机宽看，按朋友圈的方块看，扫码，打开链接。

## User Profile (cross-session)

`skill.yaml` 声明 `user-profile/v1`。每次运行先读：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-promo-poster --pretty
```

品牌名、官网和 Logo 在 `brand` 下；本 Skill 的长期记录在 `skills.lov-promo-poster.records` 下：`output_dir`（成图放哪）、
`logo`（Logo 文件）、`footer`（页脚写什么）、`avoid`（用户说过不要的）。用户直接说出要长期记住的，用
`profile_store.py record ... --confirm` 写入并报告保存路径。详见 `references/user-profile.md`。

## Skill Group Composition

读 `references/skill-composition.md`。图上的字过 `lov-branding-consistency`，其余由本 Skill 完成。

## Workflow (MANDATORY)

**按顺序执行。** `SKILL_DIR` 是本 Skill 的安装目录。脚本退出码 0 正常，1 出错，2 图有必须改的问题。

### Step 1: 看真东西

```bash
python3 "$SKILL_DIR/scripts/promo.py" new <工作目录>
```

打开链接、文件和照片，像用户一样用一遍，截图和原件放进 `a/`。填 `plan.md` 开头三行：宣传什么，发给谁、发到哪，
看完做什么。用户没说的这样定：发朋友圈和群，3:4，二维码打开产品主页。

张数没说就做 3、4 或 6 张，朋友圈里排得整齐；能说的点不够就少做。

### Step 2: 定每张讲什么

读 `references/hooks.md`。先写八到十句主句，挑出最想转给朋友看的几句，填进 `plan.md` 的表：
主句、副句、画面、出处和核对日期。没有出处的话不上图。

### Step 3: 先做一张

读 `references/visual.md`，想好画面，在 `set.html` 里先做最能代表它的那一张，试两三种底色：

```bash
python3 "$SKILL_DIR/scripts/promo.py" font <工作目录> noto-serif-sc     # 宋体；黑体是 noto-sans-sc
python3 "$SKILL_DIR/scripts/promo.py" qr <工作目录> https://example.com
python3 "$SKILL_DIR/scripts/promo.py" shot <工作目录> 01
```

页脚换成用户的 Logo 和名字，没有 Logo 就删掉那个 `<img>`。打开 `draft/01.png` 看：画面不看字也认得出是什么，再往下做；
不行就换画面，不要靠加字补。

### Step 4: 做成一组

字体、页脚、二维码位置一致，底色和版式各不相同。不带序号跑 `shot`，先看 `draft/看-手机宽.jpg` 和 `draft/看-朋友圈.jpg`，
再一张张看原图。脚本报的问题按下面的表改；它查不出来的自己看：

- 三秒能看懂吗，像不像一家的，有没有两张撞脸。
- 生成的物件真不真：笔画对不对，有没有塑料感，同一个物件有没有用两次。
- 截图里的字有没有切掉一半，照片里有没有不该出现的人和信息。

### Step 5: 出成图

价格、名额、功能这些会变的，当天再核对一遍，然后：

```bash
python3 "$SKILL_DIR/scripts/promo.py" export <工作目录> --out <成图文件夹> --name <主题>宣传图 --suffix <日期>-v0.1
```

成图是 2160×2880 的 JPG。文件夹里只有要发的图，全选就能复制；源文件在旁边的 `<成图文件夹>-源文件`。
脚本会把每张缩到几种手机宽度扫一遍码，再打开链接。文件名和位置按用户的约定，没有就放当前目录的 `output/images/`。
发小红书等别处，尺寸和二维码见 `references/sending.md`。

### Step 6: 交付

把图发给用户，说清楚这几点，别的不用展开：

- 先发哪一张。
- 哪一句会过期，在第几张。
- 哪些画面是生成的；哪些没能核实。

**改图**：`<成图文件夹>-源文件` 就是工作目录，在里面只改那一张，换 `--suffix` 只导出那一张：

```bash
python3 "$SKILL_DIR/scripts/promo.py" export <成图文件夹>-源文件 04 --out <成图文件夹> --name <主题>宣传图 --suffix <日期>-v0.2
```

旧的会移到 `-源文件/旧版`，不会混着发出去。

## 脚本报的问题

| 报什么 | 意思和改法 |
| --- | --- |
| 出画、缺图 | 必须改：字跑到画面外，或素材打不开 |
| 扫不出、打不开 | 必须改：二维码被挡、太小、颜色太浅，或链接不通 |
| 看不清 | 字和背后的画面太接近：换颜色，或压暗背后那一块 |
| 字小 | 手机上看不清：放大，或删掉这行 |
| 孤字 | 最后一行只剩一个字：改几个字，或手动断行 |
| 贴边、叠字、太挤 | 挪开 |
| 码小 | 放大到提示的尺寸，或换短网址 |
| 会糊 | 图片放大太多：换大图，或缩小画面 |
| 字体 | 想用的字体没生效：用 `font` 装，或改名字 |

确实要留的：元素加 `data-small` 免查字小，加 `data-lint="off"` 整块不查；生图用的版样写成 `section.p.guide`，不会导出。

## Dependencies

```bash
python3 -m pip install --user playwright pillow numpy qrcode opencv-python-headless
python3 -m playwright install chromium
```

装字体要 npm，没有就用系统字体。macOS 上另用系统自带的识别来扫码。

## 通用反馈闭环

用户在本 Skill 驱动的任务中提出修改意见时，先判断是只改这一组图，还是以后每次都该这样。
前者只改当前的图；后者先改本 Skill 的说明或脚本、升版本、跑自测，再把修改应用到当前的图。
