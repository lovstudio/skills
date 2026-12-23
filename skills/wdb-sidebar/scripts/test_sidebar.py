"""All fixtures are fictional. No live WeChat account, network, or Codex turn."""

import argparse
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import agent
import wdb_reader
from desk import Sidebar
from events import Engine
from follow import Journal, LEASE
from wdb_page_data import Source, PageError
from wdb_page_demo import create, append


def build(folder, path):
    args = argparse.Namespace(
        database=[str(path)], keys=str(folder / "no-keys"), sqlcipher=None, account=None
    )
    source = Source(wdb_reader, args, b"test")
    journal = Journal(folder / "test.json", source.secret)
    desk = Sidebar(source, journal)
    engine = Engine(desk)
    desk.start()
    engine.thread.start()
    return desk, engine


def wait(d, test, timeout=8):
    with d.lock:
        if not d.lock.wait_for(test, timeout):
            raise AssertionError((d.error, d.warning, d.problems, d.worker_error, len(d.waiting)))


def bind(d, name, thread, focus="场地"):
    wait(d, lambda: d.updated and not d.refreshing)
    key = next(k for k, c in d.chats.items() if c.name == name)
    d.request(dict(action="open", id=key))
    wait(d, lambda: key in d.histories and not d.busy(key))
    peer = d.command(dict(action="register", thread=thread, label=focus))["peer"]
    last = d.histories[key]["messages"][-1]["id"]
    b = d.request(dict(action="bind", id=key, peer=peer, last=last, focus=focus))["binding"]
    return key, peer, b


def close(d, engine):
    d.host("stop")
    engine.close()
    d.thread.join(5)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.path = create(self.folder, pinned=True)
        self.runs = []

        def run(thread, acquire):
            job = acquire()
            if job:
                self.runs.append((thread, job))
                return (
                    dict(reply="可以再确认一下吗？", work="核对" + job["focus"])
                    if job["kind"] == "suggest"
                    else {"outcome": "已核对"}
                )

        self.runner = patch("agent.run", side_effect=run)
        self.agent = self.runner.start()
        self.delay = patch("follow.DELAY", 0.15)
        self.delay.start()
        self.a = "00000000-0000-4000-8000-000000000001"
        self.b = "00000000-0000-4000-8000-000000000002"
        self.d, self.engine = build(self.folder, self.path)
        self.key, self.peer, self.bid = bind(self.d, "夏予", self.a)

    def tearDown(self):
        close(self.d, self.engine)
        self.runner.stop()
        self.delay.stop()
        self.tmp.cleanup()

    def event(self):
        return self.d.log.links[self.bid]["event"] or {}

    def ready(self):
        wait(self.d, lambda: self.event().get("state") == "ready")

    def op(self, action, **kw):
        return self.d.request(
            dict(action=action, id=self.key, binding=self.bid, event=self.event().get("id"), **kw)
        )

    def test_many_to_many_background(self):
        d = self.d
        _, _, bid2 = bind(d, "夏予", self.b, "邀请卡")
        _, _, bid3 = bind(d, "微光设计组", self.a, "印刷")
        d.request(dict(action="open", id=""))
        append(self.path, "xiayu")
        append(self.path, "xiayu")
        append(self.path, "design@chatroom")
        wait(d, lambda: all((b["event"] or {}).get("state") == "ready" for b in d.log.active()))
        self.assertEqual(
            sorted((t, j["focus"], len(j["messages"])) for t, j in self.runs),
            sorted([(self.a, "场地", 2), (self.b, "邀请卡", 2), (self.a, "印刷", 1)]),
        )
        self.assertNotIn("周六读书会可以", d.log.path.read_text())
        self.assertNotIn(self.a, json.dumps(d.view(self.key)))
        self.assertEqual(len({self.bid, bid2, bid3}), 3)

    def test_wal_created_after_binding_and_own_reply(self):
        with sqlite3.connect(str(self.path)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            append(self.path, "xiayu")
            self.ready()
            append(self.path, "xiayu", True)
            wait(self.d, lambda: not self.event())
        conn.close()
        self.assertEqual(len(self.runs), 1)

    def test_guard_adopt_and_continue(self):
        append(self.path, "xiayu")
        self.ready()
        event = self.event()["id"]
        self.op("adopt", rev=0)
        self.assertTrue(self.d.books[self.key]["draft"])
        with self.assertRaises(PageError):
            self.op("adopt", rev=1)
        self.op("continue")
        wait(self.d, lambda: self.event().get("state") == "done")
        self.assertEqual(self.runs[-1][1]["kind"], "continue")
        self.op("ignore")
        with self.assertRaises(PageError):
            self.d.request(dict(action="continue", id=self.key, binding=self.bid, event=event))

    def test_snooze_and_unlink(self):
        append(self.path, "xiayu")
        self.ready()
        self.op("later")
        b = self.d.log.links[self.bid]
        self.assertNotIn("event", self.d.log.public(b, time.time()))
        self.assertIn("event", self.d.log.public(b, time.time() + 1801))
        self.op("unlink")
        self.assertFalse(self.d.log.links)

    def test_restart_no_replay_and_offline_message(self):
        close(self.d, self.engine)
        append(self.path, "xiayu")
        self.d, self.engine = build(self.folder, self.path)
        self.ready()
        close(self.d, self.engine)
        self.d, self.engine = build(self.folder, self.path)
        wait(self.d, lambda: self.key in self.d.log.cache)
        self.assertEqual(len(self.runs), 1)

    def test_reply_cancels_inflight(self):
        d = self.d
        b = d.log.links[self.bid]
        self.delay.stop()
        append(self.path, "xiayu")
        wait(d, lambda: bool(self.event()))
        ticket = d.log.take(self.peer, d.allowed(), time.time() + 11)["ticket"]
        append(self.path, "xiayu", True)
        wait(d, lambda: not b["event"])
        with self.assertRaises(PageError):
            d.log.finish(self.peer, ticket, {"reply": "过期建议"}, d.allowed(), time.time() + 20)

    def test_no_cross_thread_or_duplicate(self):
        with self.assertRaises(PageError):
            self.d.command(dict(action="pause", thread=self.b, binding=self.bid))
        with self.assertRaises(PageError):
            bind(self.d, "夏予", self.a)
        self.op("pause")
        self.assertFalse(self.d.log.active())
        self.op("resume", last=self.d.histories[self.key]["messages"][-1]["id"])
        self.assertFalse(self.event())

    def test_idle_and_unbound(self):
        d = self.d
        old = d.chats[next(k for k, c in d.chats.items() if c.username == "lin")]
        append(self.path, "lin")
        wait(d, lambda: d.chats[old.key].stamp != old.stamp)
        self.assertFalse(self.runs)
        self.assertFalse(self.event())
        self.assertFalse(self.engine.ready_ids)

    def test_delayed_message_shard(self):
        d = self.d
        shard = self.folder / "message_1.db"
        shard.write_bytes(b"old")
        history = d.source.history

        def delayed(chat, limit, *, watch=False):
            result = history(chat, limit, watch=watch)
            if watch and shard.read_bytes() == b"old":
                result.update(warning="等待正文", lagging={shard: d.source.fingerprint(shard)})
            return result

        with patch.object(d.source, "history", side_effect=delayed):
            append(self.path, "xiayu")
            wait(d, lambda: self.key in d.behind)
            self.assertFalse(self.runs)
            self.assertNotIn(str(shard), json.dumps(d.view(self.key)))
            shard.write_bytes(b"new")
            self.ready()
            self.assertFalse(d.behind)
            self.assertEqual(len(self.runs), 1)

    def test_active_resume_cannot_erase_and_unlink_cancels(self):
        self.delay.stop()
        append(self.path, "xiayu")
        wait(self.d, lambda: bool(self.event()))
        with self.assertRaises(PageError):
            self.op("resume", last=self.d.histories[self.key]["messages"][-1]["id"])
        self.assertTrue(self.event())
        self.op("unlink")
        self.assertFalse(self.d.log.take(self.peer, self.d.allowed(), time.time() + 11))
        self.assertFalse(self.runs)

    def test_busy_waits_for_completion_event(self):
        path = self.folder / "test.jsonl"
        path.write_text('{"type":"event_msg","payload":{"type":"task_started"}}\n')
        original = self.agent.side_effect

        def busy(thread, acquire):
            if agent.active(path):
                raise agent.Busy(path)
            return original(thread, acquire)

        self.agent.side_effect = busy
        append(self.path, "xiayu")
        wait(self.d, lambda: bool(self.d.held))
        self.assertEqual(len(self.runs), 0)
        with path.open("a") as out:
            out.write('{"type":"event_msg","payload":{"type":"task_complete"}}\n')
        self.ready()
        self.assertEqual(len(self.runs), 1)

    def test_missing_cursor_and_ambiguous_direction(self):
        d = self.d
        rows = d.log.cache[self.key]
        with self.assertRaises(PageError):
            d.log.observe(self.key, [dict(rows[-1], id="unknown")], time.time())
        d.log.observe(self.key, rows + [dict(rows[-1], id="next", own=None)], time.time())
        self.assertFalse(self.event())

    def test_failed_job_requires_explicit_retry(self):
        original = self.agent.side_effect
        self.agent.side_effect = PageError("测试")
        append(self.path, "xiayu")
        wait(self.d, lambda: self.event().get("state") == "failed")
        self.agent.side_effect = original
        self.op("retry")
        self.ready()
        self.assertEqual(len(self.runs), 1)

    def test_expired_continue_not_replayed(self):
        self.delay.stop()
        append(self.path, "xiayu")
        wait(self.d, lambda: bool(self.event()))
        now = time.time() + 11
        ticket = self.d.log.take(self.peer, self.d.allowed(), now)["ticket"]
        self.d.log.finish(self.peer, ticket, {"work": "修订邀请卡"}, self.d.allowed(), now)
        with self.d.lock:
            self.op("continue")
            self.d.log.take(self.peer, self.d.allowed(), now)
            self.d.log.expire(now + LEASE + 1)
            self.assertEqual(self.event()["state"], "uncertain")


if __name__ == "__main__":
    unittest.main(verbosity=2)
