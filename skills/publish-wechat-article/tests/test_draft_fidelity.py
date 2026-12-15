from __future__ import annotations

from contextlib import redirect_stdout
import io
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import draft_patch
import publish_via_gateway as gateway
import handoff
from preflight_article import analyze_article, _benchmark_reproducibility_errors
from publish_existing_draft import check_submission, PublishError
from publish_via_gateway import GatewayPublishError
from read_draft import capture
from update_existing_draft import update_existing

SOUND = '<mp-common-mpaudio voice_encode_fileid="a"></mp-common-mpaudio>'
MOVIE = '<iframe class="video_iframe" data-mpvid="b"></iframe>'
CHANNEL = ('<mp-common-videosnap data-id="1" data-username="u" data-nonceid="n" '
           'data-pluginname="pn" data-type="t" data-url="old"></mp-common-videosnap>')
BODY = ('<p>开头</p>' + CHANNEL + '<p>录音</p>' + SOUND + MOVIE
        + '<img src="a.jpg"/><table><tr><td>12</td></tr></table><p>甲</p><p>乙</p><p>署名</p>')


def snapshot(content):
    return {"media_id": "m", "index": 0, "article_sha256": hashlib.sha256(content.encode()).hexdigest(),
            "article_fields": {"title": "题", "content": content, "thumb_media_id": "t", "digest": "摘要"},
            "content": content}


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.before = snapshot(BODY)
        self.edits = {"article_sha256": self.before["article_sha256"],
                      "changes": [{"old": ["甲", "乙"], "new": ["新结尾"]}]}
        self.changed = BODY.replace("<p>甲</p><p>乙</p>", "<p>新结尾</p>").replace('data-url="old"', 'data-url="new"')
        self.after = snapshot(self.changed)
        self.client = Mock()
        self.client.get_draft.return_value = self.after

    def test_ranges_and_rotating_cdn_signature(self):
        self.assertTrue(draft_patch.check(self.before, self.edits)["verificationPending"])
        verdict = draft_patch.check(self.before, self.edits, self.after)
        self.assertEqual(verdict["state"], "draft_saved")
        self.assertEqual(verdict["players"], 3)
        self.assertEqual(verdict["tables"], 1)
        self.assertNotIn("新结尾", json.dumps(verdict, ensure_ascii=False))

    def test_missing_wrong_reordered_and_moved_media(self):
        for html in (self.changed.replace(SOUND, ""), self.changed.replace(SOUND+MOVIE, MOVIE+SOUND),
                     self.changed.replace('fileid="a"', 'fileid="c"'),
                     self.changed.replace('data-mpvid="b"', 'data-mpvid="c"'),
                     self.changed.replace('nonceid="n"', 'nonceid="p"'),
                     self.changed.replace('<p>录音</p>'+SOUND, SOUND+'<p>录音</p>'),
                     self.changed.replace('fileid="a"', 'fileid=""')):
            with self.assertRaises(ValueError):
                draft_patch.check(self.before, self.edits, snapshot(html))

    def test_untouched_fields_layout_and_article_identity(self):
        for field, value in (("media_id", "another"), ("index", 1), ("copyright_type", 1)):
            with self.assertRaises(ValueError):
                draft_patch.check(self.before, self.edits, {**self.after, field: value})
        for field in ("thumb_media_id", "digest", "title"):
            bad = copy.deepcopy(self.after)
            bad["article_fields"][field] = "oops"
            with self.assertRaises(ValueError):
                draft_patch.check(self.before, self.edits, bad)
        for change in ("署名", "12", "a.jpg", "新结尾"):
            with self.assertRaises(ValueError):
                draft_patch.check(self.before, self.edits, snapshot(self.changed.replace(change, "错")))

    def test_reject_stale_and_ambiguous_ranges(self):
        with self.assertRaises(ValueError):
            draft_patch.check(self.after, self.edits)
        for old in (["录音"], ["不存在"], ["乙", "甲"]):
            with self.assertRaises(ValueError):
                draft_patch.check(self.before, {**self.edits, "changes": [{"old": old, "new": ["改"]}]})
        duplicate = snapshot(BODY + "<p>甲</p><p>乙</p>")
        with self.assertRaises(ValueError):
            draft_patch.check(duplicate, {**self.edits, "article_sha256": duplicate["article_sha256"]})

    def test_reject_bulk_before_upload(self):
        for html in (BODY, SOUND, MOVIE, CHANNEL, "<mpvoice></mpvoice>"):
            with self.assertRaises(GatewayPublishError):
                update_existing(self.client, "m", 0, snapshot(html), "<p>new</p>", [Mock()], {}, "", {}, Path("no"))
        self.client.upload_body_image.assert_not_called()
        self.client.update_draft.assert_not_called()

    def test_capture_exclusive_private_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "private.json"
            self.assertEqual(capture(self.client, "m", 0, path)["state"], "draft_read")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                capture(self.client, "m", 0, path)
            with self.assertRaises(ValueError):
                capture(self.client, "other", 0, path)

    def test_submission_requires_approved_package_and_live_match(self):
        with self.assertRaises(PublishError):
            check_submission(self.client, "m", None, None)
        with tempfile.TemporaryDirectory() as temp, patch("draft_patch.build_plan") as plan:
            approved = Path(temp) / "approved.json"
            approved.write_text(json.dumps(self.after))
            plan.return_value = {"title": "题", "players": [
                dict(type=k, mediaHash=h, paragraph=p) for k,h,p in draft_patch.players(draft_patch.tree(self.after))]}
            check_submission(self.client, "m", approved, Path(temp))
            for html in (self.changed.replace("署名", "x"), self.changed.replace(MOVIE, "")):
                self.client.get_draft.return_value = snapshot(html)
                with self.assertRaises(PublishError):
                    check_submission(self.client, "m", approved, Path(temp))

    def test_plain_draft_submit_readback(self):
        self.client.get_draft.return_value = snapshot("<p>text</p>")
        check_submission(self.client, "m", None, None)
        with self.assertRaises(PublishError):
            check_submission(self.client, "other", None, None)


class HandoffTests(unittest.TestCase):
    def test_ranked_answers_do_not_require_scored_benchmark_sections(self):
        self.assertFalse(_benchmark_reproducibility_errors("三条候选路线中，第一名得分高。", "一次出行"))
        for claim in ("模型排名，得分均为 3", "候选答案对应的模型排名及权重", "得分排行榜", "综合排名", "## 评价指标"):
            self.assertTrue(_benchmark_reproducibility_errors(claim, "测试", "case-study"))
        self.assertTrue(_benchmark_reproducibility_errors("结果", "单次", "benchmark"))

    def test_case_receipt_bound_to_source_title_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "article.md"
            cover = Path(tmp) / "cover.jpg"
            cover.write_bytes(b"art")
            text = "# 任务\n\n候选答案第一名得分最高"
            file.write_text(text)
            sha = hashlib.sha256(json.dumps([text, "任务", "摘要"], ensure_ascii=False).encode()).hexdigest()
            manifest = dict(title="任务", excerpt="摘要", editorial_review=dict(
                input_sha256=sha, mode="case-study", question_count=1, verbatim_count=0))
            file.with_name("article-manifest.json").write_text(json.dumps(manifest))
            report = analyze_article(file, cover, digest="摘要")
            self.assertTrue(report["ok"], report["errors"])
            self.assertEqual(report["editorialMode"], "case-study")
            for options in (dict(title="改题"), dict(digest="改摘要")):
                self.assertFalse(analyze_article(file, cover, **options)["ok"])
            file.write_text(text + "改")
            self.assertFalse(analyze_article(file, cover)["ok"])

    def test_reject_unconverted_and_stale_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            article = root / "article.md"
            artifact = root / "article.lovpen.wechat.html"
            for value in ('<audio/>', '<video>', '::media[s]', '<details>'):
                with self.assertRaises(ValueError):
                    handoff.media_evidence(article, value, None, None)
                artifact.write_text(value)
                with self.assertRaises(ValueError):
                    handoff.media_evidence(article, "", artifact, None)
            artifact.write_text("<p>done</p>")
            with self.assertRaises(ValueError):
                handoff.media_evidence(article, "", artifact, root)
            with self.assertRaises(ValueError):
                handoff.media_evidence(article, "", root / "preview.html", root)

class DraftCreationTests(unittest.TestCase):
    def simulate(self, interrupt=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        src = root / "article.md"
        src.write_text("# Title\n\ntext\n")
        receipt = root / "create.json"
        cover = root / "cover.jpg"
        cover.write_bytes(b"fixture")
        args = [str(src), "--app-id", "test", "--title", "Title", "--digest", "摘要",
                "--wechat-secret-locator", "none", "--gateway-key-locator", "none",
                "--allow-unverified-cover", "--allow-compact-markdown", "--allow-unverified-body-hero",
                "--cover", str(cover), "--receipt", str(receipt)]
        client = Mock()
        client.add_draft.return_value = "m"
        client.get_draft.return_value = dict(media_id="m", title="Title", image_count=0,
                                             digest="摘要", thumb_media_id="cover", content_length=100)
        if interrupt:
            client.add_draft.side_effect = GatewayPublishError("draft_add", "timeout")
        with patch.object(gateway, "WechatGatewayClient", return_value=client), \
                patch.object(gateway, "resolve_env_manager_path"), \
                patch.object(gateway, "resolve_managed_secrets"), \
                patch.object(handoff, "media_evidence", return_value={"nativePlayersPending": True}), \
                redirect_stdout(io.StringIO()):
            if interrupt:
                with self.assertRaises(GatewayPublishError):
                    gateway.main(args)
            else:
                gateway.main(args)
            with self.assertRaisesRegex(GatewayPublishError, "禁止重复创建"):
                gateway.main(args)
        client.add_draft.assert_called_once()
        return json.loads(receipt.read_text())

    def test_pending_player_blocks_completion(self):
        status = self.simulate()
        self.assertTrue(status["verificationPending"])
        self.assertEqual(status["mediaId"], "m")
        self.assertTrue(status["technicalDetail"]["nativePlayersPending"])

    def test_unknown_add_result_never_retried(self):
        status = self.simulate(interrupt=True)
        self.assertTrue(status["verificationPending"])
        self.assertEqual(status["state"], "draft_creating")
