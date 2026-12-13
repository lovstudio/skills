# Claude 会话交接 · Claude Session Handoff

![Version](https://img.shields.io/badge/version-0.1.1-CC785C)

把本机 Claude Code 会话的全过程交给 Codex 等其它 Agent：在 Claude 会话里生成 `claude://`
交接链接，在另一边凭链接、侧边栏标题或 ID 读回摘要与精简全文。

## 安装

```bash
npx lovstudio skills add read-claude-session -g -y
```

本地源码安装（在本仓库根目录执行）：

```bash
export SKILL_SOURCE_DIR="$(pwd)"
mkdir -p "${LOVSTUDIO_SKILLS_INSTALL_DIR:?请设置本地 Skills 目录}"
ln -s "$SKILL_SOURCE_DIR" "$LOVSTUDIO_SKILLS_INSTALL_DIR/lov-read-claude-session"
```

## 使用

在 Claude 会话里：“把这个会话交给 Codex”。得到类似下面的交接语，粘贴给 Codex：

```text
用 lov-read-claude-session 读取这个 Claude 会话：claude://claude.ai/epitaxy/local_<uuid>
```

在 Codex 里：“读一下 Claude 里叫《某某》的会话”，或直接粘贴上面的交接语。

脚本也可以单独运行：

```bash
python3 scripts/read_claude_session.py --link                      # 当前会话的交接链接
python3 scripts/read_claude_session.py '<链接|local_ID|UUID|标题|路径>'  # 摘要
python3 scripts/read_claude_session.py '<target>' --full --out work/claude-session.md
python3 scripts/read_claude_session.py --list '关键词'               # 按标题找会话
```

- 一个桌面会话可能对应多份记录（重启、回退），都会按顺序读回；压缩前的内容也在其中。
- `--full` 默认把每段工具输入或输出截断到 2000 字符（`--clip`），省略思考过程、注入的系统
  提示和内部记录，并隐去常见密钥格式（`--no-redact` 关闭）。
- 只读；`--out` 不写进 Claude 数据目录，也不覆盖已有文件（除非 `--force`）。

## 用户 Profile（跨 session）

`skill.yaml` 声明 `user-profile/v1`。只保存用户直接说出的长期偏好（如默认截断长度、输出目录），
不保存链接、会话 ID 或记录内容。详见 [`references/user-profile.md`](references/user-profile.md)。

## 原子组合

上游可用 `lov-search-chat` 找到会话，下游可交给 `lov-share-session` 公开分享；统计费用用
`lov-claude-session-stat`。详见 [`references/skill-composition.md`](references/skill-composition.md)。

## 可信度卡与用户案例

- `skill-card.yaml` / `skill-card.md`：用途、风险、输出与维度地图。
- `cases/cases.json`：真实的 Input → Prompt → Output 案例。
- `pricing-card.yaml`：免费，写明价值锚点、边界与复评条件。

## 质量门

```bash
python3 scripts/test_read_claude_session.py
python3 scripts/validate_skill.py .
```

## 依赖

- Python 3.9+（脚本只用标准库）
- PyYAML（仅 `validate_skill.py` 需要）

## License

MIT
