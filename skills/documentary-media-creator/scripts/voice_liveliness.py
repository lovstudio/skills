#!/usr/bin/env python3
"""量一段旁白有多平：音高和音量各动了多少。平的声音听起来像机器念的。

usage: voice_liveliness.py WAV [WAV ...] [--same-voice] [--json OUT]

输入 16 位 PCM 的 WAV，采样率 16 kHz 以上，旁白单独一轨，不带音乐。每个文件报两个数：
  pitch     有声帧的音高，第 10 到第 90 百分位相差几个半音
  loudness  有声帧的音量，第 10 到第 90 百分位相差几 dB
两项都低于 10（10 个半音、10 dB）标 flat，不进候选；只低一项标 marginal（偏平），照常送听，听时留意。
只看一项会误伤：作者认过的一个声音，在一段 13 秒的试听上量出 9.5 个半音、11.3 dB。
量得过只说明不平，好不好听由作者听。这个判法和配音导演（lov-voice-director）一致。

--same-voice  这几个文件是同一条旁白切出来的各句：每句的音高中位数离全体的中位数差 4 个半音以上，标 drift。
              单句只有两三秒，平不平量不准，这时只查漂移，不给单句标 flat；平不平拿整段旁白量。
              一次合成的旁白，各句大多在全体的 2 个半音以内，加重语气的一两句会高出 3 个多半音；中途换了语气指令
              的那段差出 8 个半音，听着像换了一个人。分几次合成带来的 2 到 3 个半音的漂移，这道检查抓不住，
              只能靠一次合成来避免。标了 drift 的，整段重新合成，不单补那几句。
需要 numpy。
"""
import argparse
import json
import sys
import wave
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

FLAT_PITCH, FLAT_LOUDNESS = 10.0, 10.0  # 半音、dB：两项都低于才标 flat，只低一项标 marginal
DRIFT = 4.0


def read(path):
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getframerate() < 16000:
            raise SystemExit("%s: 需要 16 位、16 kHz 以上的 WAV" % path)
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768
        return x.reshape(-1, w.getnchannels()).mean(axis=1), w.getframerate()


def measure(x, rate):
    step = rate // 16000
    y = x[: len(x) // step * step].reshape(-1, step).mean(axis=1)
    sr = rate / step
    loud = np.abs(y) > 0.01
    if not loud.any():
        raise ValueError("没有声音")
    y = y * 0.12 / np.sqrt((y[loud] ** 2).mean())
    win, hop = int(sr * 0.04), int(sr * 0.01)
    lo, hi = int(sr / 420), int(sr / 60)
    pitch, level = [], []
    for i in range(0, len(y) - win, hop):
        s = y[i: i + win] - y[i: i + win].mean()
        db = 10 * np.log10((s ** 2).mean() + 1e-12)
        if db < -42:
            continue
        ac = np.fft.irfft(np.abs(np.fft.rfft(s, 2 * win)) ** 2)[: hi + 2]
        ac = ac / (ac[0] + 1e-12)
        k = lo + int(np.argmax(ac[lo:hi]))
        for d in (3, 2):  # 几乎一样好的更短周期才是音高，免得错低一个八度
            j = k // d
            if j > lo and ac[max(lo, j - 2): j + 3].max() > 0.9 * ac[k]:
                k = max(lo, j - 2) + int(np.argmax(ac[max(lo, j - 2): j + 3]))
                break
        if ac[k] > 0.5:
            pitch.append(sr / k)
            level.append(db)
    if len(pitch) < 50:
        raise ValueError("能测出音高的不到半秒")
    st = 12 * np.log2(np.array(pitch) / np.median(pitch))
    st = st[np.abs(st) < 14]
    span = float(np.percentile(st, 90) - np.percentile(st, 10))
    dyn = float(np.percentile(level, 90) - np.percentile(level, 10))
    low_pitch, low_loudness = span < FLAT_PITCH, dyn < FLAT_LOUDNESS
    return {"pitch": round(span, 1), "loudness": round(dyn, 1), "median_hz": round(float(np.median(pitch))),
            "seconds": round(len(x) / rate, 1), "flat": low_pitch and low_loudness,
            "marginal": low_pitch != low_loudness}


def drift(results):
    """同一条旁白的各段：音高中位数离全体中位数几个半音，超过 DRIFT 的标 drift。"""
    middle = float(np.median([r["median_hz"] for r in results]))
    for r in results:
        r["drift_st"] = round(12 * float(np.log2(r["median_hz"] / middle)), 1)
        r["drift"] = abs(r["drift_st"]) > DRIFT
    return round(middle)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wav", nargs="+")
    ap.add_argument("--same-voice", action="store_true", help="这些文件是同一条旁白的各句，查有没有哪句像换了一个人")
    ap.add_argument("--json", help="把结果写成 JSON")
    a = ap.parse_args(argv)
    if np is None:
        raise SystemExit("voice_liveliness.py 需要 numpy")
    out = []
    for p in a.wav:
        r = dict(file=Path(p).name, **measure(*read(p)))
        out.append(r)
        if not a.same_voice:
            label = "flat" if r["flat"] else "marginal" if r["marginal"] else "ok"
            print("%-44s 音高 %4.1f 半音  音量 %4.1f dB  %s" % (r["file"][:44], r["pitch"], r["loudness"], label))
    if a.same_voice:
        middle = drift(out)
        for r in out:
            r["flat"] = r["marginal"] = None  # 单句太短，平不平看整段
            print("%-44s 音高中位 %4d Hz  离全体 %+5.1f 半音  %s" % (r["file"][:44], r["median_hz"], r["drift_st"], "drift" if r["drift"] else "ok"))
        bad = [r["file"] for r in out if r["drift"]]
        print("全体中位 %d Hz；%s" % (middle, "差出 %g 个半音以上的 %d 句：%s。整段重新合成" % (DRIFT, len(bad), "、".join(bad)) if bad else "没有哪句像换了一个人"))
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
