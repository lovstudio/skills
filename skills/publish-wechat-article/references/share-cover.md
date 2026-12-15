# 分享封面的制作与验收

先核对目标公众号、本篇要求和原图。上游负责选图、素材权利、隐私与视觉审核。使用照片或截图时检查人脸、车牌、电话和二维码，保留足以说明来源的记录。分享封面独立于正文首图和封面说明。不要沿用视频封面、旧稿缩略图或其他产品的标识。

## 确定是否加标

预检与发布使用相同的 Profile 和单篇参数，依次读取下列设置，命中一项即停止。

1. 本篇明确指定的 `--share-cover-logo` 或 `--no-share-cover-logo`。
2. `--brand-profile` 指向的 JSON 中的 `cover_art_policy.share_cover_logo_enabled`。传入完整 Profile 时也识别下面的嵌套字段。
3. 共享 Profile 的 `skills.lov-article-creator.records.cover_art_policy.share_cover_logo_enabled`。
4. 均未设置时沿用带标流程。

开关只接受 JSON 布尔值。无标账号的品牌 Profile 可以包含以下设置。

```json
{
  "cover_art_policy": {
    "share_cover_logo_enabled": false
  }
}
```

共享路径优先读取 `SKILL_PROFILE_PATH`、`SKILLS_PROFILE_PATH`，再依次查找用户主目录下的 `.lovstudio/skills/profile.json`、`.skill-publisher/skills/profile.json` 和配置目录内的 `profile.json`。配置目录优先读取 `SKILLS_CONFIG_DIR`，默认使用 XDG 配置目录下的 `agent-skills`。显式路径无法读取、JSON 损坏或开关类型无效时先修复配置。切换账号时核对共享设置的适用范围，必要时在目标品牌 Profile 明确指定。Logo 文件存在与否不决定开关。

## 无标导出

确认发布身份和无标要求后，查看已获准使用的原始终稿，排除额外叠加的 Logo、字标、印章和水印。若上游合成器总会加标，取其叠标前的画面。仅在人工核实后使用 `--confirm-logo-free`，该参数只记录核对结果，不会修改 Profile 或授权发布。

```bash
python3 scripts/prepare_cover.py \
  --background SOURCE.png \
  --output-dir COVER_DIR \
  --confirm-logo-free
```

脚本依赖 Pillow 9.1+。它读取静态原图，按 EXIF 方向校正，透明区域铺白底。两版分别从原图居中裁切，导出 `share-cover-wide.jpg`（1880 × 800）与 `share-cover-square.jpg`（800 × 800）。原图只读，重名文件不会被覆盖。查看两版手机缩略图，主体若被裁掉，请先调整原图构图，换新目录重新导出。

保留原图、两张 JPG 和 `cover-composition.json` 供本地核验。收据记录 `publisherLogoPresent=false`、`backgroundLogoFreeConfirmed=true`、原图和两份输出的路径、尺寸、字节数与 SHA-256。收据含本地路径，勿放进正文。预检会解码两份成品、核对文件和收据、从原图重新裁切并逐字节比较。若 Pillow 或 JPEG 编码环境变化导致不一致，请在同一环境重新导出并检查。程序能核验文件与裁切结果，原图是否已经带标、授权和发布身份仍需人工核实。

## 带标合成

使用 `lov-wechat-branding-cover-composition`，优先取目标公众号的 `publication.cover_logo`，缺失时取 `publication.logo`。宽版居中、方版底部居中，均从叠标前的素材独立构图。核对官方 Logo、变体和两版包围盒。保留上游原始收据及 Logo 文件，预检要求 `publisherLogoPresent=true`，并核对源 Logo 的 SHA-256 和宽版上传路径。旧版带标收据沿用原校验范围。

## 交给预检和发布

两条流程均使用 `lov-wechat-cover-composition/v1` 收据。把 `shareCoverUpload` 对应的宽版 JPG 作为 `--cover`，将同目录收据传给 `--cover-composition-receipt`。预检与发布时均使用同一个绝对上传路径和收据。无标流程的参数片段如下。

```bash
--brand-profile BRAND_PROFILE \
--cover "$PWD/COVER_DIR/share-cover-wide.jpg" \
--cover-composition-receipt "$PWD/COVER_DIR/cover-composition.json"
```

核对返回的 `coverCompositionVerified`、`coverPolicySource`、`shareCoverLogoEnabled`、`publisherLogoPresent` 和 `coverArtifactSha256`。无标流程另返回 `coverSourceSha256` 和 `coverSquareSha256`，Logo 哈希与变体为空。收据与策略冲突时应核对身份、设置和导出目录，禁止改写收据或用 `--allow-unverified-cover` 绕过验收。

本地核验仅覆盖输入。网关上传宽版后，回读草稿核对封面素材引用，并查看平台实际展示的横方缩略图与加标状态。保留方版文件本身不能证明平台已采用该裁切。
