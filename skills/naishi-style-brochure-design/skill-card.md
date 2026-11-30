# 奈势风格宣传册设计 · Naishi Style Brochure Design · Skill Card

This human-readable card mirrors `skill-card.yaml`. It is a release record, not
an implementation note. A reviewer should understand the Skill without opening
its source.

## Description

把奈势 AI 宣传册的方形册页主题迁移到当前品牌：纯白底、冷灰圆角卡片、常规字重双色标题与深色数字条，
内容全部换成当前品牌自己的。交付原生可编辑 PPTX、矢量 PDF、全稿预览，以及记录版本、来源和校验结果的 manifest。

## Owner

Lovstudio.AI · https://lovstudio.ai

## License / Terms

源码以 MIT 发布。生成的手册使用用户自己的品牌资料与素材，权利归用户。本 Skill 只迁移参考宣传册的版式与
配色手法，不附带也不复制其文字、图片、Logo 或吉祥物；与奈势 AI 没有关联。

## Use Case

面向想要一份方形品牌手册或宣传册、并认可这套白底灰卡片视觉的创始人与市场负责人。输入是品牌资料、
提纲、自己的照片、官方 Logo 与公开二维码；任务是排出一份主题与参考册对齐的品牌手册，并在品牌色与
参考紫之间选定强调色。

## Deployment Geography

全球。macOS 上功能完整；其他系统可以渲染出稿，但要跳过二维码门禁并人工检查。

## Requirements / Dependencies

- 无需任何凭据。
- 依赖 Skill：`lov-branding-consistency`。
- Node.js 18+（playwright 1.62.1、pptxgenjs 4.0.1、sharp 0.35.5）、已安装的 Google Chrome。
- Python 3.8+（pypdf、fontTools）；PingFang SC 与 Avenir Next 字体。

## Known Risks and Mitigations

- 把参考册的文字、图片、Logo 或吉祥物带进成品：Skill 不附带参考册素材，参考册的品牌词默认写入禁用词并由门禁检查。
- 主题被改回品牌自己的设计系统：工作流第一步明确主题不改，只换 Logo、内容、照片与强调色。
- 强调色选错：用户没有指定时两套都出，并排给用户选，决定写进 manifest。
- 内部数字、客户名称或个人联系方式外泄：内容门禁、禁用词表与扫描，命中项人工确认后才放行。
- 人物信息未经本人确认：只用最新确认的来源，对外前列出待确认项。
- PPTX 图片错位或二维码失效：同图多处出现各用各的坐标，二维码逐页解码比对，Quick Look 逐页对比。

## References

- [Machine-readable card](skill-card.yaml)
- [Primary Skill instructions](SKILL.md)
- [Naishi brochure style contract](references/naishi-style.md)
- [Render engine contract](references/engine.md)
- [Content, evidence and privacy gates](references/content-gates.md)

## Skill Output

方形品牌手册：PPTX（方形版式，原生文本与演讲备注）、PDF（矢量，810 × 810 pt）、逐页 PNG 与全稿预览、
`deck-manifest.md`。参数为强调色来源（品牌主色或参考紫）、版本线与品牌资料。验收为 `run_gates.py`
全部通过，加上人工查看预览、改动页与 Quick Look 拼图。

## Skill Version

0.1.1

## Ethical Considerations

只迁移版式与配色手法，不复制参考册的文字、图片、Logo 与吉祥物，也不暗示与奈势 AI 有合作或授权。
只使用用户有权使用的品牌资料与照片；人物姓名、头衔与肖像对外前需本人确认；不放个人联系方式与内部经营数据；
不生成或重绘任何 Logo。

## LovStudio Evidence

### User Cases

See [`cases/cases.json`](cases/cases.json). 首个案例是手工川工作室品牌手册：主题与参考册对齐，品牌色与参考紫
两套各 16 页；用本 Skill 重放后两套门禁各 13 项通过、0 项失败。

### Dimension Map

主题对齐、可编辑性、交付质量、出稿效率四个维度，证据见 `skill-card.yaml`；尚未评分。

### Pricing Basis

See [`pricing-card.yaml`](pricing-card.yaml). 免费入口；出现外部用户案例或新增能力时复评。

### Distribution

免费渠道：`lovstudio` 自 2026-11-30 上线，首次验证于 0.1.0：详情页返回 HTTP 200，目录安装命令在隔离的项目目录里安装成功；`github` 源仓库为私有，公开镜像在 `lovstudio/skills`。付费渠道 `workbuddy`、`skillpay` 不在计划内。
