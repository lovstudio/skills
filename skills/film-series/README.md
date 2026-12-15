# 系列微电影 · Film Series

![version](https://img.shields.io/badge/version-0.1.0-295962)

![夜海上的灯塔与归船](assets/after-dark.jpg)

**第一集拍一所大学，下一集只说“换成灯塔”。** 片头、画幅和字幕还认得出是同一个栏目。故事要重新找。

[看 25 秒动画《回音》](https://cdn.jsdelivr.net/gh/lovstudio/skills@94c0358f02eab7c9ddb941b5404f2c3691c48e81/skills/film-series/assets/echo-zh.mp4) · 听第 13 秒的海面。随包短片以字幕讲述虚构故事，配有原创音乐和汽笛声。

## 安装

```bash
npx lovstudio skills add film-series -g -y
```

在能读写文件和运行媒体工具的 Agent 中说出选题。第一次可以说“做一组校园微电影，先拍我发来的学校。从校门口起飞，跟一位学生走到排练厅”。接着说“再做一集，换成我家乡的修表铺，保留片头”。把两集放在同一个项目里，Agent 会对照已用的片名、细节和结尾。

## 每集交什么

- 可以播放的宽银幕母版、手机横屏字幕版和独立封面。有对白时保留一条音乐与效果声轨，便于重配。
- 从成片实帧排出的分镜 PDF、剪辑表和素材来源。用 Blender 4.5 可另存分镜头剪辑工程，保留声音分轨。
- 需要先把主体拍清楚。Agent 负责选材、写戏、制作镜头和试听，剪辑工具使用已备好的本地文件。真实拍摄、地图授权、三维建模和第三方配音服务需按项目准备。工具不会替你发布影片。

## 试剪一集

先装好 Python 3.9+、Pillow、带 libx264 与 libass 的 FFmpeg 6+ 和 ffprobe。进入安装目录，将 FONT 设为本机中文字体文件路径，FAMILY 设为对应的字体族名。演示不需要外部服务。

```bash
python3 scripts/example.py ./first-film --font "$FONT" --family "$FAMILY"
python3 scripts/series.py verify ./first-film/ep-001/cut01
```

[制作自己的下一集](references/edit.md) · [导演手记](references/directing.md) · [能力与边界](skill-card.md)

## 交付前

逐帧解码两份文件，核对封面、帧数、字幕和音轨。再看一次画面，听一次对白。片头是不是这一集，关键声音有没有被音乐盖住，片尾的动作换个地方还成不成立。自动检查只识别明确的错误，叙事、发音和使用权需要审片人判断。

使用 `user-profile/v1` 读取可选偏好。项目里的单集记录就地保存，只有明确要求以后沿用的偏好才写入共享 Profile。文案审校依赖 `lov-branding-consistency`。本包代码、文档和原创示例采用 [MIT](LICENSE) 许可，其他素材各自授权。
