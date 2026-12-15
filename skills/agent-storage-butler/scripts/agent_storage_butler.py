#!/usr/bin/env python3
"""Agent Storage Butler finds large files in local Codex and Claude workspaces."""

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from library import plan, public, scan, select, summary, trash
from profile_store import read_profile, profile_path


def size(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([KMGT]?)(I?B)?", value.upper())
    if not match:
        raise argparse.ArgumentTypeError("例如 100MB、1GiB 或 0")
    base = 1024 if match[3] == "IB" else 1000
    return int(float(match[1]) * base ** (" KMGT".index(match[2]) if match[2] else 0))


def folder(value):
    label, sep, path = value.partition("=")
    if not sep:
        label, path = "Custom", value
    if label not in ("Codex", "Claude", "Custom") or not path:
        raise argparse.ArgumentTypeError("请使用 Codex=目录、Claude=目录或目录")
    p = Path(path).expanduser()
    if (
        not p.is_dir()
        or p.is_symlink()
        or p.resolve() in (Path(p.resolve().anchor), Path.home().resolve())
    ):
        raise argparse.ArgumentTypeError(
            "请选择存在的具体子目录，不能使用主目录、根目录或符号链接"
        )
    return label, p


def parse(argv=None):
    profile = read_profile(profile_path())
    skills = profile.get("skills", {})
    prefs = skills.get("lov-agent-storage-butler", {}).get("records", {})
    legacy = skills.get("lov-agent-media", {}).get("records", {})
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["scan", "gui", "review", "trash"])
    p.add_argument(
        "--root",
        action="append",
        type=folder,
        help="workspace, repeatable: [Codex=|Claude=]directory",
    )
    p.add_argument(
        "--history",
        action="append",
        type=folder,
        help="session log directory (explicit opt-in)",
    )
    p.add_argument(
        "--sessions",
        action="store_true",
        help="include inline images in standard local logs",
    )
    p.add_argument(
        "--all-files", action="store_true", help="include other file types as read-only"
    )
    p.add_argument(
        "--agent", choices=["all", "Codex", "Claude", "Custom"], default="all"
    )
    p.add_argument("--source", choices=["all", "workspace", "session"], default="all")
    p.add_argument(
        "--kind",
        choices=["all", "image", "video", "audio", "document", "archive", "other"],
        default="all",
    )
    p.add_argument(
        "--min-size",
        dest="minimum",
        type=size,
        default=str(
            os.getenv("AGENT_STORAGE_BUTLER_MIN_SIZE")
            or os.getenv("AGENT_MEDIA_MIN_SIZE")
            or prefs.get("min_size", legacy.get("min_size", "0"))
        ),
    )
    p.add_argument("--query", default="")
    p.add_argument(
        "--duplicates", action="store_true", help="compare same-size files with SHA-256"
    )
    p.add_argument(
        "--limit", type=int, default=30, help="maximum rows in a scan, 0 for all"
    )
    p.add_argument("--json", action="store_true")
    p.add_argument("--id", dest="ids", action="append", default=[])
    p.add_argument("--confirm", metavar="REVIEW_CODE")
    p.add_argument("--open", action="store_true", help="open the GUI in your browser")
    p.add_argument(
        "--allow-trash", action="store_true", help="enable confirmed moves in GUI"
    )
    a = p.parse_args(argv)
    if (
        a.limit < 0
        or ((a.allow_trash or a.open) and a.action != "gui")
        or (a.confirm and a.action != "trash")
    ):
        p.error("选项和操作不匹配")
    if a.action in ("review", "trash") and not a.ids:
        p.error("请使用 --id 指定已核对的文件")
    if a.action == "trash" and not a.confirm:
        p.error("请先运行 review 并取得确认码")
    if a.allow_trash and not importlib.util.find_spec("send2trash"):
        p.error("管理模式需要在当前 Python 环境安装 Send2Trash")
    if (
        (a.root or a.history)
        and (a.sessions or a.source == "session")
        and not a.history
    ):
        p.error("自定义范围下请显式传入 --history 指定会话目录")
    return a


def main(argv=None):
    args = parse(argv)
    if args.action == "gui":
        from viewer import serve

        return serve(args)
    rows, warnings = scan(args)
    if args.action in ("review", "trash"):
        rows = select(rows, args.ids)
    if args.action == "trash":
        report = trash(rows, args.confirm)
        print(json.dumps(report, ensure_ascii=False))
        return int(bool(report["skipped"]))
    out = summary(rows)
    items = rows if not args.limit or args.action == "review" else rows[: args.limit]
    result = {"summary": out, "warnings": warnings, "items": [public(i) for i in items]}
    if args.action == "review":
        result["review_code"] = plan(rows)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(
            "工作区 %d 个文件 · %.2f MB · 会话图片 %d 张"
            % (
                out["workspace_files"],
                out["workspace_bytes"] / 1e6,
                out["session_images"],
            )
        )
        if args.duplicates:
            print(
                "内容重复 %d 组 · 额外副本逻辑大小 %.2f MB"
                % (out["duplicate_groups"], out["duplicate_extra_bytes"] / 1e6)
            )
        for r in items:
            print(
                r["id"],
                r["agent"],
                r["source"],
                r["kind"],
                r["size"],
                json.dumps(r["path"], ensure_ascii=False),
                "L" + str(r["line"]) if "line" in r else "",
                r["locked"],
                r.get("duplicate", "")[:12],
            )
        if warnings:
            print("扫描提示", warnings)
        if "review_code" in result:
            print("仅核对，尚未移动文件。确认码", result["review_code"])
    return 0


def cli():
    try:
        sys.exit(main())
    except (OSError, ValueError) as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    cli()
