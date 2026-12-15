# Skill Group Composition

## Nearby Skills Inspected

- lov-clean-mac 诊断整机磁盘、缓存和构建产物，可单独接手更广的存储问题。
- lov-list-videos 按目录列视频，可输出媒体参数。它不管理会话内嵌图片。
- lov-search-file 通过对话线索定位特定文件，产出候选路径与证据。
- lov-read-codex-session 和 lov-read-claude-session 按记录查找对话上下文。
- lov-organize-storage 归类与迁移整个目录，超出当前清单范围。

## Atomic Handoffs

核心由 lov-agent-storage-butler 从限定目录生成带版本 ID 的文件清单，负责按内容比对和移后复查。可选上游是 lov-search-file 找到的用户确认目录。需要历史正文时，可按用户要求将记录路径交给对应 session 读取能力，后者独立负责会话解释。其它邻近能力不参与默认流程。

## Overlap Decisions

常规文件搜索或找单个视频可用现有能力。跨 Agent 的媒体预览、工作区与会话分账、同内容分组和可复核移动需要同一索引，单独搜索无法保持该状态。

## Composition Decision

Single Skill。CLI 和 GUI 共享扫描、文件身份校验和操作边界，无需串联独立技能。
