import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "voice_liveliness.py"


def tone(semitones, decibels, seconds=8, rate=48000, base=130):
    """带泛音的嗡声：音高上下摆 semitones 个半音，音量上下摆 decibels dB。"""
    t = np.arange(seconds * rate) / rate
    f = base * 2 ** (semitones / 2 * np.sin(2 * np.pi * 0.4 * t) / 12)
    phase = 2 * np.pi * np.cumsum(f) / rate
    x = sum(np.sin(h * phase) / h for h in range(1, 6))
    return 0.1 * x * 10 ** (decibels / 2 * np.sin(2 * np.pi * 0.7 * t) / 20)


def write_wav(path, x, rate=48000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


@unittest.skipIf(np is None, "numpy is not installed")
class VoiceLiveliness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("voice_liveliness", SCRIPT)
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def test_flat_reading_is_flagged(self):
        r = self.m.measure(tone(6, 6), 48000)
        self.assertTrue(r["flat"])
        self.assertFalse(r["marginal"])

    def test_one_low_measure_is_marginal_not_flat(self):
        # 只低一项不算平：作者认过的声音，在短的试听段上也会有一项不到 10
        for r in (self.m.measure(tone(16, 4), 48000), self.m.measure(tone(4, 18), 48000)):
            self.assertFalse(r["flat"])
            self.assertTrue(r["marginal"])

    def test_lively_reading_passes(self):
        r = self.m.measure(tone(16, 18), 48000)
        self.assertFalse(r["flat"])
        self.assertFalse(r["marginal"])
        self.assertGreater(r["pitch"], 12)

    def test_one_line_from_another_voice_drifts(self):
        lines = [self.m.measure(tone(12, 12, 3, base=b), 48000) for b in (140, 150, 145, 160, 95)]
        self.m.drift(lines)
        self.assertEqual([r["drift"] for r in lines], [False, False, False, False, True])
        self.assertLess(lines[-1]["drift_st"], -6)

    def test_one_reading_does_not_drift(self):
        # 同一次合成里加重语气的一句，可以高出 3 个多半音
        lines = [self.m.measure(tone(12, 12, 3, base=b), 48000) for b in (140, 150, 135, 145, 178)]
        self.m.drift(lines)
        self.assertFalse(any(r["drift"] for r in lines))

    def test_same_voice_does_not_judge_lines_flat(self):
        # 切开的单句只有几秒，平不平量不准：只查漂移，不给单句标 flat
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, base in enumerate((140, 150, 145)):
                path = Path(d) / ("n%02d.wav" % i)
                write_wav(path, tone(4, 4, 3, base=base))
                paths.append(str(path))
            out = Path(d) / "lines.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.m.main(paths + ["--same-voice", "--json", str(out)])
            rows = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([r["flat"] for r in rows], [None, None, None])
        self.assertEqual([r["marginal"] for r in rows], [None, None, None])
        self.assertFalse(any(r["drift"] for r in rows))

    def test_silence_is_refused(self):
        with self.assertRaises(ValueError):
            self.m.measure(np.zeros(48000), 48000)


if __name__ == "__main__":
    unittest.main()
