# 云盘迁移与项目瘦身

把暂时不用的项目先瘦身、再完整迁到已配置的云盘；云端逐项核对通过后才释放本机副本，最后按数据卷真实可用字节验收。外置盘迁移仍走 SKILL.md 的 Step 3 与 Step 5。

## 边界

- 只迁已完成、近期不编辑的项目。被进程打开、被其它应用引用或与保护路径重叠的目录不迁；释放前用 `lsof +D PROJECT` 确认没有进程占用。
- 只要同步或备份、本机副本仍要保留时，不走本流程。
- 远端名、归档位置、网关数据目录只进个人配置（`profile init --cloud-remote`），不写进 Skill 源码和报告示例。
- 不索取、不输入、不输出云盘密码或令牌；不运行 `rclone config show` 或 `rclone config dump`。需要登录时请用户自己在网关或 rclone 配置里完成。

## 1. 判定通道

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" resolve-cloud --required-gb REQUIRED_GB
```

- iCloud 配额不足（`icloud.usable=false`）时不考虑 iCloud。iCloud 通道（同卷移入 iCloud Drive 后由系统释放本地副本）尚未实测，只在没有其它通道且用户同意时小范围试用。
- `rclone_remotes[].endpoint.loopback=true` 表示该远端经本机网关访问（如 WebDAV 网关）；`listening=false` 表示网关未运行。
- 剩余空间：网关可用时用 `rclone about REMOTE:` 读取。经网关的 WebDAV 常读不到，读不到不阻塞，但计划和报告里要写明。
- 用户已有自带校验与取回命令的归档应用时，可以用它完成传输；分档、门禁和独立核对仍按本流程做。

## 2. 本机网关：按需启动，用完即停

- 先查端口：`lsof -nP -iTCP:PORT -sTCP:LISTEN`。网关已在运行就直接用，结束时也不要停它。
- 需要启动时去掉代理变量、只监听回环地址，并记下自己启动的 PID。带着代理变量启动，大文件上传会卡住：

```bash
env -u http_proxy -u https_proxy -u all_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
  GATEWAY_COMMAND >"$TASK_DIR/gateway.log" 2>&1 &
echo $! >"$TASK_DIR/gateway.pid"
```

- 用完只停自己启动的进程（`kill "$(cat "$TASK_DIR/gateway.pid")"`），再确认端口没有监听。不加登录项，不注册常驻服务。

## 3. 实测速率

估算前取得该云端的三项实测值：上传速率与回读速率（十进制 MB/s），以及每文件固定开销（秒）。已有可靠实测值时直接复用并注明来源。没有时用随机内容测，避免网盘按哈希秒传造成假速率：

```bash
P="$TASK_DIR/pace"; mkdir -p "$P/one" "$P/many"
head -c 64000000 /dev/urandom >"$P/one/probe.bin"
for i in $(seq 1 20); do head -c 2000 /dev/urandom >"$P/many/$i.bin"; done
time rclone copy "$P/one" REMOTE:ARCHIVE/.lov-pace-probe/one
time rclone copy REMOTE:ARCHIVE/.lov-pace-probe/one "$P/back"
time rclone copy "$P/many" REMOTE:ARCHIVE/.lov-pace-probe/many --transfers TRANSFERS
rclone purge REMOTE:ARCHIVE/.lov-pace-probe
```

- 上传速率 = 64 / 第一段秒数；回读速率 = 64 / 第二段秒数；每文件开销 = 第三段秒数 / 20。第三段的 `--transfers` 与正式上传一致。
- 测试目录是本次写入的，测完 `rclone purge` 删除，并用 `rclone lsf REMOTE:ARCHIVE` 确认不在了。

## 4. 五层分类

`tier-plan` 只读扫描项目一次，不跟随链接：

| 层 | 识别方式 | 处理 |
|---|---|---|
| 可重建 | `node_modules`、`.venv`、`target`、`.next`、`.turbo`、`dist`、`build`、`Caches`、`DerivedData` 等目录名；`models` 除外，可能是训练或购买的权重 | 任何一档都不上传；释放项目时随之删除，取回后重建 |
| 完全重复 | 先按大小分组，只对同大小文件算 SHA-256；默认 ≥1 MB，`.git` 内不计 | `dedupe-hardlink` 改为硬链接 |
| 迭代过程产物 | 同目录里有更新版本的 `name-vX`（目录，或 ≥1 MB 的文件）；`chunks`、`*-chunks`、`seg`、`segments`、`qc`、`discarded*` 目录 | `recommended` 起删除 |
| 当前版本工作集 | 同系列的最新版本 | 只有 `max` 删除 |
| 保留 | 其余一切：原始素材、交付物、工程文本、`.git`；名为 `deliverables`、`final`、`raw`、`originals`、`footage` 的目录整棵保留；`--keep` 指定的路径 | 任何一档都保留并上传 |

- 版本号前必须有分隔符：`mix-v0.3`、`podcast-v0.2b-video.mp4` 算，`env3.json` 不算。尾缀不同（`-video` 与 `-audio`、`.offgrid`）视为不同系列。
- 候选只是建议，展示给用户前逐项复核。原始素材和交付物没被自动保留时用 `--keep`；两个“版本”其实是不同素材（如两条录音 `take-v1`、`take-v2`）时同样用 `--keep`；漏掉的中间产物用 `--intermediate` 或 `--working` 补。重跑到清单与判断一致为止。
- 候选目录里含有保留路径时整体作废，列在 `dropped_candidates`；需要时逐项标记。
- 更可靠的来源是生成项目的流水线写出的产物角色清单（中间 / 当前 / 交付），据此传 `--keep`、`--intermediate`、`--working`。

## 5. 三档与耗时

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" tier-plan \
  --root PROJECT \
  --keep ORIGINALS_PATH --keep DELIVERABLES_PATH \
  --upload-mb-s UP --download-mb-s DOWN --file-seconds PER_FILE \
  --output TIER_PLAN_JSON
```

- `as_is`：不瘦身、连可重建目录一起原样上传，只作对照。
- `lean` 只去依赖与重复；`recommended` 再删迭代过程产物；`max` 再删当前版本工作集。
- 每档给出 `stage_paths`（要删除的顶层路径）、`delete_bytes`、`upload_bytes`、`upload_files`、`dedupe_bytes`、`file_heavy_dirs` 与 `estimate`。
- 耗时 = 字节 / 上传速率 + 字节 / 回读速率，保持原结构（`tree`）再加文件数 × 每文件开销。保持原结构可浏览、可续传，是默认方式；冷存储（`packed`，打包分卷）约快三成，但取回前不可浏览、中断要重来，尚未实测。
- rclone 按路径上传，硬链接各传一份；能识别硬链接的归档工具按 `hardlink_aware_upload_bytes` 计。

给用户的选项写明：每档删除哪些类别、多少字节、何时删除、永久删除后无法找回，以及上传量和两种存放方式各要多久。用户选定前不开始长传输。

## 6. 执行所选档

删除时机默认在选定后、上传前：这些内容不上传，留着只占空间，还会增加上传期间磁盘写满的风险。用户要保留撤销窗口时，改为云端核对通过后再回收。

```bash
# 预览，再按所选档同卷移入回滚区；输出就是暂存清单
python3 "$SKILL_DIR/scripts/disk_optimizer.py" stage-paths \
  --root PROJECT --plan TIER_PLAN_JSON --tier recommended \
  --rollback-root ROLLBACK_ROOT

python3 "$SKILL_DIR/scripts/disk_optimizer.py" stage-paths \
  --root PROJECT --plan TIER_PLAN_JSON --tier recommended \
  --rollback-root ROLLBACK_ROOT \
  --execute --confirm STAGE_APPROVED_PATHS --output STAGED_JSON

# 完全重复改为硬链接：替换前复核 SHA-256，用临时链接加原子重命名
python3 "$SKILL_DIR/scripts/disk_optimizer.py" dedupe-hardlink --root PROJECT
python3 "$SKILL_DIR/scripts/disk_optimizer.py" dedupe-hardlink --root PROJECT \
  --execute --confirm LINK_DUPLICATES
```

- 暂存清单与所选档核对一致后，按 SKILL.md Step 6 用 `purge-staged` 回收这些 `.cleanup` 项。
- `stage-paths` 拒绝 `--root` 之外、命中保护或被引用、互相包含或与回滚区不在同一卷的路径。
- 硬链接让多个路径共用一份内容，之后原地改写任一路径，其它路径会一起变；只用于不再原地修改的渲染、导出和素材副本。
- 每一步后用 `status` 读一次真实可用字节。并发写入持续吃掉空间时，先回收已批准的删除项；低于安全线就暂停上传并报告。

## 7. 上传与回读

重跑 `tier-plan` 确认数字没变，再在后台上传。整个进程用防睡眠包住，提醒用户接电、不合盖（`pmset -g batt` 查看电源）。`--exclude` 逐条取自 `rebuildable.rclone_excludes`：

```bash
caffeinate -i -m -s rclone copy PROJECT REMOTE:ARCHIVE/PROJECT_NAME \
  --links --create-empty-src-dirs \
  --exclude "/work/remotion/node_modules/**" \
  --transfers 2 --checkers 4 --retries 5 --low-level-retries 20 \
  --log-file "$TASK_DIR/rclone-copy.log" --log-level INFO --stats 1m
```

- 记下后台进程的 PID 和日志位置，完成后再验收。
- 中断后重跑同一命令即可续传，已传且一致的文件会跳过。
- 几个大文件同时经网关上传，可能返回成功却没有落盘。大文件多的目录用 `--transfers 1`，或在用户同意后为远端加一层分段（如 rclone chunker）；无论哪种，都以下一节的核对为准。
- 上传完成后逐文件下载比对，`--exclude` 与上传时相同：

```bash
rclone check PROJECT REMOTE:ARCHIVE/PROJECT_NAME --one-way --download --links \
  --exclude "/work/remotion/node_modules/**" \
  --combined "$TASK_DIR/rclone-check.txt"
```

## 8. 释放前独立核对与释放

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" verify-remote \
  --local PROJECT --remote REMOTE:ARCHIVE/PROJECT_NAME \
  --exclude-path work/remotion/node_modules \
  --output VERIFY_JSON
```

- 本机清单（排除未上传的可重建目录，取自 `rebuildable.exclude_paths`）与云端清单逐项比对。缺失 0、大小不符 0、`--marker` 指定的完成标记都在，`passed=true` 才能释放。
- 文件名按 Unicode NFC 比对；符号链接按 rclone `--links` 的 `.rclonelink` 形式核对；归档工具把大文件分段存放时，用 `--part-marker` 合计分段大小。
- 省略 `--listing` 时脚本自己运行 `rclone lsjson -R --files-only --links`；改传已保存的清单时，必须用同一条命令生成，否则能还原真实链接的后端会漏列链接。
- 通过后把核对报告上传为云端目录的完成标记，以后可以用 `--marker .lov-clean-mac-complete.json` 复验：

```bash
rclone copyto VERIFY_JSON REMOTE:ARCHIVE/PROJECT_NAME/.lov-clean-mac-complete.json
```

- 释放时，报告必须通过，且本机内容在核对后没有变化（按清单指纹复算）。项目被同卷移入回滚区，原路径留下 `已归档-如何取回.md` 与 `.lov-clean-mac-archived.json`：

```bash
python3 "$SKILL_DIR/scripts/disk_optimizer.py" stage-paths \
  --root PROJECT_PARENT --path PROJECT \
  --verified-report VERIFY_JSON --rollback-root ROLLBACK_ROOT

python3 "$SKILL_DIR/scripts/disk_optimizer.py" stage-paths \
  --root PROJECT_PARENT --path PROJECT \
  --verified-report VERIFY_JSON --rollback-root ROLLBACK_ROOT \
  --execute --confirm RELEASE_ARCHIVED
```

- 再用 `purge-staged` 回收该 `.cleanup` 项；用户要撤销窗口时可以晚些回收。
- 取回时运行说明里的 `rclone copy` 命令：它保留链接，不把云端的完成标记带回本机。确认内容完整后删除两份说明文件，再重建未上传的可重建目录。

## 9. 真实验收

- 瘦身后、释放后各运行一次 `status`，报告各阶段的真实可用字节；字面体积与真实增量的差额，用 APFS 克隆、硬链接或并发写入解释。
- 确认自己启动的网关、上传和防睡眠进程都已退出，端口没有监听。
- 报告云端位置、核对结果（文件数、字节、分段数、缺失 0、不符 0）、原路径的取回说明，以及未上传的可重建目录和重建方式（如用项目的包管理器重新安装依赖）。

## 失败与恢复

- 云端剩余空间读不到：不阻塞，但要说明；上传失败时源目录保持原样。
- 网关未运行（connection refused）：按第 2 节按需启动，用完即停。
- 上传中断：保持原结构时重跑同一命令续传，冷存储要从头重来；没有通过核对的云端目录不算归档。
- `verify-remote` 不通过：不释放本机副本；补传缺失或大小不符的文件后重新核对。
- 释放被拒绝（报告未通过、目录不一致、核对后有改动）：补传差异并重新核对，不要手动删除项目。
- `stage-paths` 拒绝某个路径：先确认它是否真的属于所选档，不放宽保护边界。
- Shell 差异：macOS 没有 `timeout`；zsh 对不匹配的 glob 直接报错，列路径改用 `find`。
