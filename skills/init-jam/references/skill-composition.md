# Skill Group Composition

## Nearby Skills Inspected

官方 openagents-jam 将当前会话转为审核草稿。lov-kb-organize 清理索引和引用。lov-share-session 提供静态会话分享。lov-branding-consistency 审校面向读者的文案。

## Atomic Handoffs

可选上游 lov-kb-organize 交付获准使用的资料索引，它只验收引用。核心 lov-init-jam 根据资料和预期范围生成知识稿及话题，调用 lov-branding-consistency 检查访客用语，再交给 OpenAgents 官方流程审核。发布后由 lov-init-jam 回读访客状态。下游可以使用验证过的访客地址，不自动外发。

## Overlap Decisions

会话分享没有持续问答。官方接口保留审核权，本流程补上多来源提炼、分阶段验收与回归。它不修改上游资料或消息历史。

## Composition Decision

Single Skill。初建、维护和验证共享一份计划及同一套访客验收条件，命令行只负责可复核的操作。
