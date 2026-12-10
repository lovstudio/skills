# 时间线格式 `documentary-timeline/v1`

时间线记录的是剪辑意图：每一拍讲什么、谁在说话、画面是哪一段、音乐怎么走、事实和素材的出处。它不是某个剪辑软件的工程文件。`scripts/check_timeline.py` 读它，剪辑执行器按它出片。一份能通过检查的例子在 `assets/timeline.template.json`。

时间单位都是秒。带 `start`、`end` 的项要求 `end` 大于 `start`。

## 顶层

| 字段 | 必填 | 取值与含义 |
|---|---|---|
| `schema` | 是 | `documentary-timeline/v1` |
| `title` | 否 | 片名 |
| `archetype` | 是 | `portrait` 人物片，`chronicle` 编年回顾 |
| `voice_mode` | 否 | `own-words-led`、`narration-led`（默认）、`no-narration` |
| `teller` | 否 | 谁在讲：`blogger` 博主讲述，`record` 只陈述事实 |
| `status` | 否 | `draft`（默认）、`review`、`publishable` |
| `duration_s` | 是 | 片长 |
| `title_position` | 否 | `after-hook`（默认）、`opening`、`end`。只有写了 `opening`，片名排在钩子之前才不判错 |
| `order` | 否 | 编年回顾的回合顺序：`chronological`（默认）或 `thematic` |
| `premise` | 建议 | 一句话：这条片子回答观众的哪个问题 |
| `topic_gate` | 建议 | 选题五问，见下 |
| `beats` `voice` `music` `shots` `titles` | — | 五条轨，见下 |
| `sources` `claims` | — | 素材账本和事实账本 |
| `sensitive` | 否 | 敏感题材标记 |

### `topic_gate`

`recognition`、`why_now`、`audience_question`、`new_fact` 各写一句话；`iconic_moments` 写名场面的个数，不少于 3 才算过。五项里过不了四项，检查脚本提示。

## `beats` 节拍

| 字段 | 含义 |
|---|---|
| `id` `start` `end` | 编号与起止 |
| `role` | 角色。人物片：`hook` `cold-open` `title` `setup` `wound` `abyss` `turn` `climb` `peak` `echo` `address` `question` `coda` `end-card`。编年回顾：`hook` `cold-open` `title` `question` `setup` `round` `turn` `montage` `payoff` `echo` `address` `coda` `end-card` |
| `note` | 这一拍讲完的一件事 |
| `intensity` | 1–10。每个故事拍都写了才检查起伏 |
| `direction` | `up`、`down`、`flat`。用来和音乐的极性对照 |
| `date` | 回合发生的日期，`YYYY-MM-DD`。用来检查回合的先后 |

`title` 和 `end-card` 是包装，不算故事拍：不计入每分钟拍数，不计入真实影像占比。

## `voice` 人声

| 字段 | 含义 |
|---|---|
| `id` `start` `end` | 编号与起止 |
| `kind` | `narration` 旁白；`own-words` 当事人原声；`commentary` 现场解说或主持；`dialogue` 两人以上的问答 |
| `text` | 这一句的文字。原声写录音里的原话 |
| `tts` | 旁白的朗读写法，可选 |
| `source` | 原声必填，指向 `sources` 里的编号 |
| `lang` | 语言。不是 `zh` 时要有 `subtitle` |
| `subtitle` | 中文字幕 |
| `iconic` | 是不是名场面 |
| `spliced` | 是不是拼接过 |
| `claims` | 这一句用到的事实编号 |

## `music` 音乐

| 字段 | 含义 |
|---|---|
| `id` `start` `end` | 编号与起止 |
| `source` | 指向 `sources` |
| `in_s` | 从这首歌的第几秒开始放 |
| `polarity` | `up` 上扬、`down` 下沉、`flat` |

最多两段；同一个 `source` 只出现一次；两段的交接要落在转折拍前后 3 秒之内。

## `shots` 镜头

| 字段 | 含义 |
|---|---|
| `id` `start` `end` | 编号与起止 |
| `source` | 指向 `sources`。真实影像必填 |
| `in_s` | 从素材的第几秒开始取 |
| `kind` | `footage` `photo` `document` `graphic` `card` `black`。不写时按素材类型推断 |

## `titles` 画面上的字

| 字段 | 含义 |
|---|---|
| `id` `start` `end` | 编号与起止 |
| `kind` | `title` 片名；`caption` 说明；`lower-third` 人名条；`date-card` 日期；`turn-card` 转折卡；`end-card` 片尾卡 |
| `text` | 文字 |
| `over` | `picture` 压在画面上，`black` 黑底 |

## `sources` 素材

| 字段 | 含义 |
|---|---|
| `id` | 编号 |
| `kind` | `own-footage` `third-party-footage` `interview` `archival` `generated` `music` |
| `rights` | `owned` `licensed` `permitted` `public-domain` `unclear` `risk-accepted` |
| `origin` | 来源名称与片段范围 |
| `verified` | 原声是否对着录音逐句核过。写 `false` 会提示 |

## `claims` 事实

| 字段 | 含义 |
|---|---|
| `id` | 编号 |
| `text` | 说法 |
| `source` | 一手出处 |
| `status` | `verified` `single-source` `disputed` |

## `sensitive`

`suicide_or_self_harm`、`safe_messaging_reviewed`、`help_card`、`recent_death`、`official_wording_only`、`minors`、`minors_consent_or_masked`、`ongoing_legal`、`allegations_attributed`。含义见[证据与权利](evidence-and-rights.md)。

## 检查什么

判错（退出码 1）：

| 代码 | 含义 |
|---|---|
| `structure.*` | 缺字段、角色不属于片型、缺必须的拍子、回合不足三个、拍子重叠或顺序不对 |
| `hook.title-first` `hook.first` `hook.picture` | 片名排在钩子前；第一拍不是钩子；钩子的第一个镜头不是真实影像 |
| `footage.share` `footage.kind` `footage.unknown-source` | 真实影像不到一半；镜头种类或素材编号不认识 |
| `fragment.black-cards` | 有黑底字卡，且加了 `--forbid-black-cards` |
| `music.count` `music.remount` `music.overlap` `music.unknown-source` `music.polarity` | 超过两段；同一首挂两次；两段重叠超过 4 秒 |
| `voice.overlap` `voice.source` `voice.kind` `voice.narration-share` | 旁白压在别的人声上；原声没有出处；零旁白模式里有旁白 |
| `claims.disputed` `claims.unknown` `claims.status` | 用了有争议或不存在的事实 |
| `rights.status` `rights.value` | 有未清权素材却写了可发布 |
| `ending.coda-last` `ending.card-only` | 最后一个故事拍不是 `coda`；结尾只有字卡或图表 |
| `sensitive.self-harm` `sensitive.recent-death` | 敏感题材缺少要求的处理 |

提示（不影响退出码）：钩子超过 20 秒、钩子里没有原声、片名卡超过 6 秒、真实影像低于七成、每分钟超过 3.5 拍、一拍不足 6 秒、强度最高的一拍在前半、峰前没有谷、换歌不在转折处、音乐极性和段落方向相反、旁白语速、名场面少于三个、原声没有逐句核过、只有单一来源的事实、带数字的旁白没有引用事实、结尾没有原声、未清权素材、选题五问、片长超出范围。

报告的 `metrics` 里有可以直接写进交付报告的数字：故事拍数与每分钟拍数、峰的位置、峰前落差、钩子长度、第一句人声的时间、真实影像占比、镜头数与中位时长、音乐段数、旁白与原声各多少秒、名场面个数、选题五问过了几项。

## 从旧格式转过来

用上一代励志短片 Skill 的 `motivational-timeline/v1` 写的时间线，补上 `archetype`、`voice_mode`、`title_position`、`premise`、`topic_gate`，给镜头补 `kind`，给原声补 `iconic`，就是这一版的格式。`cases/why-buffett-recheck/adapt_timeline.py` 是一个转换的例子，判断性的补充都放在单独的注解文件里。
