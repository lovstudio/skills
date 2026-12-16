# 流入巡检与发布即瘦身

一次性清理只处理已经存在的文件，治不了持续写入。磁盘要长期稳定，需要流出不少于流入，并留够余量。可用空间是水位，新写入的文件是流入，清理和移出是流出。本文件说明怎样量流入、怎样让流出跟着事件自动发生。

## 一次性清理为什么会反复失效

- 依赖、构建产物、`.venv` 和工具缓存删了会随下次构建或安装回来，反复手删只是在搬运同一份数据。
- 真正的增长源（内容项目、聊天应用、Agent 会话）往往没人管，或者属于保护范围。
- 工具报告的释放量和真实空间不一致：APFS 克隆、交换文件、系统更新快照都会让两者对不上。
- 移出通道比流入慢：云盘回读核对通常只有几 MB/s，一个视频项目一天就能写出十几 GB。

## 水位线

| 等级 | 默认条件 | 含义 |
|---|---|---|
| `healthy` | 可用 ≥ 100 GB | 不用处理 |
| `watch` | 50–100 GB | 下次巡检照常看增长前几名 |
| `alert` | 20–50 GB | 本周处理增长最快的来源 |
| `critical` | < 20 GB | 先做 Step 1–7 的一次性回收，再治来源 |

阈值用 `--healthy-gb`、`--alert-gb`、`--floor-gb` 调整；个人配置 `alert_free_gb` 保存常用的警戒线。写入量大的机器（视频、模型、多 worktree 并行构建）应把警戒线抬高，而不是压低。

## 流入巡检：`growth`

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" growth \
  --root "$HOME" --days 7 \
  --alert-gb ALERT_GB \
  --ledger "$HOME/.local/state/lov-clean-mac/growth.jsonl" \
  --output GROWTH_JSON
```

- 只读；唯一的写入是向 `--ledger` 追加一行水位读数。账本只记录时间、可用字节、写入量和前五个来源的路径与字节数。
- 退出码 `3` 表示低于警戒线，不是脚本崩溃。
- `recent_bytes` 是写入量上限：被改写的旧文件整份计入，APFS 克隆重复计入。净变化以 `drift` 为准：`drift.window.per_day_gb` 是 30 天窗口内的日均变化，`days_to_floor` 是按这个速度跌到底线还剩几天。
- `owners` 按来源汇总：`Library` 下取到应用自己的文件夹，其余取两层。`content_projects` 把同一个内容项目的写入合在一起，`largest_files` 给出具体文件。
- `unreadable` 非空说明有目录没计入。多半是隐私保护目录，需要给运行宿主开完全磁盘访问权限，或在报告里说明缺口。

### 来源与处理方式

| 来源特征 | 处理方式 |
|---|---|
| `rebuildable_bytes` 占比高 | 改构建方式：项目共用一套依赖环境；worktree 合并或归档时一起删 `target`；定期用工具自带命令清理（如 `cargo sweep`）。不要每周手删同一批目录 |
| 出现在 `content_projects` | 走下面的“发布即瘦身”，发布一段时间后再按 Step 5 / 5B 移出 |
| `app_managed: true` | 用应用内的存储管理清理，或关闭自动下载；脚本不碰应用数据 |
| Agent 会话目录 | 保留期由用户决定；只报告增速，问是否调整保留期或移到冷存储 |
| `protected: true` | 只报告，不处理 |
| 不在任何来源里，但 `drift` 下降 | 查交换文件、系统更新快照和被进程占用的已删除文件，见 SKILL.md 的 Failure Recovery |

## 发布即瘦身

内容项目最大的浪费在发布之后：中间渲染、旧版成片、依赖和 `.venv` 留在本机，没人再看。瘦身应该挂在“发布完成”这个事件上，而不是等满盘。

1. **找候选（只读）。**

   ```bash
   python3 "$SKILL_DIR/scripts/disk_optimizer.py" lifecycle \
     --root CONTENT_ROOT --idle-days 7 --output LIFECYCLE_JSON
   ```

   内容项目指同时有 `work` 和交付目录（`output(s)`、`deliverable(s)`、`final(s)`）的目录。`state` 的取值：
   - `active`：最近还在写；
   - `slim-candidate`：已闲置，且可瘦身量达到 `--min-reclaim-gb`；
   - `slim`：已闲置，可瘦身量已经很小；
   - `archived`：已迁到云盘，原路径只剩取回说明；
   - `protected`：命中保护边界。

   `reclaim_bytes` 等于可重建目录加上被同目录新版本取代的过程产物。会话工具常为每次对话建空的 `work` 和 `outputs` 目录，所以小于 `--min-project-gb`（默认 0.1 GB）的项目只计入 `summary.hidden_small`，不逐个列出。
2. **确认已发布。** 最后写入时间只是信号。以用户的确认或发布记录（如项目 ledger、发布回读）为准；没发布的项目不瘦身。
3. **分层。** `tier-plan --root PROJECT --keep PUBLISHED_DELIVERABLE ...`。`output(s)` 不会自动保留，已发布的各个版本必须用 `--keep` 指明，否则旧版成片会被当成过程产物。
4. **让用户选档。** 发布后的默认推荐是 `recommended` 加依赖：删除过程产物与可重建目录，保留成片、原始素材和工程文本。写明删除类别、字节数、回收后不可找回，以及依赖的重建方式（`npm install`、`pnpm install`、`uv sync` 等）。
5. **执行。** `stage-paths --root PROJECT --plan TIER_PLAN_JSON --tier recommended --with-rebuildable` 先预览，再加 `--execute --confirm STAGE_APPROVED_PATHS`；按 SKILL.md Step 6 回收。用户要保留撤销窗口时，回收推迟到约定日期。
6. **回读。** 读 `status`，报告真实增量与字面删除量的差额。

## 节奏

- 每周一次：`growth` 加 `lifecycle`，汇报水位等级、趋势、增长前五名和瘦身候选。
- 低于警戒线时按顺序处理：发布即瘦身 → 构建方式治理 → 应用内清理 → 冷存储迁移。
- 定时运行由宿主的调度能力完成，只有用户同意后才创建。无人值守时只运行只读命令并汇报；暂存、回收、迁移都等用户在会话里确认。
