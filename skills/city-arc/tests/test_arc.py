import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import arc_check


class ArcTests(unittest.TestCase):
    def setUp(self):
        self.p = json.loads((ROOT/"assets/three-shots.json").read_text(encoding="utf-8"))
        self.p["rights"] = "documented"  # Synthetic test state only.
        self.s = self.p["shots"]

    def test_handoffs(self):
        self.assertEqual(arc_check.check(self.p), dict(shots=3, cuts=[50,110], review=[]))

    def test_bad_range(self):
        self.s[1]["at"] = 0
        with self.assertRaisesRegex(ValueError, "increase"):
            arc_check.check(self.p)

    def test_missing_sound_or_name(self):
        for field in ["sound","zh","en","cue","edge"]:
            old = self.s[1].pop(field)
            with self.assertRaisesRegex(ValueError, field):
                arc_check.check(self.p)
            self.s[1][field] = old

    def test_unmeasured_and_shifted(self):
        del self.s[0]["out"]
        self.s[-1]["in"][2] = .75
        warnings = " ".join(arc_check.check(self.p)["review"])
        for problem in ("unmeasured", "mismatch", "slope"):
            self.assertIn(problem, warnings)

    def test_timing_and_clearance(self):
        self.s[-1].update(motion="turn", sync=[136,145])
        self.p.update(rights="pending", frames=160)
        warnings = " ".join(arc_check.check(self.p)["review"])
        for problem in ("rights", "sync", "stabilize", "short ending"):
            self.assertIn(problem, warnings)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_flash(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            video = out/"fixture.mkv"
            # A known frame sequence and a test tone, never production assets.
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                "color=black:s=160x90:r=25:d=8,drawbox=c=white:t=fill:enable='between(n,50,109)',"
                "drawbox=c=black:t=fill:enable='eq(n,63)'",
                "-f","lavfi","-i","sine=frequency=330:duration=8",
                "-c:v","ffv1","-c:a","pcm_s16le",str(video)],check=True)
            report = arc_check.check(self.p)
            arc_check.inspect(video,self.p,report,out,24)
            self.assertEqual(report["jumps"],[50,63,64,110])
            self.assertEqual(len(list(out.glob("cut-*.jpg"))),2)
            self.assertIn("unexpected change at frame 63",report["review"])


if __name__ == "__main__":
    unittest.main()
