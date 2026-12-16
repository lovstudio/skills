#!/usr/bin/env python3
"""Compile a public-safe product brief and drive the visible Seko creation Agent."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

ENTRY = "https://seko.sensetime.com/explore"


def clean(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("输入项需要非空文字")
    if re.search(r"(?i)(?:file://|/(?:Users|home|private|Volumes)/|[a-z]:\\|"
                 r"wxid_|@chatroom|[?&](?:token|key|sign|signature)=|Bearer\s+\S+|"
                 r"-----BEGIN [^-\n]*PRIVATE KEY|[A-Z_]*(?:API_KEY|SECRET|PASSWORD)\s*[:=])", value):
        raise ValueError("去掉本地路径、私聊标识和凭据后再使用")
    return value.strip()


def compile_brief(data):
    """Only selected fields go to the service. Never serialize project metadata or the transcript."""
    if not isinstance(data, dict):
        raise ValueError("任务必须为 JSON 对象")
    goal = data.get("goal")
    if goal not in ("launch", "validation"):
        raise ValueError("请选择 launch 或 validation")
    approach = data.get("approach", "story")
    if approach not in ("story", "showcase") or (approach == "showcase" and goal != "launch"):
        raise ValueError("作品集式介绍须选择 launch 和 showcase")
    fields = [("product", "产品"), ("problem", "原始需求"), ("audience", "观众"),
              ("status", "已实现和待验证的边界"), ("action", "结尾动作"),
              ("prototype", "产品原型或实物"), ("presenter", "出镜安排"),
              ("format", "片长、比例和风格"), ("style", "美术风格")]
    parts = ["在 Seko 原生无限画布里创建一个可继续编辑的项目，直接搭建工作流。",
             "任务　" + ("产品发布视频，讲清实际可用的功能。" if goal == "launch" else
                      "产品创意验证视频，标明设想，收集一个具体反馈。")]
    for k, label in fields:
        if k in data or k in ("product", "problem"):
            parts.append(label + "　" + clean(data.get(k)))
    if "language" in data:
        parts.append("语言与字幕　" + clean(data["language"]))
    elif data.get("audience_type") == "developer":
        parts.append("英文旁白、英文画面与界面，上英下简中双语字幕。保留真实界面，不伪造语言版本。")
    if "presenter" not in data:
        parts.append("可用旁白配真实操作，无需出镜。未经授权不合成具体人物。" if goal == "launch"
                     else "真人或授权数字人承担讲述。缺授权时保留出镜占位，不合成具体人物。")
    if goal == "launch":
        if approach == "showcase":
            parts.append("作品集式介绍。先并置不同作品，再展示各自的素材、剪辑选择和成品。保留各段的声音和节奏。区分实拍、示意和外部工具。")
            examples = data.get("examples")
            if not isinstance(examples, list) or not all(isinstance(item, dict) for item in examples):
                raise ValueError("examples 必须是案例数组")
            formats = set()
            for i, item in enumerate(examples, 1):
                kind, material, edit, result = (clean(item.get(k)) for k in ("format", "material", "edit", "result"))
                formats.add(kind.casefold())
                parts.append(f"{i}. {kind}　{material} → {edit} → {result}")
            if len(formats) < 2:
                raise ValueError("请提供不同片型的案例，单个案例可使用 story")
        else:
            parts.extend([
                "单产品介绍片。以已有脚本为准。未限定结构时，先让观众认出困扰，看到原有尝试仍留下的问题，再由真实发现和需要引出产品。",
                "跟住同一个对象，先提出一个具体选择，再演示输入、操作、响应和判断依据。先演示再给出只有产品才能查到的结果。区分历史记录、实测和示意。",
            ])
        parts.extend([
            "从观众角度演示第一步，结尾保留一个已核实的行动入口。未提供的地址、命令、数字和免费或开源承诺一律不编。网址、命令和二维码用已核实素材后期叠加。",
            "正片不加常驻创作者 Logo，署名只留在最后一镜。横竖版分别排版，台词、动作与字幕对齐。"
        ])
    for key, label in (("steps", "按顺序执行"), ("assets", "素材用途"), ("shots", "镜头要求")):
        rows = data.get(key, [])
        if not isinstance(rows, list):
            raise ValueError(key + " 必须为数组")
        if rows:
            parts.append(label + "\n" + "\n".join(f"{i}. {clean(s)}" for i, s in enumerate(rows, 1)))
    production = data.get("production")
    if production is not None:
        if not isinstance(production, dict) or not isinstance(production.get("shots"), list):
            raise ValueError("production.shots 必须为数组")
        if data.get("shots"):
            raise ValueError("只保留一份分镜表")
        parts.append("按镜头顺序策划")
        for i, shot in enumerate(production["shots"], 1):
            if not isinstance(shot, dict):
                raise ValueError("分镜必须为对象")
            parts.append(f"{i}. " + clean(shot.get("title")) + "　" + clean(shot.get("prompt")))
            if "voice" in shot:
                parts.append("旁白　" + clean(shot["voice"]))
    parts.extend([
        "先核对产品、受众、场景和关键动作。按产品短片拆解故事大纲、美术风格、主体列表、场景列表和分镜剧本。",
        "逐镜列出景别、画面动作、运镜、台词和声音，标明用到的主体与场景。未提供的参考标待补，不能虚构实测。",
        "在原生画布左侧集中摆放人物、产品、道具和场景，同一素材引用到所有用它的分镜。将待生成片段按分镜顺序横排，创建名为「视频」的组。",
        "给同镜头候选版本留出纵向位置。保留原版，待选片后只把入选片段按顺序添加到编辑器。",
        "本轮只搭建可编辑的画布。暂不付费生成媒体、导出、公开或发布。"
    ])
    return "\n".join(parts)


def drive(plan, mode, space, page):
    if not isinstance(space, int) or space < 1 or not re.fullmatch("p[1-9][0-9]*", page):
        raise ValueError("请提供当前 Ego 空间编号和已托管的页面编号")
    brief = compile_brief(json.loads(plan.read_text(encoding="utf-8")))
    obj = {"entry": ENTRY, "space": space, "page": page, "brief": brief, "mode": mode,
           "receipt": str(plan.with_suffix(".seko.sent.json")),
           "sha": hashlib.sha256(brief.encode()).hexdigest()}
    driver = Path(__file__).with_name("seko_driver.mjs").read_text(encoding="utf-8")
    source = driver.replace("export async function run(", "async function run(", 1)
    source += "\nawait run(" + json.dumps(obj, ensure_ascii=False) + ");\n"
    result = subprocess.run(["ego-browser", "nodejs"], input=source, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Ego Lite routes console.log to stderr on some hosts. Read only our sentinel.
    for line in (result.stdout + "\n" + result.stderr).splitlines():
        if line.startswith("SEKO_STATE "):
            return json.loads(line[len("SEKO_STATE "):])
    raise ValueError("Ego 没有返回页面状态，请在原空间核对页面和回执，切勿重复发送")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("--mode", choices=["preview", "prepare", "send"], default="preview")
    p.add_argument("--space", type=int)
    p.add_argument("--page", default="p1")
    args = p.parse_args()
    try:
        path = args.plan.resolve(strict=True)
        if args.mode == "preview":
            print(compile_brief(json.loads(path.read_text(encoding="utf-8"))))
            return
        print(json.dumps(drive(path, args.mode, args.space, args.page), ensure_ascii=False))
    except (ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
