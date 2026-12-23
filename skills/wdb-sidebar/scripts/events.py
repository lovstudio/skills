"""macOS kqueue: idle until a file, a host action, or an existing event needs attention."""

from __future__ import annotations

import os
from pathlib import Path
import select
import socket
import threading
import time

import agent
from follow import RETENTION
from wdb_page_data import PageError


class Files:
    def __init__(self, wake):
        self.kq = select.kqueue()
        self.wake = wake
        self.fds = {}
        self.kq.control([select.kevent(wake, filter=select.KQ_FILTER_READ, flags=select.KQ_EV_ADD)], 0)

    def close(self):
        self.kq.close()
        for fd in self.fds.values():
            os.close(fd)

    def subscribe(self, paths):
        flags = (
            select.KQ_NOTE_WRITE
            | select.KQ_NOTE_EXTEND
            | select.KQ_NOTE_DELETE
            | select.KQ_NOTE_RENAME
            | select.KQ_NOTE_REVOKE
            | select.KQ_NOTE_ATTRIB
        )
        for path in set(self.fds) - paths:
            os.close(self.fds.pop(path))
        for path in paths - self.fds.keys():
            try:
                fd = os.open(path, 0x8000 | os.O_CLOEXEC)  # Darwin O_EVTONLY
            except FileNotFoundError:
                continue
            self.fds[path] = fd
            self.kq.control(
                [
                    select.kevent(
                        fd,
                        filter=select.KQ_FILTER_VNODE,
                        flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                        fflags=flags,
                    )
                ],
                0,
            )

    def wait(self, timeout):
        events = self.kq.control(None, 128, timeout)
        changed = set()
        files = {v: k for k, v in self.fds.items()}
        for e in events:
            if e.filter == select.KQ_FILTER_READ:
                self.wake.recv(65536)
            elif e.ident in files:
                path = files[e.ident]
                changed.add(path)
                if e.fflags & (select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME | select.KQ_NOTE_REVOKE):
                    os.close(self.fds.pop(path))
        return changed


class Engine:
    def __init__(self, desk):
        self.d = desk
        self.input, self.output = socket.socketpair()
        self.output.setblocking(False)
        self.files = Files(self.input)
        self.held = {}
        self.running = set()
        self.ready_ids = set()
        self.thread = threading.Thread(target=self.loop, daemon=True, name="wdb-events")
        desk.signal = self.signal

    def signal(self):
        try:
            self.output.send(b"1")
        except (BlockingIOError, OSError):
            pass

    def close(self):
        self.signal()
        self.thread.join()
        self.files.close()
        self.input.close()
        self.output.close()

    def fail(self, b, message):
        with self.d.log.edit():
            e = b["event"]
            e.update(was=e["state"], state="failed", error=message, ticket="", until=0)
        self.d.notify()

    def dispatch(self, peer, eid):
        d = self.d
        log = d.log
        claim = {}

        def pending():
            return next(
                (
                    b
                    for b in log.active()
                    if b["peer"] == peer
                    and b["event"]
                    and b["event"]["id"] == eid
                    and b["event"]["state"] in ("suggest", "continue")
                ),
                None,
            )

        def acquire():
            with d.lock:
                if d.stopped or not pending():
                    return None
                job = log.take(peer, d.allowed(), time.time(), eid)
                if job:
                    claim["ticket"] = job.pop("ticket")
                    d.notify()
                return job

        try:
            result = agent.run(log.peers[peer]["thread"], acquire)
            if result:
                with d.lock:
                    d.lock.wait_for(
                        lambda: d.stopped or not pending() or pending()["chat"] in d.allowed(), timeout=45
                    )
                    if not d.stopped and pending():
                        log.finish(peer, claim["ticket"], result, d.allowed(), time.time())
                        d.notify()
        except agent.Busy as busy:
            with d.lock:
                if pending():
                    self.held[peer] = busy.path
                    d.held.add(peer)
        except Exception as exc:
            with d.lock:
                b = pending()
                if b:
                    self.fail(
                        b, str(exc) if isinstance(exc, PageError) else "调用 Codex 失败，请核对原会话后重试。"
                    )
        finally:
            with d.lock:
                self.running.discard(peer)
                d.notify()

    def schedule(self, now):
        d = self.d
        if d.log.expire(now):
            d.notify()
        jobs = [b for b in d.log.active() if b["event"]]
        due = {b["event"]["id"] for b in jobs if b["event"]["due"] <= now}
        if due != self.ready_ids:
            self.ready_ids = due
            d.notify()
        dates = []
        for b in jobs:
            e = b["event"]
            dates.append(e["created"] + RETENTION)
            if e["ticket"]:
                dates.append(e["until"])
            elif e["due"] > now:
                dates.append(e["due"])
        queued = [
            b
            for b in jobs
            if b["event"]["id"] in due
            and b["event"]["state"] in ("suggest", "continue")
            and not b["event"]["ticket"]
        ]
        for peer in set(self.held) - {b["peer"] for b in queued}:
            self.held.pop(peer)
            d.held.discard(peer)
        if d.demo and queued and d.allowed():
            d.rehearse(now)
        elif queued:
            allowed = d.allowed()
            for b in sorted(queued, key=lambda r: r["event"]["due"]):
                peer = b["peer"]
                if (
                    peer in self.running
                    or peer in self.held
                    or b["chat"] not in allowed
                    or len(self.running) >= 3
                ):
                    continue
                self.running.add(peer)
                threading.Thread(target=self.dispatch, args=(peer, b["event"]["id"]), daemon=True).start()
        return dates

    def loop(self):
        try:
            self.listen()
        except Exception as exc:
            with self.d.lock:
                self.d.worker_error = "文件监听已停止，请重启侧栏。" + type(exc).__name__
                self.d.notify()

    def listen(self):
        d = self.d
        dirty = None
        changed = set()
        known = set()
        while True:
            with d.lock:
                if d.stopped:
                    return
                now = time.time()
                paths = set()
                if d.log.active():
                    for p in d.source.watch_paths:
                        paths.update([p, p.parent, Path(str(p) + "-wal")])
                tracked = set(self.held.values())
                # A session write can precede its message. Subscribe only to the lagging
                # shards, then compare to the pre-snapshot version to close the race.
                shards = {
                    file
                    for sig in d.behind.values()
                    for p in sig
                    for file in (p, p.parent, Path(str(p) + "-wal"))
                }
                self.files.subscribe(paths | tracked | shards)
                for key, sig in list(d.behind.items()):
                    if (
                        key not in d.waiting
                        and key in d.chats
                        and any(d.source.fingerprint(p) != before for p, before in sig.items())
                    ):
                        d.behind.pop(key)
                        d.waiting.add(key)
                        d.follow_queue[key] = d.chats[key]
                        if d.focus == key and not d.busy(key):
                            d.schedule(key, d.books[key]["limit"])
                        d.notify()
                # Register first, then recheck, so a completion during registration isn't lost.
                for peer, path in list(self.held.items()):
                    if path not in known or path in changed:
                        if not path.exists() or not agent.active(path):
                            self.held.pop(peer)
                            d.held.discard(peer)
                            d.notify()
                if paths and (paths - known or changed & paths) and d.sig != d.source.signature():
                    if dirty is None:
                        dirty = now + (0.05 if d.demo else 0.45)
                if not paths:
                    dirty = None
                if dirty and dirty <= now:
                    if not d.refreshing and not d.waiting:
                        if d.sig != d.source.signature():
                            d.refresh()
                        dirty = None
                    else:
                        # Re-evaluate on the snapshot worker's completion signal.
                        dirty = -1
                if dirty == -1 and not d.refreshing and not d.waiting:
                    dirty = now
                known = paths | tracked
                dates = self.schedule(now)
                if dirty and dirty > 0:
                    dates.append(dirty)
                # Every deadline belongs to an actual change, pending burst, lease or snooze.
                timeout = max(0, min(dates) - time.time()) if dates else None
            changed = self.files.wait(timeout)
