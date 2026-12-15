"""Synthetic fixtures only. No browser, WeChat or account required."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reuse_editor as reuse


class BindingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = self.root = Path(folder.name)
        (root / "editor").mkdir()
        (root / "manuscript.md").write_text("# 节目\n")
        (root / "article.lovpen.wechat.html").write_text(
            '<p>第一段</p><mp-common-videosnap data-id="clip" data-username="owner" '
            'data-nonceid="nonce" data-type="video" data-pluginname="mpvideosnap">'
            '</mp-common-videosnap><p>第二段</p>'
        )
        self.entries = []
        files = []
        for i, (kind, name) in enumerate([("audio", "a.mp3"), ("video", "b.mp4")]):
            (root / name).write_bytes(name.encode())
            sha = hashlib.sha256(name.encode()).hexdigest()
            files.append(dict(label=name, file=name, sha256=sha, slot="pair", after="第二段"))
            self.entries.append(dict(type=kind, label=name, title=name, anchor="二段",
                                     mediaHash=reuse.fingerprint(str(i)), fileHash=sha))
        (root / "editor/files.json").write_text(json.dumps(files))
        self.bind()
        transfer = {"media": [dict(route="channels", editorAttachments=[]),
                              dict(route="native", slot="pair", editorAttachments=files)]}
        check = patch.object(reuse, "verify_transfer", return_value=transfer)
        self.verify = check.start()
        self.addCleanup(check.stop)

    def bind(self):
        (self.root / "editor/bindings.json").write_text(json.dumps(dict(title="节目", entries=self.entries)))

    def test_preserves_channels_and_shared_anchor_order(self):
        players = reuse.build_plan(self.root)["players"]
        self.assertEqual([p["type"] for p in players], ["channels", "audio", "video"])
        self.assertEqual(players[0]["mediaHash"],
                         reuse.fingerprint(["clip", "nonce", "owner", "mpvideosnap", "video"]))
        self.assertEqual(players[2]["paragraph"], "第二段")

    def test_modified_export_or_file_stops_before_browser(self):
        (self.root / "b.mp4").write_bytes(b"x")
        with self.assertRaisesRegex(reuse.RecoveryError, "file_changed"):
            reuse.build_plan(self.root)
        self.verify.side_effect = ValueError("private detail")
        with self.assertRaisesRegex(reuse.RecoveryError, "transfer_invalid"):
            reuse.build_plan(self.root)

    def test_stale_bindings_or_ambiguous_source_block(self):
        self.entries.reverse()
        self.bind()
        with self.assertRaisesRegex(reuse.RecoveryError, "file_changed"):
            reuse.build_plan(self.root)
        self.entries.reverse()
        self.entries[1]["mediaHash"] = self.entries[0]["mediaHash"]
        self.bind()
        with self.assertRaisesRegex(reuse.RecoveryError, "duplicate_binding"):
            reuse.build_plan(self.root)
        self.entries[0]["anchor"] = "段"
        self.bind()
        with self.assertRaisesRegex(reuse.RecoveryError, "source_anchor"):
            reuse.build_plan(self.root)

    def test_mutation_requires_account_and_explicit_flag(self):
        args = [str(self.root), "--space", "1", "--page", "p1", "--appmsg-id", "7"]
        with patch.object(reuse, "browser", return_value={"status": "missing"}) as call:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(reuse.main(args + ["--restore"]), 2)
                call.assert_not_called()
                self.assertEqual(reuse.main(args), 3)
                self.assertFalse(call.call_args.args[0]["restore"])

    def test_redacts_stderr_bridge_output(self):
        guide = subprocess.CompletedProcess([], 0, "[ego-browser:skill] end of guide")
        response = subprocess.CompletedProcess([], 0, "", 'sensitive\nplayer-result {"status":"matched"}\n')
        with patch.object(reuse.subprocess, "run", side_effect=[guide, response]):
            self.assertEqual(reuse.browser({}), {"status": "matched"})

    def test_redacts_cli_output(self):
        guide = subprocess.CompletedProcess([], 0, "[ego-browser:skill] end of guide")
        response = subprocess.CompletedProcess([], 0, 'sensitive\nplayer-result {"status":"matched"}\n')
        with patch.object(reuse.subprocess, "run", side_effect=[guide, response]):
            self.assertEqual(reuse.browser({}), {"status": "matched"})


@unittest.skipUnless(shutil.which("node"), "Node.js needed for offline bridge checks")
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "plan": {"title": "节目", "players": [
                {"type": kind, "title": "", "label": kind, "mediaHash": reuse.fingerprint(key),
                 "anchor": anchor, "paragraph": anchor}
                for kind, key, anchor in [
                    ("channels", ["c", "n", "u", "mpvideosnap", "video"], "甲"),
                    ("audio", "a", "乙"),
                    ("video", "b", "乙"),
                ]
            ]},
            "restore": False, "suggest": False,
        }
        self.snapshot = {"paragraphs": ["甲", "乙"], "players": [
            {"type": "channels", "key": ["c", "n", "u", "mpvideosnap", "video"], "position": 0},
            {"type": "audio", "key": "a", "position": 1},
            {"type": "video", "key": "b", "position": 1},
        ]}

    def check_bridge(self, setup=""):
        test = ("const config = " + json.dumps(self.config) + ";\n" +
                "const snapshot = " + json.dumps(self.snapshot) + ";\n" + r"""
const actions = [], ids = {audio:'a', video:'b'};
const page = {
  waitForSelector:async()=>{}, waitForFunction:async()=>{},
  evaluate:async(fn, {action, item}) => {
    actions.push(action);
    if (action === 'read') return structuredClone(snapshot);
    if (action === 'inspect') return {id:ids[item.type]};
    if (action === 'insert') snapshot.players.splice(1,0,{type:item.type, key:ids[item.type], position:1});
    return {ok:true};
  }
};
const taskSpace = async () => ({page:()=>page});
""" + setup + "\n" + reuse.BRIDGE + "\nconsole.log(JSON.stringify(actions));")
        result = subprocess.run(["node", "--input-type=module"], input=test, text=True,
                                check=True, capture_output=True)
        line, actions = result.stdout.splitlines()
        return json.loads(line.removeprefix("player-result ")), json.loads(actions)

    def test_read_only_matched_and_missing(self):
        result, actions = self.check_bridge()
        self.assertEqual(result["status"], "matched")
        self.assertEqual(actions, ["read"])
        self.snapshot["players"].pop()
        result, actions = self.check_bridge()
        self.assertEqual(result["missing"], ["video"])
        self.assertEqual(actions, ["read"])

    def test_detects_wrong_channel_position_order_or_duplicate_anchor(self):
        for change, code in [
            ("snapshot.players[0].key[1]='wrong'", "unexpected_identity"),
            ("snapshot.players.shift()", "channel_missing"),
            ("snapshot.players[1].position=0", "player_position"),
            ("snapshot.players.reverse()", "editor_order"),
            ("snapshot.paragraphs.push('乙')", "editor_anchor"),
        ]:
            with self.subTest(code=code):
                self.config["restore"] = True
                result, actions = self.check_bridge(change)
                self.assertEqual(result["code"], code)
                self.assertEqual(actions, ["read"])

    def test_suggestion_is_unapproved(self):
        self.config["suggest"] = True
        self.config["plan"]["players"][1]["mediaHash"] = None
        result, actions = self.check_bridge()
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["bindingSuggestion"]["entries"][0]["mediaHash"], reuse.fingerprint("a"))
        self.assertEqual(actions, ["read"])

    def test_wrong_id_stops_before_selecting_same_title(self):
        self.config["restore"] = True
        self.snapshot["players"].pop(1)
        result, actions = self.check_bridge("ids.audio='different'")
        self.assertEqual(result["code"], "library_identity_mismatch")
        self.assertNotIn("select", actions)
        self.assertNotIn("insert", actions)

    def test_restore_reverse_order_and_stop_on_shared_gap(self):
        self.config["restore"] = True
        self.snapshot["players"].pop()
        result, actions = self.check_bridge()
        self.assertEqual(result["code"], "shared_anchor_gap")
        self.assertEqual(actions, ["read"])
        self.snapshot["players"].pop()
        result, actions = self.check_bridge()
        self.assertEqual(result["status"], "review_before_save")
        self.assertEqual(actions.count("insert"), 2)
        self.assertEqual(actions[-1], "read")

    def test_dom_guard_refuses_wrong_draft_and_account(self):
        setup = """
config.target = {id:'7',account:'correct'};
globalThis.location = {href:'https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit&appmsgid=77'};
globalThis.document = {querySelectorAll:()=>[]};
globalThis.window = {wx:{data:{nick_name:'other'}}};
page.evaluate = async (fn,arg) => fn(arg);
"""
        self.assertEqual(self.check_bridge(setup)[0]["code"], "wrong_draft")
        self.assertEqual(self.check_bridge(setup.replace("appmsgid=77", "appmsgid=7"))[0]["code"],
                         "wrong_account")


if __name__ == "__main__":
    unittest.main()
