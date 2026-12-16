---
name: lov-media-creator
description: "Video Studio 旧调用入口。仅在用户明确输入 $lov-media-creator 时使用。"
license: Commercial
depends_on:
  - lov-video-studio
  - lov-branding-consistency
---

# Video Studio

将用户的完整请求交给同一安装目录内的 `lov-video-studio`。
先读取相邻目录 `lov-video-studio/SKILL.md`，以该目录为 `SKILL_DIR` 执行。
保留原素材、输出约束与授权范围。只执行一次。
