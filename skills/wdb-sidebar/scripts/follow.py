"""Per-account binding journal. Only the owner of a thread can claim its events."""

from __future__ import annotations

from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import secrets
import time

from wdb_page_data import PageError, tag

LEASE = 15 * 60
DELAY = 10
REMINDER = 30 * 60
RETENTION = 7 * 86400


def text(value, limit, *, optional=False):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or (not optional and not value.strip())
        or any(0xD800 <= ord(c) <= 0xDFFF or ord(c) < 32 and c not in "\n\t" for c in value)
    ):
        raise PageError(f"请检查输入，最多 {limit} 字。")
    return value.strip()


def atomic(path, data):
    tmp = path.with_name(path.name + "." + secrets.token_hex(6))
    with tmp.open("x", encoding="utf8") as out:
        os.fchmod(out.fileno(), 0o600)
        json.dump(data, out, ensure_ascii=False)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)


def latest(rows):
    return next((m for m in reversed(rows) if m["type"] != "system"), None)


class Journal:
    """Single writer under Desk.lock + process lock. Never persist the source transcript."""

    def __init__(self, path: Path, secret: bytes, demo=False):
        self.path, self.secret, self.demo = path, secret, demo
        self.cache = {}
        self.data = json.loads(path.read_text()) if path.exists() else dict(version=1, peers={}, links={})
        if self.data.get("version") != 1:
            raise PageError("绑定文件版本不同，请升级侧栏。")

    @property
    def peers(self):
        return self.data["peers"]

    @property
    def links(self):
        return self.data["links"]

    @contextmanager
    def edit(self):
        old = copy.deepcopy(self.data)
        try:
            yield
            if self.data != old:
                atomic(self.path, self.data)
        except Exception:
            self.data = old
            raise

    def register(self, thread, label=""):
        key = tag(self.secret, "thread", thread)
        if not label and key in self.peers:
            return key
        with self.edit():
            p = self.peers.setdefault(key, dict(thread=thread, checked=0))
            p["label"] = text(label or "Codex", 60)
            p["suffix"] = thread[-6:]
        return key

    def peer(self, key):
        if not isinstance(key, str) or key not in self.peers:
            raise PageError("请从目标 Codex 会话启动 WDB 侧栏。")
        return self.peers[key]

    def active(self, key=None):
        return [b for b in self.links.values() if not b["paused"] and (key is None or b["chat"] == key)]

    def bind(self, chat, peer, focus, rows):
        self.peer(peer)
        if chat.special or not rows or not latest(rows):
            raise PageError("请先打开一个已加载消息的私聊或群。")
        if any(b["chat"] == chat.key and b["peer"] == peer for b in self.links.values()):
            raise PageError("已绑定这个会话，可修改关注重点。")
        if len(self.links) >= 100:
            raise PageError("最多保留 100 条绑定。")
        key = secrets.token_hex(12)
        with self.edit():
            self.links[key] = dict(
                id=key,
                chat=chat.key,
                user=chat.username,
                peer=peer,
                paused=False,
                focus=text(focus, 140, optional=True),
                cursor=rows[-1]["id"],
                event=None,
            )
        self.cache[chat.key] = rows
        return key

    def link(self, key, chat=None, peer=None):
        b = self.links.get(key) if isinstance(key, str) else None
        if not b or (chat and b["chat"] != chat) or (peer and b["peer"] != peer):
            raise PageError("绑定已变更，请刷新。")
        return b

    def change(self, b, op, data, rows=None):
        with self.edit():
            if op == "unlink":
                del self.links[b["id"]]
            elif op == "pause":
                b.update(paused=True, event=None)
            elif op == "resume":
                if not b["paused"]:
                    raise PageError("此绑定正在监听，无需恢复。")
                if not rows:
                    raise PageError("请先刷新消息。")
                b.update(paused=False, cursor=rows[-1]["id"], event=None)
                self.cache[b["chat"]] = rows
            elif op == "focus":
                b["focus"] = text(data.get("focus"), 140, optional=True)
                if b["event"]:
                    b["event"] = self.event("suggest", b["event"]["first"], time.time())
            else:
                e = b["event"]
                if not e or e["id"] != data.get("event"):
                    raise PageError("消息或建议已更新，请重新查看。")
                if op == "ignore":
                    b["event"] = None
                elif op == "later" and e["state"] == "ready":
                    e.update(due=time.time() + REMINDER, ticket="", until=0)
                elif op == "continue" and e["state"] == "ready" and e.get("work"):
                    e.update(state="continue", due=time.time(), ticket="", until=0)
                elif op == "retry" and e["state"] in ("uncertain", "failed"):
                    e.update(state=e.get("was", "continue"), due=time.time(), ticket="", until=0)
                    e.pop("error", None)
                else:
                    raise PageError("当前无法执行此操作。")

    def event(self, state, first, now):
        return dict(
            id=secrets.token_hex(12),
            state=state,
            first=first,
            due=now + (1 if self.demo else DELAY),
            created=now,
            ticket="",
            until=0,
        )

    def observe(self, key, rows, now):
        if not rows:
            return
        indexes = {row["id"]: i for i, row in enumerate(rows)}
        with self.edit():
            for b in self.active(key):
                cursor = b["cursor"]
                if cursor == rows[-1]["id"]:
                    continue
                if cursor not in indexes:
                    raise PageError("新消息超出窗口或原消息已撤回，请核对后暂停再恢复绑定。")
                items = rows[indexes[cursor] + 1 :]
                b["cursor"] = rows[-1]["id"]
                last = latest(items)
                if not last or last["own"] is not False:
                    # Also revoke old responses if a withdrawal or ambiguous sender intervenes.
                    b["event"] = None
                    continue
                tail = [m for m in items if m["type"] != "system"]
                incoming = []
                for m in reversed(tail):
                    if m["own"] is not False:
                        break
                    incoming.append(m)
                first = incoming[-1]["id"]
                prev = b.get("event")
                if prev and prev["state"] == "suggest" and len(tail) == len(incoming):
                    first = prev["first"]
                b["event"] = self.event("suggest", first, now)
        self.cache[key] = rows

    def expire(self, now):
        changed = False
        with self.edit():
            for b in self.active():
                e = b["event"]
                if not e:
                    continue
                if now - e["created"] > RETENTION:
                    b["event"] = None
                    changed = True
                elif e["ticket"] and e["until"] <= now:
                    if e["state"] == "continue":
                        e["state"] = "uncertain"
                    e.update(ticket="", until=0)
                    changed = True
        return changed

    def take(self, peer, allowed, now, event_id=None):
        p = self.peer(peer)
        self.expire(now)
        jobs = [b for b in self.active() if b["peer"] == peer and b["event"]]
        jobs.sort(key=lambda b: b["event"]["due"])
        with self.edit():
            p["checked"] = int(now)
            for b in jobs:
                e = b["event"]
                if event_id and e["id"] != event_id:
                    continue
                if e["ticket"] or e["due"] > now or e["state"] not in ("suggest", "continue"):
                    continue
                key = b["chat"]
                rows = self.cache.get(key, [])
                if key not in allowed or not rows or rows[-1]["id"] != b["cursor"]:
                    continue
                # Avoid handing off anything preceding the binding, or an unrelated chat.
                start = next((i for i, m in enumerate(rows) if m["id"] == e["first"]), None)
                if start is None:
                    raise PageError("本次来信超出窗口，请重新核对。")
                batch = rows[start:]
                messages = [
                    {k: m[k] for k in ("speaker", "time", "type", "quote")} | dict(text=m["text"][:1200])
                    for m in batch[-20:]
                    if m["own"] is False
                ]
                if not messages:
                    continue
                e.update(ticket=secrets.token_hex(16), until=now + LEASE)
                return dict(
                    ticket=e["ticket"],
                    kind=e["state"],
                    name=allowed[key].name,
                    group=allowed[key].group,
                    focus=b["focus"],
                    messages=messages,
                    truncated=len(batch) > 20 or any(len(m["text"]) > 1200 for m in batch),
                    work=e.get("work", ""),
                    sent=False,
                )
        return None

    def finish(self, peer, ticket, result, allowed, now):
        if not ticket or not isinstance(result, dict):
            raise PageError("请提供本次领取的凭据和结果。")
        with self.edit():
            for b in self.active():
                e = b["event"]
                if (
                    b["peer"] == peer
                    and e
                    and e["ticket"] == ticket
                    and e["until"] > now
                    and b["chat"] in allowed
                ):
                    if e["state"] == "continue":
                        e.update(state="done", outcome=text(result.get("outcome"), 1200))
                    elif result.get("skip") is True:
                        b["event"] = None
                    else:
                        reply = text(result.get("reply", ""), 1500, optional=True)
                        work = text(result.get("work", ""), 1200, optional=True)
                        if not reply and not work:
                            raise PageError("请提供回复或工作建议。")
                        e.update(state="ready", reply=reply, work=work)
                    e.update(ticket="", until=0)
                    return
        raise PageError("结果已过期，或会话不匹配。未覆盖现有建议。")

    def public(self, b, now):
        v = {k: b[k] for k in ("id", "peer", "paused", "focus")}
        e = b["event"]
        if e and (e["due"] <= now or e["ticket"]):
            v["event"] = {
                k: e[k] for k in ("id", "state", "created", "reply", "work", "outcome", "error") if k in e
            }
            v["event"]["processing"] = bool(e["ticket"])
        elif e:
            v["later"] = e["due"] > e["created"] + DELAY + 1
        return v
