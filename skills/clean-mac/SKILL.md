---
name: lov-clean-mac
description: >
  Use when freeing Mac storage, finding what keeps refilling the disk, slimming
  published projects, archiving to an external or cloud drive, or mentioning
  legacy `lov-macos-disk-optimizer`.
license: MIT
compatibility: "macOS; Python 3.8+; rsync; diskutil; direct filesystem access for exact rollback-item purging; rclone only for the cloud channel."
allowed-tools:
  - Bash
  - Read
  - AskUserQuestion
metadata:
  author: contributors
  version: "0.8.0"
  tags:
    - macos
    - disk-cleanup
    - cold-storage
    - cloud-migration
    - storage-optimization
    - growth-monitoring
  dependencies: []
---

# Mac 清理助手 · Mac Cleaner

在保护用户资料、活跃项目与原有路径的前提下，将 Mac 的真实可用空间提升到指定目标。先只读盘点与生成计划，再对明确候选执行可回滚清理或冷存储迁移，最终以系统数据卷的真实字节数验收。

一次性回收治不了持续写入。因此本 Skill 还做定期流入巡检，找出谁在持续写入；并在内容项目发布后立即瘦身，让流出跟着事件发生，而不是等到满盘。

## Triggers

### Activate when

- 用户说“帮我清出至少 200GB”“智能清理一下 Mac 磁盘”或“把暂时不用的重要资料迁移到外置盘”。
- 用户提供 Mole、DaisyDisk、Finder 储存空间或 `du` 扫描结果，希望直接分析并执行安全优化。
- 用户说 “optimize my Mac disk space”, “free TARGET_GB on macOS”, or “archive inactive files to an external drive”。
- 用户说“把这个项目瘦身后迁到云盘、删掉本地释放空间”，或 “archive this project to my cloud drive and free up local space”。
- 用户说“磁盘清了又满”“看看最近是什么在涨”“做一次磁盘巡检”，或 “what keeps filling my disk”。
- 用户说“这个视频发布了，帮我瘦身”“把发完的项目清一下”，或 “slim the projects I already published”。

### Do not activate when

- 用户要诊断 SMART 告警、坏道、文件系统损坏或恢复误删文件；交给存储健康或数据恢复能力。
- 用户要抹盘、重新分区、格式化系统卷或迁移整个 macOS 安装；交给磁盘管理流程。
- 用户只要管理云端配额，或目标系统不是 macOS。
- 用户只要同步或备份，本机副本仍要保留；交给备份或同步工具。
- 用户只问某个文件是否重要但没有容量优化目标；先回答该文件用途，不启动整盘工作流。

## User Configuration

此 Skill 可保存默认目标容量、安全余量、归档卷、云端位置、清理策略和保护路径。严格按 [用户配置](references/user-config.md) 解析；显式请求和 CLI 参数始终优先，不把任何个人路径写入 Skill 源码。

## Required Resources

- `$SKILL_DIR/scripts/disk_optimizer.py`
- `$SKILL_DIR/references/safety-and-classification.md`
- `$SKILL_DIR/references/user-config.md`
- `$SKILL_DIR/references/cloud-migration.md`
- `$SKILL_DIR/references/growth-and-lifecycle.md`

## Workflow (MANDATORY)

### Step 0: 解析目标与边界

先判断请求类型：

- 要腾出一定空间：走 Step 1–7；
- 问“为什么总是满”或要定期巡检：走 Step 8；
- 说某个项目已发布要瘦身：走 Step 5C。

三种情况都遵守下列边界：

1. 解析 `TARGET_FREE_GB`，默认按十进制 GB 理解；若用户只说“多留一点”，先读取当前空间并给出带 15 GB 余量的合理目标。
2. 解析可选 `ARCHIVE_VOLUME` 或 `CLOUD_REMOTE`、`PROTECTED_PATHS`、清理策略和是否保持原路径链接。
3. 关键目标或边界缺失时，使用 `AskUserQuestion` 只询问一个会改变执行计划的聚焦问题。
4. 把人物、项目背景、目录别名和“为什么暂时不用”等信息视为内部判断线索，默认不写入最终报告。
5. 任何修改前阅读 [安全与分类](references/safety-and-classification.md)。
6. `~/Library/Application Support/Screen Studio/Screen Studio Recordings` 是内置保护工作区；其本身、后代及能整体包含它的父目录都不得清理或迁移，不能被策略或执行确认覆盖。
7. 被其它应用加载的目录同样不可清理或迁移：插件宿主、浏览器未打包扩展和全局链接命令指向的路径在扫描时自动识别为 `in-use`，按保护边界处理。

### Step 1: 建立真实容量基线

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" status
```

- 以 `/System/Volumes/Data` 的真实可用字节数为完成口径。
- 计算 `TARGET_FREE_GB + BUFFER_GB - 当前可用空间`。
- 目标已达到时仍检查是否有明确的低风险优化诉求；不要为了“清理感”扩大范围。

### Step 2: 只读盘点并生成最小计划

只扫描与当前任务相关的根目录。将运行时路径写入任务临时目录，不写回 Skill 源码。

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" inventory \
  --root ROOT_A --root ROOT_B \
  --protected PROTECTED_PATH \
  --min-gb 0.5 \
  --output INVENTORY_JSON

python3 "$SKILL_DIR/scripts/disk_optimizer.py" plan \
  --inventory INVENTORY_JSON \
  --target-free-gb TARGET_FREE_GB \
  --buffer-gb BUFFER_GB \
  --output PLAN_JSON
```

计划优先级固定为：

1. 官方清理命令可重建的缓存、模拟器、依赖与构建产物；
2. 明确低频且重要的资料迁移到冷存储；
3. 其他大目录只进入人工复核；
4. 保护数据永不进入执行计划。

修改日期只作信号，不能单独证明目录闲置。访问日期同样只作信号：一次全盘备份或迁移会把大批文件的访问时间刷新到同一天，`recently-accessed` 因此只降级为人工复核，不作为保留或删除的单独依据。不同目录中包含同一构建产物时，不重复计算释放量。

### Step 3: 预检外置归档卷

需要迁移时先执行：

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" preflight-volume \
  --archive-root ARCHIVE_ROOT \
  --required-gb REQUIRED_GB
```

- 确认卷已挂载、可写、剩余空间充足，源与目标不在同一卷。
- 使用按内容来源稳定组织的目录，如 `cold-storage/projects`、`cold-storage/media`；日期只进入日志，不作为主目录层级。
- 目标已存在时停止覆盖，先判断它是正式归档还是不完整副本。

### Step 4: 执行可重建清理

优先调用工具自身的清理命令，例如 npm、Homebrew、CocoaPods、Xcode 或模拟器命令。没有专用命令时，对白名单内的明确目录使用两阶段清理：

```bash
# 先预览
python3 "$SKILL_DIR/scripts/disk_optimizer.py" stage-cleanup \
  --path REBUILDABLE_PATH

# 明确执行，只移入回滚区，不清空废纸篓
python3 "$SKILL_DIR/scripts/disk_optimizer.py" stage-cleanup \
  --path REBUILDABLE_PATH \
  --execute --confirm STAGE_REBUILDABLES
```

禁止向脚本传入用户目录、磁盘根目录、Git 历史、照片库、消息、邮件、Agent 会话或额外保护路径。多路径执行时让脚本完成全部预检；任一路径发生权限或锁定错误时，脚本应回滚本轮已经移动的路径并返回结构化错误。

应用托管的活跃工作区不是缓存。即使候选名为 `Caches`、`build` 或其他白名单名称，只要位于内置/显式保护路径中，或其父目录会整体包含受保护内容，脚本都必须拒绝执行。

被引用的构建产物同样不是缓存。`dist`、`build` 一旦成为 Obsidian 插件、浏览器未打包扩展、VS Code 扩展或 `npm link` 的目标，删除它等于卸载那个集成，而不是删除可重建副本；脚本对这类候选直接拒绝 `stage-cleanup` 与 `migrate`。

### Step 5: 事务式迁移重要低频资料

每个候选独立执行“复制 → 校验 → 源进入本机回滚区 → 原路径链接 → 记录日志”：

```bash
# 先预览
python3 "$SKILL_DIR/scripts/disk_optimizer.py" migrate \
  --source SOURCE_PATH \
  --archive-root ARCHIVE_ROOT \
  --protected PROTECTED_PATH \
  --category media

# 用户已要求直接执行时，确认字符串必须等于规范化源路径
python3 "$SKILL_DIR/scripts/disk_optimizer.py" migrate \
  --source SOURCE_PATH \
  --archive-root ARCHIVE_ROOT \
  --category media \
  --verify metadata \
  --execute --confirm-source NORMALIZED_SOURCE_PATH
```

- 高价值小型资料使用 `--verify checksum`；大型媒体可使用完整相对路径、文件数和字节数校验。
- 复制中出现动态文件、权限、资源分支或目标冲突时，停止该候选并保留源目录；换一个稳定候选补足容量。
- 代码与普通数据默认不复制资源分支；只有确认应用包依赖扩展属性时使用 `--preserve-xattrs`。
- 外置卷断开时符号链接暂时不可用，最终报告必须说明这一点。
- `migrate` 必须与 `stage-cleanup` 使用相同的内置和 `--protected` 边界；保护工作区不能通过迁移绕过。

### Step 5B: 项目瘦身后迁到云盘

没有外置盘、或用户指定云盘时，对单个已完成的项目按“判定通道 → 分档 → 用户选档 → 瘦身 → 上传 → 独立核对 → 释放”执行。命令细节、网关与传输参数见 [云盘迁移](references/cloud-migration.md)。

1. **判定通道（只读）。** `resolve-cloud` 列出 iCloud 剩余配额和已配置的 rclone 远端（类型、是否经本机网关、网关是否在监听），不读取也不输出凭据。网关按需启动、只监听回环、去掉代理变量、用完即停；不索取、不经手云盘密码。没有可用通道就停下说明。
2. **分层与三档（只读）。**

   ```bash
   python3 "$SKILL_DIR/scripts/disk_optimizer.py" tier-plan \
     --root PROJECT --keep ORIGINALS_PATH --keep DELIVERABLES_PATH \
     --upload-mb-s UP --download-mb-s DOWN --file-seconds PER_FILE \
     --output TIER_PLAN_JSON
   ```

   五层依次是可重建（不上传）、完全重复（改硬链接）、迭代过程产物、当前版本工作集、保留层（原始素材、交付物、工程文本）。候选只按目录名和同目录版本号识别：逐项复核，用 `--keep`、`--intermediate`、`--working` 修正后重跑。速率用该云端的实测值，不用猜测值。
3. **让用户选档。** `lean` 只去依赖与重复，`recommended` 再删迭代过程产物，`max` 再删当前版本工作集。每档写明删除类别、字节数、删除时机、永久删除后无法找回、上传量，以及保持原结构与冷存储各要多久。用户选定前不开始长传输。
4. **执行所选档。** 默认在选定后、上传前删除：`stage-paths --root PROJECT --plan TIER_PLAN_JSON --tier TIER` 先预览，再加 `--execute --confirm STAGE_APPROVED_PATHS` 同卷移入回滚区，核对暂存清单与所选档一致后按 Step 6 回收；`dedupe-hardlink --root PROJECT` 预览后加 `--execute --confirm LINK_DUPLICATES`。用户要撤销窗口时，回收改到释放之后。
5. **上传。** 重跑 `tier-plan` 确认数字，后台运行带防睡眠的 `rclone copy`（保留链接、排除可重建目录），完成后用 `rclone check --download --one-way` 逐文件回读。提醒用户接电、不合盖。
6. **释放前独立核对。** `verify-remote` 缺失 0、大小不符 0 才能释放。释放用 `stage-paths --root PROJECT_PARENT --path PROJECT --verified-report VERIFY_JSON`，预览后加 `--execute --confirm RELEASE_ARCHIVED`；脚本复算本机清单指纹，原路径只留取回说明，再按 Step 6 回收。
7. **真实验收。** 瘦身后、释放后分别读 `status`；确认自己启动的网关、上传与防睡眠进程都已退出；报告云端位置、核对结果、实际释放量与字面体积的差额，以及未上传的可重建目录和重建方式。

### Step 5C: 发布即瘦身

内容项目发布后立刻删掉过程产物与依赖，不等满盘。完整步骤、`lifecycle` 状态含义和确认要点见 [流入巡检与发布即瘦身](references/growth-and-lifecycle.md)，执行前读到 EOF。

1. 用户点名项目时直接从第 2 步开始；否则 `lifecycle --root CONTENT_ROOT` 列出 `slim-candidate`。`CONTENT_ROOT` 取请求或个人配置 `content_roots`。
2. 以用户确认或发布记录判断是否已发布；修改时间只作信号。
3. `tier-plan --root PROJECT --keep PUBLISHED_DELIVERABLE ...`：`output(s)` 不自动保留，已发布的每个版本都要 `--keep`。
4. 让用户选档，默认推荐 `recommended` 加依赖；写明删除类别、字节数、回收后不可找回，以及依赖的重建方式。
5. `stage-paths --root PROJECT --plan TIER_PLAN_JSON --tier recommended --with-rebuildable` 先预览，再加 `--execute --confirm STAGE_APPROVED_PATHS`，按 Step 6 回收；最后读 `status` 回读真实增量。

### Step 6: 精确回收本轮回滚项

回滚区里有两类本 Skill 生成的项目：`stage-cleanup` 与 `stage-paths` 产生的 `<parent>-<name>.cleanup`，以及 `migrate` 把源目录移入回滚区后的 `<name>.migrated`。后者就是原始数据，只有迁移日志能证明归档副本仍然可达时才可回收。

清理前确认所有迁移写入结束。回收 `.migrated` 项前先完成一次归档卷卸载与重新挂载，确认迁移链接仍然有效，再保持归档卷挂载完成回收；脚本要读取 `ARCHIVE_ROOT/.lov-disk-optimizer-journal.jsonl` 并检查归档目标。不要调用 Finder 的批量 `delete`、`empty trash` 或自动重试；锁定或系统保护项目会触发模态确认框，重复提交会造成弹窗风暴。

`ROLLBACK_ROOT` 必须与 `migrate` / `stage-cleanup` / `stage-paths` 使用的 `--rollback-root` 相同，可以是 `$HOME/.Trash`，也可以是其子目录（如 `$HOME/.Trash/lov-clean-mac-YYYYMMDD-migrations`）。先列出该目录下的回滚项：

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" list-staged \
  --rollback-root ROLLBACK_ROOT \
  --archive-root ARCHIVE_ROOT \
  --output STAGED_JSON
```

- `.migrated` 项仅在同时满足以下条件时为 `pending`：迁移日志中有对应 `migrated` 记录；原路径仍是符号链接并解析到记录的归档目标；归档目标存在且类型一致。
- 任一条件不成立时状态为 `blocked`，`reason` 说明原因（如未传 `--archive-root`、归档卷未挂载、链接被改写）；`blocked` 项不计入 `total_gb`，也不得传给 `purge-staged`，先按原因修复。

只把 `STAGED_JSON` 中状态为 `pending` 的顶层路径传给预览命令：

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" purge-staged \
  --path ROLLBACK_ITEM \
  --rollback-root ROLLBACK_ROOT \
  --archive-root ARCHIVE_ROOT \
  --output PURGE_PLAN_JSON
```

核对路径、大小、项目数量以及每个 `.migrated` 项的 `migration.source` → `migration.destination` 映射后，使用显式确认执行：

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" purge-staged \
  --path ROLLBACK_ITEM \
  --rollback-root ROLLBACK_ROOT \
  --archive-root ARCHIVE_ROOT \
  --execute --confirm PURGE_STAGED \
  --output PURGE_RESULT_JSON
```

该命令只删除显式 `.cleanup` 项和通过日志验证的 `.migrated` 项；任一 `.migrated` 项验证失败时整条命令拒绝执行、不删除任何项目，删除每个 `.migrated` 项前还会再验证一次。它保留用户原有废纸篓内容，不跟随符号链接，不重试失败项，并输出每个项目的 `purged`、`already-absent` 或 `error` 状态。发生错误时停止并保留剩余回滚项。完成后验证迁移链接和真实容量。

### Step 7: 真实验收与最小补充

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" verify \
  --target-free-gb TARGET_FREE_GB \
  --buffer-gb BUFFER_GB \
  --link MIGRATED_SOURCE_PATH
```

- `passed=true`、容量达到 `TARGET_FREE_GB + BUFFER_GB`、所有迁移链接重新挂载后有效，三项同时成立才算完成。
- 若只差少量空间，仅追加最小必要的可重建构建产物；不要扩大到照片、会话、浏览器资料或活跃源码。
- 最终报告列出：清理前后容量、实际释放量、迁移映射、已清理类别、保留项、重建代价、断盘影响和未解决异常。

### Step 8: 流入巡检

量谁在持续写入，并把每个来源交给对应的处理方式。命令说明、水位线、来源处理表和节奏见 [流入巡检与发布即瘦身](references/growth-and-lifecycle.md)，执行前读到 EOF。

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" growth \
  --root "$HOME" --days 7 --alert-gb ALERT_GB \
  --ledger "$HOME/.local/state/lov-clean-mac/growth.jsonl" \
  --output GROWTH_JSON

python3 "$SKILL_DIR/scripts/disk_optimizer.py" lifecycle \
  --root CONTENT_ROOT --output LIFECYCLE_JSON
```

- 两条命令都只读；`growth` 只向账本追加一行读数。`ALERT_GB` 取请求或个人配置 `alert_free_gb`，默认 50。
- 报告依次写：
  - 水位等级；
  - `drift` 给出的日均变化和距底线天数；
  - 写入前五的来源，以及各自的可重建占比和处理方式；
  - 瘦身候选及可回收量；
  - 未计入的目录。
- 不在巡检里删除或迁移。用户选定来源后，转 Step 4、5、5B 或 5C 执行。
- 用户要求定期巡检时，经用户同意后用宿主的调度能力创建定时任务。定时任务只运行上面的只读命令并汇报，暂存、回收和迁移仍等用户在会话里确认。

## Failure Recovery

- 动态文件或复制失败：源目录保持原状；将不完整目标移出正式归档树后再决定重试。
- Screen Studio 保存报告 `can't be recovered`：停止对其录制工作区的所有清理/迁移，先核对报错路径、工作区目录和回滚项；不要因为媒体文件仍存在就判定工程状态完整。
- 校验差异：不移动源目录、不建立链接；重新同步差异并复验。
- 清理后空间不增长：检查本机废纸篓、APFS 快照和仍被进程占用的文件，再读取真实数据卷容量。
- Finder 出现删除确认框：立即停止调用 Finder 的自动化进程，读取 `list-staged`，改用 `purge-staged` 的显式路径模式；不要重复提交同一批删除。
- `purge-staged` 返回 `partial-failure`：保留错误项目和结构化结果，逐项复核权限或占用状态后再由用户发起新的显式操作。
- `.migrated` 项为 `blocked` 或 `purge-staged` 拒绝：不要手动删除回滚副本；按 `reason` 挂载归档卷、修复链接或补传正确的 `--archive-root`，重新 `list-staged` 通过后再回收。
- 迁移到 ExFAT/FAT 卷时目标端出现成批 `._*` 文件：这是卷不支持原生扩展属性时生成的 AppleDouble 伴随文件（macOS 会给受来源追踪的应用写出的文件附加 `com.apple.provenance`）；校验只忽略与源文件成对的 `._name`，结果里的 `ignored_appledouble` 记录数量。ExFAT 也不能保存符号链接，源目录含链接时 `rsync` 会失败，先移除可重建的链接或换一个候选。
- 迁移校验报告同名文件同时出现在 `missing` 与 `extra`：这是 Unicode 规范化差异（HFS+ 以 NFD 存储文件名）；当前版本按 NFC 比对，若仍出现则说明两侧确有不同文件或规范化后重名，逐项核对而不是跳过校验。
- 重新挂载后链接失效：核对卷名和归档位置；回滚副本清空前优先修复链接。
- 执行脚本返回退出码 `3`：表示目标或候选不足，不是脚本崩溃；继续最小补充或报告差额。`growth` 返回 `3` 表示可用空间低于警戒线。
- `growth` 的 `unreadable` 非空：隐私保护或无权限目录没有计入；说明缺口，或请用户给运行宿主开完全磁盘访问权限，不要改用提权命令绕过。
- 刚清理完可用空间又快速回落：读 `growth --days 1`，看是内容项目、应用数据还是可重建目录回填，再按来源处理表治理，不再重复同一批清理。
- 云端核对不通过或释放被拒绝：不释放本机副本，也不手动删除项目；补传差异后重跑 `verify-remote`。
- 瘦身或上传期间可用空间持续下降（其它进程并发写入）：先回收已批准的删除项；低于安全线时暂停上传并报告。
- 网关未运行、或带着代理变量启动导致大文件卡住：按 [云盘迁移](references/cloud-migration.md) 的网关一节处理，用完只停自己启动的进程。

## Dependencies

- macOS
- Python 3.8+
- `rsync`
- `diskutil` 用于归档卷挂载与回读；回滚项回收使用 Python 直接文件系统操作，不调用 Finder
- `rclone`（仅云盘通道）

## Runtime context

运行前读取同目录 `skill.yaml`，由宿主的 `skill-runtime` 按“当前请求、项目上下文、个人配置、品牌 Profile、安全默认值”的顺序注入，只使用 manifest 声明的字段。

- 缺少 `required: true` 字段时，按 `questions` 向用户提出一个聚焦问题；回答只用于本次运行，除非用户明确要求保存。
- Profile 只用于公开品牌事实；个人配置只用于决策，不自动写入产物或源码。
- 调试报错提供可复制的 `context_id`、字段路径和来源，不输出秘密、完整私人路径或原始内容。

## Runtime context (shared)

运行前读取本 Skill 包的 `skill.yaml`，由宿主提供 `skill-runtime/v1` 上下文。字段解析顺序为：当前请求、项目上下文、个人 Preferences、品牌 Profile、通用默认值。

- 只使用 Manifest 声明的字段；Profile 保存公开品牌事实，Preferences 保存个人工作偏好。
- `required: true` 字段缺失时，按 Manifest 的问题配置向用户提出一个聚焦问题；用户明确同意后再保存回答。
- 报错提供可复制的 `context_id`、字段路径与来源，诊断内容避开秘密、完整私人路径和原始配置。
