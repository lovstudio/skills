"""Loopback-only WDB Page, invoked by wdb_cli.py page."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

from wdb_page_data import PageError, Source
from wdb_page_session import Desk, MAX_DRAFT

STATIC = Path(__file__).resolve().parent.parent / "assets" / "page"
FILES = {"/": ("index.html", "text/html"), "/page.css": ("page.css", "text/css"),
         "/page.js": ("page.js", "text/javascript")}
VERSION = "0.7.1"
EXPIRY = 4 * 3600


def state_dir():
    return Path(os.environ.get("WDB_PAGE_STATE", str(Path.home() / "Library/Application Support/WDB Page")))


def owned_client(client, port):
    """Only the launching OS user can obtain a live browser session on a shared Mac."""
    if sys.platform == "darwin":
        try:
            proc = subprocess.run(["/usr/sbin/lsof", "-nP", "-a", "-u", str(os.getuid()),
                                   "-iTCP:" + str(client), "-Fn"], capture_output=True, timeout=6)
            return f"n127.0.0.1:{client}->127.0.0.1:{port}".encode() in proc.stdout.splitlines()
        except (OSError, subprocess.TimeoutExpired):
            return False
    try:
        with open("/proc/net/tcp", encoding="ascii") as tcp:
            for line in tcp:
                fields = line.split()
                if (len(fields) >= 8 and fields[1] == f"0100007F:{client:04X}" and
                        fields[2] == f"0100007F:{port:04X}" and fields[7] == str(os.getuid())):
                    return True
    except OSError:
        pass
    return False


class Handler(BaseHTTPRequestHandler):
    server_version = "WDB"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def log_message(self, *args):
        pass

    def reply(self, status, data, content_type="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get_all("Host") == [self.server.address]

    def do_GET(self):
        # A versioned link makes an already-open sidebar navigate after an
        # upgrade. It must go through exactly the same owner check as "/".
        path = "/" if re.fullmatch(r"/\?v=\d{1,4}\.\d{1,4}\.\d{1,4}", self.path) else self.path
        if not self.valid_host() or path not in FILES:
            return self.reply(404, {})
        name, mime = FILES[path]
        payload = (STATIC / name).read_bytes()
        if path == "/":
            if not self.server.desk.demo and not owned_client(self.client_address[1], self.server.server_port):
                return self.reply(403, "无法核验本机访问用户，请用启动页面的系统账号打开，或刷新重试。".encode(), "text/plain")
            payload = payload.replace(b"__WDB_NONCE__", self.server.browser_token.encode())
        self.reply(200, payload, mime)

    def do_POST(self):
        srv = self.server
        if not self.valid_host() or self.headers.get_content_type() != "application/json":
            return self.reply(403, {})
        host_call = self.path == "/host"
        if host_call:
            if "Origin" in self.headers or "Sec-Fetch-Site" in self.headers:
                return self.reply(403, {})
            expected = srv.host_token
        elif self.path == "/api":
            if self.headers.get_all("Origin") != ["http://" + srv.address]:
                return self.reply(403, {})
            expected = srv.browser_token
        else:
            return self.reply(404, {})
        if not hmac.compare_digest(self.headers.get("X-WDB-Page", "").encode(), expected.encode()):
            return self.reply(403, {})
        length = self.headers.get("Content-Length", "")
        if (self.headers.get_all("Content-Length") != [length] or not re.fullmatch(r"[0-9]{1,5}", length)
                or int(length) > 65536 or "Transfer-Encoding" in self.headers):
            return self.reply(413, {})
        try:
            raw = self.rfile.read(int(length))
            data = json.loads(raw.decode())
            if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                raise ValueError()
            if host_call:
                answer = srv.desk.host(data["action"], data.get("limit", 20), data.get("basis"), data.get("draft"))
            else:
                answer = srv.desk.request(data)
            self.reply(200, answer)
        except PageError as e:
            self.reply(409, {"error": str(e)})
        except (ValueError, TypeError, UnicodeError, RecursionError):
            self.reply(400, {"error": "无效请求。"})


class Server(ThreadingHTTPServer):
    def __init__(self, desk, host_token, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.address = f"127.0.0.1:{self.server_port}"
        self.host_token = host_token
        self.browser_token = secrets.token_hex(32)
        self.desk = desk
        self.timeout = 0.5

    def handle_error(self, request, client_address):
        # A cancelled tab must not log a private request or stop the service.
        pass


def state_file(demo):
    return state_dir() / ("demo.json" if demo else "local.json")


def source_digest(args):
    config = {k: getattr(args, k) for k in ("database", "keys", "account", "sqlcipher", "demo")}
    config["cwd"] = os.getcwd() if args.database or args.keys else None
    if not args.demo:
        config["manifest"] = os.environ.get("WDB_KEYS_FILE")
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def serve(api, args):
    config = source_digest(args)
    path = state_file(args.demo)
    token = secrets.token_hex(32)
    with contextlib.ExitStack() as stack:
        lock = stack.enter_context(path.with_suffix(".lock").open("a"))
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PageError("已有本机页面正在运行或退出，请稍后重试。") from None
        if args.demo:
            from wdb_page_demo import create
            temp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="wdb-page-fixture-")))
            args.database, args.keys, args.sqlcipher = [str(create(temp, pinned=True))], str(temp / "no-keys"), None
        source = Source(api, args, secrets.token_bytes(32))
        desk = Desk(source, args.demo)
        # A local upgrade can preserve the sidebar URL. The listen address is
        # always loopback and each run still issues fresh credentials.
        port = 0 if args.demo else int(os.environ.get("WDB_PAGE_PORT", "0"))
        if port and not 1024 <= port <= 65535:
            raise PageError("WDB_PAGE_PORT 须为 1024 到 65535 之间的本机端口。")
        server = stack.enter_context(Server(desk, token, port))
        def stop(*_):
            desk.stopped = True
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        document = dict(port=server.server_port, token=token, pid=os.getpid(), config=config, version=VERSION)
        tmp = path.with_name(f".{os.getpid()}.json")
        tmp.write_text(json.dumps(document), encoding="utf-8")
        tmp.replace(path)
        try:
            desk.start()
            while not desk.stopped and time.monotonic() - desk.last_use < EXPIRY:
                server.handle_request()
        finally:
            desk.host("stop")
            # Let the in-flight operation close its private DB and WAL copies.
            desk.thread.join()
            if path.exists() and json.loads(path.read_text()).get("token") == token:
                path.unlink()


def host_call(info, **data):
    url = f"http://127.0.0.1:{int(info['port'])}/host"
    req = Request(url, data=json.dumps(data, ensure_ascii=False).encode(),
                  headers={"Content-Type": "application/json", "X-WDB-Page": info["token"]})
    try:
        with build_opener(ProxyHandler({})).open(req, timeout=4) as response:
            return json.load(response)
    except HTTPError as e:
        if e.code == 409:
            raise PageError(json.load(e)["error"]) from None
        raise


def running(demo):
    try:
        info = json.loads(state_file(demo).read_text(encoding="utf-8"))
        status = host_call(info, action="status")
        return info, dict(status, url=f"http://127.0.0.1:{info['port']}/", version=info["version"],
                          running=True, pid=info["pid"])
    except (OSError, KeyError, ValueError, TypeError):
        return None, {"running": False, "demo": demo}


def launch(api, args):
    wire = [sys.executable, "-B", str(Path(api.__file__).resolve())]
    for flag in ("keys", "account", "sqlcipher"):
        value = getattr(args, flag)
        if value:
            wire.append(f"--{flag}={value}")
    wire.extend("--database=" + item for item in args.database or [])
    wire += ["page", "serve"]
    if args.demo:
        wire.append("--demo")
    proc = subprocess.Popen(wire, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True, close_fds=True)
    for _ in range(120):
        info, status = running(args.demo)
        if info and info["pid"] == proc.pid:
            return status
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    raise PageError("页面未就绪，请检查 Python 环境和本机端口。")


def command(args, api):
    previous = os.umask(0o077)
    try:
        if args.demo and (args.keys or args.database or args.account or args.sqlcipher):
            raise PageError("演示模式不接受本机数据源参数。")
        if args.limit > 100:
            raise PageError("上下文最多读取 100 条消息。")
        folder = state_dir()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
            raise PageError("页面状态目录须为当前用户所有，权限须为 0700。")
        if args.action == "serve":
            serve(api, args)
            return {"running": False}
        with (folder / "start.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            info, status = running(args.demo)
            if args.action == "status":
                return status
            if args.action == "start":
                if info and (info["config"] != source_digest(args) or info["version"] != VERSION):
                    raise PageError("已运行另一数据源或版本，请先保存草稿并停止旧页面。")
                return status if info else launch(api, args)
            if not info:
                if args.action == "stop":
                    return status
                raise PageError("请先启动 WDB Page。")
            if args.action == "draft":
                if not args.basis:
                    raise PageError("请先运行 page context，再用 --basis 写入对应草稿。")
                draft = sys.stdin.read(MAX_DRAFT + 2).rstrip("\n")
                return host_call(info, action="draft", basis=args.basis, draft=draft)
            result = host_call(info, action=args.action, limit=args.limit)
            if args.action == "stop":
                deadline = time.monotonic() + 30
                while state_file(args.demo).exists():
                    if time.monotonic() > deadline:
                        raise PageError("服务仍在关闭临时副本，请稍后用 page status 核对。")
                    time.sleep(0.05)
            return result
    except PageError as e:
        raise api.WdbError(str(e), "page") from None
    except (OSError, ValueError) as e:
        raise api.WdbError("本机 WDB Page 连接失败", "page", kind=type(e).__name__) from None
    finally:
        os.umask(previous)
