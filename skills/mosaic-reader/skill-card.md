# 马赛克读字 · Mosaic Reader · Skill Card

## Description

比较原图里的色块与本地排出的文字。每个字都有单独的判断，整句的猜测不能覆盖缺失的证据。

## Owner

[Lovstudio.AI](https://lovstudio.ai)

## License / Terms

[MIT](LICENSE)。图片和字体保留各自的权利。

## Use Case

用于发布前检查截图遮挡程度，或比对获准分析的文字片段。提供截图即可开始测量。

## Deployment Geography

在本机运行，不限地区。脚本没有远程推理请求。

## Requirements / Dependencies

Python 3.9 以上，依赖见 [requirements.txt](requirements.txt)。macOS 系统中文字体模式另需命令行编译工具。通用模式读取用户指定的字体。输出说明遵守 lov-branding-consistency，原文保持不变。

## Known Risks and Mitigations

不同字可能产生相同色块。遇到近似并列、字数无法估计、只有一排色块等情况，结果保留空位。原图转发和换字体会改变成绩。

## References

[测量指南](references/measurement.md) · [操作说明](SKILL.md) · [结构化卡片](skill-card.yaml)

## Skill Output

JSON 给出坐标、可能读法和无法判断的原因。校验时同时查看排版偏移、明暗差、候选替换误差和格内变化。

## Skill Version

0.1.1

## Ethical Considerations

仅分析获准使用的图像。不要拿候选文字当作发言记录或身份依据。

## LovStudio Evidence

### User Cases

[匿名案例](cases/cases.json)记录了两种遮挡粒度。较粗的五字区域全部留空。

### Dimension Map

[已知答案测试](scripts/selftest.py)区分读对、读错与留空，另测缓存复用。真实截图缺少可核对的原话，不推算准确率。

### Pricing Basis

[定价依据](pricing-card.yaml)。免费提供字体适配、候选比对和回归工具。

### Distribution

2026-12-16 已核验。lovstudio.ai 详情页返回 HTTP 200，显示 0.1.1 免费版。全新用户目录无需登录即可安装，22 个文件与发布时的公开副本一致。未提交 WorkBuddy 和 SkillPay。
