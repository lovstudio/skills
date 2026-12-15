# Agent 空间管家 · Agent Storage Butler

![Version](https://img.shields.io/badge/version-0.3.0-CC785C)

看看 Codex 和 Claude 里哪些文件最占空间。按图片、视频或文档筛选，从最大的文件看起。遇到同名视频，先预览画面，再核对来源。扫描在本机完成，默认只读。

Find the largest images, videos and documents in your local Codex and Claude workspaces. Preview a file and check its source before you decide what to keep. The gallery opens in read-only mode.

## 安装

```bash
npx lovstudio skills add agent-storage-butler -g -y
```

Python 3.9 及以上即可扫描和浏览。macOS 和 Linux 支持本机文件系统，主要在 macOS 验证。无需云端账号。macOS 可双击 `Agent Storage Butler.command` 打开只读图库。旧版 `Agent Media.command` 仍可使用。在 Claude Code 和 Codex 中使用 `lov-agent-storage-butler` 调用。

[产品与安装](https://lovstudio.ai/skills/agent-storage-butler) · [公开源码](https://github.com/lovstudio/skills/tree/main/skills/agent-storage-butler)

## Quick start

Ask your agent to “Open Agent Storage Butler and show me the largest videos in Claude and Codex.” You can also run the following commands from the Skill directory with Python 3.9 or later.

```bash
python3 -B scripts/agent_storage_butler.py gui --open
python3 -B scripts/agent_storage_butler.py scan --kind video --min-size 100MB --json
```

Choose **Videos** under **Type** and sort by **Largest first**. The gallery follows your browser language. Use the language switch or append `#lang=en` to the local URL for English. Keep this URL private. Press Ctrl+C in the terminal to stop the gallery.

## 从 Agent 使用

- “打开 Agent 空间管家，看看 Codex 和 Claude 里哪些视频最占空间。”
- “比较 100 MB 以上的文件，按内容找重复副本，先不要移动。”
- “只看 Claude 会话中的内嵌图片，告诉我它们在哪条记录里。”

## 直接运行

```bash
python3 -B scripts/agent_storage_butler.py scan --min-size 100MB --duplicates --json
python3 -B scripts/agent_storage_butler.py gui --duplicates
python3 -B scripts/agent_storage_butler.py gui --sessions --agent Claude
```

打开终端显示的本机地址。用右上角的语言按钮切换中英文，筛选和排序会保留。用 Ctrl+C 停止，临时预览会随正常退出清理。浏览器重新获得焦点时复核已有文件，点击「重新扫描」发现新文件或已放回的文件。不要公开本机地址或分享包含文件路径的清单。

默认扫描家目录下的 `Documents/Codex`、Codex 配置目录中的 `generated_images`、`visualizations`、`worktrees`，以及 macOS 的 `Library/Application Support/Claude/scratch-workspaces`。可用 `CODEX_HOME` 和 `CLAUDE_CONFIG_DIR` 指向其他配置目录。目录不存在时会计入扫描提示。

`--root Codex=目录`、`--root Claude=目录` 和 `--history Claude=目录` 可组合使用。指定目录会替换内置范围。默认不读聊天记录。`--sessions` 会在标准会话目录读取内嵌图片，可能耗时较长。支持常见 JSONL 中的图片数据 URI 和 base64 图片记录。单行超过 32 MiB 时跳过并计数。压缩日志需要 Python 3.14 的 zstd 模块或本机 zstd 命令。当前显示首条匹配记录。归档对话、无会话 ID 的素材可按源路径查找。

## 大文件管理

浏览和核对只需 Python 标准库。完整哈希只对同尺寸候选执行。重复副本统计只计额外文件，硬链接不重复计入，文件系统克隆或共享块可能使实际占用更小。默认不进入缓存、隐藏目录和依赖目录。用 `--all-files` 扩大类型范围，未知格式保持只读。

要启用移到废纸篓功能，可在独立 Python 环境中安装 Send2Trash。macOS 还会使用系统 lsof 检查占用。可选 FFmpeg 用于 MOV 封面与兼容预览，转码会消耗 CPU 与临时空间，保留首条可用音轨。缺少编码支持时可复制路径到本机播放器。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install Send2Trash
.venv/bin/python -B scripts/agent_storage_butler.py gui --allow-trash --duplicates
```

「多选」可跨页保留选择。先看完整路径再确认。文件已变化时重新核对。废纸篓功能受系统和卷支持情况限制。没有永久删除入口。

命令行使用 `scan` 返回的文件 ID，先运行 `review --id 文件编号`，需要时重复 `--id`。确认清单后使用相同范围和 ID 运行 `trash --confirm 核对码`，然后再次扫描。`--help` 列出全部参数。

## Profile 与验证

只读取 [共享 Profile](references/user-profile.md) 中配置的可选偏好。明确指定的 `--min-size` 优先于环境变量和已保存的阈值。新环境变量为 `AGENT_STORAGE_BUTLER_MIN_SIZE`。旧环境变量、原有大小偏好和 `scripts/agent_media.py` 入口仍可使用。示例中的目录不写入 Profile。

```bash
python3 -B -m unittest discover -s tests
python3 -B scripts/validate_skill.py .
```

结构校验需安装 PyYAML。测试使用临时目录，移动操作由本地测试替身执行。查看 [能力边界](skill-card.md)、[案例](cases/cases.json) 和 [相邻能力](references/skill-composition.md)。
