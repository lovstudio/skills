"""Tests for scripts/script_lint.py.

The rules were calibrated on one real rejected/approved pair. The fixtures and
sample sentences here are invented stand-ins with the same sentence shapes.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import script_lint  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


def rules(text):
    return {f["rule"] for f in script_lint.lint_line("x", text, 11, 45)}


class CalibratedPair(unittest.TestCase):
    def test_every_rejected_line_is_flagged(self):
        lines = script_lint.load_lines(FIXTURES / "rejected-lines.txt", ["narration"])
        self.assertEqual(len(lines), 10)
        report = script_lint.build_report(lines, 11, 45)
        self.assertEqual(len(report["flagged_lines"]), 10)
        self.assertGreaterEqual(len(report["by_rule"]), 4)

    def test_approved_narration_is_clean(self):
        lines = script_lint.load_lines(FIXTURES / "approved-narration.txt", ["narration"])
        self.assertEqual(len(lines), 30)
        report = script_lint.build_report(lines, 11, 45)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["verdict"], "clean")


class Rules(unittest.TestCase):
    def test_slogan(self):
        self.assertIn("short-abstract", rules("选料，要早。"))

    def test_short_sentence_with_a_number_is_a_fact(self):
        self.assertEqual(rules("等板价涨回55元，他把板卖了。"), set())
        self.assertEqual(rules("第三次赶上工厂琴降价。"), set())

    def test_reversal(self):
        self.assertIn("reversal", rules("这场听证会要问的不是技术，而是权力。"))

    def test_mirrored_sentences(self):
        self.assertIn("parallel", rules("12岁那年，他赚了3元就把板卖了。86岁这年，他说一把都不卖。"))

    def test_three_clauses_with_one_opening(self):
        self.assertIn("parallel", rules("同一座小镇，同一间1954年盖的瓦房，同一张工作台。"))

    def test_teasing_colon(self):
        self.assertIn("colon-tease", rules("他只强调了一件事：去谢谢教过自己手艺的人。"))

    def test_quotation_colon_is_allowed_and_its_content_is_not_judged(self):
        self.assertEqual(rules("信里写道：去年我写过，木头不会骗人，手也不会。其实你不必等。"), set())
        self.assertEqual(rules("《弦与木》杂志登出一篇文章，标题是《望山，你还做得动吗？》。"), set())

    def test_interiority_and_second_person(self):
        self.assertIn("interiority", rules("1998年，他意识到这种面板自己做不来。"))
        self.assertIn("second-person", rules("2010年之后的事，你已经知道了。"))

    def test_rhetorical_question(self):
        self.assertIn("rhetorical", rules("2018年的那场听证会，到底改变了什么？"))

    def test_long_sentence(self):
        self.assertIn("long-line", rules("2018年4月10日" + "他在参议院回答了四十四位议员的提问" * 4 + "。"))


class Inputs(unittest.TestCase):
    def test_markdown_skips_recorded_speech_headings_and_tables(self):
        path = FIXTURES / "_tmp.md"
        path.write_text("# 标题\n\n1. 2018年4月10日，他第一次到国会作证。\n> 原声：Senator, we run ads.\n| 表 | 格 |\n", encoding="utf-8")
        try:
            lines = script_lint.load_lines(path, ["narration"])
        finally:
            path.unlink()
        self.assertEqual(lines, [("1", "2018年4月10日，他第一次到国会作证。")])

    def test_json_kinds_and_strict_exit_code(self):
        path = FIXTURES / "_tmp.json"
        path.write_text(json.dumps({"lines": [
            {"id": "n1", "kind": "narration", "text": "命运的齿轮开始转动。"},
            {"id": "q1", "kind": "own-words", "text": "Senator, we run ads."},
        ]}, ensure_ascii=False), encoding="utf-8")
        try:
            proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "script_lint.py"), str(path), "--strict"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        finally:
            path.unlink()
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(report["lines"], 1)
        self.assertIn("cliche", report["by_rule"])

    def test_missing_file(self):
        self.assertEqual(script_lint.main([str(FIXTURES / "nope.json")]), 2)


if __name__ == "__main__":
    unittest.main()
