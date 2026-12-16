# Skill Group Composition

## Nearby Skills Inspected

在源码和已安装目录核对过以下输入与交付方式。

- `lov-distill` 根据已解决的问题编写经验文档、维护索引。
- `lov-prompt-distiller` 把委托改成一条能再次执行的提示词。
- `lov-daily-post` 根据项目更新写日更文案。`baoyu-wechat-summary` 按群和时间范围生成群聊简报。
- `lov-output` 保存用户已经确认的原文并校验文件。`lov-kb-organize` 维护知识库结构和引用。
- `lov-branding-consistency` 检查受众、语境、重复和不该出现在成品里的过程描述。

## Atomic Handoffs

- 可选上游。用户选定的简报片段或经验文档可以作为输入。上游负责资料来源，写笔记不主动检索群聊或知识库。
- 核心。`lov-paragraph-note` 负责选择一件发现、证据核对和单段成文。声明的审校依赖只检查读者文案，不改原始数值或引文。
- 可选下游。仅当用户另有保存要求，才把定稿和指定位置交给 `lov-output`，由它负责落盘回读。

## Overlap Decisions

经验文档讲怎么再做一次，提示词讲怎么重新委托，笔记保留某件事为何值得记住。项目日更、群聊简报与知识库维护各有独立输入和用途，不合并路由。

## Composition Decision

Single Skill。选择主题、解释和核对都服务于同一段文字。无需独立模块或额外采集、存储服务。
