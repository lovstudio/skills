# Skill Group Composition

This record is required for every generated Skill. It prevents adjacent Skills
from becoming accidental duplicates or hidden dependencies.

## Nearby Skills Inspected

| Skill | 路由合同 | 分类 | 结论 |
| --- | --- | --- | --- |
| `ego-browser` | 驱动 ego lite Chromium：打开网页、读页面、填表、截图、处理需登录的站点 | runtime prerequisite | 读取与操作 Gmail 的唯一浏览器通道（规则 52）。本 Skill 调用它的脚本接口，不复制浏览器实现；它不是 lov-* 契约，不写进 `depends_on`，在 `compatibility` 与 Step 0 声明为运行前提 |
| `lark-mail`（飞书邮箱） | 读写飞书 Lark Mail 的邮件 | adjacent, not composed | 同是邮件协作，但平台不同（Lark vs Gmail），账号与接口都不通；用户在 Lark Mail 里的事交给它，本 Skill 只处理 Gmail |
| `lov-wdb-cowork`（微信工作搭子） | 读本机微信会话、起草回复、整理待办 | sibling pattern, not composed | 同一“工作搭子”模式的微信版；数据通道（本机微信库 vs 已登录 Gmail）与产物渠道都不同，无交接物 |
| `lov-tencent-meeting-cowork`（腾讯会议工作搭子） | 从会议笔记链接理出待办并起草跟进 | sibling pattern, not composed | 同一模式的会议版；输入是会议笔记，不读邮件 |
| `lov-writing-style` / `lov-human-writing` | 按用户文风写长文 / 去 AI 味 | optional downstream | `work` 模式要长文（文章、方案正文）时，把需求单与原话依据交给它们；短回复由本 Skill 自己按线程样本起草 |
| `lov-any2docx` / `lov-any2pdf` | Markdown 转 Word / PDF | optional downstream | `work` 成果要以文件交付时转换格式 |
| `lov-fill-web-form` / `lov-fill-form` | 填网页/表单 | adjacent, not composed | 代填表单是通用能力；本 Skill 只在起草邮件时读取邮件内容，表单填写交给它们或由用户完成 |
| `lov-branding-consistency` | 读者可见文本的品牌与语境门禁 | declared dependency | 只约束本 Skill 新写的文字；邮件以用户在该线程里的说话方式为准，原话与数据保持原样。给第三方的成果里用户自己的用名、称谓、简介按它在 Profile 里的记录写，本 Skill 只读不写 |

## Atomic Handoffs

```text
ego-browser（用户已登录 Gmail）
   │  搜索定位 → 打开线程 → get_page_text / read_page（只读）
   ▼
Agent：读懂线程 → reply / catch-up / work / inbox
   │  回复草稿（代码块，含主题行，未发送）、进度摘要、工作成果
   ├─ 可选下游：lov-writing-style / lov-human-writing（长文）、lov-any2docx / lov-any2pdf（文件）
   ▼
发送（仅在用户明确同意后）：ego-browser 回复流程 → 回读 “Message sent”
```

- 上游合同：`ego-browser` 的脚本 API（TaskSpace / Page）；本 Skill 不假设 Gmail 以外的接口。
- 下游交接物是文本或 Markdown 文件，附需求单与依据；交接时不传凭据、不传无关邮箱地址。
- 最终验收归本 Skill：草稿有原文/查证依据、待确认项标明、覆盖范围说清；未经用户明确同意不发送任何邮件，
  发送后回读 “Message sent” 并报告实际发件地址。

## Overlap Decisions

- 与 `ego-browser` 的边界：它负责“打开并操作网页”，本 Skill 负责“读懂这封邮件并把事办了”。通用浏览器
  操作、登录、截图归它；本 Skill 只在 Gmail 这个站点上封装定位、读线程、起草与（经同意后）发送的做法。
- 与 `lark-mail` / `lov-wdb-cowork` / `lov-tencent-meeting-cowork` 的边界：平台各不相同，账号与接口不通，
  不互相调用、不合并；用户在哪个平台就用哪个。
- 与写作/排版 Skill 的边界：本 Skill 起草的是可直接发送的邮件（短、按对方问题组织）；要长文、要文件格式时
  把成稿与依据交给对应 Skill，本 Skill 不内置排版与格式转换。

## Composition Decision

**Single Skill。** 读懂线程、四种协作模式与交付/发送规则服务同一个用户结果：针对一封邮件或一条线程把事
办了。拆成 Kit 不会产生可独立复用的中间产物。`ego-browser` 是通用浏览器通道、独立存在，不嵌入本源码，
也不写进 `depends_on`；在 `compatibility` 与 Step 0 中声明为运行前提，缺失时按其 Skill 指南处理。
