#!/usr/bin/env python3
"""配音导演各脚本共用的部分：读旁白稿、读写 WAV、响度、停顿、音高与起伏。

usage: voice_lib.py measure WAV [WAV ...] [--json OUT]

measure 给每个文件报：时长、有声时长、句中停顿、音高起伏（半音）、音量起伏（dB）、音高中位数和整体响度。
只是测量，好不好听由人听了定。

旁白稿两种写法：
  JSON  {"lines": [{"id": "n01", "text": "字幕用的原文", "tts": "念法（可选）"}]}；带 "kind" 的只取 "narration"
  TXT   一行一句，空行跳过；行首可以写 "id<Tab>正文"，不写就按顺序编号 L01、L02……
合成用 tts（没有就用 text），字幕和核对用 text。

需要 numpy；scipy 可选，有它按 BS.1770 加 K 计权量响度，没有就退回不计权的 RMS 估算，并在结果里写明。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover - reported at use
    np = None

SR = 48000
HOP = SR // 100  # 10 ms
SPEECH_DB = -45.0  # 低于它算静音（与切句一致）
FLAT_PITCH, FLAT_LOUDNESS = 10.0, 10.0  # 半音、dB：两项都低于才算“平”，只低一项算“偏平”
DRIFT = 4.0  # 半音：同一条旁白里某句的音高中位数离全体超过它，像换了一个人

# BS.1770 在 48 kHz 下的两级 K 计权滤波系数
_B1 = [1.53512485958697, -2.69169618940638, 1.19839281085285]
_A1 = [1.0, -1.69065929318241, 0.73248077421585]
_B2 = [1.0, -2.0, 1.0]
_A2 = [1.0, -1.99004745483398, 0.99007225036621]


def need_numpy():
    if np is None:
        raise SystemExit("需要 numpy：python3 -m pip install numpy")


# ---------- 旁白稿 ----------

def load_script(path, only=None):
    """读旁白稿，返回 [{"id", "text", "reading"}]。only 是要保留的 id 列表。"""
    p = Path(path)
    raw = p.read_text(encoding="utf-8")
    lines = []
    if p.suffix.lower() == ".json":
        d = json.loads(raw)
        items = d["lines"] if isinstance(d, dict) else d
        for i, it in enumerate(items, 1):
            if it.get("kind", "narration") != "narration":
                continue
            text = str(it["text"]).strip()
            lines.append({"id": str(it.get("id") or "L%02d" % i), "text": text,
                          "reading": str(it.get("tts") or text).strip()})
    else:
        n = 0
        for row in raw.splitlines():
            row = row.strip()
            if not row:
                continue
            n += 1
            if "\t" in row:
                lid, text = row.split("\t", 1)
            else:
                lid, text = "L%02d" % n, row
            lines.append({"id": lid.strip(), "text": text.strip(), "reading": text.strip()})
    if only:
        keep = set(only)
        missing = keep - {l["id"] for l in lines}
        if missing:
            raise SystemExit("旁白稿里没有这些 id：%s" % "、".join(sorted(missing)))
        lines = [l for l in lines if l["id"] in keep]
    if not lines:
        raise SystemExit("旁白稿里没有可念的句子：%s" % path)
    for l in lines:
        if "\n" in l["reading"]:
            raise SystemExit("%s 的念法里有换行；一句一行，换行用来分句" % l["id"])
    return lines


def passage_text(lines):
    """整段一次合成时发出去的文字：各句的念法用换行连起来。"""
    return "\n".join(l["reading"] for l in lines)


def spoken_len(text):
    """念出来的字数：汉字、字母和数字，不算标点和空格。"""
    return len(re.sub(r"[^一-鿿A-Za-z0-9]", "", text))


# ---------- WAV ----------

def read_wav(path):
    """读 16 位 PCM WAV，多声道取平均，返回 (float 数组, 采样率)。"""
    need_numpy()
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise SystemExit("%s：只读 16 位 PCM WAV" % path)
        rate, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768
    return x.reshape(-1, ch).mean(axis=1), rate


def read_wav48(path):
    x, rate = read_wav(path)
    if rate != SR:
        raise SystemExit("%s：需要 48 kHz（现在是 %d Hz），先用 ffmpeg 转" % (path, rate))
    return x


def write_wav(path, x, rate=SR):
    need_numpy()
    y = (np.clip(np.asarray(x, dtype=np.float64), -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(y.tobytes())


def to_48k_mono(path, workdir):
    """非 48 kHz 单声道 16 位的音频用 ffmpeg 转一份，返回可读的路径。"""
    p = Path(path)
    if p.suffix.lower() == ".wav":
        try:
            with wave.open(str(p), "rb") as w:
                if w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2:
                    return p
        except wave.Error:
            pass
    if not shutil.which("ffmpeg"):
        raise SystemExit("%s 不是 48 kHz 单声道 16 位 WAV，转换需要 ffmpeg" % p)
    out = Path(workdir) / (p.stem + ".48k.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", str(out)],
                   check=True)
    return out


# ---------- 电平、静音、停顿 ----------

def frame_db(x, hop=HOP):
    need_numpy()
    n = len(x) // hop
    if n == 0:
        return np.array([-120.0])
    f = x[: n * hop].reshape(n, hop)
    return 10 * np.log10((f ** 2).mean(axis=1) + 1e-12)


def runs(mask):
    """mask 里连续为真的段：[(起, 止)]，止不含。"""
    m = np.asarray(mask, dtype=np.int8)
    d = np.diff(np.concatenate([[0], m, [0]]))
    return list(zip(np.where(d == 1)[0].tolist(), np.where(d == -1)[0].tolist()))


def speech_mask(db, thr=SPEECH_DB, min_frames=6):
    """有声帧；短于 60 ms 的有声段当噪声去掉。"""
    loud = np.asarray(db) > thr
    for s, e in runs(loud):
        if e - s < min_frames:
            loud[s:e] = False
    return loud


def pauses(x, thr=SPEECH_DB, min_pause=0.25):
    """句中停顿：第一个有声帧到最后一个有声帧之间、长于 min_pause 秒的静音段。"""
    db = frame_db(x)
    loud = speech_mask(db, thr)
    sp = runs(loud)
    if not sp:
        return {"speech": 0.0, "span": 0.0, "count": 0, "total": 0.0, "longest": 0.0, "at": []}
    first, last = sp[0][0], sp[-1][1]
    q = [(s, e) for s, e in runs(~loud) if s >= first and e <= last and e - s >= int(min_pause * 100)]
    return {"speech": round(sum(e - s for s, e in sp) / 100, 2), "span": round((last - first) / 100, 2), "count": len(q),
            "total": round(sum(e - s for s, e in q) / 100, 2),
            "longest": round(max([e - s for s, e in q] or [0]) / 100, 2),
            "at": [[round(s / 100, 2), round(e / 100, 2)] for s, e in q]}


# ---------- 响度 ----------

def loudness(x, rate=SR):
    """整体响度（LUFS）和量法：有 scipy 时按 BS.1770（K 计权、400 ms 块、绝对与相对门限），否则不计权。"""
    need_numpy()
    if rate != SR:
        raise ValueError("响度只在 48 kHz 下量")
    x = np.asarray(x, dtype=np.float64)
    try:
        from scipy.signal import lfilter
        y = lfilter(_B2, _A2, lfilter(_B1, _A1, x))
        method = "bs1770"
    except ImportError:
        y, method = x, "rms"
    p = y * y
    win, hop = int(0.4 * SR), int(0.1 * SR)
    if len(p) < win:
        z = np.array([p.mean() if len(p) else 0.0])
    else:
        c = np.concatenate([[0.0], np.cumsum(p)])
        ends = np.arange(win, len(p) + 1, hop)
        z = (c[ends] - c[ends - win]) / win
    lz = -0.691 + 10 * np.log10(z + 1e-12)
    z1 = z[lz > -70]
    if not len(z1):
        return -70.0, method
    rel = -0.691 + 10 * np.log10(z1.mean()) - 10
    z2 = z1[(-0.691 + 10 * np.log10(z1 + 1e-12)) > rel]
    return round(float(-0.691 + 10 * np.log10(z2.mean())), 2), method


def match_loudness(x, target, rate=SR):
    """把整段调到目标响度，返回 (调整后的音频, 增益 dB, 量法)。整段只用一个增益。"""
    now, method = loudness(x, rate)
    gain = target - now
    y = np.asarray(x) * 10 ** (gain / 20)
    peak = float(np.abs(y).max()) if len(y) else 0.0
    if peak > 0.98:  # 不削波：增益让峰值停在 -0.2 dBFS
        y = y * (0.977 / peak)
        gain -= 20 * np.log10(peak / 0.977)
    return y, round(float(gain), 2), method


def peak_db(x):
    return round(float(20 * np.log10(np.abs(x).max() + 1e-9)), 1)


# ---------- 音高与起伏 ----------

def liveliness(x, rate):
    """有声帧的音高（半音）和音量（dB）各动了多少，第 10 到第 90 百分位。

    返回 pitch（半音跨度）、loudness（dB 跨度）、median_hz、seconds、flat（两项都低于门槛）、
    marginal（只有一项低于门槛）。
    音高用自相关，60–420 Hz；更短周期几乎一样好时取它，免得错低一个八度。
    """
    need_numpy()
    step = max(1, rate // 16000)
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
        for d in (3, 2):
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
    return {"pitch": round(span, 1), "loudness": round(dyn, 1), "median_hz": round(float(np.median(pitch)), 1),
            "seconds": round(len(x) / rate, 2), "flat": span < FLAT_PITCH and dyn < FLAT_LOUDNESS,
            "marginal": (span < FLAT_PITCH) != (dyn < FLAT_LOUDNESS)}


def semitones(a_hz, b_hz):
    return round(12 * float(np.log2(a_hz / b_hz)), 2)


def measure(path):
    x, rate = read_wav(path)
    out = {"file": Path(path).name, "dur": round(len(x) / rate, 2)}
    try:
        out.update(liveliness(x, rate))
    except ValueError as e:
        out["error"] = str(e)
    if rate == SR:
        out["pauses"] = pauses(x)
        out["lufs"], out["lufs_method"] = loudness(x)
    out["peak_db"] = peak_db(x)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure", help="测量 WAV 的停顿、音高、起伏与响度")
    m.add_argument("wav", nargs="+")
    m.add_argument("--json", help="结果写成 JSON")
    a = ap.parse_args(argv)
    need_numpy()
    res = [measure(p) for p in a.wav]
    for r in res:
        if "error" in r:
            print("%-32s %6.2f s  %s" % (r["file"][:32], r["dur"], r["error"]))
            continue
        pz = r.get("pauses", {})
        print("%-32s %6.2f s  音高起伏 %4.1f 半音  音量起伏 %4.1f dB  中位 %5.1f Hz  停顿 %s 次  %s LUFS  %s" % (
            r["file"][:32], r["dur"], r["pitch"], r["loudness"], r["median_hz"], pz.get("count", "-"),
            r.get("lufs", "-"), "平" if r["flat"] else ("偏平" if r["marginal"] else "有起伏")))
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
