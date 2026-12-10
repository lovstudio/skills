« 2026-11-21 一次真实视频发布的记录（个人创作者账号，ego-browser 2.2.1 的 Page API，视口 1500×741、DPR 2）。
平台前端会改版，这里的每条都要能被当场的快照推翻——以页面为准，本文只用来省掉从零摸索的那几轮。
写明「本次读到 / 本次点过」的指 2026-11-21 这次运行；2026-12-02（一条横版成片）和 2026-12-07（一条竖版成片）补读的项单独标日期；
标 **未实测** 的没有走通或没有走到。
class 名带构建哈希后缀（如 `container-sGoJ9f`），下一次构建就会变，片段里一律按前缀 `[class*=...]` 或可见文字定位。 »

# 抖音视频发布页结构与可复用探针

| 页面 | 地址 | 怎么到 |
| --- | --- | --- |
| 创作者中心首页 | `https://creator.douyin.com/creator-micro/home` | 登录后落地页 |
| 上传页 | `https://creator.douyin.com/creator-micro/content/upload` | 首页「作品发布」卡片里的「发布视频」按钮同页跳转（2026-11-21 本次点过，由此核实入口） |
| 发布表单 | `https://creator.douyin.com/creator-micro/content/post/video?enter_from=publish_page` | 上传页提交视频后自动跳转 |
| 作品管理 | `https://creator.douyin.com/creator-micro/content/manage` | 侧边栏「内容管理」；**直链和重载都可用**（本次读到） |
| 上传说明 | `https://creator.douyin.com/creator-micro/content/quality_statement?enter_method=click` | 上传页「了解上传规则详情」，新标签页打开 |

## 和另外三个平台的差别

- **普通 DOM**：没有 wujie，没有 shadow root，`document.querySelector` 直接可用。组件库是 Semi Design
  （`semi-input`、`semi-select`、`semi-modal`、`semi-radio`），业务 class 带哈希后缀。
- **标题和简介是两个字段**：标题 `input`，简介是 editor-kit 富文本（`.editor-kit-container[contenteditable=true]`，
  每行一个 `.ace-line`），不是视频号的 `.input-editor`、B 站的 Quill，也不是小红书的 tiptap。
- **标题和简介在预览里拼成一段**：右侧预览读到的是「标题 + 空格 + 简介」，两处写同一句就会重复出现，见下文「简介」。
- **话题最多 5 个**，第 6 个点了不生成节点、只闪一下提示，见下文「话题」。
- **两个独立封面槽**（竖 3:4、横 4:3），默认都是视频首帧。
- **发布按钮是普通 `button`**，能按文字查到，不像小红书藏在 closed shadow root 里。
- **网页端没有「原创」控件**；声明类只有「自主声明」一个单选弹窗。

## 登录：扫码或验证码，交给用户

未登录打开 `creator.douyin.com` 是登录页：「扫码登录」二维码（抖音 App 扫一扫）和「验证码登录 / 密码登录」。
没有同机免扫的快捷登录，直接 `task.handOff()` 交给用户，不代填手机号、验证码或密码。本次用户扫码后约 45 秒归还控制权，
`task.waitForControl()` 正常 resolve。

登录后首页可能先弹「欢迎体验新版首页，新增智能创作能力」引导（`[role=dialog]`，按钮「1/2」「跳过」「下一步」），
它会挡住「发布视频」的点击（`<path> intercepts pointer events`）。点「跳过」即可，不涉及任何设置。

账号名读首页卡片（昵称和「抖音号：…」各一行），发布表单右侧预览里是 `@昵称`。

## 上传

上传页只有一个文件输入（本次读到）：

```text
input[type=file]  accept="video/x-flv,video/mp4,video/x-m4v,video/*,.flv,.avi,.wmv,.webm,.ts,.mp4,.mpeg4,.mov,.m4v,.mpg,.mkv,.m4"
祖先 DIV.container-drag-* < DIV.container-* < .semi-tabs-pane-active
```

断言只有一个再提交：

```js
const n = await page.evaluate(() => document.querySelectorAll('input[type=file]').length)
if (n !== 1) throw new Error('file input count ' + n)
await page.setInputFiles('input[type=file][accept*="video"]', [VIDEO_ABS_PATH])
```

**提交视频后立刻弹出浏览器定位权限请求**（本次 `setInputFiles` 那一轮就报
`A browser permission prompt for location access has appeared. The user now controls this task space`）。这是硬停：
通知用户按隐私优先点「拒绝」（地点可以在表单里按名称搜），`task.waitForControl()` 等归还，不 `takeOverTaskSpace()`。
用户处理后页面已在发布表单上，视频照常在传。2026-12-02 同一步没有弹这个请求，提交后直接到了发布表单；
弹不弹都按这一条准备，不要因为上一次没弹就省掉。

上传进度文案：2026-11-21 那条 30 MiB 的片子没观测到，接手后第一次读表单时已经没有进度条，只有底部一句「点击发布后，
如作品还在上传中，请勿关闭页面，等待上传发布完成。」。2026-12-02 传一条约 130 MB 的片子时，表单上读到过「85%」
「剩余时间：4秒」「取消上传」三行；转码提示长什么样仍没读到。

发布表单上同时有好几个文件输入（本次读到），**都不是**上传页那个：

| 用途 | 判据 |
| --- | --- |
| 重新上传视频 | `accept` 以 `video/` 开头，祖先含 `preview-button-*`（右侧「重新上传」） |
| 封面裁剪（表单主体） | `accept="image/png,image/jpeg,image/jpg"`，祖先 `cropUploadWrapper-*` |
| 封面编辑器「上传封面」 | 编辑器里 `[class*=selectArea] input.semi-upload-hidden-input`，见「封面」 |
| 封面编辑器「生成参考图」 | 同样的 `accept`，祖先 `list-*`，**不要用** |

`-replace` 结尾的 `semi-upload-hidden-input-replace` 是替换用的孪生 input，也不要用。

## 标题：真点击 + `insertText`，读 `value` 和计数器

```text
input.semi-input[placeholder="填写作品标题，为作品获得更多流量"]   maxLength = -1
计数器：同一个 .semi-input-wrapper 里的 .semi-input-suffix，文本「n/30」
```

本次写法：`page.click(选择器)` → `page.keyboard.insertText(标题)`，约 1.2 秒后读到 `value` 为整句、计数器 `17/30`，
下一轮（已失焦）复读不变。上限 30 只来自计数器，没有撞过线，超了页面怎么提示 **未实测**。

## 简介：editor-kit，按 `.ace-line` 逐行回读

```text
.editor-kit-container.editor-comp-publish[contenteditable=true][data-placeholder="添加作品简介"]
  > .ace-line > [data-line-wrapper] > span[data-leaf] > span[data-string]
计数器：.toolbar 下的 div，文本「n / 1000」
```

- 写：`page.click(编辑区)` → `keyboard.insertText(第一行)` → `keyboard.press('Enter')` → `insertText(第二行)`。
  两行 17 + 17 字读到 `35 / 1000`，**换行计 1**。
- 整段替换：点进编辑区后 `keyboard.press('ControlOrMeta+a')` 再 `insertText(新文本)`，本次走通，只替换编辑区内容。
- 读：逐个 `.ace-line` 取 `innerText`，去掉 `​`（每行末尾都有一个 `data-enter` 零宽字符）和 NBSP；
  话题节点要先从克隆里删掉再取正文，见下文的整表读取。

### 标题和简介别写同一句

右侧「预览视频」里读到的是 `标题 + " " + 简介`。本次先把冻结钩子两行整段写进简介、第一行同时当标题，预览读到：

```text
一张照片，能只用旋转的圆画出来吗？ 一张照片，能只用旋转的圆画出来吗？
想用你自己的照片，也做一条同款吗？
```

改成「标题 = 第一行，简介 = 第二行 + 话题」后预览是一整句。从别的平台继承两行钩子时就这么拆，并在终稿确认里列为平台适配。

## 话题：「#添加话题」+ 联想项**按名称全等**点选，最多 5 个

1. 光标要在简介末尾。写完简介接着加话题，**中间不要再点编辑区**：`insertText` 写完光标就在末尾，要另起一行按一次 `Enter`；
   点选联想之后光标也还在末尾，5 个话题可以连着加（2026-12-07 走通）。每加一个之前先跑下面的光标检查，不在末尾就不加。
2. 点工具栏 `[class*=toolbar-button]` 里文字为「#添加话题」的按钮：在光标处插入一个 `#`，焦点留在编辑区。
3. `keyboard.insertText(话题名)`，联想列表挂在 `.mention-suggest-mount-dom` 里。
4. 每一项是 `div.tag-hash-*`，名称在 `span[class*=tag-hash-view-name]`，热度在 `span[class*=tag-hash-view-count]`
   （如 `5356.3万`、`0`）。**按名称 span 全等找行**，行是名称 span 的 `parentElement.parentElement`。
5. 等列表稳定：连续两次（间隔约 0.5 秒）读到的名称序列相同、且含目标名，再取 rect；断言 `elementFromPoint` 落在这一行、
   且命中处所在行的名称就是目标名，真鼠标点一次。
6. 下一轮读 `[data-mention="#"]` 节点：新增一个、文本为 `#名称`（两侧各有一个 NBSP），节点本身 `contenteditable=false`。
   再逐行读一遍正文：话题插错了地方时，光看节点看不出来。

```js
// 光标检查：在最后一行，且后面没有字，才算在末尾
const caret = await page.evaluate(() => {
  const ed = document.querySelector('.editor-kit-container[contenteditable=true]')
  const s = getSelection()
  if (!ed || !s || !s.rangeCount || !s.isCollapsed) return { ok: false, why: 'no caret' }
  const last = [...ed.querySelectorAll(':scope > .ace-line')].pop()
  if (!last || !last.contains(s.anchorNode)) return { ok: false, why: 'not in the last line' }
  const r = document.createRange()
  r.setStart(s.anchorNode, s.anchorOffset)
  r.setEndAfter(last.lastChild || last)
  const rest = r.toString().replace(/[\u200b\u00a0\s]/g, '')
  return { ok: rest === '', rest }
})
```

踩过的三个坑，前一个是 2026-12-07，后两个是本次：

- **`ControlOrMeta+End` 移不动光标**：在 macOS 上点一下编辑区再按它，光标仍停在点中的地方，`Enter` 和话题都插进了简介中间。
  那次要写「参观软装设计公司……」，结果成了「参观软装 #室内设计」「 #软装设计 设计公司……」两行，而第一个话题的节点检查是过的。
  修法：点编辑区 → `ControlOrMeta+a` → `insertText(整段简介)`，话题节点会一起清掉，再从头加。
- **按容器直接子元素找候选会点错**：`.mention-suggest-item-container-*` 下面只有一个包住整张列表的 `div`，它的第一行文字
  恰好是第一项的名字。拿它的中心点去点，落在列表中部，生成的是「#傅里叶级数计算」而不是「#傅里叶级数」，而断言
  `wrapper.contains(hit)` 照样为真。必须按名称 span 定位到行。
- **点的时候列表还在刷新**：第 6 个「Agent」点下去没生成节点，列表随即换成按「A」检索的结果（爱情、安全……），
  看上去像点击时机不对。装上提示记录器重试才读到真正原因，见下条。

### 第 6 个话题只闪一下「最多可添加5个话题」

第 6 个话题点了候选后：不生成节点，输入的 `#Agent` 留在简介里成了**纯文本**，前端只闪出一句「最多可添加5个话题」，
截图里看不到。点之前在页面里装一个 `MutationObserver` 记录新增节点文字，才能抓到这种一闪而过的提示：

```js
await page.evaluate(() => {
  window.__dyLog = []
  window.__dyObs?.disconnect()
  window.__dyObs = new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) {
    const t = (n.innerText || n.textContent || '').trim()
    if (t && t.length < 120) window.__dyLog.push({ at: Date.now(), t })
  } })
  window.__dyObs.observe(document.body, { childList: true, subtree: true })
})
// …点击之后
const log = await page.evaluate(() => window.__dyLog.map((x) => x.t))
```

话题数在预检里就卡住：`check_copy.py --platform douyin` 超过 5 个报 error `topics_too_many`。

### 删掉选错的话题或残留的纯文本

按 `Backspace` 之前先过上面的光标检查，光标不在末尾会删到别的字；过不了就整段重写（`ControlOrMeta+a` → `insertText`）。

- 话题节点是原子节点：光标在末尾时第一下 `Backspace` 删掉节点后的空格，第二下删掉整个节点（本次读到节点数 1 → 0）。
- 没生成节点的 `#Agent` 是 6 个普通字符：先 `Escape` 关掉联想，确认光标在末尾，再 `Backspace` × 6。
- 删完读一次节点集合、逐行正文和计数器（本次：5 个节点、`50 / 1000`）。

计数器把话题连同 `#` 一起算进去：17 字正文 + 换行 + 5 个话题读到 `50 / 1000`。

### 不要碰的东西

- 简介下方「推荐」一排话题 chip（本次是 `#网页设计`、`#初学ps` 之类，与片子无关）：点了就会加进话题，占掉 5 个名额。
- 「官方活动」卡片：会把作品挂到活动上，用户没要求就不点。
- 「快速填写」按钮：没试过，可能覆盖标题和简介。

## 封面：竖 3:4 + 横 4:3 两个独立槽

表单主体「设置封面」一行（本次读到）：

```text
[class*=coverControl]  > [class*=cover-]（缩略图，文字「选择封面」）+ [class*=cover-tip]「竖封面3:4」
[class*=coverControl]  > …                                        + [class*=cover-tip]「横封面4:3」
[class*=recommendContainer]「Ai智能推荐封面」：平台生成的候选，右下角带「AI」角标
```

- 两个槽默认都是视频首帧。本期首帧是黑场，留默认就等于没有封面；右侧「发文助手」提示「横/竖双封面缺失」。
- 「Ai智能推荐封面」是平台用 AI 生成的图，不是批准封面，不要点。
- 点槽位缩略图打开编辑器 `.dy-creator-content-modal-content`：顶部「设置竖封面 / 设置横封面」两个 tab；左栏
  AI封面 / 模板 / 贴纸 / 标题 / 文字 / 滤镜；中间是裁切框和视频帧时间轴，时间轴右侧「上传封面」；右栏「竖封面预览（3:4）」；
  底部「封面检测」「完成」「设置横封面」。
- 「上传封面」对应的 input：`[class*=selectArea] input.semi-upload-hidden-input`
  （`accept="image/png,image/jpeg,image/jpg,image/bmp,image/webp,image/tif"`）。同一弹窗里还有一对 accept 完全相同的 input
  属于左下「生成参考图」，选错会把封面当成 AI 参考图。
- 只看不改时用右上角 `svg[class*=close]` 关闭：本次关掉后两个槽仍是「选择封面」，没有保存任何东西。

### 已实测的上传顺序（2026-11-21，前后换过两轮封面）

**第一次设置（两个槽都还是「选择封面」）**：编辑器是两步式，顶部「设置竖封面 / 设置横封面」是步骤条
（激活项 class 含 `step-active`），底部按钮「封面检测 / 完成 / 设置横封面」。

1. 点「竖封面3:4」槽的缩略图（先断言 `elementFromPoint` 落在缩略图里）→ 等 `.dy-creator-content-modal-content` 出现；
2. 断言激活步骤是「设置竖封面」、`[class*=selectArea] input.semi-upload-hidden-input` 恰好 1 个，`setInputFiles` 传 3:4；
3. 截图：批准封面铺满裁切框，右侧「竖封面预览（3:4）」网格里标题完整；
4. 点底部「设置横封面」进入第二步。页面顶部闪出「已优先同步竖封面底图和素材。效果不满意？一键清空素材」——
   平台先把竖封面底图搬到了横封面画布上；
5. 断言激活步骤是「设置横封面」、预览是「横封面预览（4:3）」，再传 4:3。新图整张盖掉同步过来的底图，画布显示的就是 4:3 原图；
6. 点「完成」（断言命中后真鼠标点一次）。弹窗关闭，两个槽缩略图换成新地址、「选择封面」字样消失，
   槽上方先显示「封面检测中70%」，约十几秒后变成「封面效果检测通过」，「发文助手」显示「封面检测通过 / 暂未发现封面低质问题」。

**已经设过封面后再换**：点哪个槽就只打开那个槽，编辑器变成单槽模式——标题只有「设置竖封面」或「设置横封面」，
没有步骤条（按 `step-active` 断言会落空），底部按钮是「重新检测 / 取消 / 完成」。断言标题与预览文字
（「竖封面预览（3:4）」/「横封面预览（4:3）」）后照样用 `selectArea` 那个 input 上传，新图整张替换旧图，不会叠层。

- **上传后画布更新可能要 8 秒左右**：第二轮换横封面时，`setInputFiles` 之后 4 秒截图仍是旧图，8 秒时才换成新图；
  `input.files` 读到的一直是空数组，不能当证据。等够时间再截图，没变也不要重复上传，先再等一轮。
- 验收以截图为准：裁切框里是批准封面、两种信息流预览卡片（右侧「预览封面/标题」里的「横封面 / 竖封面」切换）标题和人像完整、
  槽上方「封面效果检测通过」。

### 横版视频：横封面槽排在前面（2026-12-02）

传的是横版成片时，「设置封面」一行的顺序反过来：第一个 `[class*=coverControl]` 是「横封面4:3」（缩略图约 160×147），
第二个才是「竖封面3:4」（约 90×147）；11-21 那条竖版是竖槽在前。所以**按 `[class*=cover-tip]` 的文字认槽，不按位置**。
按「第一个槽是竖封面」去点，3:4 的图就进了横槽。

- 两个槽都还是「选择封面」时，编辑器仍是两步式：点「竖封面3:4」槽进到「设置竖封面」这一步，底部按钮「封面检测 / 完成 / 设置横封面」；
  进到第二步后底部是「设置竖封面 / 完成」。上面「第一次设置」的 1–6 步照走。
- 这次数了弹窗里的文件输入，一共 4 个：`list-*` 下两个（「生成参考图」和它的 `-replace` 孪生），`selectArea-*` 下两个
  （「上传封面」和它的 `-replace` 孪生）。`[class*=selectArea] input.semi-upload-hidden-input` 仍恰好命中 1 个。
- 编辑器左栏多了「为你推荐」：平台按视频自己生成的封面，带「AI」角标，上面还有平台配的标题字。它和表单上的
  「Ai智能推荐封面」一样不是批准封面，不要点。表单上那一排这次打开时还在「生成中」，不用等它。
- 点「完成」后槽上方先是「封面检测中0%」，随后「封面效果检测通过」，「发文助手」显示「封面检测通过 / 暂未发现封面低质问题」。

## 合集

一行两个 `semi-select`：类型「合集」+「请选择合集」。本次账号没有合集，「请选择合集」展开后只有「不选择合集」。
创建合集的入口与表单、合集名上限 **未实测**；需要新建合集时按 SKILL.md 的合集口径先问用户。

## 自主声明：单选弹窗，含生成素材时选「内容由AI生成」

点「请选择自主声明」打开 `.semi-modal.semi-modal-small`「对作品内容添加声明」，单选（本次读到原文）：

```text
内容由AI生成
内容为个人观点或见解
内容为转载信息
内容含营销推广信息
虚构演绎，仅供娱乐
无需添加自主声明
```

按钮「取消」「确定」。点「取消」关闭后表单仍显示「请选择自主声明」（本次读到）。含生成素材时选「内容由AI生成」再点「确定」，
读回表单显示的文本写进字段表（选后显示什么未实测）；没有生成素材、或 Profile 的 `generated_content_label.douyin` 为 `skip` 时保持未添加，
`skip` 且含生成素材时按 SKILL.md「生成内容标注按平台规则如实标」写明「含生成素材，按偏好未标注」。2026-11-21 自主声明留空照样发布成功，没有被拦下。

## 扩展信息

- 「视频章节」（2026-12-02 新读到的一行，文案「为进度条增加章节信息，让视频结构更清晰」「已添加的章节数量会在这里显示」）：
  没有打开过，用户没要求不填；章节怎么写 **未实测**。
- 「添加标签」：类型 `semi-select`（选项 位置 / 影视演艺 / 小程序 / 标记万物，默认「位置」）+ 输入框「输入地理位置」。
  用户没要求就不填；按名称搜索地点的写法 **未实测**。2026-12-02 输入框下面多了一排「为你推荐：」的附近地点，
  没有弹定位权限时也在；点了就会填进位置，用户没要求不点。
- 「关联热点」：「点击输入热点词」，用户没要求不填。

## 发布设置：单选是 checkbox 实现的

三组单选都是 `label[class*=radio-] > input[type=checkbox].radio-native-*`，选中态读 `input.checked`（本次默认值）：

| 组 | 选项（input.value） | 默认 |
| --- | --- | --- |
| 谁可以看 | 公开（0）/ 好友可见（2）/ 仅自己可见（1） | 公开 |
| 保存权限 | 允许（1）/ 不允许（0） | 2026-11-21 读到「允许」，2026-12-02 读到「不允许」 |
| 发布时间 | 立即发布（0）/ 定时发布（1） | 立即发布 |

用户没要求就保持页面读到的值，不改，并把读到的值写进字段表。保存权限两次读到的不一样，原因没查
（平台改了默认，还是账号侧记住了设置，都有可能），所以不要照表里的「默认」去改它。定时发布的时间控件 **未实测**。

表单里还有隐藏的「付费视频」开关、售价和付费标题（`maxLength 28`，默认 `@昵称的付费视频`），尺寸为 0，不要碰。

## 一次读完整个字段表

本次在页面上跑通，终稿确认与提交前复读都用它：

```js
const form = await page.evaluate(() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 }
  const t = (e) => (e ? (e.innerText || e.textContent || '') : '').replace(/[​]/g, '').replace(/ /g, ' ')
  const leaf = (s) => [...document.querySelectorAll('body *')].find((e) => e.childElementCount === 0 && e.textContent.trim() === s && vis(e))
  const title = document.querySelector('input[placeholder="填写作品标题，为作品获得更多流量"]')
  const ed = document.querySelector('.editor-kit-container[contenteditable=true]')
  const topics = [...ed.querySelectorAll('[data-mention="#"]')].map((e) => t(e).trim())
  const lines = [...ed.querySelectorAll(':scope > .ace-line')].map((l) => {
    const c = l.cloneNode(true); c.querySelectorAll('[data-mention]').forEach((m) => m.remove()); return t(c).trim()
  })
  const radios = {}
  for (const g of ['谁可以看', '保存权限', '发布时间']) {
    let row = leaf(g); while (row && !row.querySelector('label[class*=radio-]')) row = row.parentElement
    radios[g] = row ? [...row.querySelectorAll('label[class*=radio-]')].filter((l) => l.querySelector('input').checked).map((l) => t(l).trim()) : null
  }
  const covers = [...document.querySelectorAll('[class*=coverControl]')].map((c) => {
    const img = c.querySelector('img')
    return { slot: t(c.querySelector('[class*=cover-tip]')).trim(), label: t(c).split('\n')[0].trim(), img: img ? img.src.split('?')[0].slice(-60) : null }
  })
  const sel = [...document.querySelectorAll('.semi-select')].filter(vis).map((e) => t(e).trim())
  const counter = (re) => [...document.querySelectorAll('body *')].filter((e) => e.childElementCount === 0 && re.test(e.textContent)).map((e) => e.textContent.trim())[0]
  return {
    url: location.href,
    account: t([...document.querySelectorAll('body *')].find((e) => e.childElementCount === 0 && /^@/.test(e.textContent.trim()) && e.getBoundingClientRect().x > 1080)).trim(),
    title: title.value, titleCounter: title.closest('.semi-input-wrapper').querySelector('.semi-input-suffix').innerText,
    descLines: lines, descCounter: counter(/^\d+\s*\/\s*1000$/), topics, covers,
    collection: sel.slice(0, 2), declare: leaf('请选择自主声明') ? '未添加' : 'see page', radios,
    errors: [...document.querySelectorAll('[class*=error], .semi-form-field-error-message')].filter(vis).map((e) => t(e).trim()).filter(Boolean),
  }
})
```

- `account` 取右侧预览里 `@` 开头的那一行，只适用于本次 1500 宽的视口；视口变窄时先截图确认预览栏位置。
- `covers[].img` 是缩略图地址尾部。两个槽默认是同一个首帧地址；上传批准封面后应各自换成新地址，且「选择封面」字样消失。
- `declare` 只区分「未添加」与已选；选了别的项时去页面上读原文。

## 发文助手「快速检测」（2026-12-02）

表单右侧「发文助手」里的「快速检测」是平台在发布前用机器扫一遍作品。字段表「发文助手」一行记的就是它的结论原文。

- 第一次的结果可能是检测失败，原文「作品检测失败 / 抱歉，当前检测人数过多，请稍后再试」。这次点了一次「重新检测」就出了结论。
  「重新检测」不是 `button`，是一个 `<p>`（class 以 `btn-`、`onlyQuickContentBtn-` 开头），按 `innerText` 全等找，
  断言只有 1 个、`elementFromPoint` 命中后真鼠标点一次。点过一次还是失败的情况 **未实测**：照录原文，不反复点。
- 面板里的结论是截断的（这次是「待优化点 / 涉及不适宜展示的内容: 作品违反《抖音社区自律公约》。请遵...详情」），全文在「详情」里。
  「详情」是一个没有 `href` 的 `a.semi-typography-ellipsis-expand`，点了在当前页弹出 `.semi-modal-content`「作品快速检测详情」，
  地址不变。读完截图，用右上角的 `button.semi-button-tertiary`（里面是 `svg.semi-icons-close`）或底部「我知道了」关掉。
- 这次详情弹窗的全文：

  ```text
  检测结果  已获取全部作品建议。由机器检测提供结果，在检测范围内发现以下优化项，作品审核通过率较低
  待优化点  涉及不适宜展示的内容 / 画面 / 作品违反《抖音社区自律公约》。请遵守相关规定，与我们共同维护抖音社区的健康良好氛围
  修改建议  删除/替换作品中不符合社区规范的内容后，可重新检测，发文小助手将为你持续产出建议
  检测范围  基本社区规范 / 无危险行为、无青少年不良行为、无引人不适内容、无违法违规内容、无色情低俗内容、无诱导互动内容、符合公序良俗
  ```

  它只说到「画面」，没有指出是哪一段、哪一帧。
- 结论怎么处理，见 [抖音约束](platform-constraints.md)「发文助手的检测结论」：只作记录，带违规字样也不因它停下。

## 发布

主提交是表单底部的普通 `button`，文字「发布」（`button[class*=primary]`，旁边是「暂存离开」）。导航里还有一个文字是
「作品发布」的按钮（2026-12-02 读到），按文字找主按钮时用**全等**「发布」并断言只命中 1 个，不用 `includes`。表单滚在顶部时它在视口外
（本次读到 `y=1285`、视口高 741），按 [浏览器工作流](../browser-workflow.md)「视口外的按钮」：
第一轮 `scrollIntoView({ block: 'center', behavior: 'instant' })`，第二轮重读 rect，断言在视口内、`elementFromPoint` 命中、
`disabled === false`，真鼠标点一次（本次 `(452, 645)`）。

点之前装上提示与请求记录器（`MutationObserver` 记新增节点文字，再包一层 `fetch` / `XMLHttpRequest`），本次点完读到：

```text
提示：正在发布 → 发布成功 / 分享给朋友
请求：POST /web/api/media/aweme/create_v2/?read_aid=2906&…   返回 {"item_id":"<作品 ID>","status_code":0}
页面：跳到 https://creator.douyin.com/creator-micro/content/manage?enter_from=publish
```

`item_id` 就是作品 ID。提示、接口返回和跳转都只证明提交成功，状态以作品管理列表为准。点之前同一页还会请求
`/aweme/v1/open/publish/limit_app_groups/`（「同时发布到」其他应用的授权列表，本次为空），不用理会。

2026-12-02 复核：`create_v2` 是在 `XMLHttpRequest` 那一层抓到的，只包 `fetch` 抓不到，两层都要包。跳到作品管理是页内
路由切换，不是整页加载，装在页面里的记录器跳转后还在，可以接着读。

本次没有出现任何确认弹窗，自主声明留空也没有被拦下。

## 作品管理：回读与查重

`https://creator.douyin.com/creator-micro/content/manage`，直链和重载都可用。**2026-12-02 读到列表已经改版**：已发布的卡片上不再有
状态文字，状态要靠顶部「审核状态」筛选来读。11-21 的旧结构留在本节末尾备查。

### 卡片（2026-12-02）

- 卡片根节点按 `[class*="video-card-v2"]` 找（class 是 `creator-work-card-… video-card-… video-card-v2-… creator-diagnose-card-…` 一串）。
  卡片里面还有同前缀的子节点，**只取最外层**。部件是 `creator-work-card__cover / __title / __labels / __publish / __metrics / __summary`。
- 一张卡片的文字依次是：时长 → 标题那一段（11-21 读到的是「标题 + 空格 + 简介 + 话题」）→ 编辑作品 / 设置权限 / 作品置顶 /
  分享 / 删除作品 → 发布时间（如 `2026年12月02日 20:37`）→ 播放 / 点赞 / 评论 / 分享 / 收藏，各带数字。卡片里没有作品链接。
- **已发布的卡片上没有状态文字**，`creator-work-card__labels` 是空的。审核中的卡片在发布时间后面多一行「审核中」，过审后这行就没了
  （2026-12-07）。未通过的卡片带状态字：2026-12-10 在「未通过」筛选下读到卡片文字依次是时长、「不适宜公开」、标题那一段，没有理由，
  也没有「申诉」字样。没有字仍然不等于已发布，状态照旧按筛选读。
- 旧选择器 `[class*=video-card-info]`、`[class*=info-status]` 现在都命中 0 个，查不到也不报错。
- 列表一次只渲染 12 张。顶部「作品 (n)」是总数，**切到任何筛选它都不变**，不能拿它判断筛选有没有生效。
- 任何列表的末尾都有一句「没有更多作品」，有卡片时也在。判空看卡片数是不是 0，不看这句话。

### 状态：切「审核状态」筛选（2026-12-02 走通，12-04 复读）

筛选触发器是 `[class*="manage-v2-status-select"]`（一个 `div.dy-creator-content-select`，没选时显示占位文字「审核状态」），
选项是 `.dy-creator-content-select-option-text`：全部 / 已发布 / 审核中 / 未通过。选中后触发器显示所选项的文字，选「全部」时变回「审核状态」。

```js
async function pick(page, label) {
  const trig = await page.evaluate(() => {
    const e = document.querySelector('[class*="manage-v2-status-select"]')
    if (!e) return null
    e.scrollIntoView({ block: 'center', behavior: 'instant' })
    const b = e.getBoundingClientRect()
    return { x: Math.round(b.x + b.width / 2), y: Math.round(b.y + b.height / 2) }
  })
  if (!trig) throw new Error('审核状态筛选不在')
  await page.mouse.click(trig.x, trig.y, { label: 'open review status filter' })
  await page.waitForTimeout(800)
  const opt = await page.evaluate((label) => {
    const os = [...document.querySelectorAll('.dy-creator-content-select-option-text')]
      .filter((e) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 })
    const hit = os.filter((e) => (e.innerText || '').trim() === label)
    if (hit.length !== 1) return { error: 'match ' + hit.length, names: os.map((e) => (e.innerText || '').trim()) }
    const b = hit[0].getBoundingClientRect()
    const x = Math.round(b.x + b.width / 2), y = Math.round(b.y + b.height / 2)
    const at = document.elementFromPoint(x, y)
    return { x, y, ok: !!at && (at === hit[0] || hit[0].contains(at) || at.contains(hit[0])) }
  }, label)
  if (opt.error || !opt.ok) throw new Error(label + ' ' + JSON.stringify(opt))
  await page.mouse.click(opt.x, opt.y, { label: 'choose review status' })
  await page.waitForTimeout(3500)
  return page.evaluate(() => {
    const all = [...document.querySelectorAll('[class*="video-card-v2"]')]
    const roots = all.filter((e) => !all.some((o) => o !== e && o.contains(e)))
    const trig = document.querySelector('[class*="manage-v2-status-select"]')
    return {
      trigger: trig ? trig.innerText.trim() : null,
      head: ((document.body.innerText || '').match(/作品\s*[（(]\s*\d+\s*[)）]/) || [''])[0],
      cards: roots.map((c) => c.innerText.split('\n').map((s) => s.trim()).filter(Boolean)),
    }
  })
}
```

- 读回的 `trigger` 等于所选项的文字，才算筛选生效；之后在 `cards` 里按标题 + 发布时间 + 时长找本期条目。
- 三个筛选都读一遍再下结论：只在「已发布」下找到 → `published`；在「审核中」下找到 → `platform_pending`；在「未通过」下找到 →
  `publish_failed`。读完选回「全部」。
- 只读「全部」判不了已发布：卡片带「审核中」能说明还在审，没带字只说明它进了列表。

### 新作品进列表：快的几十秒，慢的两三分钟

2026-12-02：20:37:46 点「发布」→ 20:38 重载，「作品 (n)」没变、没有本期卡片 → 20:40 再重载，计数加 1，本期在第一张 →
20:41 在「已发布」筛选下找到它，「审核中」筛选下 0 张（这次没有读到过「审核中」）。2026-12-04 凌晨复读，它仍在「已发布」下。
11-21 那次是约 1 分钟后出现。2026-12-07 最快：19:57 提交，半分钟内本期就在第一张、带「审核中」，「审核中」筛选下也有它；
19:59 复读，那三个字没了，它在「已发布」下。提交后十几秒在列表里找不到不代表没发出去：隔一两分钟重载再读，**不要再点一次发布**。

### 2026-11-21 的旧结构（备查）

当时卡片是 `[class*=video-card-info]`，状态在卡片里的 `[class*=info-status]`，文字依次是时长 → 「标题 + 空格 + 简介 + 话题」→
操作入口 → 发布时间 → 状态 → 数据。提交前「作品 (3)」、没有本期条目；约 1 分钟后重载读到「作品 (4)」，第一张就是本期：

```text
00:54 | 一张照片，能只用旋转的圆画出来吗？ 想用你自己的照片，也做一条同款吗？ #傅里叶级数 #傅里叶变换 #数学之美 #数学可视化 #AI创作 | 编辑作品 | … | 2026年11月22日 00:00 | 审核中
```

状态原文「审核中」，约 8 分钟后再重载同一张卡片读到「已发布」。很早的作品当时没有状态节点。页面要是又改回卡片带状态字的样子，
按卡片原文读，并把读到的结构记回本节。

## 账号探针跟着预览栏变

右侧预览栏在「预览视频」时显示 `@昵称`，切到「预览封面/标题」后只显示昵称（没有 `@`），整表读取里的 `account` 就会读成空串。
空串时去首页卡片或切回「预览视频」再读，不要把空串当成账号不符。
