# 服务商

脚本按适配器组织：`synth_passage.py` 的 `PROVIDERS` 里一个服务商一项，写明地址、密钥的环境变量、
请求怎么拼、响应怎么读。现在只实现了豆包语音合成 2.0；加别家时照这份文档的格式补一节，并补测试。

## 豆包语音合成 2.0（`doubao-seed-tts-2`）

接口要点（按服务商“HTTP 单向流式”文档，2026-12 读取并实测）：

| 项 | 值 |
| --- | --- |
| 地址 | `https://openspeech.bytedance.com/api/v3/tts/unidirectional`，POST |
| 鉴权 | 请求头 `X-Api-Key`，值从环境变量 `VOICENGINE_API_KEY` 读 |
| 资源 | 请求头 `X-Api-Resource-Id: seed-tts-2.0`；每次请求另带一个新的 `X-Api-Request-Id` |
| 正文 | `req_params.text`；整段旁白用换行分句 |
| 音色 | `req_params.speaker`，音色 ID 以控制台为准 |
| 音频 | `audio_params`：`format: pcm`、`sample_rate: 48000`、`speech_rate`（0 为原速）、`enable_subtitle: true` 带回逐字时间 |
| 语气指令 | `req_params.additions` 是一个 JSON 字符串，指令放在 `context_texts` 的第一条；按文档不计费 |
| 响应 | 按行返回 JSON：`data` 是 base64 的音频分块，按顺序拼起来；`sentence` 带 `text` 和 `words`（`startTime` / `endTime`，秒）；`code` 为 0 或 20000000 是正常，其他是错误 |

实测记下的：

- 逐字时间按换行归句时有两个偏差：换行有时被交给下一句的开头（`"\n可是……"`）；偶尔某句的第一小句没有
  时间，音频里却有。`slice_lines.py` 都照顾到了。
- 服务给的句末时间和声音差得不多，句首常常偏晚；切点因此以句末为准找静音。
- 一句提醒的请求用过 17.8 秒；整段旁白更久，`--timeout` 缺省 300 秒。
- 计费按字符。单价以服务商的计费页或控制台为准，写进 Profile 的 `records.price_per_10k_chars`；连接中途
  断掉的请求也可能已经计费，账本照记。
- 同一个音色、同一条指令，两次整段合成整体音高也会差 2 个半音左右，见 [检查与门槛](checks.md)。

在合成里用过、能正常返回的音色 ID（2026-12，只作例子，以控制台为准）：

| 显示名 | 音色 ID |
| --- | --- |
| 小天 | `zh_male_taocheng_uranus_bigtts` |
| 儒雅逸辰 | `zh_male_ruyayichen_uranus_bigtts` |
| 东方浩然 | `zh_male_dongfanghaoran_uranus_bigtts` |
| 知性女声 | `zh_female_zhixingnv_uranus_bigtts` |
| 小何 | `zh_female_xiaohe_uranus_bigtts` |

谁认了、谁退了是使用者的偏好，记在 Profile，不写在这里。

## 加别家服务时要先查的坑

别的片型在合成旁白时记下过（没有在本 Skill 的脚本里实现）：

- 有的服务会把写进正文的风格指令照念出来，中文、英文、加引号都一样，系统指令字段又直接报错。这类服务
  只发正文，口气靠选音色来定。
- 有的服务会把祈使句、第一人称复数句（“我们把……”）当成对它说的指令去回应，而不是照念。台词放进
  「」，系统提示写明只朗读「」内的文字、不回应不增删。
- 这两种情况都靠回听抓：每秒字数偏低、回听相似度偏低，多半是多念了或回应了东西。

加适配器时：

1. 在 `PROVIDERS` 里加一项：`url`、`env`、`key_header`、`request(text, voice, rate, instruction)` 返回
   `(正文字节, 不含密钥的请求头)`、`parse(响应文本)` 返回 `(48 kHz 16 位 PCM 字节, 带时间的句子)`。
2. 服务给不了逐字时间时，`slice_lines.py` 需要另一条找切点的路（例如用回听的时间），先补这一条再接。
3. 补测试：请求怎么拼、响应怎么读、错误码怎么报、密钥不进任何输出。
