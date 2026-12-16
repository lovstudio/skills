# {{series}} {{issue}} 交付报告 {{version}}

写这份报告的规矩：

- 数字一律从当前产物取，不从上一版报告或记忆里抄。来源见最后一节“数字从哪里来”。
- 主片和单人片的状态分开记。主片 `publish_status=published` 不代表单人片也发了。
- “已验”只写实际跑过或看过的，写明怎么查的、结果是什么。没做的写进“未验”，不写成“应该没问题”。
- 哪些靠机器推断、哪些没重跑，要明说。全程没有人耳时写“验收全程没有人耳，靠转写、声谱和抽帧”。
- 删掉没有发生的小节时，保留标题并写“本轮没有”，读者才知道不是漏写。

## 结论

{{一句话：这一版现在是什么状态，还差谁做什么。}}

需要作者决定：

1. {{最重要的问题，带片中时间点}}
2. {{第二个}}

## 状态

状态字段的含义按 lov-video-studio 的 `references/delivery-contract.md`。

### 主片

```yaml
render_status: {{review-ready；终版文件存在、可解码、参数达标才写 passed}}
subtitle_status: {{awaiting-review；作者确认了下面列出的 SHA-256 才写 approved}}
delivery_status: {{blocked-on-subtitle-approval}}
audio_status: {{未验；门禁和回读都过了才写 passed}}
creative_status: {{pending；作者看过、封面也批准后才写 passed}}
cover_status: {{未做 / rendered；尺寸、270×360 可读、目视都过了，作者明确选定才写 approved}}
publish_status: {{not-requested}}
readback_evidence: []
```

### 单人片

单人片含更多个人信息，默认不发。要发时才出终版、过隐私扫描、换招牌封面。

| 单人片 | render_status | subtitle_status | delivery_status | audio_status | creative_status | cover_status | publish_status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| {{label}} | {{review-ready}} | {{awaiting-review}} | {{blocked-on-subtitle-approval}} | {{未验}} | {{pending}} | {{未做}} | {{not-requested}} |

## 这一版改了什么

| 改动 | 涉及的片 | 依据 |
| --- | --- | --- |
| {{改了什么}} | {{main、guest_a}} | {{作者原话或复核结论}} |

本轮改动的范围：{{剪辑 / 字幕 / 配乐 / 封面}}。

## 全员表

{{report_tables.py --roster 的输出，不手改}}

应本人要求不入片的人只有一行“应本人要求不入片”，不写名字、身份和原因。被删的内容写成门禁，不进这张表。

## 文件

路径相对本期目录。回复作者时给绝对路径，或用宿主的文件发送能力直接发。

| 文件 | 规格 | 大小 | SHA-256 前 16 位 |
| --- | --- | --- | --- |
| {{deliverables/videos/...mp4}} | {{宽×高，时长，码率}} | {{MB}} | {{来自文件清单}} |

完整清单：`deliverables/data/{{prefix}}-文件清单-{{version}}.json`。手机版上限 {{delivery.phone_mb}} MB，每个文件的实际大小以清单为准。

## 主片

### 结构

{{report_tables.py main 的输出，不手改}}

### 媒体

| 项目 | 目标 | 实测 | 来源 |
| --- | --- | --- | --- |
| 尺寸、帧率 | 1080×1920，30 fps | {{}} | `probe-<stem>.json` |
| 时长 | 与时间线相同 | {{}} | 同上 |
| 视频码率 | 视频号建议 ≤ 10 Mbps | {{}} | 同上 |
| 色彩标记 | bt709 | {{}} | 同上 |
| 响度 | {{}} | {{}} LUFS | `audio_qc.py` |
| 真峰值 | {{}} | {{}} dBTP | `audio_qc.py`，母带和编码后都记 |

### 配乐

- 曲目、来源、人声判定：{{}}
- cue 表：{{每条的曲目、区间和理由}}。留白：{{}}
- 混音意图区间：{{}}。各意图下 SMR 最低的句子：{{}}
- 可懂度（`intelligibility.py`，feature 句只能靠它）：{{差值，或“没跑”}}。音乐轨断档（`bgm_check.py stem`）：{{}}
- 手机外放（`band_report.py phone`）：{{片名卡、字卡、照片段的响度}}

### 封面

| 槽位 | 文件 | 尺寸 | SHA-256 前 16 位 | 目视结论 |
| --- | --- | --- | --- | --- |
| 3:4 | {{}} | 1080×1440 | {{}} | {{270×360 下读得清吗；有没有压脸}} |

封面用了某位嘉宾的，提醒作者告诉对方。

## 单人片

每条一个小节。结构表用 `report_tables.py <key>` 生成。

### {{label}}

{{report_tables.py 的输出}}

- 媒体：{{尺寸、时长、响度、真峰值，来源同主片}}
- 封面：{{文件、目视结论}}

## 隐私

| 项目 | 主片 | 单人片 |
| --- | --- | --- |
| 构建门禁（时间区间、插入镜头、定格、封面帧、片尾帧、照片框） | {{通过；没过时列出 id}} | {{}} |
| 对白禁用词 | {{`qc_dialogue.py` 的命中数}} | {{}} |
| 逐帧二维码（检测器和范围） | {{扫了多少帧，命中多少，每个命中的结论}} | {{}} |
| 边缘颜色扫描 | {{`privacy_scan.py` 的命中数和结论；没配 `edge_scan` 就写“边缘未扫”}} | {{}} |
| 屏幕文字禁用词（字幕、人名条、字卡、封面） | {{构建门禁；通过或命中}} | {{}} |
| 画面自带的字（胸牌、挂绳、屏幕） | {{`text_scan.py` 的段数；读过没有，谁读的}} | {{}} |
| 联系表（不低于 5 fps） | {{看了多少页，谁看的}} | {{}} |
| 边缘条带表 | {{看了多少页，谁看的}} | {{}} |

门禁通过只说明没有碰到配置里写明的东西，没写进配置的只有人眼能发现。二维码扫描以 1080p 终版为准，540p 上的结果不算数。

## 已验

| 查了什么 | 怎么查的 | 结果 |
| --- | --- | --- |
| {{切点}} | {{短窗转写和声谱，共几个}} | {{}} |
| {{字幕时机}} | {{`cue_timing.py`}} | {{提前、滞后各几条}} |
| {{解码}} | {{ffmpeg -xerror 全片解码}} | {{}} |

## 未验

| 没查什么 | 为什么 | 风险在哪 |
| --- | --- | --- |
| {{耳听}} | {{没有人耳}} | {{转写判断不了的字，见耳听清单}} |
| 节奏、标签、传播、文案味道 | 交给作者看片，AI 复核不判 | {{作者说了什么；没说就写没说}} |
| {{本轮新增部分的独立复核}} | {{没有再跑一遍}} | {{}} |

## 已知瑕疵

| 片、时间点 | 瑕疵 | 为什么留着 | 怎么修 |
| --- | --- | --- | --- |
| {{main 12.3}} | {{}} | {{}} | {{}} |

片中数字和口播不一致的，逐处列出时间点、口播原话、画面写法和画面口径来源，两边都不擅自改，由作者决定。

## AI 生成内容与费用

| 内容 | 模型或工具 | 用在哪 | 费用 |
| --- | --- | --- | --- |
| {{配乐 3 首候选，用了 1 首}} | {{}} | {{main、guest_a}} | {{账本 ledger/ 里的金额}} |

平台上怎么标由作者定。音效和配乐的授权写在项目的 `CREDITS.md`。

## 耳听清单

{{report_tables.py --ear 的输出，写法见 assets/templates/ear-check.template.md}}

作者答复情况：{{都没有核对过 / 第几项已确认，原话}}。

## 嘉宾确认

| 嘉宾 | 要确认的内容 | 问了没有 | 答复 |
| --- | --- | --- | --- |
| {{label}} | {{不露出的范围；单人片里的个人信息；封面}} | {{}} | {{}} |

## 字幕批准

| 片 | 字幕文件 | SHA-256 | 批准人和时间 |
| --- | --- | --- | --- |
| 主片 | {{}} | {{}} | {{未批准}} |

字幕交付方式：{{embedded / platform-cc / burned-in / none}}。平台容器支持证据和验证日期：{{}}。

## 发布

没有启动发布时写 `publish_status: not-requested`，下面留空。发布动作和回读归 lov-media-publisher。

| 片 | 平台 | 对象 ID | 回读时间 | 原始状态字段 |
| --- | --- | --- | --- | --- |
| 主片 | {{}} | {{}} | {{}} | {{}} |

代勾的条款：{{哪一项，谁授权的}}。

## 数字从哪里来

| 数字 | 产物 | 命令 |
| --- | --- | --- |
| 结构、起点、时长 | `src/timelines/<name>.json`、EDL | `report_tables.py <name>` |
| 全员、入片、主片里的位置 | `roster.json`、主片时间线 | `report_tables.py --roster` |
| 耳听时间 | `subs-<tag>.srt` | `report_tables.py --ear`，字幕变了就报错 |
| 文件大小、SHA-256 | 文件清单 | `package_deliverables.py <version>` |
| 尺寸、码率、色彩 | `probe-<stem>.json` | `render_film.py --mode final` |
| 单帧坏帧 | `glitch-<stem>.json` 与三联图 | `render_film.py --mode final` |
| 响度、真峰值 | 成片文件 | lov-video-studio 的 `audio_qc.py`、`media_probe.py` |
| SMR、cue | `smr.json`、`cue-check.json` | `build_clips.py`、`main_music.py` |
| 切点 | `seams-<tag>.json` | `build_cut.py` |
| 字幕时机 | 成片对白轨 | `cue_timing.py <name>` |
| 字错率、禁用词 | `dialogue-<tag>.json` | `qc_dialogue.py` |
| 隐私扫描 | `scan.json`、联系表 | `privacy_scan.py` |
| 画面自带的字 | `text.json` | `text_scan.py` |
| 可懂度、音乐轨断档、手机外放 | 报告 JSON 和标准输出 | `intelligibility.py`、`bgm_check.py stem`、`band_report.py phone` |
