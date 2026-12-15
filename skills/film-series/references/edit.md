# 本地剪辑与回读

## 首次使用

需要 Python 3.9+、Pillow、ffmpeg、ffprobe。检查 `ffmpeg -filters` 包含 subtitles，`ffmpeg -encoders` 包含 libx264。准备可显示台词的字体文件和相应字体族名。先用新目录做一次无网络练习。

```bash
python3 "$SKILL_DIR/scripts/example.py" ./demo --font "$FONT" --family "$FAMILY"
python3 "$SKILL_DIR/scripts/series.py" verify ./demo/ep-001/cut01
```

练习取自随包 25 秒虚构动画 `assets/echo.mp4`。只有原创音乐和拟音，字幕承载对白。第 0 帧是封面，末尾是本示例的宣传落版。示例不调用 TTS，不能拿其中的落版或素材替新集补镜头。

## 制作自己的集数

```bash
python3 "$SKILL_DIR/scripts/series.py" new ./films "夜班渡轮"
EP=./films/ep-001
```

用命令打印的目录作 EP。`series.json` 记录系列默认值，`previous.json` 是开集时的快照。`episode.json` 的 format 在开集时从系列复制。新系列可同时改首集与系列的默认值，后续单集的差异在 exceptions 同名键中注明理由。不要回改旧集。默认 24 fps、2400 × 1000、含人声，宽度可选不小于 480 的 24 倍数，固定 12∶5。手机字幕版保留横幅，宽度上限 1440。竖屏需另行构图。

把片段、JPEG 封面和预混后的 WAV 放在本集 media 目录。不得用不可信播放列表、远端 URL 或软链接跳出本集。建议先对长素材做无损分段，处理可变帧率、旋转、非方形像素、变速、调色、淡化和转场。本地剪辑器对输入做居中裁切与硬切，忽略原片音轨。对含关键文字或人物的画面预先构图。下面给出一个 72 帧的结构例，仅用于解释字段。

```json
{
  "subject": "渡轮",
  "format": {"width": 2400, "intro": "original", "voice": true, "language": "zh", "fps": 24},
  "story": {"title":"解缆","observer":"值班员","action":"解缆","signature":"绳圈落在漆痕上","sound":"绳索摩擦","ending":"漆痕被海水淹没"},
  "cover": "media/cover.jpg",
  "shots": [
    {"file":"media/boat.mov","role":"intro","offset":12,"frames":23,"label":"缆桩"},
    {"file":"media/boat.mov","role":"action","offset":80,"frames":48,"label":"收绳"}
  ],
  "stems": [
    {"file":"media/speech.wav","role":"voice","label":"值班员"},
    {"file":"media/water.wav","role":"bed","label":"海面"}
  ],
  "cues": [[25,59,"走了。"]],
  "credits": {
    "media/cover.jpg":{"source":"原创题字","use":"original","basis":"自行设计"},
    "media/boat.mov":{"source":"码头拍摄","use":"review","basis":"仅限内部审片"},
    "media/speech.wav":{"source":"演员录音","use":"review","basis":"仅限内部审片"},
    "media/water.wav":{"source":"现场收音","use":"original","basis":"自行录制"}
  },
  "audition":"台词后能听到绳子落地。",
  "exceptions":{}
}
```

- 帧从 0 计，左闭右开。第 0 帧由脚本单独添加，第一镜从第 1 帧开始。总帧数等于 1 加各镜帧数之和。两分钟是 2880 帧。offset 指输入按 24 fps 换算后的起始帧。第一镜角色用 intro，之后可用 place、detail、action、return 或 credit。视频用 MOV、MP4、MKV、M4V、WebM，静帧用 JPEG、PNG 或 WebP。
- 音频全部从第 0 帧起对齐，前后补静音，立体声 PCM16 WAV，48 kHz。每声道采样数为总帧数乘 2000。对白、音乐和环境按干声分开，音乐在说话处提前避让。混音先相加再限幅，不自动做响度匹配。bed 指所有非对白声。音轨只在确实需要无旁白时设 voice 为 false。
- 每句字幕是起帧、结束帧和单行纯文本。手机实看换行、缺字、停留长度，长句分拆。脚本检查时间，听感与口型仍需审看。PDF 每镜展示中点实帧、包含尾帧的帧号和台词摘要，完整对白见 SRT。
- credits 的 use 可为 original、licensed 或 review。写清出处、许可范围、署名和到期时间。至少一项为 review 时，整集仅可内部审片。没有 review 也不等于授权已核实。edit.json 和工程中含清单，禁止放入密钥、隐私或带签名 URL。

## 交付检查

```bash
python3 "$SKILL_DIR/scripts/series.py" check "$EP"
python3 "$SKILL_DIR/scripts/series.py" build "$EP" --font "$FONT" --family "$FAMILY" --out cut01
python3 "$SKILL_DIR/scripts/series.py" verify "$EP/cut01"
blender -b --factory-startup --python-exit-code 1 -P "$SKILL_DIR/scripts/project.py" -- "$EP/cut01"
```

`build` 拒绝重用输出目录。改版用 cut02。`verify` 从交付目录回读并解码两版画面和音轨，核对帧数、帧率、封面附件、可选字幕、混音长度及文件摘要。最后一条命令仅在需要时运行，使用 Blender 4.5。以 master.mp4 为相邻画源，按镜头切开，可重排，打包原始声音分轨，重开工程逐条核对。请将 edit.blend 与 master.mp4 一起移动。重新混音需重做限幅。相机和模型另存原始场景。

逐一播放字幕有无两版。查首帧是否为本集封面，检查发送动作与第一镜衔接，检查有无跳帧、黑场和前集残字。用耳机检查每个声部。缺素材、缺音源或片头受限时说明实际完成到哪一步。复检摘要无法证明台词自然、地理准确或已获发布权。
