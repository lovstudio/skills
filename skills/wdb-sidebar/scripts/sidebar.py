#!/usr/bin/env python3
"""Start a private WDB Sidebar or connect the calling Codex thread to its selections."""

from __future__ import annotations
import argparse
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time

import wdb_reader
from wdb_page_data import Source, PageError
from desk import Sidebar, DEMO_THREADS
from events import Engine
from follow import Journal, atomic
from transport import Server, VERSION, state_dir, state_file, source_digest, running, host_call


def serve(args):
    path = state_file(args.demo)
    digest = source_digest(args)
    with contextlib.ExitStack() as stack:
        lock = stack.enter_context(path.with_suffix(".lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.demo:
            from wdb_page_demo import create

            folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="wdb-sidebar-")))
            args.database, args.keys = [str(create(folder, pinned=True))], str(folder / "no-keys")
        else:
            folder = path.parent
        seed = folder / "device"
        if not seed.exists():
            with seed.open("xb") as f:
                f.write(secrets.token_bytes(32))
        source = Source(wdb_reader, args, b"")
        with source.scope() as (_, sessions, labels, _, _, _):
            source.watch_paths = list(dict.fromkeys(db.spec.path for db in sessions + labels))
        if not source.identity:
            raise PageError("未找到可用的本机数据源。")
        source.secret = hmac.digest(seed.read_bytes(), json.dumps(source.identity).encode(), "sha256")
        journal = Journal(
            folder / ("links-" + hashlib.sha256(source.secret).hexdigest()[:24] + ".json"),
            source.secret,
            args.demo,
        )
        desk = Sidebar(source, journal, args.demo)
        engine = Engine(desk)
        server = stack.enter_context(Server(desk, secrets.token_hex(32)))
        reader, writer = socket.socketpair()
        stack.enter_context(reader)
        stack.enter_context(writer)

        def stop(*_):
            writer.send(b"x")

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        server.wake_stop = stop
        atomic(
            path,
            dict(
                port=server.server_port,
                token=server.host_token,
                pid=os.getpid(),
                config=digest,
                version=VERSION,
            ),
        )
        try:
            desk.start()
            engine.thread.start()
            while not desk.stopped:
                ready = select.select([server, reader], [], [])[0]
                if reader in ready:
                    break
                server.handle_request()
        finally:
            desk.host("stop")
            engine.close()
            desk.thread.join()
            if path.exists() and json.loads(path.read_text())["pid"] == os.getpid():
                path.unlink()


def launch(args):
    cmd = [sys.executable, "-B", str(Path(__file__).resolve()), "serve"]
    if args.demo:
        cmd.append("--demo")
    for k in ("account", "keys", "sqlcipher"):
        if getattr(args, k):
            cmd.extend(["--" + k, getattr(args, k)])
    for item in args.database or []:
        cmd.extend(["--database", item])
    proc = subprocess.Popen(
        cmd,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    for _ in range(120):
        info, status = running(args.demo)
        if info and info["pid"] == proc.pid:
            return info, status
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    raise PageError("侧栏未能启动，请检查本机数据源、账号与 macOS 环境。")


def command(args):
    if args.demo and any((args.keys, args.account, args.database, args.sqlcipher)):
        raise PageError("演示模式不可指定真实数据源。")
    folder = state_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise PageError("状态目录须为当前用户独占，权限 0700。")
    if args.action == "serve":
        return serve(args)
    thread = os.environ.get("CODEX_THREAD_ID", "") if not args.demo else args.demo_thread
    with (folder / "start.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        info, status = running(args.demo)
        if args.action == "start":
            if info and (info["version"] != VERSION or info["config"] != source_digest(args)):
                raise PageError("已有不同数据源或版本，请先保存草稿再停止旧侧栏。")
            if not info:
                info, status = launch(args)
            if thread:
                peer = host_call(info, action="register", thread=thread, label=args.label)["peer"]
                status["url"] += "#session=" + peer
            return status
        if args.action == "status" or (not info and args.action == "stop"):
            return status
        if not info:
            raise PageError("请先启动 WDB 侧栏。")
        data = dict(
            action=args.action,
            thread=thread,
            id=args.chat or "",
            last=args.last,
            focus=args.focus,
            binding=args.binding,
            basis=args.basis,
            limit=args.limit,
            event=args.event,
        )
        if args.action == "draft":
            data["draft"] = sys.stdin.read(6002).rstrip("\n")
        if args.action == "bind" and not args.confirm:
            raise PageError("绑定会把后续来信交给此 Codex 会话处理，请先确认。")
        result = host_call(info, **data)
        if args.action == "stop":
            deadline = time.monotonic() + 40
            while state_file(args.demo).exists():
                if time.monotonic() > deadline:
                    raise PageError("仍在关闭数据库副本，请稍后核对。")
                time.sleep(0.05)
        return result


def main():
    parser = argparse.ArgumentParser(description="WDB 侧栏 · 绑定当前 Codex 会话，收到来信后生成建议")
    parser.add_argument(
        "action",
        nargs="?",
        default="start",
        choices=[
            "start",
            "serve",
            "status",
            "context",
            "draft",
            "bind",
            "bindings",
            "pause",
            "resume",
            "focus",
            "unlink",
            "ignore",
            "later",
            "continue",
            "retry",
            "stop",
        ],
    )
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--demo-thread", choices=DEMO_THREADS, default="event")
    parser.add_argument("--confirm", action="store_true", help="确认后续来信由当前 Codex 会话处理")
    parser.add_argument("--label", default="", help="本会话显示名")
    parser.add_argument("--focus", default="")
    parser.add_argument("--limit", type=int, default=20)
    for key in ("chat", "last", "binding", "event", "basis", "keys", "account", "sqlcipher"):
        parser.add_argument("--" + key)
    parser.add_argument("--database", action="append")
    os.umask(0o077)
    try:
        value = command(parser.parse_args())
        if value is not None:
            print(json.dumps(value, ensure_ascii=False))
    except Exception as e:
        print(
            json.dumps(
                dict(error=str(e) if isinstance(e, PageError) else "侧栏操作失败", stage=type(e).__name__),
                ensure_ascii=False,
            )
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
