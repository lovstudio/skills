"""All network responses here are synthetic. No remote writes."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import jam

PLAN = ROOT / "assets" / "example.json"
LINK = "https://jam.openagents.org/Sample01"
PUBLIC = "https://jam.openagents.org/~garden/balcony"


def seed(kind, content):
    return {"metadata": {"share_seed_kind": kind}, "payload": {"content": content}}


class Checks(unittest.TestCase):
    def setUp(self):
        self.d = jam.read_plan(PLAN)
        self.agent = dict(name=self.d["agent_name"], cloud=True, online=True, copyStatus="ready")
        self.info = dict(thread=dict(title=self.d["title"]), owner=dict(name=self.d["owner_name"]),
                         published=True, canFork=True, publicUrl=PUBLIC, url=LINK, agents=[self.agent])
        item = self.d["topics"][0]
        self.events = [seed("topic", "## " + item["title"] + "\n\n" + item["summary"]),
                       seed("intro", self.d["intro"]), {"payload": {"content": "example"}}]

    def issues(self):
        return jam.inspect(self.info, self.events, self.d, True, True, 1)["issues"]

    def test_exact_match(self):
        self.assertEqual(self.issues(), [])
        self.assertFalse(jam.inspect(self.info, self.events)["answers_tested"])

    def test_link_is_not_published(self):
        self.info["published"] = False
        self.assertIn("not_published", self.issues())
        self.assertFalse(jam.inspect(self.info, self.events)["issues"])

    def test_fork_separate(self):
        self.info["canFork"] = False
        self.assertEqual(self.issues(), ["fork_disabled"])

    def test_guide_and_count(self):
        self.events.insert(0, seed("topic", "## 如何参与 Jam\n\nhello"))
        self.assertIn("topic_count", self.issues())
        self.assertIn("missing_duplicate_or_guide_topic", self.issues())

    def test_changed_same_count(self):
        self.events[0]["payload"]["content"] += "变更"
        self.assertIn("topic_01", self.issues())

    def test_wrong_agent(self):
        self.agent["name"] = "other"
        self.assertIn("agent", self.issues())

    def test_pending_cloud(self):
        self.agent["copyStatus"] = "checking"
        self.assertIn("cloud_not_ready", self.issues())

    def test_local_privacy(self):
        for value in ("https://example.org/own/example", "person@example.org", "~/private",
                      "https://example.org?a=1&token=example"):
            d = json.loads(PLAN.read_text(encoding="utf-8"))
            d["knowledge"] += "\n" + value
            with self.assertRaises(jam.Problem) as error:
                jam.compile_plan(d)
            self.assertNotIn(value, str(error.exception))

    def test_input_boundaries(self):
        d = json.loads(PLAN.read_text(encoding="utf-8"))
        for changes in ({"files": ["other"]}, {"topics": []}, {"topics": d["topics"] * 2},
                        {"topics": d["topics"] * 11}, {"agent_name": "jam-guide"},
                        {"knowledge": "A" * 100001}, {"intro": "A" * 160}):
            with self.assertRaises(jam.Problem):
                jam.compile_plan(dict(d, **changes))

    def test_exclusive_local_output(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "draft.json"
            with patch.object(jam, "build_opener") as op:
                r = jam.prepare(PLAN, p)
                self.assertFalse(r["uploaded"])
                self.assertEqual(p.read_bytes(), jam.serialize(self.d).encode("utf-8"))
                with self.assertRaises(FileExistsError):
                    jam.prepare(PLAN, p)
                op.assert_not_called()

    def test_no_credential_or_foreign_urls(self):
        with patch.object(jam, "fetch") as net:
            for url in (LINK+"?token=demo", LINK+"#notes", LINK.replace("jam.", "untrusted."), PUBLIC+"/more"):
                with self.assertRaises(jam.Problem):
                    jam.guest_id(url)
            net.assert_not_called()

    def test_public_page(self):
        html = '<meta content="https://workspace.openagents.org/jam/og/Sample01" property="og:image">'
        with patch.object(jam, "fetch", side_effect=[html, json.dumps({"data": self.info}),
                          json.dumps({"data": {"messages": self.events, "hasMore": False}})]):
            info, events = jam.snapshot(PUBLIC)
            self.assertFalse(jam.inspect(info, events, self.d)["issues"])

    def test_no_silent_pagination(self):
        with patch.object(jam, "data_at", side_effect=[self.info, {"messages": [], "hasMore": True}]):
            with self.assertRaises(jam.Problem):
                jam.snapshot(LINK)

    def test_review_scope(self):
        with patch.object(jam, "build_opener") as opener:
            with self.assertRaises(jam.Problem):
                jam.create_review(PLAN, "changed")
            opener.assert_not_called()
            submit = opener.return_value.open
            review = "https://jam.openagents.org/setup/example"
            submit.return_value = io.BytesIO(json.dumps({"data": {"setupUrl": review}}).encode())
            digest = jam.prepare(PLAN, None)["draft_sha256"]
            self.assertEqual(jam.create_review(PLAN, digest), review)
            req = submit.call_args[0][0]
            self.assertEqual(req.get_method(), "POST")
            self.assertEqual(req.full_url, "https://workspace-endpoint.openagents.org/v1/jam/setup")
            self.assertEqual(json.loads(req.data)["skills"], [])
            self.assertEqual(json.loads(req.data)["files"], [])
            submit.assert_called_once()

    def test_reject_wrong_setup_origin(self):
        with patch.object(jam, "build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(b'{"data":{"setupUrl":"https://example.org"}}')
            with self.assertRaises(jam.Problem):
                jam.create_review(PLAN, jam.prepare(PLAN, None)["draft_sha256"])


if __name__ == "__main__":
    unittest.main()
