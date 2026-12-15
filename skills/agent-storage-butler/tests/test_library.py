"""All inputs are generated in temporary directories. No user data or trash."""

import base64
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from agent_storage_butler import parse
from library import scan, select, plan, trash, summary, embedded
from viewer import Store, server_for


class LibraryTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        self.work = self.root / "demo"
        self.work.mkdir()
        self.args = ["--root", "Codex=" + str(self.work), "--min-size", "0"]
        self.p = self.work / "春天.mp4"
        self.p.write_bytes(b"abcd")
        self.log = self.root / "archived_sessions"
        self.log.mkdir()

    def rows(self, *flags):
        return scan(parse(["scan", *self.args, *flags]))[0]

    def test_profile_rename_and_precedence(self):
        profile = self.root / "profile.json"
        records = {"lov-agent-media": {"records": {"min_size": "3MB"}}}
        with patch.dict(os.environ, {"SKILL_PROFILE_PATH": str(profile)}, clear=True):
            profile.write_text(json.dumps({"skills": records}))
            self.assertEqual(parse(["scan"]).minimum, 3_000_000)
            records["lov-agent-storage-butler"] = {"records": {"min_size": "0"}}
            profile.write_text(json.dumps({"skills": records}))
            self.assertEqual(parse(["scan"]).minimum, 0)
            os.environ["AGENT_MEDIA_MIN_SIZE"] = "4MB"
            self.assertEqual(parse(["scan"]).minimum, 4_000_000)
            os.environ["AGENT_STORAGE_BUTLER_MIN_SIZE"] = "5MB"
            self.assertEqual(parse(["scan"]).minimum, 5_000_000)
            self.assertEqual(parse(["scan", "--min-size", "6MB"]).minimum, 6_000_000)
            self.assertEqual(json.loads(profile.read_text()), {"skills": records})

    def test_legacy_cli_runs_the_same_scan(self):
        scripts = Path(__file__).resolve().parents[1] / "scripts"
        def run(entry):
            result = subprocess.check_output([
                sys.executable, "-B", str(scripts / entry), "scan", *self.args, "--json",
            ], cwd=self.root)
            return json.loads(result)
        self.assertEqual(run("agent_media.py"), run("agent_storage_butler.py"))

    def test_scope(self):
        (self.work / "secret.txt").write_bytes(b"test")
        (self.work / ".hidden.mov").write_bytes(b"film")
        (self.work / "alias.mp4").symlink_to(self.p)
        self.assertEqual(len(self.rows("--all-files")), 1)
        self.assertFalse(self.rows("--min-size", "1GB"))
        self.assertFalse(self.rows("--agent", "Claude"))
        self.assertTrue(self.rows("--query", "春天"))

    def test_byte_comparison(self):
        (self.work / "copy.mp4").write_bytes(b"abcd")
        (self.work / "same-size.mov").write_bytes(b"wxyz")
        s = summary(self.rows("--duplicates"))
        self.assertEqual((s["duplicate_groups"], s["duplicate_extra_bytes"]), (1, 4))

    def test_hardlinks(self):
        os.link(self.p, self.work / "alias.mov")
        a = self.rows("--duplicates")
        self.assertTrue(all(r["locked"] for r in a))
        s = summary(a)
        self.assertEqual(
            (s["unique_inode_bytes"], s["workspace_bytes"], s["duplicate_groups"]),
            (4, 8, 0),
        )

    def test_git_guard(self):
        (self.work / ".git").mkdir()
        row = self.rows()[0]
        with self.assertRaises(ValueError):
            select([row], [row["id"]])

    def test_sessions(self):
        raw = b"\x89PNG\r\n\x1a\n" + bytes(range(32))
        encoded = base64.b64encode(raw).decode()
        b = (
            json.dumps({"url": "data:image/png;base64," + encoded})
            + "\n"
            + json.dumps({"type": "base64", "data": encoded})
            + "\n"
        ).encode()
        file = self.log / "demo.jsonl"
        file.write_bytes(b)
        flags = ["--history", "Codex=" + str(self.log)]
        rows = self.rows(*flags)
        self.assertEqual(summary(rows)["workspace_bytes"], 4)
        row = next(r for r in rows if r["source"] == "session")
        self.assertEqual(
            (row["stage"], row["copies"], embedded(row)), ("归档会话", 2, raw)
        )
        with self.assertRaises(ValueError):
            select(rows, [row["id"]])
        if shutil.which("zstd"):
            subprocess.run(["zstd", "-q", str(file)], check=True)
            file.rename(file.with_suffix(".backup"))
            self.assertEqual(embedded(self.rows(*flags, "--source", "session")[0]), raw)

    def test_stale(self):
        rows = self.rows()
        self.p.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            select(rows, [rows[0]["id"]])
        self.assertNotEqual(rows[0]["id"], self.rows()[0]["id"])

    def test_review_and_move(self):
        rows = self.rows()
        with self.assertRaises(ValueError):
            trash(rows, "wrong")
        with patch("library.sys.platform", "linux"):
            result = trash(
                rows,
                plan(rows),
                move=lambda path: Path(path).rename(self.root / "recovery"),
            )
        self.assertEqual(result["moved"], [rows[0]["id"]])
        self.assertFalse(self.rows())
        self.assertEqual((self.root / "recovery").read_bytes(), b"abcd")

    def test_ticket(self):
        args = parse(["gui", *self.args])
        store = Store(args, self.root)
        data = {"ids": list(store.rows)}
        with self.assertRaises(ValueError):
            store.change("review", data)
        args.allow_trash = True
        ticket = store.change("review", data)["ticket"]
        self.p.write_bytes(b"new")
        with self.assertRaises(ValueError):
            store.change("trash", {"ticket": ticket})
        with self.assertRaises(ValueError):
            store.change("trash", {"ticket": ticket})
        self.assertEqual(self.p.read_bytes(), b"new")

    def test_http(self):
        with server_for(parse(["gui", *self.args]), self.root) as http:
            t = threading.Thread(target=http.serve_forever, daemon=True)
            t.start()
            try:

                def call(path, headers=None, method="GET"):
                    c = HTTPConnection(*http.server_address, timeout=4)
                    c.request(method, path, headers=headers or {})
                    res = c.getresponse()
                    value = res.status, res.read()
                    c.close()
                    return value

                prefix = http.prefix
                row = next(iter(http.store.rows.values()))
                self.assertEqual(call("/index")[0], 404)
                self.assertEqual(
                    call(prefix + "index", {"Host": "other.example"})[0], 404
                )
                self.assertEqual(call(prefix + "trash", method="POST")[0], 403)
                self.assertEqual(call(prefix + "media/../index")[0], 404)
                self.assertEqual(
                    call(prefix + "media/" + row["id"], {"Range": "bytes=1-2"}),
                    (206, b"bc"),
                )
                self.assertEqual(
                    call(prefix + "media/" + row["id"], {"Range": "bytes=8-9"})[0], 416
                )
                self.p.rename(self.root / "moved.mp4")
                self.assertEqual(json.loads(call(prefix + "index")[1])["items"], [])
            finally:
                http.shutdown()
                t.join()


if __name__ == "__main__":
    unittest.main()
