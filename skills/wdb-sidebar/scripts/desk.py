"""One snapshot worker for the visible page and all background subscriptions."""

from __future__ import annotations

import time
import re
from follow import Journal
from wdb_page_data import PageError, tag
from wdb_page_session import Desk

OPS = ("pause", "resume", "unlink", "focus", "ignore", "continue", "later", "retry")
DEMO_THREADS = {"event": "读书会筹备", "design": "邀请卡设计"}


class Sidebar(Desk):
    def __init__(self, source, journal: Journal, demo=False):
        super().__init__(source, demo)
        self.log = journal
        self.problems = {}
        self.behind = {}
        self.waiting = set()
        self.signal = lambda: None
        self.worker_error = ""
        self.held = set()
        self.align()
        if demo:
            for name, label in DEMO_THREADS.items():
                journal.register(name, label)

    def align(self):
        self.source.followed = frozenset(b["user"] for b in self.log.links.values())
        keys = {b["chat"] for b in self.log.active()}
        for k in set(self.log.cache) | set(self.problems) | self.waiting:
            if k not in keys:
                self.log.cache.pop(k, None)
                self.waiting.discard(k)
                self.problems.pop(k, None)
                self.behind.pop(k, None)
                self.follow_queue.pop(k, None)

    def apply_list(self, rows, warning, reload=""):
        old = self.chats
        super().apply_list(rows, warning, reload)
        visible = {c.key for c in rows}
        for key in {b["chat"] for b in self.log.active()}:
            if key not in visible:
                self.watch_error(key, "聊天不在当前账号的可见列表里，已停止处理。")
                continue
            chat = self.chats[key]
            if (
                key not in old
                or key in self.problems
                or key == reload
                or key not in self.log.cache
                or old[key].stamp != chat.stamp
            ):
                self.waiting.add(key)
                self.follow_queue[key] = chat

    def watch_error(self, key, reason):
        self.waiting.discard(key)
        self.behind.pop(key, None)
        self.problems[key] = reason

    def observe(self, chat, history):
        key = chat.key
        if not self.log.active(key):
            return
        if history["warning"] or self.warning or not history["messages"]:
            self.watch_error(key, history["warning"] or self.warning or "未读到消息。")
            if history.get("lagging"):
                self.behind[key] = history["lagging"]
            return
        self.log.observe(key, history["messages"], time.time())
        self.behind.pop(key, None)
        self.waiting.discard(key)
        self.problems.pop(key, None)

    def notify(self):
        super().notify()
        self.signal()

    def rehearse(self, now):
        # Explicit demo only. Exercise exactly the same delivery protocol as the host.
        for name in DEMO_THREADS:
            peer = tag(self.source.secret, "thread", name)
            if not any(
                b["peer"] == peer and b["event"] and b["event"]["state"] in ("suggest", "continue")
                for b in self.log.active()
            ):
                continue
            job = self.log.take(peer, self.allowed(), now)
            if job:
                if job["kind"] == "continue":
                    result = {"outcome": "演练完成，已在模拟会话列出需核对的场次和时间。"}
                else:
                    result = {
                        "reply": "收到，我先核对一下时间，再跟你确认。",
                        "work": (
                            "核对邀请卡上的时间和场次。"
                            if name == "design"
                            else "核对场地时间，确认后更新读书会安排。"
                        ),
                    }
                self.log.finish(peer, job["ticket"], result, self.allowed(), now)
                self.notify()

    def allowed(self):
        if self.error or self.warning or self.refreshing or self.sig != self.source.signature():
            return {}
        return {k: c for k, c in self.chats.items() if k not in self.problems and k not in self.waiting}

    def baseline(self, key, expected):
        rows = self.histories.get(key, {}).get("messages", [])
        if (
            self.busy(key)
            or self.refreshing
            or self.error
            or self.warning
            or not rows
            or self.histories[key]["warning"]
            or self.books[key]["error"]
            or self.sig != self.source.signature()
            or rows[-1]["id"] != expected
        ):
            raise PageError("消息正在变化，请刷新并核对最新一条。")
        return rows

    def mutate(self, data, peer=None):
        op, key = data["action"], data.get("id")
        if not isinstance(key, str):
            raise PageError("请先选中聊天。")
        if op == "bind":
            if key not in self.chats or not key:
                raise PageError("聊天已变化。")
            rows = self.baseline(key, data.get("last"))
            bid = self.log.bind(self.chats[key], peer or data.get("peer"), data.get("focus", ""), rows)
        else:
            bid = data.get("binding")
            b = self.log.link(bid, chat=key, peer=peer)
            if peer is None and key != b["chat"]:
                raise PageError("请重新选择聊天。")
            if op in ("continue", "retry") and b["chat"] not in self.allowed():
                raise PageError("请先核对最新消息。")
            rows = self.baseline(b["chat"], data.get("last")) if op == "resume" else None
            self.log.change(b, op, data, rows)
        self.align()
        self.notify()
        return dict(saved=True, binding=bid, sent=False)

    def public_peers(self):
        return {
            k: dict(label=p["label"], suffix=p["suffix"], held=k in self.held, checked=p["checked"])
            for k, p in self.log.peers.items()
        }

    def view(self, key):
        view = super().view(key)
        view["engineError"] = self.worker_error
        view["peers"] = self.public_peers()
        now = time.time()
        for row in view["chats"]:
            links = [b for b in self.log.links.values() if b["chat"] == row["id"]]
            row["bound"] = len(links)
            row["suggestions"] = sum(
                1 for b in links if b["event"] and b["event"]["state"] == "ready" and b["event"]["due"] <= now
            )
            if key == row["id"]:
                view["links"] = [self.log.public(b, now) for b in links]
                view["watchError"] = self.problems.get(key, "")
                view["watching"] = key in self.waiting
        view["missing"] = [
            dict(id=b["id"], chat=b["chat"], peer=b["peer"], paused=b["paused"])
            for b in self.log.links.values()
            if b["chat"] not in self.chats
        ]
        return view

    def request(self, data):
        op = data["action"]
        with self.lock:
            if op == "bind" or (op in OPS and (op != "retry" or "binding" in data)):
                return self.mutate(data)
            if op == "adopt":
                key = data.get("id")
                b = self.log.link(data.get("binding"), chat=key)
                e = b["event"]
                if (
                    not key
                    or key not in self.allowed()
                    or not e
                    or e["id"] != data.get("event")
                    or e["state"] != "ready"
                    or not e.get("reply")
                    or self.books[key]["draft"]
                    or not self.histories.get(key, {}).get("messages")
                    or self.histories[key]["messages"][-1]["id"] != b["cursor"]
                ):
                    raise PageError("草稿或消息已变化，请核对后手动复制。")
                return super().request(dict(action="edit", id=key, rev=data.get("rev"), draft=e["reply"]))
            if op == "simulate" and self.demo:
                from wdb_page_demo import append

                key = data.get("id")
                if not isinstance(key, str) or key not in self.chats:
                    raise PageError("请打开演示会话。")
                append(self.source.args.database[0], self.chats[key].username, data.get("own") is True)
                return dict(simulated=True)
            if op == "open" and not self.refreshing and self.sig != self.source.signature():
                self.refresh()
            return super().request(data)

    def command(self, data):
        with self.lock:
            op = data["action"]
            if op == "status":
                return dict(
                    self.host("status"),
                    bindings=len(self.log.links),
                    watching=len(self.log.active()),
                    pending=sum(bool(b["event"]) for b in self.log.active()),
                    stalled=len(self.problems),
                    engineError=self.worker_error,
                    held=len(self.held),
                )
            if op in ("stop", "context", "draft"):
                result = self.host(op, data.get("limit", 20), data.get("basis"), data.get("draft"))
                if op == "context":
                    result.update(
                        chat=self.focus,
                        last=self.histories[self.focus]["messages"][-1]["id"]
                        if self.histories[self.focus]["messages"]
                        else "",
                    )
                return result
            thread = data.get("thread", "")
            if not isinstance(thread, str) or not (
                re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", thread)
                or self.demo
                and thread in DEMO_THREADS
            ):
                raise PageError("请在要绑定的 Codex 会话内运行。")
            peer = tag(self.source.secret, "thread", thread)
            if op == "register":
                self.log.register(thread, data.get("label", ""))
                self.notify()
                return dict(peer=peer)
            self.log.peer(peer)
            if op == "bindings":
                return dict(
                    session=self.public_peers()[peer],
                    bindings=[
                        dict(
                            self.log.public(b, time.time()),
                            chat=b["chat"],
                            name=self.chats[b["chat"]].name if b["chat"] in self.chats else "不可见",
                            error=self.problems.get(b["chat"], ""),
                        )
                        for b in self.log.links.values()
                        if b["peer"] == peer
                    ],
                )
            if op == "bind" or op in OPS:
                if op == "bind" and data.get("id") != self.focus:
                    raise PageError("当前选择已变化。")
                return self.mutate(data, peer)
            raise PageError("无效的宿主命令。")
