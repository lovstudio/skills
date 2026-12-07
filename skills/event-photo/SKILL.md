---
name: lov-event-photo
description: >
  活动照片批量修图：自然美颜不改长相，全组 Logo 位置大小统一，原图不动，从成片像素验收。Use when asked “把这批活动照片美颜一下，统一加 Logo”, or to retouch event photos and add a logo to all.
license: MIT
compatibility: "Portable Agent Skills format. Requires image viewing, Python 3.9+, opencv-python 4.8+, Pillow 10.1+ and NumPy. Runs locally without network; SVG logos also need rsvg-convert."
dependencies:
  - name: opencv-python, Pillow, NumPy
    check: python3 -c "import cv2, numpy, PIL"
    install: python3 -m pip install "opencv-python>=4.8" "pillow>=10.1" numpy
metadata:
  author: lovstudio
  version: "0.1.0"
  card_standard: lovstudio/skill-card/v1
  content_class: deterministic-output
  tags:
    - event-photo
    - batch-retouch
    - logo
    - group-photo
    - photography
---

# 活动修图师 · Event Photo Retoucher

给一个活动照片文件夹和一个 Logo，得到一套成片：人看着精神、仍然是本人，Logo 在每张照片上
位置和大小都一样，原图一个字节没动。照片全程留在本机。

## Triggers

### Activate when

- “把这批活动照片美颜一下，统一加上我们的 Logo”
- “现场照片批量修图，Logo 放右上角”
- “这个文件夹里的合影帮我精修，别修得不像本人”
- “给这些照片统一打个 Logo，不用美颜”
- The user asks to “retouch these event photos and add our logo to all of them”.

### Do not activate when

- 单人职业照、换发型、去帽子：交给 `lov-professional-portrait`。
- 给一张图加说明底栏或边框：交给 `lov-image-decorator`。
- 从视频里挑照片：交给 `lov-video-moments`。
- 下载喔图相册：交给 `lov-alltuu-album`，下载好的文件夹可以再交给本 Skill。
- 没有 Logo、想设计一个：交给 `lov-gen-logo`。
- 去掉照片上别人的水印或 Logo：不做。
- 瘦脸、大眼、换脸、AI 重绘：不做。

## Hard Rules

1. **一致性优先于单张最优。** Logo 的角落、大小、颜色、样式全组只有一套规则。不要逐张挑“最干净的
   角”：每张单看都合理，放在一起就是乱。脚本会拒绝给单张照片设 Logo。
2. **Logo 以官方源文件为准。** 不自己重画，不照着旧照片里的 Logo 仿一个。要加字就沿用官方版式和最
   接近的字体，并先给用户看。
3. **已有水印或 Logo 的照片先问。** 停下来问有没有无水印的原片。不去水印，也不叠两个 Logo。
4. **先小样，后全组。** 三张小样经用户确认后再跑全组。用户明说“不用问、直接出”时可以跳过确认，
   但仍要自己看过小样。
5. **看图判断谁是真人，不靠颜色。** 默认所有人脸都修；屏幕、海报、反光里的人由你看编号图后排除。
   换一种灯光，颜色就会把真人认成投屏。
6. **不美白。** 同一张照片里谁深谁浅，修完还是谁深谁浅。
7. **原图只读，旧版不删。** 每次都写进新的版本目录；用户明确说删，才把旧版移到废纸篓。
8. **照片不出本机。** 照片里是真人，不上传、不当示例。发布和分享由用户另外要求。

## User Profile (cross-session)

每次运行先读共享 Profile：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" read --skill-id lov-event-photo --pretty
```

| 记录（`skills.lov-event-photo.records`） | 用途 | 默认 |
| --- | --- | --- |
| `logo_file` | 常用 Logo 文件 | 无，要问 |
| `logo_corner` | Logo 放哪个角 | `top-right` |
| `logo_width` | Logo 宽度占图宽的比例 | 横长 Logo 0.26 |
| `strength` | 美颜强度 | `1.0` |

优先级：当前请求 > 项目上下文 > 本 Skill 记录 > 共享 Profile > 默认值。用户明说“以后 Logo 都放左下角”
这类长期偏好时立即写入并报告保存路径：

```bash
python3 "$SKILL_DIR/scripts/profile_store.py" record --skill-id lov-event-photo \
  --path records.logo_corner --value '"bottom-left"' --confirm
```

不保存照片、照片路径和人脸数据。详见 `references/user-profile.md`。

## Skill Group Composition

读 `references/skill-composition.md`：本 Skill 只负责“照片文件夹 + Logo → 验收过的成片目录”。
下载相册是可选的上游，发布和分享是可选的下游。

## Workflow (MANDATORY)

```bash
ep() { python3 "$SKILL_DIR/scripts/event_photo.py" "$@"; }   # 用函数，zsh 不会拆分变量里的命令
WORK="<临时目录>/event-photo"      # 放联系表和设置；宿主有 scratchpad 时用 scratchpad，不要放在照片文件夹里
```

### Step 0: 运行环境

- `SKILL_DIR` 未设置时，从当前 Skill 的安装目录解析；确认 `scripts/event_photo.py` 和
  `assets/yunet/face_detection_yunet_2023mar.onnx` 都在。
- 缺依赖时脚本会给出安装命令。

### Step 1: 看完全部照片

```bash
ep scan "<照片文件夹>" --work "$WORK" --logo "<Logo 文件>" --prefix "<活动名-日期>"
```

- 没有 Logo 就先问用户要官方的透明底 PNG 或 SVG；只要美颜时不传 `--logo`。
- 打开每一张 `$WORK/contact-*.jpg`，全部看完再写设置。边看边记：

| 看到 | 怎么办 |
| --- | --- |
| 照片上已经有水印或 Logo | 按 Hard Rule 3 停下来问；没有原片的，写 `"exclude": true` |
| 画面里有投屏、海报、电视、镜子或玻璃反光 | 打开 `$WORK/faces/<编号>.jpg`，把不是真人的号码写进 `skip_faces` |
| 已经调过色、风格明显 | `"tone": false`。后期软件导出的会自动关，联系表上标 `edited` |
| 已经被别的软件磨过皮，或像 AI 重绘的 | `"strength": 0, "tone": false`，只加 Logo，并告诉用户是哪几张 |
| 整场室内偏暗、人脸发灰 | 最外层 `"lift": 0.3` 到 `0.6` |
| 只有个别逆光 | 那一张 `"lift": 0.4` 到 `0.8` |

- 打不开的照片已经列出来，不影响其他照片；记下来，最后告诉用户。

### Step 2: 写设置

改 `$WORK/config.json`。没提到的保持默认：

```json
{
  "prefix": "年会-2026-01-15",
  "logo": {"file": "logo.png", "corner": "top-right", "width": null, "margin": 0.04, "shadow": 0.18},
  "strength": 1.0, "tone": true, "lift": 0,
  "photos": {
    "012": {"skip_faces": [2, 5]},
    "031": {"strength": 0, "tone": false},
    "040": {"exclude": true}
  }
}
```

| 设置 | 说明 |
| --- | --- |
| `logo.corner` | `top-right`、`top-left`、`bottom-right`、`bottom-left` |
| `logo.width` / `logo.margin` | 占图宽的比例。`width` 为 `null` 时自动：横长 Logo 26%，方形 Logo 9% |
| `logo.shadow` | Logo 下面那层淡阴影，0 是没有 |
| `strength` | 美颜强度，0 是不美颜，别超过 1.3 |
| `tone` | 整张照片的提亮和色彩 |
| `lift` | 额外提亮，0 到 1；所有人一起提，不改变谁深谁浅 |
| `photos` | 按编号单独设：`skip_faces`、`strength`、`tone`、`lift`、`exclude`。不能单独设 Logo |

Logo 大小按**图宽**算，不按长边：手机和公众号按宽度铺满，按长边算会让竖版的 Logo 小一大截。
代价是在电脑上整屏看，横版的 Logo 会比竖版显大，要提前告诉用户。

### Step 3: 出三张小样

```bash
ep sample --work "$WORK"            # 自动挑：人最多的横版、脸最大的竖版、Logo 最难认的一张
ep sample --work "$WORK" --only 003,017,021
```

- 先自己看 `$WORK/sample-review/` 的总览和前后对比（左边原图，右边修后）。脸发灰就加 `lift`，
  像塑料就降 `strength`，改完重出。
- 把 `$WORK/sample/` 的三张给用户看，问一次：Logo 的位置、大小、样式，和修图程度行不行。
  确认后再往下走。

### Step 4: 跑全组

```bash
ep run --work "$WORK" --out "<新的版本目录>"
```

- 目录里已有文件时脚本会拒绝，换一个新版本号。
- 退出码 3 表示有照片没处理成，其余照常出片，原因在 `处理清单.csv` 里。

### Step 5: 验收

```bash
ep verify --work "$WORK" --out "<版本目录>"
```

- 脚本直接量成片像素：Logo 位置和宽度的偏差不超过图宽的 0.1%；尺寸与原图一致；没有 GPS；原图
  校验和不变；同一张照片里的肤色深浅顺序没有反。
- 再看 `$WORK/review/`：
  - `overview-*.jpg` 全部看完，找 Logo 压到人脸、压到合作方 Logo、在背景上看不清的。
  - `before-after-*.jpg` 看人脸：五官没变形，脸上没有色块，没磨成塑料，没比原来暗。
- 两样都过了才算完成。有问题改设置，换新目录重跑。

### Step 6: 交付

1. 先给结论：多少张、放在哪、有没有失败或跳过的。
2. 列出需要用户决定的：Logo 压到人脸的是哪几张；已有水印的是哪几张。
3. 成片目录可以直接发给别人；前后对比图在 `$WORK` 里，不要放进成片目录。
4. 用户要删旧版时，移到废纸篓。

## 失败与恢复

| 信号 | 恢复 |
| --- | --- |
| 用户说 Logo 乱、大小不一 | 跑 `verify` 看实测偏差；再确认没有混进旧版本的文件 |
| 用户说 Logo 不对 | 回到官方源文件，不在自己改过的版本上继续改 |
| Logo 压到人脸或合作方 Logo | 列出是哪几张，请用户决定全组换角还是接受；不单独挪一张 |
| 浅色或相近颜色的背景上看不清 Logo | 优先换自带底色的官方版本，不去压暗照片 |
| 脸上有色块、像塑料 | 多在侧脸，先给那一张降 `strength` |
| 同一张合影里有人修了有人没修 | 看编号图：没框到的是检测漏了（背影、遮挡、太小），如实告诉用户 |
| 提示“照片文件夹和上次 scan 时不一样” | 重新 `scan`。编号会变，`config.json` 里的 `photos` 要重新核对 |
| 处理进程崩溃、内存不够 | 加 `-j 1` |

## Dependencies

- Python 3.9+、opencv-python 4.8+、Pillow 10.1+、NumPy。
- SVG Logo 需要 `rsvg-convert`；HEIC 在 macOS 上用自带的 `sips`，其他系统装 `pillow-heif`。
- RAW 不支持，先转成 JPG。
- 人脸检测用随包的 YuNet 模型（MIT，见 `assets/yunet/NOTICE.md`），只找位置，不识别身份。

## Validation

```bash
python3 scripts/test_event_photo.py     # 离线测试，全部用合成图
python3 scripts/validate_skill.py .
```
