import base64
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import _signals
import synth_passage as sp


def stream(pcm, sentences=(), code=20000000):
    rows = [json.dumps({"code": 0, "data": base64.b64encode(pcm[:len(pcm) // 2]).decode()}),
            json.dumps({"code": 0, "data": base64.b64encode(pcm[len(pcm) // 2:]).decode()})]
    rows += [json.dumps({"code": 0, "sentence": s}) for s in sentences]
    rows.append(json.dumps({"code": code, "message": "ok"}))
    return "\n".join(rows) + "\n"


def script(d, lines):
    p = Path(d) / "script.json"
    p.write_text(json.dumps({"lines": lines}, ensure_ascii=False), encoding="utf-8")
    return p


PCM = (np.sin(np.arange(4800) / 7.0) * 8000).astype("<i2").tobytes()


class RequestTests(unittest.TestCase):
    def test_instruction_goes_into_context_texts_and_timings_are_requested(self):
        body, headers = sp._doubao_request("第一句\n第二句", "voice-x", 0, "像朋友聊天，别用播音腔")
        b = json.loads(body)
        rp = b["req_params"]
        self.assertEqual(rp["text"], "第一句\n第二句")
        self.assertEqual(rp["speaker"], "voice-x")
        self.assertEqual(rp["audio_params"], {"format": "pcm", "sample_rate": 48000, "speech_rate": 0,
                                              "enable_subtitle": True})
        self.assertEqual(json.loads(rp["additions"])["context_texts"], ["像朋友聊天，别用播音腔"])
        self.assertEqual(headers["X-Api-Resource-Id"], "seed-tts-2.0")
        self.assertNotIn("X-Api-Key", headers)

    def test_no_instruction_sends_no_context_texts(self):
        body, _ = sp._doubao_request("一句", "v", 0, "")
        self.assertNotIn("context_texts", json.loads(json.loads(body)["req_params"]["additions"]))

    def test_stream_chunks_are_joined_and_sentences_kept(self):
        audio, sentences = sp._doubao_parse(stream(PCM, [{"text": "一句\n", "words": []}]))
        self.assertEqual(audio, PCM)
        self.assertEqual(sentences, [{"text": "一句\n", "words": []}])

    def test_error_code_and_empty_audio_raise(self):
        with self.assertRaisesRegex(RuntimeError, "45000001"):
            sp._doubao_parse(json.dumps({"code": 45000001, "message": "bad speaker"}))
        with self.assertRaisesRegex(RuntimeError, "没有返回音频"):
            sp._doubao_parse(json.dumps({"code": 20000000}))

    def test_cache_key_follows_every_parameter(self):
        base = sp.cache_key("p", "v", 0, "指令", "文字")
        self.assertEqual(base, sp.cache_key("p", "v", 0, "指令", "文字"))
        for other in (sp.cache_key("p", "w", 0, "指令", "文字"), sp.cache_key("p", "v", 10, "指令", "文字"),
                      sp.cache_key("p", "v", 0, "别的指令", "文字"), sp.cache_key("p", "v", 0, "指令", "文字2")):
            self.assertNotEqual(base, other)

    def test_warnings_for_slow_rate_and_missing_instruction(self):
        self.assertEqual(len(sp.warnings_for(-10, "")), 2)
        self.assertEqual(sp.warnings_for(0, "像朋友聊天"), [])

    def test_estimate_needs_a_price(self):
        self.assertIsNone(sp.estimate(1000, None))
        self.assertEqual(sp.estimate(1000, 5.0), 0.5)


class SynthesizeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"VOICENGINE_API_KEY": "test-key-not-real"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_whole_passage_is_one_request_and_reruns_hit_the_cache(self):
        calls = []

        def fake(url, body, headers, timeout):
            calls.append((url, json.loads(body), headers))
            return stream(PCM)

        src = script(self.d, [{"id": "n01", "text": "第一句。"}, {"id": "n02", "text": "第 2 句。", "tts": "第二句。"}])
        with mock.patch.object(sp, "send", fake), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sp.main([str(src), "--voice", "v", "--out", str(self.d / "o"), "--name", "full",
                                      "--instruction", "像朋友聊天"]), 0)
            self.assertEqual(sp.main([str(src), "--voice", "v", "--out", str(self.d / "o"), "--name", "full",
                                      "--instruction", "像朋友聊天"]), 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1]["req_params"]["text"], "第一句。\n第二句。")
        self.assertEqual(calls[0][2]["X-Api-Key"], "test-key-not-real")
        info = json.loads((self.d / "o" / "full.json").read_text(encoding="utf-8"))
        self.assertEqual(info["ids"], ["n01", "n02"])
        self.assertEqual(info["lines"][1]["text"], "第 2 句。")
        self.assertNotIn("test-key-not-real", json.dumps(info))
        self.assertTrue((self.d / "o" / "full.wav").exists())

    def test_failed_attempts_are_ledgered_and_the_passage_is_retried_whole(self):
        n = {"i": 0}

        def flaky(url, body, headers, timeout):
            n["i"] += 1
            if n["i"] < 3:
                raise TimeoutError("read timed out")
            self.assertEqual(json.loads(body)["req_params"]["text"], "一句\n两句")
            return stream(PCM)

        ledger = self.d / "ledger.jsonl"
        with mock.patch.object(sp, "send", flaky), contextlib.redirect_stderr(io.StringIO()):
            sp.synthesize("一句\n两句", "v", self.d / "o", ledger=ledger, sleep=lambda s: None)
        rows = [json.loads(l) for l in ledger.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["status"] for r in rows], ["failed", "failed", "ok"])
        self.assertTrue(all(r["chars"] == 5 for r in rows))
        self.assertIn("可能已计费", rows[0]["note"])
        self.assertNotIn("test-key-not-real", ledger.read_text(encoding="utf-8"))

    def test_dry_run_sends_nothing(self):
        src = script(self.d, [{"id": "n01", "text": "第一句。"}])
        out = io.StringIO()
        with mock.patch.object(sp, "send", side_effect=AssertionError("不该发请求")), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sp.main([str(src), "--voice", "v", "--out", str(self.d / "o"), "--name", "x",
                                      "--dry-run", "--price-per-10k-chars", "5"]), 0)
        head = json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(head["chars"], 4)
        self.assertEqual(head["estimate"], 0.002)

    def test_missing_key_stops_with_code_2(self):
        src = script(self.d, [{"id": "n01", "text": "第一句。"}])
        err = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as cm:
                sp.main([str(src), "--voice", "v", "--out", str(self.d / "o"), "--name", "x", "--instruction", "像朋友"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("VOICENGINE_API_KEY", err.getvalue())


class ScriptTests(unittest.TestCase):
    def test_txt_script_with_and_without_ids(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.txt"
            p.write_text("第一句。\n\nn09\t第二句。\n", encoding="utf-8")
            lines = sp.vl.load_script(p)
        self.assertEqual([l["id"] for l in lines], ["L01", "n09"])
        self.assertEqual(lines[1]["reading"], "第二句。")

    def test_only_unknown_id_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = script(d, [{"id": "n01", "text": "一"}])
            with self.assertRaises(SystemExit):
                sp.vl.load_script(p, ["n02"])


if __name__ == "__main__":
    unittest.main()
