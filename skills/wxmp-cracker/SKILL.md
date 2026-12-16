---
name: lov-wxmp-cracker
description: 按公众号和日期筛选已授权的文章，归档为 Markdown、JSON 或 CSV。 Filter authorized WeChat articles
  by source and date, then export Markdown, JSON or CSV.
license: MIT
metadata:
  author: lovstudio
  version: 0.4.2
depends_on:
- lov-wxmp-cli
---

# 公众号神器

归档本人获准处理的公众号文章。使用同装的微探命令行 lov-wxmp-cli 读取已有缓存，或整理用户指定的本地文章文件。
公开版不会提取浏览器登录凭据。没有已授权的数据时，先确认可用的本地文件。

## 归档

1. 确认公众号名称、日期范围、格式和输出目录。保留标题、原链接、作者和发布时间，不补写缺失原文。
2. 在 lov-wxmp-cli 的安装目录中按其 SKILL.md 查看可用命令，先选一个公众号核对已有缓存。

       python3 scripts/wxmp_cli.py --help
       python3 scripts/wxmp_cli.py --json export '公众号名称' --out ./article-export

3. 只整理选定日期的文章。Markdown 保留标题层级、正文及出处，JSON 按文章输出对象，CSV 一篇一行。
4. 按原链接去重，核对输入数、导出数、失败项、输出文件位置和抽样正文。不要将本地归档视作已获转载授权。
