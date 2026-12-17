# 万能微信秘钥 · Universal WeChat Key

![Version](https://img.shields.io/badge/version-0.7.1-CC785C)

在本机查找微信会话，用 WDB Page 筛选待回私聊、选择消息和起草回复，核对后自行发送。

## 免费安装

    npx lovstudio skills add wdb-cli -g -y

安装后，在本地 Agent 中输入 `$lov-wdb-cli` 并说明你的需求。

## WDB Page

在 Skill 目录运行 `python3 scripts/wdb_cli.py page`，打开返回的 `data.url`。可在 Codex 侧栏使用，宽窗口会并排显示会话和消息。重复启动会复用同一服务。

- 「最近」先列微信里有可见会话记录的置顶聊天，再列最近 160 个普通会话。点击「收起置顶聊天」可折叠整组，点击顶部的置顶数量可展开。页面只同步微信的置顶状态，置顶或取消置顶请在微信中操作。
- 搜索名称或最近消息、筛选会话类型、查看待回、未读或草稿时，收起的置顶聊天也能匹配。**待回**只列已确认由对方最后发言、且本页未处理的私聊。未读数来自微信。标为已处理仅对本页生效，收到新消息后重置。
- 打开会话，查看最近 60 条记录和引用。可查找已加载的文字、加载更早记录至 300 条。图片、语音和视频以类型占位。
- 点消息或从三点菜单进入多选，最多选 30 条。在宿主里说“帮我回选中的消息”，或直接写草稿。用「复制回复」或 ⌘ Enter 复制，到微信自行粘贴发送。
- 草稿、选中项和处理标记仅保留在本机服务内存中。关闭服务或连续 4 小时没有页面访问后清空。页面不会发送消息、修改微信未读数或调用模型。

```bash
python3 scripts/wdb_cli.py page status
python3 scripts/wdb_cli.py page stop
python3 scripts/wdb_cli.py page --demo
python3 scripts/wdb_cli.py page stop --demo
```

默认使用 WDB CLI 已配置的本机数据源。多账号先用 `--account` 指定一个账号。也可以在 `page` 前传入 `--database` 指定已授权的 SQLite 文件。演示模式只读内置虚构会话，和真实页面分开运行。

## 使用条件

需要已配置的本人微信数据源与 SQLCipher。公开包提供只读查询，不含密钥获取工具。

[使用说明](SKILL.md) · [产品详情](https://lovstudio.ai/skills/wdb-cli)
