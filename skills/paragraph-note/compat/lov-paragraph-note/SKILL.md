---
name: lov-paragraph-note
description: "旧版兼容入口，仅在明确点名 lov-paragraph-note 时使用。普通笔记请求交给 lov-take-note。Legacy name for explicit calls only."
license: MIT
compatibility: "Requires lov-take-note."
depends_on:
  - lov-take-note
metadata:
  version: "0.2.0"
---

# 一段笔记旧版入口

仅当用户点名 `lov-paragraph-note` 时，把原始请求和材料交给已安装的 `lov-take-note`，按它的要求输出一次。没有安装新入口时，读取同一包根目录的 [主指令](../../SKILL.md)，以包根目录解析引用。不要额外输出迁移提示。
