"""测试用的合成信号：带谐波的“嗓音”，音高和音量可以按正弦慢慢起伏。不含任何真人录音。"""
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

SR = 48000


def voiced(f0, seconds, pitch_st=0.0, level_db=0.0, amp=0.2, rate=SR):
    """f0 赫兹的嗓音；pitch_st、level_db 是音高（半音）和音量（dB）起伏的峰峰值。"""
    t = np.arange(int(seconds * rate)) / rate
    st = pitch_st / 2 * np.sin(2 * np.pi * 0.5 * t)
    phase = 2 * np.pi * np.cumsum(f0 * 2 ** (st / 12)) / rate
    x = sum(np.sin(k * phase) / k for k in range(1, 6))
    env = 10 ** ((level_db / 2 * np.sin(2 * np.pi * 0.75 * t)) / 20)
    return amp * x / np.abs(x).max() * env


def silence(seconds, rate=SR):
    return np.zeros(int(seconds * rate))


def write(path, x, rate=SR):
    y = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(y.tobytes())
    return path
