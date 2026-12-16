#!/usr/bin/env python3
"""Write the independent final review's input pack for an episode (the reviewer gets facts, never the maker's reasoning).

usage: review_brief.py EPISODE --name NAME --version v0.x [--out work/promo-review-input.md]

Lists the films, covers and contact sheets to inspect, the frame range of every scene with its recipe, the chapters, the SFX table
location and the pending slots that must stay pending, and appends the project constraints from references/review.md.
Hand the file to a clean-context review agent together with references/review.md; do not add notes about why things are the way
they are.
"""
import argparse
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("episode")
    ap.add_argument("--name", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    ep = Path(a.episode).resolve()
    tl = json.loads((ep / "work" / "remotion" / "public" / "data" / "timeline.json").read_text())
    sc = tl["sc"]
    d = ep / "deliverables" / a.version
    lines = [f"# 独立终检输入 · {a.version}", "",
             "## 被审对象", "",
             f"- 成片：`{d / (a.name + '-' + a.version + '.mp4')}`；无配乐版：同目录 `…-nobgm.mp4`；封面：同目录 `…-cover-34.png`、`…-cover-169.png`",
             f"- 联系表：`{ep / 'qc'}` 下 `sheet-{a.version}-*.jpg`",
             f"- {tl['width']}×{tl['height']}、{tl['fps']} fps、{tl['durationInFrames']} 帧；口播 0–{tl['speechFrames'] - 1} 帧，之后是共享品牌片尾（不审）。",
             f"- 状态：{'animatic（配音与出镜为占位，不算缺陷）' if tl.get('animatic') else '成片'}", "",
             "## 制作基准", "",
             f"- 设计 spec：`{ep / 'work' / 'promo-spec.md'}`；镜头规格：`{ep / 'work' / 'promo.json'}`；时间线：`timeline.json` 的 `sc` 字段",
             f"- 镜头组件：`{ep / 'work' / 'remotion' / 'src' / 'sc'}`；镜头目录：`{SKILL / 'references' / 'scene-catalog.md'}`",
             f"- 终检清单与项目约束：`{SKILL / 'references' / 'review.md'}`", "",
             "## 逐镜头帧区间", "", "| 镜头 | 句 | 版式 | 起止帧 | 组件 |", "| --- | --- | --- | --- | --- |"]
    for s in sc["scenes"]:
        if s["scene"] != "face":
            lines.append(f"| {s['id']} | {s['line']} | {s['layout']} | {s['from']}–{s['to'] - 1} | {s['scene']} |")
    lines += ["", "## 章节", ""] + [f"- {c['no']} {c['title']}：{c['from']}–{c['labelUntil'] - 1} 帧，降格于 {c['demoteAt']}" for c in sc["chapters"]]
    lines += ["", f"## 音效表", "", f"`timeline.json` → `sc.sfx`，共 {len(sc.get('sfx', []))} 条；来源清单在 `public/{sc.get('sfxDir', 'promo/sfx')}/`。"]
    out = Path(a.out) if a.out else ep / "work" / f"promo-review-input-{a.version}.md"
    out.write_text("\n".join(lines) + "\n")
    print(out)


if __name__ == "__main__":
    main()
