# Jam 数字分身 · Jam Digital Twin

![Version](https://img.shields.io/badge/version-0.1.0-CC785C)

把获准分享的笔记、文章和做事方法整理成 OpenAgents Jam。访客能浏览话题，挑一个示例继续问。你可以检查公开地址、话题正文和云端状态，也可以只在本地预览。

## 安装

```sh
npx lovstudio skills add init-jam -g -y
```

使用支持 Agent Skills 的宿主和 Python 3.9 以上版本。文案审校依赖 `lov-branding-consistency`。在线审核、创建和发布需要相应的 OpenAgents 访问权限，在线问答可能使用平台额度。

## 试一次

> 用我选中的三篇公开文章做一个 Jam，先让我看知识稿和访客能问的问题，暂时别上传。

> 请核对这个 Jam 有没有真正公开，检查话题是不是都能打开，不要在里面发消息。

## 检查一份计划

在安装目录运行下列命令。第一行使用虚构的阳台种植案例，第二行执行离线测试，第三行读取你提供的访客链接。

```sh
python3 scripts/jam.py prepare assets/example.json
python3 -B -m unittest discover -s tests
python3 scripts/jam.py verify "$GUEST_URL" --count 10 --require-published
```

`--count 10` 是数量示例。用 `--plan` 指向自己的计划可逐项核对原文，要求新访客可以复制时加 `--require-fork`。脚本不会发布或发言。创建和更新见 [交付步骤](references/delivery.md)。机器核验不覆盖私有知识和回答质量，须在获准后单独验证。

## 资料边界与 Profile

只选获准对外分享的内容，不要放入手机号、地址、密钥、管理链接、未授权全文或付费源码。公开前检查历史对话，Fork 产生的副本可能保留。资料更新需要重新同步。

`skill.yaml` 声明 `user-profile/v1`，可读取语言和署名偏好。只有明确要求长期记住的偏好才通过 `scripts/profile_store.py` 保存。参阅 [Profile 说明](references/user-profile.md)。

## 质量检查

安装 PyYAML 后运行 `python3 -B scripts/validate_skill.py .`。离线样例、服务模拟与真实访客回读分别记录。见 [使用案例](cases/cases.json) 和 [Skill Card](skill-card.md)。
