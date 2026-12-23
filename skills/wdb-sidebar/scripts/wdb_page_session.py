"""Bounded, in-memory reply state. Snapshot I/O never runs on HTTP threads."""

from __future__ import annotations

from dataclasses import replace
import threading
import time
from collections import OrderedDict

from wdb_page_data import MAX_MESSAGES, PageError, tag

MAX_DRAFT = 6000
MAX_SELECT = 30
EMPTY = {"messages": [], "more": False, "warning": ""}
OUTSIDE_LIST = "会话已不在最近列表中，请在微信核对最新内容。"


class Desk:
    def __init__(self, source, demo=False):
        self.source = source
        self.demo = demo
        self.lock = threading.Condition()
        self.revision = 1
        self.chats = {}
        self.books = {}
        self.histories = OrderedDict()
        self.focus = ""
        self.focus_rev = 0
        self.reload = ""
        self.warning = self.error = ""
        self.updated = 0
        self.refreshing = self.refresh_requested = True
        self.checking = False
        self.stopped = False
        self.follow_queue = {}
        self.pending = None
        self.loading = ""
        self.check = []
        self.sig = None
        self.last_use = time.monotonic()

    def notify(self):
        self.revision += 1
        self.lock.notify_all()

    def start(self):
        self.thread = threading.Thread(target=self.worker, daemon=True, name="page-snapshots")
        self.thread.start()

    def schedule(self, key, limit=60):
        self.pending = key, limit
        self.books[key]["error"] = ""
        self.notify()

    def refresh(self, key=""):
        self.reload = key
        self.refresh_requested = self.refreshing = True
        self.error = ""
        self.notify()

    def worker(self):
        while True:
            with self.lock:
                self.lock.wait_for(
                    lambda: (
                        self.stopped
                        or self.pending
                        or self.refresh_requested
                        or self.follow_queue
                        or self.check
                    )
                )
                if self.stopped:
                    return
                if self.pending:
                    job = "chat"
                    key, limit = self.pending
                    self.pending = None
                    if key not in self.chats:
                        continue
                    self.loading = key
                    chat = self.chats[key]
                elif self.refresh_requested:
                    job = "list"
                    reload = self.reload
                    self.reload = ""
                    self.refresh_requested = False
                elif self.follow_queue:
                    job = "watch"
                    key = next(iter(self.follow_queue))
                    chat = self.follow_queue.pop(key)
                    if key not in self.chats or chat.stamp != self.chats[key].stamp:
                        continue
                else:
                    job = "check"
                    batch = self.check
                    self.check = []
                self.notify()
            try:
                if job == "chat":
                    history = self.source.history(chat, limit)
                    with self.lock:
                        self.apply_thread(chat, history, limit)
                elif job == "watch":
                    history = self.source.history(chat, MAX_MESSAGES, watch=True)
                    with self.lock:
                        self.observe(chat, history)
                elif job == "list":
                    before = self.source.signature()
                    rows, warning = self.source.inbox()
                    with self.lock:
                        self.sig = before or self.source.signature()
                        self.apply_list(rows, warning, reload)
                else:
                    sides = self.source.directions(batch, lambda: self.stopped or bool(self.pending))
                    with self.lock:
                        for chat in batch:
                            if chat.key in sides and self.chats.get(chat.key) == chat:
                                self.chats[chat.key] = replace(chat, own=sides[chat.key])
                        if self.pending:
                            self.check = [c for c in batch if c.key not in sides]
            except Exception as exc:
                # Never echo exceptions, database paths, SQL, CLI stderr or message bodies.
                reason = (
                    str(exc)
                    if isinstance(exc, PageError)
                    else {
                        "resolve_source": "找不到本机数据源，请先配置 WDB CLI。",
                        "load_keys": "无法读取本机数据源配置，请检查 WDB CLI。",
                        "snapshot": "微信正在写入，暂时无法取得稳定副本，请重试。",
                        "open_database": "无法打开数据库副本，请检查 WDB CLI 数据源。",
                    }.get(getattr(exc, "stage", ""), "读取失败，请检查 WDB CLI 的连接状态后重试。")
                )
                with self.lock:
                    if job == "chat":
                        self.books[key]["error"] = reason
                    elif job == "watch":
                        self.watch_error(key, reason)
                    elif job == "list":
                        self.error = reason
                    else:
                        self.warning = "部分会话无法核实最后发言人，待回复列表可能不完整。"
            finally:
                with self.lock:
                    if job == "chat":
                        self.loading = ""
                    if job == "list":
                        self.refreshing = self.refresh_requested
                    if job in ("list", "check"):
                        self.checking = bool(self.check)
                    self.notify()

    def apply_list(self, rows, warning, reload=""):
        old = self.chats
        self.chats = {}
        self.check = []
        self.warning, self.error = warning, ""
        self.updated = int(time.time())
        for chat in rows:
            key = chat.key
            book = self.books.setdefault(
                key, dict(draft="", chosen=[], handled=False, rev=0, error="", limit=60)
            )
            if book["error"] == OUTSIDE_LIST:
                book["error"] = ""
            unchanged = key in old and chat.stamp == old[key].stamp
            if unchanged and chat.own is None:
                chat = replace(chat, own=old[key].own)
            if key in old and not unchanged:
                book["handled"] = False
                if key != self.focus:
                    self.histories.pop(key, None)
            self.chats[key] = chat
            if self.focus == key and (key == reload or not unchanged) and not self.busy(key):
                self.schedule(key, book["limit"])
            if (
                not chat.group
                and not chat.special
                and chat.own is None
                and chat.time
                and (not unchanged or key == reload)
            ):
                self.check.append(chat)
        for key in old.keys() - self.chats.keys():
            # Retain unfinished drafts, keeping the exact original conversation id.
            if self.books[key]["draft"] or key == self.focus:
                # Unpinning an old conversation may move it beyond the recent
                # window. Keep the open editor and draft, never a stale pin.
                self.chats[key] = replace(old[key], pinned=False)
                self.books[key]["error"] = OUTSIDE_LIST
            else:
                self.books.pop(key, None)
                self.histories.pop(key, None)

    def apply_thread(self, chat, history, limit):
        key = chat.key
        if key not in self.chats or self.chats[key].stamp != chat.stamp:
            return
        book = self.books[key]
        if self.histories.get(key, EMPTY)["messages"] != history["messages"]:
            self.focus_rev += int(self.focus == key)
        book["limit"] = limit
        book["error"] = ""
        self.histories[key] = history
        self.histories.move_to_end(key)
        while len(self.histories) > 12:
            self.histories.popitem(last=False)
        items = history["messages"]
        live = {m["id"] for m in items}
        if any(k not in live for k in book["chosen"]):
            book["chosen"] = [k for k in book["chosen"] if k in live]
            book["rev"] += 1
            history["warning"] = "部分选中消息已不在当前窗口，请重新核对。" + history["warning"]
        if items and not history["warning"] and items[-1]["time"] >= chat.time:
            latest = next((m for m in reversed(items) if m["type"] != "system"), None)
            if latest and latest["own"] is not None:
                self.chats[key] = replace(chat, own=latest["own"])

    def busy(self, key):
        return bool(key and (self.loading == key or self.pending and self.pending[0] == key))

    def view(self, key):
        rows = []
        for k, chat in self.chats.items():
            b = self.books[k]
            rows.append(dict(chat.view(), hasDraft=bool(b["draft"]), handled=b["handled"]))
        current = None
        if key and key in self.chats:
            current = dict(id=key, busy=self.busy(key), **self.books[key], **self.histories.get(key, EMPTY))
        return dict(
            revision=self.revision,
            demo=self.demo,
            chats=rows,
            thread=current,
            focus=self.focus,
            updating=self.refreshing,
            checking=self.checking,
            updated=self.updated,
            warning=self.warning,
            error=self.error,
        )

    def request(self, data):
        with self.lock:
            self.last_use = time.monotonic()
            action, key = data.get("action"), data.get("id", "")
            if not isinstance(key, str) or (key and key not in self.chats):
                raise PageError("会话已变化，请刷新。")
            if action == "state":
                if data.get("revision") == self.revision:
                    return {"revision": self.revision}
            elif action == "refresh":
                self.refresh(key)
            elif action == "open":
                if key != self.focus:
                    self.focus = key
                    self.focus_rev += 1
                    self.pending = None
                    self.notify()
                if key and (key not in self.histories or self.books[key]["error"]) and not self.busy(key):
                    self.schedule(key, self.books[key]["limit"])
            elif key and action in ("more", "retry"):
                limit = self.books[key]["limit"]
                self.schedule(key, min(limit + 80, MAX_MESSAGES) if action == "more" else limit)
            elif key and action == "edit":
                b = self.books[key]
                if b["rev"] != data.get("rev"):
                    raise PageError("草稿或引用已在别处更新。请保留你的修改，再核对最新版本。")
                if "draft" in data:
                    value = data["draft"]
                    if not isinstance(value, str) or len(value) > MAX_DRAFT or not self.valid_text(value):
                        raise PageError("草稿最多 6000 字。")
                    b["draft"] = value
                elif "chosen" in data:
                    chosen = data["chosen"]
                    if (
                        not isinstance(chosen, list)
                        or len(chosen) > MAX_SELECT
                        or not all(isinstance(x, str) for x in chosen)
                    ):
                        raise PageError("每次最多选择 30 条。")
                    ids = [m["id"] for m in self.histories.get(key, EMPTY)["messages"]]
                    if not set(chosen).issubset(ids):
                        raise PageError("这些消息已更新，请重新选择。")
                    b["chosen"] = [v for v in ids if v in chosen]
                elif type(data.get("handled")) is bool:
                    b["handled"] = data["handled"]
                else:
                    raise PageError("无效操作。")
                b["rev"] += 1
                self.notify()
                return dict(rev=b["rev"])
            else:
                raise PageError("无效操作。")
            return self.view(key)

    @staticmethod
    def valid_text(value):
        return not any(0xD800 <= ord(c) <= 0xDFFF for c in value)

    def host(self, action, limit=20, basis=None, draft=None):
        with self.lock:
            if action == "status":
                return dict(
                    ready=bool(self.updated),
                    updating=self.refreshing,
                    demo=self.demo,
                    count=len(self.chats),
                    active=bool(self.focus),
                    error=self.error,
                    warning=self.warning,
                )
            if action == "stop":
                self.stopped = True
                self.notify()
                return {"stopped": True}
            key = self.focus
            if not key or key not in self.histories or self.busy(key):
                raise PageError("请先在 WDB Page 打开一个会话，等消息加载完成。")
            book = self.books[key]
            chat, history = self.chats[key], self.histories[key]
            messages = history["messages"]
            version = tag(
                self.source.secret,
                key,
                self.focus_rev,
                chat.stamp,
                [m["id"] for m in messages],
                book["rev"],
                self.error,
                self.warning,
                book["error"],
                history["warning"],
            )
            if action == "context":
                if type(limit) is not int or not 1 <= limit <= 100:
                    raise PageError("请读取 1 到 100 条消息。")
                selected = set(book["chosen"])
                indices = {i for i, m in enumerate(messages) if m["id"] in selected}
                if indices:
                    relevant = {j for i in indices for j in range(max(0, i - 2), min(i + 2, len(messages)))}
                    items = [m for i, m in enumerate(messages) if i in relevant]
                else:
                    items = messages[-limit:]
                return dict(
                    name=chat.name,
                    group=chat.group,
                    pinned=chat.pinned,
                    special=chat.special,
                    basis=version,
                    draft=book["draft"],
                    messages=[dict(m, selected=m["id"] in selected) for m in items],
                    warning=" ".join(
                        filter(None, [self.error, self.warning, book["error"], history["warning"]])
                    ),
                    sent=False,
                )
            if action == "draft":
                if version != basis:
                    raise PageError("会话、引用或草稿已变更，未写入。请重新读取 page context。")
                if (
                    not isinstance(draft, str)
                    or not draft.strip()
                    or len(draft) > MAX_DRAFT
                    or not self.valid_text(draft)
                ):
                    raise PageError("请从标准输入提供 1 到 6000 字的草稿。")
                book["draft"] = draft
                book["rev"] += 1
                self.notify()
                return {"saved": True, "sent": False}
            raise PageError("无效操作。")
