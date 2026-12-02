# Changelog

## [0.2.0] - 2026-12-02

### Added

- 旁白只陈述事实；文字稿和整段试听经用户确认后才进画面
- 写稿：旁白只陈述时间、年龄、数字和谁说了或写了什么，不写口号式章节标题、反转和揭晓句、对仗收束和卖关子的冒号；屏幕上的章节卡、词卡同样处理。
- 新门禁：文字稿和整段试听（同一份文字至少两种音色）经用户确认后才排时间线、进画面；进画面用确认过的那条整读，不重新合成。
- 旁白整段一次合成，按句间停顿的中点切句，不直接用合成服务返回的逐字时间当切点。
- Profile 的 `narration_voice` 只作试听对照：每部片的音色都要重新试听确认。
- README 的安装命令改为 `npx lovstudio skills add motivational-media-creator-claude-version -g -y`。

## 0.1.0 — 2026-10-25

- 首个本地版本，与 `lov-motivational-media-creator` 并行，基于同一组 8 条 TheMiro0r 参考片。
- `scripts/study_reference.py`：测量切点、黑场、EBU R128 短时响度弧、字幕语音覆盖与纯音乐段，可与包络比较。
- `scripts/build_envelope.py`：按片型把节奏档案汇成包络；内置 `assets/reference-envelope.json`（5 条 chorus、3 条 single-arc）。
- `scripts/check_timeline.py`：`motivational-timeline/v1` 体检，覆盖节拍顺序、人声重叠、音乐重复挂载、权利与状态、事实状态、敏感题材、黑底字卡和节奏区间。
- 参考资料：参考片研究、片型与节拍、节奏与声音、权利事实与安全、时间线格式。
- 案例：参考包络的建立；《为什么是梅西》v1.0 时间线与成片体检。
