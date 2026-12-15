#!/usr/bin/env python3
"""生成本地播放审稿页，或将已经审阅的版本转换为微信复制态 HTML 和原生媒体清单。"""

import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
SLOT = re.compile(r"^::media\[([a-zA-Z0-9_-]+)\]$", re.MULTILINE)
MIME = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".png": "image/png",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
}
UNSAFE = re.compile(
    r'::media\[|<(?:video|audio|script|iframe|embed|object|form|base|mp-common-mpaudio)\b|data:(?:audio|video)/|file:/{1,3}|(?:javascript|vbscript):|(?:^|[\s"\'(=])(?:/(?:Users|home|private|tmp|Volumes)/|[A-Z]:[\\/]|~/)|[?&](?:access_token|auth_token|token|api_key)=',
    re.IGNORECASE,
)


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def js(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2)


def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    os.replace(f.name, p)


def cmd(args, stdin=None):
    env = os.environ.copy()
    # A legacy LOVPEN_CLI pointing at the wrapper would make it invoke itself.
    if Path(env.get("LOVPEN_CLI", "")).name == "run_lovpen_cli.py":
        del env["LOVPEN_CLI"]
    res = subprocess.run(
        [str(a) for a in args], input=stdin, check=False, capture_output=True, text=True, env=env
    )
    check(
        res.returncode == 0,
        f"{Path(args[0]).name} 执行失败，退出码 {res.returncode}，请检查依赖与配置",
    )
    return json.loads(res.stdout)


def load(path):
    return json.loads(path.read_bytes())


def escaped(t):
    return html.escape(str(t), quote=True)


def asset(root, name):
    check(
        isinstance(name, str) and not Path(name).is_absolute() and ".." not in Path(name).parts,
        "请使用包内相对路径",
    )
    p = (root / name).resolve()
    check(
        root.resolve() in p.parents and p.is_file() and p.suffix.lower() in MIME and p.stat().st_size,
        "素材缺失、越界或格式不支持",
    )
    return p


def skill_script(skill, script):
    roots = [
        ROOT.parents[1],
        Path.home() / ".agents/skills",
        Path.home() / ".codex/skills",
    ]
    if os.getenv("AGENT_SKILLS_DIR"):
        roots.insert(0, Path(os.environ["AGENT_SKILLS_DIR"]).expanduser())
    for base in roots:
        path = base / skill / "scripts" / script
        if path.is_file():
            return path
    return None


def lovpen_command():
    cli = os.getenv("LOVPEN_CLI")
    wrapper = os.getenv("LOVPEN_WRAPPER")
    repo = os.getenv("LOVPEN_ROOT") or os.getenv("LOVPEN_PROJECT_ROOT")
    if cli and Path(cli).name == "run_lovpen_cli.py":
        wrapper, cli = cli, None
    wrapper = wrapper or skill_script("lovpen-cli", "run_lovpen_cli.py")
    if wrapper:
        base = [sys.executable, Path(wrapper).expanduser()]
        if repo:
            base += ["--project-root", repo]
        if cli:
            base += ["--cli", cli]
        return base + ["--", "--json"]
    cli = cli or shutil.which("lovpen-cli")
    check(cli, "请安装 lovpen-cli 或设置 LOVPEN_WRAPPER、LOVPEN_CLI")
    return [os.path.expanduser(cli), "--json"]


def lovpen(root, job, src, out, config):
    base = lovpen_command()
    d = cmd(base + ["doctor"])
    check(
        d["ok"]
        and d["data"]["ready"]
        and all(
            d["data"]["checks"][k]["ok"] for k in ["browser", "clipboard_renderer", "article_transforms"]
        ),
        "LovPen doctor 未通过",
    )
    before = sha(src.read_bytes())
    with tempfile.TemporaryDirectory(prefix="lovpen-", dir=root) as td:
        path = Path(td) / out.name
        if config.get("kit"):
            check(
                not any(config.get(k) for k in ("theme", "highlight", "template")),
                "kit 不能与独立样式混用",
            )
            args = ["--template-kit", config["kit"]]
        else:
            args = ["--theme", config["theme"], "--highlight", config["highlight"]]
            if config.get("template"):
                args += ["--template", config["template"]]
        result = cmd(base + ["render", src, "--output", path, "--format", "wechat"] + args)
        record = result["data"]
        raw = path.read_bytes()
        check(
            result["ok"]
            and record["written"]
            and record["format"] == "wechat"
            and record["renderer_mode"] == "wechat-browser-copy"
            and "extractWechatClipboardHTML" in record["clipboard_source"]
            and record["sha256"] == sha(raw)
            and len(raw) == record["bytes"]
            and before == sha(src.read_bytes()),
            "LovPen 保真检查失败",
        )
        check(
            re.match(rb'\s*<section\s+class="lovpen-renderer"', raw),
            "LovPen 缺少微信正文根节点",
        )
        write(out, raw)
    public = {
        key: record[key]
        for key in (
            "theme",
            "highlight",
            "template",
            "template_kit",
            "format",
            "renderer_mode",
            "renderer_source",
            "clipboard_source",
            "disabled_preview_plugins",
            "bytes",
            "sha256",
            "written",
        )
        if key in record
    }
    write(
        root / "check" / ("render-" + job + ".json"),
        js(
            {
                "ok": True,
                "data": public,
                "artifact": str(out.relative_to(root)),
                "input_sha256": before,
            }
        ),
    )
    return raw.decode()


def channel(directive):
    exe = os.getenv("WECHAT_CHANNEL_CLI") or skill_script(
        "lov-lovpen-add-wechat-channel-comp", "render_wechat_channel.py"
    )
    check(exe, "缺少视频号组件工具，请设置 WECHAT_CHANNEL_CLI")
    result = cmd(
        [
            sys.executable,
            Path(exe).expanduser(),
            "--input",
            "-",
            "--format",
            "md",
            "--json",
        ],
        directive,
    )
    check(
        result.get("ok")
        and result["schema"] == "lovpen/wechat-channel-component/v1"
        and result["sha256"] == sha(result["content"]),
        "缺少合法视频号原生组件",
    )
    line = result["content"].strip()
    check(
        line.startswith("::wechat-channels{") and line.endswith("}") and "\n" not in line,
        "视频号格式错误",
    )
    attrs = {key: json.loads(value) for key, value in re.findall(r'([\w-]+)=("(?:\\.|[^"\\])*")', line)}
    identity = [attrs[k] for k in ("id", "nonce-id", "username")]
    check(all(identity) and result["component_id"] == identity[0], "视频号标识有误")
    return {"markdown": line, "identity": identity}


def https(url):
    parts = urlsplit(url)
    check(
        parts.scheme == "https"
        and parts.hostname
        and not parts.username
        and not parts.password
        and not UNSAFE.search(url),
        "需要公开的 HTTPS 地址",
    )


def get_source(root):
    txt = (root / "manuscript.md").read_text(encoding="utf-8")
    cfg = load(root / "media.json")
    style = (
        (root / "work/appearance.css.txt").read_text(encoding="utf-8")
        if (root / "work/appearance.css.txt").exists()
        else ""
    )
    ids = SLOT.findall(txt)
    check(
        ids
        and len(ids) == len(set(ids))
        and set(ids) == set(cfg["slots"])
        and len(ids) == txt.count("::media["),
        "正文和媒体清单的标记必须一一对应",
    )
    check(txt.startswith("# "), "需要文章标题")
    check(
        not UNSAFE.search(SLOT.sub("", txt) + style),
        "正文包含本地路径、令牌或未登记媒体",
    )
    for k in ids:
        slot = cfg["slots"][k]
        w = slot["wechat"]
        method = w["method"]
        check(
            method in ["review-only", "companion", "channels", "native"],
            "无导出规则 " + k,
        )
        attach = w.get("attach", [])
        check(
            isinstance(attach, list)
            and all(type(i) is int and 0 <= i < len(slot.get("items", [])) for i in attach)
            and len(attach) == len(set(attach)),
            "附件索引错误 " + k,
        )
        if method not in ("companion", "native"):
            check(
                not attach and not w.get("markdown") and not w.get("target"),
                "审阅专用和视频号素材不得作为附件或替代入口",
            )
        if method == "native":
            check(
                attach and not w.get("markdown") and not w.get("target"),
                "原生插入需要指定授权附件 " + k,
            )
        if method == "companion":
            https(w["target"])
            check(
                w.get("markdown") and not UNSAFE.search(w["markdown"]),
                "请检查微信端替代入口 " + k,
            )
        if method == "channels":
            check(w.get("component"), "缺少视频号原生数据，不能猜测 ID " + k)
        if slot.get("link"):
            https(slot["link"][0])
        check(
            slot.get("items")
            or slot.get("samples")
            or method == "channels"
            or (method == "companion" and slot.get("link")),
            "缺少本地播放素材 " + k,
        )
    return {"source": txt, "config": cfg, "style": style}


def review(root):
    payload = get_source(root)
    src = payload["source"]
    cfg = payload["config"]
    marker = "LPREVIEW" + sha(src)[:10]
    stub = SLOT.sub(lambda m: marker + m[1] + "SLOT", src)
    review_md = root / "work" / "layout.md"
    write(review_md, stub + "\n" + payload["style"])
    # Only the review layer receives controls. The WeChat renderer never receives this HTML.
    fragment = lovpen(root, "review", review_md, root / "work/layout.html", cfg)
    doc = BeautifulSoup(fragment, "html.parser")
    title = src.splitlines()[0][2:].strip()
    durations = {}
    assets = {}
    media_map = {}

    def uri(name, image=False):
        p = asset(root, name)
        data = p.read_bytes()
        if image:
            check(MIME[p.suffix.lower()].startswith("image/"), "图片类型不正确")
        assets[name] = {"sha256": sha(data), "bytes": len(data)}
        return "data:" + MIME[p.suffix.lower()] + ";base64," + base64.b64encode(data).decode()

    # Images can also be used as optional poster/fallbacks in the delivery version.
    payload["images"] = [img["src"] for img in doc.select("img")]
    for im in doc.select("img"):
        ref = im["src"]
        im["src"] = uri(ref, True)
        im["alt"] = cfg.get("alt", {}).get(ref, im.get("alt", ""))
        if ref in cfg.get("zoom", []):
            im["data-enlarge"] = "1"
    payload["channels"] = {}
    local_only = set()
    approved = set()
    for key in SLOT.findall(src):
        slot = cfg["slots"][key]
        opts = slot["wechat"]
        if opts["method"] == "channels":
            payload["channels"][key] = channel(opts["component"])
        if opts["method"] == "review-only":
            local_only.update(item["src"] for item in slot.get("items", []) + slot.get("samples", []))
        for idx in opts.get("attach", []):
            approved.add(slot["items"][idx]["src"])
        md = opts.get("markdown", "")
        for ref in re.findall(r"!\[[^\]]*\]\(([^)\s]+)", md):
            uri(ref, True)
        for img in BeautifulSoup(md, "html.parser").select("img[src]"):
            uri(img["src"], True)

    def duration(name):
        if name not in durations:
            d = cmd(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "json",
                    asset(root, name),
                ]
            )
            durations[name] = float(d["format"]["duration"])
        return durations[name]

    def generate(k, slot):
        def play(item, i, short=False):
            file = item["src"]
            tag = MIME[Path(file).suffix.lower()].split("/")[0]
            check(tag in ("video", "audio"), "错误的媒体类型 " + file)
            ident = "av-" + k + "-" + str(i)
            dur = duration(file)
            label = escaped(item["title"])
            check(dur > 0 and 0 <= item.get("start", 0) < dur, "时长错误 " + file)
            opts = 'hidden preload="none"' if short else 'preload="metadata" controls'
            check(not short or tag == "audio", "samples 只支持音频，请将视频移入 items")
            if tag == "video":
                opts += " playsinline webkit-playsinline"
            if item.get("start"):
                opts += ' data-start="' + str(item["start"]) + '"'
            if item.get("poster"):
                opts += ' poster="' + uri(item["poster"], True) + '"'
            player = f'<{tag} id="{ident}" aria-label="{label}" {opts} src="{uri(file)}"></{tag}>'
            media_map[ident] = {
                "src": file,
                "title": item["title"],
                "type": tag,
                "seconds": dur,
            }
            if short:
                return (
                    f'<button data-sample data-for="{ident}" aria-pressed="false">{label}</button>' + player
                )
            nav = ""
            for t, label2 in item.get("jumps", []):
                check(0 <= t < dur, "定位时间超过媒体长度")
                nav += f'<button data-for="{ident}" data-seek="{t}">{escaped(label2)}</button>'
            if nav:
                nav = '<div class="jump">' + nav + "</div>"
            seconds = round(dur)
            hint = (
                f"{seconds // 60}:{seconds % 60:02}"
                if dur > 60
                else f"{dur:.2f}".rstrip("0").rstrip(".") + " 秒"
            )
            body = f'<div class="track"><div class="name"><span>{label}</span><span class="duration">{hint}</span></div>{player}{nav}</div>'
            if item.get("fold"):
                body = f"<details><summary>{label}　{hint}</summary>{body}</details>"
            return body

        content = "".join(play(a, i) for i, a in enumerate(slot.get("items", [])))
        if slot.get("samples"):
            style = "matrix" if slot.get("mode") == "keyboard" else ""
            content += (
                '<div class="keys '
                + style
                + '">'
                + "".join(play(a, "s" + str(i), True) for i, a in enumerate(slot["samples"]))
                + "</div>"
            )
        if not content and slot["wechat"]["method"] == "channels":
            content = "<p>此视频仅可在微信中播放，请在微信预览核对。</p>"
        if "link" in slot:
            target, label = slot["link"]
            check(target.startswith("https://"), "非 https 入口")
            content += f'<a class="lab" href="{escaped(target)}" rel="noopener noreferrer" target="_blank">{escaped(label)}　↗</a>'
        if slot.get("note"):
            content += '<span class="hint">' + escaped(slot["note"]) + "</span>"
        check(content, "空媒体位置 " + k)
        if slot.get("fold"):
            content = "<details><summary>" + escaped(slot["fold"]) + "</summary>" + content + "</details>"
        return (
            '<figure class="soundslot" id="media-'
            + k
            + '"><div class="plate">'
            + content
            + '<span role="status" class="alert"></span></div></figure>'
        )

    parts = {}
    for k in SLOT.findall(src):
        label = marker + k + "SLOT"
        matches = [p for p in doc.select("p") if p.get_text(strip=True) == label]
        check(len(matches) == 1, "媒体锚点丢失 " + k)
        matches[0].replace_with(label)
        parts[label] = generate(k, cfg["slots"][k])
    markup = str(doc)
    for token, body in parts.items():
        check(markup.count(token) == 1, "重复占位符")
        markup = markup.replace(token, body, 1)
    check(
        not {assets[n]["sha256"] for n in local_only} & {assets[n]["sha256"] for n in approved},
        "仅供审稿的素材不得重复登记为附件",
    )
    payload.update(assets=assets, players=media_map)
    data = js(payload).replace("<", r"\u003c")
    css = (ROOT / "ui/media.css").read_text()
    player = (ROOT / "ui/player.js").read_text()
    ui = '<dialog aria-label="放大查看"><nav>左右滑动查看大图<button>关闭</button></nav><div class="scroll"><img alt=""></div></dialog>'
    policy = (
        "default-src 'none'; img-src data:; media-src data:; style-src 'unsafe-inline'; script-src 'sha256-"
        + base64.b64encode(hashlib.sha256(player.encode()).digest()).decode()
        + "'; base-uri 'none'; form-action 'none'"
    )
    page = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="'
        + policy
        + '"><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>'
        + escaped(title)
        + "</title><style>"
        + css
        + "</style></head><body><header><h1>"
        + escaped(title)
        + "</h1><small>"
        + escaped(cfg.get("byline", ""))
        + "</small></header>"
        + markup
        + ui
        + '<script type="application/json" id="edition">'
        + data
        + "</script><script>"
        + player
        + "</script></body></html>"
    )
    check(
        "file:///" not in page
        and marker not in page
        and len(media_map) == len(re.findall("<(?:audio|video) ", page)),
        "审阅文件包含非法路径或播放器缺失",
    )
    write(root / "preview.html", page)
    receipt = {
        "previewSha256": sha(page),
        "assets": assets,
        "players": media_map,
        "slots": SLOT.findall(src),
    }
    write(root / "check/players.json", js(receipt))
    print("HTML 审阅版完成", len(media_map), "个可播放片段", len(page.encode()), "bytes")


def editor_files(root, plan):
    """Export only declared first-party attachments, never an entire source folder."""
    output = root / "editor"
    output.mkdir(exist_ok=True)
    files = []
    for part in plan:
        for item in part["editorAttachments"]:
            src = asset(root, item["file"])
            check(item["digest"] == sha(src.read_bytes()), "素材已改变")
            if src.suffix.lower() in (".mp3", ".mp4"):
                dst = src
            else:
                check(
                    src.suffix.lower() in (".wav", ".m4a"),
                    "本地转码前请确认可上传的音视频格式",
                )
                dst = output / (src.stem + "-" + item["digest"][:10] + ".mp3")
                with tempfile.TemporaryDirectory(dir=output) as td:
                    stage = Path(td) / dst.name
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-nostdin",
                            "-loglevel",
                            "error",
                            "-n",
                            "-protocol_whitelist",
                            "file,pipe",
                            "-i",
                            str(src),
                            "-map_metadata",
                            "-1",
                            "-codec:a",
                            "libmp3lame",
                            "-b:a",
                            "192k",
                            str(stage),
                        ],
                        check=True,
                        capture_output=True,
                    )
                    if dst.exists():
                        check(
                            sha(stage.read_bytes()) == sha(dst.read_bytes()),
                            "转码文件已被替换，请核对后重新导出",
                        )
                    else:
                        stage.replace(dst)
            files.append(
                {
                    "slot": part["slot"],
                    "label": item["label"],
                    "file": str(dst.relative_to(root)),
                    "after": part["after"],
                    "sha256": sha(dst.read_bytes()),
                }
            )
    write(output / "files.json", js(files))


def reviewed(root):
    raw = (root / "preview.html").read_bytes()
    digest = sha(raw)
    proof = load(root / "check/players.json")
    check(digest == proof["previewSha256"], "HTML 已改变，须先重新审阅")
    body = raw.rsplit(b'<script type="application/json" id="edition">', 1)
    check(len(body) == 2, "缺少审稿信息")
    payload = json.loads(body[1].split(b"</script>", 1)[0])
    check(
        all(v == payload[k] for k, v in get_source(root).items()),
        "正文、媒体位置或样式与审阅版不一致，请重新生成预览",
    )
    check(
        payload["players"] == proof["players"]
        and payload["assets"] == proof["assets"]
        and SLOT.findall(payload["source"]) == proof["slots"],
        "审稿清单已变更",
    )
    for n, m in payload["assets"].items():
        check(m["sha256"] == sha(asset(root, n).read_bytes()), "素材发生变化，请重新预览")
    return digest, payload


def check_public(text, payload):
    # A verified Channels cover can carry its own CDN token. Exempt only that
    # exact URL, never an arbitrary token-bearing link in the manuscript.
    text = html.unescape(text)
    for component in payload["channels"].values():
        cover = re.search(r' cover=("(?:\\.|[^"\\])*")', component["markdown"])
        if cover:
            url = json.loads(cover[1])
            parsed = urlsplit(url)
            if (
                parsed.scheme == "https"
                and not parsed.username
                and not parsed.password
                and (parsed.hostname or "").endswith((".qq.com", ".qpic.cn", ".wechat.com"))
                and not UNSAFE.search(re.sub(r"[?&]token=", "", url, flags=re.IGNORECASE))
            ):
                text = re.sub(re.escape(html.unescape(url)) + r"""(?=$|["'\s)])""", "", text)
    check(not UNSAFE.search(text), "存在未转换媒体或本地路径")


def convert(payload):
    plan = []
    cfg = payload["config"]
    slots = cfg["slots"]

    def transform(match):
        key = match[1]
        slot = slots[key]
        opts = slot["wechat"]
        kind = opts["method"]
        entry = {"slot": key, "route": kind, "editorAttachments": []}
        md = opts.get("markdown", "")
        if kind == "channels":
            md = payload["channels"][key]["markdown"]
        else:
            for idx in opts.get("attach", []):
                item = slot["items"][idx]
                check(item["src"] in payload["assets"], "审稿版缺少素材")
                entry["editorAttachments"].append(
                    {
                        "label": item["title"],
                        "file": item["src"],
                        "digest": payload["assets"][item["src"]]["sha256"],
                    }
                )
        if opts.get("target"):
            entry["target"] = opts["target"]
        lines = [
            line
            for line in payload["source"][: match.start()].split("\n")
            if line.strip() and not line.startswith(("::", "!", "<"))
        ]
        entry["after"] = lines[-1].replace("**", "") if lines else ""
        plan.append(entry)
        return md

    text = SLOT.sub(transform, payload["source"])
    check_public(text, payload)
    for data in payload["players"].values():
        check(data["src"] not in text, "微信正文含本地媒体路径")
    return plan, text, text.rstrip() + "\n\n" + payload["style"]


def validate_render(root, result, plan, payload):
    soup = BeautifulSoup(result, "html.parser")
    check_public(result, payload)
    check(
        not soup.select("audio,video,script,iframe,object,embed,base,form")
        and "::wechat-channels" not in result,
        "微信导出存在不兼容对象",
    )
    check(
        all(tag.find_parent("mp-common-videosnap") for tag in soup.select("style")),
        "正文需使用内联样式",
    )
    check(
        not any(a.lower().startswith("on") for t in soup.find_all(True) for a in t.attrs),
        "请移除 HTML 事件处理器",
    )
    expected = [
        payload["channels"][entry["slot"]]["identity"] for entry in plan if entry["route"] == "channels"
    ]
    actual = [
        [tag.get(k) for k in ("data-id", "data-nonceid", "data-username")]
        for tag in soup.select("mp-common-videosnap")
    ]
    check(actual == expected, "原生视频号身份、数量或顺序变化")
    ordered = []
    body_images = iter(payload["images"])
    next_image = next(body_images, None)
    for im in soup.select("img"):
        if im.find_parent("mp-common-videosnap"):
            continue
        val = im["src"]
        p = asset(root, val)
        check(
            p.suffix.lower() in (".png", ".jpg", ".jpeg") and p.stat().st_size < 1048576,
            "图片未通过微信规格",
        )
        digest = sha(p.read_bytes())
        check(
            val in payload["assets"] and digest == payload["assets"][val]["sha256"],
            "微信版图片未经审阅或已改变",
        )
        if val == next_image:
            next_image = next(body_images, None)
        ordered.append({"path": val, "sha256": digest})
    check(next_image is None, "正文图片缺失或顺序变化")
    check(
        all(e["route"] != "companion" or e["target"].split("#")[0] in html.unescape(result) for e in plan),
        "缺少可访问的替代入口",
    )
    return ordered


def export(root):
    digest, payload = reviewed(root)
    plan, text, article = convert(payload)
    write(root / "read.md", text)
    write(root / "article.md", article)
    result = lovpen(
        root,
        "wechat",
        root / "article.md",
        root / "article.lovpen.wechat.html",
        payload["config"],
    )
    ordered = validate_render(root, result, plan, payload)
    page = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>微信图文排版</title><body style="margin:0 auto;max-width:740px">'
        + result
        + "</body></html>"
    )
    write(root / "wechat-preview.html", page)
    editor_files(root, plan)
    transfer = {
        "previewSha256": digest,
        "lovpenSha256": sha(result),
        "articleSha256": sha(article),
        "editorFilesSha256": sha((root / "editor/files.json").read_bytes()),
        "images": ordered,
        "media": plan,
    }
    write(root / "check/transfer.json", js(transfer))
    verify_transfer(root)
    print("微信图文版完成", len(ordered), "张正文图", len(plan), "个媒体去向")


def verify_transfer(root):
    """Read-only preflight. Never launch a renderer or write an artifact here."""
    try:
        root = Path(root).resolve()
        receipt = load(root / "check/transfer.json")
        digest, payload = reviewed(root)
        plan, _, article = convert(payload)
        check(
            digest == receipt["previewSha256"] and plan == receipt["media"],
            "导出清单与已审内容不一致",
        )
        check(
            sha(article) == receipt["articleSha256"] == sha((root / "article.md").read_bytes()),
            "article.md 已改变",
        )
        raw = (root / "article.lovpen.wechat.html").read_bytes()
        check(sha(raw) == receipt["lovpenSha256"], "微信 HTML 已改变")
        check(
            validate_render(root, raw.decode(), plan, payload) == receipt["images"],
            "正文图片已改变",
        )
        raw = (root / "editor/files.json").read_bytes()
        check(sha(raw) == receipt["editorFilesSha256"], "原生媒体清单已改变")
        files = json.loads(raw)
        expected = [(e["slot"], a["label"], e["after"]) for e in plan for a in e["editorAttachments"]]
        check(
            expected == [(f["slot"], f["label"], f["after"]) for f in files],
            "附件顺序或位置变化",
        )
        for row in files:
            check(
                sha(asset(root, row["file"]).read_bytes()) == row["sha256"],
                "编辑器附件已改变",
            )
        return receipt
    except (
        OSError,
        AttributeError,
        KeyError,
        TypeError,
        IndexError,
        RuntimeError,
    ) as exc:
        raise ValueError("审稿或导出文件缺失、已损坏或版本过旧，请重新审稿和转换") from exc


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["review", "wechat"])
    parser.add_argument("folder", type=Path, nargs="?", default=Path.cwd())
    a = parser.parse_args()
    try:
        root = a.folder.resolve()
        check(
            not any((root / n).is_symlink() for n in ("check", "editor", "work")),
            "工作目录不能是符号链接",
        )
        (review if a.action == "review" else export)(root)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        parser.exit(
            1,
            f"{exc}\n"
            if isinstance(exc, ValueError)
            else f"请检查依赖、输入文件及清单字段 ({type(exc).__name__})\n",
        )
