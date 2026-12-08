"""Tests for scripts/retro.py and scripts/final_check.py."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import retro  # noqa: E402

RETRO = ROOT / "scripts" / "retro.py"
FINAL = ROOT / "scripts" / "final_check.py"


def call(script, *argv):
    return subprocess.run([sys.executable, str(script), *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class Retro(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ledger = self.dir / "metrics.jsonl"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_add_then_report_uses_the_latest_reading(self):
        base = ["add", "--file", str(self.ledger), "--film", "片甲", "--platform", "bilibili",
                "--published-at", "2026-12-02T20:00:00+08:00"]
        self.assertEqual(call(RETRO, *base, "--views", "100", "--likes", "1", "--read-at", "2026-12-03T20:00:00+08:00").returncode, 0)
        self.assertEqual(call(RETRO, *base, "--views", "150", "--likes", "3", "--read-at", "2026-12-05T20:00:00+08:00").returncode, 0)
        proc = call(RETRO, "report", "--file", str(self.ledger), "--format", "json")
        self.assertEqual(proc.returncode, 0)
        report = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(report["readings"], 2)
        latest = report["latest"][0]
        self.assertEqual(latest["views"], 150)
        self.assertEqual(latest["like_rate"], 0.02)
        self.assertEqual(latest["days_since_publish"], 3.0)
        self.assertEqual(latest["views_per_day"], 50.0)

    def test_report_compares_films_and_filters(self):
        for film, views in (("片甲", "100"), ("片乙", "900")):
            call(RETRO, "add", "--file", str(self.ledger), "--film", film, "--platform", "douyin", "--views", views)
        both = json.loads(call(RETRO, "report", "--file", str(self.ledger), "--format", "json").stdout.decode("utf-8"))
        self.assertEqual([item["film"] for item in both["latest"]], ["片乙", "片甲"])
        one = json.loads(call(RETRO, "report", "--file", str(self.ledger), "--film", "片乙", "--format", "json").stdout.decode("utf-8"))
        self.assertEqual(len(one["latest"]), 1)
        table = call(RETRO, "report", "--file", str(self.ledger)).stdout.decode("utf-8")
        self.assertIn("片乙", table)

    def test_rejects_bad_input(self):
        self.assertEqual(call(RETRO, "add", "--file", str(self.ledger), "--film", "片", "--platform", "p").returncode, 2)
        self.assertEqual(call(RETRO, "add", "--file", str(self.ledger), "--film", "片", "--platform", "p", "--views", "-1").returncode, 2)
        self.assertEqual(call(RETRO, "add", "--file", str(self.ledger), "--film", "片", "--platform", "p", "--views", "1", "--completion", "31").returncode, 2)
        self.assertFalse(self.ledger.exists())
        self.assertEqual(call(RETRO, "report", "--file", str(self.dir / "nope.jsonl")).returncode, 2)

    def test_zero_views_gives_no_rate(self):
        rows = [{"film": "片", "platform": "p", "read_at": "2026-12-08T10:00:00+08:00", "views": 0, "likes": 0}]
        self.assertIsNone(retro.summarize(rows, None)[0]["like_rate"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg and ffprobe are required")
class FinalCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.black_open = cls.dir / "black-open.mp4"
        cls.moving = cls.dir / "moving.mp4"
        common = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
        # One second of black and silence, then six seconds of moving picture with a tone.
        subprocess.run(["ffmpeg", "-y", "-v", "error",
                        "-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=1",
                        "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=6",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=1",
                        "-f", "lavfi", "-i", "sine=f=440:r=48000:d=6",
                        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a][3:a]concat=n=2:v=0:a=1[a]",
                        "-map", "[v]", "-map", "[a]", *common, str(cls.black_open)], check=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error",
                        "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=7",
                        "-f", "lavfi", "-i", "sine=f=440:r=48000:d=7",
                        "-map", "0:v", "-map", "1:a", *common, str(cls.moving)], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def report(self, path, *flags):
        proc = call(FINAL, str(path), *flags)
        return proc, json.loads(proc.stdout.decode("utf-8"))

    def test_black_and_silent_opening_is_reported(self):
        proc, report = self.report(self.black_open)
        self.assertEqual(proc.returncode, 0)
        found = {w["code"] for w in report["warnings"]}
        self.assertIn("opening.black", found)
        self.assertIn("opening.silence", found)
        self.assertEqual(report["schema"], "documentary-final-check/v1")

    def test_moving_picture_opens_clean(self):
        _, report = self.report(self.moving)
        found = {w["code"] for w in report["warnings"]}
        self.assertNotIn("opening.black", found)
        self.assertNotIn("opening.silence", found)
        self.assertAlmostEqual(report["media"]["duration_s"], 7.0, delta=0.3)

    def test_strict_turns_warnings_into_a_failing_exit_code(self):
        proc, _ = self.report(self.black_open, "--strict")
        self.assertEqual(proc.returncode, 1)

    def test_missing_file(self):
        self.assertEqual(call(FINAL, str(self.dir / "nope.mp4")).returncode, 2)


if __name__ == "__main__":
    unittest.main()
