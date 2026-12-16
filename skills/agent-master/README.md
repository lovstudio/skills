# Agent Master

![Version](https://img.shields.io/badge/version-0.1.1-CC785C)

在同一个入口检查 Codex 的 Skill 选择列表和 Agent 工作区的存储占用。查重默认只给出数量和重名项。要找大文件时，Agent Master 调用旗下的 [Agent Storage Butler · Agent 空间管家](https://lovstudio.ai/skills/agent-storage-butler)，保留它的独立安装和图形界面。

Check Codex for conflicting skill names. Find large files in Claude and Codex with Agent Storage Butler. All scans run locally.

## 安装

```sh
npx lovstudio skills add agent-master -g -y
```

只给当前项目安装时，使用 `npx lovstudio skills add agent-master --project -y`。Agent Master 优先使用同一安装目录中的 Agent Storage Butler。

安装后可直接询问 Agent。

- `$lov-agent-master 帮我看当前项目的 Codex 列表里哪些 Skill 重名。`
- `$lov-agent-master 查一下 Claude 里超过 100 MB 的视频，列出最大的十个。`
- `$lov-agent-master 打开 Agent 空间管家的只读图库。`

在本目录运行以下命令也能获得相同结果。需要 Python 3.9 或更高版本。查重使用支持 app-server 的本机 Codex。仅在项目和配置可信时运行。

```sh
python3 -B scripts/agent_master.py skills
python3 -B scripts/agent_master.py storage scan --agent Claude --kind video --min-size 100MB --limit 10
python3 -B scripts/agent_master.py storage gui
```

查重按启用的调用名统计。两个不同的名字可能指向同一产品。使用 `--paths` 只列出重名项的来源。桌面与终端版本不同时，用 `--codex` 指定对应的可信程序。发现异常时会返回非零状态。

空间管家仍可用 `npx lovstudio skills add agent-storage-butler -g -y` 单独安装。自定义安装路径可传入 `storage scan --butler-root 目录`。只在本机查看清单，避免分享包含路径或预览的结果。文件大小不等于可释放的磁盘空间。

[使用边界](SKILL.md) · [案例](cases/cases.json) · [Skill Card](skill-card.md) · [MIT](LICENSE)
