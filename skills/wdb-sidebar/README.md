# 微信会话侧栏 · WDB Sidebar

![Version](https://img.shields.io/badge/version-0.1.0-096d69)

把客户和项目群的来信交给正在做这个项目的 Codex 会话。一个群可以分别请两个会话看排期和文案，一个会话也可以跟进多个聊天。你在侧栏挑选回复，最后自己在微信里发送。

## 安装和试用

```bash
npx lovstudio skills add wdb-sidebar -g -y
```

在 Codex 里说「演示 WDB 侧栏」，或在安装目录执行下面的命令。

```bash
python3 -B scripts/sidebar.py start --demo
python3 -B scripts/sidebar.py status --demo
```

打开返回的本机链接，选择一段聊天，点「绑定 Session」。分别选「读书会筹备」和「邀请卡设计」，再点「模拟来信」。演示用独立数据库和预设建议，不读真实微信，不调用模型。演示进程退出时清除演示会话和草稿。

## 跟进项目

1. 在想要继续工作的 Codex 会话中说「启动 WDB 侧栏，叫它活动筹备」。从另一个项目会话重新启动可以登记第二个目标。每个会话的链接会标明当前目标。
2. 在侧栏选中好友或群，点击「绑定 Session」，选目标并填写关注重点。确认后只跟进新来信。关闭页面仍可处理，Mac 必须开机、本机服务须保持运行。重启电脑后再次启动侧栏，服务会按原绑定检查离线期间的变化。
3. 来信在本机同步后，macOS 的文件变更通知唤起读取。连续来信静默 10 秒后合并交给原会话。没有来信时不定时查库或调用模型。会话忙时等候本机结束记录。你先回复会使待处理建议失效。
4. 「采用回复」只填空草稿。「继续工作」在原会话内继续拟稿、整理需求等纯文字工作。「稍后提醒」30 分钟后恢复显示建议。「忽略」关闭本次建议。暂停清空待办，恢复从当前最新消息开始。解绑后停止后续分发。已开始的模型请求无法撤回。

## 环境与隐私

- 支持 macOS、Python 3.9 及以上、本机微信 4.x 和已配置的 WDB 数据源。加密数据需 SQLCipher。可选 zstandard 或 zstd。只在隔离副本上读数据。首次使用须已准备好有权读取的数据源，参见 [WDB CLI](https://lovstudio.ai/skills/wdb-cli)。
- 真实绑定需本机已登录的 Codex CLI，具备 app-server、本地持久线程和结构化输出。优先使用桌面端提供的 CLI 路径。通过当前线程 ID 登记，按原线程恢复。跨进程的忙碌判断依据本机生命周期记录，不能保证与桌面端同时开始的操作互斥。无法验证的会话不会自动换到别处。异常中断后若显示排队，请先核对原会话状态。
- **只有点确认绑定后，新的来信才会交给所选 Codex 会话及其模型服务。** 每个目标独立计费或消耗额度。来信、群成员显示名、引用、关注重点与答案可能保留在 Codex 历史中。绑定多个聊天会让同一项目获得多份上下文。仅绑定你有权处理且可以共享上下文的聊天。解除绑定不会清空既有线程。
- 本机状态在用户资源库的 Application Support/WDB Sidebar，目录权限 0700。保存绑定、游标和最近建议，草稿在内存中。每个绑定只保留当前一组建议，运行时至多保留 7 天。关闭服务前先复制草稿。不会修改微信未读状态。
- 以会话库的变更为准。每次最多核对 300 条消息，交给模型最近 20 条新增来信，每条正文最多 1200 字。语音和图片仅有占位。原游标消失或分库不完整会暂停处理并提示核对。模型出错时先看原会话再决定是否重试。

## 手动运行

在目标 Codex 会话的环境里执行。启动、暂停及解绑都可以直接用侧栏操作。

```bash
python3 -B scripts/sidebar.py start --label 活动筹备
python3 -B scripts/sidebar.py status
python3 -B scripts/sidebar.py bindings
```

通过 `stop` 停止对应服务，演示与正式服务分别管理。可通过 `WDB_SIDEBAR_STATE` 指定独立私有目录。

## Profile 和验证

[用户 Profile](references/user-profile.md) 仅记录明确的长期偏好。聊天、绑定、凭据和推断不写到 Profile。见 [依赖边界](references/skill-composition.md)、[使用案例](cases/cases.json) 和 [Skill Card](skill-card.md)。

```bash
python3 -B scripts/test_sidebar.py
python3 -B scripts/validate_skill.py .
```

测试使用虚构数据，结构校验需要 PyYAML。MIT 许可，包含按 [原许可](references/WDB-LICENSE) 复用的 WDB CLI 只读模块和页面。
