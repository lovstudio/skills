"""交审前检查的回归测试。例子里的公司是虚构的。"""

from __future__ import annotations

import copy
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import find_moment  # noqa: E402
import visit_check  # noqa: E402

TEMPLATES = ROOT / "assets" / "templates"
GOOD = json.loads((TEMPLATES / "visit.example.json").read_text(encoding="utf-8"))
CARDS = visit_check.read_cards(TEMPLATES / "cards.example.txt")


class LedgerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.ledger = copy.deepcopy(GOOD)
        self.cards = copy.deepcopy(CARDS)

    def run_check(self, subs=None, video=None):
        path = self.dir / "visit.json"
        path.write_text(json.dumps(self.ledger, ensure_ascii=False), encoding="utf-8")
        return visit_check.check(visit_check.load(path), self.cards, subs, video)

    def codes(self, **kwargs) -> set[str]:
        return {item["code"] for item in self.run_check(**kwargs).errors}

    def replace_line(self, old: str, new: str) -> None:
        self.cards = [[new if line == old else line for line in card] for card in self.cards]

    # 四类真实出过的错，用虚构的公司重做
    def title_from_our_angle(self) -> None:
        self.ledger["sources"].append(
            {"id": "hook", "kind": "spoken", "where": "讲解录音 00:02:10", "text": "你得来尝一口蜜"})
        self.ledger["title"] = {"text": "尝一口蜜", "source": "hook",
                                "appears": {"首帧": "尝一口蜜", "片名卡": "尝一口蜜", "封面": "尝一口蜜"}}

    def title_over_another_building(self) -> None:
        photo = self.dir / "street.heic"
        photo.write_bytes(b"photo")
        self.ledger["subject_shots"] = [{"for": "片名", "file": "street.heic", "mark": "路边的招牌"}]

    def acronym_missing_a_letter(self) -> None:
        self.cards = [[x for x in card if x not in {"W", "等待"}] for card in self.cards]

    def idea_misheard(self) -> None:
        self.ledger["sources"].append(
            {"id": "asr", "kind": "transcript", "where": "讲解录音转写 00:40:02", "text": "我们总说花开便起程"})
        self.ledger["claims"][1] = {"text": "花开便起程", "role": "idea", "source": "asr"}
        self.cards[-2][0] = "花开便起程"


class GoodLedger(LedgerCase):
    def test_example_passes(self) -> None:
        report = self.run_check()
        self.assertEqual([], report.errors)
        self.assertEqual("pass", report.status)

    def test_without_cards_is_not_ready(self) -> None:
        self.cards = None
        self.assertEqual("incomplete", self.run_check().status)


class FourRealMistakes(LedgerCase):
    BEFORE_VISIT = dt.datetime(2026, 3, 14, 9, 31)

    def test_title_from_our_angle(self) -> None:
        self.title_from_our_angle()
        self.assertIn("title-source", self.codes())

    def test_title_over_another_building(self) -> None:
        self.title_over_another_building()
        with mock.patch.object(visit_check, "capture_time", return_value=self.BEFORE_VISIT):
            self.assertEqual({"shot-time"}, self.codes())

    def test_acronym_missing_a_letter(self) -> None:
        self.acronym_missing_a_letter()
        report = self.run_check()
        self.assertEqual({"acronym"}, {x["code"] for x in report.errors})
        self.assertIn("少了 W", report.errors[0]["what"])

    def test_idea_misheard(self) -> None:
        self.idea_misheard()
        self.assertTrue({"claim-source", "similar"} <= self.codes())

    def test_misheard_idea_on_a_card_only(self) -> None:
        self.cards[-2][0] = "花开便起程"
        self.assertIn("similar", self.codes())

    def test_all_four_at_once(self) -> None:
        self.title_from_our_angle()
        self.title_over_another_building()
        self.acronym_missing_a_letter()
        self.idea_misheard()
        with mock.patch.object(visit_check, "capture_time", return_value=self.BEFORE_VISIT):
            codes = self.codes()
        self.assertTrue({"title-source", "shot-time", "acronym", "claim-source"} <= codes, codes)


class TitleAndNames(LedgerCase):
    def test_author_may_choose_the_title(self) -> None:
        self.title_from_our_angle()
        self.ledger["title"]["author_said"] = "片名就用「尝一口蜜」"
        self.assertNotIn("title-source", self.codes())

    def test_one_title_everywhere(self) -> None:
        self.ledger["title"]["appears"]["封面"] = "尝一口蜜"
        self.assertEqual({"title-mismatch"}, self.codes())

    def test_film_file_name(self) -> None:
        film = self.dir / "尝一口蜜-v0.1.mp4"
        film.write_bytes(b"film")
        with mock.patch.object(visit_check.shutil, "which", return_value=None):
            self.assertEqual({"title-mismatch"}, self.codes(video=film))

    def test_idea_needs_more_than_speech(self) -> None:
        self.ledger["claims"][1]["source"] = "guide-steps"
        self.assertIn("claim-source", self.codes())

    def test_idea_filed_as_something_else_is_pointed_out(self) -> None:
        self.ledger["sources"].append(
            {"id": "said", "kind": "spoken", "where": "讲解录音 00:40:02", "text": "我们叫赶花哲学"})
        self.ledger["claims"].append({"text": "赶花哲学", "role": "other", "source": "said"})
        report = self.run_check()
        self.assertEqual([], report.errors)
        self.assertTrue(any("赶花哲学" in note for note in report.notes))

    def test_idea_must_match_word_for_word(self) -> None:
        self.ledger["sources"][0]["text"] = "南坡蜂场 SLOW 花开就启程"
        self.assertIn("claim-text", self.codes())

    def test_misspelt_name_in_subtitles(self) -> None:
        self.assertEqual({"similar"}, self.codes(subs=["欢迎来到南波蜂场"]))

    def test_similar_word_can_be_allowed(self) -> None:
        self.ledger["similar_ok"] = ["南波蜂场"]
        self.assertEqual(set(), self.codes(subs=["南波蜂场是另一家"]))


class Facts(LedgerCase):
    def test_number_must_be_in_the_source(self) -> None:
        self.ledger["claims"][2]["text"] = "一瓶蜜，36 个山头"
        self.replace_line("一瓶蜜，32 个山头", "一瓶蜜，36 个山头")
        self.assertEqual({"claim-number"}, self.codes())

    def test_speech_needs_a_time(self) -> None:
        self.ledger["sources"][2]["where"] = "讲解录音"
        self.assertEqual({"source-clock"}, self.codes())

    def test_written_source_must_open(self) -> None:
        self.ledger["sources"][0].pop("url")
        self.ledger["sources"][0]["file"] = "missing.heic"
        self.assertEqual({"source-file"}, self.codes())

    def test_claim_without_source(self) -> None:
        self.ledger["claims"][3].pop("source")
        self.assertEqual({"no-source"}, self.codes())

    def test_card_line_not_registered(self) -> None:
        self.cards.append(["全国 18 家门店"])
        self.assertEqual({"card"}, self.codes())

    def test_privacy_must_be_looked_at(self) -> None:
        self.ledger["privacy"]["qr"] = ""
        self.assertEqual({"privacy"}, self.codes())


class Shots(LedgerCase):
    def test_title_shot_is_required(self) -> None:
        self.ledger["subject_shots"] = []
        self.assertEqual({"shot-missing"}, self.codes())

    def test_title_shot_needs_a_sign(self) -> None:
        self.ledger["subject_shots"][0]["mark"] = ""
        self.assertEqual({"shot-mark"}, self.codes())

    def test_file_time_beats_typed_time(self) -> None:
        self.title_over_another_building()
        self.ledger["subject_shots"][0]["taken"] = "2026-03-14 10:06"
        with mock.patch.object(visit_check, "capture_time", return_value=dt.datetime(2026, 3, 14, 9, 31)):
            report = self.run_check()
        self.assertEqual(2, len(report.errors))
        self.assertEqual({"shot-time"}, {x["code"] for x in report.errors})

    def test_missing_file_is_reported(self) -> None:
        self.ledger["subject_shots"][0]["file"] = "gone.heic"
        self.assertEqual({"shot-file"}, self.codes())

    def test_host_photo_skips_the_time(self) -> None:
        self.ledger["subject_shots"][0].update(taken="2019-01-01 09:00", provided_by_host=True)
        self.assertEqual(set(), self.codes())


class Acronyms(LedgerCase):
    def test_letters_on_the_same_line(self) -> None:
        self.cards[1] = ["S · 向阳", "L · 土地", "O · 开箱"]
        self.assertEqual({"acronym"}, self.codes())
        self.cards[1] = ["S · 向阳", "L · 土地", "O · 开箱", "W · 等待"]
        self.assertEqual(set(), self.codes())

    def test_one_letter_per_card(self) -> None:
        self.cards[1:2] = [["S", "向阳"], ["L", "土地"], ["O", "开箱"]]
        self.assertEqual({"acronym"}, self.codes())

    def test_ledger_missing_a_part(self) -> None:
        self.ledger["acronyms"][0]["parts"].pop()
        self.assertIn("acronym", self.codes())


class CommandLine(LedgerCase):
    def call(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = visit_check.main(list(argv))
        return code, out.getvalue() + err.getvalue()

    def test_exit_codes(self) -> None:
        example, cards = str(TEMPLATES / "visit.example.json"), str(TEMPLATES / "cards.example.txt")
        self.assertEqual(0, self.call("check", example, "--cards", cards)[0])
        self.assertEqual(1, self.call("check", example)[0])
        broken = self.dir / "broken.json"
        broken.write_text("{", encoding="utf-8")
        self.assertEqual(2, self.call("check", str(broken))[0])
        broken.write_text('{"schema": "other"}', encoding="utf-8")
        self.assertEqual(2, self.call("check", str(broken))[0])

    def test_bad_shapes_are_listed_together(self) -> None:
        bad = self.dir / "bad.json"
        bad.write_text(json.dumps({"schema": visit_check.SCHEMA, "claims": [{"text": "x", "role": "?"}]}),
                       encoding="utf-8")
        code, text = self.call("check", str(bad))
        self.assertEqual(2, code)
        for word in ("host.name", "host.visit", "title.text", "role"):
            self.assertIn(word, text)

    def test_table_lists_every_source(self) -> None:
        code, text = self.call("table", str(TEMPLATES / "visit.example.json"))
        self.assertEqual(0, code)
        for word in ("花开便启程", "讲解录音 00:12:31", "SLOW 的 W：等待", "请你定"):
            self.assertIn(word, text)

    def test_cards_from_json(self) -> None:
        path = self.dir / "film.json"
        path.write_text(json.dumps({"cards": [{"lines": ["南坡蜂场", "SLOW"]}, {"text": "花开便启程"}]}),
                        encoding="utf-8")
        self.assertEqual([["南坡蜂场", "SLOW"], ["花开便启程"]], visit_check.read_cards(path))


OLD = """1
00:00:01,000 --> 00:00:03,000
先看蜂箱

2
00:00:10,000 --> 00:00:12,000
这一段对方想删

3
00:00:20,000 --> 00:00:22,000
最后尝一口
"""
NEW = """1
00:00:03,000 --> 00:00:05,000
先看蜂箱

2
00:00:13,000 --> 00:00:15,000
最后尝一口
"""


class FindMoment(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old, self.new = Path(tmp.name) / "old.srt", Path(tmp.name) / "new.srt"
        self.old.write_text(OLD, encoding="utf-8")
        self.new.write_text(NEW, encoding="utf-8")

    def call(self, at: str, new: bool = True) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = ["--old", str(self.old), "--at", at] + (["--new", str(self.new)] if new else [])
        with redirect_stdout(out), redirect_stderr(err):
            code = find_moment.main(argv)
        return code, out.getvalue() + err.getvalue()

    def test_moved_line(self) -> None:
        code, text = self.call("0:01")
        self.assertEqual(0, code)
        self.assertIn("新版 0:03.0（晚 2.0 秒）", text)

    def test_deleted_line(self) -> None:
        self.assertIn("可能已经删了", self.call("0:10-0:12")[1])

    def test_silent_moment_shows_neighbours(self) -> None:
        text = self.call("0:15")[1]
        self.assertIn("没人说话", text)
        self.assertIn("这一段对方想删", text)
        self.assertIn("最后尝一口", text)

    def test_chinese_clock(self) -> None:
        self.assertEqual((65.0, 72.0), find_moment.parse_range("1分5秒到1分12秒"))
        self.assertEqual((120.0, 120.0), find_moment.parse_range("2分"))
        self.assertEqual((75.0, 75.0), find_moment.parse_range("1:15"))

    def test_bad_clock(self) -> None:
        self.assertEqual(2, self.call("那里")[0])
        self.assertEqual(2, self.call("1:12-1:05")[0])


if __name__ == "__main__":
    unittest.main()
