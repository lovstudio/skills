# Skill Group Composition

## Nearby Skills Inspected

| 能力 | 已有交付 | 分工 |
|---|---|---|
| lov-typeless-prompt | 清理口述、转写和改口并忠实重组 | 只需口述校订时使用 |
| lov-distill | 经验文档与知识索引 | 要保留过程与教训时使用 |
| lov-skill-distiller | 可创建 Skill 的蓝图 | 明确要求可安装能力时使用 |
| lov-distill-to-system | 项目或共享规则 | 需要持久化系统行为时使用 |
| lov-visual-clone | 视觉样本的风格与复刻指令 | 专门的美术拆解可先交给它 |
| lov-branding-consistency | 按受众和使用场景审校文字 | 保持原话、数据和技术标识符，核对可复制正文 |

## Atomic Handoffs

上游可提供整理后的口述、风格说明或经授权的原始材料。核心 lov-prompt-distiller 决定最终目标、必要约束、留白和输入前提，交付一条提示词。下游作者或智能体只在另有任务授权时执行它，独立验收其产物。无需安装特定下游技能。

## Overlap Decisions

整理转写只改表达。提示词提炼还要处理反复纠偏、已知结果造成的偏见、硬要求和可替代的做法。任务若要求分析原作品之外的领域事实，应让下游执行者去查证，不能把未经核实的结论写死。既不把提示词写入系统，也不默认创建新 Skill。

## Composition Decision

Single Skill。新建、重构、压缩和泛化共享同一个判断过程。输入可以是任何领域，验收对象始终是那一条文字。长度检查是本地辅助，无需独立模块。
