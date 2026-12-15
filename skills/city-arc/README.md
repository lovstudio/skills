# 一弧一城 · A City in an Arc

![Version](https://img.shields.io/badge/version-0.1.0-22544F)

给出一座城市，跟着抵达广播剪一部横版短片。镜头可以从站棚切到油纸伞，再切到一碗面。景物换了，弧顶还落在同一个位置。广播歇一口气，就听见雨落在伞上。

## 安装

```bash
npx lovstudio skills add city-arc -g -y
```

## 试一试

> 做一条杭州的弧形城市短片。用抵达杭州的列车实录排镜，先试接远景、人物和手边的小物件。每镜题写中英文名字，末镜等动作收完。

> 已有弧形城市片和逐镜表。请检查弧线有没有跳、音效有没有晚、转场有没有闪过多余的一帧。只出审片报告。

可以先用[三镜示例](assets/three-shots.json)熟悉逐镜表，再按[制作方法](references/direction.md)替换为当地真实可用的素材。示例里的录音说明和坐标仅供演练。

## 交付和验收

宿主剪辑器负责输出影片。随片保留逐镜表、来源与署名清单、切口叠图和审片记录。看叠图时先找弧顶，再看两肩。正常播放时听动作、看题名与结尾。授权和题名准确性需要逐一核实。缺少实录或剪辑工具时，交付范围会标明为方案或样段。

一部已有横片的 23 镜逐镜表与导出文件做过对照。工具找到 22 处明显变化，与预期切点逐一相符。该片未提供逐切口五点测量，轮廓由叠图复看。跨城市复现仍待验证。

## 本地检查

在安装目录运行。逐镜表检查需要 Python 3.9 以上。实际解码另需 FFmpeg 与 ffprobe 6 以上、NumPy 和 Pillow。包校验另需 PyYAML。

```bash
python3 scripts/arc_check.py assets/three-shots.json
python3 scripts/arc_check.py plan.json --video film.mp4 --out review-01
python3 -m unittest discover -s tests -v
```

首条命令会提示示例许可待核并返回 1。第二条使用自己的逐镜表、文件和新目录。详见[字段与退出码](references/checks.md)。工具不下载素材，不上传影片，不代为发布。

## Profile 与许可

运行时按 [user-profile/v1](references/user-profile.md) 读取语言与偏好。只保存明确要求长期保留的设置。题名由 lov-branding-consistency 审校。代码和文档采用 [MIT](LICENSE) 许可，影片、录音和字体的使用范围由各自来源决定。
