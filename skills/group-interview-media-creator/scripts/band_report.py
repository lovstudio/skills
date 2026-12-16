#!/usr/bin/env python3
"""Level tables for questions an agent cannot settle by ear. Everything here only reads and prints; no project file is written.

  "$PY" scripts/band_report.py cut SOURCE T [--span 0.15] [--project project.json]
  "$PY" scripts/band_report.py share FILE [FILE ...]
  "$PY" scripts/band_report.py phone FILE [--film work/music/film-<tag>.json] [--project project.json]
  "$PY" scripts/band_report.py bars TRACK --bpm B --phase P [--beats-per-bar 4]

cut: checking a cut point. Levels of <SOURCE>.voice.wav in 80-300, 300-3400, 3.4-8k and 8-20k Hz, every 10 ms around source second T. The row at +0 ms is
the first 10 ms after T. Snapping and the -45 dB gate read the speech band, and they see neither a touch on a lapel mic nor the tail of a fricative,
so runs of at most 50 ms that stand out above 3.4 kHz are marked with *. Each side of T is judged on its own, because only one side stays in the film.
A mark is a place to listen, not a verdict: a plosive inside a word earns one too.

share: choosing a track. The share of each file's energy in 300-3000 Hz, where it competes with speech. Lowest first; a low share still has to be heard,
and a generated track still has to be transcribed in case it has words.

phone: a phone speaker reproduces little below 300 Hz. Loudness of FILE (BS.1770 K-weighted and gated) after a 300 Hz to 8 kHz band-pass, for the whole file
and, given the film-<tag>.json that build_cut.py wrote, per title card, beat card, end card, photo and voice span. Telling a photo from a video
takes the project's source list. A span shorter than one 400 ms block is measured whole, without gating.

bars: placing a generated track's sections. RMS and low-frequency flux per bar, numbered from 0 as in music.tracks: bar k starts at phase + k bars. The flux
reads 1.00 at the track's 90th percentile bar. From those it infers the intro, groove, quiet passages and closing chord. That is an inference and nobody
has listened to it, and the output says so.
beat_grid.py gives the phase of a beat, not of a downbeat, so a grid one beat off shifts every section. An agent cannot listen: register the inference, mark it unheard, and ask the author to listen when the film goes out.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np

from project_config import add_project_arg, find_project, load_project

SR = 48000
FLOOR_DB = -120.0

CUT_BANDS = ((80, 300), (300, 3400), (3400, 8000), (8000, 20000))
CUT_FRAME_S = 0.01
CUT_PAD_S = 0.1  # read past the table on each side: the filter needs the run-in and a peak needs its surroundings
HF_FLOOR_DB = -50.0  # a repaired cut's first 10 ms measured at or below this above 3.4 kHz
HF_RISE_DB = 12.0
HF_MAX_FRAMES = 5  # a stray tail or knock lasts a few tens of milliseconds; anything much longer is speech
HF_CONTEXT_FRAMES = 8
HF_MIN_SIDE_FRAMES = 4  # a side this short is mostly the run itself, as at the very start of a cut, so it says nothing about the surroundings
SKIRT_OCT = 1 / 8  # a brickwall band-pass rings for tens of milliseconds and would smear a click across the table

SHARE_BAND = (300, 3000)

PHONE_BAND = (300, 8000)
BLOCK_S, BLOCK_HOP_S = 0.4, 0.1
ABS_GATE_LUFS, REL_GATE_LU = -70.0, -10.0
# BS.1770 K-weighting at 48 kHz: the pre-filter shelf, then the RLB high-pass.
K_SHELF = ((1.53512485958697, -2.69169618940638, 1.19839281085285), (1.0, -1.69065929318241, 0.73248077421585))
K_HIGHPASS = ((1.0, -2.0, 1.0), (1.0, -1.99004745483398, 0.99007225036621))
MIN_SPAN_S = 0.25  # anything shorter belongs to its neighbour: a breath between two lines is not a section
END_CARD_SLACK_S = 0.05
FILM_SLACK_S = 1.0  # a mix may end a little past the last frame

BARS_SR, BARS_HOP, BARS_WIN = 22050, 220, 2048
BARS_LOW_HZ = (20, 200)
BARS_CHUNK = 4000  # frames per FFT batch: the whole spectrogram of a long track would not fit comfortably in memory
AUDIBLE_DROP_DB = 60.0
GROOVE_RMS_DROP_DB = 9.0
GROOVE_FLUX_SHARE = 0.4  # on generated tracks the groove sat at 0.5 and up, and intros, quiet passages and closing chords at 0.4 and under
MIN_RUN_BARS = 2


def decode(path, start: float | None = None, dur: float | None = None, sr: int = SR) -> np.ndarray:
    """Mono float samples through ffmpeg, which reads every format these files come in."""
    span = (["-ss", f"{start:.6f}"] if start is not None else []) + (["-t", f"{dur:.6f}"] if dur is not None else [])
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *span, "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    if r.returncode:
        raise SystemExit(f"cannot decode {path}:\n{r.stderr.decode('utf-8', 'replace')[-800:]}")
    return np.frombuffer(r.stdout, np.float32)


def decode_channels(path, sr: int = SR) -> np.ndarray:
    """(samples, channels). BS.1770 sums the energy of the channels, so a file keeps the channel count it has."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels", "-of", "json", str(path)], capture_output=True, text=True)
    streams = json.loads(r.stdout or "{}").get("streams") if not r.returncode else None
    if not streams:
        raise SystemExit(f"no audio stream in {path}: {r.stderr.strip()[-400:]}")
    channels = int(streams[0]["channels"])
    d = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    if d.returncode:
        raise SystemExit(f"cannot decode {path}:\n{d.stderr.decode('utf-8', 'replace')[-800:]}")
    return np.frombuffer(d.stdout, np.float32).reshape(-1, channels)


def band_gain(freqs: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """A band-pass as a gain per FFT bin, -6 dB at lo and hi, with raised-cosine skirts."""
    with np.errstate(divide="ignore"):
        octaves = np.log2(np.maximum(freqs, 1e-9))
    rise = np.clip((octaves - np.log2(lo) + SKIRT_OCT) / (2 * SKIRT_OCT), 0, 1)
    fall = np.clip((np.log2(hi) + SKIRT_OCT - octaves) / (2 * SKIRT_OCT), 0, 1)
    return (0.5 - 0.5 * np.cos(np.pi * rise)) * (0.5 - 0.5 * np.cos(np.pi * fall))


def to_db(power) -> np.ndarray:
    with np.errstate(divide="ignore"):
        return np.maximum(10 * np.log10(np.asarray(power, np.float64)), FLOOR_DB)


# ---------- cut ----------
def band_levels(x: np.ndarray, sr: int, bands=CUT_BANDS, frame_s: float = CUT_FRAME_S) -> np.ndarray:
    """dB per frame per band, shape (frames, bands)."""
    n = int(round(frame_s * sr))
    frames = len(x) // n
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    rows = []
    for lo, hi in bands:
        y = np.fft.irfft(spectrum * band_gain(freqs, lo, hi), len(x))
        rows.append(to_db((y[:frames * n].reshape(frames, n) ** 2).mean(axis=1)))
    return np.stack(rows, axis=1)


def isolated_peaks(levels) -> list:
    """Frames of one band that belong to a short run standing above the frames on both sides of it. Comparing against each side
    separately keeps the two edges of a long fricative out: one side of an edge is as loud as the edge itself."""
    levels = np.asarray(levels)
    hot = []
    for i, v in enumerate(levels):
        before = levels[max(0, i - HF_CONTEXT_FRAMES):max(0, i - 1)]
        after = levels[i + 2:i + HF_CONTEXT_FRAMES + 1]
        sides = [side for side in (before, after) if len(side) >= HF_MIN_SIDE_FRAMES]
        hot.append(bool(v >= HF_FLOOR_DB and sides and all(v - np.median(side) >= HF_RISE_DB for side in sides)))
    peaks, i = [], 0
    while i < len(hot):
        if hot[i]:
            j = i
            while j < len(hot) and hot[j]:
                j += 1
            if j - i <= HF_MAX_FRAMES:
                peaks.extend(range(i, j))
            i = j
        else:
            i += 1
    return peaks


def cut_report(x: np.ndarray, sr: int, start: float, t: float, span: float) -> dict:
    """The table around source second t. x was read from source second start."""
    n = int(round(CUT_FRAME_S * sr))
    at = int(round((t - start) * sr))
    head = at % n  # frames line up on t, so one row is exactly the first 10 ms after the cut
    if len(x) < head + n:
        return {"rows": [], "peaks": []}
    levels = band_levels(x[head:], sr)
    t0_frame = start + head / sr
    cut_row = (at - head) // n
    keep = int(round(span / CUT_FRAME_S))
    high = [i for i, (lo, _) in enumerate(CUT_BANDS) if lo >= 3400]
    marks = {}
    for b in high:
        # Each side alone: only one of them stays in the film, and what lies past the cut says nothing about the side that is kept.
        for offset, part in ((0, levels[:cut_row, b]), (cut_row, levels[cut_row:, b])):
            for i in isolated_peaks(part):
                marks.setdefault(i + offset, []).append(b)
    rows = []
    for i in range(max(0, cut_row - keep), min(len(levels), cut_row + keep)):
        rows.append({"t": t0_frame + i * CUT_FRAME_S, "ms": int(round((i - cut_row) * CUT_FRAME_S * 1000)), "db": [round(float(v), 1) for v in levels[i]], "peaks": marks.get(i, [])})
    return {"rows": rows, "peaks": [r for r in rows if r["peaks"]]}


def band_name(band) -> str:
    lo, hi = band
    return f"{lo}-{hi}" if hi < 1000 or lo < 1000 else f"{lo / 1000:g}-{hi / 1000:g}k"


def print_cut(report: dict, source: str, t: float, span: float, wav: Path) -> None:
    print(f"{source} 切点 {t:.3f} s，前后 {span} s，每 10 ms 一行，dBFS（{wav.name}）")
    names = [band_name(b) for b in CUT_BANDS]
    print(f"{'t(s)':>10} {'ms':>6} " + " ".join(f"{n:>9}" for n in names))
    for row in report["rows"]:
        cells = " ".join(f"{v:>8.1f}{'*' if b in row['peaks'] else ' '}" for b, v in enumerate(row["db"]))
        print(f"{row['t']:>10.3f} {row['ms']:>+6d} {cells}" + ("  <- 切点后第一个 10 ms" if row["ms"] == 0 else ""))
    if report["peaks"]:
        print(f"3.4 kHz 以上的孤立峰 {len(report['peaks'])} 行，标了 *：去听这几处，它们可能是碰麦、残擦音，也可能只是词中的爆破音。")
    else:
        print("3.4 kHz 以上没有孤立峰。这只说明读数干净，切点还要听。")


def cmd_cut(a) -> None:
    if a.t < 0 or a.span <= 0:
        raise SystemExit("T must be 0 or later and --span above 0")
    project = load_project(a.project)
    wav = project.voice_wav(a.source)
    if not wav.is_file():
        # build_cut.py makes the processed track on its first run, and candidates are read before that. Noise reduction delays it by a fixed few ms, so re-check a chosen cut afterwards.
        wav = project.wav_48k(a.source)
        if not wav.is_file():
            raise SystemExit(f"not found: {wav} (prepare_sources.py writes it)")
        print(f"note: no processed voice track yet, reading {wav.name}. Check the cut again after build_cut.py: cuts are made on the processed track, which runs a few ms later.")
    start = max(0.0, a.t - a.span - CUT_PAD_S)
    x = decode(wav, start, a.t + a.span + CUT_PAD_S - start)
    report = cut_report(x, SR, start, a.t, a.span)
    if not report["rows"]:
        raise SystemExit(f"{wav.name} has no audio around {a.t:.3f} s")
    print_cut(report, a.source, a.t, a.span, wav)


# ---------- share ----------
def voice_band_share(x: np.ndarray, sr: int = SR, band=SHARE_BAND):
    """Share of the energy inside the band, or None for a silent file."""
    if not len(x):
        return None
    power = np.abs(np.fft.rfft(x - x.mean())) ** 2
    total = float(power.sum())
    if total <= 0:
        return None
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    return float(power[(freqs >= band[0]) & (freqs < band[1])].sum()) / total


def cmd_share(a) -> None:
    rows = [(voice_band_share(decode(f)), f) for f in a.files]
    rows.sort(key=lambda r: (r[0] is None, r[0] or 0.0))
    print(f"{SHARE_BAND[0]}–{SHARE_BAND[1]} Hz 能量占总能量的比例，低的在前：")
    for share, f in rows:
        print(f"  {'静音' if share is None else format(share, '.3f'):>6}  {f}")
    print("比例低只说明和人声抢得少，曲子还要听，生成曲还要转写一遍看有没有混进人声。")


# ---------- phone ----------
def k_response(freqs: np.ndarray, sr: int = SR) -> np.ndarray:
    z = np.exp(-2j * np.pi * freqs / sr)
    gain = np.ones_like(z)
    for b, a in (K_SHELF, K_HIGHPASS):
        gain = gain * (b[0] + b[1] * z + b[2] * z ** 2) / (a[0] + a[1] * z + a[2] * z ** 2)
    return gain


def phone_filtered(x: np.ndarray, sr: int = SR, band=PHONE_BAND) -> np.ndarray:
    """The band-pass and K-weighting in one pass over the whole file, shape (samples, channels)."""
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    response = band_gain(freqs, *band) * k_response(freqs, sr)
    return np.stack([np.fft.irfft(np.fft.rfft(x[:, c]) * response, len(x)) for c in range(x.shape[1])], axis=1)


def lufs(y: np.ndarray, sr: int = SR):
    """BS.1770 gated loudness of already filtered samples, or None when all of it sits below the absolute gate."""
    energy = (np.asarray(y, np.float64) ** 2).sum(axis=1)
    if not len(energy):
        return None
    size, hop = int(BLOCK_S * sr), int(BLOCK_HOP_S * sr)
    if len(energy) < size:
        blocks = np.array([energy.mean()])
    else:
        running = np.concatenate([[0.0], np.cumsum(energy)])
        starts = np.arange(0, len(energy) - size + 1, hop)
        blocks = (running[starts + size] - running[starts]) / size

    def loudness(power):
        with np.errstate(divide="ignore"):
            return -0.691 + 10 * np.log10(power)

    kept = blocks[loudness(blocks) > ABS_GATE_LUFS]
    if not len(kept):
        return None
    kept = kept[loudness(kept) > loudness(kept.mean()) + REL_GATE_LU]
    return float(loudness(kept.mean()))


def film_segments(film: dict, video_sources=None) -> list:
    """(t0, t1, kind) covering the film. A span with a voice over it counts as voice: the question for the rest is how the music holds up alone."""
    duration = float(film["duration"])
    voice = [(s["t0"], s["t1"]) for s in film.get("voice_spans", [])]
    text = film.get("text_spans", [])
    shots = film.get("shots", [])

    def kind_at(t):
        if any(a <= t < b for a, b in voice):
            return "人声段"
        for s in text:
            if s["t0"] <= t < s["t1"]:
                if not s.get("text"):
                    return "字卡"  # a beat card keeps its words in beats, so build_cut.py leaves this field empty
                return "片尾卡" if s["t1"] >= duration - END_CARD_SLACK_S else "片名卡"
        if video_sources is not None:
            for s in shots:
                if s["t0"] <= t < s["t1"] and s.get("source") not in video_sources and s.get("source") != "card":
                    return "照片"
        return "其他"

    edges = {0.0, duration}
    for a, b in voice + [(s["t0"], s["t1"]) for s in text + shots]:
        edges.update(v for v in (a, b) if 0 < v < duration)
    edges = sorted(edges)
    spans = []
    for a, b in zip(edges, edges[1:]):
        kind = kind_at((a + b) / 2)
        if spans and spans[-1][2] == kind:
            spans[-1][1] = b
        else:
            spans.append([a, b, kind])
    merged = []
    for a, b, kind in spans:
        if merged and (b - a < MIN_SPAN_S or merged[-1][2] == kind):
            merged[-1][1] = b
        else:
            merged.append([a, b, kind])
    if len(merged) > 1 and merged[0][1] - merged[0][0] < MIN_SPAN_S:
        merged[1][0] = merged[0][0]
        merged.pop(0)
    return [tuple(s) for s in merged]


def optional_project(explicit: str | None):
    """The project, or None when there is none to find. A project somebody named has to load."""
    if not explicit and not os.environ.get("GROUP_FILM_PROJECT"):
        try:
            find_project()
        except SystemExit:
            return None
    return load_project(explicit)


def fmt_lufs(value) -> str:
    return "静音" if value is None else f"{value:.1f}"


def phone_report(y: np.ndarray, segments: list, sr: int = SR) -> dict:
    rows, by_kind = [], {}
    for a, b, kind in segments:
        part = y[int(round(a * sr)):int(round(b * sr))]
        by_kind.setdefault(kind, []).append(part)
        rows.append({"t0": a, "t1": b, "kind": kind, "lufs": lufs(part, sr)})
    kinds = [{"kind": k, "spans": len(p), "seconds": round(sum(len(x) for x in p) / sr, 2), "lufs": lufs(np.concatenate(p), sr)} for k, p in by_kind.items()]
    return {"rows": rows, "kinds": kinds}


def cmd_phone(a) -> None:
    y = phone_filtered(decode_channels(a.file))
    print(f"{a.file}：{PHONE_BAND[0]} Hz–{PHONE_BAND[1] // 1000} kHz 带通后的响度 {fmt_lufs(lufs(y))} LUFS（只是手机喇叭的近似，真机还要听）")
    if not a.film:
        return
    film_file = Path(a.film)
    if not film_file.is_file():
        raise SystemExit(f"film file not found: {film_file}")
    film = json.loads(film_file.read_text(encoding="utf-8"))
    if abs(len(y) / SR - film["duration"]) > FILM_SLACK_S:
        raise SystemExit(f"{a.file} 是 {len(y) / SR:.2f} s，{film_file.name} 是 {film['duration']:.2f} s，对不上：这不是这条片子的混音，分段会量错地方")
    project = optional_project(a.project)
    sources = set(project.sources) if project else None
    if sources is None:
        print("note: 没有 project.json，分不出照片和视频，照片段记在“其他”里")
    report = phone_report(y, film_segments(film, sources))
    voice = next((k["lufs"] for k in report["kinds"] if k["kind"] == "人声段"), None)

    def against(value):
        return "" if value is None or voice is None else f"{value - voice:+.1f}"

    print(f"{'类别':<6} {'段数':>4} {'秒':>8} {'LUFS':>7} {'比人声':>7}")
    for k in report["kinds"]:
        print(f"{k['kind']:<6} {k['spans']:>4} {k['seconds']:>8.2f} {fmt_lufs(k['lufs']):>7} {against(k['lufs']):>7}")
    print(f"{'t0':>8} {'t1':>8} {'LUFS':>7} {'比人声':>7}  类别")
    for r in report["rows"]:
        print(f"{r['t0']:>8.2f} {r['t1']:>8.2f} {fmt_lufs(r['lufs']):>7} {against(r['lufs']):>7}  {r['kind']}")


# ---------- bars ----------
def low_flux(x: np.ndarray, sr: int = BARS_SR):
    """(times, flux): how much the low end's spectrum rises from one 10 ms hop to the next. Kick and bass move it, a held chord does not.
    Linear magnitudes on purpose: the log spectrum beat_grid.py uses is built to find quiet onsets, and it reads about the same in every section."""
    n = (len(x) - BARS_WIN) // BARS_HOP
    if n < 2:
        return np.zeros(0), np.zeros(0)
    window = np.hanning(BARS_WIN)
    freqs = np.fft.rfftfreq(BARS_WIN, 1 / sr)
    low = (freqs >= BARS_LOW_HZ[0]) & (freqs < BARS_LOW_HZ[1])
    frames = np.lib.stride_tricks.sliding_window_view(x, BARS_WIN)[::BARS_HOP][:n]
    spectrum = np.concatenate([np.abs(np.fft.rfft(frames[i:i + BARS_CHUNK] * window, axis=1))[:, low] for i in range(0, n, BARS_CHUNK)])
    flux = np.concatenate([[0.0], np.maximum(0, np.diff(spectrum, axis=0)).sum(axis=1)])
    return (np.arange(n) * BARS_HOP + BARS_WIN / 2) / sr, flux


def bar_table(x: np.ndarray, sr: int, bpm: float, phase: float, beats_per_bar: int) -> dict:
    bar_s = 60.0 / bpm * beats_per_bar
    seconds = len(x) / sr
    count = math.ceil((seconds - phase) / bar_s)
    times, flux = low_flux(x, sr)
    rows = []
    for k in range(count):
        t0, t1 = phase + k * bar_s, min(phase + (k + 1) * bar_s, seconds)
        part = x[int(t0 * sr):int(t1 * sr)]
        inside = flux[(times >= t0) & (times < t1)]
        rows.append({"bar": k, "t0": round(t0, 3), "rms_db": round(float(to_db((part.astype(np.float64) ** 2).mean() if len(part) else 0.0)), 1),
                     "low_flux": float(inside.mean()) if len(inside) else 0.0, "share": round((t1 - t0) / bar_s, 3)})
    rms = np.array([r["rms_db"] for r in rows])
    reference = float(np.percentile([r["low_flux"] for r, loud in zip(rows, rms > rms.max() - AUDIBLE_DROP_DB) if loud], 90)) or 1.0
    for r in rows:
        r["low_flux"] = round(r["low_flux"] / reference, 2)
    return {"bar_s": bar_s, "rows": rows, "last_sound": last_sound(x, sr, phase, bar_s)}


def last_sound(x: np.ndarray, sr: int, phase: float, bar_s: float) -> float:
    """Where the sound ends, in bars: the last 50 ms that stands above the silence line. A reverb tail fading into nothing is not a bar of music."""
    n = int(0.05 * sr)
    if len(x) < n:
        return 0.0
    levels = to_db((x[:len(x) // n * n].astype(np.float64).reshape(-1, n) ** 2).mean(axis=1))
    audible = np.nonzero(levels > levels.max() - AUDIBLE_DROP_DB)[0]
    return ((audible[-1] + 1) * n / sr - phase) / bar_s if len(audible) else 0.0


def runs_of(flags, gap_ok: int = 1) -> list:
    """[a, b) ranges of True, closing gaps of up to gap_ok bars: a fill between two groove bars is still the groove."""
    runs = []
    for i, on in enumerate(flags):
        if not on:
            continue
        if runs and i - runs[-1][1] <= gap_ok:
            runs[-1][1] = i + 1
        else:
            runs.append([i, i + 1])
    return runs


def infer_sections(table: dict) -> dict:
    """Where the intro, groove, quiet passages and closing chord probably sit. A bar that falls mostly past the end of the file does not count as groove."""
    rows = table["rows"]
    rms = np.array([r["rms_db"] for r in rows])
    flux = np.array([r["low_flux"] for r in rows])
    full = np.percentile(rms[rms > rms.max() - AUDIBLE_DROP_DB], 90)
    groove_bars = (flux >= GROOVE_FLUX_SHARE) & (rms >= full - GROOVE_RMS_DROP_DB) & np.array([r["share"] >= 0.5 for r in rows])
    groove = [r for r in runs_of(groove_bars) if r[1] - r[0] >= MIN_RUN_BARS]
    if not groove:
        return {"groove": []}
    quiet = [[a[1], b[0]] for a, b in zip(groove, groove[1:])]
    end = round(table["last_sound"], 2)
    return {"intro_end_bar": groove[0][0], "groove": groove, "quiet": quiet, "ending": [groove[-1][1], end] if end > groove[-1][1] else None}


def bar_span(a: int, b: int) -> str:
    return f"{a}" if b - a == 1 else f"{a}–{b - 1}"


def print_bars(table: dict, sections: dict, track, bpm: float, phase: float, beats: int) -> None:
    print(f"{track}：{bpm} BPM，每小节 {beats} 拍 {table['bar_s']:.3f} s，相位 {phase} s。小节号从 0 起，和 music.tracks 的小节区间同一套。")
    print(f"{'小节':>4} {'t0(s)':>9} {'RMS(dB)':>8} {'低频通量':>8}")
    for r in table["rows"]:
        print(f"{r['bar']:>4} {r['t0']:>9.3f} {r['rms_db']:>8.1f} {r['low_flux']:>8.2f}" + ("  （不满一小节）" if r["share"] < 1 else ""))
    print("以下是从电平推断的，没有人耳确认。可以按这个登记 music.tracks，标注未听，发片时请作者听一遍：")
    if not sections["groove"]:
        print("  没有找到律动段：低频通量撑不起判断，或者这首没有律动。只能靠听。")
        return
    intro = sections["intro_end_bar"]
    print(f"  前奏：{'没有' if intro == 0 else '小节 ' + bar_span(0, intro)}（intro_end_bar {intro}）")
    print(f"  律动：小节 {', '.join(bar_span(a, b) for a, b in sections['groove'])}（groove {json.dumps(sections['groove'])}）")
    print(f"  安静段：{'没有' if not sections['quiet'] else '小节 ' + ', '.join(bar_span(a, b) for a, b in sections['quiet'])}" + (f"（quiet bars {json.dumps(sections['quiet'])}）" if sections["quiet"] else ""))
    ending = sections["ending"]
    print(f"  收尾和弦：{'律动一直到结束，没有单独的收尾' if not ending else f'小节 {ending[0]} 起，声音到第 {ending[1]} 小节处结束（ending {json.dumps(ending)}）'}")


def cmd_bars(a) -> None:
    if a.bpm <= 0 or a.beats_per_bar <= 0:
        raise SystemExit("--bpm and --beats-per-bar must be above 0")
    x = decode(a.track, sr=BARS_SR)
    if a.phase >= len(x) / BARS_SR:
        raise SystemExit(f"--phase {a.phase} is past the end of {a.track}")
    table = bar_table(x, BARS_SR, a.bpm, a.phase, a.beats_per_bar)
    print_bars(table, infer_sections(table), a.track, a.bpm, a.phase, a.beats_per_bar)


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cut", help="band levels every 10 ms around a cut point")
    c.add_argument("source", help="source name from project.json")
    c.add_argument("t", type=float, help="source second of the cut")
    c.add_argument("--span", type=float, default=0.15, help="seconds to show on each side (default 0.15)")
    s = sub.add_parser("share", help="share of energy in the speech band, for choosing a track")
    s.add_argument("files", nargs="+", metavar="FILE")
    p = sub.add_parser("phone", help="loudness after a phone-speaker band-pass")
    p.add_argument("file", metavar="FILE")
    p.add_argument("--film", help="film-<tag>.json, to measure per card, photo and voice span")
    b = sub.add_parser("bars", help="RMS and low-frequency flux per bar, and the sections they suggest")
    b.add_argument("track", metavar="TRACK")
    b.add_argument("--bpm", type=float, required=True)
    b.add_argument("--phase", type=float, required=True, help="seconds to the first bar line")
    b.add_argument("--beats-per-bar", type=int, default=4)
    for command in (c, s, p, b):  # also after the subcommand, where the usage above writes it; SUPPRESS keeps a value given before it
        command.add_argument("--project", default=argparse.SUPPRESS, help="path to project.json")
    a = ap.parse_args()
    {"cut": cmd_cut, "share": cmd_share, "phone": cmd_phone, "bars": cmd_bars}[a.cmd](a)


if __name__ == "__main__":
    main()
