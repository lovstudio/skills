# 一弧一城 · A City in an Arc · Skill Card

## Description
跟着抵达广播把地标、器物和人物剪在同一道弧上。逐镜有声，双语题名只写主体。

## Owner
City Arc maintainers · Repository issues

## License
MIT 适用于本包。影片与声音另行核实。

## Use Case
城市短片的试接、制作与切口复核。

## Deployment Geography
全球，本地工作站。

## Requirements
题名审校依赖 lov-branding-consistency。逐镜表检查需要 Python 3.9 以上，影片检查还需 FFmpeg 和 ffprobe 6 以上、NumPy 和 Pillow。剪辑由宿主完成。

## Known Risks
突变检测可能漏掉细小闪动，也可能把曝光变化当成切镜。需要正常回放和逐帧复看。

## References
[制作](references/direction.md) · [检查](references/checks.md)

## Skill Output
按任务交付影片、样段或审片记录。切口证明包括前后帧、叠图与待查位置。

## Skill Version
0.1.0

## Ethical Considerations
按素材逐项核实出处、原配乐和使用范围，保留署名。不要把库音效或生成画面当作当地同期记录。

## User Cases
[匿名切口复核](cases/cases.json)用一部已有横片和独立逐镜表检查了 22 刀。实片未附逐刀轮廓坐标，叠图需要人判断。

## Dimension Map
- 切口位置有 22 个实片对照。
- 轮廓有 22 组叠图和人为设置的偏移测试。
- 声画时差有已知错拍测试。未对听感打分。

## Pricing Basis
免费。已有单片检查结果，跨城复现与独立用户省时数据仍缺。另一个城市完成试制或交付范围变化时复评。

## Distribution
2026-12-15 免费目录和详情页已核验，HTTP 200，v0.1.0 隔离安装通过，六项测试通过。WorkBuddy 和 SkillPay 未计划。
