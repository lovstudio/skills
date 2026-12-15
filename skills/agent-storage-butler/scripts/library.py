"""Local inventory. Entries are bound to a path and a precise file version."""

import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

TYPES = {
    ext: kind
    for kind, exts in {
        "video": "mp4 mov mkv m4v webm avi mts mpeg mpg",
        "image": "jpg jpeg png webp gif avif bmp heic tif tiff",
        "audio": "mp3 m4a wav ogg flac aif aiff aac opus caf",
        "document": "pdf ppt pptx doc docx xls xlsx keynote key pages numbers",
        "archive": "zip tar gz 7z rar dmg tgz xz zst",
    }.items()
    for ext in exts.split()
}
MEDIA = {"image", "audio", "video"}
SKIP = {
    "node_modules",
    "__pycache__",
    "vendor",
    "venv",
    "site-packages",
    "cache",
    "caches",
    "chrome-profile",
    "user data",
    "auth-profiles",
    "pods",
}
SENSITIVE = re.compile(
    r"password|credential|secret|api[_-]?key|private[_-]?key|keychain|access[_-]?token|密码|密钥|私钥|验证码",
    re.I,
)
IMAGE = re.compile(
    rb'(?:data:image/(?:png|jpe?g|webp|gif|avif);base64,|"data"\s*:\s*")([A-Za-z0-9+/]{32,}={0,2})"'
)
LINE_LIMIT = 32 * 1024 * 1024
UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def defaults():
    home = Path.home()
    cx = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser()
    cl = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude").expanduser()
    return [
        ("Codex", home / "Documents/Codex"),
        ("Codex", cx / "generated_images"),
        ("Codex", cx / "visualizations"),
        ("Codex", cx / "worktrees"),
        ("Claude", home / "Library/Application Support/Claude/scratch-workspaces"),
    ], [
        ("Codex", cx / "sessions"),
        ("Codex", cx / "archived_sessions"),
        ("Claude", cl / "projects"),
    ]


def fingerprint(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(path, version):
    return digest(os.fsencode(path) + repr(version).encode())[:24]


def canonical(path):
    return Path(os.path.realpath(path))


def fresh(row):
    path = row["_path"]
    try:
        st = path.lstat()
        return (
            stat.S_ISREG(st.st_mode)
            and fingerprint(st) == row["_version"]
            and canonical(path) == path
            and not getattr(st, "st_flags", 0) & 0x40000000
        )
    except OSError:
        return False


@contextmanager
def checked(row):
    if not fresh(row):
        raise ValueError("文件已变化或不存在，请重新扫描")
    fd = os.open(
        row["_path"],
        os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
    )
    with os.fdopen(fd, "rb") as stream:
        if fingerprint(os.fstat(fd)) != row["_version"]:
            raise ValueError("文件已更换")
        yield stream


def walk(roots, warnings):
    seen = set()
    for agent, root in roots:
        root = root.expanduser().absolute()
        if not root.exists():
            warnings["missing_roots"] += 1
            continue
        if (
            root.is_symlink()
            or not root.is_dir()
            or canonical(root) == Path(root.anchor)
        ):
            warnings["unsafe_roots"] += 1
            continue
        root = canonical(root)
        for directory, dirs, files in os.walk(
            root, onerror=lambda e: warnings.update(["unreadable"])
        ):
            here = Path(directory)
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".")
                and d.lower() not in SKIP
                and not d.lower().endswith((".app", ".bundle", ".photoslibrary"))
                and not SENSITIVE.search(d)
                and not (here / d).is_symlink()
            )
            for name in sorted(files):
                p = here / name
                if p in seen or name.startswith(".") or SENSITIVE.search(name):
                    continue
                seen.add(p)
                try:
                    st = p.lstat()
                    if (
                        not stat.S_ISREG(st.st_mode)
                        or not st.st_size
                        or getattr(st, "st_flags", 0) & 0x40000000
                    ):
                        continue
                    yield agent, root, p, st
                except OSError:
                    warnings["unreadable"] += 1


def in_git(path, memo):
    for folder in path.parents:
        if folder not in memo:
            memo[folder] = os.path.lexists(folder / ".git")
        if memo[folder]:
            return True
    return False


def category(parts):
    names = {x.lower() for x in parts}
    if names & {
        "outputs",
        "output",
        "deliverables",
        "exports",
        "final",
        "交付",
        "成片",
    }:
        return "输出"
    if names & {"inputs", "assets", "source", "sources", "uploads", "素材"}:
        return "输入"
    if "generated_images" in names:
        return "生成图片"
    if "worktrees" in names:
        return "Git 工作树"
    return "工作文件"


def protected(path, st, memo):
    if st.st_nlink > 1:
        return "硬链接"
    if in_git(path, memo) or "worktrees" in path.parts:
        return "Git 项目"
    if path.name.lower().endswith(
        (".jsonl", ".jsonl.zst", ".db", ".sqlite", ".sqlite3")
    ):
        return "记录或数据库"
    if path.suffix.lower().lstrip(".") not in TYPES:
        return "未知文件类型"
    if getattr(st, "st_flags", 0) & 0x20002:
        return "锁定文件"
    return ""


def row_for(agent, root, p, st):
    sig = fingerprint(st)
    parts = p.relative_to(root).parts
    depth = 2 if re.fullmatch(r"20\d\d-\d\d-\d\d", parts[0]) else 1
    return dict(
        id=identity(p, sig),
        agent=agent,
        source="workspace",
        name=p.name,
        path=str(p),
        size=st.st_size,
        kind=TYPES.get(p.suffix[1:].lower(), "other"),
        group="/".join(parts[: min(depth, len(parts) - 1)]) or root.name,
        stage=category(p.parts[:-1]),
        modified=int(st.st_mtime),
        copies=1,
        locked="",
        _path=p,
        _version=sig,
        _root=root,
    )


def images(stream, warnings):
    number = 0
    while True:
        line = stream.readline(LINE_LIMIT + 1)
        if not line:
            break
        number += 1
        if len(line) > LINE_LIMIT:
            warnings["oversized_lines"] += 1
            while line and not line.endswith(b"\n"):
                line = stream.readline(1024 * 1024)
            continue
        if b"base64" not in line:
            continue
        for match in IMAGE.finditer(line):
            try:
                raw = base64.b64decode(match[1], validate=True)
            except ValueError:
                continue
            if (
                raw.startswith(
                    (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")
                )
                or raw[8:12] == b"WEBP"
                or raw[4:12] == b"ftypavif"
            ):
                yield number, raw


@contextmanager
def log_reader(row):
    with checked(row) as f:
        if row["_path"].suffix != ".zst":
            yield f
        elif sys.version_info >= (3, 14):
            from compression import zstd

            with zstd.open(f, "rb") as data:
                yield data
        elif shutil.which("zstd"):
            with subprocess.Popen(
                ["zstd", "-qdc"],
                stdin=f,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as proc:
                try:
                    yield proc.stdout
                finally:
                    proc.stdout.close()
                    if proc.wait():
                        raise ValueError("压缩记录读取失败")
        else:
            raise ValueError("需要 zstd")


def session_rows(roots, warnings):
    unique = {}
    for agent, root, path, st in walk(roots, warnings):
        if not path.name.endswith((".jsonl", ".jsonl.zst")):
            continue
        row = row_for(agent, root, path, st)
        try:
            with log_reader(row) as stream:
                for line, raw in images(stream, warnings):
                    h = digest(raw)
                    key = (agent, h)
                    if key in unique:
                        unique[key]["copies"] += 1
                        continue
                    thread = UUID.search(path.name)
                    unique[key] = dict(
                        row,
                        id=digest((agent + h).encode())[:24],
                        source="session",
                        name="会话图片 · " + h[:10],
                        kind="image",
                        size=len(raw),
                        line=line,
                        stage="归档会话"
                        if "archived_sessions" in path.parts
                        else "会话记录",
                        locked="会话只读",
                        thread=thread.group(0) if thread else "",
                        _hash=h,
                    )
        except (OSError, EOFError, ValueError):
            warnings["session_read_errors"] += 1
    return list(unique.values())


def embedded(row):
    with log_reader(row) as stream:
        found = None
        for n, raw in images(stream, Counter()):
            if n == row["line"] and digest(raw) == row["_hash"]:
                found = raw
                if row["_path"].suffix != ".zst":
                    break
    if not found:
        raise ValueError("请重新扫描会话")
    return found


def hash_file(row):
    sha = hashlib.sha256()
    with checked(row) as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    if not fresh(row):
        raise ValueError("文件发生变化")
    return sha.hexdigest()


def duplicates(rows, warnings):
    sizes = defaultdict(list)
    for row in rows:
        sizes[row["size"]].append(row)
    for group in sizes.values():
        if len(group) < 2:
            continue
        digests = defaultdict(list)
        seen = set()
        for row in group:
            inode = row["_version"][:2]
            if inode in seen:
                continue
            seen.add(inode)
            try:
                digests[hash_file(row)].append(row)
            except (OSError, ValueError):
                warnings["hash_skipped"] += 1
        for h, matches in digests.items():
            if len(matches) > 1:
                for row in matches:
                    row.update(duplicate=h, copies=len(matches))


def scan(args):
    roots, history = defaults()
    warnings = Counter()
    memo = {}
    rows = []
    if args.root or args.history:
        roots, history = args.root or [], args.history or []
    include = lambda a: args.agent == "all" or args.agent == a
    if args.source != "session":
        for a, root, path, st in walk(
            [(a, p) for a, p in roots if include(a)], warnings
        ):
            if st.st_size < args.minimum:
                continue
            suffix = path.suffix[1:].lower()
            if suffix not in TYPES and not args.all_files:
                continue
            row = row_for(a, root, path, st)
            row["locked"] = protected(path, st, memo)
            rows.append(row)
    if args.duplicates:
        duplicates(rows, warnings)
    if args.source != "workspace" and (
        args.sessions or args.history or args.source == "session"
    ):
        rows += [
            r
            for r in session_rows([(a, p) for a, p in history if include(a)], warnings)
            if r["size"] >= args.minimum
        ]
    rows = [
        r
        for r in rows
        if (args.kind == "all" or r["kind"] == args.kind)
        and (
            not args.query
            or args.query.casefold() in (r["path"] + " " + r["name"]).casefold()
        )
    ]
    return sorted(rows, key=lambda r: (-r["size"], r["path"])), dict(warnings)


def public(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


def summary(rows):
    ws = [r for r in rows if r["source"] == "workspace"]
    distinct = {r["_version"][:2]: r["size"] for r in ws}
    groups = defaultdict(list)
    for row in ws:
        if row.get("duplicate"):
            groups[row["duplicate"]].append(row["size"])
    return dict(
        workspace_files=len(ws),
        workspace_bytes=sum(r["size"] for r in ws),
        unique_inode_bytes=sum(distinct.values()),
        session_images=len(rows) - len(ws),
        duplicate_groups=sum(len(g) > 1 for g in groups.values()),
        duplicate_extra_bytes=sum(sum(g[1:]) for g in groups.values()),
        by_agent=dict(Counter(r["agent"] for r in rows)),
        by_kind=dict(Counter(r["kind"] for r in rows)),
    )


def select(rows, ids):
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("请指定互不重复的文件 ID")
    table = {r["id"]: r for r in rows}
    if not all(i in table for i in ids):
        raise ValueError("清单已过期或不在本次范围内，请重新扫描")
    picked = [table[i] for i in ids]
    if any(r["locked"] or r["source"] != "workspace" or not fresh(r) for r in picked):
        raise ValueError("含只读或已变更项目，请重新核对")
    return picked


def plan(rows):
    return digest(json.dumps(sorted(r["id"] for r in rows)).encode())[:16]


def trash(rows, receipt, move=None):
    if not rows or receipt != plan(rows):
        raise ValueError("确认码与清单不符")
    if move is None:
        try:
            from send2trash import send2trash as move
        except ImportError:
            raise ValueError("请先安装 Send2Trash，未移动文件")
    opened = set()
    if sys.platform == "darwin":
        p = subprocess.run(
            ["/usr/sbin/lsof", "-nP", "-F", "n"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        if p.returncode or not p.stdout:
            raise ValueError("无法核对文件占用，未移动文件")
        opened = {
            os.fsdecode(x[1:]) for x in p.stdout.splitlines() if x.startswith(b"n/")
        }
    report = {"moved": [], "skipped": {}}
    for row in rows:
        path = row["_path"]
        try:
            if (
                row["source"] != "workspace"
                or row["locked"]
                or not fresh(row)
                or protected(path, path.lstat(), {})
            ):
                raise ValueError("文件已变更或受保护")
            if str(path) in opened:
                raise ValueError("正在使用")
            move(str(path))
            if os.path.lexists(path):
                raise ValueError("原路径仍有文件")
            report["moved"].append(row["id"])
        except (OSError, ValueError) as exc:
            report["skipped"][row["id"]] = (
                str(exc) if isinstance(exc, ValueError) else "系统未移入废纸篓"
            )
    return report
