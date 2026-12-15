import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import update_existing_draft
from publish_via_gateway import (GatewayPublishError, ManagedSecrets, WechatGatewayClient,
                                  draft_readback_errors, lovpen_fidelity_metrics,
                                  lovpen_fidelity_fingerprint)
from update_existing_draft import blank_thumb_blocker, update_existing, verify_update

WECHAT_40007 = "更新公众号草稿失败。\n错误码：40007\n接口详情：invalid media_id hint: [x] rid: y"


class UpdateExistingDraftTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        isolated = patch("publication_artifacts._shared_profile", return_value=None)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.html = '<section class="lovpen-renderer" style="color:#222"><p>中文正文</p></section>'
        self.before = {"media_id": "existing-id", "index": 0, "article_sha256": "a" * 64,
                       "article_fields": {"title": "标题", "thumb_media_id": "cover", "digest": "摘要", "need_open_comment": 1, "content": "old"}}
        self.after = {**self.before, "content": self.html,
                      "article_fields": {**self.before["article_fields"], "content": self.html}}

    def test_client_update_posts_object_and_same_media_id(self):
        client = WechatGatewayClient("https://example.test", "app", ManagedSecrets("secret", "key"))
        client._request_json = Mock(return_value={"media_id": "existing-id"})
        client.update_draft("existing-id", 0, {"content": "中文"}, "a" * 64)
        call = client._request_json.call_args
        self.assertEqual(call.args[0], "/draft/update")
        body = json.loads(call.kwargs["body"])
        self.assertEqual(body["articles"], {"content": "中文"})
        self.assertEqual(body["media_id"], "existing-id")
        self.assertNotIn(b"\\u", call.kwargs["body"])

    def test_verified_update_never_creates_new_draft(self):
        client = Mock()
        client.update_draft.return_value = {"media_id": "existing-id"}
        client.get_draft.return_value = self.after
        with tempfile.TemporaryDirectory() as temp:
            receipt = update_existing(client, "existing-id", 0, self.before, self.html, [],
                                      lovpen_fidelity_metrics(self.html), lovpen_fidelity_fingerprint(self.html),
                                      {}, Path(temp) / "receipt.json")
        self.assertEqual(receipt["state"], "draft_saved")
        self.assertTrue(any("原创" in warning for warning in receipt["warnings"]))
        client.add_draft.assert_not_called()

    def test_uncertain_write_retains_id_without_retry(self):
        client = Mock()
        client.update_draft.side_effect = GatewayPublishError("draft_update", "timeout")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "receipt.json"
            with self.assertRaises(GatewayPublishError):
                update_existing(client, "existing-id", 0, self.before, self.html, [],
                                lovpen_fidelity_metrics(self.html), lovpen_fidelity_fingerprint(self.html), {}, path)
            receipt = json.loads(path.read_text())
        self.assertEqual(receipt["state"], "draft_editing")
        self.assertEqual(receipt["mediaId"], "existing-id")
        self.assertTrue(receipt["verificationPending"])
        self.assertEqual(client.update_draft.call_count, 1)
        client.add_draft.assert_not_called()

    def test_preserved_metadata_and_image_changes_fail_readback(self):
        changed = {**self.after, "article_fields": {**self.after["article_fields"], "need_open_comment": 0}}
        with self.assertRaises(GatewayPublishError):
            verify_update(self.before, changed, {"content": self.html})
        html = self.html.replace('</section>', '<img src="https://mmbiz.qpic.cn/one"></section>')
        remote = {**self.after, "content": html.replace('/one', '/two')}
        with self.assertRaises(GatewayPublishError):
            verify_update(self.before, remote, {"content": html})

    def update_with(self, client, path, metadata=None):
        return update_existing(client, "existing-id", 0, self.before, self.html, [],
                               lovpen_fidelity_metrics(self.html), lovpen_fidelity_fingerprint(self.html),
                               metadata or {}, path)

    def rejected(self, latest, metadata=None):
        client = Mock()
        client.update_draft.side_effect = GatewayPublishError("draft_update", WECHAT_40007, status=400)
        client.get_draft.return_value = latest
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "receipt.json"
            with self.assertRaises(GatewayPublishError) as caught:
                self.update_with(client, path, metadata)
            receipt = json.loads(path.read_text())
        self.assertEqual(client.update_draft.call_count, 1)
        client.add_draft.assert_not_called()
        return str(caught.exception), receipt

    def test_40007_from_blank_thumb_explains_cause_and_recovery(self):
        blank = {**self.before, "article_fields": {**self.before["article_fields"], "thumb_media_id": ""}}
        message, receipt = self.rejected(blank)
        self.assertIn("draft/get 仍然正常", message)
        self.assertIn("thumb_media_id 为空", message)
        self.assertIn("--metadata-json", message)
        self.assertIn("rid: y", message)
        self.assertEqual(receipt["diagnosis"]["cause"], "blank_thumb_media_id")
        self.assertEqual(receipt["state"], "draft_read")
        self.assertFalse(receipt["verificationPending"])
        self.assertTrue(receipt["diagnosis"]["draftUnchanged"])

    def test_40007_with_valid_looking_thumb_is_not_blamed_on_web_edits(self):
        message, receipt = self.rejected(self.before)
        self.assertIn("原因未明", message)
        self.assertNotIn("网页编辑器或公众号助手里保存过", message)
        self.assertEqual(receipt["diagnosis"]["cause"], "unknown")

    def test_40007_with_explicit_thumb_points_at_the_material_first(self):
        message, receipt = self.rejected(self.before, {"thumb_media_id": "new-cover"})
        self.assertIn("永久图片素材", message)
        self.assertEqual(receipt["diagnosis"]["cause"], "invalid_thumb_media_id")

    def test_40007_without_readback_stays_uncertain(self):
        client = Mock()
        client.update_draft.side_effect = GatewayPublishError("draft_update", WECHAT_40007, status=400)
        client.get_draft.side_effect = GatewayPublishError("draft_get", "timeout")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "receipt.json"
            with self.assertRaises(GatewayPublishError) as caught:
                self.update_with(client, path)
            receipt = json.loads(path.read_text())
        self.assertNotIn("网页编辑器", str(caught.exception))
        self.assertEqual(receipt["state"], "draft_editing")
        self.assertTrue(receipt["verificationPending"])

    def test_blank_thumb_draft_is_stopped_before_uploads_or_writes(self):
        blank = {**self.before, "article_fields": {**self.before["article_fields"], "thumb_media_id": ""}}
        self.assertIn("并非封面丢失", blank_thumb_blocker(blank, {}))
        self.assertIsNone(blank_thumb_blocker(self.before, {}))
        self.assertIsNone(blank_thumb_blocker(blank, {"thumb_media_id": "explicit"}))
        self.assertIsNone(blank_thumb_blocker({"article_sha256": "a" * 64}, {}))
        newspic = {"article_fields": {"article_type": "newspic", "thumb_media_id": ""}}
        self.assertIsNone(blank_thumb_blocker(newspic, {}))

        client = Mock()
        client.get_draft.return_value = blank
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(update_existing_draft, "resolve_env_manager_path"), \
                patch.object(update_existing_draft, "resolve_managed_secrets"), \
                patch.object(update_existing_draft, "WechatGatewayClient", return_value=client), \
                patch.object(update_existing_draft, "analyze_article") as preflight:
            args = ["article.md", "--media-id", "existing-id", "--app-id", "wx0000000000000000",
                    "--wechat-secret-locator", "w", "--gateway-key-locator", "g"]
            for key in ("lovpen-wechat-html", "cover", "cover-composition-receipt", "brand-profile", "receipt"):
                args += ["--" + key, str(Path(temp) / key)]
            with self.assertRaisesRegex(GatewayPublishError, "40007"):
                update_existing_draft.main(args + ["--apply"])
        preflight.assert_not_called()
        client.upload_body_image.assert_not_called()
        client.update_draft.assert_not_called()

    def test_blank_thumb_readback_is_not_reported_as_cover_loss(self):
        blank = {**self.after, "article_fields": {**self.after["article_fields"], "thumb_media_id": ""}}
        with self.assertRaisesRegex(GatewayPublishError, "不等于封面丢失"):
            verify_update(self.before, blank, {"content": self.html})
        readback = {"media_id": "m", "title": "标题", "image_count": 2, "thumb_media_id": ""}
        errors = draft_readback_errors(readback, media_id="m", title="标题", image_count=2)
        self.assertEqual(len(errors), 1)
        self.assertIn("不能据此判为封面丢失", errors[0])
        self.assertEqual(draft_readback_errors({**readback, "thumb_media_id": "cover"},
                                               media_id="m", title="标题", image_count=2), [])

    def read_only_run(self, opening_hero_enabled):
        """Run main() without --apply on a hero-less article against real local inputs."""
        client = Mock()
        client.get_draft.return_value = {**self.before, "title": "标题"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            article = root / "article.md"
            article.write_text("# 标题\n\n导语。\n", encoding="utf-8")
            lovpen = root / "article.lovpen.wechat.html"
            lovpen.write_text(self.html, encoding="utf-8")
            cover = root / "share-cover-wide-logo.jpg"
            cover.write_bytes(b"cover")
            logo = root / "logo.png"
            logo.write_bytes(b"logo")
            cover_receipt = root / "cover-composition.json"
            cover_receipt.write_text(json.dumps({
                "schema": "lov-wechat-cover-composition/v1", "logo": str(logo),
                "logoSha256": hashlib.sha256(b"logo").hexdigest(), "publisherLogoPresent": True,
                "shareCoverUpload": str(cover), "artifacts": {"wide": {"jpg": str(cover)}},
            }), encoding="utf-8")
            profile = root / "brand.json"
            profile.write_text(json.dumps({"blocks": {"opening_hero": {"enabled": opening_hero_enabled}}}),
                               encoding="utf-8")
            args = [str(article), "--media-id", "existing-id", "--app-id", "wx0000000000000000",
                    "--wechat-secret-locator", "w", "--gateway-key-locator", "g",
                    "--lovpen-wechat-html", str(lovpen), "--cover", str(cover),
                    "--cover-composition-receipt", str(cover_receipt), "--brand-profile", str(profile),
                    "--receipt", str(root / "receipt.json"), "--expected-title", "标题"]
            output = io.StringIO()
            with patch.object(update_existing_draft, "resolve_env_manager_path"), \
                    patch.object(update_existing_draft, "resolve_managed_secrets"), \
                    patch.object(update_existing_draft, "WechatGatewayClient", return_value=client), \
                    redirect_stdout(output):
                code = update_existing_draft.main(args)
            self.assertFalse((root / "receipt.json").exists())
        client.upload_body_image.assert_not_called()
        client.update_draft.assert_not_called()
        client.add_draft.assert_not_called()
        return code, json.loads(output.getvalue())

    def test_read_only_mode_accepts_hero_less_article_when_profile_disables_hero(self):
        code, result = self.read_only_run(False)
        self.assertEqual(code, 0)
        self.assertEqual(result["state"], "prepared")
        self.assertFalse(result["bodyHeroVerified"])
        self.assertFalse(result["bodyHero"]["required"])
        self.assertEqual(result["bodyHero"]["decidedBy"], "brand-profile")

    def test_read_only_mode_still_requires_hero_when_profile_enables_it(self):
        with self.assertRaisesRegex(GatewayPublishError, "正文第一块"):
            self.read_only_run(True)

    def test_update_receipt_records_body_hero_decision(self):
        client = Mock()
        client.update_draft.return_value = {"media_id": "existing-id"}
        client.get_draft.return_value = self.after
        decision = {"bodyHeroVerified": False,
                    "bodyHero": {"required": False, "decidedBy": "brand-profile"}}
        with tempfile.TemporaryDirectory() as temp:
            receipt = update_existing(client, "existing-id", 0, self.before, self.html, [],
                                      lovpen_fidelity_metrics(self.html), lovpen_fidelity_fingerprint(self.html),
                                      {}, Path(temp) / "receipt.json", preflight_evidence=decision)
        self.assertEqual(receipt["state"], "draft_saved")
        self.assertEqual(receipt["bodyHero"], decision["bodyHero"])

    def test_wechat_lazy_load_and_cdn_size_rewrite_preserves_identity(self):
        html = self.html.replace('</section>', '<img src="https://mmbiz.qpic.cn/mmbiz_png/asset-a/0?from=appmsg"></section>')
        rewritten = html.replace('src=', 'data-src=').replace('/0?', '/640?')
        remote = {**self.after, "content": rewritten}
        self.assertTrue(verify_update(self.before, remote, {"content": html})["imageUrlsVerified"])
        for changed in (rewritten.replace('asset-a', 'asset-b'), rewritten.replace('qpic.cn', 'example.com')):
            with self.assertRaises(GatewayPublishError):
                verify_update(self.before, {**remote, "content": changed}, {"content": html})


if __name__ == "__main__":
    unittest.main()
