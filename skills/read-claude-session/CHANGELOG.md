# Changelog

## 0.1.1

- 读写被宿主沙箱拒绝时输出带路径的错误提示和处理建议，不再抛出 Python traceback。
- 在 Codex CLI 的 `:workspace` 沙箱策略下验证：可读取 Claude 记录与桌面元数据，并把 `--out` 写到工作目录。

## 0.1.0

- 首个版本：交接模式生成当前会话的 `claude://` 链接与交接语；读取模式接受链接、`local_` ID、
  CLI UUID、会话标题或 jsonl 路径，经桌面元数据读回全部记录段与子代理记录。
- 输出摘要、`--full` 精简 Markdown 或 JSON；默认截断工具输出、隐去常见密钥格式；`--out`
  不写 Claude 数据目录、不覆盖已有文件。
- 增加 `scripts/test_read_claude_session.py` 回归测试。
