from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
SCRIPT = SCRIPTS / "enrich_via_wechat_web_api.py"
SPEC = importlib.util.spec_from_file_location("enrich_via_wechat_web_api", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

APPMSG_ID = "100000001"
# Page-data shape observed in the editor: JSON-escaped slashes and &.
PAGE_DATA = (
    '"copyright_type":{copyright},"can_reward":0,"reward_wording":"","need_open_comment":1,'
    '"cdn_url":"https:\\/\\/mmbiz.qlogo.cn\\/mmbiz_jpg\\/cover-a\\/0?wx_fmt=jpeg\\u0026from=appmsg",'
    '"cdn_235_1_url":"https:\\/\\/mmbiz.qlogo.cn\\/mmbiz_jpg\\/cover-a\\/0?wx_fmt=jpeg",'
    '"cdn_1_1_url":"https:\\/\\/mmbiz.qlogo.cn\\/mmbiz_jpg\\/cover-sq\\/0?wx_fmt=jpeg",'
    '"cdn_url_back":"http:\\/\\/mmbiz.qpic.cn\\/sz_mmbiz_jpg\\/cover-b\\/0?wx_fmt=jpeg"'
)
UNDECLARED_ROW = "原创 声明原创成功后将获得平台著作权保护，并有可能得到推荐 未声明"
DECLARED_ROW = "原创 文字原创 · 作者: 示例号"


def raw_state(*, copyright: int, rows: list[tuple[bool, str]], body: str = "大家好，我是示例号。",
              category: str | None = None) -> dict:
    page_data = PAGE_DATA.replace("{copyright}", str(copyright))
    if category is not None:
        page_data += f',"original_article_type":"{category}"'
    windows = {key: None for key in MODULE.PAGE_DATA_KEYS}
    for key in MODULE.PAGE_DATA_KEYS:
        marker = f'"{key}":'
        if marker in page_data:
            windows[key] = page_data[page_data.index(marker):]
    return {
        "loggedIn": True,
        "ready": True,
        "location": {"t": "media/appmsg_edit", "appmsgid": APPMSG_ID},
        "editor": "prosemirror",
        "title": "示例号的公开课",
        "author": "示例号",
        "digest": "雨落在屋檐和树叶上，声音有什么不同？",
        "bodyText": body,
        "bodyImages": [
            "https://mmbiz.qpic.cn/mmbiz_jpg/body-1/640?wx_fmt=jpeg&from=appmsg",
            "https://mmbiz.qpic.cn/mmbiz_jpg/body-2/640?wx_fmt=jpeg",
        ],
        "originalRows": [{"visible": visible, "text": text} for visible, text in rows],
        "pageData": windows,
    }


BEFORE_RAW = raw_state(copyright=0, rows=[(True, UNDECLARED_ROW)])
# Declaring adds an empty original_article_type to the page data.
AFTER_RAW = raw_state(copyright=1, rows=[(True, DECLARED_ROW), (True, DECLARED_ROW), (False, UNDECLARED_ROW)],
                      category="")


class EditorStateTests(unittest.TestCase):
    def test_redact_removes_session_token_from_browser_errors(self) -> None:
        line = 'last URL was "https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&token=123456789&lang=zh_CN"'
        redacted = MODULE._redact_url(line)

        self.assertNotIn("123456789", redacted)
        self.assertIn("token=[REDACTED]&lang=zh_CN", redacted)

    def test_cover_comes_from_page_data_not_legacy_form_inputs(self) -> None:
        state = MODULE.editor_state(BEFORE_RAW, APPMSG_ID)

        self.assertTrue(state["cover"]["present"])
        self.assertEqual(state["cover"]["cdn_url"], "https://mmbiz.qlogo.cn/mmbiz_jpg/cover-a/0")
        self.assertEqual(state["cover"]["cdn_url_back"], "https://mmbiz.qpic.cn/sz_mmbiz_jpg/cover-b/0")
        self.assertEqual(state["body"]["images"][0], "https://mmbiz.qpic.cn/mmbiz_jpg/body-1/0")
        self.assertEqual(state["original"]["copyrightType"], 0)
        self.assertEqual(state["original"]["status"], "undeclared")
        self.assertIsNone(state["original"]["category"])

    def test_declaration_is_read_from_visible_rows_only(self) -> None:
        declared = MODULE.editor_state(AFTER_RAW, APPMSG_ID)["original"]
        self.assertEqual((declared["status"], declared["type"], declared["author"]), ("declared", "文字原创", "示例号"))

        hidden_declared = raw_state(copyright=1, rows=[(True, UNDECLARED_ROW), (False, DECLARED_ROW)])
        self.assertEqual(MODULE.editor_state(hidden_declared, APPMSG_ID)["original"]["status"], "undeclared")

    def test_login_page_and_wrong_target_fail_closed(self) -> None:
        with self.assertRaisesRegex(MODULE.EnrichmentError, "handOff"):
            MODULE.editor_state({"loggedIn": False}, APPMSG_ID)
        with self.assertRaisesRegex(MODULE.EnrichmentError, "未就绪"):
            MODULE.editor_state({"loggedIn": True, "ready": False, "path": "/"}, APPMSG_ID)
        other = {**BEFORE_RAW, "location": {"t": "media/appmsg_edit", "appmsgid": "100000002"}}
        with self.assertRaisesRegex(MODULE.EnrichmentError, "不是目标草稿"):
            MODULE.editor_state(other, APPMSG_ID)
        no_copyright = copy.deepcopy(BEFORE_RAW)
        no_copyright["pageData"]["copyright_type"] = None
        with self.assertRaisesRegex(MODULE.EnrichmentError, "copyright_type"):
            MODULE.editor_state(no_copyright, APPMSG_ID)


class VerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.before = MODULE.editor_state(BEFORE_RAW, APPMSG_ID)
        self.after = MODULE.editor_state(AFTER_RAW, APPMSG_ID)

    def test_original_declaration_reaches_draft_ready_without_category(self) -> None:
        errors, warnings = MODULE.verify_states(self.before, self.after, expect_original=True)
        receipt = MODULE.build_receipt(
            self.before, self.after, errors=errors, warnings=warnings, expect_original=True,
            rights_confirmed=True, author=None, category=None,
            before_path=Path("/tmp/before.json"), after_path=Path("/tmp/after.json"),
        )

        self.assertEqual(errors, [])
        self.assertEqual(receipt["state"], "draft_ready")
        self.assertTrue(receipt["editorFields"]["originalVerified"])
        self.assertEqual(receipt["editorFields"]["originalType"], "文字原创")
        self.assertTrue(receipt["cover"]["unchanged"])
        self.assertEqual(receipt["technicalDetail"]["transport"], "wechat-web-editor-ui")
        self.assertIn("original.copyrightType", receipt["changedPaths"])

    def test_page_data_alone_is_not_a_verified_declaration(self) -> None:
        still_hidden = MODULE.editor_state(raw_state(copyright=1, rows=[(True, UNDECLARED_ROW)]), APPMSG_ID)
        errors, _ = MODULE.verify_states(self.before, still_hidden, expect_original=True)

        self.assertTrue(any("隐藏模板不计入" in error for error in errors))

    def test_unplanned_body_or_cover_change_fails(self) -> None:
        body_changed = MODULE.editor_state(
            raw_state(copyright=1, rows=[(True, DECLARED_ROW)], body="被改动的正文"), APPMSG_ID
        )
        errors, _ = MODULE.verify_states(self.before, body_changed, expect_original=True)
        self.assertTrue(any("body.textSha256" in error for error in errors))

        cover_changed = copy.deepcopy(self.after)
        cover_changed["cover"]["cdn_url"] = "https://mmbiz.qlogo.cn/mmbiz_jpg/other/0"
        errors, _ = MODULE.verify_states(self.before, cover_changed, expect_original=True)
        self.assertTrue(any("cover.cdn_url" in error for error in errors))

    def test_category_is_optional_and_only_warns_when_editor_has_none(self) -> None:
        self.assertIsNone(self.after["original"]["category"])
        errors, warnings = MODULE.verify_states(
            self.before, self.after, expect_original=True, category="艺术文化"
        )

        self.assertEqual(errors, [])
        self.assertTrue(any("文章类别" in warning for warning in warnings))

        other = MODULE.editor_state(
            raw_state(copyright=1, rows=[(True, DECLARED_ROW)], category="科技"), APPMSG_ID
        )
        errors, _ = MODULE.verify_states(self.before, other, expect_original=True, category="艺术文化")
        self.assertTrue(any("预期「艺术文化」" in error for error in errors))

    def test_body_edit_needs_planned_and_persisted_change(self) -> None:
        replaced = copy.deepcopy(self.before)
        replaced["body"]["images"][1] = "https://mmbiz.qpic.cn/mmbiz_jpg/new-photo/0"
        errors, _ = MODULE.verify_states(
            self.before, replaced, expect_original=False, allow=["body.images.1"],
            expect=[("body.images.1", "https://mmbiz.qpic.cn/mmbiz_jpg/new-photo/0")],
        )
        self.assertEqual(errors, [])

        errors, _ = MODULE.verify_states(self.before, self.before, expect_original=False, allow=["body.images.1"])
        self.assertTrue(any("没有观察到任何持久化变化" in error for error in errors))


class CommandTests(unittest.TestCase):
    def test_verify_requires_rights_confirmation_before_opening_the_browser(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            before = Path(temporary) / "before.json"
            before.write_text(json.dumps(MODULE.editor_state(BEFORE_RAW, APPMSG_ID)), encoding="utf-8")
            args = ["verify", "--task-space", "22", "--appmsg-id", APPMSG_ID, "--before", str(before),
                    "--receipt", str(Path(temporary) / "receipt.json"), "--expect-original"]
            with mock.patch.object(MODULE, "run_ego_round") as run:
                with self.assertRaisesRegex(MODULE.EnrichmentError, "--confirm-original-rights"):
                    MODULE.main(args)
                with self.assertRaisesRegex(MODULE.EnrichmentError, "不属于这篇草稿"):
                    MODULE.main(["verify", "--task-space", "22", "--appmsg-id", "100000002", "--before", str(before),
                                 "--receipt", str(Path(temporary) / "receipt.json")])
            run.assert_not_called()

    def test_verify_writes_receipt_and_after_snapshot_without_session_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            before = root / "before.json"
            before.write_text(json.dumps(MODULE.editor_state(BEFORE_RAW, APPMSG_ID)), encoding="utf-8")
            receipt = root / "receipt.json"
            with mock.patch.object(MODULE, "run_ego_round", return_value=AFTER_RAW), \
                    contextlib.redirect_stdout(io.StringIO()):
                MODULE.main(["verify", "--task-space", "22", "--appmsg-id", APPMSG_ID, "--before", str(before),
                             "--receipt", str(receipt), "--expect-original", "--confirm-original-rights"])
            payload = json.loads(receipt.read_text(encoding="utf-8"))
            after_written = (root / "receipt.after.json").is_file()

        self.assertEqual(payload["state"], "draft_ready")
        self.assertTrue(payload["editorFields"]["rightsConfirmed"])
        self.assertTrue(after_written)
        self.assertNotIn("token", json.dumps(payload))

    def test_round_runs_in_a_throwaway_page_and_keeps_the_token_inside(self) -> None:
        script = MODULE.build_round("22", APPMSG_ID)

        self.assertIn('"taskSpace": 22', script)
        self.assertIn("task.newPage()", script)
        self.assertIn("await page.close()", script)
        self.assertIn("media/appmsg_edit", script)
        self.assertNotIn("console.log(token", script)
        with self.assertRaises(MODULE.EnrichmentError):
            MODULE.build_round("22", "100000001&token=x")

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for JavaScript syntax validation")
    def test_round_is_valid_module_javascript(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "round.mjs"
            path.write_text(MODULE.build_round("lov-wechat-editor", APPMSG_ID), encoding="utf-8")
            subprocess.run(["node", "--check", str(path)], check=True, capture_output=True, text=True)

    def test_ego_output_is_parsed_from_marker_and_failures_are_redacted(self) -> None:
        ok = subprocess.CompletedProcess(
            ["ego-browser"], 0,
            stdout="[ego-browser:notice] update\n" + MODULE.STATE_MARKER + json.dumps({"loggedIn": False}) + "\n",
            stderr="",
        )
        failed = subprocess.CompletedProcess(
            ["ego-browser"], 1, stdout="", stderr='Error: timed out; last URL was "...&token=123456789&lang=zh_CN"'
        )
        with mock.patch.object(MODULE.shutil, "which", return_value="/usr/local/bin/ego-browser"):
            with mock.patch.object(MODULE.subprocess, "run", return_value=ok), \
                    contextlib.redirect_stderr(io.StringIO()) as notices:
                self.assertEqual(MODULE.run_ego_round("script"), {"loggedIn": False})
            self.assertIn("[ego-browser:notice]", notices.getvalue())
            with mock.patch.object(MODULE.subprocess, "run", return_value=failed):
                with self.assertRaises(MODULE.EnrichmentError) as caught:
                    MODULE.run_ego_round("script")
        self.assertNotIn("123456789", str(caught.exception))

    @unittest.skipUnless(os.name == "posix", "the fake ego-browser is a shell script")
    def test_state_line_on_stderr_is_read_from_a_real_process(self) -> None:
        # ego-browser 0.6.1.13 prints console.log output to stderr and leaves stdout empty.
        notice = "[ego-browser:notice] update available; last URL https://mp.weixin.qq.com/?token=123456789"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "stderr.txt").write_text(
                f"{notice}\n{MODULE.STATE_MARKER}{json.dumps(AFTER_RAW, ensure_ascii=False)}\n\n", encoding="utf-8"
            )
            fake = root / "ego-browser"
            fake.write_text('#!/bin/sh\ncat >/dev/null\ncat "$(dirname "$0")/stderr.txt" >&2\n', encoding="utf-8")
            fake.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": f"{root}{os.pathsep}{os.environ.get('PATH', '')}"}), \
                    contextlib.redirect_stderr(io.StringIO()) as notices:
                state = MODULE.run_ego_round(MODULE.build_round("22", APPMSG_ID))

        self.assertEqual(state, AFTER_RAW)
        self.assertIn("[ego-browser:notice]", notices.getvalue())
        self.assertNotIn("123456789", notices.getvalue())


if __name__ == "__main__":
    unittest.main()
