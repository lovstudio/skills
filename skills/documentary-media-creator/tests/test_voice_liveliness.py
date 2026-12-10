import importlib.util
import unittest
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


@unittest.skipIf(np is None, "numpy is not installed")
class VoiceLiveliness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("voice_liveliness", SCRIPT)
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def test_flat_reading_is_flagged(self):
        self.assertTrue(self.m.measure(tone(6, 6), 48000)["flat"])

    def test_flat_in_one_respect_is_enough(self):
        self.assertTrue(self.m.measure(tone(16, 4), 48000)["flat"])
        self.assertTrue(self.m.measure(tone(4, 18), 48000)["flat"])

    def test_lively_reading_passes(self):
        r = self.m.measure(tone(16, 18), 48000)
        self.assertFalse(r["flat"])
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

    def test_silence_is_refused(self):
        with self.assertRaises(ValueError):
            self.m.measure(np.zeros(48000), 48000)


if __name__ == "__main__":
    unittest.main()
