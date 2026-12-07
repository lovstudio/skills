# 活动修图师 · Event Photo Retoucher

![Version](https://img.shields.io/badge/version-0.1.0-CC785C)

给一个活动照片文件夹和一个 Logo，得到一套成片：自然美颜、仍然是本人，Logo 在每张照片上位置和大小
都一样，原图不动。照片全程留在本机。

## 安装

```bash
npx lovstudio skills add event-photo -g -y
```

依赖：

```bash
python3 -m pip install "opencv-python>=4.8" "pillow>=10.1" numpy
```

## 使用

对 Agent 说：

- “把这个文件夹里的活动照片美颜一下，统一加上我们的 Logo，放右上角。”
- "Retouch these event photos and add our logo to all of them."

Agent 会先看完全部照片，出三张小样给你确认，再处理全组，最后从成片像素上验收。

也可以手动运行：

```bash
ep() { python3 scripts/event_photo.py "$@"; }
ep scan   照片/ --work /tmp/ep --logo logo.png --prefix 年会-2026-01-15   # 联系表、人脸编号图、config.json
ep sample --work /tmp/ep                                                # 三张小样
ep run    --work /tmp/ep --out 年会精修-v0.1                             # 全组
ep verify --work /tmp/ep --out 年会精修-v0.1                             # 验收
```

输出：

```text
年会精修-v0.1/
├── 年会-2026-01-15-001.jpg …     # 尺寸与原图一致，sRGB，不带 GPS
└── 处理清单.csv                  # 每张修了几张脸、排除几张、Logo 的实际位置、失败原因
```

## 它怎么修

- **不改长相。** 只压斑块、匀肤色、去油光和镜片反光；毛孔和胡茬保留，脸型五官不动。
- **不美白。** 提亮按整张照片来，所有人一起；色偏也是整张照片用同一个校正量。谁深谁浅不变。
- **屏幕里的人不修。** 由 Agent 看人脸编号图排除，不靠颜色猜。
- **Logo 全组一套规则。** 大小按图宽算，横版竖版在手机上看起来一样大。
- **坏图不拖累别人。** 打不开的照片写进清单，其余照常出片。

## 边界

- 不去水印，不叠两个 Logo，不做瘦脸、大眼、换脸和 AI 重绘。
- 不附带任何品牌的 Logo，由你提供透明底 PNG 或 SVG。
- 太小的脸（不到 60 像素宽）只跟着全组校色，不磨皮。
- 背影和遮挡严重的脸检测不到。RAW 要先转成 JPG。

## 用户 Profile（跨 session）

在 `skill.yaml` 中声明 `user-profile/v1`。本 Skill 的长期记录放在 `skills.lov-event-photo.records`：
`logo_file`、`logo_corner`、`logo_width`、`strength`。用户明说的长期偏好由 `scripts/profile_store.py`
写回，详见 [`references/user-profile.md`](references/user-profile.md)。

## 原子组合

本 Skill 只负责“照片文件夹 + Logo → 验收过的成片目录”。见
[`references/skill-composition.md`](references/skill-composition.md)。

## 质量门

```bash
python3 scripts/test_event_photo.py     # 离线测试，全部用合成图
python3 scripts/validate_skill.py .     # 需要 PyYAML
```

## License

MIT。随包的 YuNet 人脸检测模型同为 MIT，见 [`assets/yunet/NOTICE.md`](assets/yunet/NOTICE.md)。
