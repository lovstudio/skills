# 活动修图师 · Event Photo Retoucher · Skill Card

本卡与 `skill-card.yaml` 对应，是发布记录，不是实现笔记。

## Description

给一个活动照片文件夹和一个 Logo，批量做自然美颜，并在每张照片的同一位置加同样大小的 Logo；
原图不动，从成片像素验收。

## Owner

lovstudio，本地 Skill 源码维护。

## License / Terms

MIT。随包的 YuNet 人脸检测模型同为 MIT。照片和 Logo 的权利归各自所有者，本许可不涉及。

## Use Case

办活动、上课、做社群的主办方和运营，拿到一批现场照片要对外发。输入是照片文件夹和 Logo 文件；
输出是一个新的成片目录和处理清单。

## Deployment Geography

全球可用，不需要联网。已在 macOS 实测；Linux、Windows 未实测。

## Requirements / Dependencies

- Python 3.9+、opencv-python 4.8+、Pillow 10.1+、NumPy。
- 宿主能看图。SVG Logo 另需 `rsvg-convert`。
- 不需要账号或密钥。

## Known Risks and Mitigations

| 风险 | 缓解 |
| --- | --- |
| 修得不像本人，或把肤色深的人修白 | 不动脸型五官；提亮和校色按整张照片来；`verify` 检查深浅顺序 |
| 修了屏幕里的人，或漏了真人 | 默认全部修，由 Agent 看编号图排除；检测不到的如实说明 |
| Logo 压到人脸或合作方 Logo | 压到人脸的逐张列出，交给用户决定全组换角还是接受 |
| 真人照片外泄 | 全程本机，脚本不联网；成片去掉 GPS、序列号和机主名 |
| 覆盖或损坏原图 | 原图只读，输出必须是新目录，`verify` 核对校验和 |

## References

- [Machine-readable card](skill-card.yaml)
- [Primary Skill instructions](SKILL.md)
- [YuNet notice](assets/yunet/NOTICE.md)

## Skill Output

- 成片目录：与原图同尺寸的 JPG，sRGB，不带 GPS。
- `处理清单.csv`：每张修了几张脸、排除几张、Logo 的实际位置、失败原因。
- 工作目录：联系表、人脸编号图、小样、总览图、前后对比图，不随成片分发。

## Skill Version

0.1.0

## Ethical Considerations

照片里是真人，全程本机处理，不上传；不改长相、不美白；不去别人的水印；人脸检测只找位置，不识别
身份；对外发布前由主办方确认肖像授权。

## LovStudio Evidence

### User Cases

见 [`cases/cases.json`](cases/cases.json)：一场线下课程的 32 张现场照片，和一次 6 场活动的混合测试。

### Dimension Map

全组一致、还是本人、换场地也能用、照片不外流四个维度，证据与评分状态见 `skill-card.yaml`。

### Pricing Basis

免费，见 [`pricing-card.yaml`](pricing-card.yaml)。

### Distribution

付费渠道：无。免费渠道 `github`、`lovstudio`：2026-12-07 已上线，详情页与隔离安装均已验证。
