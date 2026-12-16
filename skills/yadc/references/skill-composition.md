# Skill Group Composition

## Nearby Skills Inspected

lov-clean-mac 接受释放目标和候选路径，负责可回滚处置及真实空间验收。lov-organize-storage 按用途搬迁和整理目录层级。YADC 接受本地路径，提供只读浏览和差量排行。

## Atomic Handoffs

Core atom is lov-yadc. No upstream input beyond a local directory. Optional downstream work may use a user-approved candidate list with lov-clean-mac after a separate request. That tool owns revalidation, consent, execution and net free-space verification.

## Overlap Decisions

只读视图与批处理扫描有交集。页面维护跳过项与跨层排序，不复刻迁移、物理清理或存储分类操作。lov-organize-storage is not composed.

## Composition Decision

Single Skill. The browser and scanner share one local index and one acceptance criterion. No external storage Skill is required.
