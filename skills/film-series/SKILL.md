---
name: lov-film-series
description: >
  把一所学校、一座城、一门手艺或一件物品拍成系列微电影。说“飞越这所大学”“再做一集，换成灯塔”即可沿用片头和规格，重写人物故事，剪出带声音和字幕的成片。Create a short film series or make the next episode.
license: MIT
compatibility: "Local agent with media tools. Python 3.9+, Pillow, FFmpeg 6+ with libx264 and libass, ffprobe and a matching font. Optional Blender 4.5."
depends_on:
  - lov-branding-consistency
metadata:
  author: lovstudio
  version: "0.1.0"
  card_standard: lovstudio/skill-card/v1
  content_class: authored-prose
  tags: [filmmaking, storytelling, campus, editing, blender]
---

# 系列微电影 · Film Series

一集讲一个对象。让第一次来的人记住这里发生的一件事，让来过的人认出一个细节。从一句选题开始做，默认交能播放的片子。用户只要策划时按要求收住。

## Triggers

### Activate when

- “飞越这所大学，从门口出发，跟一个人走过四季。”
- “再做一集，换成灯塔。” 已有系列时从最近一次认可的交付接续。
- “一集一件老物件，先拍收音机。”
- “Create the next episode of our short film series about a night ferry.”

### Do not activate when

- 只改一条字幕、只导出已有成片、只问地理信息或只做产品操作演示。
- “做一个系列”没有媒介上下文且可能指图文或课程时，先核实媒介。

## 工作方法

### 1. 开一集

解析当前要求与项目，读 `skill.yaml`、[Profile](references/user-profile.md) 和 [协作边界](references/skill-composition.md)。优先级为本次要求、项目、Skill records、偏好、用户与品牌、默认。只把用户直接提出且希望今后沿用的设置用 `scripts/profile_store.py record` 写回并告知路径。单集素材和推断放项目内。

用当前安装目录作 `SKILL_DIR`。运行 `python3 "$SKILL_DIR/scripts/series.py" new ./films "夜班渡轮"`，将示例主题换成本集对象。选用已有系列的根，勿给每集另建根。读 `series.json` 和本集 `previous.json`。首次接手旧片先从画面和实际轨道还原规格，记录已用的题眼与结尾。前片的母版、脚本、片头和审片意见优先于猜测。先检查本地媒体、权限、磁盘、字体、工具和语音服务。只在无法靠现有信息判断且会影响结果时追问一个问题。

### 2. 找出只有这一集能发生的动作

读 [导演手记](references/directing.md) 与 [写作边界](references/authorship-integrity.md)。先列本集可核实的细节和可拍的动作，保留来源、相反证据、空白以及必须逐字引用的部分。分清实录、推断、虚构。比较两种开场，再选能用画面或声音回收的一种，直接往下做。

写全 `story`。遮住片名，把主体换成上一集。若台词和镜头照样通顺，重选能辨出此地或此物的动作。不要每集都拍成“初来者问，前辈答”。连续选题先分配不同人物关系、时间结构、声音和收尾，逐集验收。

### 3. 实际制作

- 先搜集本地与获准使用的素材，缺镜头时用宿主可用的摄影、动画、三维或生成工具补拍。对真实地点核方向、季节、建筑与拍摄日期。无法核实的地方不画成实景。不得从另一集挪用人脸、地标、名称或录音来填空。
- 如果系列从 Astra 输入开始，保留已有可复用的真实操作镜头，重新生成本集的输入与发送动作。逐帧核对输入框、候选项、输出预览和音效。不含私密历史。缺少实录时可制作明确标识的演绎片头，不能声称实录或某产品一键完成全片。新系列自行选择开场。
- 以主体动作和声响定剪辑点。远景交代位置，中景让人行动，近景给做事的证据。飞行镜头要有起点、方向、尺度变化和落点。若指定 Blender 建模，保留几何体、材质、摄影机和动画工程，另存到本集。剪辑工程与三维场景分别交付。
- 有对白时先试读最难的一句和最安静的一句，完整试听后再合成全片。不接受含混专名、平板播报、连读错位、机械尾音。换表演、换音色、换分句，保留原声和气口。无可用合规音源时做有声设计的预剪并说明缺口，不能将劣质系统朗读或无旁白片冒充配音成片。
- 用 `lov-branding-consistency` 在画面里检查创作型片名、旁白、字幕和片尾。保留转录原意及原名。署名与许可按素材要求落入片尾或交付清单。

### 4. 剪辑和交付

按 [制作与复检](references/edit.md) 填写本集 `episode.json`，运行 `check`、`build`、`verify`。脚本负责本地媒体的切点、混音、字幕、分镜和复检，创作、取材、拟音、配音和三维制作由你在宿主完成。需要时运行 `scripts/project.py` 并重开检查。若项目已有更合适的剪辑环境，沿用相同验收项并给出实测依据。

完整看一遍成片，静音看转场，戴耳机听一遍。抽看两版片头、字幕最密处、尾句、末帧和封面。报告成片与可编辑文件、实测时长、声音与授权状态、审片限制、当前集和上集的变化。不得把演绎写成亲历，把私下审片当作公开授权，或未经授权上传素材或影片。
