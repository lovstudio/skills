#!/usr/bin/env python3
"""Compile a concept plan to an editable local workflow. No network or accounts."""
import argparse
import base64
import json
from pathlib import Path

from concept_board import render

DIR = Path(__file__).resolve().parents[1] / "assets/product-concept"
MARK = "<!doctype html>\n<!-- lov-media-creator:workflow-v1 -->\n"
TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
         "avif": "image/avif", "webp": "image/webp", "mp4": "video/mp4",
         "webm": "video/webm", "mov": "video/quicktime", "m4a": "audio/mp4",
         "mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg"}


def compile_plan(plan, root, require_media=False):
    """Reuse the storyboard contract. Resolve local paths once per unique source."""
    root = root.resolve()
    render(plan, root, require_media)
    assets, ids = [], {}
    labels = plan.get("labels", {})
    if not isinstance(labels, dict):
        raise ValueError("labels 需要文件名与素材名的映射")

    def add(name, role):
        if not isinstance(name, str) or not name or Path(name).is_absolute():
            raise ValueError("请使用项目内的相对路径")
        path = (root / name).resolve()
        if root not in path.parents or not path.is_file() or not path.stat().st_size:
            raise ValueError("素材缺失、为空或越界：" + name)
        mime = TYPES.get(path.suffix.lower()[1:], "")
        if not mime or (role in ("voice", "music")) != mime.startswith("audio/"):
            raise ValueError("素材类型不匹配：" + name)
        if path not in ids:
            ids[path] = len(assets)
            assets.append(dict(name=str(labels.get(name, path.name)), role=role,
                               type=mime.split("/")[0],
                               url="data:" + mime + ";base64," +
                               base64.b64encode(path.read_bytes()).decode("ascii")))
        return ids[path]

    common = [add(x, "ref") for x in plan.get("references", [])]
    shots, start = [], 0
    for i, s in enumerate(plan["shots"]):
        if not isinstance(s.get("refs", []), list):
            raise ValueError("refs 应为逐镜参考文件列表")
        refs = common + [add(x, "ref") for x in s.get("refs", [])]
        takes = [add(x, "take") for x in s.get("takes", [])]
        shots.append(dict(name=str(s.get("name") or s["visual"][:14]), line=s["line"],
                          prompt=s["prompt"], visual=s["visual"], camera=s["on_camera"],
                          start=start, duration=s["seconds"], refs=list(dict.fromkeys(refs)),
                          takes=takes, use=takes[0] if takes else None, enabled=True))
        start = round(start + s["seconds"], 6)
    tracks = {k: dict(id=add(plan[k], k) if plan.get(k) else None, gain=1)
              for k in ("voice", "music")}
    info = {k: plan[k] for k in ("title", "product", "person", "presenter", "setting",
                                 "hypothesis", "audience", "action", "criterion")}
    return dict(info=info, assets=assets, shots=shots, tracks=tracks,
                order=list(range(len(shots))), positions={})


def build(plan, root, require_media=False):
    data = compile_plan(plan, root, require_media)
    safe = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page = (DIR / "workflow.html").read_text(encoding="utf-8")
    return MARK + page.replace("/*CSS*/", (DIR / "workflow.css").read_text(encoding="utf-8")) \
                      .replace("/*SCRIPT*/", (DIR / "workflow.js").read_text(encoding="utf-8")) \
                      .replace("<!--PLAN-->", safe, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--require-media", action="store_true")
    args = parser.parse_args()
    try:
        path = args.plan.resolve()
        output = path.with_suffix(".canvas.html")
        if path.suffix != ".json" or output.is_symlink() or (output.exists() and
                not output.read_text(encoding="utf-8").startswith(MARK)):
            raise ValueError("请使用独立 JSON 文件名，不能覆盖其他文件")
        output.write_text(build(json.loads(path.read_text(encoding="utf-8")), path.parent,
                                args.require_media), encoding="utf-8")
        print(output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
