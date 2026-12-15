"""No network, credentials or browser profiles. All media IDs are synthetic."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import video_library as video


def row(i, name=None):
    return dict(media_id=f"item-{i}", vid=f"wxv_{i}", name=name or f"item {i}", cover_url="cover")


def page(*items, total=None):
    return dict(item_count=len(items), total_count=len(items) if total is None else total, item_list=list(items))


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "private"
        self.source = self.root / "sample.mp4"
        self.source.write_bytes(b"synthetic")
        self.sha = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.files = self.root / "editor/files.json"
        self.files.parent.mkdir()
        self.file = dict(label="sample", file=self.source.name, after="line", sha256=self.sha)
        self.files.write_text(json.dumps([self.file]))
        self.args = SimpleNamespace(folder=self.root, label="sample", title="draft video", space=None,
                                    account_name="", check_form=False, upload_sha256=None,
                                    confirm_rights=False, agree_video_rules=False, cover_index=4)
        self.client = Mock(app_id="example")
        self.ui = Mock()
        self.old = row(1)
        self.new = row(2, self.args.title)
        self.client.list_videos.return_value = page(self.old)
        verify = patch.object(video, "verify_transfer")
        self.verify = verify.start()
        self.addCleanup(verify.stop)

    def audit(self):
        return video.run(self.args, self.client, self.state, self.ui, lambda _: None)

    def authorize(self):
        self.args.space, self.args.account_name = 7, "example"
        self.args.upload_sha256 = self.sha
        self.args.confirm_rights = self.args.agree_video_rules = True

    def test_gateway_reads_only_video_page(self):
        client = video.WechatGatewayClient("unused", "app", SimpleNamespace(app_secret="example"))
        with patch.object(client, "_request_json", return_value=page()) as send:
            self.assertEqual(client.list_videos(20), page())
        self.assertEqual(send.call_args.args, ("/material/list",))
        body = json.loads(send.call_args.kwargs["body"])
        self.assertEqual((body["type"], body["offset"], body["count"]), ("video", 20, 20))

    def test_default_no_browser_no_state_no_binding(self):
        self.client.list_videos.return_value = page(self.new)
        result = self.audit()
        self.assertEqual(result["library"], "candidate")
        self.assertNotIn("bindingForReview", result)
        self.assertFalse(result["playbackVerified"])
        self.ui.assert_not_called()
        self.assertFalse(self.state.exists())

    def test_reject_incomplete_and_moving_pages(self):
        for bad_page in (page(total=1), page(self.old, self.old), page(self.old, total=0),
                         page(self.new, total=3)):
            self.client.list_videos.side_effect = [page(self.old, total=2), bad_page]
            with self.assertRaises(video.Blocked):
                self.audit()

    def test_paginated_title_collision_stops_upload(self):
        self.authorize()
        self.client.list_videos.side_effect = [page(self.old, total=2), page(self.new, total=2)]
        with self.assertRaisesRegex(video.Blocked, "already_listed"):
            self.audit()
        self.assertEqual(self.client.list_videos.call_args.args, (1,))
        self.ui.assert_not_called()

    def test_duplicate_titles_block_even_when_spacing_differs(self):
        self.client.list_videos.return_value = page(self.new, row(3, "draft  video"))
        with self.assertRaisesRegex(video.Blocked, "duplicate_title"):
            self.audit()

    def test_reject_unreviewed_or_changed_media(self):
        self.verify.side_effect = ValueError("stale")
        with self.assertRaises(ValueError):
            self.audit()
        self.verify.side_effect = None
        self.source.write_bytes(b"changed")
        with self.assertRaisesRegex(video.Blocked, "file_changed"):
            self.audit()
        self.client.list_videos.assert_not_called()

    def test_reject_unlisted_audio_and_outside_files(self):
        for items in ([], [self.file, self.file], [dict(self.file, file="../outside.mp4")],
                      [dict(self.file, file="sample.mp3")]):
            self.files.write_text(json.dumps(items))
            with self.assertRaises(video.Blocked):
                self.audit()
        self.ui.assert_not_called()

    def test_other_id_and_missing_cover_never_suggest_binding(self):
        self.args.space, self.args.account_name = 7, "example"
        self.ui.return_value = "approved"
        for item in (dict(self.new, vid="apiv_2"), dict(self.new, vid=""), dict(self.new, cover_url="")):
            self.client.list_videos.return_value = page(item)
            self.assertNotIn("bindingForReview", self.audit())

    def test_binding_beats_rename_and_wrong_title(self):
        entry = dict(label="sample", type="video", fileHash=self.sha, mediaHash=video.fingerprint(self.old["vid"]))
        (self.files.parent / "bindings.json").write_text(json.dumps(dict(entries=[entry])))
        self.client.list_videos.return_value = page(self.old, self.new)
        self.authorize()
        with self.assertRaisesRegex(video.Blocked, "binding_not_matched"):
            self.audit()
        self.ui.assert_not_called()

    def test_no_implicit_approval(self):
        for attr, missing in (("upload_sha256", "other"), ("confirm_rights", False),
                              ("agree_video_rules", False), ("space", None), ("account_name", "")):
            self.authorize()
            setattr(self.args, attr, missing)
            with self.assertRaises(video.Blocked):
                self.audit()
        self.ui.assert_not_called()
        self.assertFalse(self.state.exists())

    def test_check_form_omits_file_and_agreement(self):
        self.args.space, self.args.account_name, self.args.check_form = 7, "example", True
        self.ui.return_value = "form_ready"
        self.assertEqual(self.audit()["form"], "ready")
        request = self.ui.call_args.args[0]
        self.assertNotIn("source", request)
        self.assertNotIn("agreementFor", request)
        self.assertFalse(self.state.exists())

    def test_empty_library_no_identity_no_upload(self):
        self.authorize()
        self.client.list_videos.return_value = page()
        with self.assertRaisesRegex(video.Blocked, "library_identity_unavailable"):
            self.audit()
        self.ui.assert_not_called()

    def test_upload_requires_new_identity(self):
        self.authorize()
        self.ui.return_value = "save_requested"
        self.client.list_videos.side_effect = [page(self.old), page(dict(self.new, vid=self.old["vid"]))]
        with self.assertRaisesRegex(video.Blocked, "old_identity"):
            self.audit()

    def test_upload_delayed_readback_and_manual_review(self):
        self.authorize()
        self.ui.side_effect = ["save_requested", "approved"]
        self.client.list_videos.side_effect = [page(self.old), page(self.old), page(self.new, self.old)]
        result = self.audit()
        self.assertEqual([c.args[0]["mode"] for c in self.ui.call_args_list], ["upload", "audit"])
        self.assertEqual(result["bindingForReview"]["mediaHash"], video.fingerprint(self.new["vid"]))
        self.assertFalse(result["bindingMatched"] or result["playbackVerified"] or result["draftChanged"])
        self.assertFalse((self.files.parent / "bindings.json").exists())
        self.assertNotIn(self.new["vid"], json.dumps(result))

    def test_pending_never_becomes_approved(self):
        self.args.space, self.args.account_name = 7, "example"
        self.client.list_videos.return_value = page(self.new)
        for status in ("not_visible", "pending", "unverified"):
            self.ui.return_value = status
            self.assertNotIn("bindingForReview", self.audit())

    def test_timeout_blocks_repeat_even_after_title_change(self):
        self.authorize()
        self.ui.side_effect = video.Blocked("browser_unknown")
        with self.assertRaisesRegex(video.Blocked, "browser_unknown"):
            self.audit()
        self.args.title = "different"
        with self.assertRaisesRegex(video.Blocked, "attempt_exists"):
            self.audit()
        self.assertEqual(self.ui.call_count, 1)
        self.args.upload_sha256 = None
        self.assertEqual(self.audit()["library"], "attempt_unresolved")

    def test_save_without_readback_never_resubmits(self):
        self.authorize()
        self.ui.return_value = "save_requested"
        self.assertEqual(self.audit()["library"], "attempt_unresolved")
        self.assertEqual(self.ui.call_count, 1)
        self.assertEqual(self.client.list_videos.call_count, 5)

    def test_single_writer_reservation_and_account_isolation(self):
        video.reservation(self.state, "first", self.sha, "title", True)
        for digest, name in ((self.sha, "renamed"), ("a"*64, "title")):
            with self.assertRaisesRegex(video.Blocked, "attempt_exists"):
                video.reservation(self.state, "first", digest, name, True)
        self.assertFalse(video.reservation(self.state, "second", self.sha, "title"))
        self.assertTrue(all(p.stat().st_mode & 0o077 == 0 for p in self.state.rglob("*") if p.is_file()))

    def test_browser_diagnostics_are_private(self):
        good = SimpleNamespace(returncode=0, stdout="[ego-browser:skill] end of guide")
        bad = SimpleNamespace(returncode=1, stdout="private content", stderr="private error")
        with patch.object(video.subprocess, "run", side_effect=[good, bad]):
            with self.assertRaisesRegex(video.Blocked, "^browser_unknown$"):
                video.browser(dict(mode="form"))

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_synthetic_form_validates_crop_consent_and_save(self):
        subprocess.run(["node", str(Path(__file__).with_name("video_form.mjs"))], check=True)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_browser_stops_at_unknown_account(self):
        code = """const cfg = {account:"expected",mode:"upload",space:1};
        const taskSpace=async()=>({newPage:async()=>({
          openedBy:"agent",url:async()=>"about:blank",goto:async()=>{},waitForFunction:async()=>{},
          evaluate:async()=>false,close:async()=>{},click:async()=>{throw Error("unexpected")}
        })});\n""" + video.BRIDGE.read_text()
        proc = subprocess.run(["node", "--input-type=module"], input=code, text=True,
                              capture_output=True, check=True)
        self.assertEqual(json.loads(proc.stdout.removeprefix(video.REPORT))["code"], "account_or_login")
