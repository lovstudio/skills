# Skill Group Composition

2026-12-07 检查了本机已安装与源码根目录里和“照片 / 人像 / Logo / 活动”相关的 Skill。

## Nearby Skills Inspected

| Skill | 路由合同 | 分类 | 结论 |
| --- | --- | --- | --- |
| `lov-professional-portrait` | 一张单人照 → 职业形象照，可去帽补发型 | not composed | 目标是一个人的一张照片，靠 AI 编辑；本 Skill 是一批多人现场照片，不改长相 |
| `lov-bw-portrait`、`lov-spectacular-ps` | 单人照重绘成头像或大片 | not composed | 都是重绘，和“保留真实现场”相反 |
| `lov-image-decorator` | 给一张图加说明底栏和 Logo | not composed | 加的是画面外的底栏；本 Skill 把 Logo 压在照片里，并保证全组一致 |
| `lov-video-moments` | 视频 → 挑选并调色的照片组 | optional upstream atom | 挑好的照片文件夹可以交给本 Skill 统一加 Logo |
| `lov-alltuu-album` | 喔图相册链接 → 本地原图文件夹 | optional upstream atom | 下载好的文件夹可以直接作为输入 |
| `lov-gen-logo`、`lov-find-logo` | 设计或查找 Logo | optional upstream atom | 用户没有 Logo 文件时使用；本 Skill 不设计 Logo |
| `lov-article-creator`、`lov-publish-feishu-doc` | 写文章、发文档 | optional downstream atom | 从成片目录挑配图 |

## Atomic Handoffs

```text
照片文件夹 + Logo 文件
        │  lov-event-photo（本 Skill）
        ▼
<版本目录>/  成片 JPG + 处理清单.csv
        │
        └─ 可选：写文章、发文档、分享相册，验收归下游
```

本 Skill 的验收只到“成片目录通过 verify，并且 Agent 看过总览和前后对比”。发到哪里、给谁看，
由用户和下游决定。

## Overlap Decisions

- 没有扩展 `lov-professional-portrait`：它允许改发型、去帽子，验收是“像不像本人”；本 Skill 的
  验收是“全组一致、原图不动、坏图不拖累”，放在一起会让两边的边界都变模糊。
- 没有扩展 `lov-image-decorator`：它一次处理一张图，也没有人脸处理。

## Composition Decision

**Single Skill。** 美颜和加 Logo 共用同一批照片、同一份设置和同一次验收，拆开会让用户看两遍照片、
存两遍 JPEG。上下游都是可选交接，不是隐藏依赖。
