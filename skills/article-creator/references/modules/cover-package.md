# 封面工坊 · Cover Studio

为一篇文章生成公众号分享封面；Profile 开启正文首图时，再生成视觉语言一致、但角色和构图独立的 `4:3` 正文首图。生图或合法素材负责封面底图，脚本负责 Logo、比例、导出与校验。

## Triggers

### Activate when

- “给这篇公众号文章做分享封面和 4:3 正文首图。”
- “沿用品牌系统生成一套双尺寸视觉包。”
- “Create a wide WeChat cover and a 4:3 body opening image.”

### Do not activate when

- 只要文章正文；交给 `lov-article-writing`。
- 只有旧成品需要检查；交给 `lov-quality-gate`。
- 用户只要一张不属于文章体系的独立海报；使用通用图像能力。

## Composition contract

先读[分享封面开关](../cover-system.md)。关闭分享标识时优先按无标分支生成宽版、方版与合成收据，下文分享封面的叠标要求仅适用于已启用标识的情况。

本模块吸收 `lov-wechat-branding-cover-composition` 的中心横版构图、底部渐暗和官方 Logo 后合成原则；正文首图遵循公众号出版规范，固定为独立的 `4:3` 横向资产。

- 横版：默认 `1880×800`，比例 `2.35:1`，若加标则 Logo 居中。
- 正文首图：默认 `1600×1200`，比例 `4:3`，Logo 位于底部安全区。只在 `opening_hero_enabled` 开启（默认）时生成。
- 分享封面是平台必需项，每篇都要产出；首图关闭时本模块只交付分享封面。
- 两张图都生成时使用同一视觉语言，但不能把一张成品直接拉伸成另一张。
- 封面素材服从 `cover_art_policy`：`artwork` 为 `false` 时不选博物馆藏画等艺术作品，也不生成绘画感底图，底图按 `share_cover_source` 取与正文相关的真实照片或截图、品牌字标底图，或当次向用户确认。
- 生成或绘制的底图禁止标题、字母、数字、Logo、水印和伪文字；真实照片与截图保留原貌，不另加标题字，不带他人水印。
- Logo 只使用 Profile 中的发布主体官方白色横向 raster lockup；母品牌 Logo、方形图标和橙色变体不得替代，生图模型不得重画。

## Workflow

1. 读取 主目录 `references/cover-system.md`，并从 Profile 读取 `opening_hero_enabled` 与 `cover_art_policy`。
2. 先说清读者在缩略图里应看到的对象与关系。按文章题材选视觉风格，仅在用户指定时采用品牌主题。再定封面素材。`artwork` 未关闭时读取 `prompts/cover-art.md`，从文章核心判断提取一个主视觉隐喻，明确中心焦点、留白、安全区和禁用项。`artwork` 为 `false` 时按 `share_cover_source` 取素材；值为 `ask` 或未设置时先向用户确认本篇用什么素材，值为 `article-media` 而文章没有合适的照片或截图时同样当次确认。
3. 使用宿主图像生成能力，或接收用户提供的合法底图；生成的底图先做无字、无标、无水印检查，照片和截图先过使用权与隐私门禁。
4. 从未叠 Logo 的底图为分享封面 crop/reframe；首图开启时再单独为正文首图构图，共享视觉语言，不复用分享封面成品。
5. 运行 主目录 `scripts/compose_covers.py`，仅在启用标识时用发布主体官方白色横向 Logo 确定性合成 PNG/JPG；内容宽高比小于 `1.8` 或白色像素比例小于 `0.98` 时必须停止。首图关闭时脚本只输出分享封面；单篇要偏离 Profile 时传 `--opening-hero on|off`。
6. 分别按分享卡片和方形缩略图回看。陌生读者能否看懂谁在做什么？看不出就先换主体或构图。对比稿不得把单次取舍画成全面胜负。核对 Logo、裁切和手机观感后再交给质量门。

## Acceptance

- 输出底图、分享封面的 PNG/JPG 和 `cover-manifest.json`；首图开启时另有正文首图的 PNG/JPG。
- 分享封面的尺寸、比例、Logo 位置和散列值可回读；首图开启时正文首图同样可回读，首图关闭时 `cover-manifest.json` 记录 `opening.enabled: false`。
- 文章标题缩略图下仍有一个清晰主焦点。
- 首图开启时，`4:3` 正文首图不是分享封面的机械拉伸，底部 Logo 不贴边、不变形。
- `cover_art_policy.artwork` 为 `false` 时，底图不是艺术作品或绘画感底图。
- 不出现错误发布主体、母品牌 Logo、方形 Logo、橙色 Logo、AI 伪 Logo 或无关产品标识。

## Dependencies

Pillow 10+ and either host image generation or a supplied legal cover base (artwork, photo, screenshot, or brand wordmark base).
