"""Ephemeral loopback viewer. All operations use the current inventory."""

import io
import json
import mimetypes
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from library import (
    MEDIA,
    checked,
    embedded,
    fresh,
    public,
    scan,
    select,
    summary,
    trash,
)

ASSETS = Path(__file__).resolve().parent.parent / "assets"


class Store:
    def __init__(self, args, tmp):
        self.args = args
        self.tmp = Path(tmp)
        self.lock = threading.RLock()
        self.video_lock = threading.Lock()
        self.refresh()

    def refresh(self):
        with self.lock:
            rows, self.warnings = scan(self.args)
            self.rows = {r["id"]: r for r in rows}
            self.pending = {}

    def prune(self):
        stale = [key for key, r in self.rows.items() if not fresh(r)]
        for key in stale:
            self.rows.pop(key)
        if stale:
            self.pending.clear()
            counts = {}
            for row in self.rows.values():
                if "duplicate" in row:
                    h = row["duplicate"]
                    counts[h] = counts.get(h, 0) + 1
            for row in self.rows.values():
                if "duplicate" in row:
                    row["copies"] = counts[row["duplicate"]]
                    if row["copies"] == 1:
                        row.pop("duplicate")

    def change(self, action, data):
        with self.lock:
            if action == "refresh":
                self.refresh()
                return {"updated": True}
            if not self.args.allow_trash:
                raise ValueError("只读模式")
            if action == "review":
                ids = data.get("ids")
                if not isinstance(ids, list) or not all(
                    isinstance(i, str) for i in ids
                ):
                    raise ValueError("清单无效")
                rows = select(self.rows.values(), ids)
                code = secrets.token_urlsafe(24)
                self.pending = {code: ids}
                return {"ticket": code, "items": [public(r) for r in rows]}
            if action == "trash":
                from library import plan

                ids = self.pending.pop(str(data.get("ticket")), None)
                if not ids:
                    raise ValueError("请重新核对清单")
                rows = select(self.rows.values(), ids)
                report = trash(rows, plan(rows))
                self.refresh()
                return report
            raise ValueError("未知操作")

    def movie(self, row, poster=False):
        if (
            row["kind"] != "video"
            or row["_path"].suffix.lower() != ".mov"
            or not shutil.which("ffmpeg")
        ):
            raise ValueError("此预览需要 FFmpeg")
        out = self.tmp / (row["id"] + (".jpg" if poster else ".mp4"))
        with self.video_lock:
            if not out.exists():
                with checked(row) as f:
                    if f.read(8)[4:] not in (b"ftyp", b"wide", b"moov", b"mdat"):
                        raise ValueError("无法识别 QuickTime 文件")
                tmp = self.tmp / (row["id"] + ".part" + out.suffix)
                try:
                    options = (
                        [
                            "-frames:v",
                            "1",
                            "-vf",
                            "thumbnail=5,scale='min(560,iw)':-2",
                            "-q:v",
                            "4",
                        ]
                        if poster
                        else [
                            "-map",
                            "0:a:0?",
                            "-vf",
                            "scale='min(1280,iw)':-2",
                            "-c:v",
                            "libx264",
                            "-pix_fmt",
                            "yuv420p",
                            "-preset",
                            "veryfast",
                            "-crf",
                            "25",
                            "-c:a",
                            "aac",
                            "-movflags",
                            "+faststart",
                        ]
                    )
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-v",
                            "error",
                            "-nostdin",
                            "-y",
                            "-f",
                            "mov",
                            "-protocol_whitelist",
                            "file",
                            "-i",
                            str(row["_path"]),
                            "-map",
                            "0:v:0",
                            *options,
                            str(tmp),
                        ],
                        check=True,
                        stderr=subprocess.DEVNULL,
                        timeout=600,
                    )
                    if not fresh(row):
                        raise ValueError("源文件已变化")
                    tmp.replace(out)
                except subprocess.SubprocessError:
                    raise ValueError("转码失败")
                finally:
                    tmp.unlink(missing_ok=True)
        return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def headers_for(self, code, mime, amount):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(amount))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )

    def reply(self, code, data, mime="application/json; charset=utf-8"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.headers_for(code, mime, len(data))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def route(self):
        host = self.server.host
        if self.headers.get("Host") != host or not self.path.startswith(
            self.server.prefix
        ):
            return None
        if self.command == "POST" and (
            self.headers.get("Origin") != "http://" + host
            or self.headers.get_content_type() != "application/json"
            or self.headers.get("X-Library") != "local"
        ):
            return None
        return self.path[len(self.server.prefix) :]

    def do_POST(self):
        route = self.route()
        if route not in ("refresh", "review", "trash"):
            return self.reply(403, {"error": "请求无效"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n < 1 or n > 4000000:
                raise ValueError("清单大小不合法")
            payload = json.loads(self.rfile.read(n))
            if not isinstance(payload, dict):
                raise ValueError("缺少清单")
            self.reply(200, self.server.store.change(route, payload))
        except (ValueError, OSError) as e:
            self.reply(409, {"error": str(e)})

    def do_GET(self):
        route = self.route()
        store = self.server.store
        if route is None:
            return self.reply(404, {})
        if route in ("", "style.css", "gallery.js"):
            return self.reply(
                200,
                (ASSETS / (route or "index.html")).read_bytes(),
                {
                    "": "text/html; charset=utf-8",
                    "style.css": "text/css",
                    "gallery.js": "text/javascript",
                }[route],
            )
        if route == "index":
            with store.lock:
                store.prune()
                rows = list(store.rows.values())
                data = {
                    "items": [public(r) for r in rows],
                    "summary": summary(rows),
                    "warnings": store.warnings,
                    "manage": store.args.allow_trash,
                    "duplicates": store.args.duplicates,
                    "ffmpeg": bool(shutil.which("ffmpeg")),
                }
            return self.reply(200, data)
        verb, _, key = route.partition("/")
        row = store.rows.get(key)
        if (
            verb not in ("media", "compatible", "poster")
            or not row
            or row["kind"] not in MEDIA
        ):
            return self.reply(404, {})
        try:
            if not fresh(row):
                raise ValueError("原路径已变更")
            if verb in ("compatible", "poster"):
                p = store.movie(row, verb == "poster")
                with p.open("rb") as stream:
                    self.stream(
                        stream,
                        p.stat().st_size,
                        "image/jpeg" if verb == "poster" else "video/mp4",
                    )
            elif row["source"] == "session":
                raw = embedded(row)
                mime = (
                    "image/png"
                    if raw.startswith(b"\x89PNG")
                    else "image/jpeg"
                    if raw.startswith(b"\xff")
                    else "image/gif"
                    if raw.startswith(b"GIF")
                    else "image/webp"
                    if raw[8:12] == b"WEBP"
                    else "image/avif"
                )
                self.stream(io.BytesIO(raw), len(raw), mime)
            else:
                mime = (
                    mimetypes.guess_type(row["name"])[0] or "application/octet-stream"
                )
                with checked(row) as f:
                    self.stream(f, row["size"], mime)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (ValueError, OSError):
            self.reply(409, {"error": "请刷新列表或检查本机解码支持"})

    do_HEAD = do_GET

    def stream(self, f, length, mime):
        start, end = 0, length - 1
        header = self.headers.get("Range")
        if header:
            m = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", header)
            if not m or not (m[1] or m[2]):
                return self.reply(416, {})
            if not m[1]:
                start = max(0, length - int(m[2]))
            else:
                start = int(m[1])
                end = min(end, int(m[2])) if m[2] else end
            if start > end:
                return self.reply(416, {})
        left = end - start + 1
        self.headers_for(206 if header else 200, mime, left)
        self.send_header("Accept-Ranges", "bytes")
        if header:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, length))
        self.end_headers()
        if self.command == "HEAD":
            return
        f.seek(start)
        while left:
            chunk = f.read(min(256 * 1024, left))
            if not chunk:
                return
            self.wfile.write(chunk)
            left -= len(chunk)


def server_for(args, tmp):
    store = Store(args, tmp)
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    http.host = "127.0.0.1:%d" % http.server_port
    http.prefix = "/" + secrets.token_urlsafe(24) + "/"
    http.store = store
    return http


def serve(args):
    with (
        tempfile.TemporaryDirectory(prefix="agent-storage-butler-") as tmp,
        server_for(args, tmp) as http,
    ):
        url = "http://" + http.host + http.prefix
        print(url, flush=True)
        print("仅本机访问。按 Ctrl+C 关闭。", flush=True)
        if args.open:
            import webbrowser
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        http.serve_forever()
