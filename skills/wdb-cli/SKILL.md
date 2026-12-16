---
name: lov-wdb-cli
description: 在已授权的本机微信数据中查找联系人、群聊和消息，保留原始记录位置。 Query contacts, chats and messages
  in an authorized local WeChat workspace with traceable records.
license: MIT
metadata:
  author: lovstudio
  version: 0.6.7
depends_on:
- lov-branding-consistency
---

# 万能微信秘钥

仅在用户已授权、已配置的本机微信数据源上运行。支持查找联系人和消息，导出筛选结果，按原始记录位置复核上下文。
本公开版不包含初始化、密钥提取或媒体解锁工具。需要 Python 3、SQLCipher 和足够的临时空间。

## 用法

依据上方 Skill 文件的安装位置设置 SKILL_DIR。先确认用户授权的账号、群聊或联系人，以及查询时间范围。
用本机命令查看实际可用的子命令和过滤条件。

    python3 "$SKILL_DIR/scripts/wdb_cli.py" --help
    python3 "$SKILL_DIR/scripts/wdb_cli.py" chats --help
    python3 "$SKILL_DIR/scripts/wdb_cli.py" contacts --help

对联系人重名先核对身份，再按明确的账号、会话和时间区间读取。只访问隔离副本，不写回源数据库。
无法打开授权数据源时停止，说明缺少的前提。不要索取或打印凭据，也不要在未授权时改用其他账号。
核对结果中的 errors、truncated 和覆盖范围。缺失的内容标为未知。摘要尽量去标识化，不对外发送原始记录。
