"""Local transport adapted from WDB Page 0.7.1 (MIT)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import select
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

from wdb_page_data import PageError

STATIC = Path(__file__).resolve().parent.parent / "assets" / "page"
FILES = {
    "/": ("index.html", "text/html"),
    "/page.css": ("page.css", "text/css"),
    "/follow.js": ("follow.js", "text/javascript"),
    "/follow.css": ("follow.css", "text/css"),
    "/page.js": ("page.js", "text/javascript"),
}
VERSION = "0.1.0"


def state_dir():
    return Path(
        os.environ.get("WDB_SIDEBAR_STATE", str(Path.home() / "Library/Application Support/WDB Sidebar"))
    )


def owned_client(client, port):
    """Only the launching OS user can obtain a live browser session on a shared Mac."""
    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["/usr/sbin/lsof", "-nP", "-a", "-u", str(os.getuid()), "-iTCP:" + str(client), "-Fn"],
                capture_output=True,
                timeout=6,
            )
            return f"n127.0.0.1:{client}->127.0.0.1:{port}".encode() in proc.stdout.splitlines()
        except (OSError, subprocess.TimeoutExpired):
            return False
    try:
        with open("/proc/net/tcp", encoding="ascii") as tcp:
            for line in tcp:
                fields = line.split()
                if (
                    len(fields) >= 8
                    and fields[1] == f"0100007F:{client:04X}"
                    and fields[2] == f"0100007F:{port:04X}"
                    and fields[7] == str(os.getuid())
                ):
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
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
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
            if not owned_client(self.client_address[1], self.server.server_port):
                return self.reply(
                    403,
                    "无法核验本机访问用户，请用启动页面的系统账号打开，或刷新重试。".encode(),
                    "text/plain",
                )
            payload = payload.replace(b"__WDB_NONCE__", self.server.browser_token.encode())
        self.reply(200, payload, mime)

    def changes(self):
        desk = self.server.desk
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        revision = -1
        while not desk.stopped:
            with desk.lock:
                desk.lock.wait_for(lambda: desk.stopped or desk.revision != revision)
                revision = desk.revision
            if select.select([self.connection], [], [], 0)[0]:
                return
            self.wfile.write(f"data: {revision}\n\n".encode())

    def do_POST(self):
        srv = self.server
        if not self.valid_host() or self.headers.get_content_type() != "application/json":
            return self.reply(403, {})
        host_call = self.path == "/host"
        if host_call:
            if "Origin" in self.headers or "Sec-Fetch-Site" in self.headers:
                return self.reply(403, {})
            expected = srv.host_token
        elif self.path in ("/api", "/changes"):
            if self.headers.get_all("Origin") != ["http://" + srv.address]:
                return self.reply(403, {})
            expected = srv.browser_token
        else:
            return self.reply(404, {})
        if not hmac.compare_digest(self.headers.get("X-WDB-Page", "").encode(), expected.encode()):
            return self.reply(403, {})
        length = self.headers.get("Content-Length", "")
        if (
            self.headers.get_all("Content-Length") != [length]
            or not re.fullmatch(r"[0-9]{1,5}", length)
            or int(length) > 65536
            or "Transfer-Encoding" in self.headers
        ):
            return self.reply(413, {})
        try:
            raw = self.rfile.read(int(length))
            if self.path == "/changes":
                return self.changes()
            data = json.loads(raw.decode())
            if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                raise ValueError()
            if host_call:
                answer = srv.desk.command(data)
            else:
                answer = srv.desk.request(data)
            self.reply(200, answer)
            if host_call and data["action"] == "stop":
                srv.wake_stop()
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
        self.timeout = None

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


def host_call(info, **data):
    url = f"http://127.0.0.1:{int(info['port'])}/host"
    req = Request(
        url,
        data=json.dumps(data, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "X-WDB-Page": info["token"]},
    )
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
        return info, dict(
            status,
            url=f"http://127.0.0.1:{info['port']}/",
            version=info["version"],
            running=True,
            pid=info["pid"],
        )
    except (OSError, KeyError, ValueError, TypeError):
        return None, {"running": False, "demo": demo}
