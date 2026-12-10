"""Tests for scripts/script_lint.py.

The rules were calibrated on real drafts, rejected and approved. The fixtures and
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


def told(text):
    return {f["rule"] for f in script_lint.lint_line("x", text, 11, 45, "blogger")}


class ToldButStillMachineCopy(unittest.TestCase):
    """The third rejected draft had a teller and still read as machine copy."""

    def test_every_rejected_told_line_is_flagged_for_its_rule(self):
        text = (FIXTURES / "blogger-rejected-lines.txt").read_text(encoding="utf-8")
        rows = [line.split("\t", 1) for line in text.splitlines() if line and not line.startswith("#")]
        self.assertEqual(len(rows), 10)
        for rule, sentence in rows:
            with self.subTest(sentence=sentence):
                self.assertIn(rule, told(sentence))

    def test_a_negation_alone_is_not_an_echo(self):
        self.assertNotIn("echo", told("他请在座用电脑的人举手，又请没用这家系统的人别放下。"))
        self.assertNotIn("echo", told("市里罚了快滑 3000 万元，林越没有出面。"))
        # 正反问的“不”不是否定。
        self.assertNotIn("echo", told("要我看，议会动手快不快，先看这事跟不跟议会选举沾边。"))

    def test_naming_the_doer_first_is_not_a_cleft(self):
        self.assertNotIn("cleft", told("他拿的是一张单子，上面是 412 辆车。"))
        self.assertIn("cleft", told("先动手的是法院。"))

    def test_the_viewer_may_still_be_spoken_to(self):
        self.assertEqual(told("你要是把录像往后再看四十分钟，会看到那位议员拿出一张单子。"), set())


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


class Teller(unittest.TestCase):
    """A script can be told by someone, or kept as a record. The two are judged differently."""

    def lines(self, name):
        return script_lint.load_lines(FIXTURES / name, ["narration"])

    def test_a_told_script_is_clean_when_told(self):
        report = script_lint.build_report(self.lines("blogger-narration.txt"), 11, 45, "blogger")
        self.assertEqual(report["findings"], [])

    def test_the_same_script_is_not_a_record(self):
        report = script_lint.build_report(self.lines("blogger-narration.txt"), 11, 45)
        self.assertTrue({"second-person", "rhetorical", "reversal"} <= set(report["by_rule"]))

    def test_slogans_and_teasing_colons_stay_out_of_a_told_script(self):
        told = lambda text: {f["rule"] for f in script_lint.lint_line("x", text, 11, 45, "blogger")}
        self.assertIn("colon-tease", told("你记住一件事：别看热闹。"))
        self.assertIn("reversal", told("你以为他在问技术，这场会问的不是技术，而是权力。"))
        self.assertIn("cliche", told("那一刻，命运的齿轮开始转动。"))

    def test_a_record_read_out_is_not_a_told_script(self):
        lines = [("n1", "2024年5月14日，市议会交通委员会。证人席上是快滑公司的林越。"), ("n2", "2025年3月2日，林越再次到场。")]
        report = script_lint.build_report(lines, 11, 45, "blogger")
        self.assertEqual(report["by_rule"].get("date-led"), 2)
        self.assertEqual(report["by_rule"].get("no-teller"), 1)

    def test_dates_one_after_another_are_flagged_in_a_record_too(self):
        lines = [("n1", "2024年5月14日，市议会交通委员会开了第一场会。"), ("n2", "2025年3月2日，快滑公司的林越再次到场。"), ("n3", "1961年，他接手了琴坊。")]
        self.assertEqual([f["line"] for f in script_lint.build_report(lines, 11, 45)["findings"] if f["rule"] == "date-led"], ["n2"])

    def test_the_script_names_its_own_teller(self):
        path = FIXTURES / "_teller.json"
        out = FIXTURES / "_teller-report.json"
        path.write_text(json.dumps({"teller": "blogger", "lines": [{"id": "n1", "kind": "narration", "text": "你猜后来怎么样？"}]}, ensure_ascii=False), encoding="utf-8")
        try:
            code = script_lint.main([str(path), "--strict", "--out", str(out)])
            report = json.loads(out.read_text(encoding="utf-8"))
            path.write_text(json.dumps({"teller": "poet", "lines": [{"id": "n1", "text": "你好。"}]}, ensure_ascii=False), encoding="utf-8")
            bad = script_lint.main([str(path)])
        finally:
            path.unlink()
            out.unlink()
        self.assertEqual((code, report["teller"], report["findings"]), (0, "blogger", []))
        self.assertEqual(bad, 2)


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
