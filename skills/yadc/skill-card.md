# YADC 磁盘排行 · Yet Another Disk Cleaner · Skill Card

## Description

在本机按文件夹占用排序。逐层展开或跳过需要保留的目录，查看余下部分的排名。

## Owner

[Lovstudio.AI](https://lovstudio.ai)

## License

[MIT](LICENSE)

## Use Case

在有限的磁盘空间里，找出下一个值得检查的大目录。

## Deployment Geography

全球可用，本机运行。

## Requirements

macOS 14 或更高版本、Python 3.9 以上、Swift 5.10 以上与 clang。

## Known Risks

硬链接按文件身份去重。APFS 共享块、不可读目录、快照和其他卷会影响容量估算。只在可信本机运行。

## References

[操作说明](SKILL.md)和[验证脚本](tests/test_yadc.py)。

## Skill Output

本地网页和 JSON 统计。可查看索引进度、跨层排行和巡检快照。再次扫描同一位置时可估算剩余时间。在主榜或预览中可多选、复制路径、标记，也可用 Finder 打开目录或选中文件。

## Skill Version

0.6.0

## Ethical Considerations

只扫描授权位置，不读取文件正文，不自动清理。目录名可能含隐私，不转发扫描记录。

## User Cases

[跳过子目录并重新排名](cases/cases.json)。在隔离样本中，原始总量保持不变，保留项退出排名。

## Dimension Map

统计口径用稀疏文件验证，候选去重用嵌套标记验证，更新范围用变更目录计数验证。

## Pricing Basis

本机运行，免费提供，未承诺代清理、托管或固定节时量。

## Distribution

面向 GitHub 和 Lovstudio.AI 免费目录，不含 WorkBuddy 与 SkillPay。
