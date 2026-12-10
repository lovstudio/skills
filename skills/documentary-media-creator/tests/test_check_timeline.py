"""Tests for scripts/check_timeline.py.

Each negative case starts from the shipped template (a valid chronicle) and
breaks exactly one thing, so a failure names the rule that stopped working.
"""
import argparse
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_timeline  # noqa: E402

TEMPLATE = json.loads((ROOT / "assets" / "timeline.template.json").read_text(encoding="utf-8"))
SCRIPT = ROOT / "scripts" / "check_timeline.py"


def run(timeline, **flags):
    args = argparse.Namespace(forbid_black_cards=False, min_real_share=0.7, min_duration=90.0, max_duration=330.0)
    for key, value in flags.items():
        setattr(args, key, value)
    return check_timeline.check(timeline, args)


def codes(items):
    return {item["code"] for item in items}


def fresh():
    return copy.deepcopy(TEMPLATE)


def by_id(items, ident):
    return next(item for item in items if item["id"] == ident)


def portrait():
    """A small valid portrait: hook, wound, abyss, turn, climb, peak, coda."""
    return {
        "schema": "documentary-timeline/v1", "archetype": "portrait", "voice_mode": "narration-led",
        "status": "draft", "duration_s": 120.0, "premise": "p",
        "topic_gate": {"recognition": "r", "why_now": "w", "audience_question": "q", "iconic_moments": 3, "new_fact": "n"},
        "beats": [
            {"id": "b1", "role": "hook", "start": 0, "end": 10, "intensity": 6},
            {"id": "b2", "role": "wound", "start": 10, "end": 30, "intensity": 4, "direction": "down"},
            {"id": "b3", "role": "abyss", "start": 30, "end": 50, "intensity": 2, "direction": "down"},
            {"id": "b4", "role": "turn", "start": 50, "end": 58, "intensity": 5},
            {"id": "b5", "role": "climb", "start": 58, "end": 80, "intensity": 7, "direction": "up"},
            {"id": "b6", "role": "peak", "start": 80, "end": 104, "intensity": 10, "direction": "up"},
            {"id": "b7", "role": "coda", "start": 104, "end": 120, "intensity": 4},
        ],
        "voice": [
            {"id": "q1", "kind": "own-words", "start": 0.5, "end": 8, "source": "S1", "text": "原话一", "iconic": True},
            {"id": "n1", "kind": "narration", "start": 12, "end": 16, "text": "他在这一年离开了这家公司，没有带走任何东西。"},
            {"id": "q2", "kind": "own-words", "start": 52, "end": 57, "source": "S1", "text": "原话二", "iconic": True},
            {"id": "q3", "kind": "commentary", "start": 84, "end": 96, "source": "S1", "text": "原话三", "iconic": True},
            {"id": "q4", "kind": "own-words", "start": 106, "end": 114, "source": "S1", "text": "原话四"},
        ],
        "music": [{"id": "m1", "source": "M1", "start": 0, "end": 120}],
        "shots": [{"id": "c1", "source": "S1", "start": 0, "end": 120, "kind": "footage"}],
        "titles": [],
        "sources": [
            {"id": "S1", "kind": "own-footage", "rights": "owned", "origin": "o", "verified": True},
            {"id": "M1", "kind": "music", "rights": "licensed", "origin": "o"},
        ],
        "claims": [],
    }


class Baseline(unittest.TestCase):
    def test_template_is_valid_and_quiet(self):
        result = run(fresh())
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["status"], "draft")
        self.assertEqual(result["metrics"]["music.segments"], 2)
        self.assertGreater(result["metrics"]["footage.real_share"], 0.85)
        self.assertEqual(result["metrics"]["iconic.count"], 3)
        self.assertEqual(result["metrics"]["gate.passed"], 5)

    def test_portrait_fixture_is_valid(self):
        result = run(portrait())
        self.assertTrue(result["valid"], result["errors"])
        self.assertNotIn("arc.no-dip", codes(result["warnings"]))


class Opening(unittest.TestCase):
    def test_title_before_hook_is_an_error(self):
        tl = fresh()
        beats = tl["beats"]
        by_id(beats, "b2").update(start=0.0, end=4.0)
        by_id(beats, "b1").update(start=4.0, end=13.0)
        self.assertIn("hook.title-first", codes(run(tl)["errors"]))

    def test_title_first_is_only_a_warning_when_the_author_chose_it(self):
        tl = fresh()
        tl["title_position"] = "opening"
        by_id(tl["beats"], "b2").update(start=0.0, end=4.0)
        by_id(tl["beats"], "b1").update(start=4.0, end=13.0)
        result = run(tl)
        self.assertNotIn("hook.title-first", codes(result["errors"]))
        self.assertIn("hook.title-first", codes(result["warnings"]))

    def test_first_beat_must_be_the_hook(self):
        tl = fresh()
        by_id(tl["beats"], "b1")["role"] = "setup"
        self.assertIn("hook.first", codes(run(tl)["errors"]))

    def test_hook_opens_on_real_picture(self):
        tl = fresh()
        by_id(tl["shots"], "c01").update(kind="card", source="G01")
        self.assertIn("hook.picture", codes(run(tl)["errors"]))

    def test_hook_without_voice_or_text_in_three_seconds(self):
        tl = fresh()
        by_id(tl["voice"], "q01").update(start=4.0)
        tl["titles"] = [t for t in tl["titles"] if t["id"] != "t01"]
        self.assertIn("hook.line", codes(run(tl)["warnings"]))

    def test_long_hook_and_long_title(self):
        tl = fresh()
        by_id(tl["beats"], "b1")["end"] = 2.0
        tl["beats"] = [b for b in tl["beats"] if b["id"] not in ("b2", "b3")]
        by_id(tl["beats"], "b1")["end"] = 22.0
        self.assertIn("hook.length", codes(run(tl)["warnings"]))
        tl = fresh()
        by_id(tl["beats"], "b1")["end"] = 6.0
        by_id(tl["beats"], "b2")["start"] = 6.0
        self.assertIn("title.length", codes(run(tl)["warnings"]))


class Picture(unittest.TestCase):
    def test_mostly_graphics_is_not_a_documentary(self):
        tl = fresh()
        by_id(tl["shots"], "c03").update(kind="graphic", source="G01")
        by_id(tl["shots"], "c04").update(kind="graphic", source="G01")
        result = run(tl)
        self.assertIn("footage.share", codes(result["errors"]))
        self.assertLess(result["metrics"]["footage.real_share"], 0.5)

    def test_real_share_between_half_and_threshold_warns(self):
        tl = fresh()
        by_id(tl["shots"], "c04").update(kind="graphic", source="G01")
        result = run(tl)
        self.assertNotIn("footage.share", codes(result["errors"]))
        self.assertIn("footage.share", codes(result["warnings"]))

    def test_black_cards_warn_and_fail_under_the_flag(self):
        tl = fresh()
        tl["titles"].append({"id": "t09", "kind": "date-card", "start": 22.0, "end": 24.0, "text": "2001 年", "over": "black"})
        self.assertIn("fragment.black-cards", codes(run(tl)["warnings"]))
        self.assertIn("fragment.black-cards", codes(run(tl, forbid_black_cards=True)["errors"]))

    def test_the_turn_card_is_the_one_allowed_black_card(self):
        tl = fresh()
        tl["titles"].append({"id": "t09", "kind": "turn-card", "start": 108.0, "end": 111.0, "text": "直到", "over": "black"})
        result = run(tl, forbid_black_cards=True)
        self.assertNotIn("fragment.black-cards", codes(result["errors"]))

    def test_unknown_source_and_missing_source(self):
        tl = fresh()
        by_id(tl["shots"], "c03")["source"] = "S99"
        self.assertIn("footage.unknown-source", codes(run(tl)["errors"]))
        tl = fresh()
        del by_id(tl["shots"], "c03")["source"]
        self.assertIn("footage.unknown-source", codes(run(tl)["errors"]))

    def test_long_caption(self):
        tl = fresh()
        tl["titles"].append({"id": "t09", "kind": "caption", "start": 30.0, "end": 36.0, "over": "picture",
                             "text": "参议院司法委员会与商务科学和运输委员会举行的联合听证会现场画面记录"})
        self.assertIn("text.caption-long", codes(run(tl)["warnings"]))


class Music(unittest.TestCase):
    def test_three_segments(self):
        tl = fresh()
        tl["sources"].append({"id": "M03", "kind": "music", "rights": "licensed", "origin": "o"})
        by_id(tl["music"], "m2")["end"] = 150.0
        tl["music"].append({"id": "m3", "source": "M03", "start": 150.0, "end": 180.0})
        self.assertIn("music.count", codes(run(tl)["errors"]))

    def test_same_song_mounted_twice(self):
        tl = fresh()
        by_id(tl["music"], "m2")["source"] = "M01"
        self.assertIn("music.remount", codes(run(tl)["errors"]))

    def test_song_change_away_from_the_turn(self):
        tl = fresh()
        by_id(tl["music"], "m1")["end"] = 60.0
        by_id(tl["music"], "m2")["start"] = 66.0
        found = codes(run(tl)["warnings"])
        self.assertIn("music.change-off-turn", found)
        self.assertIn("music.gap", found)

    def test_polarity_against_the_beat(self):
        tl = fresh()
        by_id(tl["music"], "m1")["polarity"] = "up"
        self.assertIn("polarity.mismatch", codes(run(tl)["warnings"]))


class Voice(unittest.TestCase):
    def test_narration_over_recorded_speech(self):
        tl = fresh()
        tl["voice"].append({"id": "n02", "kind": "narration", "start": 36.0, "end": 40.0, "text": "这一年他第一次坐到了这张桌子后面。"})
        self.assertIn("voice.overlap", codes(run(tl)["errors"]))

    def test_no_narration_mode_rejects_narration(self):
        tl = fresh()
        tl["voice_mode"] = "no-narration"
        self.assertIn("voice.narration-share", codes(run(tl)["errors"]))

    def test_own_words_led_with_mostly_narration(self):
        tl = fresh()
        for ident in ("q02", "q03"):
            item = by_id(tl["voice"], ident)
            item.update(kind="narration", text="这一段改成旁白来讲，讲的是当年发生的那件事情的经过和后来的结果。")
            item.pop("source")
        self.assertIn("voice.narration-share", codes(run(tl)["warnings"]))

    def test_recorded_voice_needs_a_source_and_a_subtitle(self):
        tl = fresh()
        del by_id(tl["voice"], "q02")["source"]
        self.assertIn("voice.source", codes(run(tl)["errors"]))
        tl = fresh()
        del by_id(tl["voice"], "q02")["subtitle"]
        self.assertIn("voice.subtitle", codes(run(tl)["warnings"]))

    def test_spliced_and_fewer_than_three_iconic(self):
        tl = fresh()
        by_id(tl["voice"], "q02")["spliced"] = True
        by_id(tl["voice"], "q03")["iconic"] = False
        found = codes(run(tl)["warnings"])
        self.assertIn("voice.spliced", found)
        self.assertIn("iconic.count", found)

    def test_narration_pace(self):
        tl = fresh()
        by_id(tl["voice"], "n01")["end"] = 21.9
        self.assertIn("voice.pace", codes(run(tl)["warnings"]))

    def test_peak_buried_under_narration(self):
        tl = portrait()
        tl["voice"] = [v for v in tl["voice"] if v["id"] != "q3"]
        tl["voice"].append({"id": "n9", "kind": "narration", "start": 82, "end": 100,
                            "text": "这一段本该留给现场的声音，却被旁白从头讲到了尾，一句接着一句没有停下来过，直到这场比赛结束为止都是这样。"})
        self.assertIn("voice.over-peak", codes(run(tl)["warnings"]))


class Facts(unittest.TestCase):
    def test_disputed_claim_cannot_be_narrated(self):
        tl = fresh()
        by_id(tl["claims"], "C01")["status"] = "disputed"
        self.assertIn("claims.disputed", codes(run(tl)["errors"]))

    def test_single_source_and_unknown_claims(self):
        tl = fresh()
        by_id(tl["claims"], "C01")["status"] = "single-source"
        self.assertIn("claims.single-source", codes(run(tl)["warnings"]))
        tl = fresh()
        by_id(tl["voice"], "n01")["claims"] = ["C77"]
        self.assertIn("claims.unknown", codes(run(tl)["errors"]))

    def test_number_in_narration_without_a_claim(self):
        tl = fresh()
        by_id(tl["voice"], "n01")["claims"] = []
        self.assertIn("claims.missing", codes(run(tl)["warnings"]))


class Rights(unittest.TestCase):
    def test_uncleared_footage_caps_the_status_at_review(self):
        tl = fresh()
        tl["status"] = "publishable"
        by_id(tl["sources"], "S01")["rights"] = "risk-accepted"
        result = run(tl)
        self.assertIn("rights.status", codes(result["errors"]))
        self.assertEqual(result["status"], "review")

    def test_review_with_uncleared_footage_is_valid_but_flagged(self):
        tl = fresh()
        tl["status"] = "review"
        by_id(tl["sources"], "S02")["rights"] = "unclear"
        result = run(tl)
        self.assertTrue(result["valid"], result["errors"])
        self.assertIn("rights.review-only", codes(result["warnings"]))

    def test_unverified_recording(self):
        tl = fresh()
        by_id(tl["sources"], "S02")["verified"] = False
        self.assertIn("voice.unverified", codes(run(tl)["warnings"]))


class Structure(unittest.TestCase):
    def test_chronicle_needs_three_rounds(self):
        tl = fresh()
        by_id(tl["beats"], "b6")["role"] = "montage"
        self.assertIn("structure.rounds", codes(run(tl)["errors"]))

    def test_required_roles(self):
        tl = fresh()
        by_id(tl["beats"], "b9")["role"] = "montage"
        self.assertIn("structure.required-role", codes(run(tl)["errors"]))
        tl = portrait()
        by_id(tl["beats"], "b6")["role"] = "climb"
        self.assertIn("structure.required-role", codes(run(tl)["errors"]))

    def test_role_from_the_other_archetype(self):
        tl = fresh()
        by_id(tl["beats"], "b8")["role"] = "abyss"
        self.assertIn("structure.role", codes(run(tl)["errors"]))

    def test_rounds_out_of_date_order(self):
        tl = fresh()
        by_id(tl["beats"], "b5")["date"] = "1999-05-01"
        self.assertIn("structure.order", codes(run(tl)["errors"]))
        tl["order"] = "thematic"
        self.assertNotIn("structure.order", codes(run(tl)["errors"]))

    def test_turn_needs_two_rounds_before_it(self):
        tl = fresh()
        by_id(tl["beats"], "b5")["role"] = "setup"
        by_id(tl["beats"], "b6")["role"] = "setup"
        tl["beats"].insert(8, {"id": "b8a", "role": "round", "start": 116.0, "end": 128.0, "date": "2016-01-01", "intensity": 6})
        tl["beats"].insert(9, {"id": "b8b", "role": "round", "start": 128.0, "end": 140.0, "date": "2017-01-01", "intensity": 6})
        tl["beats"] = [b for b in tl["beats"] if b["id"] != "b8"]
        self.assertIn("structure.order", codes(run(tl)["errors"]))

    def test_coda_is_the_last_story_beat(self):
        tl = fresh()
        by_id(tl["beats"], "b9")["role"] = "coda"
        by_id(tl["beats"], "b10")["role"] = "payoff"
        self.assertIn("ending.coda-last", codes(run(tl)["errors"]))

    def test_overlapping_beats_and_bad_spans(self):
        tl = fresh()
        by_id(tl["beats"], "b5")["start"] = 40.0
        self.assertIn("structure.beats", codes(run(tl)["errors"]))
        tl = fresh()
        by_id(tl["voice"], "q02")["end"] = 20.0
        self.assertIn("structure.voice", codes(run(tl)["errors"]))

    def test_schema_archetype_and_duration(self):
        tl = fresh()
        tl["schema"] = "motivational-timeline/v1"
        tl["archetype"] = "essay"
        found = codes(run(tl)["errors"])
        self.assertIn("structure.schema", found)
        self.assertIn("structure.archetype", found)
        tl = fresh()
        del tl["duration_s"]
        self.assertIn("structure.duration", codes(run(tl)["errors"]))

    def test_teller_is_one_of_two(self):
        tl = fresh()
        tl["teller"] = "blogger"
        self.assertNotIn("structure.teller", codes(run(tl)["errors"]))
        tl["teller"] = "poet"
        self.assertIn("structure.teller", codes(run(tl)["errors"]))

    def test_too_many_beats_per_minute(self):
        tl = fresh()
        extra = []
        for index in range(8):
            start = 22.0 + index * 3.75
            extra.append({"id": f"x{index}", "role": "round", "start": start, "end": start + 3.75,
                          "date": f"200{index}-01-01", "intensity": 4})
        tl["beats"] = [b for b in tl["beats"] if b["id"] != "b4"] + extra
        found = codes(run(tl)["warnings"])
        self.assertIn("fragment.beats", found)
        self.assertIn("fragment.short-beat", found)

    def test_arc_warnings(self):
        tl = portrait()
        by_id(tl["beats"], "b1")["intensity"] = 10
        by_id(tl["beats"], "b6")["intensity"] = 8
        self.assertIn("arc.early-peak", codes(run(tl)["warnings"]))
        tl = portrait()
        for ident, value in (("b1", 3), ("b2", 4), ("b3", 5), ("b4", 6), ("b5", 7)):
            by_id(tl["beats"], ident)["intensity"] = value
        self.assertIn("arc.no-dip", codes(run(tl)["warnings"]))


class Ending(unittest.TestCase):
    def test_ending_on_a_card_only(self):
        tl = fresh()
        by_id(tl["shots"], "c05")["end"] = 174.0
        tl["shots"] = [s for s in tl["shots"] if s["id"] != "c06"]
        tl["voice"] = [v for v in tl["voice"] if v["id"] != "q04"]
        self.assertIn("ending.card-only", codes(run(tl)["errors"]))

    def test_ending_without_recorded_words(self):
        tl = fresh()
        tl["voice"] = [v for v in tl["voice"] if v["id"] != "q04"]
        result = run(tl)
        self.assertNotIn("ending.card-only", codes(result["errors"]))
        self.assertIn("ending.own-words", codes(result["warnings"]))


class Sensitive(unittest.TestCase):
    def test_recent_death_requires_official_wording(self):
        tl = fresh()
        tl["sensitive"] = {"recent_death": True}
        self.assertIn("sensitive.recent-death", codes(run(tl)["errors"]))
        tl["sensitive"]["official_wording_only"] = True
        self.assertNotIn("sensitive.recent-death", codes(run(tl)["errors"]))

    def test_self_harm_requires_review_and_help_card(self):
        tl = fresh()
        tl["sensitive"] = {"suicide_or_self_harm": True, "safe_messaging_reviewed": True}
        self.assertIn("sensitive.self-harm", codes(run(tl)["errors"]))

    def test_minors_and_ongoing_legal(self):
        tl = fresh()
        tl["sensitive"] = {"minors": True, "ongoing_legal": True}
        found = codes(run(tl)["warnings"])
        self.assertIn("sensitive.minors", found)
        self.assertIn("sensitive.legal", found)


class Gate(unittest.TestCase):
    def test_topic_gate_below_four(self):
        tl = fresh()
        tl["topic_gate"].update(why_now="", iconic_moments=2)
        self.assertIn("gate.topic", codes(run(tl)["warnings"]))

    def test_missing_gate_premise_and_length(self):
        tl = fresh()
        del tl["topic_gate"]
        del tl["premise"]
        found = codes(run(tl, max_duration=120.0)["warnings"])
        self.assertIn("gate.topic", found)
        self.assertIn("gate.premise", found)
        self.assertIn("duration.range", found)


class RealCase(unittest.TestCase):
    """The published portrait film re-checked under these rules."""

    def test_published_film_fails_on_title_before_hook(self):
        path = ROOT / "cases" / "why-buffett-recheck" / "timeline.json"
        result = run(json.loads(path.read_text(encoding="utf-8")))
        self.assertFalse(result["valid"])
        self.assertEqual(codes(result["errors"]), {"hook.title-first"})
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["metrics"]["music.segments"], 1)
        self.assertAlmostEqual(result["metrics"]["footage.real_share"], 0.66, delta=0.02)
        self.assertIn("ending.own-words", codes(result["warnings"]))


class CommandLine(unittest.TestCase):
    def call(self, *argv):
        return subprocess.run([sys.executable, str(SCRIPT), *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_exit_codes(self):
        self.assertEqual(self.call(str(ROOT / "assets" / "timeline.template.json")).returncode, 0)
        self.assertEqual(self.call(str(ROOT / "cases" / "why-buffett-recheck" / "timeline.json")).returncode, 1)
        self.assertEqual(self.call(str(ROOT / "nope.json")).returncode, 2)

    def test_output_is_one_json_document(self):
        proc = self.call(str(ROOT / "assets" / "timeline.template.json"))
        report = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(report["schema"], "documentary-timeline-check/v1")
        self.assertIn("未经人审", report["note"])


if __name__ == "__main__":
    unittest.main()
