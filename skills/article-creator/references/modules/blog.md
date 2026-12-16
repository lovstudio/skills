# 研发手记

先确定文章要解释的现象。读者看到的症状、当时的错误判断、改变判断的证据和可验证的修复，按事件的因果关系组织。保留影响读者环境的版本与复现条件，去掉内部目录与凭据。只找到局部复现就交代适用范围，不能把猜测写成根因。开发者日志和产品更新可以更短。把工程记录改成推文时重新选材。

正文以本地 Markdown 交付。检查标题、稳定 slug、摘要、作者、标签、图注和来源。查看 `modules/dev-blog/references/writing-style.md` 与 `modules/dev-blog/references/inline-media.md`，相对路径以 `modules/dev-blog` 为基准。公开链接与原附件逐一确认。只有用户指定官网同步才进入[渠道交接](../channels.md)。

## 本地预检

`python3 "$SKILL_DIR/modules/dev-blog/scripts/publish_blog_post.py" --input ARTICLE.md --title TITLE --slug SLUG --draft --dry-run`

两项参数缺一不可。`--draft` 只是可见性，单独使用会写远端。公开前另用已确认的封面 URL 和目标参数做 `--dry-run`，核对 slug、目标站点、作者、正文、16:9 封面及附件。只有明确许可公开时才将 `--dry-run` 换为 `--confirm-write` 执行。素材上传也有相同保护。发布后回读目标页。与公众号同题时，分别核对两版长度、标题、链接和素材，不用博客覆盖公众号。
