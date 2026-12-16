# Video Studio

天才剪辑师能把长谈剪成访谈，把录屏做成教程，把数据做成动画。也能制作纪录片、宣传片和作品集。

## 免费安装

    npx lovstudio skills add video-studio -g -y

安装后，在本地 Agent 中输入 `$lov-video-studio` 并说明你的需求。

## 从剪辑到发布

只想拿到成片，装 Video Studio 就够了。想让 Agent 接着发视频，可以这样搭配。

- **在网页上自动投稿**。用 [Ego Browser](https://lite.ego.app/) 登录创作者后台，再让 [视频分发助手](https://lovstudio.ai/skills/media-publisher)（`$lov-media-publisher`）上传已确认的成片、填写简介、设置封面。它按各平台的授权提交，随后到作品列表核对结果。
- **在 Mac 上一起检查**。可以用 [Skydive](https://openai.com/index/meet-skydive/) 打开导出文件夹，把成片和封面并排放好，边看边用语音或文字调整。它是可选的桌面助手，不需要给它发布权限。

```bash
npx lovstudio skills add media-publisher -g -y
```

> $lov-media-publisher 用刚确认的成片，视频号用竖版，B 站用横版。先核对账号，把标题、简介和封面预览给我看，等我确认再发。提交后分别告诉我哪些还在审核，哪些已经公开。

[查看自动发布步骤、桌面核对示例和授权范围](references/publishing-tools.md)

## 使用条件

覆盖素材扫描、剪辑规划、字幕审校、FFmpeg 渲染、原声与 BGM 混音、各槽位正式封面和交付质检；云端渲染、版权素材、账号和代发布按实际条件处理。

[使用说明](SKILL.md) · [产品详情](https://lovstudio.ai/skills/video-studio)

本发行包授权免费安装和运行，其他许可条件不变。详见 [使用授权](ACCESS.md)。
