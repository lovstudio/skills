import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from _signals import SR, silence, voiced, write
import audition
import voice_check
import voice_lib as vl


class LivelinessTests(unittest.TestCase):
    def test_lively_voice_is_not_flat(self):
        r = vl.liveliness(voiced(140, 4, pitch_st=16, level_db=18), SR)
        self.assertGreater(r["pitch"], vl.FLAT_PITCH)
        self.assertGreater(r["loudness"], vl.FLAT_LOUDNESS)
        self.assertFalse(r["flat"])
        self.assertAlmostEqual(r["median_hz"], 140, delta=6)

    def test_monotone_voice_is_flat(self):
        r = vl.liveliness(voiced(140, 4, pitch_st=1, level_db=2), SR)
        self.assertTrue(r["flat"])

    def test_one_low_measure_is_marginal_not_flat(self):
        r = vl.liveliness(voiced(140, 4, pitch_st=4, level_db=18), SR)
        self.assertLess(r["pitch"], vl.FLAT_PITCH)
        self.assertGreater(r["loudness"], vl.FLAT_LOUDNESS)
        self.assertFalse(r["flat"])
        self.assertTrue(r["marginal"])

    def test_marginal_is_a_note_not_a_finding(self):
        with tempfile.TemporaryDirectory() as d:
            f = str(write(Path(d) / "m.wav", voiced(140, 4, pitch_st=4, level_db=18)))
            res = voice_check.check([f])
        self.assertTrue(res["ok"])
        self.assertEqual([n["code"] for n in res["notes"]], ["marginal"])

    def test_silence_cannot_be_measured(self):
        with self.assertRaises(ValueError):
            vl.liveliness(silence(1), SR)

    def test_pauses_inside_the_reading(self):
        x = np.concatenate([silence(0.3), voiced(150, 1), silence(0.5), voiced(150, 1), silence(0.3)])
        p = vl.pauses(x)
        self.assertEqual(p["count"], 1)
        self.assertAlmostEqual(p["longest"], 0.5, delta=0.03)
        self.assertAlmostEqual(p["span"], 2.5, delta=0.03)


class LoudnessTests(unittest.TestCase):
    def test_match_brings_quiet_and_loud_to_the_target(self):
        for amp in (0.02, 0.3):
            y, gain, method = vl.match_loudness(voiced(160, 3, amp=amp), -19.0)
            now, _ = vl.loudness(y)
            self.assertAlmostEqual(now, -19.0, delta=0.2)
        self.assertIn(method, ("bs1770", "rms"))

    def test_match_never_clips(self):
        y, _, _ = vl.match_loudness(voiced(160, 2, amp=0.5), -3.0)
        self.assertLessEqual(np.abs(y).max(), 0.98)


class DriftTests(unittest.TestCase):
    def files(self, d, hz_list):
        return [str(write(Path(d) / ("n%02d.wav" % i), voiced(hz, 4, pitch_st=14, level_db=16)))
                for i, hz in enumerate(hz_list, 1)]

    def test_one_line_from_another_take_is_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            res = voice_check.check(self.files(d, [146, 150, 142, 97, 148]), same_voice=True)
        drift = [f["file"] for f in res["findings"] if f["code"] == "drift"]
        self.assertEqual(drift, ["n04.wav"])
        self.assertFalse(res["ok"])

    def test_one_pass_reading_is_clean_and_exit_code_zero(self):
        with tempfile.TemporaryDirectory() as d:
            files = self.files(d, [146, 150, 142, 155, 148])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(voice_check.main(files + ["--same-voice"]), 0)

    def test_flagged_run_exits_3_and_writes_json(self):
        with tempfile.TemporaryDirectory() as d:
            files = self.files(d, [146, 150, 97])
            out = Path(d) / "r.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(voice_check.main(files + ["--same-voice", "--json", str(out)]), 3)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["findings"][0]["code"], "drift")

    def test_reference_shift_is_reported_not_judged(self):
        with tempfile.TemporaryDirectory() as d:
            files = self.files(d, [146, 150, 148])
            ref = str(write(Path(d) / "approved.wav", voiced(131, 4, pitch_st=14, level_db=16)))
            res = voice_check.check(files, same_voice=True, reference=ref)
        self.assertGreater(res["reference"]["shift_st"], 1.5)
        self.assertTrue(res["reference"]["listen"])
        self.assertTrue(res["ok"])

    def test_pace_out_of_range_is_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            takes = Path(d) / "takes.json"
            takes.write_text(json.dumps({"lines": {"n01": {"wav": "n01.wav", "cps": 2.1}, "n02": {"wav": "n02.wav", "cps": 4.4},
                                                   "n03": {"wav": "n03.wav", "cps": 7.2}}}), encoding="utf-8")
            f = self.files(d, [150])
            res = voice_check.check(f, takes=str(takes))
            capped = voice_check.check(f, takes=str(takes), max_cps=6.5)
        self.assertEqual([x["code"] for x in res["findings"]], ["pace_low"])
        self.assertEqual(res["notes"], [])
        self.assertEqual([x["code"] for x in capped["notes"]], ["pace_high"])

    def test_same_voice_judges_flatness_on_the_passage_not_the_lines(self):
        with tempfile.TemporaryDirectory() as d:
            short = [str(write(Path(d) / ("s%d.wav" % i), voiced(140, 2, pitch_st=3, level_db=3))) for i in range(3)]
            lively = str(write(Path(d) / "full.wav", voiced(140, 4, pitch_st=14, level_db=16)))
            flat = str(write(Path(d) / "flat.wav", voiced(140, 4, pitch_st=1, level_db=2)))
            ok = voice_check.check(short, same_voice=True, passage=lively)
            bad = voice_check.check(short, same_voice=True, passage=flat)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["notes"], [])
        self.assertTrue(all(f["flat"] is None for f in ok["files"]))
        self.assertEqual([f["code"] for f in bad["findings"]], ["flat"])
        self.assertEqual(bad["findings"][0]["file"], "flat.wav")


class AuditionTests(unittest.TestCase):
    def test_existing_readings_are_matched_and_laid_out_in_order(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "s.txt").write_text("老周的修表铺开了三十年。\n", encoding="utf-8")
            a = write(d / "a.wav", np.concatenate([silence(0.2), voiced(150, 3, pitch_st=14, level_db=16, amp=0.03)]))
            b = write(d / "b.wav", np.concatenate([silence(0.2), voiced(110, 3, pitch_st=1, level_db=2, amp=0.4)]))
            ctx = write(d / "ctx.wav", voiced(200, 1.0, pitch_st=10, level_db=10, amp=0.1))
            with contextlib.redirect_stdout(io.StringIO()):
                rc = audition.main([str(d / "s.txt"), "--from-wav", "甲=%s" % a, "--from-wav", "乙=%s" % b,
                                    "--before", str(ctx), "--out", str(d / "aud")])
            self.assertEqual(rc, 0)
            rep = json.loads((d / "aud" / "audition.json").read_text(encoding="utf-8"))
            names = [v["name"] for v in rep["voices"]]
            self.assertEqual(names, ["甲", "乙"])
            v1, v2 = rep["voices"]
            self.assertAlmostEqual(v1["voice_start"] - v1["start"], 1.6, delta=0.02)
            self.assertAlmostEqual(v2["start"], v1["end"] + 1.5, delta=0.02)
            self.assertTrue(v2["stats"]["flat"])
            self.assertFalse(v1["stats"]["flat"])
            for v in rep["voices"]:
                x = vl.read_wav48(d / "aud" / v["file"])
                seg = x[int((v["voice_start"] - v["start"]) * SR):]
                self.assertAlmostEqual(vl.loudness(seg)[0], -19.0, delta=0.5)
            table = (d / "aud" / "audition.md").read_text(encoding="utf-8")
            self.assertIn("平，先拿掉", table)
            self.assertTrue((d / "aud" / "audition.wav").exists())

    def test_needs_two_voices(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "s.txt").write_text("一句。\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                audition.main([str(Path(d) / "s.txt"), "--voice", "甲=v1", "--out", str(Path(d) / "o"), "--dry-run"])

    def test_dry_run_reports_cost_per_voice(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "s.txt").write_text("一句话十个字的样子啊。\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                audition.main([str(Path(d) / "s.txt"), "--voice", "甲=v1", "--voice", "乙=v2", "--out", str(Path(d) / "o"),
                               "--dry-run", "--price-per-10k-chars", "5", "--instruction", "像朋友聊天"])
            head = json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(head["to_synthesize"], 2)
        self.assertEqual(head["estimate_total"], round(2 * 11 * 5 / 10000, 4))


if __name__ == "__main__":
    unittest.main()
