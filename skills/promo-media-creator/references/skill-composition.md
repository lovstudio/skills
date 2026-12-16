# Skill Group Composition

## Nearby Skills Inspected

| Skill | Routing contract | Relation |
| --- | --- | --- |
| `lov-koubo-media-creator` | 主题 → AI 工具类竖版口播：调研、脚本门禁、提词器、证据截图、录后对齐、竖版成片与封面 | **upstream atom + runtime base**：提供集目录、脚本、Remotion 起步件、时间线、mix.py、finish.py 质检与持久 venv |
| `lov-logo-sting` | 作者官方 Logo 的卡拍片尾（共享 media end）与 `media_end.py mix` | **upstream atom**：片尾与母带工具，两版混音都经它统一到 −16 LUFS / ≤ −3 dBTP |
| `lov-branding-consistency` | 受众可见文案的品牌与语境门禁 | **downstream gate**：标题、标签、封面字、发布文案 |
| `lov-media-publisher` | 已批准成片发布到视频号 / B 站 / 小红书 | **downstream atom**：只在产品方审核通过后 |
| `lov-motion-media-creator` | 无实拍动态图志（编年、地图、图鉴） | not composed：同用 Remotion，但结果是另一片种 |
| `lov-interview-media-creator`、`lov-media-creator` | 采访短片；录屏长片与 Vlog | not composed |
| `ego-browser` | 浏览器操作 | tool：读官网 tokens、看素材、截文档图；控制台由用户自己登录 |
| video-shotcraft（第三方开源，Apache-2.0） | 16:9 网页产品片：镜头卡、PageCam、终检清单 | 方法来源：移植了 PageCam、DigitRoll、mulberry32 与 sfx-source（见 NOTICE），镜头卡按名对应 |

## Atomic Handoffs

1. 口播技能 → 本 Skill：`EP/work/script.json`（已过门禁）、`public/data/timeline.json`（build.py 输出）、`public/audio/mix.m4a`（mix.py 输出）。
   本 Skill 不改脚本与口播切点；台词要改，回口播技能改了再重跑 build / mix / make_timeline。
2. 本 Skill → 口播技能 finish.py：带 `sc` 的 `timeline.json` 与 `cover.json`（`style: sc`）。finish.py 的质检标准不变。
3. 共享片尾 → 本 Skill：`work/sting/`（spec、timing、sting.wav）与 `media_end.py mix`。
4. 本 Skill → 发布：两版成片、封面、交付说明、终检记录；对外标题与简介先给产品方核对，再交给 `lov-media-publisher`。

## Overlap Decisions

- 不并进口播技能：口播技能的片型语法来自同类头部账号（暗底、橙黄强调），本 Skill 的核心判断不同：视觉取自产品官网、
  结果诚实门禁、真实素材报批与脱敏、独立终检回路。两者共用集目录，本 Skill 以补丁方式在 `Short` 合成里切换外壳，旧集不受影响。
- 不复制口播技能的脚本、对齐、混音与质检：通过 frontmatter `dependencies` 声明并在 Step 0 检查。

## Composition Decision

Single Skill：一个用户结果（产品宣传片），各步骤共享同一集目录与时间线，没有可独立交付的阶段。口播技能与共享片尾是外部必需依赖，
已在 frontmatter 声明检查与安装命令。16:9 发布会片是未验证变体，等一次真实交付再决定是否拆分。
