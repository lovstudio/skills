# 声音：CC0 音效、钉帧与两版混音

## 选材

- 来源：Freesound，默认只要 CC0；作者同意署名时可加 CC BY（署名进发布说明）。BY-NC、Sampling+、未知许可一律不用。
- 先把每个动作写成声音需求：动作、材质、时长、起音与尾音。常用一套：whoosh（运镜）、wipe（换章、换表）、impact（落定、冲击）、
  riser（冲入前）、click（真实鼠标）、typing（真实键盘）、slide（纸、卡片）、power on/off、glitch（故障）、shine（收场亮音）。
- 片种是产品宣传片：不用游戏音效包的音色；合成提示音只在「系统提示」叙事里用。
- 检索与下载（`scripts/sfx_source.py`，随附自 video-shotcraft，Apache-2.0）：
  ```bash
  python3 $S/sfx_source.py search "mouse click" --max-duration 0.6 --limit 6 --output /tmp/click.json
  python3 $S/sfx_source.py get fs:ID … --out-dir EP/work/remotion/public/promo/sfx
  ```
  并发检索会被限流（HTTP 429），逐条检索、间隔几秒。下载的是 MP3 预览，不是原始 WAV，manifest 里如实标注。
- 下载前把候选（标题、作者、时长、下载量、评分、许可、文件体积）列给用户批准。

## 钉帧

- `promo.json` 的 `sfx` 只写锚点与偏移：`{"at": "L05", "offset": 44, "sound": "whoosh", "gain": -10, "align": "peak"}`；
  `at` 可以是句号（该句第一个镜头）、`L07#1`（第二个分镜）或 `ch:L04`（章节降格帧）。
- `align: peak` 把素材实测的 10 ms 能量峰对到动作帧（冲击、点击、落定）；`start` 让素材从动作帧开始（打字、关机、riser 之外的长音）。
- 连发同类音（纸卡、点击）时交替素材、音量逐次递减 2–3 dB，密集段只给第一下和最后一下。
- 冲击只给画面里真正的冲击（冲入、撕裂、字标落定），≤ 3 处。

## 混音

- `promo_audio.py`：每条预览归一到 −1 dBFS 峰值、5 ms 淡入淡出、乘以表内增益与总线增益（默认 −6 dB，人声优先），
  叠成 `public/audio/sfx-stem.wav`；
  - 带配乐：口播技能 `mix.py` 的 `mix.m4a`（人声 + 配乐 + 共享片尾）+ 音效轨 → `mix-promo.m4a`；
  - 无配乐：`voice.proc.wav` + 片尾音（0.40 增益，在片尾起点）+ 音效轨 → `mix-promo-nobgm.m4a`；
  - 两路都过 `media_end.py mix`：静态增益到 −16 LUFS-I，限幅到 ≤ −3 dBTP。
- 处理记录写进 manifest 的 `changes` 与 credits 的「Processing」节；预览文件本身不改。
- 终检测量会提示「10 ms 峰值比同期人声 RMS 低 12–18 dB」的音效：先提 3–6 dB，最后由人试听确认。测量不等于试听结论。

## 封装

- finish.py 渲染时 AAC 被重新编码，带来约 2048 采样的编码延迟。`package.py` 用 `-c copy` 把两路原混音分别封装进同一视频流，
  两版的人声、音效与片尾时间完全一致。
