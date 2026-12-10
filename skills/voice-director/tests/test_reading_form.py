import json
import tempfile
import unittest
from pathlib import Path

import _signals  # noqa: F401  (把 scripts 放进 sys.path)
import reading_form as rf


class ReadingTests(unittest.TestCase):
    def check(self, cases):
        for src, want in cases:
            with self.subTest(src=src):
                self.assertEqual(rf.reading(src), want)

    def test_names_lose_the_interpunct(self):
        self.check([("安娜·李坐在对面", "安娜李坐在对面"), ("马克・吐温", "马克吐温")])

    def test_quotes_become_a_comma(self):
        self.check([("她说：“各位，这就是答案。”", "她说，各位，这就是答案。"), ("叫「老周」的人", "叫老周的人")])

    def test_numbers_read_as_spoken(self):
        self.check([
            ("20 年前店就开在这儿", "二十年前店就开在这儿"), ("修这条路花了 50 亿美元", "修这条路花了五十亿美元"),
            ("班长以 91 票对 3 票当选", "班长以九十一票对三票当选"), ("只用了 50 天。", "只用了五十天。"),
            ("12 岁", "十二岁"), ("105 页", "一百零五页"), ("1,000 元", "一千元"), ("3.5 倍", "三点五倍"),
            ("涨了 30%，", "涨了百分之三十，"), ("10050", "一万零五十"), ("100005000", "一亿零五千"),
        ])

    def test_years_read_digit_by_digit(self):
        self.check([("到了 2020 年，", "到了二零二零年，"), ("1990 年代", "一九九零年代")])

    def test_two_becomes_liang_before_measure_words(self):
        self.check([("2 个人", "两个人"), ("2 点开始", "两点开始"), ("2000 人", "两千人"), ("200 多人", "两百多人"),
                    ("第 2 次", "第二次"), ("22 岁", "二十二岁")])

    def test_model_names_codes_and_times_are_left_alone(self):
        self.check([("MP3 和 A4", "MP3 和 A4"), ("Model 3 下线", "Model 3 下线"), ("12:30 开会", "12:30 开会"),
                    ("2024-12-10", "2024-12-10"), ("一年后，Kodak 就", "一年后，Kodak 就")])

    def test_split_abbreviations_are_joined(self):
        self.check([("A.I. 和 N A S A", "AI 和 NASA")])


class CliTests(unittest.TestCase):
    def test_writes_tts_and_keeps_text_and_existing_tts(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "s.json"
            src.write_text(json.dumps({"lines": [
                {"id": "n01", "text": "老周修了 30 年表。"},
                {"id": "n02", "text": "没有数字的一句。"},
                {"id": "n03", "text": "他说 2 句", "tts": "作者手写的念法"},
                {"id": "s01", "kind": "sound", "text": "原声 2 句"},
            ]}, ensure_ascii=False), encoding="utf-8")
            out = Path(d) / "o.json"
            self.assertEqual(rf.main([str(src), "--out", str(out)]), 0)
            lines = {l["id"]: l for l in json.loads(out.read_text(encoding="utf-8"))["lines"]}
            self.assertEqual(lines["n01"]["text"], "老周修了 30 年表。")
            self.assertEqual(lines["n01"]["tts"], "老周修了三十年表。")
            self.assertNotIn("tts", lines["n02"])
            self.assertEqual(lines["n03"]["tts"], "作者手写的念法")
            self.assertNotIn("tts", lines["s01"])
            self.assertIn("tts", json.loads(src.read_text(encoding="utf-8"))["lines"][2])
            self.assertNotIn("tts", json.loads(src.read_text(encoding="utf-8"))["lines"][0])


if __name__ == "__main__":
    unittest.main()
