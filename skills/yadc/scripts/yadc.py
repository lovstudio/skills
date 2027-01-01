#!/usr/bin/env python3
"""Serve YADC only on this Mac, with one local scanner and no remote dependencies."""
import argparse
import contextlib
import fcntl
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import stat
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import Request, build_opener, ProxyHandler

BASE = Path(__file__).resolve().parent.parent
SRC = BASE / 'scripts' / 'engine'
STATE = Path(os.getenv('YADC_STATE_DIR', Path.home() / 'Library/Application Support/YADC')).resolve()
INFO = STATE / 'server.json'
DATA = '/System/Volumes/Data'
ACTIONS = {'select', 'status', 'page', 'mark', 'skip', 'reset', 'goal', 'record', 'refresh', 'home', 'finder'}
VERSION = '0.10.0'


def key():
    h = hashlib.sha256(platform.machine().encode())
    for path in sorted(SRC.rglob('*')):
        if path.is_file():
            h.update(path.read_bytes())
    return h.hexdigest()[:16]


def build():
    folder = STATE / 'bin' / key()
    folder.mkdir(parents=True, exist_ok=True)
    binary = folder / 'yadc-index'
    if binary.exists():
        return binary
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        obj = Path(tmp) / 'io.o'
        subprocess.run(['/usr/bin/xcrun','clang','-O2','-Wall','-Werror','-c',
                        SRC/'DirectoryIO/DirectoryIO.c','-o',obj],check=True)
        subprocess.run(['/usr/bin/xcrun','swiftc','-O','-parse-as-library','-I',SRC/'DirectoryIO',
                        *sorted(SRC.glob('*.swift')),obj,'-o',Path(tmp)/'index'],check=True)
        os.replace(Path(tmp)/'index',binary)
    return binary


def volume():
    v = os.statvfs(DATA)
    return dict(capacity=v.f_blocks*v.f_frsize,free=v.f_bavail*v.f_frsize)


def validate(raw):
    if not isinstance(raw,str) or (not raw.startswith(('/', '~/')) and raw != '~'):
        raise ValueError('请指定绝对目录路径')
    path = Path(raw).expanduser().resolve(strict=True)
    if not path.is_dir():
        raise ValueError('请指定文件夹')
    return str(path)


def show_in_finder(root, raw):
    if not isinstance(raw, str) or not raw.startswith('/') or '\0' in raw:
        raise ValueError('请指定本机路径')
    base, target = Path(root), Path(raw)
    if '..' in target.parts or not target.is_relative_to(base):
        raise ValueError('路径超出本次扫描范围')
    # Reject replaced entries before following a link or crossing a mount point.
    item = base
    try:
        info = item.lstat()
        device = info.st_dev
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError('扫描位置已变更，请重新选择')
        for part in target.relative_to(base).parts:
            item /= part
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or info.st_dev != device:
                raise ValueError('路径超出本次扫描范围')
    except OSError as exc:
        raise ValueError('路径已移动或无法访问，请重新扫描') from exc
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise ValueError('只能定位文件或文件夹')
    # SF_DATALESS is absent from Python 3.9's stat module. Reveal placeholders
    # and bundles without asking macOS to download or launch their contents.
    reveal = (not stat.S_ISDIR(info.st_mode) or info.st_flags & 0x40000000
              or target.suffix.lower() in {'.app', '.bundle', '.pkg', '.plugin', '.framework', '.kext', '.appex'})
    options = ['-R'] if reveal else ['-b', 'com.apple.finder']
    try:
        subprocess.run(['/usr/bin/open', *options, str(target)], check=True, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('Finder 无法显示此路径') from exc
    return dict(revealed=bool(reveal))


class Worker:
    def __init__(self, binary, path):
        self.root = validate(path)
        self.job = subprocess.Popen([binary,self.root],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                    text=True,encoding='utf-8',bufsize=1)

    def call(self, data):
        self.job.stdin.write(json.dumps(data)+'\n')
        self.job.stdin.flush()
        line = self.job.stdout.readline()
        if not line:
            raise ValueError('扫描进程已退出，请重新选择目录')
        result = json.loads(line)
        if 'error' in result:
            raise ValueError(result['error'])
        return result

    def close(self):
        if self.job.poll() is None:
            self.job.terminate()
            try:
                self.job.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.job.kill()
                self.job.wait()
        self.job.stdin.close()
        self.job.stdout.close()


class Session:
    def __init__(self, binary, root=None):
        self.binary = binary
        self.worker = None
        self.lock = threading.Lock()
        self.generation = 0
        self.current = None
        self.last = time.monotonic()
        if root:
            self.action(dict(action='select',path=root))

    def action(self, body):
        with self.lock:
            self.last = time.monotonic()
            action = body['action']
            if action in ('select','home'):
                if action == 'select':
                    path = validate(body['path'])
                    if self.worker and path == self.worker.root:
                        return self.status()
                if self.worker:
                    self.worker.close()
                self.worker = None
                self.current = None
                self.generation += 1
                if action == 'select':
                    self.worker = Worker(self.binary,path)
            if action in ('select','home','status'):
                return self.status()
            if not self.worker or body.get('generation') != self.generation:
                raise ValueError('扫描位置已变更，请刷新')
            if action == 'finder':
                return show_in_finder(self.worker.root, body.get('path'))
            result = self.worker.call(body)
            if action == 'page' and not body.get('preview'):
                self.current = {k:body[k] for k in ('scope','logical','query','opened','foldersOnly','showParents') if k in body}
                self.current.update(path=result['here']['path'],version=result['version'])
            return result

    def status(self):
        if not self.worker:
            return dict(root=None,generation=self.generation,**volume())
        return dict(root=self.worker.root,generation=self.generation,**self.worker.call(dict(action='status')))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def finish_body(self, code, content, kind='application/json; charset=utf-8'):
        data = content if isinstance(content,bytes) else json.dumps(content,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError,ConnectionResetError):
            self.wfile.write(data)

    def do_GET(self):
        assets = {'/':('index.html','text/html'), '/app.js':('app.js','text/javascript'), '/style.css':('style.css','text/css')}
        path = self.path.partition('?')[0]
        if self.headers.get('Host') != self.server.address or path not in assets:
            return self.finish_body(404,{})
        name, mime = assets[path]
        self.finish_body(200,(BASE/'assets'/name).read_bytes(),mime+'; charset=utf-8')

    def do_POST(self):
        host = self.server.address
        if (self.path != '/api' or self.headers.get('Host') != host or self.headers.get('X-YADC') != '1'
                or self.headers.get('Origin','http://'+host) != 'http://'+host
                or self.headers.get('Sec-Fetch-Site','same-origin') != 'same-origin'
                or self.headers.get_content_type() != 'application/json'):
            return self.finish_body(403,{})
        try:
            length = int(self.headers.get('Content-Length','0'))
            if length < 1 or length > 256*1024:
                raise ValueError('请求过大')
            body = json.loads(self.rfile.read(length))
            session = self.server.session
            if body['action'] == 'context':
                result = dict(current=session.current)
            elif body['action'] in ACTIONS:
                result = session.action(body)
            else:
                raise ValueError('未知操作')
            self.finish_body(200,result)
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as e:
            self.finish_body(400,dict(error=str(e)))


def api(url,body):
    req = Request(url+'api',data=json.dumps(body).encode(),headers={'X-YADC':'1','Content-Type':'application/json'})
    with build_opener(ProxyHandler({})).open(req,timeout=60) as r:
        return json.load(r)


def info():
    if INFO.exists():
        data = json.loads(INFO.read_text())
        if data['url'].startswith('http://127.0.0.1:'):
            try:
                return data,api(data['url'],dict(action='status'))
            except OSError:
                pass
    return None,None


def serve(binary,root):
    def shutdown(*_):
        raise SystemExit
    signal.signal(signal.SIGTERM,shutdown)
    session = Session(binary,root)
    with ThreadingHTTPServer(('127.0.0.1',int(os.getenv('YADC_PORT','0'))),Handler) as server:
        server.timeout = 2
        server.address = '127.0.0.1:'+str(server.server_port)
        server.session = session
        data = dict(url='http://'+server.address+'/',pid=os.getpid(),version=VERSION,engine=key())
        file = STATE/'ready.tmp'
        file.write_text(json.dumps(data))
        file.replace(INFO)
        try:
            while time.monotonic()-session.last < 4*3600:
                server.handle_request()
        finally:
            if session.worker:
                session.worker.close()
            if INFO.exists() and json.loads(INFO.read_text()).get('pid') == os.getpid():
                INFO.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['start','status','context','stop','serve','inspect','scan','build'])
    p.add_argument('--root',help='Absolute folder to scan')
    p.add_argument('--threshold',type=int,default=100,help='Available GB warning threshold')
    a = p.parse_args()
    os.umask(0o077)
    STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    if a.root:
        a.root = validate(a.root)
    if a.command == 'serve':
        return serve(build(),a.root)
    if a.command == 'build':
        return print(build())
    if a.command in ('scan','inspect'):
        if not a.root:
            p.error('--root is required')
        with contextlib.closing(Worker(build(),a.root)) as w:
            while not w.call(dict(action='status'))['ready']:
                time.sleep(.25)
            if a.command == 'inspect':
                result = w.call(dict(action='record',threshold=a.threshold))
                result['low'] = result['free'] < result['threshold']*1000000000
            else:
                result = w.call(dict(action='page',limit=20))
                result = {k:result[k] for k in ('root','rootSize','free','capacity','top','volumes','examples')}
            print(json.dumps(result,ensure_ascii=False))
        return
    with (STATE/'start.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        data,status = info()
        if a.command == 'start':
            if not data:
                build()
                args = [sys.executable,str(Path(__file__).resolve()),'serve']
                if a.root: args += ['--root',a.root]
                with (STATE/'service.log').open('w') as log:
                    job = subprocess.Popen(args,cwd=STATE,start_new_session=True,stdin=subprocess.DEVNULL,
                                           stdout=log,stderr=log,close_fds=True)
                for _ in range(120):
                    if job.poll() is not None: break
                    if INFO.exists():
                        data,status = info()
                        if data and data['pid']==job.pid: break
                    time.sleep(.1)
                if not data: raise ValueError('启动失败，请检查 '+str(STATE/'service.log'))
            elif a.root and a.root != status['root']:
                api(data['url'],dict(action='select',path=a.root))
            return print(data['url'])
        if not data:
            print('未运行')
            return
        if a.command == 'stop':
            cmd = subprocess.check_output(['/bin/ps','-p',str(data['pid']),'-o','command='],text=True)
            if str(Path(__file__).resolve())+' serve' not in cmd:
                raise ValueError('当前服务不属于此安装位置')
            os.kill(data['pid'],signal.SIGTERM)
            for _ in range(60):
                if not INFO.exists(): break
                time.sleep(.1)
            if INFO.exists():
                raise ValueError('服务还未完成退出')
            print('YADC 已停止')
        elif a.command == 'context' and status.get('ready'):
            current = api(data['url'],dict(action='context'))['current'] or {}
            page = api(data['url'],dict(action='page',generation=status['generation'],limit=10,**current))
            print(json.dumps({k:page[k] for k in ('here','top','plan','planBytes','free','review')},ensure_ascii=False))
        else:
            print(json.dumps({**data,**status,'version':data['version'],'revision':status.get('version')},ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
