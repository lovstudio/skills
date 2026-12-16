"""Sound for the cinematic cut: synthesized cue effects, placed narration, a music bed and the mix.

Effects are short event sounds built from sines, noise and envelopes (scan, ticks, pulse pings,
zoom whooshes, a riser into the reveal impact, UI blips), sent through one small reverb. Music is
never synthesized here: pass an existing or AI-generated track. The bed is aligned so its biggest
energy rise lands on the reveal impact when the track allows it, ducked under narration, and the
master is loudness-normalised for short-video platforms.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 48000


def read_audio(path: Path, channels=2) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", str(channels), "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, channels).copy()


def env_exp(n, tau):
    return np.exp(-np.arange(n) / (tau * SR))


def noise(n, seed):
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32)


def sweep_filter(x, f0, f1, kind="lowpass", block=1024):
    """Time-varying Butterworth filter (cutoff glides from f0 to f1), processed in blocks."""
    out = np.empty_like(x)
    zi = None
    nb = max(1, len(x) // block + 1)
    for b in range(nb):
        seg = x[b * block:(b + 1) * block]
        if not len(seg):
            break
        f = f0 * (f1 / f0) ** (b / max(1, nb - 1))
        sos = butter(2, min(f, SR / 2 * 0.95), kind, fs=SR, output="sos")
        if zi is None:
            zi = np.zeros((sos.shape[0], 2))
        out[b * block:b * block + len(seg)], zi = sosfilt(sos, seg, zi=zi)
    return out


def tone(freq, dur, tau, partials=((1, 1.0),)):
    t = np.arange(int(dur * SR)) / SR
    y = sum(a * np.sin(2 * np.pi * freq * m * t) * np.exp(-t / (tau / m ** 0.5)) for m, a in partials)
    return y.astype(np.float32)


def fade(y, a=0.005, b=0.02):
    n = len(y)
    na, nb = int(a * SR), int(b * SR)
    y[:na] *= np.linspace(0, 1, na)
    y[n - nb:] *= np.linspace(1, 0, nb)
    return y


def sfx(kind, value, seed):
    if kind == "whoosh":
        d = 1.1 * value
        y = sweep_filter(noise(int(d * SR), seed), 300, 6000, "lowpass") * np.hanning(int(d * SR)) ** 1.5
        return 0.35 * y
    if kind == "scan":
        d = float(value)
        t = np.arange(int(d * SR)) / SR
        hum = 0.5 * np.sin(2 * np.pi * 110 * t) + 0.25 * np.sin(2 * np.pi * 220.5 * t)
        air = sweep_filter(noise(len(t), seed), 2000, 9000, "highpass") * 0.25
        return 0.12 * (hum + air) * np.sin(np.pi * t / d) ** 2
    if kind == "spawn":
        d = 0.35
        t = np.arange(int(d * SR)) / SR
        f = 300 + 700 * (1 - np.exp(-t / 0.03))
        return fade(0.35 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.08))
    if kind == "stage":
        k = int(value)
        bell = tone(2300 + 90 * k, 0.6, 0.12, ((1, 1.0), (2.76, 0.35), (5.4, 0.15)))
        click = sweep_filter(noise(int(0.012 * SR), seed), 3000, 3000, "highpass") * env_exp(int(0.012 * SR), 0.003)
        y = bell * 0.16
        y[:len(click)] += 0.25 * click
        return fade(y)
    if kind == "roll":
        y = np.zeros(int(0.5 * SR), np.float32)
        for i, t in enumerate(np.cumsum([0.0, 0.09, 0.08, 0.07, 0.06, 0.05, 0.045])):
            c = tone(3200 + 140 * i, 0.03, 0.006) * 0.12
            s = int(t * SR)
            y[s:s + len(c)] += c[:len(y) - s]
        return y
    if kind in ("zoom_in", "zoom_out"):
        d = 0.9
        up = kind == "zoom_in"
        y = sweep_filter(noise(int(d * SR), seed), *((400, 5000) if up else (5000, 400)), "lowpass")
        shape = np.linspace(0, 1, len(y)) ** 2 if up else np.linspace(1, 0, len(y)) ** 2
        t = np.arange(len(y)) / SR
        sub = np.sin(2 * np.pi * (45 if up else 55) * t) * 0.6
        return 0.3 * (y + sub) * shape * np.hanning(len(y)) ** 0.3
    if kind == "riser":
        d = float(value)
        n = int(d * SR)
        t = np.arange(n) / SR
        swell = (t / d) ** 3
        hiss = sweep_filter(noise(n, seed), 250, 9000, "lowpass")
        f = 180 * (4.0 ** (t / d))
        whine = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.35
        y = 0.35 * (hiss + whine) * swell
        y[-int(0.04 * SR):] *= np.linspace(1, 0, int(0.04 * SR))
        return y
    if kind == "impact":
        d = 2.6
        n = int(d * SR)
        t = np.arange(n) / SR
        f = 34 + 46 * np.exp(-t / 0.12)
        boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.9)
        crack = sweep_filter(noise(n, seed), 9000, 900, "lowpass") * np.exp(-t / 0.18)
        shimmer = tone(1318.5, d, 1.6, ((1, 0.5), (1.5, 0.35), (2.0, 0.3), (3.0, 0.2))) * (1 - np.exp(-t / 0.05))
        return fade(0.9 * boom + 0.45 * crack + 0.07 * shimmer, a=0.002, b=0.3)
    if kind == "blip":
        i = int(value)
        return fade(tone(880 * 2 ** (i * 2 / 12), 0.25, 0.06, ((1, 1.0), (2, 0.3))) * 0.18)
    raise ValueError(kind)


def reverb(x, seconds=0.9, mix=0.22, seed=7):
    n = int(seconds * SR)
    ir = noise(n, seed) * env_exp(n, seconds / 5)
    ir /= np.sqrt((ir ** 2).sum())
    wet = fftconvolve(x, ir)[:len(x)]
    return (1 - mix) * x + mix * wet


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)


def suggest_drop(path: Path, lo=0.35, hi=0.85):
    """Time (s) of the track's main drop: the largest level step between 0.6 s windows inside [lo, hi] of the track
    that lands within 6 dB of its loud sections. A swell out of silence that stays quiet is skipped."""
    x = read_audio(path, 1)[:, 0]
    hop = SR // 10
    db = np.array([20 * np.log10(np.sqrt(np.mean(x[i:i + hop] ** 2)) + 1e-7) for i in range(0, len(x) - hop, hop)])
    loud = np.percentile(db, 95)
    best, best_t = 0.0, None
    for i in range(max(6, int(lo * len(db))), min(len(db) - 6, int(hi * len(db)))):
        step = db[i:i + 6].mean() - db[i - 6:i].mean()
        if step > best and db[i:i + 6].max() > loud - 6:
            best, best_t = step, i * 0.1
    return (round(best_t, 2) if best_t is not None else None), round(float(best), 1), round(len(x) / SR, 2)


def build_mix(out: Path, *, duration, cues, narration, music: Path | None, impact_t, music_offset=0.0,
              report: Path | None = None):
    n = int(duration * SR)
    fx = np.zeros(n, np.float32)
    for i, (t, kind, value) in enumerate(cues):
        y = sfx(kind, value, seed=1000 + i)
        s = int(t * SR)
        if kind == "riser":
            s = int(impact_t * SR) - len(y)  # riser ends exactly on the impact
        if s >= n:
            continue
        s0 = max(0, s)
        y = y[s0 - s:]
        fx[s0:s0 + len(y)] += y[:n - s0]
    fx = reverb(fx)

    voice = np.zeros(n, np.float32)
    for ln in narration:
        y = read_audio(ln["wav"], 1)[:, 0]
        y *= 10 ** ((-18 - rms_db(y)) / 20)
        s = int(ln["start"] * SR)
        voice[s:s + len(y)] += y[:n - s]

    bed = np.zeros((n, 2), np.float32)
    info = {"music": str(music) if music else None}
    if music:
        track = read_audio(music, 2)
        off = max(0.0, music_offset)
        seg = track[int(off * SR):int(off * SR) + n]
        bed[:len(seg)] = seg
        tail = int(2.0 * SR)
        bed[n - tail:] *= np.linspace(1, 0, tail)[:, None] ** 1.5
        bed[:int(0.3 * SR)] *= np.linspace(0, 1, int(0.3 * SR))[:, None]
        bed *= 10 ** ((-22 - rms_db(bed.mean(1))) / 20)
        info.update(offset_seconds=round(off, 2), track_seconds=round(len(track) / SR, 2))

    # Duck music and effects under each line by at least 9 dB, more where they are loud, so the
    # line sits 12 dB over everything else; 150 ms attack, 450 ms release.
    fx *= 0.8
    rest = bed.mean(1) + fx
    hop = SR // 100
    target = np.zeros(n // hop + 1)
    for ln in narration:
        a, b = int(ln["start"] * SR), int(ln["end"] * SR)
        need = rms_db(voice[a:b]) - 12 - rms_db(rest[a:b])
        lo = max(0, a - SR // 4)  # duck 250 ms ahead so the first syllable is already clear
        target[lo // hop:b // hop + 1] = np.minimum(target[lo // hop:b // hop + 1], max(-24.0, min(-9.0, need)))
    g = np.ones_like(target)
    for i in range(1, len(target)):
        tg = 10 ** (target[i] / 20)
        g[i] = g[i - 1] + (tg - g[i - 1]) * (0.067 if tg < g[i - 1] else 0.022)
    g = np.repeat(g, hop)[:n]
    bed *= g[:, None]
    fx *= g

    mix = bed + (voice + fx)[:, None]
    # QC: narration level over everything else inside each line (aim for >= 10 dB)
    rest = bed.mean(1) + fx
    info["voice_over_rest_db"] = [
        round(rms_db(voice[int(ln["start"] * SR):int(ln["end"] * SR)]) - rms_db(rest[int(ln["start"] * SR):int(ln["end"] * SR)]), 1)
        for ln in narration]
    tail_db = [rms_db(mix[i:i + SR // 10].mean(1)) for i in range(0, n - SR // 10, SR // 10)]
    quiet = 0
    for d in reversed(tail_db):
        if d > -50:
            break
        quiet += 1
    info["silent_tail_seconds"] = round(quiet * 0.1, 1)
    raw = out.with_suffix(".raw.wav")
    pcm = np.clip(mix, -1, 1).astype(np.float32)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    str(raw)], input=pcm.tobytes(), check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                    "-ar", str(SR), str(out)], check=True)
    raw.unlink()
    stats = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(out), "-af", "ebur128=peak=true", "-f", "null", "-"],
                           capture_output=True, text=True).stderr
    summary = stats[stats.rfind("Summary:"):]
    info["loudness_summary"] = " ".join(summary.split())[:300]
    if report:
        report.write_text(json.dumps(info, ensure_ascii=False, indent=2))
    return info
