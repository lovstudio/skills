# 一段笔记 · Take Note

![Version](https://img.shields.io/badge/version-0.2.0-CC785C)

一场对话里，有时只想留住弄明白一件事的那几句话。说「有意思，摘要成一段 note」，就能得到一段可以直接放进笔记本的文字。

## 读起来是什么样

一段关于字符串去重的讨论，可以记成这样。

**Unicode 的规范化**：把两个看起来一模一样的 café 放进 Python 的集合里，去重后居然还剩两个。区别藏在最后一个字母里，一个 é 用单个码位表示，另一个则由普通的 e 和一个单独的重音符号组合而成。屏幕上看到的都是四个字母，Python 的 len() 数的是 Unicode 码位，所以前一个词的长度是 4，后一个是 5。换成 UTF-8 编码，两者分别占 5 个和 6 个字节。把这两个词都做一次 NFC 规范化，分开写的 e 和重音就会合成同一个 é，这时再放进集合里，才只剩下一个 café。

如果手头只有几句排练情景，也可以写得更短。以下是虚构的写作练习。

**排练厅里的最后一排**：乐团排练时，坐在后排的人总说听不清独奏。指挥走到最后一排听了一遍，回来却只让伴奏的弦乐手把开头几小节拉轻些。独奏者照原来的力度又演了一遍，后排这次听清了。同一段旋律能不能被听见，也取决于它响起的那一刻，旁边还有哪些声音。

## 使用与安装

直接调用 `lov-take-note`，或说「摘要成一段 note」。原来的安装短名 `paragraph-note` 和网页链接保持不变。

```bash
npx lovstudio skills add paragraph-note -g -y
```

- 接在讨论后直接用 `lov-take-note`，默认写最近弄明白的那件事。
- 选中材料说「只记这里为什么算出两个数，术语保留英文」。
- 也可以说「100 字内，纯文本，把没弄清的原因留着」。

充实的中文笔记通常在 250–300 个可见字符左右。短主题和正文在同一段，必要时保留原始数字和限定条件。默认只返回文字。需要文件时，另行指定保存位置。

## 依赖与 Profile

支持 Agent Skills 的文本宿主，依赖 `lov-branding-consistency` 审校成稿。写作无需外部 API。通过 [skill.yaml](skill.yaml) 读取 [user-profile/v1](references/user-profile.md) 中的语言和偏好。当前请求优先，只有明确要求长期记住的偏好才通过 `scripts/profile_store.py` 保存。笔记正文不写入 Profile。

## 验证

核对叙述中的对象、数字、范围和因果，把笔记单独拿出来读，确认没有对话上下文也能看懂。用 Python 3.8+ 和 PyYAML 运行 `python3 scripts/validate_skill.py .` 检查包结构。[写作示例](references/examples.md) 附可复现实验。

[案例](cases/cases.json) · [Skill Card](skill-card.md) · [分工](references/skill-composition.md) · [许可](LICENSE)
