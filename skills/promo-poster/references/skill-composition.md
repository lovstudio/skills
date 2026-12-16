# Skill Group Composition

本记录说明 `lov-promo-poster` 与相邻 Skill 的边界，避免能力重复或出现隐藏依赖。检查日期 2026-12-08，
依据是各 Skill 的路由说明与实际的输入输出，不是名称。

## Nearby Skills Inspected

| Skill | 它负责什么 | 与本 Skill 的关系 |
| --- | --- | --- |
| `lov-branding-consistency` | 审读者可见的文字 | 依赖：主句、副句、页脚 |
| `lov-event-poster` | 活动海报、展览海报、展架，偏印刷和现场 | 不组合：它出一张把信息写全的大图，本 Skill 出一组手机上发的图 |
| `lov-product-onepage` | 一页讲全一个产品 | 不组合：那边求全，这边一张一个点 |
| `lov-mobile-infographic` | 把材料排成手机长图 | 不组合：那边给人读，这边给人一眼看懂再扫码 |
| `lov-gen-card` | 单张卡片 | 不组合：没有成组和扫码核对 |
| `lov-output-wechat-moment` | 朋友圈文案 | 可选下游：图做好后配一段文字 |
| `lov-promo-media-creator` | 宣传视频 | 不组合：产物是视频 |
| `lov-channels-cover` | 视频封面 | 不组合：尺寸和风格跟着视频账号走 |
| `lov-redeem-campaign` | 兑换码活动和兑换卡 | 不组合：卡片跟着兑换码一起生成 |
| `lov-create-qrcode` | 单独做一张二维码 | 不组合：本 Skill 要矢量码和成图核对，自己画 |
| `lov-image-creator` | 通用生图 | 不组合：本 Skill 只要透明底物件，自带一个命令，也可以用宿主的生图工具 |

## Atomic Handoffs

| 交接 | 输入 | 负责方 | 输出 | 验收 |
| --- | --- | --- | --- | --- |
| 审文字 | 每张图的主句、副句、页脚 | `lov-branding-consistency` | 改好的文字 | 读者看得懂，没有内部用语 |
| 出图 | 产品、活动的真实素材 | 本 Skill | 一组成图和源文件 | 成图扫得出、链接打得开、看过一遍 |
| 配文（可选） | 成图和 `plan.md` | `lov-output-wechat-moment` | 一段朋友圈文字 | 用户采用 |

## Overlap Decisions

`lov-event-poster` 的触发词里原来也有“宣传图”。按用途分开：要印出来、贴在现场，或者一张写全时间地点的，归它；
在手机上成组发的，归本 Skill。活动回顾图是在手机上发的，归本 Skill。

## Composition Decision

Single Skill：一个结果、一条流程，各步共用同一个工作目录。脚本只做几件不该靠眼睛的事：量版面、扫码、出图；
选题和画面由 Agent 想。没有隐藏依赖，相邻 Skill 都没装也能跑完。
