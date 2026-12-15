---
name: lov-city-arc
description: >
  一弧一城。给出城市，按抵达广播做弧形城市短片，用实物轮廓匹配转场、现场声和双语题名串起远景与日常。适合“用一道弧拍一座城”，或 make a city film with arc match cuts and an arrival announcement.
license: MIT
compatibility: "Agent with a video editor. Python 3.9+ for shot checks. FFmpeg/ffprobe 6+, Pillow and NumPy for cut proofs. PyYAML for package tests."
depends_on:
  - lov-branding-consistency
metadata:
  author: contributors
  version: "0.1.0"
  card_standard: lovstudio/skill-card/v1
  content_class: microcopy
  tags: [city-film, match-cut, field-recording, sound-design, bilingual-titles]
---

# 一弧一城 · A City in an Arc

一座站棚的钢梁接到伞面，伞面接到一只碗的远沿。镜头越走越近，观众的目光始终落在同一道弧上。

## Triggers

### Activate when

- “用一道弧拍一座城，做个横版，跟着到站广播剪。”
- “给这部弧形城市片检查相邻切口和动作卡点。”
- “Create a city film with arc match cuts timed to an arrival announcement.”

### Do not activate when

- 只做弧形排字、环绕航拍、普通旅行集锦、分章地图、提示词提炼或多平台发布。
- 用户只要短片创意时可给弧形方案，停在创意阶段。只要审片时直接做切口检查，不改母片。

## Workflow (MANDATORY)

### 1. 定范围

读取同目录 `skill.yaml`、[个人配置](references/user-profile.md)和[能力分工](references/skill-composition.md)。从宿主解析 user-profile/v1，按当前请求、项目、专属记录、共享偏好、公开品牌资料、默认值取用。只在明确要求跨任务保留某项偏好时，使用 `scripts/profile_store.py record --skill-id lov-city-arc`，传入已确认的字段、JSON 值与 `--confirm` 并报告保存位置。原片、许可、人名和本次城市不写入偏好。

只给城市也能开始。默认 16∶9 横版、中英文题名。若城市不明先从项目素材辨认，仍有多解才问。区分成片、试剪和复核。确定项目工作目录和输出目录，源文件只读。工具路径从当前 Skill 目录解析。成片需要能编辑视频的宿主，脚本负责复核。

### 2. 先剪声音，再选景

读[制作与审片](references/direction.md)。优先使用确实抵达目标地的机舱或列车实录。核对站名、线路、语言、来源、使用范围及原配乐。标出提示音、信息重音、停顿和尾音。没有可靠来源时继续做候选分镜、无广播试剪与素材缺口表。不能用合成播报冒充实录。核实前不宣称可公开使用。

从远景、街巷、器物、人物中挑有辨识度且能互接的镜头。为每镜写清“看谁、沿哪条实体边、发生什么、听到什么”。从可见物找弧，避免把地标强行掰弯。先做好三镜、两个切口的短样，检查轮廓和动作，再铺全片。

### 3. 建立逐镜表并制作

以[三镜样例](assets/three-shots.json)为字段示范，在项目目录另建逐镜表。按[校验指南](references/checks.md)记帧号、测量点和声画位置。镜头数量、停留时间和广播时长随素材决定。

1. 前景从下方升起，弧顶对准中心，两头向边缘落下。取上一镜最后一帧与下一镜第一帧叠放。先让轮廓合上，再检查速度和方向。贴合时直接切，靠动作和环境声衔接。
2. 只让合理旋转的物件或机位转动。遇人脸、直立建筑和结尾时稳住。若转场成了最先被看见的东西，退回干净切口。最后留数秒给动作和声尾。
3. 按可见主体题写双语短名，中文定气质，英文辅助辨认，保持具体准确。在原画面上按 lov-branding-consistency 复核，保护原话和专名。全文字幕另轨，关闭后仍可认出题名。
4. 在可用剪辑器内实际合成。先锁画面，再按动作帧混入现场声和拟音，广播停顿处让现场声露出。按请求导出带音频的恒定帧率母片。需要第二画幅就逐镜重新取景、定位题名、再测弧。

### 4. 以成片验收

从项目工作目录运行，可把 SKILL_DIR 设置为此包的绝对目录。

```bash
python3 "$SKILL_DIR/scripts/arc_check.py" plan.json
python3 "$SKILL_DIR/scripts/arc_check.py" plan.json --video film.mp4 --out review-01
```

读报告和全部叠图。逐帧查疑似闪帧，按原速看方向、速度和尾镜，再静音看弧、闭眼听声音、缩至手机尺寸读题名。将每一处提示对应到帧号与处置，修后重渲、复核前后切口。执行器不能试听或查看时如实标注未验项。禁止用表格完整、音轨非静音或脚本退出码证明审美、同步、实录真实性或许可。

### 5. 交付

成片请求交付可播放文件、逐镜表、来源与署名清单、切口叠图及简短审片记录。逐项说明未解决的素材、许可、未验证的视听部分。工具或授权不足时给实际完成的样段或方案，不宣称完片。公开发布、代勾条款和上传素材需在独立授权范围内进行。
