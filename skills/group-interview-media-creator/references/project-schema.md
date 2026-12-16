# 配置与 EDL 字段

本文按脚本实际读取的字段写，用一场合成工程从空目录跑通过。“读取”一列是脚本名，省略 `.py`。模板在 `assets/templates/`，可以直接复制后改。

## 1. 约定

| 项 | 规定 |
| --- | --- |
| 配置文件 | 所有脚本只认一份 `project.json`。查找顺序：`--project`，`$GROUP_FILM_PROJECT`，从当前目录逐级向上最近的 `project.json` |
| 相对路径 | 相对 `project.json` 所在目录。路径里可以写 `~` 和 `$变量` |
| 素材和照片的名字 | 素材用 `sources` 的键，如 `CLIP_A`。照片用 `paths.photos` 下的文件名去掉 `.jpg`，如 `PHOTO_A` |
| 时间线名和 `clips` 的键 | 只能匹配 `^[a-z][a-z0-9_]*$`，因为会变成 `timelines/index.ts` 里的标识符。主片固定叫 `main` |
| `<tag>` | `<版本>-<时间线名>`，如 `v0.1-main`。主片和单人片的产物靠它互不覆盖 |
| 拼错的键 | `project.json` 和 EDL 不查未知键，拼错就等于没写，回到默认值。例外：`music-plan` 和 `trigger`（第 5 节、3.8），`privacy.edge_scan`（2.10），`privacy.json` 和 `photo-privacy.json` 的必填键和取值（第 6 节），`roster.json`（6.4） |
| 不进 Skill | 这些文件都属于项目，含人名和约束，不提交到 Skill |

时间单位：

| 字段 | 单位 |
| --- | --- |
| `source_start`、`source_end`、`subs` 的 `at` 和 `to`、`freeze`、`freeze_head`、`still`、`cutaways`、`trigger.src`、`tag.trigger_src`、`cover_frame.time` | 源素材秒 |
| 卡片的 `offset`、`duration`；`beats`、`prints`、`sfx` 里的时间 | 秒，相对锚点段开头或卡片开头 |
| `tag.offset`、`tag.hold` | 秒，相对本段开头 |
| `duration`（照片段） | 秒 |
| `xfade_in` | 帧 |
| `fade_in_ms`、`fade_out_ms` | 毫秒 |
| `zoom`、`focus`、`box`、`crop`、`window` | 比例或归一化坐标，原点在左上角 |

## 2. project.json

启动时就会校验、不过就停的只有这几条：`schema` 必须是 `lovstudio/group-interview-project/v1`；`version` 必填；`sources` 的每一项要有 `file`；`target.fps` 只能是 30；`target.sample_rate` 只能是 48000；`clips` 的键符合上面的规则。

模板 `project.example.json` 只写一开始就要定的段。`music`、`sfx`、`covers`、`privacy.edge_scan`、`delivery.main_cover` 走到对应步骤再加，见 2.16。这样做是因为节拍和小节必须实测，占位值会被当真。

### 2.1 顶层

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `schema` | 必填 | 全部 | 固定值 |
| `version` | 必填 | 全部 | 产物命名里的版本。主片 EDL 的 `version` 单独决定主片产物名，两者不同时 `check_timeline` 报错，`package_deliverables` 不打包。`card_gate`、`cue_timing`、`qc_dialogue`、`sfx_audibility` 的版本默认取时间线的 `version`，再回退到这里 |
| `language` | `zh` | `prepare_sources`、`asr_window`、`qc_dialogue`、`build_cut` | 转写语言，也写进 `film-<tag>.json` |
| `target.width`、`target.height` | 1080、1920 | `render_segment`、`build_cut`、`check_timeline`、`render_film` | 只支持和素材同形状的尺寸。`layout.ts` 和 `Film.tsx` 的版式按 1080×1920 写 |
| `target.fps` | 30 | 全部 | 只能是 30：HDR 读取、帧网格、拼接工具都依赖它 |
| `target.sample_rate` | 48000 | 全部 | 只能是 48000 |
| `voice_chain` | 内置链 | `build_cut` | ffmpeg 音频滤镜链，处理整条人声。默认值见 `project_config.py`。`<src>.voice.wav.chain` 记它的哈希，改了会重算 |

### 2.2 paths

| 键 | 默认 | 放什么 |
| --- | --- | --- |
| `sources` | `.` | 原始素材，只读。`prepare_photos` 默认也从这里找照片 |
| `cache` | `work/cache` | 渲染临时目录、`render.lock`、`setup_project` 的备份 |
| `windows` | `work/cache/win` | 中间片 |
| `photos` | `work/cache/photos-hq` | 规范化后的照片和片尾静帧 |
| `audio_cache` | `work/cache/audio` | `<src>.48k.wav`、`<src>.16k.wav`、`<src>.voice.wav` |
| `asr` | `work/cache/asr` | 长转写、窗口转写、文本块 |
| `faces` | `work/cache/faces` | 人脸轨迹缓存 |
| `frames` | `work/cache/frames` | 联系表、照片表 |
| `covers` | `work/cache/covers` | 封面 |
| `bin` | `work/cache/bin` | 首次使用时编译的 Swift 工具 |
| `audio` | `work/audio` | 对白轨、人声清单、混音 |
| `music` | `work/music` | 生成曲、音乐床、cues |
| `qc` | `work/qc` | 质检报告 |
| `project` | `work/project` | EDL、隐私配置、字幕、窗口锁 |
| `clips` | `work/project/clips` | 设计稿和单人片 EDL |
| `remotion` | `work/remotion` | Remotion 工程 |
| `renders` | `work/renders` | 成片 |
| `deliverables` | `deliverables` | 交付包 |
| `ledger` | `ledger` | 费用账本 |

写了表外的键也可以，`setup_project` 会建目录。脚本取一个不存在的键会直接报错。

### 2.3 sources.\<名字\>

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `file` | 必填 | 全部 | 相对 `paths.sources` |
| `order` | 排在最后，同序按名字 | `prepare_sources`、`prep_transcripts`、`build_catalog`、`frames` | 素材顺序 |
| `contact_step_s` | 10 | `frames sheets` | 联系表抽帧间隔，秒 |

这一版只接受编码尺寸 1920×1080、旋转 ±90° 的竖拍素材，`prepare_sources` 不符合就停，一个 WAV 都不抽，并逐条说明下一步：

| 素材 | 下一步 |
| --- | --- |
| 和目标同形状、尺寸不同的竖拍，比如 4K | `--allow-unsupported` 继续，`render_segment` 按形状缩放，这种尺寸还没有交付过 |
| 1080×1920 且没有旋转标记 | 请作者确认方向：正着放才能 `--allow-unsupported` 继续，否则画面是躺着的 |
| 横拍 | 这一版不支持。告诉作者，作者同意后走 `lov-video-studio` independent-clips，并说明它没有全员覆盖和逐人门禁 |
| 竖拍但形状不同 | `render_segment` 不接受，先裁成目标形状或者不用 |

只在 HLG、旋转 −90° 的素材上有过真实交付，其他情况会打印提示。

### 2.4 brand

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `series` | 无 | `setup_project`、`render_film`、`make_covers`、`make_sign_covers`、`package_deliverables` | 栏目名。渲染和封面缺了就停。还以模板的“示例”开头时，`render_film --mode final` 和 `package_deliverables` 也停 |
| `issue` | 空 | `setup_project`、`render_film`、`make_sign_covers` | 招牌封面的期号，主片文件标题 |
| `stamp` | 空 | `setup_project`、`build_cut`、`build_clips`、`make_sign_covers` | 日期戳文字，也是 EDL `stamp_text` 的默认值 |
| `file_prefix` | 无 | `package_deliverables` | 交付文件名开头，缺了就停，还以“示例”开头也停。写 `{topic}` 可以决定主题词的位置 |
| `artist` | `series` | `render_film`、`package_deliverables` | 成片文件的 artist |
| `date_label`、`place` 等 | 无 | `build_clips` | 只在 `cards.clip_title_lines` 的占位符里用。`brand` 下任何键都可以当占位符 |

### 2.5 theme

`setup_project` 把它和 `brand` 写进 `src/theme.json`。改完重跑 `setup_project`。

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `logo_white` | `brand/logo-white.svg` | `public/` 下的路径。`--logo` 的扩展名必须和它一致 |
| `font_sans` | `fonts/sans.ttf` | 字幕、字卡、封面大字。要能覆盖 100–900 字重的可变字体 |
| `font_serif` | `fonts/serif.ttf` | 片名、人名条、招牌。要能覆盖 200–900 字重的可变字体 |
| `palette.paper` | `#F6EFE2` | 人名条和招牌的底色 |
| `palette.ink` | `#1F1A14` | 人名条和招牌的字色 |
| `palette.ember` | `#FF8A2A` | 字卡和封面的强调色 |
| `palette.logo` | `#D97757` | 人名条和招牌的上边 |
| `palette.stamp` | `#F0612A` | 日期戳 |
| `palette.issue` | `#B8401E` | 招牌期号 |

### 2.6 cards

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `clip_title_lines` | `["{series}", "{name}", "{issue} · {date_label} · {place}"]` | `build_clips` | 单人片片头卡。`{name}` 是嘉宾名，其余占位符取自 `brand`，缺了就停 |
| `clip_title_offset_s` | 0.15 | `build_clips` | 片头卡相对锚点段的起点 |
| `clip_title_duration_s` | 2.6 | `build_clips` | 片头卡时长 |

### 2.7 asr

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `models` | `v3`、`turbo` 两个 mlx-community 仓库 | `prepare_sources`、`asr_window`、`qc_dialogue` | 别名到本地目录或 Hugging Face 仓库。别名是窗口转写缓存键的一部分，不要改名。仓库已在本地缓存时直接用缓存里的快照，不联网 |
| `long_tag` | `v3` | `build_cut` | 字幕回退时读哪份长转写：`<src>.<long_tag>.json` |
| `window_model` | `v3` | `build_cut` | 短窗转写用哪个别名 |
| `nouns` | 无 | `prepare_sources` | 专名，打印的转写命令会带上 `--nouns`，它们会进模型的提示词。还含模板的“示例”时不打印命令，退出 1，提示先填真实专名；`--allow-placeholders` 照样打印 |

机器上有 SOCKS 代理又没装 `socksio` 时，尚未缓存的仓库名下载不了，报 `ImportError: Using SOCKS proxy`。`HF_HUB_OFFLINE=1` 挡不住这个错误。办法是在 `models` 里写本地目录，或者先把模型下载到缓存。`transcribe.py --model large-v3` 这样的别名不经过这里，同样会撞上这个错误，所以转写用 `prepare_sources` 打印的命令，里面已经是解析好的路径。

### 2.8 render

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `beauty` | 0.75 | `build_cut`、`render_windows`、`render_segment` | 美颜强度，是中间片文件名的一部分。改了会用另一组窗 |
| `crf` | 14 | `render_segment` | 中间片 x264 CRF |
| `workers` | 3 | `build_cut`、`render_windows` | 并行渲窗数 |
| `concurrency` | 审阅版 4，其余 CPU 核数减 3 | `render_film` | Remotion 并发 |
| `min_free_gib` | 15 | `render_film` | 磁盘下限，低于它不渲染 |

### 2.9 runtime

环境变量优先，然后才是这里，最后是 `~/.agents/skills/` 下的默认位置（`channels_cover_dir` 还会找 `~/.claude/skills/`）。

| 字段 | 环境变量 | 读取 |
| --- | --- | --- |
| `media_creator_dir` | `MEDIA_CREATOR_DIR` | `Project.mc_script`、`setup_project` |
| `interview_creator_dir` | `INTERVIEW_MEDIA_CREATOR_DIR` | `Project.imc_script`、`setup_project` |
| `channels_cover_dir` | `CHANNELS_COVER_DIR` | `make_covers`、`make_sign_covers`。可选，缺了跳过整墙预览 |
| `logo_sting_dir` | `LOGO_STING_DIR` | `setup_project`。可选，缺了写一个空的 `LogoSting.tsx`，`sting` 卡不出画面 |

### 2.10 privacy

禁用区间和隐私框不在这里，固定放在 `<paths.project>/privacy.json` 和 `photo-privacy.json`，见第 6 节。

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `banned_terms.text` | 空 | `build_cut`、`prep_transcripts`、`qc_dialogue`、`main_music`、`text_scan`、`copy_check`、`make_covers`、`make_sign_covers`、`package_deliverables`、`privacy terms` | 正则，不分大小写，对原文匹配。`build_cut` 也查屏幕文字（字幕、人名条、字卡），命中就停 |
| `banned_terms.pinyin` | 空 | 同上 | 正则，对空格分隔的拼音匹配。转写常把专名写成同音字。同音的普通词也会命中，所以要选不常见的音，太宽的音会让模板和普通字幕都停 |
| `bleep.hz`、`bleep.db` | 1000、-6 | `build_cut` | 打码哔声的频率，和它比这一句人声电平（20 ms 帧 RMS 的 90 分位）低多少 dB |
| `edge_scan` | 不写就跳过边缘扫描，并说明 | `privacy_scan`、`render_film` | 四个键要么全写要么不写，多余的键、空的 `colors`、越界的值都报错停止。数值必须在本项目素材上测，不要沿用别的项目 |

`edge_scan` 的键，像素按 1080×1920 计：

| 键 | 说明 |
| --- | --- |
| `strip_px` | 左右各查多宽的竖条，大于 0，不超过 540 |
| `y_range` | 纵向范围 `[上, 下]`，整数，0–1920 |
| `colors` | 至少一项，`[{"rgb": [r, g, b], "tolerance": n}]`。一个像素在三个通道上都落在某个颜色的 `tolerance` 内就算命中 |
| `min_fraction` | 竖条里命中像素超过这个比例才算一帧命中，0 到 1，不含 1 |

`colors` 的每一项用 `sample_color` 量，它走成片同样的色彩链路，最后一行可以直接粘贴。

### 2.11 music

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `tracks` | 必填才能配乐 | `build_clips`、`main_music` | 见下表 |
| `default_track` | `tracks` 的第一项 | `build_clips` | 设计稿没写 `music` 时用哪首 |
| `end_ring_s` | 4.0 | `build_clips` | 收尾和弦想响多久 |
| `eq_phone` | 内置链 | `build_clips`、`main_music` | 手机外放中频补偿的 ffmpeg 滤镜链。单人片按 `tracks.<id>.eq` 决定加不加，主片按每一幕的 `eq` |
| `main_plan` | `<paths.project>/music-plan.main.json` | `main_music` | 主片配乐方案的位置 |

`tracks.<id>`：

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `file` | 必填 | 两者 | 相对 `project.json` |
| `bpm`、`phase` | 必填 | 两者 | `beat_grid.py` 实测，不用生成时的提示词 |
| `beats_per_bar` | 4 | 两者 | 每小节拍数 |
| `intro_end_bar` | 4 | `build_clips` | 律动从第几小节开始。钩子长于前奏时报错 |
| `groove` | 必填 | `build_clips` | 律动小节区间 `[[a, b], ...]`，循环使用 |
| `ending` | 必填 | `build_clips` | 收尾和弦的小节区间 |
| `ring_s` | `end_ring_s` | `build_clips` | 这首的和弦响多久。和弦后有杂音时写短一点 |
| `eq` | `true` | `build_clips` | 单人片的音乐床加不加 `eq_phone`，只能写 `true` 或 `false`。这首自带中频时写 `false`。主片不看这里，看 `music-plan` 每一幕的 `eq` |

`main_music` 的小节安排写在 `music-plan` 里，不读 `groove`、`ending`、`intro_end_bar`。下载或生成的文件用 `band_report.py bars` 推断前奏、律动、和弦分别在哪几小节，标注未听再登记，发片时请作者听一遍。

### 2.12 sfx

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `manifest` | `<paths.music>/sfx/manifest.json` | `prep_sfx`、`main_music`、`sfx_audibility` | 处理好的音效和清单放在这个文件旁边 |
| `items.<名字>.file` | 必填 | `prep_sfx` | 原始音效，相对 `project.json` |
| `items.<名字>.length_s` | 必填 | `prep_sfx` | 截到多长 |
| `items.<名字>.fade_s` | 0.05 | `prep_sfx` | 尾部淡出 |
| `items.<名字>.hit_at_peak` | `false` | `prep_sfx` | 落点不在开头时写 `true`，按峰值对齐 |
| `items.<名字>.rate` | 1.0 | `prep_sfx` | 大于 1 变快变高，可以当同一音效的第二个声部 |

### 2.13 clips

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `<KEY>.label` | `<KEY>` | `render_film`、`make_covers`、`package_deliverables` | 文件名和文件标题里的名字 |
| `<KEY>.cover` | `<KEY>.png` | `package_deliverables` | `paths.covers` 下交付的封面。单人片要发、换成招牌样式时写 `sign-<方案名>.png` |

`package_deliverables` 按这张表逐条打包，表里有而产物没有的会记成 missing。

### 2.14 delivery

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `phone_mb` | 28 | `render_film`、`package_deliverables` | 手机版体积上限，MB 按 10^6 字节算 |
| `review_scale` | 0.5 | `render_film`、`package_deliverables` | 审阅版缩放 |
| `review_crf` | 23 | `render_film` | 审阅版 CRF |
| `main_cover` | 无 | `package_deliverables` | `paths.covers` 下选定的主片封面文件名，如 `sign-A.png`。没写就在清单里记 missing |
| `accept_qr` | 空 | `package_deliverables` | 终版里能解码的二维码，人看过、确认可以留下的值。不在这里的值会让打包停下 |

### 2.15 covers.sign.\<方案名\>

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `photo` | 与 `frame` 二选一 | 照片名 |
| `frame` | 与 `photo` 二选一 | `{"source": 素材名, "time": 源秒}` |
| `window` | 必填 | 归一化裁切 `[x0, y0, x1, y1]`，按素材像素算必须是 3:4，否则报错并给出建议的 `y1` |
| `layout` | `top` | `top` 或 `side` |
| `context` | 无 | 招牌下一行事实 |
| `quote` | 无 | 现场原话，逐行。最后一行用强调色 |
| `quoteTop`、`quoteSize` | 860、150 | 原话的位置和字号 |
| `fade`、`fadeMax` | `[900, 1250]`、0.8 | 底部压暗的起止 y 和最深程度 |
| `sideX` | 56 | `side` 版式招牌的左边距 |
| `stamp` | `brand.stamp` | 日期戳 |

### 2.16 走到对应步骤再加的段

```json
{
  "privacy": {
    "banned_terms": {"text": ["示例禁用词"], "pinyin": ["\\bjin yong ci\\b"]},
    "edge_scan": {"strip_px": 50, "y_range": [100, 1800], "colors": [{"rgb": [40, 60, 120], "tolerance": 24}], "min_fraction": 0.05}
  },
  "music": {
    "default_track": "a",
    "tracks": {
      "a": {"file": "work/music/gen/a.mp3", "bpm": 90.0, "phase": 0.05, "intro_end_bar": 4, "groove": [[4, 20], [24, 32]], "ending": [32, 34]},
      "b": {"file": "work/music/gen/b.mp3", "bpm": 100.0, "phase": 0.12, "eq": false, "groove": [[0, 30]], "ending": [36, 38]}
    }
  },
  "sfx": {"items": {"pop": {"file": "sfx-src/pop.wav", "length_s": 0.22}}},
  "covers": {"sign": {
    "A": {"photo": "PHOTO_A", "window": [0.1, 0.1, 0.4, 0.7], "context": "一行事实"},
    "B": {"frame": {"source": "CLIP_A", "time": 41.0}, "window": [0.2, 0.1, 0.9, 0.625], "quote": ["现场原话"]}
  }},
  "delivery": {"main_cover": "sign-A.png"}
}
```

数值都是合成的示例。`bpm`、`phase` 来自 `beat_grid.py`，小节区间来自 `band_report.py bars` 的推断（作者听过后改准），`colors` 来自 `sample_color.py`。`music-plan.main.example.json` 用 `a`、`b` 两首，所以这里登记两首。只有一首时全片的幕都写同一个 `track`，`music.tracks` 只留这一首。

## 3. EDL

主片 EDL 放 `<paths.project>/edl-main.json`（`card_gate`、`report_tables`、`package_deliverables` 也认 `edl-<版本>-main.json`），模板 `edl.example.json`。单人片 EDL 是 `build_clips` 从设计稿生成的 `<paths.clips>/<KEY>.edl.json`，不要手改。

### 3.1 顶层

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `version` | 必填 | `build_cut` | 决定 `<tag>` |
| `segments` | 必填 | `build_cut` | 按成片顺序排列 |
| `cards` | 空 | `build_cut`、`card_gate` | 3.7 |
| `stamp_text` | `brand.stamp` | `build_cut` | 日期戳文字 |
| `preview_audio` | 无 | `build_cut`、`check_timeline` | `public/` 下的预览音频，写 `audio/preview-<tag>.m4a`。`main_music` 就写这个文件，版本改了要跟着改 |
| `throughline` | 空 | `build_cut` | 叙事主线，写进 `film-<tag>.json` 供配乐校验 |
| `schema`、`title` | 无 | 无 | 只给人看 |
| `note` | 无 | 无 | 只给人看，进交付时去掉 |

### 3.2 段落：公共字段

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `id` | 必填 | 全部 | 全片唯一。`-cut<数字>` 结尾的名字留给插入镜头 |
| `kind` | 必填 | 全部 | `video` 或 `photo` |
| `xfade_in` | 0 | `build_cut` | 和上一段叠化的帧数。上一段的画面多延长这么多帧，这段尾巴只用画面、不用声音，也要过隐私门禁 |
| `zoom` | `[1.0, 1.0]` | `build_cut`、`privacy` | 这一段从多少推到多少。视频段小于 1 不支持。隐私门禁按最小倍率算可见窗口 |
| `stamp` | `false` | `build_cut` | 这一段显示日期戳（有卡片时隐藏） |
| `role` | 无 | `report_tables` | 这一段的作用。没有字幕时报告表显示它 |
| `rationale` | 无 | 无 | 为什么这样剪，给人看。EDL 进交付时，任意层级的 `rationale`、`note`、`why`、`reason`、`verification`、`trigger` 都会被去掉，人名条的 `tag.note` 除外，因为片子要显示它 |

### 3.3 段落：video

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `source` | 必填 | 全部 | 素材名 |
| `source_start`、`source_end` | 必填 | 全部 | 源素材区间 |
| `audio` | `true` | `build_cut` | `false` 时只用画面：不吸附、不出对白、不进人声清单。字幕照常处理 |
| `no_snap` | `false` | `build_cut` | 不做切点吸附。人工核过的切点写它 |
| `fade_in_ms`、`fade_out_ms` | 8、8 | `build_cut` | 声音淡入淡出 |
| `gain_db` | 0 | `build_cut` | 整段直接抬或压，写进这一段的 wav 和对白轨。单句增益有上限（门槛 14 dB），离麦太远的句子先在这里抬 |
| `bleep` | 无 | `build_cut`、`privacy` | 音画打码：`[{"from", "to"}]`，源秒。这段对白里的这几处换成正弦哔声（`privacy.bleep`），其余不动。每处 0.08–3 s，落在本段的最终区间里，互不重叠，本段必须有声。哔声盖住的部分不算碰到 `scope: audio` 的禁用区间，`av` 区间照样报错。字幕里对应的词由人写成 `■■`，`banned_terms` 查漏 |
| `line_db` | 无 | `build_cut` | 带符号，相对响度对齐后的电平：`-9` 表示这句在混音里比对齐值低 9 dB。只改上报给混音的 `lufs`，不改 wav |
| `intent` | `clear` | `build_cut` 写进人声清单，`score_mix`、`smr_check` 读取 | `clear`、`blend`、`feature`，决定音乐让多少 |
| `focus` | `[0.5, 0.45]` | `build_cut`、`privacy` | 推近的原点 |
| `beauty` | `render.beauty` | `build_cut` | 这一段用另一档美颜的窗 |
| `subs` | 空 | `build_cut`、`report_tables` | 3.5 |
| `tag` | 无 | `build_cut`、`build_clips`、`card_gate`、`make_covers`、`report_tables` | 3.6 |
| `freeze` | 无 | `build_cut`、`privacy` | `{"at": 秒, "from": 秒}`：从 `from`（默认等于 `at`）起定格在 `at` 这一帧，声音继续 |
| `freeze_head` | 无 | `build_cut`、`privacy` | `{"at": 秒}`：从镜头开始到 `at` 都定格在这一帧，用来跳过开头的甩镜 |
| `still` | 无 | `build_cut`、`privacy` | `{"at": 秒}`：整段定格在同一素材的另一时刻，声音照常。不能确认是谁的声音时不用 |
| `cutaways` | 空 | `build_cut`、`privacy` | 3.4 |

同一段的 `freeze` 和 `freeze_head` 只写一个，后者会盖掉前者。

切点吸附：入点最多提前 150 ms、推后 50 ms，出点最多提前 50 ms、推后 150 ms，落到 300–3400 Hz 包络最安静的 10 ms。附近没有低于 −45 dB 的地方就不动。结果记进 `seams-<tag>.json`。

### 3.4 cutaways

声音继续走本段，这一段时间里画面切到别处。

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `at`、`to` | 必填 | 本段源时间，插入的起止，必须落在本段内。`at` 不晚于写下的入点时，插入从本段第一帧开始，不管吸附和窗口网格把入点挪到哪里；段中间的 `at` 照写的秒数算 |
| `from` | 必填 | 画面素材的起点，源秒 |
| `source` | 本段素材 | 画面素材 |
| `zoom` | `[1.0, 1.0]` | 同段落 |
| `focus` | `[0.5, 0.45]` | 推近原点，隐私门禁和渲染用同一个 |

### 3.5 subs

每一项是字符串，或 `{"text": ..., "at": 秒, "to": 秒}`，`at`、`to` 都可以只写一个。

对象形式还可以带采访短片的三个字段（style-grammar 第 0 节）：`"q": true` 这一行是别人的提问，画成提问卡；`"hl": "词"` 答句里唯一的重点词，必须是 `text` 的一段；`"en": "..."` 英文行，交付 SRT 每条两行。三者原样写进时间线，不参与对齐。

| 情况 | 结果 |
| --- | --- |
| 只写文字 | 按字对齐短窗转写的逐字时间。短窗失败时回退长转写，打印并计数 |
| 听到的和字幕不符 | 见下 |
| 写了 `at` | `at` 优先于转写，上一句让路 |
| 写了 `to` | `to` 优先于转写 |
| 停留不足 0.7 s | 拉长到 0.7 s，不超过段尾 |
| 和下一句的间隔小于 0.35 s | 上一句拉到下一句开始 |
| 落到时间线上不足 6 帧 | 丢弃并打印 |

只含标点的字幕行会被跳过。字幕只在本段的 `source_start` 到 `source_end` 内。`check_timeline` 对渲染时会折行的字幕（汉字超过 14 个或字符超过 16 个，空格不算）和以句末标点结束的字幕（省略号除外）给警告。

对齐在写任何产物之前做，这三种情况都计数并写进 `build_cut` 的摘要和 `build_clips` 的结果行：

| 摘要的键 | 情况 |
| --- | --- |
| `asr_failures` | 短窗转写失败 |
| `asr_empty` | 短窗什么都没听到 |
| `asr_mismatch` | 字幕的字只有不到 0.4 被听到。5–9 字的段落每行都写了 `at` 就放行，不足 5 字不判，每行都写了 `at` 和 `to` 的段落不读转写，也不判 |

`--strict-asr` 时任何一种都退出，这时产物一个都没动，也没有渲染窗口。

### 3.6 tag

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `name` | 必填 | `build_cut`、`check_timeline` | 人名条上的名字。来自确认过的全员表，要等于 `roster.json` 里这个人的 `name` 或 `formal`（6.4） |
| `note` | 无 | `build_cut` | 名字旁的小字，本人自己用的身份说法 |
| `offset` | 0.4 | `build_cut` | 出现时间 |
| `hold` | 3.2 | `build_cut` | 停留时长 |
| `extend` | `false` | `build_cut` | 默认截到段尾。`true` 时可以跨到后面的镜头 |
| `pos` | `left` | `build_cut` | `left` 或 `right` |
| `top` | 300 | `build_cut` | 距顶部的像素 |
| `style` | 无 | `build_clips`、`make_covers` | `voice` 只为读旧设计稿保留，本片型默认不用 |
| `trigger_src` | 无 | `card_gate` | 这一段里说出名字的源秒。没有就只查停留时长 |

人名条不能和卡片、插入镜头同时在屏，同一位置也不能叠两条，`check_timeline` 都会报错。人名条压在插入镜头上，就是一个人的名字压在另一个人脸上，所以 `hold` 要在切走之前收掉。

### 3.7 cards

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `kind` | 必填 | 全部 | `title`、`clip-title`、`end`、`beat`、`sting` |
| `spec`、`timing` | `sting` 必填 | `build_cut` | lov-logo-sting 的 `spec.json`、`timing.json`，相对 `project.json`。读进时间线；`duration` 不写时取 `timing.dur`；`timing.fps` 必须等于 30。声音写在 `sfx`（`sfx.items` 登记 `sting.wav`），配乐在卡的起点前收住 |
| `anchor` | 必填 | `build_cut` | 锚点段的 `id` |
| `offset` | 0 | `build_cut` | 相对锚点段开头 |
| `duration` | 必填 | `build_cut` | 时长 |
| `lines` | 无 | `build_cut`、`card_gate` | 文字行 |
| `pos` | 无 | `build_cut` | `end` 写 `low`；`clip-title` 写 `lower` |
| `prints` | 无 | `build_cut`、`privacy` | 片名卡的拼图，见下 |
| `beats` | 无 | `build_cut`、`card_gate` | 字卡的文字行，见下 |
| `dim` | 0.7 | `build_cut` | 字卡压暗程度。人脸要看得见时 0.6–0.7 |
| `sfx` | 无 | `build_cut`、`main_music`、`sfx_audibility` | `[{"name": sfx.items 的键, "at": 秒, "db": 峰值 dBFS}]` |
| `music_db` | 无 | `main_music` | 这张字卡压住时配乐抬多少，要在幕上写 `card_lifts` |
| `trigger` | 无 | `card_gate` | 3.8 |

| `kind` | `lines` 的含义 | 其他 |
| --- | --- | --- |
| `title` | 片名、一句语境、日期 | 可带 `prints` |
| `clip-title` | 栏目名、人名、日期 | `build_clips` 生成 |
| `end` | 第一行大字，其余小字，下面放 Logo | 只淡入，不淡出 |
| `beat` | 不用 | 必须有 `beats` |

`beats` 的每一行：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `parts` | 必填 | 这一行的词，见下 |
| `at` | 0 | 相对卡片开头 |
| `style` | `pop` | `pop` 弹入，`slam` 砸入带震屏 |
| `fade_at` | 无 | 这一刻起压暗，给下一行让位 |
| `fade_to` | 0.5 | 压暗到多少 |

`parts` 的每个词：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `text` | 必填 | 文字 |
| `size` | 必填 | 字号，px。一行不换行，`check_timeline` 估算宽度，超出画面报错 |
| `accent` | `false` | 用强调色 |
| `dx` | 0 | 左边距，px |
| `strike_at` | 无 | 这一刻起画划掉线，相对卡片开头 |

`prints` 的每张：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `file` | 必填 | 照片名 |
| `crop` | 必填 | 归一化裁切，过隐私门禁 |
| `at` | 必填 | 落下的时间，相对卡片开头 |
| `x`、`y`、`w` | 必填 | 中心位置和宽度，px。高度按裁切算 |
| `rot` | 0 | 旋转角度 |

### 3.8 trigger

只有 `card_gate` 读，不进时间线。未知字段会打印警告。

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `segment` | 必填 | 触发句所在段的 `id` |
| `src` | 必填 | 触发点源秒：这张卡解释的那句话说完的时刻，或笑声落下的时刻 |
| `extra_hold` | 无 | 额外停留，秒 |
| `over_speech` | 无 | `true` 表示这张卡有意压在说话上，要写 `reason` |
| `reason` | 无 | 为什么 |

没有 `trigger` 的字卡无法判断时机，会警告并跳过。`title`、`end`、`clip-title` 是固定格式，不按台词判断。

### 3.9 段落：photo

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `file` | 必填 | `build_cut`、`privacy` | 照片名 |
| `duration` | 必填 | `build_cut` | 时长，秒 |
| `fit` | `cover` | `build_cut`、`privacy` | `cover` 铺满裁切；`blur-fit` 完整显示，背后垫模糊 |
| `focus` | `[0.5, 0.5]` | `build_cut`、`privacy` | 可见窗口的中心。照片的 `zoom` 绕画面中心，只会缩小窗口 |

### 3.10 location、callouts、inserts

采访短片的屏幕层（style-grammar 第 0 节）。每一项都像卡片一样挂在一个段落上：`anchor` 段落 `id`，`offset`、`duration` 是相对锚点段开头的秒数。文字都过屏幕文字门禁。

`location`（一个对象）：`text` 例如「城市 · 场地」，画在右上日期戳下面。

`callouts`（列表），`kind` 四选一：

| `kind` | 字段 | 说明 |
| --- | --- | --- |
| `equation` | `steps: [{"at": 秒, "text", "op", "hl"?}]`、`top`? | 顶部一排算式条，`op` 写 `+`、`→`、`=`；`=` 那步或写了 `hl` 的最后一步高亮。和人名条同时在屏时 `check_timeline` 警告 |
| `stamp` | `text` | 胸口位置的印章，四五个字以内 |
| `number` | `value`、`unit`、`label` | 放大的数字，按原话写 |
| `arrow` | `from`、`to`、`label`、`size`? | 两段之间的箭头 |

`inserts`（列表），字幕在上层。`ref` 是画中画，其余三种整屏盖在画面上。整屏插入件和人名条同时在屏 `check_timeline` 报错；`ref` 可以和人名条、地点条、算式条同时在屏，和印章、数字、箭头或别的插入件同时在屏报错，同时在屏的字幕折成两行或是提问卡时警告：

| `kind` | 字段 | 说明 |
| --- | --- | --- |
| `ref` | `file`、`ref: {"name", "sub"?, "desc", "credit", "ar"}`、`side`?、`focus`? | 画中画概念参考卡，卡底在 y=1400，默认靠右（`side: "left"` 靠左），挑人脸不在的一边。`ar` 是卡里图片的宽高比，和原图不同时按 `focus` 裁。来源、作者、许可证写进 `work/facts.md` |
| `broll` | `file`、`from`? | 1080×1920 的产品视频，从 `from` 秒起播 |
| `album` | `album: [{"file", "ar", "focus"?}]` | 嘉宾本人的生活照，一张张落下 |
| `photo` | `file`、`flash`?、`focus`? | 一张白边照片卡，`flash` 加快门闪白 |

讲解图形和插入件都可以带 `sfx`：`[{"name", "at": 相对这一项开头的秒数, "db": 峰值 dBFS}]`，和卡片的音效一起进 `main_music` 的音效轨，`sfx_audibility` 一起量。

`file` 相对 `project.json`，构建时克隆进 `public/inserts/`。照片里有受保护的人时不要走插入件：插入件的图不过照片隐私框，用 `photo` 段落。

## 4. 单人片设计稿

存为 `<paths.clips>/<KEY>.design.json`，模板 `design.example.json`，由 `build_clips` 和 `make_covers` 读取。

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `title` | 必填 | `build_clips` | 写进 EDL |
| `segments` | 必填 | `build_clips`、`make_covers` | 字段同 3.2–3.6。`kind` 固定为 `video`，`intent` 默认 `clear`，`audio` 默认 `true` |
| `title_card_anchor` | 必填 | `build_clips` | 片头卡落在哪一段。律动第一拍也落在这一刀 |
| `end_card_lines` | 必填 | `build_clips` | 片尾卡文字 |
| `cover_frame` | `make_covers` 必填；`build_clips` 要它、`end_photo`、`end_frame` 三者有一 | `build_clips`、`make_covers` | `{"source", "time", "why"}`：封面帧，没有 `end_frame` 时也是片尾底图 |
| `end_photo` | 优先于片尾帧 | `build_clips` | `{"file", "focus", "why"}`：片尾用照片，默认叠化 12 帧 |
| `end_frame` | 优先于 `cover_frame` | `build_clips` | `{"source", "time"}`：片尾另用一帧。过隐私门禁，默认硬切 |
| `end_xfade` | 见上 | `build_clips` | 进片尾底图的叠化帧数 |
| `cover_hook` | `make_covers` 必填 | `make_covers` | 封面大字，换行分两行，只取前两行。只用嘉宾说过的话。第二行不超过 5 个字时用强调色 |
| `cover_shade` | 0.15 | `make_covers` | 封面压暗 |
| `music` | `music.default_track` | `build_clips` | 用哪首 |
| `music_duck` | 空 | `build_clips` | `[{"segment": id, "db": -3}]`：这一段压低配乐 |
| `title_card_pos` | 无 | `build_clips` | `lower` 时片头文字放下部，人脸靠上时用 |
| `title_card_offset`、`title_card_duration` | `cards.*` | `build_clips` | 覆盖片头卡时间 |
| `title_card_lines` | 无 | `build_clips` | 没有人名条时，取最后一行当嘉宾名 |
| `verification` | 无 | 无 | `[{"id", "method", "result"}]`：每段怎么核的，只给人看 |
| `person_key`、`uncertain_words`、`total_seconds`、`note` | 无 | 无 | 只给人看 |

`build_clips` 替你生成这些，不要写进 `segments`：片尾段 `<KEY>99`、`clip-title` 卡、`end` 卡、`preview_audio`。

锚点段上的人名条会被推到片头卡之后（`offset` 3 s，`hold` 最多 3 s）。锚点段短于 4 s 时自动加 `extend`，让它延续到下一镜。

## 5. music-plan.main.json

模板 `music-plan.main.example.json`。未知字段直接报错，因为拼错的 `ending` 会悄悄变成没有收尾和弦的音乐床。`rationale` 和 `mix_note` 会进 `cues-*.json`。cues 不进交付，但它是会被传阅的工作文件，所以 `rationale` 仍不写人名；写了禁用词 `main_music` 会停。

顶层：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `acts` | 必填 | 每一幕 |
| `title_lift_db` | 无 | 片名卡时配乐抬多少 |
| `title_lift_ramp_s` | `[-0.1, 0.05, 2.7, 3.1]` | 相对片名那一刀的四个时间点：开始抬、抬到位、开始回、回到位 |
| `mix_intent` | `{"intent": "clear", ...}` | 全片混音意图 |
| `silences` | 空 | `[{"from": 锚点, "to": 锚点, "reason": "..."}]`：有意不放配乐的段落，比如自带音效的 lov-logo-sting 片尾。写进 cue 表，`validate_cues` 不再把它当断档；`reason` 必填 |
| `note` | 无 | 只给人看 |

每一幕：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `id` | 必填 | cue 的 id，不能重复 |
| `track` | 必填 | `music.tracks` 的键 |
| `start`、`end` | 必填 | 这条 cue 的范围，锚点 |
| `groove` | 必填 | 小节区间，循环使用 |
| `fade_in_s`、`fade_out_s` | 必填 | 淡入淡出 |
| `tail_fade_s` | 必填，大于 0 | 音乐床本身结束时的淡出 |
| `rationale` | 必填 | 为什么这里用这段音乐 |
| `eq` | `false` | `true` 时加 `music.eq_phone`。自带中频的曲子不要加 |
| `entry` | 无 | `{"bar": 4, "at": 锚点}`：这一小节的重拍落在锚点，之前的小节从 `start` 放起。前奏不够长就报错 |
| `fill_to` | `end` | 音乐床要铺到哪。下一幕叠在这一幕尾巴上时写得比 `end` 长 |
| `quiet` | 无 | `{"bars": [a, b], "at": 锚点, "min_bars_before": 4, "then": [区间]}`：在最接近锚点的小节线放安静段，之后用 `then` 代替 `groove` |
| `ending` | 无 | `{"bars": [a, b], "at": 锚点, "max_offset_s": 秒}`：最接近锚点的小节线放收尾和弦。超过 `max_offset_s` 就报错。默认半小节，而最近的小节线不会更远，要真正卡住就写小一点 |
| `card_lifts` | `false` | `true` 时这一幕在字卡（`music_db`）和片名卡（`title_lift_db`）下抬配乐 |
| `env` | 空 | `[{"at": 锚点, "db": 5}]`：包络点。`[0, 0]` 自动加上，最后一点写在 cue 结束处 |
| `mix_note` | 无 | 补在 cue 的 `rationale` 后，不进音乐床方案 |
| `xfade_beats` | 1 | 小节拼接处的交叉淡化拍数 |
| `note` | 无 | 只给人看 |

`rationale`、`mix_note` 可以用 `{start} {end} {entry} {quiet} {chord} {total} {next_start}`，比如 `{start:.1f}`。重剪后文字跟着变。

锚点都可以加 `"plus": 秒`：

| 写法 | 含义 |
| --- | --- |
| `{"t": 12.0}` | 成片时间 |
| `{"shot": ID}` | 这个镜头第一帧 |
| `{"card": KIND}` | 这种卡第一张的第一帧 |
| `{"card": KIND, "cut": true}` | 这张卡所在的那一刀，即它之前最后一个镜头的开始 |
| `{"first_photo_after": 锚点}` | 锚点之后第一个照片镜头 |
| `{"film_end": true}` | 片尾 |
| `{"quiet": true}`、`{"chord": true}` | 这一幕安静段或收尾和弦的开始，只用于 `env` |

## 6. 其他配置

### 6.1 privacy.json

放在 `<paths.project>/`，模板 `privacy.example.json`。文件不存在时构建直接停，没有要禁的就写 `{"zones": []}`。配置写错也停，一次列出全部错误，因为写错的区间什么都匹配不到，看起来和通过一样。

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `zones[].id` | 必填 | `build_cut`、`build_clips`、`build_catalog`、封面脚本 | 编号，出现在报错里 |
| `zones[].source` | 必填 | 同上 | 素材名，必须在 `project.json` 的 `sources` 里 |
| `zones[].start`、`end` | 必填 | 同上 | 源秒，长度大于 0.02 秒。要比本人开口宽 |
| `zones[].scope` | `av` | `privacy` | 只能是 `av` 或 `audio`。`av` 画面声音都禁，`audio` 只禁声音 |
| `zones[].reason` | 必填 | `privacy` | 报错时显示，写给自己看，不写人名和机构名 |
| `zones[].kind` | 无 | 无 | `restricted_person`、`restricted_org`、`qr_or_phone`、`editorial`，给人看 |
| `reviewed[].source` | 必填 | `build_catalog` | 素材名，必须在 `sources` 里 |
| `reviewed[].start`、`end` | 必填 | `build_catalog` | 源秒，`end` 不小于 `start` |
| `reviewed[].why` | 必填 | `build_catalog` | 为什么是误报，不写人名和机构名 |
| `note`、`silent_sources`、`photo_rules` | 无 | 无 | 给人看 |

相交超过 0.02 秒就停。叠化尾巴算画面。`build_catalog` 不看 `scope`：目录里的句子声音画面都要用，所以 `audio` 区间也算 blocked。`privacy.py check` 查的范围和 `build_cut` 相同（区间、插入镜头、定格、视频框、照片段窗口、拼图裁切、屏幕文字），可以直接查设计稿。

`reviewed` 的意思是“看过了，是误报”。门禁不读它，只有 `build_catalog` 读：普查结果 `privacy` 数组的每一条和 `banned-candidates.*.json` 的每条候选，整段都要落在 `zones` 和 `reviewed` 的并集里，否则列出来，退出 1，`catalog.json` 和 `catalog.md` 都不写。`qr_or_phone` 是看见的东西，所以 `audio` 区间不算覆盖它。

### 6.2 photo-privacy.json

放在 `<paths.project>/`，模板 `photo-privacy.example.json`。文件不存在时构建直接停，没有要禁的就写 `{}`。配置写错也停，一次列出全部错误。

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `margin` | 0.03 | `privacy` | 照片框向外留的边距，不小于 0 |
| `frame_margin` | 0.0 | `privacy` | 视频区域向外留的边距，不小于 0 |
| `boxes.<照片名>[]` | 空 | `build_cut`、`make_sign_covers` | `{"box": [x0, y0, x1, y1], "kind", "margin"?}`：照片的隐私框。框全身：脸、手臂、手和袖口。键是 `paths.photos` 下 `<照片名>.jpg` 的照片名，不带扩展名 |
| `banned.<照片名>` | 空 | `build_cut`、`make_sign_covers` | 值是原因。任何裁切都躲不开的整张照片。键的规则同上 |
| `frames.<素材名>[]` | 空 | `build_cut`、`build_clips`、`make_covers`、`make_sign_covers` | `{"start", "end", "box", "kind", "margin"?}`：源视频在这段时间里的区域。`box` 取这段时间里最坏那一帧的范围。键必须在 `sources` 里 |
| `note` | 无 | 无 | 给人看 |

`box` 是归一化的 `[x0, y0, x1, y1]`，`0 <= x0 < x1 <= 1`，`0 <= y0 < y1 <= 1`。`kind` 用 `qr`、`restricted_face`、`restricted_body`，必填，只出现在报错里。大范围的手臂框用小边距，比如 0.005。坐标都按转正后的画面算，转正由 `prepare_photos` 完成。其他键给人看，不校验。

| 被查的东西 | 用什么窗口 |
| --- | --- |
| 照片段 | `focus` 和 `fit` 算出的可见窗口 |
| 拼图 | `crop` |
| 视频段、定格、插入镜头 | `zoom` 最小值和 `focus` 算出的可见窗口 |
| 单人封面 | 按人脸定的 3:4 裁切 |
| 招牌封面 | `window` |
| 片尾帧 | 整帧 |

### 6.3 proxy-windows.json

可选。放在 `<paths.project>/`，模板 `proxy-windows.example.json`，`render_windows` 读取。写成 `[[素材名, 起, 止], ...]`，秒。重复的只渲一次，已有文件跳过。

窗口要盖住段落和尾巴，并多留一点：窗口的最后 40 ms 不算覆盖。没盖住的段落 `build_cut` 会自动补渲（前留 0.5 s，后留 0.8 s）。

### 6.4 roster.json

全员表：录像里出镜的每个人一条。放在 `<paths.project>/`，模板 `roster.example.json`，开剪前写好。`check_timeline` 默认读它（`--roster FILE` 可以换一份），`report_tables --roster` 打印成表。文件不存在时 `check_timeline` 只警告，没有 `project.json` 也没给 `--roster` 时跳过。

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `people[].key` | 必填 | 这个人的编号 |
| `people[].name` | 必填 | 称呼 |
| `people[].formal` | 无 | 正式写法。报告表优先显示它 |
| `people[].role` | 无 | 身份 |
| `people[].source` | 无 | 称呼和身份是从哪确认的 |
| `people[].in_film` | 必填，布尔值 | 进不进片 |
| `people[].reason` | `in_film` 为 `false` 时必填 | 不进片的原因 |
| `people[].clip` | 空 | `project.json` 里 `clips` 的键。留空表示没有单人片 |
| `people[].protected` | `false` | 本人要求不入片 |
| `people[].no_tag` | `false` | 入片但不挂人名条，比如主持人和作者 |
| `note` | 无 | 给人看 |

`check_timeline` 的对账，错误退出 1：

- `in_film` 为 `true` 的人，主片要有一条人名条，名字等于 `name` 或 `formal`；写了 `no_tag` 的不查。
- 未知的键报错：拼错 `protected` 会让名字出现在报告里。`photo-privacy.json` 同样拒绝未知的顶层键。
- `clip` 必须是 `clips` 的键。
- `protected` 的人不能 `in_film`，不能有单人片。他的 `name` 和 `formal` 不得出现在项目任何时间线的字幕、人名条、字卡里，也不得出现在 `clips.<键>.label` 里。同时要把名字写进 `privacy.banned_terms`。

`report_tables --roster` 里，`protected` 的人只有一行 `应本人要求不入片`，不写名字、身份、来源和原因，因为报告比工程传得远。

### 6.5 approvals.json

放在 `<paths.project>/`，记作者批准了什么。没有这个文件就是什么都还没批准。`package_deliverables` 只读 `subtitles`，写错就停，什么都不打包。

| 字段 | 默认 | 读取 | 说明 |
| --- | --- | --- | --- |
| `subtitles.<时间线名>.status` | 无 | `package_deliverables` | `approved` 才算批准，别的值都是待确认 |
| `subtitles.<时间线名>.sha256` | 无 | `package_deliverables` | 作者确认的那份 `subs-<tag>.srt` 的 SHA-256。和当前文件一致、`status` 是 `approved` 时，清单里这份字幕写“已批准”；字幕改过就回到“待确认”，并注明批准的是另一版 |
| `subtitles.<时间线名>.date`、`evidence`、`history`、`note`，`films` | 无 | 无 | 给人看：作者原话、日期、以前批准过的版本 |

### 6.6 其他输入

| 文件 | 字段写在哪 |
| --- | --- |
| `<paths.project>/survey/survey-*.json` | `build_catalog.py --help` |
| `<paths.project>/ear-check.json` | `assets/templates/ear-check.template.md` |
| `<paths.asr>/<src>.<tag>.json` | `transcribe.py --out` 的输出：`segments[].{start, end, text, words[].{word, start, end}}` |

## 7. 产物目录

下面是默认 `paths`。`<KEY>` 是单人片键，`<tag>` 是 `<版本>-<时间线名>`。

```text
project.json
<素材和照片原件>
ledger/                                       费用账本
deliverables/
  videos/  subtitles/  images/  data/         统一命名的交付文件，data/ 里有 SHA-256 清单。EDL 去掉了给人看的字段，见 3.2
work/
  project/
    constraints.md  roster.json
    privacy.json  photo-privacy.json  proxy-windows.json
    edl-main.json  music-plan.main.json  ear-check.json
    photo-faces.json                          prepare_photos 的人脸框，多批照片累积
    survey/survey-*.json  catalog.json  catalog.md
    subs-<tag>.srt                            字幕
    windows-<tag>.lock.json                   段落到窗口的锁，键是 <id>、<id>:still、<id>:cut<i>
    clips/<KEY>.design.json  <KEY>.edl.json
  cache/
    audio/<src>.48k.wav  .16k.wav  .voice.wav  .voice.wav.chain
    asr/<src>.<v3|turbo>.json                 长转写
    asr/windows/<src>_<a>_<b>.<别名>.<none|plain>.json   窗口转写缓存，别名默认 v3；同名 .wav 是切出来的音频
    asr/.gpu.lock                             模型排队用的锁
    asr/text/<src>.<tag>.txt  <src>.<tag>.<a>-<b>.txt    带时间码的简体文本
    asr/banned-candidates.<tag>.json          禁用词候选
    win/<src>_<a>_<b>_b<美颜>.mp4              中间片，各时间线共用
    faces/<src>_<start>_<dur>.jsonl
    photos-hq/<照片名>.jpg  clipend-<KEY>.jpg  .json
    frames/sheet_<src>_NN.jpg  photo-sheet-<n>.jpg（只含本批）  adhoc/
    covers/<KEY>.png  <KEY>-props.json  covers-wall.png  clipend-<KEY>.mp4
    covers/sign-<方案>.png  sign-<方案>.json  sign-compare.jpg  sign-wall.png
    bin/hdr2sdr  facetrack  photofaces  textscan    首次使用时编译
    render-tmp/<pid>/                         Remotion 临时目录，跑完自动删
    render.lock                               render_film 的 flock，内容是持有者的 pid
    setup-backup/<时间>/                      setup_project --force 的备份
  audio/
    voice-<tag>.json  dialogue-<tag>.wav
    lines/<tag>/<id>.wav
    mix-<tag>/final-mix.wav  mix-report.json  stem-*.wav
    mix-<tag>/voice.sha256                    进这次混音的 voice-<tag>.json 的 SHA-256。对不上 render_film 就停，缺这个文件只警告
  music/
    gen/                                      生成曲
    sfx/<名字>.wav  manifest.json
    film-<tag>.json                           给配乐校验的片子结构
    <版本>/bed-main-<n>.json  .wav  sfx-main.wav  cues-main.json  tracks-main.json  tracks-main.md  cue-check-main.json  smr-main.json
    <版本>/clip-<KEY>/bed.json  bed.wav  cues.json  tracks.json  tracks.md  cue-check.json  smr.json
  qc/
    source-probe.json  seams-<tag>.json
    cards-<tag>.json  card-timing-<tag>.json
    dialogue-<tag>.json  sfx-audibility-<tag>.json
    probe-<stem>.json                         render_film --mode final、rescan 全部扫描通过后才写。sha256、timeline_sha256、mix_sha256 是打包门禁的依据：成片被拼过没重扫、时间线或混音后来变了，都打不了包
    glitch-<stem>.json  glitch-<stem>/        单帧坏帧报告和三联图
    privacy-<时间线名>/scan.json  sheet_*.jpg  edge_*.jpg        privacy_scan 的输出目录，第二个参数自己定
    text-<时间线名>/text.json                 text_scan 的输出目录，第二个参数自己定
  remotion/
    src/theme.json  src/timelines/<时间线名>.json  index.ts
    public/win/  photos/  cover/  audio/preview-<tag>.m4a  fonts/  brand/    Remotion 只读这里，都是真文件或 APFS 克隆，软链会 404
  renders/
    draft-<版本>-main-540p.mp4                主片审阅版
    clip-<版本>-<KEY>-540p.mp4                单人片审阅版
    draft-…-540p-nomusic.mp4  clip-…-540p-nomusic.mp4    --mode review --dialogue-only，声音是对白轨，不打包
    final-<版本>-<时间线名>-1080p.mp4          <stem> 就是这个文件名去掉扩展名
    <stem>-unverified.mp4                     QC 没过或中途被停的终版，打包不要它
    <stem>-video.mp4                          封装或扫描失败时留下的无声画面，--reuse-video 接着用
    patch-<版本>-<时间线名>-<K1>-<K2>.mp4      --mode patch 的补丁
    <stem>-pre-splice-<n>.mp4                 splice_patch 就地替换前的原片，n 从 1 递增
    <stem>.<pid>.tmp.mp4  <视频名>.<pid>.part.mp4    写到一半的临时名，下一次运行会清
```

文件名是回归比对和各脚本互相查找的依据，不要手改。

`render_film` 的模式：

| 模式 | 做什么 | 产物 |
| --- | --- | --- |
| `review` | 按 `delivery.review_scale`、`review_crf` 渲画面，配混音 | `draft-…-540p.mp4`、`clip-…-540p.mp4` |
| `review --dialogue-only` | 同上，声音用 `dialogue-<tag>.wav`，作者明确要先看结构时用，不能当第一版 | `…-540p-nomusic.mp4`，不打包 |
| `final` | 渲画面、配混音，然后全片解码、单帧扫描、隐私扫描 | `<stem>.mp4`，全部通过后才写 `probe-<stem>.json`；没通过移到 `<stem>-unverified.mp4` |
| `rescan` | 不渲染，对终版重跑上面这些检查。拼接之后要跑 | 同上。正式名不在而 `-unverified` 在时，先移回再查 |
| `patch` | 只渲 K1 到 K2-1 帧，不要声音。K1 必须是关键帧，K2 是关键帧或总帧数 | `patch-…-<K1>-<K2>.mp4`，结束时打印 `splice_patch` 和 `rescan` 的命令 |

`splice_patch.py FINAL PATCH K1 K2 [OUT]` 不写 `OUT` 时就地替换，原片留成 `<stem>-pre-splice-<n>.mp4`；写 `OUT` 时写到 `OUT`，不动原片。`package_deliverables` 只认正式名：`probe-<stem>.json` 缺失或 SHA-256 对不上就停，比终版新的 `<stem>-unverified*.mp4`、`<stem>-spliced*.mp4` 也停。

这些脚本不留自己的产物：

| 脚本 | 输出 |
| --- | --- |
| `sample_color` | 打印中位数、p10、p90 和一行可粘贴进 `colors` 的 `{"rgb": [...], "tolerance": n}` |
| `band_report` | 只打印电平表 |
| `copy_check` | 打印文案问题，有问题退出 1 |

### 7.1 写入规则

各脚本的产物都先写带进程号的临时名，写完替换目录项，所以中途被停不会留下半个文件。缓存条目可能是指向另一个工程的软链，直接 `ffmpeg -y` 或 `write_text` 会写穿链接，改掉那个工程的文件，替换目录项不会。`lov-video-studio` 的工具也是这样调用的：报告走临时名，`score_mix` 写进旁边的临时目录，成功后逐个文件替换，`voice.sha256` 最后写。`glitch_scan` 只能写固定的名字，所以先去掉那里的链接。

### 7.2 时间线 JSON

`build_cut` 生成，`Film.tsx` 和后面的门禁读取，不要手改。字段顺序固定，这样可以逐字节比对。

| 字段 | 说明 |
| --- | --- |
| `version`、`fps`、`width`、`height`、`durationInFrames` | 基本信息 |
| `shots[]` | `id`、`kind`、`src`、`from`、`dur`、`trimStart`、`fadeIn`、`zoomFrom`、`zoomTo`、`stamp`；照片加 `fit`、`posX`、`posY`；视频可选 `focusX`、`focusY`、`freezeFrom`、`freezeAt`、`freezeUntil` |
| `subs[]` | `from`、`to`、`text` |
| `tags[]` | `from`、`to`、`name`，可选 `note`、`style`、`pos`、`top` |
| `cards[]` | `kind`、`from`、`dur`，可选 `lines`、`pos`、`prints`、`beats`、`dim`、`sfx`、`musicDb` |
| `stampText` | 日期戳文字 |
| `audio` | 预览音频，可选 |

品牌值在 `src/theme.json`，不进时间线。
