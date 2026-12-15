# 正文音视频审稿和微信导出

完成导出后，已审稿的 MP4 附件可进入[视频素材库核对与入库](video-library.md)。仅供审稿的本地样片和视频号引用不走该流程。

同一文章包只编辑 `manuscript.md`、`media.json` 和可选的 `work/appearance.css.txt`。每个标记独占一段，名称由字母、数字、连字符或下划线组成，和 `slots` 一一对应。不要手改导出的 Markdown 或 HTML。

```markdown
# 雨声记录

屋檐下的雨声很清楚。

::media[rain]
```

```json
{
  "theme": "THEME_ID",
  "highlight": "HIGHLIGHT_ID",
  "slots": {
    "rain": {
      "items": [{"src": "assets/rain.mp3", "title": "屋檐下"}],
      "wechat": {"method": "review-only"}
    }
  }
}
```

用 LovPen 的 `resources` 查询实际可用的主题和高亮名称。可另选 `template`。选择套装时仅填 `kit`，省略这三个字段。文件名相对文章包根目录，素材必须位于包内。

## 本地流程

使用 Python 3.10+、beautifulsoup4、FFmpeg（含 ffprobe）及支持微信复制态的 lovpen-cli。脚本会寻找相邻安装的官方 `run_lovpen_cli.py`，也可通过 `LOVPEN_WRAPPER` 指定。已有可执行文件可设 `LOVPEN_CLI`，兼容该变量指向官方 wrapper。仅用源码工程时设 `LOVPEN_ROOT` 或 `LOVPEN_PROJECT_ROOT`。每次渲染先执行 doctor。视频号另需 `lov-lovpen-add-wechat-channel-comp` 的 `render_wechat_channel.py`，可用 `WECHAT_CHANNEL_CLI` 指定。

1. 在 Skill 目录运行 `python3 scripts/article_media.py review ARTICLE_DIR`。本地打开 `preview.html`，在正文原位核对声音、画面、图片和位置。播放器默认直接展开，视频可行内播放，不自动播放。此文件包含内嵌素材和配置，**仅限本机审阅**。
2. 审阅通过后运行 `python3 scripts/article_media.py wechat ARTICLE_DIR`。检查 `wechat-preview.html` 的图文版、替代入口、图注与原生组件，以及 `check/transfer.json` 和 `editor/files.json` 的去向、顺序与附件。此时尚未插入编辑器附件。
3. 运行 `python3 scripts/verify_media.py ARTICLE_DIR` 校验嵌入字节、位置、跳转和音视频完整解码，结果写入 `check/media-audit.json`。本地解码成功不能证明微信手机端可播。
4. 取得草稿写入授权后，按主流程预检 `article.md`、原样的 `article.lovpen.wechat.html` 和独立分享封面。仅发送面向读者的图文和已授权的素材。不得上传审稿页面、内部记录、清单或整包目录。已有播放器的草稿先读回身份与位置，优先复用已绑定的素材，避免图文覆盖。保存重载后再核对，另报手机预览结果。

## 媒体与去向

- `items` 为常规播放器，支持 MP3、M4A、WAV、MP4、WebM。可加 `poster`、起播秒数 `start`、可选跳转 `"jumps": [[3, "雨停"]]`。如有明确需要，可为单个播放器指定 `"fold": true` 或给整个位置设 `fold` 标题。短音频可用 `samples` 按钮，`mode: keyboard` 使用网格。可选 `note` 和 `link: [HTTPS地址, 说明]` 仅用于本地补充。文章层可设 `byline`、`alt` 图片说明映射、`zoom` 可放大图片路径数组。
- `review-only` 仅本地播放，导出移除标记，不带附件或替代入口。
- `native` 仅将明确授权的 `items` 索引列入 `attach`，如 `{"method":"native","attach":[0]}`。脚本生成插入清单，不上传、不代签协议。MP3、MP4 使用原文件，WAV、M4A 在本地生成 MP3。其他格式先准备平台可用副本再重新审稿。
- `companion` 指定已核实的 HTTPS `target` 与微信正文 `markdown`，在原位保留可复制的公开地址。允许另列已授权的 `attach`。只有补充链接的位置可使用 `link`，有音视频时必须在相关段落提供播放器。说明本地和微信内容的差异。
- `channels` 的 `component` 填已核实来源的原生 DOM 或 LovPen DSL。保留出处供核对，不根据视频文件、链接或昵称猜测标识。脚本校验组件格式及导出后身份、顺序，不能核实来源权利或线上可用性。可在 `items` 配授权本地样片。无副本时审稿页注明只能在微信预览核对。

`check/transfer.json` 保留预览、稿件、微信 HTML 与编辑器清单的 SHA-256，以及正文图和各位置的转换记录。`article_media.verify_transfer(root)` 只读验证这些文件与源稿、样式、原素材及转码附件，一致时返回清单，失败抛出 `ValueError`。清单用于发现过期文件，不能代替人工授权。任一内容改变后，从审稿步骤重新开始。
