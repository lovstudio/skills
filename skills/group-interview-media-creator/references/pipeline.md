# 流水线与门禁

一场多人实录从原片到发布交接的完整路径，步骤编号和 SKILL.md 相同。“对”的标准见 [style-grammar.md](style-grammar.md)，字段见 [project-schema.md](project-schema.md)。

命令都在项目根目录运行，也就是 `project.json` 所在目录。配置可以从子目录向上找到，但命令里的相对路径按当前目录解析，所以不在项目根时用绝对路径。也可以加 `--project PATH`，或把 `GROUP_FILM_PROJECT` 设成 `project.json` 文件的路径。

```bash
export SKILL_DIR="$HOME/.agents/skills/lov-group-interview-media-creator"
export MEDIA_CREATOR_DIR="$HOME/.agents/skills/lov-video-studio"
export INTERVIEW_MEDIA_CREATOR_DIR="$HOME/.agents/skills/lov-interview-media-creator"
export PY="$HOME/.venvs/<你的虚拟环境>/bin/python"
export PYTHONDONTWRITEBYTECODE=1
```

下面的 `<版本>` 是 EDL 和 `project.json` 的 `version`，比如 `v0.1`；`main` 是主片时间线；`guest_a` 这类是单人片的键（小写 ASCII，它会变成代码标识符）。

## 总表

| 步骤 | 产物 | 命令 | 门禁 |
| --- | --- | --- | --- |
| 2 建工程，约束先行 | `project.json`、`work/`、`constraints.md`、`roster.json`、`banned_terms` | `setup_project.py`，`lov-wdb-cli` 只读查询 | 每条要求有原话和来源 |
| 3 素材入口 | `work/cache/audio`、`work/qc/source-probe.json`、`photos-hq`、照片表、`photo-privacy.json` | `prepare_sources.py`、`prepare_photos.py` | 不支持的素材停下；受保护者已指认 |
| 4 转写普查 | `asr/*.json`、`asr/text/`、`survey/`、`privacy.json`、`catalog.md` | 打印的转写命令、`prep_transcripts.py`、`frames.py`、`build_catalog.py` | 候选全部进 `zones` 或 `reviewed` |
| 5 结构 | `casting/`、`edl-main.json` | 手写 | 每人入片与否有结论 |
| 6 构建 | `win/`、时间线、字幕、人声清单、`windows-<tag>.lock.json` | `build_cut.py`、`check_timeline.py --before-mix`、`cue_timing.py` | 隐私门禁和屏幕文字全过；切点字幕核过 |
| 7 配乐复查 | `work/music/`、`work/audio/mix-<tag>/final-mix.wav` | `gen_bgm.py`、`bgm_check.py`、`band_report.py`、`beat_grid.py`、`prep_sfx.py`、`main_music.py`、`check_timeline.py`、`card_gate.py`、`sfx_audibility.py`、`qc_dialogue.py` | `validate_cues` 0 ERROR，`smr_check` 全过，禁用词 0，字卡时机过 |
| 8 审阅版 | `work/renders/draft-*`、封面选项 | `render_film.py --mode review`、`make_sign_covers.py`、`copy_check.py` | **渲完就发** |
| 9 看片循环 | 新一版 | 回到 6–8 | 改动列出受影响的全部视频 |
| 10 单人片 | `clips/*.edl.json`、`clip-*`、封面 | `build_clips.py` 和第 6–8 步同样的检查、`make_covers.py` | 每条都过，不只主片 |
| 11 终版 | `final-*`、`probe-*.json`、`glitch-*`、`privacy-*`、`text-*` | `render_film.py --mode final`、`audio_qc.py`；局部重渲 `--mode patch`、`splice_patch.py`、`--mode rescan` | **作者确认手机版之后才做**；联系表和条带表全看 |
| 12 打包交接 | `deliverables/`、文件清单、报告 | `report_tables.py`、`package_deliverables.py`、`lov-media-publisher` | 状态字段分片记 |

## 2 建工程，约束先行

```bash
"$PY" "$SKILL_DIR/scripts/setup_project.py" --dir . --logo LOGO.svg --font-sans SANS.ttf --font-serif SERIF.ttf
```

- 重复运行不覆盖改过的文件。`--force` 先把旧文件移到 `work/cache/setup-backup/`。它不生成空的 `privacy.json`：空文件会让所有门禁通过，缺文件时构建报错更安全。
- `--node-modules PATH` 链接现成的依赖可以省约 500 MB，但 Remotion 的 webpack 缓存会写进那个目录。
- 接着改 `project.json` 的 `sources`、`brand`、`clips`、`asr.nouns`、`privacy.banned_terms`，写 `work/project/constraints.md` 和 `work/project/roster.json`。模板里的“示例”字样不能留：`prepare_sources.py` 见到占位专名会停下（`--allow-placeholders` 例外），终版和打包见到占位的 `brand.series`、`brand.file_prefix` 也会停。片名卡、片尾卡里的文字它们不查，要自己看。

接手别的 Skill 已交过的一版时也从这里开始，见 SKILL.md 最后一节：第 3、4 步不能省，旧选段按源秒写进第 5 步的 EDL。

## 3 素材入口

```bash
"$PY" "$SKILL_DIR/scripts/prepare_sources.py"
"$PY" "$SKILL_DIR/scripts/prepare_photos.py"
```

- `prepare_sources.py` 不是竖拍（旋转 ±90°）或编码尺寸不是 1920×1080 就停，处置见 SKILL.md Step 3。其他差异（SDR、PQ）只提示。
- 全程数字静音的素材标 `broll_only`，不进转写命令。这类素材的 Whisper 转写全是编出来的。
- 它最后打印两个模型的转写命令，已经解析成本地模型路径，照它跑。
- `prepare_photos.py` 把照片转正、去掉方向标记，否则门禁按 PIL 的尺寸算，渲染器却按 EXIF 显示，两边看的不是同一个裁切。照片表带格子，框的坐标可以从表上读。
- 隐私配置模板：`assets/templates/privacy.example.json`、`photo-privacy.example.json`。配置细节见 [privacy-gates.md](privacy-gates.md)。

## 4 转写普查

跑 `prepare_sources.py` 打印的命令，然后：

```bash
"$PY" "$SKILL_DIR/scripts/prep_transcripts.py"
"$PY" "$SKILL_DIR/scripts/frames.py" sheets
```

- `prep_transcripts.py` 出带时间码的简体文本，长素材按 10 分钟分块，并列出禁用词候选（`asr/banned-candidates.<tag>.json`）。
- 普查结果写 `work/project/survey/`，格式见 `build_catalog.py --help`。

把候选和普查里的隐私条目写进 `privacy.json` 后：

```bash
"$PY" "$SKILL_DIR/scripts/build_catalog.py"
```

有候选既没被 `zones` 覆盖也不在 `reviewed` 里时它会停，并列出来。`catalog.md` 里 BLOCKED 的句子与禁用区间相交，不要选。

## 5 结构

写 `work/project/casting/<人>.json`、更新 `roster.json`、写 `edl-main.json`（模板 `edl.example.json`）。

## 6 构建，核切点字幕

```bash
"$PY" "$SKILL_DIR/scripts/build_cut.py" work/project/edl-main.json --name main --strict-asr
"$PY" "$SKILL_DIR/scripts/check_timeline.py" main --before-mix
"$PY" "$SKILL_DIR/scripts/cue_timing.py" main
```

- `--strict-asr` 让短窗转写失败、没听到字或大部分对不上时直接退出，不改任何产物。不加时只打印并计数，字幕退回整段转写。
- 缺的窗口 `build_cut.py` 自己补渲。想提前批量渲：写 `work/project/proxy-windows.json`（模板 `proxy-windows.example.json`）再跑 `render_windows.py`。窗口缓存键与版本无关，多条时间线共用。
- 选定的窗写进 `windows-<tag>.lock.json`：缓存多一个文件不会改变已有结果。要重选就删锁。
- 门禁失败时不写时间线和锁，不启动渲染。
- `--before-mix`：混音还没做时用，预览音频缺失只警告。
- `cue_timing.py` 默认只报告，`--strict` 才让退出码反映结果：标记多半要人听，紧跟笑声的“滞后”常是误报。

核切点字幕的工具：

```bash
"$PY" "$SKILL_DIR/scripts/asr_window.py" CLIP_A 12.40 17.10 --model v3
"$PY" "$SKILL_DIR/scripts/asr_window.py" CLIP_A 12.40 17.10 --model turbo
"$PY" "$SKILL_DIR/scripts/band_report.py" cut CLIP_A 12.40
"$PY" "$SKILL_DIR/scripts/frames.py" at CLIP_A 12.4 12.5 12.6
```

判别方法见 [cuts-and-subtitles.md](cuts-and-subtitles.md)。改 EDL 后重跑这一步。

## 7 配乐、字卡、复查

作者同意费用后（约 $0.08 一首，3 首约 $0.24；`--dry-run` 不报价，只确认模型和提示词长度）：

```bash
"$PY" "$INTERVIEW_MEDIA_CREATOR_DIR/scripts/gen_bgm.py" --name a --prompt "音乐简报" --out work/music/gen/a --ledger ledger/costs.jsonl
"$PY" "$INTERVIEW_MEDIA_CREATOR_DIR/scripts/bgm_check.py" candidates work/music/gen/a.mp3 --lib work/music/lib
"$PY" "$SKILL_DIR/scripts/band_report.py" share work/music/gen/*.mp3
"$PY" "$SKILL_DIR/scripts/beat_grid.py" work/music/gen/a.mp3
"$PY" "$SKILL_DIR/scripts/band_report.py" bars work/music/gen/a.mp3 --bpm <测得的 bpm> --phase <测得的 phase>
```

把 `bpm`、`phase` 和小节结构登记进 `project.json` 的 `music.tracks`（写法见 schema）。小节结构是推断，标注出来。

```bash
"$PY" "$SKILL_DIR/scripts/prep_sfx.py"
"$PY" "$SKILL_DIR/scripts/main_music.py" --dry-run
"$PY" "$SKILL_DIR/scripts/main_music.py"
"$PY" "$SKILL_DIR/scripts/check_timeline.py" main
"$PY" "$SKILL_DIR/scripts/card_gate.py" main
"$PY" "$SKILL_DIR/scripts/sfx_audibility.py" main
"$PY" "$SKILL_DIR/scripts/qc_dialogue.py" main
"$PY" "$SKILL_DIR/scripts/band_report.py" phone work/audio/mix-<版本>-main/final-mix.wav --film work/music/film-<版本>-main.json
"$PY" "$INTERVIEW_MEDIA_CREATOR_DIR/scripts/bgm_check.py" stem work/audio/mix-<版本>-main/stem-music.wav --lib work/music/lib
"$PY" "$MEDIA_CREATOR_DIR/scripts/intelligibility.py" --mix work/audio/mix-<版本>-main/final-mix.wav --srt work/project/subs-<版本>-main.srt --floor work/audio/mix-<版本>-main/stem-voice.wav --model <本地 large-v3 目录> --output work/qc/intelligibility-main.json
```

- 主片配乐写在 `work/project/music-plan.main.json`（模板 `music-plan.main.example.json`）。计划里的未知字段直接报错，因为拼错的 `ending` 会静默变成没有收尾和弦的音乐床。
- `main_music.py` 跑 `validate_cues` 和 `smr_check`。WARNING 不拦，但要有书面理由或修正。观测的两类：文字卡短于阅读时间、在响段以 0.6 秒淡入进入。
- `card_gate.py` 要 EDL 的卡片有 `trigger`。没写 trigger 的字卡打印 WARN 并跳过，片名卡、片尾卡打印 SKIP。人名条的 `tag.hold` 要写，默认 3.2 秒超过门禁的 3.0 秒。
- `qc_dialogue.py` 有禁用词命中时退出 1。mlx-whisper 对同一输入不是每次相同，所以它的字错率不能做字节比对。
- `intelligibility.py` 首个案例没跑；feature 句不看 SMR，只能靠它。要带 `--floor`，否则不判定。`--model` 用 `project_config.py` 打印的 `asr_models.v3`：传仓库名在走 SOCKS 代理的机器上会报错。

## 8 审阅版

```bash
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode review main
"$PY" "$SKILL_DIR/scripts/make_sign_covers.py"
"$PY" "$SKILL_DIR/scripts/copy_check.py" "封面上的字" "短标题" "描述第一句"
```

- 输出 540p：`work/renders/draft-<版本>-main-540p.mp4`。超过手机上限时它会说，`package_deliverables.py` 压两遍。
- 审阅版（AAC 160k）也量成片真峰，超过 −3 dBTP 就留在 `-unverified`，不进打包。`--dialogue-only` 的对白轨没有母带上限，不量。
- `--dialogue-only` 只用对白轨，文件名带 `-nomusic`，不进打包。只在作者明确要先看结构时用：第一版必须带配乐和音效（SKILL.md Hard gate 16）。
- 渲前查磁盘，低于 15 GiB 停下并列出占用（`render.min_free_gib`）。Remotion 的临时目录放在 `work/cache/render-tmp/<pid>`，用完就删；中止也删。一次只跑一个，第二个实例会被拒绝。
- 封面方案写在 `project.json` 的 `covers.sign`：照片方案过 `photo-privacy.json` 的框，视频帧方案写 `frame: {source, time}` 并过禁用区间和 `frames` 区域。`window` 的宽高比偏离 3:4 超过 2% 就停。不带参数渲全部方案。选定后写 `delivery.main_cover`。
- 封面文字命中反转句或禁用词时脚本停下。lov-channels-cover 装了的话，顺带出整墙预览。

发片消息写什么见 SKILL.md Step 8。

## 9 看片循环

作者反馈后回到第 6–8 步。升版本时 `project.json` 的 `version`、EDL 的 `version` 和 `preview_audio` 一起改，并把 `windows-<旧 tag>.lock.json` 复制成新 tag，否则窗口可能重选，刀口跟着变。局部重渲不升版本。

问“这版可以出终版吗”时把字幕一起问掉：附上 `shasum -a 256 work/project/subs-<版本>-main.srt` 的结果，写明“可以”算字幕批准。作者确认后写进 `work/project/approvals.json` 的 `subtitles.main`（`status: approved` 和这个 SHA-256，字段见 project-schema 6.5），`package_deliverables.py` 据此在清单里写“已批准”。

## 10 单人片

```bash
"$PY" "$SKILL_DIR/scripts/build_clips.py" guest_a guest_b --strict-asr
"$PY" "$SKILL_DIR/scripts/check_timeline.py" guest_a guest_b
"$PY" "$SKILL_DIR/scripts/cue_timing.py" guest_a guest_b
"$PY" "$SKILL_DIR/scripts/card_gate.py" guest_a
"$PY" "$SKILL_DIR/scripts/qc_dialogue.py" guest_a
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode review guest_a guest_b
"$PY" "$SKILL_DIR/scripts/make_covers.py" guest_a guest_b
```

- `build_clips.py` 从 `clips/<KEY>.design.json` 生成 EDL，两遍构建对齐配乐小节，再做音乐床和混音，跑 `validate_cues`、`smr_check`。钩子长于配乐前奏时报错，提示缩短钩子或换前奏。
- `--plan-only` 只写 EDL 和配乐方案，用来先看结构或做回归。
- `card_gate.py`、`qc_dialogue.py` 一次一条，每条都跑。
- 输出 `work/renders/clip-<版本>-<KEY>-540p.mp4`。

## 11 终版

作者确认手机版之后才做：

```bash
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode final main
"$PY" "$MEDIA_CREATOR_DIR/scripts/audio_qc.py" --input work/renders/final-<版本>-main-1080p.mp4 --output work/qc/audio-qc-main.json --pretty --peak-ceiling -3 --strict
```

- Remotion 静音渲画面（`--crf=20 --encoding-max-rate=9M --encoding-buffer-size=18M --color-space=bt709`），再由 ffmpeg 复制视频流、封装已核验的混音（AAC 256k），补 bt709 标记、片名和出品方。**画面只编码一次。** 这是实际发布、作者验收过的路径。
- AAC 优先用 AudioToolbox 的 `aac_at`，ffmpeg 里没有时退回自带的 `aac`。观测：同一份 −3.25 dBTP 的母带，`aac` 256k 编出 −0.86 dBTP（片尾 Logo 冲击音），`aac_at` 256k 是 −3.07。
- 然后它自己跑：成片真峰（ebur128，上限 −3 dBTP，打印峰值和所在秒数，超了成片留在 `-unverified`，`-video.mp4` 留着给 `--reuse-video`）；全片解码；`glitch_scan.py` 单帧坏帧扫描，三联图在 `work/qc/glitch-<stem>/`；`privacy_scan.py` 逐帧二维码和边缘颜色，5 fps 联系表和边缘条带表在 `work/qc/privacy-<时间线名>/`；`text_scan.py` 画面自带的字，在 `work/qc/text-<时间线名>/text.json`；全部通过后写 `work/qc/probe-<stem>.json`。
- 解码失败、没扫全、文字命中禁用词时，成片留在 `<stem>-unverified.mp4`，不占正式文件名，不进打包。边缘颜色命中不算失败，所以没有 `-unverified` 不等于干净。
- 能解码的二维码不拦终版，但会让打包停下：剪掉，或者看过后把值写进 `delivery.accept_qr`。
- **这些扫描只挑帧。** 联系表和条带表全看，三联图逐张看，可疑段看 1080p 原图。
- 边缘颜色要配 `privacy.edge_scan`：`sample_color.py SOURCE TIME --box x0 y0 x1 y1` 在参考帧上量色，打印可以直接粘贴的颜色项。不配时跳过并明说，报告写“边缘未扫”。
- `audio_qc.py` 的默认真峰上限是 −1，所以加 `--peak-ceiling -3 --strict`，不加 `--strict` 时超限也退出 0，还不打印。

观测：4 分钟多的主片 1080p 约 21 分钟，一个时间只跑一个。

没有用 lov-interview-media-creator 的 `finalize_platform.py`：它总会再编码一次，这里没有必要，局部重渲也会因此多一层。

局部重渲（时长和音频都不变才行，`render_film.py` 会查）：

```bash
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode patch main K1 K2
"$PY" "$SKILL_DIR/scripts/splice_patch.py" work/renders/final-<版本>-main-1080p.mp4 work/renders/patch-<版本>-main-K1-K2.mp4 K1 K2
"$PY" "$SKILL_DIR/scripts/render_film.py" --mode rescan main
```

K1、K2 必须是终版的关键帧（K1 可以是 0，K2 可以是总帧数），`render_film.py` 在渲染前就查，并列出附近的关键帧。拼接校验帧数、时间戳均匀、全片解码、区间外逐帧 MD5 与终版相同、区间内与补丁相同、音频字节相同，任何一项不过都不动原片。通过后新片占用正式文件名，旧片改名 `-pre-splice-<n>`。`--mode rescan` 重跑全部扫描，没重扫打包会停。

## 12 打包交接

```bash
"$PY" "$SKILL_DIR/scripts/report_tables.py" main guest_a --roster
"$PY" "$SKILL_DIR/scripts/report_tables.py" --ear work/project/ear-check.json
"$PY" "$SKILL_DIR/scripts/package_deliverables.py"
```

- 报告模板 `assets/templates/report.template.md`，数字一律从当前产物取。耳听清单模板 `ear-check.template.md`：字幕原文对不上时报错，不留过期时间。
- 文件名 `<brand.file_prefix>-<主题>-<版本>`；缺的文件列进清单的 `missing`，不静默跳过。版本默认取 `project.json`，和时间线不一致时报错。
- 终版只打包通过扫描的那一个文件：`probe-<stem>.json` 记着成片、时间线和混音的哈希，成片被拼过没重扫、时间线或混音后来变了，它都会停。单人片的封面默认 `<KEY>.png`，换招牌样式时写 `clips.<KEY>.cover`。
- EDL 进交付前去掉 `rationale`、`note`、`why`、`reason`、`trigger` 这些给人看的字段，字幕和 EDL 全文再扫一遍禁用词，命中就停。
- 发布按 [publish-handoff.md](publish-handoff.md)。

## 回归

改 `build_cut.py`、`build_clips.py` 时，对一个已交付的项目回放：

```bash
"$PY" "$SKILL_DIR/scripts/regress_replay.py" --baseline /path/to/delivered --sandbox /path/to/sandbox main=work/project/edl-main.json guest_a=work/project/clips/guest_a.edl.json --negative-controls
```

- 它逐字节比对时间线、字幕、人声清单、对白 WAV、film、seams，不调模型，不渲染。`--negative-controls` 再做改动和门禁的阴性对照，证明比对器有反应。
- 沙盒逐文件软链到基线。脚本写文件都先写临时文件再替换，它结束时也会核对基线有没有被动过，有就退出非 0。自己搭沙盒时要记住 `ffmpeg -y`、`write_text` 会顺着软链写穿。
- 字节回归碰不到 `Film.tsx` 和 `render_segment.py`。改它们后用 `work/remotion/render-stills.mjs` 取静帧比 PSNR，再单独渲一个短窗比帧数和 PSNR。
- 回归数据含真实声音和面孔，存档在 Skill 仓库之外。
