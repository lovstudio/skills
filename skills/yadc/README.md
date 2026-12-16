# YADC 磁盘排行 · Yet Another Disk Cleaner

![Version](https://img.shields.io/badge/version-0.1.0-147365)

想保留的文件夹一直占着排行首位时，点它右边的眼睛。上级目录也会扣掉这部分占用，下一项就会浮上来。随时可以在「跳过」中恢复。

## 安装

```bash
npx lovstudio skills add yadc -g -y
```

支持 macOS 14 及以上、Python 3.9 及以上，以及带 Swift 5.10 和 clang 的 Xcode 命令行工具。首次启动在本机编译。无需模型密钥或独立桌面应用。

## 打开

在对话中说“打开 YADC”或“用 YADC 看一下下载目录”。也可以在 Skill 根目录运行以下命令，打开返回的本机链接。

```bash
python3 scripts/yadc.py start
python3 scripts/yadc.py start --root "$HOME/Downloads"
```

- 「当前层」点文件夹进入下一层。「逐层展开」把子项并入同一排行。「全部文件夹」按目录汇总跨层排序，父子项不能直接相加。
- 下拉选择磁盘占用或逻辑大小。「空间构成」列出其他 APFS 卷和未读路径。硬链接在扫描范围内计一次，符号链接与其他挂载卷不跟随。
- 书签用于待核对清单，按父子关系去重。进度取自实际可用空间变化。页面没有删除和迁移功能。
- 「巡检」记录本次用量，展示最近 14 次记录及共同上榜目录的增长。需要定时检查时，在宿主中安排 inspect 命令。不会自动注册后台任务。

状态保存在本机 Application Support/YADC，含路径、标记及最多 90 份记录。服务只监听 127.0.0.1，同机进程可能访问，请在可信的用户环境使用。四小时无访问后退出，也可运行 `python3 scripts/yadc.py stop`。跨会话偏好按 [user-profile/v1](references/user-profile.md) 读取。

## 验证

运行 `python3 -B tests/test_yadc.py`，隔离检查排序、跳过、硬链接、稀疏文件、目录变化、持久化和跨站请求阻断。用 `python3 scripts/validate_skill.py .` 核对 Skill 结构，验证器需要 PyYAML。
