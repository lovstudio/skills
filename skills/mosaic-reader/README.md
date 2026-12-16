# 马赛克读字 · Mosaic Reader

![Version](https://img.shields.io/badge/version-0.1.1-285a55)

一张打了马赛克的截图，究竟还能分辨几个字？马赛克读字会量出色块大小，在本机重排字形，逐字比对。几种读法难分高下时，输出保留空位。

## 免费安装

无需登录 Lovstudio.AI，安装和本地使用均免费。

```bash
npx lovstudio skills add mosaic-reader -g -y
```

需要 Python 3.9 以上、Pillow、NumPy、fontTools。可在独立虚拟环境运行 `python3 -m pip install -r requirements.txt`。macOS 系统字体模式还需要命令行编译工具。其他平台请指定本地字体文件。

## 直接问

- “识别这张图里的马赛克文字，只给有依据的字。”
- “检查截图有几处打码，标出还有笔画露出的地方。”
- “我有两种读法。先独立分析，再告诉我哪种更符合像素。”

## 自测与判读

从安装目录运行 `python3 -B scripts/selftest.py --font 字体文件`。脚本会生成临时对照数据，分别统计读对、读错和留空。用 `python3 -B scripts/mosaic.py scan 截图.png` 测量网格。具体参数见[测量指南](references/measurement.md)。

在同字体、字号 32 像素、四组共 16 个汉字的合成样本中，4 和 8 像素平均色块均读对 16 个字。16 像素色块只读对 1 个，其余留空。40 像素色块全部留空。原图字体未知、经过转发或压缩时，不能沿用上述成绩。

## 数据与发布

分析脚本在本机执行，不访问聊天数据库。请只使用有权分析的资料。可选缓存只存固定字表的字模。共享的 [user-profile/v1](references/user-profile.md) 可提供字体路径，不存截图或对话。自动检测只定位规则色块，读字还需要结合画面标定排版。输出用于复核，不作他人原话的证明。

## 质量检查

```bash
python3 scripts/validate_skill.py .
python3 -B scripts/selftest.py
```

校验器使用 PyYAML。部分系统没有默认测试字体，按上面的方式传入 --font。
