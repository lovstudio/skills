# Skill Group Composition

## Nearby Skills Inspected

公众号、博客与文章编辑统一从 `lov-article-creator` 进入。`writer.yaml` 保存内部流程和历史名称。本人长期文风与作者性审读分别来自 writing-style 和 human-writing，单次样本用 style-clone，长期样本分析用 blogger-cloner，研发文章复用 dev-blog 的预检工具。规则源仍独立维护。套件安装时不重复注册子 Skill。

## Atomic Handoffs

- 作者明确的判断、正文保护区、读者问题和来源随稿件走。短记和长文按题材选择。对读先交段落变化，再解释判断，长期保存需要明确授权。
- 正文只交可编辑区给文风模块。逐段校验依据最终 Markdown 字节。配图交给 lov-illustrate。跨制品品牌事实沿用 lov-branding-consistency。
- 现成稿、标题、原始素材与授权交给对应渠道。微信远端状态仍归 lov-publish-wechat-article，微信渲染归 lovpen-cli。博客仅在授权目标下才发布。
- 审稿和写作各自可停在本地。只有完整包通过质量门才是 prepared。保存、提交和实际上线分别取证。

## Overlap Decisions

原来五个嵌套入口改作普通章节。旧入口与旧品牌化模块按名称查 `writer.yaml`，不自动注册。旧命令不授予发布权限。通用插图、事实核查、书籍和论文任务保留原边界。免费模块独立安装与官方地址保留，目录归组不影响权限。

## Composition Decision

一个根 SKILL.md 根据交付范围选路线，按需读取。`modules.lock.json` 记录从统一公开镜像提取的运行文件、版本与 SHA-256。用 `scripts/sync_writer_modules.py --catalog CATALOG --commit COMMIT --output EMPTY_DIR` 从审过的 Git 版本在空目录复建，核对差异后同步。不得把本地工作区、私有样本或旧版默认发布流程打包。执行 `python3 scripts/writer.py verify` 检查唯一入口、模块、别名和散列。
