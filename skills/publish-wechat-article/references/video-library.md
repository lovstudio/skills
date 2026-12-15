# 把已审视频存入公众号素材库

用于图文里的普通视频。视频号作品走原生引用，录音按[媒体清单](article-media.md)单独处理。已有图文播放器优先[核对或恢复](player-recovery.md)。本流程只操作一份视频素材，不改草稿、不声明原创、不提交发表。

## 先查库

在 Skill 目录运行。文章包须已完成审稿与微信转换。标签取自 `editor/files.json`，标题取自微信素材库或本次约定的新标题。使用已核实的 AppID 和凭据定位符，不传密钥。网关须支持 `/material/list`。以下示例使用 Bash 或 zsh 数组。

```bash
check=(python3 scripts/video_library.py "$PACKAGE" --label "$LABEL" --title "$VIDEO_TITLE"
  --app-id "$APP_ID" --wechat-secret-locator "$WECHAT_LOCATOR"
  --gateway-key-locator "$GATEWAY_LOCATOR")
"${check[@]}"
```

默认只读。先验证审稿、微信转换、附件及 SHA-256，再按每页 20 项读取全部视频。超过一万项、分页异常、同名多条、已有绑定与库内身份不符时停止。未绑定的同名素材只能作为线索。查不到标题仍须核实是否曾用其他名称上传。

需要核对审核状态或准备上传时，先运行 `ego-browser skill`，使用本次已登录的任务空间。若登录过期，按指南交由用户重新登录。脚本在空间内新开自己的标签页，核对公众号昵称和网关返回的视频身份。空素材库暂时无法交叉核验，改由用户在官方后台确认。

```bash
web=(--space "$SPACE" --account-name "$ACCOUNT")
"${check[@]}" "${web[@]}"
```

- `candidate` 表示发现带封面的 `wxv_` 视频。遇到 `other_video_id`（包括 `apiv_`）或 `cover_pending`，单独核实微信图文编辑器能否插入和播放，禁止根据前缀推断平台权限或改写标识。素材管理用的 `media_id` 不可代替播放器的 `data-mpvid`。
- `approved` 表示后台同一视频显示“已通过”。`pending` 表示转码或审核中。后台只核对当前可见的第一页，`not_visible` 时在素材库按标题查找并核对身份。`unchecked`、`unverified` 都不能放行。
- `not_found` 且确认没有可复用的素材，才能进入下一步。带 `--check-form` 可试开空表单，检查账号、上传控件、默认勾选状态和协议入口，全程不选择文件。

## 仅在获准后上传一次

用户须明确同意向指定公众号上传该附件、确认具备使用权，且已阅读并同意[公众平台视频上传服务规则](https://mp.weixin.qq.com/cgi-bin/announce?action=getannouncement&key=11534769283aZG4O&version=1&lang=zh_CN&platform=2)。核对标题、封面方案、文件及只读结果的 `fileHash`。草稿同步授权不自动包含这些事项。

```bash
"${check[@]}" "${web[@]}" --check-form
# 仅在上述授权与检查都完成后执行。APPROVED_SHA256 对应该次核准的文件。
"${check[@]}" "${web[@]}" --upload-sha256 "$APPROVED_SHA256" \
  --confirm-rights --agree-video-rules --cover-index 4
```

文件选择时即开始上传。默认第 4 张推荐封面，序号从 1 开始，沿用默认裁剪。表单控件、协议或封面不符时停止。脚本等待裁剪动画、图片和画布就绪，确认三张预览图后才勾选协议。仅当同一裁剪弹窗仍打开且未变化时可再确认一次。通过后台组件自身校验后只调用一次普通保存。页面结构可能变化，禁止直接调用后台私有上传接口、复制登录凭据或跳过校验。

## 保存后的处理

1. 保存后只读轮询网关，比对新增身份，再核对后台状态。审核未完只重跑不带上传参数的查库命令。命令退出成功只表示完成检查。若出现 `blocked`、`attempt_unresolved` 或超时，检查原表单和素材库，停止自动写入。
2. 本地在 `~/.local/state/lov-publish-wechat-article/video-attempts/` 按账号、文件和标题的散列独占登记尝试。保护限同一用户和机器，不能阻止其他设备操作。即使网页提前中断也保留登记。确认未发生上传且需要再次操作时，先让用户核对，再从官方素材库处理，勿清除记录盲重试。
3. `bindingForReview` 是供逐项核对的建议。即使 `bindingMatched` 为真，仍须比对批准文件与实际画面、声音。工具不会写入绑定文件。核对后按[首次绑定和补回播放器](player-recovery.md)处理，保存原稿、重载并[回读](draft-patch.md)。
4. 脚本始终返回 `playbackVerified: false`。分别记录库内播放、图文预览和手机实播证据。只有在目标图文中验证过的播放器才能报告相应端可播放。
