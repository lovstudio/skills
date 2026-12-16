# 片型模块：锁定、加载与发布

Video Studio 随包带开工、实录精剪、单产品介绍片、产品创意验证和收尾。其余流程由独立 Skill 在各自仓库维护，
运行时由 `scripts/load_module.py` 按 `modules.json` 下载。这样包保持小，片型可以各自迭代，
而任何一次运行装进来的代码都是清单里锁定、校验过的那一份。

## `modules.json`

- `sources`：下载源模板，按顺序尝试，`{object}` 换成模块的存储路径。先 lovstudio.cn（国内直连约 0.7–1 秒取 1 MB），
  再 lovstudio.ai，最后 Supabase Storage 本站（国内常被拦）。两个站点都把 `/supabase/*` 转发到同一个 Supabase 项目。
- `styles`：七类片型的路由数据，名称、一句话承诺和素材 → 成片与官网「AI 剪辑专栏」一致；`built_in` 指向随包文档，
  `modules` 指向下面的模块 id。两样都有时先读随包文档。产品宣传片一类中，[介绍单个产品](styles/product-story.md)和验证想法走内置流程，精剪已有宣传片或定稿商单才加载 `promo`。
- `modules`：每个模块的 `skill`（运行时名）、`ref`（源仓库里的发布 tag 或提交）、`version`、`commit`、`sha256`、`bytes`、
  `object`（对象名带哈希前缀，内容变了名字就变，不会覆盖旧对象）和 `requires`（依赖的模块，`lov-video-studio` 指本 Skill，旧模块中的 `lov-media-creator` 也会解析到同一目录）。
  `role: support` 的模块（品牌片尾、品牌门禁）不出现在路由表里，只作依赖或在收尾时加载。

## 加载做了什么

1. 解析依赖闭包，依赖先就绪。
2. 宿主已装同名 Skill 时直接用（`~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`、`LOV_SKILLS_DIRS`）；`--fresh` 跳过这一步。
3. 缓存命中要同时满足：SHA-256、本 Skill 所在目录、各依赖所在目录都和标记文件一致；任何一项变了就重新下载。
4. 下载后先比 SHA-256 再解包：被劫持的镜像可能返回 200 和一张网页，哈希对不上就换下一个源。解包拒绝绝对路径、`..` 和符号链接，保留可执行位。
5. 改写文中写死的 `$HOME/.agents/skills/lov-*`（含 `~/.claude/skills/`、`~/.codex/skills/` 写法）：本 Skill 和清单里的模块换成本机实际目录，
   清单外的可选 Skill（如 `lov-media-publisher`、`lov-channels-cover`、`lov-wdb-cli`）保持原样。

## 发布新版本（维护者）

模块包只从源仓库的发布 ref 打，不从工作区打，别的会话未提交的改动不会混进去。

```bash
# 1. 在 modules.json 里把模块的 ref 改成新 tag（或提交）
# 2. 打包、扫描并上传；只重打改动的模块用 --only <id>
set -a; . /path/to/web/.env.local; set +a     # 提供 NEXT_PUBLIC_SUPABASE_URL 与 SUPABASE_SERVICE_ROLE_KEY
python3 "$SKILL_DIR/scripts/build_modules.py" --sources-root ~/projects/skills --only interview --upload
# 3. 从三个源各下一遍校验
python3 "$SKILL_DIR/scripts/load_module.py" verify
```

- 包里只放运行要用的文件：`SKILL.md`、`skill.yaml`、`LICENSE`、`NOTICE`、`README.md`、`references/`、`scripts/`、`assets/`、`templates/`，
  再加模块条目里 `extra_paths` 列出的路径。案例、测试、更新日志和信任卡片留在源仓库：它们记着真实人物的名字和原话。
- 隐私扫描查本机路径、微信号、手机号、邮箱和密钥形态，命中就停；确认是误报后才加 `--allow-findings`。
  扫描查不出真人姓名和对话原文，片型涉及具体嘉宾时（群访、采访）还要对照该项目的名单和转写再看一遍。
- 存储桶 `skill-modules` 是公开桶（单文件上限 50 MB，只收 zip）。这些模块对外公开下载，付费在分发平台完成；
  官网下载已免费。
- 改了 `modules.json` 就是改了本 Skill：按正常流程升版本、发版。
