#!/usr/bin/env python3
"""Build a local, offline product storyboard from the project's shot list."""
import argparse
import json
import math
from html import escape
from pathlib import Path
from urllib.parse import quote

PRESENTERS = {"real": "真人出镜", "avatar": "数字人出镜", "none": "不出镜"}
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".avif"}
VIDEOS = {".mp4", ".mov", ".webm"}
MARKER = "<!doctype html>\n<!-- lov-media-creator:product-concept -->\n"


def field(obj, key, *, optional=False):
    value = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(value, str) or (not optional and not value.strip()):
        raise ValueError(f"请填写 {key}")
    return escape(value.strip())


def gallery(root, paths, label):
    if not isinstance(paths, list):
        raise ValueError(f"{label} 需要本地文件列表")
    items = []
    for i, name in enumerate(paths, 1):
        if not isinstance(name, str) or Path(name).is_absolute():
            raise ValueError(f"{label} 只接受相对路径")
        path = (root / name).resolve()
        if root not in path.parents or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"{label} 文件缺失、为空或越出画布目录：{name}")
        src = quote(path.relative_to(root).as_posix())
        choice = f"参考 {i}" if label == "参考" else ("选用" if i == 1 else f"备选 {i-1}")
        caption = f"{choice} · {escape(path.name)}"
        if path.suffix.lower() in PICTURES:
            media = f'<img loading="lazy" src="{src}" alt="{caption}">'
        elif path.suffix.lower() in VIDEOS:
            media = f'<video controls preload="metadata" src="{src}" aria-label="{caption}"></video>'
        else:
            raise ValueError(f"{label} 不支持该媒体格式：{name}")
        items.append(f'<figure>{media}<figcaption><a href="{src}">{caption}</a></figcaption></figure>')
    return '<div class="gallery">' + "".join(items) + "</div>" if items else ""


def render(data, root, require_media=False):
    title = field(data, "title")
    mode = data.get("presenter")
    if not isinstance(mode, str) or mode not in PRESENTERS:
        raise ValueError("presenter 应为 real、avatar 或 none")
    shots = data.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("shots 至少需要一个镜头")
    cards, lines, missing = [], [], []
    elapsed = 0
    visible = False
    for i, shot in enumerate(shots, 1):
        if not isinstance(shot, dict) or type(shot.get("on_camera")) is not bool:
            raise ValueError(f"镜头 {i} 请用 true / false 标明 on_camera")
        seconds = shot.get("seconds")
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError(f"镜头 {i} 的 seconds 应为正数")
        visible |= shot["on_camera"]
        kind = PRESENTERS[mode] if shot["on_camera"] else "场景"
        media = gallery(root, shot.get("takes", []), f"镜头 {i}")
        if not media:
            missing.append(str(i))
        line = field(shot, "line", optional=True)
        if line:
            lines.append(line)
        cards.append(f"""<article>
          <header><b>{i:02}</b><span>{elapsed:g}–{elapsed + seconds:g} 秒 · {kind}</span></header>
          {media}<h3>{field(shot, "visual")}</h3>
          <p class="line">{line or "无台词"}</p>
          <details><summary>拍摄或生成提示</summary><p>{field(shot, "prompt")}</p></details>
        </article>""")
        elapsed = round(elapsed + seconds, 3)
    if visible != (mode != "none"):
        raise ValueError("出镜安排与 presenter 不一致，请核对 on_camera")
    if missing and require_media:
        raise ValueError("下列镜头尚无画面文件：" + "、".join(missing))
    stage = f"待补画面 {len(missing)} 镜" if missing else "待目视核对"
    css = (Path(__file__).resolve().parents[1] / "assets/product-concept/board.css").read_text(encoding="utf-8")
    return MARKER + f"""<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:; media-src 'self' file:">
<title>{title} · 分镜审阅</title><style>{css}</style><body><main>
<header><strong>产品创意验证</strong><span>{len(shots)} 镜 · 约 {elapsed:g} 秒 · {stage}</span></header>
<h1>{title}</h1><p class="lead">{field(data, "hypothesis")}</p>
<section class="anchors">
<div><b>产品</b><p>{field(data, "product")}</p></div>
<div><b>{PRESENTERS[mode]}</b><p>{field(data, "person")}</p></div>
<div><b>场景</b><p>{field(data, "setting")}</p></div>
</section>{gallery(root, data.get("references", []), "参考")}
<h2>分镜</h2><section class="shots">{"".join(cards)}</section>
<h2>逐字稿</h2><p class="script">{" ".join(lines) or "无旁白与对白"}</p>
<h2>如何判断</h2><dl>
<dt>给谁看</dt><dd>{field(data, "audience")}</dd>
<dt>邀请</dt><dd>{field(data, "action")}</dd>
<dt>判断条件</dt><dd>{field(data, "criterion")}</dd>
</dl></main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="JSON shot list; HTML is written next to it")
    parser.add_argument("--require-media", action="store_true", help="require a visual file for every shot")
    args = parser.parse_args()
    try:
        plan = args.plan.resolve()
        output = plan.with_suffix(".html")
        if plan.suffix != ".json" or output.is_symlink() or (output.exists() and
                not output.read_text(encoding="utf-8").startswith(MARKER)):
            raise ValueError("请使用独立的 .json 文件名，不能覆盖其他文件")
        board = render(json.loads(plan.read_text(encoding="utf-8")), plan.parent, args.require_media)
        output.write_text(board, encoding="utf-8")
        print(output)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
