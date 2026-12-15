# 在原草稿核对和补回播放器

只在已授权的公众号图文编辑器使用 `scripts/reuse_editor.py`。默认只读。脚本不上传文件、不接受协议、不点击保存或发表。编辑器自身可能自动保存，`--restore` 仍属于实际修改，须先取得用户对该篇稿件和这些素材的授权。

## 1. 核实文章包与目标

- 先按媒体流程完成审稿和微信转换，保留同一包内的 `manuscript.md`、`media.json`、审稿页、导出 HTML、`check/` 和 `editor/files.json`。脚本先运行 `verify_transfer`。若旧版清单缺少校验字段，重新审稿和转换，保留旧版备份。
- 按[已有草稿操作](existing-draft-operations.md)记录修改前快照、允许变化和必须保持的字段。先读现有播放器及其相邻段落。已有原生播放器的草稿优先就地改文字，不用纯图文 HTML 覆盖。
- 通过 `ego-browser skill` 查看当前指南，使用本次任务已授权、已打开目标草稿的空间和页签。核对公众号名称、草稿编辑页的数字 `appmsgid`、标题以及合集中选中的文章。用户接管、登录失效或无法唯一定位时停止。不要把完整编辑页地址、Cookie 或令牌写入命令和文件。
- 下文在 Skill 目录运行。`PACKAGE` 为文章包目录，`SPACE` 为已确认的空间编号，`PAGE` 为页签标识，`APPMSG_ID` 为编辑页草稿编号，`ACCOUNT` 为核实过的公众号名称。草稿 API 的 `media_id` 不可代替 `appmsgid`。

## 2. 首次绑定

缺少自有视频时先按[视频入库](video-library.md)检查素材库和审核状态。对照 `bindingForReview` 的文件、视频指纹及锚点，确认与实播内容一致后再纳入下面的绑定。若已有同名项或绑定冲突，先查清来源。

逐项核对 `editor/files.json` 中的标签、文件、SHA-256、段落和顺序。只处理明确授权的附件，未列入附件的本地审稿素材留在本地。优先复用素材库中核实过的原件。缺少已授权素材时另按授权流程处理，遇到协议或权利确认让用户决定。视频号使用已核实的原生组件，保留原身份与位置。

首次在原稿正确插入全部组件后，可只读生成建议。

```bash
python3 scripts/reuse_editor.py "$PACKAGE" --space "$SPACE" --page "$PAGE" \
  --appmsg-id "$APPMSG_ID" --account-name "$ACCOUNT" --suggest
```

`review_required` 仅表示数量、类型、段落与顺序可配对。逐个试听或观看，与本地批准的文件及微信素材库核对，尤其注意同一段落下的多个同类型素材。确认后把输出的 `bindingSuggestion` 对象单独存入文章包私有的 `editor/bindings.json`，为每项填入准确的素材库标题 `title`。脚本不写绑定文件，也不自动批准。无法确认映射时停止。

- 顶层 `title` 等于主稿标题。`entries` 按 `editor/files.json` 的原顺序逐项对应。每项包含 `label`、`type`（`audio` 或 `video`）、`fileHash`、`title`、`anchor` 和 `mediaHash`。
- `anchor` 取播放器前一个正文段落中唯一可定位的末句或整段，必须出现在导出 HTML 和编辑页。锚点可以共用，段落须唯一。若 Markdown 含链接等格式导致自动建议无法匹配，可按上述格式手动记录核实过的可见段落。调整段落后重新核对绑定。
- `fileHash` 取实际授权附件的 `sha256`。音频 `mp-common-mpaudio` 取 `voice_encode_fileid`，视频 `iframe.video_iframe` 取 `data-mpvid`。对标识字符串做 `JSON.stringify`，取 UTF-8 字节的 SHA-256 小写十六进制作为 `mediaHash`。标识须保留字符串类型，不能把数字字符串先转为数字。
- 视频号从已核验的微信 HTML 提取 `mp-common-videosnap`，按 `data-id`、`data-nonceid`、`data-username`、`data-pluginname`、`data-type` 的有序值核对身份，不写入文件附件绑定。若只有视频号，绑定文件保留顶层标题与空 `entries` 数组。

## 3. 先核对，再按授权补全

```bash
python3 scripts/reuse_editor.py "$PACKAGE" --space "$SPACE" --page "$PAGE" \
  --appmsg-id "$APPMSG_ID" --account-name "$ACCOUNT"
```

只读命令中 `--account-name` 可省略，省略时脚本不验证账号，须另行核对。只有返回 `missing` 且明确获准修改时才运行补全。此时账号名必填。

```bash
python3 scripts/reuse_editor.py "$PACKAGE" --space "$SPACE" --page "$PAGE" \
  --appmsg-id "$APPMSG_ID" --account-name "$ACCOUNT" --restore
```

脚本每次只处理当前素材列表中标题唯一、状态可用且原生指纹匹配的条目，在选中前与确认插入前复核。多个播放器共用一个锚点时，从末项向前补回缺失的前缀。已存在的组件不删除、不移动。每次插入后重新读取身份、位置、顺序及段落。若中途失败，先检查是否已部分插入或自动保存，不直接重试。

| 输出或错误码 | 如何处理 |
| --- | --- |
| `matched`（退出 0） | 当前页已匹配，无须补回。仍需核验持久化与播放。 |
| `missing`（退出 3） | 仅缺已绑定的音视频，按清单核对是否应补回。 |
| `review_before_save`（退出 0） | 当前页已插入，检查实际改动后再决定保存。 |
| `blocked`（退出 2） | 停止操作，查看 `code`。没有成功回执也可能已发生局部改动。 |
| `transfer_invalid`、`file_changed`、`binding_order` | 检查主稿、附件及导出清单。更换素材须重新审稿、核实权利并重新绑定，不能只改哈希。 |
| `wrong_draft`、`wrong_editor`、`wrong_account` | 核对编辑页、合集中选文和账号。页面不能可靠显示身份时停止自动补全。 |
| `channel_missing`、`unexpected_identity`、`player_position`、`editor_order` | 对照原快照核实原生组件和位置。视频号缺失时按已批准的原生组件另行恢复，不用本地视频代替。 |
| `source_anchor`、`editor_anchor`、`shared_anchor_gap` | 核对对应正文及共用段落。组内非前缀缺失须在编辑器按已确认位置人工处理。 |
| `library_*`、`unsafe_dialog`、`unexpected_selection` | 先检查弹窗、素材状态、同名条目和身份。材料列表不展示可核对的原生标识时改为人工核实，不凭同名插入。 |
| `browser_error`、`browser_unavailable`、`concurrent_change`、`insert_unverified` | 停在原页，检查任务空间、页面变化与部分修改。恢复后先只读复核。 |

## 4. 保存、重载和实播

按授权范围检查插入前后正文、图片、封面及非目标字段，再由操作者保存草稿。等待保存完成，重新打开同一草稿，核对账号和文章，使用最新页签标识重新执行第 3 节的只读命令。按照[文章状态契约](article-state-contract.md)比较前后快照，逐个检查播放器内容、位置与实播结果。若重载后仍缺失，保留证据并按上表处理，不覆盖原稿或新建替代草稿。

脚本回执保留 `verificationPending=true`，只证明当前编辑器所见。另行记录保存重载证据、实际手机预览播放情况，区分本地审稿、草稿回读和正式发布状态。未做手机实播时明确写明未验证。
