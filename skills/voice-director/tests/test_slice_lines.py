import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from _signals import SR, silence, voiced, write
import slice_lines as sl
import voice_lib as vl


def w(word, a, b):
    return {"word": word, "startTime": a, "endTime": b}


TEXT = "第一句。\n第二句前半，后半。\n第三句。"
IDS = ["n01", "n02", "n03"]
SENTENCES = [
    {"text": "第一句。\n", "words": [w("第", 0.25, 0.5), w("句", 0.9, 1.15)]},
    {"text": "第二句前半，", "words": [w("第", 1.7, 1.9), w("半", 2.0, 2.2)]},
    {"text": "后半。\n", "words": [w("后", 2.9, 3.1), w("半", 3.2, 3.4)]},
    {"text": "第三句。", "words": [w("第", 3.9, 4.1), w("句", 4.3, 4.6)]},
    {"text": "", "words": []},
]


def passage():
    """0.2–1.2 第一句；1.65–2.25 + 停 0.6 秒 + 2.85–3.45 第二句；3.85–4.65 第三句。句中停顿比句间还长。"""
    v = lambda s, hz: voiced(hz, s, pitch_st=10, level_db=8)
    return np.concatenate([silence(0.2), v(1.0, 150), silence(0.45), v(0.6, 150), silence(0.6), v(0.6, 150),
                           silence(0.4), v(0.8, 150), silence(0.3)])


class TimingTests(unittest.TestCase):
    def test_lines_follow_line_breaks(self):
        res, notes = sl.lines_from_timings(IDS, TEXT, SENTENCES)
        self.assertEqual([r["id"] for r in res], IDS)
        self.assertEqual((res[1]["start"], res[1]["end"]), (1.7, 3.4))
        self.assertEqual(notes, [])

    def test_line_break_handed_to_the_next_sentence(self):
        s = [{"text": "第一句。", "words": [w("第", 0.1, 0.5)]}, {"text": "\n第二句。\n", "words": [w("第", 0.9, 1.4)]}]
        res, _ = sl.lines_from_timings(["a", "b"], "第一句。\n第二句。", s)
        self.assertEqual([(r["start"], r["end"]) for r in res], [(0.1, 0.5), (0.9, 1.4)])

    def test_untimed_first_clause_starts_after_the_line_before(self):
        s = [{"text": "第一句。\n", "words": [w("第", 0.1, 0.8)]},
             {"text": "照我说，这事不简单。\n", "words": [w("照", 2.0, 2.4)]}]
        res, notes = sl.lines_from_timings(["a", "b"], "第一句。\n门早就关了。照我说，这事不简单。", s)
        self.assertEqual(res[1]["start"], 1.05)
        self.assertIn("门早就关了。", notes[0])

    def test_line_count_mismatch_stops(self):
        with self.assertRaises(SystemExit):
            sl.lines_from_timings(["a", "b"], "一。\n二。", [{"text": "一。二。", "words": [w("一", 0, 1)]}])


class SliceTests(unittest.TestCase):
    def test_cuts_land_in_the_pause_nearest_the_line_end(self):
        x = passage()
        approx, _ = sl.lines_from_timings(IDS, TEXT, SENTENCES)
        with tempfile.TemporaryDirectory() as d:
            takes, cov = sl.slice_passage(x, approx, Path(d))
            durs = {k: vl.read_wav48(Path(d) / v["wav"]).size / SR for k, v in takes.items()}
        self.assertAlmostEqual(takes["n01"]["src"][0], 0.14, delta=0.03)
        self.assertGreater(takes["n02"]["src"][1], 3.45)
        self.assertLess(takes["n02"]["src"][0], 1.65)
        self.assertEqual(len(takes["n02"]["pauses"]), 1)
        self.assertAlmostEqual(takes["n02"]["pauses"][0][1], 0.6, delta=0.03)
        self.assertAlmostEqual(takes["n01"]["gap_after"], 0.45, delta=0.03)
        self.assertIsNone(takes["n03"]["gap_after"])
        self.assertAlmostEqual(durs["n02"], 1.8 + 0.18, delta=0.05)
        self.assertTrue(cov["ok"])

    def test_no_pause_near_the_line_end_stops(self):
        approx = [{"id": "a", "start": 0.2, "end": 0.5}, {"id": "b", "start": 1.6, "end": 2.0}]
        x = np.concatenate([silence(0.1), voiced(150, 2.5, pitch_st=10, level_db=8)])
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit):
            sl.slice_passage(x, approx, Path(d))

    def test_similarity_ignores_punctuation_and_chinese_digits(self):
        self.assertEqual(sl.similarity("用了五十天", ["只用了 50 天。", "只用了五十天。"]), 0.909)

    def test_similarity_folds_common_homophones(self):
        self.assertEqual(sl.similarity("有人只想听她再走一次", ["有人只想听它再走一次。"]), 1.0)
        self.assertEqual(sl.similarity("铺子只有2米宽", ["铺子只有两米宽，"]), 1.0)


class CliTests(unittest.TestCase):
    def test_slices_a_synthesized_passage_record(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            write(d / "full.wav", passage())
            lines = [{"id": i, "text": t, "reading": t} for i, t in zip(IDS, TEXT.split("\n"))]
            (d / "full.json").write_text(json.dumps({"name": "full", "wav": "full.wav", "voice": "v", "ids": IDS,
                                                     "lines": lines, "text": TEXT, "sentences": SENTENCES},
                                                    ensure_ascii=False), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                rc = sl.main([str(d / "full.json"), "--out", str(d / "lines"), "--asr", "none"])
            self.assertEqual(rc, 0)
            rep = json.loads((d / "lines" / "takes.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(rep["lines"]), IDS)
            self.assertTrue(rep["coverage"]["ok"])
            self.assertFalse(rep["asr"]["done"])
            self.assertEqual(rep["lines"]["n01"]["chars"], 3)
            for i in IDS:
                self.assertTrue((d / "lines" / (i + ".wav")).exists())


class AsrTests(unittest.TestCase):
    def test_local_model_prefers_a_cached_snapshot(self):
        with tempfile.TemporaryDirectory() as hub:
            base = Path(hub) / "models--org--whisper-x"
            snap = base / "snapshots" / "abc123"
            snap.mkdir(parents=True)
            (base / "refs").mkdir()
            (base / "refs" / "main").write_text("abc123", encoding="utf-8")
            self.assertEqual(sl.local_model("org/whisper-x", hub=hub), "org/whisper-x")  # 还没有权重
            (snap / "config.json").write_text("{}", encoding="utf-8")
            (snap / "weights.safetensors").write_bytes(b"0")
            self.assertEqual(sl.local_model("org/whisper-x", hub=hub), str(snap))
            self.assertEqual(sl.local_model("org/other", hub=hub), "org/other")
            self.assertEqual(sl.local_model(str(snap), hub=hub), str(snap))

    def test_a_failing_recogniser_keeps_the_slices_and_says_why(self):
        import sys
        import types
        fake = types.ModuleType("mlx_whisper")

        def boom(*a, **k):
            raise ImportError("Using SOCKS proxy, but the 'socksio' package is not installed.")

        fake.transcribe = boom
        takes = {"n01": {"wav": "n01.wav"}}
        lines = [{"id": "n01", "text": "一句。", "reading": "一句。"}]
        old = sys.modules.get("mlx_whisper")
        sys.modules["mlx_whisper"] = fake
        try:
            res = sl.asr_check(takes, Path("."), lines, "mlx", "m", 0.9)
        finally:
            if old is None:
                sys.modules.pop("mlx_whisper", None)
            else:
                sys.modules["mlx_whisper"] = old
        self.assertFalse(res["done"])
        self.assertTrue(res["error"])
        self.assertIn("socksio", res["reason"])
        self.assertNotIn("match", takes["n01"])


if __name__ == "__main__":
    unittest.main()
