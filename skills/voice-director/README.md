# 配音导演 · Voice Director

![Version](https://img.shields.io/badge/version-0.1.0-CC785C)

`lov-voice-director` · Voice Director

给一段旁白或一句提醒，用几种音色念同一段给你挑；按你挑的声音一次念完整段，切成一句一个文件，再查出念得太平、或者前后不像同一个人念的地方。

规矩来自同一位作者为合成旁白返工的记录：一版旁白单独听时批过，挨着真人原声就被嫌像机器念的；一版分四次合成，被听出不止一个音色。所以这里试听要带原声、响度对齐，选定以后整段一次合成，再用测量把平的、漂的挑出来。好不好听始终由人听了定。

## 安装

```bash
npx lovstudio skills add voice-director -g -y
```

从源码装到本地（在本仓库根目录执行）：

```bash
ln -s "$(pwd)" "${LOVSTUDIO_SKILLS_INSTALL_DIR:?请设置本地 Skills 目录}/lov-voice-director"
```

## 能做什么

| 你说 | 得到 |
| --- | --- |
| “这版配音听着像机器念的，换几个声音我听听。” | 试听包：片中同一段，前后接原声，每个音色各念一条、响度对齐；对比表列出时长、每秒字数、停顿、音高与音量起伏、估价，平的先拿掉 |
| “就用这个声音，把整段念出来。” | 整段一次合成的音频、一句一个的文件、每句的时长和停顿、回听核对、一致性报告和本次费用 |
| “旁白听着不像一个人念的。” | 指出哪几句的音高离全体超过 4 个半音，查是不是分了几次合成或换过指令，整段重新合成 |
| “提醒播报的声音不好听，换几个候选给我听听。” | 同一句提醒用几个云端音色念给你挑，选定的音色 ID 交给播报提醒的 Skill |

不做：写稿改稿、作者本人录音的剪辑混音、克隆真人的声音、语音转文字。

## 使用

```bash
# 1. 给合成写念法（字幕仍用原文）
python3 scripts/reading_form.py script.json --out script.tts.json

# 2. 三个音色念片中同一段，前后接原声；先 --dry-run 看字数和估价
python3 scripts/audition.py script.tts.json --only n04,n05,n06 \
  --voice 小天=zh_male_taocheng_uranus_bigtts --voice 儒雅逸辰=zh_male_ruyayichen_uranus_bigtts \
  --voice 东方浩然=zh_male_dongfanghaoran_uranus_bigtts \
  --instruction "像跟老朋友聊天那样讲给我听，别念稿，别用播音腔" \
  --before before.wav --after after.wav --out audition/ --ledger ledger.jsonl

# 3. 选定后整段一次合成，切句，检查
python3 scripts/synth_passage.py script.tts.json --voice zh_male_taocheng_uranus_bigtts \
  --instruction "同一条指令" --out voice/ --name full --ledger ledger.jsonl
python3 scripts/slice_lines.py voice/full.json --out voice/lines   # 回听要用装了 mlx-whisper 的 Python
python3 scripts/voice_check.py voice/lines/*.wav --same-voice --passage voice/full.wav \
  --takes voice/lines/takes.json
```

合成需要服务商密钥，只放环境变量：豆包语音合成 2.0 用 `VOICENGINE_API_KEY`。没有密钥时脚本停下并说明缺这一项。

## 用户 Profile（跨 session）

`skill.yaml` 声明 `user-profile/v1`。认过和退过的音色（带作者原话和原因）、默认服务商、单价、试听响度记在
`skills.lov-voice-director.records`，由 `scripts/profile_store.py` 写回；源码里不放任何人的偏好。详见
[`references/user-profile.md`](references/user-profile.md)。

## 和其他 Skill 的分工

片型 Skill 交来定稿的旁白稿，拿回整段音频和逐句文件；混音和响度归剪辑 Skill；播报提醒的 Skill 只拿走选定的
音色 ID。见 [`references/skill-composition.md`](references/skill-composition.md)。

## 可信度卡与用户案例

- `skill-card.yaml` / `skill-card.md`：用途、依赖、风险、输出与维度。
- `cases/cases.json`：真实的 Input → Prompt → Output 案例。
- `pricing-card.yaml`：价值锚点、交付边界和复评条件。

## 质量门

```bash
python3 scripts/validate_skill.py .
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```

测试全部离线：用合成的测试信号和伪造的服务响应，不发请求、不含真人录音。

## 依赖

- Python 3.9+，numpy
- 可选：scipy（BS.1770 响度）、ffmpeg（转换原声片段）、mlx-whisper（逐句回听，Apple 芯片）
- 合成：服务商密钥（环境变量）
- PyYAML：仅 `validate_skill.py`

## License

MIT
