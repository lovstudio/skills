#!/usr/bin/env python3
"""EDL to mezzanine windows, per-line dialogue, a Remotion timeline and review subtitles.

  "$PY" scripts/build_cut.py work/project/edl-main.json [--project project.json] [--name main] [--workers 3]
                               [--no-render] [--no-snap] [--strict-asr] [--asr-cache-only]

Time base: 30 fps, 48 kHz, 1600 samples per frame. Each segment rounds its own source span to whole frames and timeline
positions add up as integers, so float error cannot accumulate. A video segment may carry a crossfade tail (the next
segment's xfade_in frames); the tail uses picture only, never sound.

Privacy: every source span, cutaway, still, freeze, photo window, photo print and piece of on-screen text goes through
scripts/privacy.py before anything is rendered, copied or written. A hit stops the build, and so does a wrong privacy config.

Windows: a segment takes its frames from the shortest pre-rendered window that covers it, and a window is rendered when
none does. The choice is written to paths.project/windows-<tag>.lock.json, because the window sets the frame grid and so
the audio offset: a new file in the cache must not change a cut that was already approved. Delete the lock to re-choose.

Subtitles align to per-word times from a short-window transcription of each segment. When that fails, the segment falls
back to the long transcript, whose timing is visibly looser. A segment whose lines all carry checked times (at and to) needs
neither and reads neither. Alignment happens before anything is written, and three things are counted and printed: a window
that failed, a window that heard nothing, and subtitle text of which too little was heard (under 0.4 of its characters, which is what
a wrong source time or another person's line looks like; a segment under 10 characters passes if every line has a checked start, and
under 5 nothing is concluded). The summary carries them as asr_failures, asr_empty and asr_mismatch. --strict-asr makes any of them
fatal with every artifact of the last build untouched, and --asr-cache-only reads cached windows without loading a model (a miss
counts as a failure).
"""
from __future__ import annotations

import argparse
import difflib
import glob
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np
import opencc

import privacy
from project_config import add_project_arg, load_project, replacing, validate_key

PUNCT = re.compile(r"[\s，。、！？,.!?：:；;“”\"'‘’（）()…—\-·~～]")
T2S = opencc.OpenCC("t2s").convert
WINDOW_TAIL_S = 0.04  # the last frame of a window may end just short of its nominal end, so a window never counts as covering its final 40 ms
MIN_SUB_FRAMES = 6
ASR_TIMEOUT_S = 300
ASR_PROMPT = "none"
# Share of a segment's subtitle characters the transcription must have heard. Measured on delivered films: real segments of 10 characters or more stayed
# above 0.5, while another segment's subtitles and lines with a third of their text right stayed under 0.4. Below 10 characters one misheard name can take most
# of a segment, and a checked start on every line says somebody already listened. Below 5 nothing is concluded: a transcription can drop a whole interjection.
MIN_MATCH = 0.4
SHORT_CHARS = 10
TOO_FEW_CHARS = 5

P = None  # the loaded Project, set once in main()
FPS, SR, SPF = 30, 48000, 1600
asr_failures = []
asr_empty = []
asr_mismatch = []


def warn(message):
    print(message, file=sys.stderr, flush=True)


def fr(sec):
    return int(round(sec * FPS))


def norm(s):
    return PUNCT.sub("", T2S(s)).lower()


def atomic_write(path, text):
    with replacing(path) as tmp:  # a Studio watching the folder never reads half a file while timelines build in parallel
        tmp.write_text(text, encoding="utf-8")


def clone(src, dst):
    """A copy-on-write clone where the filesystem has them (APFS), a plain copy otherwise. Mezzanines run to gigabytes."""
    with replacing(dst) as tmp:
        if subprocess.run(["cp", "-c", str(src), str(tmp)], capture_output=True).returncode != 0:
            shutil.copy2(src, tmp)


# ---------- window names and the lock ----------
def parse_window_name(name):
    """<source>_<start>_<end>_b<beauty>[.mp4] to (source, start, end, beauty), or None.
    Parsed from the right because source names may contain underscores themselves."""
    stem = name[:-4] if name.endswith(".mp4") else name
    parts = stem.rsplit("_", 3)
    if len(parts) != 4 or not parts[0] or not parts[3].startswith("b"):
        return None
    try:
        return parts[0], float(parts[1]), float(parts[2]), float(parts[3][1:])
    except ValueError:
        return None


def window_of(path, src, beauty):
    """(start, end, path) if this file is a window of exactly this source and beauty. A glob on the source name also matches any source that merely starts with it."""
    parsed = parse_window_name(Path(path).name)
    if not parsed or parsed[0] != src or f"{parsed[3]:.2f}" != f"{beauty:.2f}":
        return None
    return parsed[1], parsed[2], Path(path)


def list_windows(win_dir, src, beauty, pending=()):
    """Windows on disk plus any about to be rendered, in name order so that equally long windows tie the same way on every machine."""
    found = set(Path(win_dir).glob(f"{glob.escape(src)}_*_b{beauty:.2f}.mp4")) | set(pending)
    return [w for w in (window_of(f, src, beauty) for f in sorted(found)) if w]


def choose_window(key, src, beauty, start, end, win_dir, lock, eps=0.0, pending=()):
    """The locked window if it still fits, else the shortest one covering [start, end], else None."""
    def fits(w):
        return w[0] <= start + eps and end <= w[1] - WINDOW_TAIL_S

    if key in lock:
        pinned = window_of(Path(win_dir) / lock[key], src, beauty)
        if pinned and fits(pinned):
            return pinned
        warn(f"windows lock: {key} no longer fits {lock[key]}, choosing again")
    cands = [w for w in list_windows(win_dir, src, beauty, pending) if fits(w)]
    return min(cands, key=lambda w: w[1] - w[0]) if cands else None


def read_lock(path):
    if not Path(path).exists():
        return {}
    lock = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(lock, dict):
        sys.exit(f"{path}: expected an object mapping segment keys to window file names")
    return lock


def write_lock(path, lock):
    text = json.dumps(lock, ensure_ascii=False, indent=1)
    if not Path(path).exists() or Path(path).read_text(encoding="utf-8") != text:
        atomic_write(Path(path), text)


_durations = {}


def source_duration(src):
    """Seconds of video in a source, or None when the file is not at hand (a replay sandbox never renders)."""
    if src not in _durations:
        path = P.source_file(src)
        value = None
        if path.is_file():
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "default=nw=1:nk=1", str(path)],
                               capture_output=True, text=True)
            try:
                value = float(r.stdout.strip())
            except ValueError:
                warn(f"cannot read the duration of {path}: {r.stderr.strip()}")
        _durations[src] = value
    return _durations[src]


def new_window(src, start, end, beauty, win_dir):
    """A window to render: 0.5 s of handle before, 0.8 s after, stopping at the end of the source because the decoder refuses to invent frames."""
    a0 = max(0.0, round(start - 0.5, 2))
    b0 = round(end + 0.8, 2)
    total = source_duration(src)
    if total is not None:
        if end > total + 1 / FPS:
            sys.exit(f"{src} [{start:.2f}-{end:.2f}] runs past the end of the source ({total:.2f} s)")
        b0 = min(b0, math.floor(total * 100) / 100)
    return a0, b0, Path(win_dir) / f"{src}_{a0:.2f}_{b0:.2f}_b{beauty:.2f}.mp4"


# ---------- voice processing: one pass per whole source track ----------
_voice_checked = set()


def voice_wav(src):
    """The processed voice track of a source. A sidecar holds the hash of the filter chain that made it, so changing voice_chain re-renders."""
    out = P.voice_wav(src)
    if src in _voice_checked:
        return out
    _voice_checked.add(src)
    chain = hashlib.sha1(P.voice_chain.encode()).hexdigest()[:16]
    side = out.with_name(out.name + ".chain")
    if out.exists():
        if not side.exists():
            warn(f"{out.name} has no {side.name}: trusting it, though it may come from another voice_chain. Delete the wav to re-render.")
            return out
        if side.read_text(encoding="utf-8").strip() == chain:
            return out
        warn(f"{out.name} was made with another voice_chain: re-rendering")
    with replacing(out) as tmp:
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(P.wav_48k(src)),
                            "-af", P.voice_chain, "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(tmp)], capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"voice chain failed on {src}:\n{r.stderr[-800:]}")
    atomic_write(side, chain + "\n")
    return out


def read_samples(path, start_sample, n):
    with wave.open(str(path)) as w:
        if start_sample > w.getnframes():
            sys.exit(f"{Path(path).name}: {start_sample / SR:.2f} s is past the end of the track ({w.getnframes() / SR:.2f} s); check source_start and source_end in the EDL")
        w.setpos(max(0, start_sample))
        x = np.frombuffer(w.readframes(n), np.int16).astype(np.float32) / 32768
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    return x


def write_wav(path, x):
    y = np.clip(x, -1, 1)
    with replacing(path) as tmp, wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((y * 32767).astype(np.int16).tobytes())


def fade(x, ms_in, ms_out):
    x = x.copy()
    ni, no = int(SR * ms_in / 1000), int(SR * ms_out / 1000)
    if ni:
        x[:ni] *= np.sin(np.linspace(0, np.pi / 2, ni)) ** 2
    if no:
        x[-no:] *= np.cos(np.linspace(0, np.pi / 2, no)) ** 2
    return x


def apply_bleeps(x, seg, hz=1000.0, db=-6.0, ramp_ms=8):
    """Replace each bleep span of a line, cut from seg's source_start, with a sine tone. The tone's RMS sits db under the line's
    speech level (the 90th percentile of its 20 ms frames outside the bleeps), so it lands near the voice in the mix instead of
    over it. Short raised-cosine ramps at both edges keep the swap from clicking. Returns the new line and the spans it bleeped,
    as sample offsets."""
    spans = []
    for a, b in privacy.bleep_spans(seg):
        i0 = max(0, int(round((a - seg["source_start"]) * SR)))
        i1 = min(len(x), int(round((b - seg["source_start"]) * SR)))
        if i1 > i0:
            spans.append((i0, i1))
    if not spans:
        return x, []
    keep = np.ones(len(x), bool)
    for i0, i1 in spans:
        keep[i0:i1] = False
    n = int(0.02 * SR)
    frames = [x[i:i + n] for i in range(0, len(x) - n + 1, n) if keep[i:i + n].all()]
    rms = np.sqrt(np.mean(np.square(frames), axis=1)) if frames else np.array([0.05])
    level = float(np.percentile(rms, 90)) if len(rms) else 0.05
    amp = min(0.5, math.sqrt(2) * level * 10 ** (db / 20))
    y = x.copy()
    r = max(1, int(SR * ramp_ms / 1000))
    for i0, i1 in spans:
        m = i1 - i0
        w = np.ones(m, np.float32)
        k = min(r, m // 2)
        if k:
            w[:k] = np.sin(np.linspace(0, np.pi / 2, k)) ** 2
            w[m - k:] = np.cos(np.linspace(0, np.pi / 2, k)) ** 2
        tone = amp * np.sin(2 * np.pi * hz * np.arange(m) / SR).astype(np.float32)
        y[i0:i1] = x[i0:i1] * (1 - w) + tone * w
    return y, spans


# ---------- cut-point snap: the quietest 10 ms of the 300-3400 Hz envelope near a given point ----------
def band_env(src, t0, t1):
    x = read_samples(voice_wav(src), int(round(t0 * SR)), int(round((t1 - t0) * SR)))
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X[(f < 300) | (f > 3400)] = 0
    y = np.fft.irfft(X, len(x))
    hop = SR // 100
    m = len(y) // hop
    return 20 * np.log10(np.sqrt((y[:m * hop].reshape(m, hop) ** 2).mean(1)) + 1e-9)


def band_env_stft(src, t0, t1):
    """Same 10 ms grid as band_env, from a 20 ms Hann STFT per frame. The whole-span brick wall in band_env leaks loud speech
    into nearby silence and wraps around at the span's ends (the first 10 ms often reads near -45 dB), so subtitle onsets use only this."""
    hop, n = SR // 100, SR // 50
    m = max(0, int(round((t1 - t0) * 100)))
    x = read_samples(voice_wav(src), int(round(t0 * SR)) - hop // 2, m * hop + n)
    w = np.hanning(n).astype(np.float32)
    f = np.fft.rfftfreq(n, 1 / SR)
    band = (f >= 300) & (f <= 3400)
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop][:m] * w
    p = 2 * (np.abs(np.fft.rfft(frames, axis=1))[:, band] ** 2).sum(1) / (n * (w ** 2).sum())
    return 10 * np.log10(p + 1e-18)


def cutaway_at(s, cw):
    """The source second a cutaway starts at, once the segment's in point is final. One written at or before the in point starts on the segment's
    first frame: snapping moved an in point written at 66.9 to 66.86, and the cutaway still at 66.9 came in a frame late, showing the speaker for that frame."""
    start = s["source_start"]
    return start if cw["at"] <= max(s.get("_in", start), start) else cw["at"]


def snap_segment(s):
    """An in point may move up to 150 ms earlier or 50 ms later, an out point 50 ms earlier or 150 ms later, to the centre of the quietest 10 ms."""
    out = {}
    for key, lo, hi in (("source_start", -0.15, 0.05), ("source_end", -0.05, 0.15)):
        t = s[key]
        env = band_env(s["source"], t + lo, t + hi)
        k = int(np.argmin(env))
        k0 = int(round(-lo / 0.01))
        orig_db = float(env[min(max(k0, 0), len(env) - 1)])
        if env[k] <= -45 and env[k] < orig_db:
            out[key] = round(t + lo + (k + 0.5) * 0.01, 3)
            out[key + "_db"] = round(float(env[k]), 1)
        else:  # nothing quiet enough nearby: the point stays, it is most likely a hand-checked word boundary
            out[key] = t
            out[key + "_db"] = round(orig_db, 1)
    return out


# ---------- subtitle alignment ----------
_asr_cache = {}


def asr_chars(src):
    if src not in _asr_cache:
        path = P.path("asr") / f"{src}.{P.get('asr.long_tag', 'v3')}.json"
        if not path.is_file():
            sys.exit(f"long transcript not found, and a segment needs it: {path}")
        segs = json.loads(path.read_text(encoding="utf-8"))["segments"]
        chars = []
        for sg in segs:
            for w in sg.get("words", []):
                t = norm(w["word"])
                if not t:
                    continue
                d = (w["end"] - w["start"]) / len(t)
                for k, ch in enumerate(t):
                    chars.append((ch, w["start"] + k * d, w["start"] + (k + 1) * d))
        _asr_cache[src] = chars
    return _asr_cache[src]


def window_asr(src, a, b, cache_only):
    model = P.get("asr.window_model", "v3")
    if cache_only:
        f = P.path("asr") / "windows" / f"{src}_{a:.2f}_{b:.2f}.{model}.{ASR_PROMPT}.json"
        if not f.exists():
            raise FileNotFoundError(f"no cached window ASR: {f.name}")
        return json.loads(f.read_text(encoding="utf-8"))
    r = subprocess.run([P.python, str(P.script("asr_window.py")), src, f"{a:.2f}", f"{b:.2f}", "--model", model, "--project", str(P.file)],
                       capture_output=True, text=True, timeout=ASR_TIMEOUT_S)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-500:] or f"exit status {r.returncode}")
    return json.loads(r.stdout)


def too_little_heard(matched, total, starts_checked=False):
    """Whether subtitles of total characters, of which the transcription heard matched, cannot be what was said."""
    if total < TOO_FEW_CHARS or (total < SHORT_CHARS and starts_checked):
        return False
    return matched / total < MIN_MATCH


def needs_asr(seg):
    """A line's checked times win over any alignment, so a segment whose lines all carry both has nothing to ask a transcription."""
    return not all(isinstance(c, dict) and c.get("at") is not None and c.get("to") is not None for c in seg.get("subs", []))


def window_chars(seg, cache_only=False):
    """Per-character times from a short-window transcription of this segment (0.3 s of handle each side). None means fall back to the long transcript."""
    a, b = max(0.0, seg["source_start"] - 0.3), seg["source_end"] + 0.3
    try:
        js = window_asr(seg["source"], a, b, cache_only)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        asr_failures.append(seg["id"])
        warn(f"window ASR failed: {seg['id']} {seg['source']} [{a:.2f}-{b:.2f}]: {e}")
        return None
    chars = []
    for sg in js.get("segments", []):
        for w in sg.get("words", []):
            t = norm(w["w"])
            if not t:
                continue
            d = (w["e"] - w["s"]) / len(t)
            for k, c in enumerate(t):
                chars.append((c, w["s"] + k * d, w["s"] + (k + 1) * d))
    if not chars:
        warn(f"window ASR heard nothing: {seg['id']} {seg['source']} [{a:.2f}-{b:.2f}], using the long transcript")
        # Subtitles change source without any error here, so --strict-asr stops on it too, unless every line carries checked times and needs no ASR.
        if needs_asr(seg):
            asr_empty.append(seg["id"])
    return chars or None


def align_cues(seg, cache_only=False):
    """Hand-corrected subtitle lines aligned character by character to ASR times. Returns [(t0, t1, text)] in source seconds."""
    raw = seg.get("subs", [])
    if not raw:
        return []
    a, b = seg["source_start"], seg["source_end"]
    timed_by_asr = needs_asr(seg)
    ch = (window_chars(seg, cache_only) or [c for c in asr_chars(seg["source"]) if a - 0.6 <= c[1] <= b + 0.6]) if timed_by_asr else []
    # A line may be {"text": ..., "at": source seconds, "to": source seconds}: checked times win over ASR alignment.
    cues = [c["text"] if isinstance(c, dict) else c for c in raw]
    manual = [(c.get("at"), c.get("to")) if isinstance(c, dict) else (None, None) for c in raw]
    # q (someone else's question: the question card), hl (the one highlighted word), en (the English line) ride along to the timeline.
    extras = [{k: c[k] for k in SUB_EXTRAS if c.get(k)} if isinstance(c, dict) else {} for c in raw]
    hyp = "".join(c[0] for c in ch)
    ref_parts = [norm(c) for c in cues]
    ref = "".join(ref_parts)
    sm = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
    m = {}
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            m[blk.a + k] = blk.b + k
    known = sorted(m)
    if timed_by_asr and too_little_heard(len(m), len(ref), all(start is not None for start, _ in manual)):
        # Alignment interpolates across whatever it cannot find, so wrong text or a wrong source time still gives cues that look fine in the timeline.
        asr_mismatch.append(seg["id"])
        warn(f"subtitles do not match what was heard: {seg['id']} {seg['source']} [{a:.2f}-{b:.2f}], {len(m)} of {len(ref)} characters")

    def t_of(i, edge):
        if not ch:
            return a + (b - a) * i / max(1, len(ref))
        if i in m:
            c = ch[m[i]]
            return c[1] if edge == 0 else c[2]
        lo = max([k for k in known if k < i], default=None)
        hi = min([k for k in known if k > i], default=None)
        if lo is None and hi is None:
            return a + (b - a) * i / max(1, len(ref))
        if lo is None:
            return ch[m[hi]][1] - (hi - i) * 0.22
        if hi is None:
            return ch[m[lo]][2] + (i - lo) * 0.22
        t_lo, t_hi = ch[m[lo]][2], ch[m[hi]][1]
        return t_lo + (t_hi - t_lo) * (i - lo) / (hi - lo)

    out, pos = [], 0
    for (text, part), (m0, m1), extra in zip(zip(cues, ref_parts), manual, extras):
        if not part:
            continue
        t0 = t_of(pos, 0) - 0.08
        t1 = t_of(pos + len(part) - 1, 1) + 0.18
        if m0 is None:
            t0 = onset_after(seg["source"], t0, t1)
        out.append([max(a, m0 if m0 is not None else t0), min(b, m1 if m1 is not None else t1), text, len(part), m0 is not None, extra])
        pos += len(part)
    # Monotonic, no overlap, at least 0.7 s; a gap under 0.35 s closes by stretching the earlier line.
    for i, c in enumerate(out):
        if i and c[0] < out[i - 1][1]:
            if c[4]:
                out[i - 1][1] = c[0]  # a checked start wins: the earlier line gives way
            else:
                c[0] = out[i - 1][1]
        if c[1] - c[0] < 0.7:
            c[1] = min(b, c[0] + 0.7)
    for i in range(len(out) - 1):
        if 0 < out[i + 1][0] - out[i][1] < 0.35:
            out[i][1] = out[i + 1][0]
    return [(c[0], c[1], c[2], c[5]) for c in out]


def onset_after(src, t0, t1):
    """Whisper tends to smear a sentence's start into the preceding pause. From t0, find the first 10 ms over -50 dB in the voice band and
    come on 80 ms before it. Applies only when t0 sits in silence (at least 150 ms before the onset), moves at most 1.2 s, and stops 0.3 s short of the line's end."""
    lim = min(t0 + 1.2, t1 - 0.3)
    if lim <= t0 + 0.15:
        return t0
    env = band_env_stft(src, t0, lim)
    loud = np.nonzero(env > -50)[0]
    k = int(loud[0]) if len(loud) else 0
    # What comes before the onset must be truly quiet (p90 < -56 dB): off-mic speech often sits near -50 dB and must not be skipped as silence.
    if k * 0.01 >= 0.15 and np.percentile(env[:k], 90) < -56:
        return t0 + k * 0.01 - 0.08
    return t0


def srt_time(f):
    ms = int(round(f / FPS * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def photo_size(name):
    return privacy.photo_size(P, name)


def render_job(job):
    src, a0, b0, beauty, out = job
    tmp = out.with_name(f"{out.stem}.{os.getpid()}.tmp.mp4")  # several timelines may build at once without overwriting each other's work
    cmd = [P.python, str(P.script("render_segment.py")), src, f"{a0:.2f}", f"{b0 - a0:.2f}", str(tmp), "--project", str(P.file)] + \
          (["--no-beauty"] if beauty <= 0 else ["--beauty", f"{beauty}"])
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        return f"{out.name}: {r.stderr[-1500:]}"
    if out.exists():
        tmp.unlink()
    else:
        tmp.rename(out)
    print("  done", out.name, flush=True)
    return None


# ---------- main ----------
SUB_EXTRAS = ("q", "hl", "en")


def rel_to_project(rel) -> Path:
    """A path written in the EDL, relative to project.json unless absolute."""
    p = Path(os.path.expanduser(str(rel)))
    return p if p.is_absolute() else P.root / p


def interview_layers(edl, pos, public):
    """lov-interview-media-creator's on-screen layers, from the EDL to film frames. Each item names an anchor segment and an offset and
    duration in seconds from that segment's start, like a card. Insert media (photos, reference pictures, product clips) are paths relative to
    project.json and are cloned into public/inserts/."""
    def at(item):
        if item.get("anchor") not in pos:
            sys.exit(f"{item.get('kind', 'location')}: anchor {item.get('anchor')!r} is not a segment id")
        f0 = pos[item["anchor"]] + fr(item.get("offset", 0))
        return f0, f0 + fr(item["duration"])

    def media(rel):
        src = rel_to_project(rel)
        if not src.is_file():
            sys.exit(f"insert media not found: {rel}")
        dst = public / "inserts" / src.name
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            clone(src, dst)
        return f"inserts/{src.name}"

    location = None
    if edl.get("location"):
        f0, f1 = at(edl["location"])
        location = {"from": f0, "to": f1, "text": edl["location"]["text"]}
    callouts = []
    for c in edl.get("callouts", []):
        f0, f1 = at(c)
        item = {"kind": c["kind"], "from": f0, "to": f1}
        if c["kind"] == "equation":
            item["steps"] = [{"at": fr(st.get("at", 0)), "text": st["text"], "op": st.get("op", ""), **({"hl": True} if st.get("hl") else {})} for st in c["steps"]]
            if c.get("top") is not None:
                item["top"] = c["top"]
        elif c["kind"] == "stamp":
            item["text"] = c["text"]
        elif c["kind"] == "number":
            item.update(value=c["value"], unit=c.get("unit", ""), label=c.get("label", ""))
        elif c["kind"] == "arrow":
            item.update(src=c["from"], dst=c["to"], label=c.get("label", ""), **({"size": c["size"]} if c.get("size") else {}))
        else:
            sys.exit(f"callout kind {c['kind']!r}: use equation, stamp, number or arrow")
        if c.get("sfx"):  # [{"name", "at": seconds from the callout's start, "db"}], mixed like a card's
            item["sfx"] = [{"name": x["name"], "db": x["db"], "at": f0 + fr(x.get("at", 0))} for x in c["sfx"]]
        callouts.append(item)
    inserts = []
    for ins in edl.get("inserts", []):
        f0, f1 = at(ins)
        kind = ins["kind"]
        if kind not in ("ref", "broll", "album", "photo"):
            sys.exit(f"insert kind {kind!r}: use ref, broll, album or photo")
        item = {"kind": kind, "from": f0, "to": f1}
        if kind == "album":
            item["album"] = [{"img": media(p["file"]), "ar": p["ar"], **({"focus": p["focus"]} if p.get("focus") else {})} for p in ins["album"]]
            item["img"] = item["album"][0]["img"]
        else:
            item["img"] = media(ins["file"])
        if kind == "ref":
            item["ref"] = {k: ins["ref"][k] for k in ("name", "sub", "desc", "credit", "ar") if k in ins["ref"]}
        if kind == "broll":
            item["trimStart"] = fr(ins.get("from", 0))
        if kind == "ref" and ins.get("side", "right") not in ("left", "right"):
            sys.exit(f"ref insert side {ins['side']!r}: use left or right")
        for k in ("flash", "focus", "side"):
            if ins.get(k):
                item[k] = ins[k]
        if ins.get("sfx"):
            item["sfx"] = [{"name": x["name"], "db": x["db"], "at": f0 + fr(x.get("at", 0))} for x in ins["sfx"]]
        inserts.append(item)
    return location, callouts, inserts


def main():
    global P, FPS, SR, SPF
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("edl")
    ap.add_argument("--no-render", action="store_true", help="do not render missing windows; the timeline still references them, and each one is reported")
    ap.add_argument("--workers", type=int, help="parallel window renders (default: render.workers, then 3)")
    ap.add_argument("--no-snap", action="store_true", help="keep cut points exactly as written")
    ap.add_argument("--name", default="main", help="timeline name in lowercase ASCII: main, or a key from clips")
    ap.add_argument("--strict-asr", action="store_true", help="exit non-zero, before anything is written, if a window ASR failed or heard nothing on a segment that needs it, or the subtitles do not match what was heard")
    ap.add_argument("--asr-cache-only", action="store_true", help="window ASR reads the cache only and never loads a model; a miss counts as a failure")
    a = ap.parse_args()

    P = load_project(a.project)
    FPS, SR, SPF = P.fps, P.sr, P.spf
    name = validate_key(a.name)
    if not Path(a.edl).is_file():
        sys.exit(f"EDL not found: {a.edl}")
    edl = json.loads(Path(a.edl).read_text(encoding="utf-8"))
    segs = edl["segments"]
    ver = edl["version"]
    tag = P.tag(name, ver)  # artifacts are named <version>-<timeline>, so the main film and each short never overwrite one another
    public, win_dir, audio_out = P.public, P.path("windows"), P.path("audio")
    default_beauty = P.get("render.beauty", 0.75)
    zones, photo_cfg = privacy.load_zones(P), privacy.load_photo_config(P)

    # Words first: they depend on nothing computed below, and a film whose text already fails should leave no artifact behind.
    errs = privacy.screen_text_errors(edl, privacy.term_matchers(P))
    if errs:
        sys.exit("PRIVACY GATE FAILED (on-screen text):\n  " + "\n  ".join(errs))

    # 0) Cut-point snap, only for video segments with sync sound; recorded for the report.
    for s in segs:
        if s["kind"] == "video":
            s["_in"] = s["source_start"]  # as written: a cutaway at this second starts with the segment wherever its in point moves
    seams = []
    if not a.no_snap:
        for s in segs:
            if s["kind"] == "video" and s.get("audio", True) and not s.get("no_snap"):
                r = snap_segment(s)
                seams.append({"id": s["id"], "in_from": s["source_start"], "in_to": r["source_start"], "in_db": r["source_start_db"],
                              "out_from": s["source_end"], "out_to": r["source_end"], "out_db": r["source_end_db"]})
                s["source_start"], s["source_end"] = r["source_start"], r["source_end"]

    # 1) Crossfade tails: the next segment's xfade_in frames.
    tails = {}
    for i, s in enumerate(segs):
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        tails[s["id"]] = int(nxt.get("xfade_in", 0)) if nxt else 0

    # 2) Source-time gate, after snapping and before a window is chosen. Tail picture counts for av zones.
    errs = privacy.zone_errors(edl, zones, tails, FPS)
    if errs:
        sys.exit("PRIVACY GATE FAILED:\n  " + "\n  ".join(errs))

    # 3) Windows. A segment's start moves onto its window's 30 fps grid (at most 16.7 ms), and sound is cut from that same start, so picture
    #    and sound stay together. Stills and cutaways choose after all segments: a window pending for a segment can serve them too.
    win_dir.mkdir(parents=True, exist_ok=True)
    lock_file = P.path("project") / f"windows-{tag}.lock.json"
    lock = read_lock(lock_file)
    picked, jobs = {}, {}

    def use_window(key, src, beauty, start, end, eps=0.0, pending=()):
        w = choose_window(key, src, beauty, start, end, win_dir, lock, eps, pending) or new_window(src, start, end, beauty, win_dir)
        if not w[2].exists():
            jobs[w[2]] = (src, w[0], w[1], beauty, w[2])
        picked[key] = w
        return w

    for s in segs:
        if s["kind"] != "video":
            continue
        need_end = s["source_end"] + tails[s["id"]] / FPS
        w = use_window(s["id"], s["source"], s.get("beauty", default_beauty), s["source_start"], need_end, eps=1e-6)
        off = int(round((s["source_start"] - w[0]) * FPS))
        dur = s["source_end"] - s["source_start"]
        s["source_start"] = round(w[0] + off / FPS, 4)
        s["source_end"] = round(s["source_start"] + dur, 4)
        s["_trim"] = off
        s["_media"] = f"win/{w[2].name}"
    for s in segs:
        if s["kind"] != "video":
            continue
        beauty = s.get("beauty", default_beauty)
        if s.get("still"):
            at = s["still"]["at"]
            use_window(f"{s['id']}:still", s["source"], beauty, at, at, pending=list(jobs))
        for i, cw in enumerate(s.get("cutaways", [])):
            cw["at"] = cutaway_at(s, cw)  # once, here: the window, the privacy gate and the timeline all measure from it
            use_window(f"{s['id']}:cut{i}", cw.get("source", s["source"]), beauty, cw["from"], cw["from"] + fr(cw["to"] - cw["at"]) / FPS, pending=list(jobs))

    # 4) The full gate, on final frame-grid positions, before anything is rendered or copied into the Remotion project.
    errs = (privacy.bleep_errors(edl) + privacy.zone_errors(edl, zones, tails, FPS) + privacy.picture_errors(edl, zones, FPS) + privacy.edl_frame_errors(edl, photo_cfg, FPS)
            + privacy.edl_photo_errors(edl, photo_cfg, photo_size, (P.width, P.height)))
    if errs:
        sys.exit("PRIVACY GATE FAILED (after alignment):\n  " + "\n  ".join(errs))

    # 5) Subtitle alignment, ahead of every artifact: --strict-asr must be able to stop a build with the last good voice list, dialogue, line files and timeline untouched.
    for s in segs:
        if s["kind"] == "video":
            s["_cues"] = align_cues(s, a.asr_cache_only)
    if asr_failures:
        warn(f"window ASR failed on {len(asr_failures)} segment(s), whose subtitles fell back to the long transcript: {' '.join(asr_failures)}")
    if a.strict_asr and (asr_failures or asr_empty or asr_mismatch):
        sys.exit(f"--strict-asr: stopping before anything is written, {len(asr_failures)} window ASR failure(s), {len(asr_empty)} heard nothing, "
                 f"{len(asr_mismatch)} not matching: {' '.join(asr_failures + asr_empty + asr_mismatch)}")
    atomic_write(P.path("qc") / f"seams-{tag}.json", json.dumps(seams, ensure_ascii=False, indent=1))
    write_lock(lock_file, {k: w[2].name for k, w in picked.items()})

    # 6) Render what is missing and place media where Remotion serves it.
    if jobs and not a.no_render:
        print(f"rendering {len(jobs)} new window(s) …", flush=True)
        # Compiled once here: workers reaching for a tool on first use at the same moment would race swiftc.
        P.tool("hdr2sdr")
        P.tool("facetrack")
        with ThreadPoolExecutor(a.workers or P.get("render.workers", 3)) as ex:
            failed = [m for m in ex.map(render_job, jobs.values()) if m]
        if failed:
            sys.exit(f"{len(failed)} of {len(jobs)} windows failed to render:\n" + "\n".join(failed))
    (public / "win").mkdir(parents=True, exist_ok=True)
    (public / "photos").mkdir(parents=True, exist_ok=True)
    for w in picked.values():
        dst = public / "win" / w[2].name
        if not dst.exists() and w[2].exists():
            clone(w[2], dst)
    for s in segs:
        if s["kind"] == "photo":
            dst = public / "photos" / f"{s['file']}.jpg"
            if not dst.exists():
                clone(P.path("photos") / f"{s['file']}.jpg", dst)
            s["_media"] = f"photos/{s['file']}.jpg"
            W, H = photo_size(s["file"])
            s["_pos"], _ = privacy.photo_window(W, H, s.get("focus", (0.5, 0.5)), s.get("fit", "cover"), (P.width, P.height))
    missing = sorted({w[2].name for w in picked.values() if not w[2].exists()})
    if missing:
        warn(f"{len(missing)} window(s) not rendered, and the timeline references them:\n  " + "\n  ".join(missing))

    # Layout in whole frames, from the aligned source spans.
    t = 0
    for s in segs:
        s["_n"] = fr(s["source_end"] - s["source_start"]) if s["kind"] == "video" else fr(s["duration"])
        if s["_n"] < 1:
            sys.exit(f"{s['id']} is shorter than one frame")
        s["_T"] = t
        t += s["_n"]
    total = t

    # 7) Dialogue, cut sample-exactly from the aligned source spans, with an 8 ms de-click fade.
    lines, dialogue = [], np.zeros(total * SPF, np.float32)
    for s in segs:
        if s["kind"] != "video" or not s.get("audio", True):
            continue
        x = read_samples(voice_wav(s["source"]), int(round(s["source_start"] * SR)), s["_n"] * SPF)
        x = fade(x, s.get("fade_in_ms", 8), s.get("fade_out_ms", 8))
        if s.get("gain_db"):  # lifting a soft line here keeps it from hitting the mix's per-line gain ceiling
            x = x * 10 ** (s["gain_db"] / 20)
        x, bleeped = apply_bleeps(x, s, P.get("privacy.bleep.hz", 1000.0), P.get("privacy.bleep.db", -6.0))
        f = audio_out / f"lines/{tag}/{s['id']}.wav"
        write_wav(f, x)
        dialogue[s["_T"] * SPF: s["_T"] * SPF + len(x)] += x
        line = {"id": s["id"], "file": str(f.relative_to(audio_out)), "at": s["_T"] / FPS, "source": s["source"],
                "source_spans": [[s["source_start"], s["source_end"]]], "intent": s.get("intent", "clear")}
        if bleeped:  # film seconds, for qc_dialogue and the ear-check list
            line["bleeps"] = [[round((s["_T"] * SPF + i0) / SR, 3), round((s["_T"] * SPF + i1) / SR, 3)] for i0, i1 in bleeped]
        if s.get("line_db"):  # signed offset from the loudness-matched level: -9 sits 9 dB under it. score_mix derives gain from the lufs field, so a line meant to sit lower reports that much hotter
            err = subprocess.run(["ffmpeg", "-nostdin", "-i", str(f), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
            line["lufs"] = round(float(re.findall(r"I:\s+(-?[\d.]+) LUFS", err)[-1]) - s["line_db"], 2)
        lines.append(line)
    voice = {"duration": total / FPS, "lines": lines}
    atomic_write(audio_out / f"voice-{tag}.json", json.dumps(voice, ensure_ascii=False, indent=1))
    write_wav(audio_out / f"dialogue-{tag}.wav", dialogue)

    # 8) Subtitles, name tags, cards.
    subs, dropped = [], 0
    for s in segs:
        if s["kind"] != "video":
            continue
        for t0, t1, text, extra in s["_cues"]:
            f0 = s["_T"] + fr(t0 - s["source_start"])
            f1 = s["_T"] + fr(t1 - s["source_start"])
            f1 = min(f1, s["_T"] + s["_n"])
            if f1 - f0 >= MIN_SUB_FRAMES:
                subs.append({"from": f0, "to": f1, "text": text, **extra})
            else:
                dropped += 1
                warn(f"subtitle dropped, {f1 - f0} frames is under {MIN_SUB_FRAMES}: {s['id']} {text}")
    subs.sort(key=lambda x: x["from"])
    for i in range(len(subs) - 1):
        subs[i]["to"] = min(subs[i]["to"], subs[i + 1]["from"])
    tags = []
    for s in segs:
        if s.get("tag"):
            off = fr(s["tag"].get("offset", 0.4))
            end = off + fr(s["tag"].get("hold", 3.2))  # extend: a tag may run across later shots, so it does not flicker while one person keeps answering off screen
            tags.append({"from": s["_T"] + off, "to": s["_T"] + (end if s["tag"].get("extend") else min(s["_n"], end)),
                         "name": s["tag"]["name"], **({"note": s["tag"]["note"]} if s["tag"].get("note") else {}),
                         **({"style": s["tag"]["style"]} if s["tag"].get("style") else {}),
                         **({k: s["tag"][k] for k in ("pos", "top") if s["tag"].get(k) is not None})})
    pos = {s["id"]: s["_T"] for s in segs}

    def print_spec(p):
        """One photo of a title-card collage. The privacy gate has already passed its crop."""
        W, H = photo_size(p["file"])
        x0, y0, x1, y1 = p["crop"]
        dst = public / "photos" / f"{p['file']}.jpg"
        if not dst.exists():
            clone(P.path("photos") / f"{p['file']}.jpg", dst)
        return {"src": f"photos/{p['file']}.jpg", "at": fr(p["at"]), "x": p["x"], "y": p["y"], "w": p["w"],
                "h": int(round(p["w"] * ((y1 - y0) * H) / ((x1 - x0) * W))), "rot": p.get("rot", 0), "crop": p["crop"]}

    def beat_spec(b):
        """One line of a beat card: seconds to frames, all times relative to the card's start."""
        parts = [{"text": p["text"], "size": p["size"], **({"accent": True} if p.get("accent") else {}), **({"dx": p["dx"]} if p.get("dx") else {}),
                  **({"strikeAt": fr(p["strike_at"])} if "strike_at" in p else {})} for p in b["parts"]]
        return {"at": fr(b.get("at", 0)), "parts": parts, **({"style": b["style"]} if b.get("style") else {}),
                **({"fadeAt": fr(b["fade_at"]), "fadeTo": b.get("fade_to", 0.5)} if "fade_at" in b else {})}

    def sting_data(c):
        """A sting card embeds lov-logo-sting's spec.json and timing.json (paths relative to project.json); its length is the timing's dur."""
        if c["kind"] != "sting":
            return {}
        spec, timing = (json.loads(rel_to_project(c[k]).read_text(encoding="utf-8")) for k in ("spec", "timing"))
        if timing.get("fps", FPS) != FPS:
            sys.exit(f"sting timing is {timing.get('fps')} fps, the film is {FPS}: run lov-logo-sting's sting_timing.py with --fps {FPS}")
        c.setdefault("duration", timing["dur"] / FPS)
        return {"spec": spec, "timing": timing}

    sting = {id(c): sting_data(c) for c in edl.get("cards", [])}
    cards = [{"kind": c["kind"], "from": pos[c["anchor"]] + fr(c.get("offset", 0)), "dur": fr(c["duration"]), **sting[id(c)],
              **({"lines": c["lines"]} if c.get("lines") else {}), **({"pos": c["pos"]} if c.get("pos") else {}),
              **({"prints": [print_spec(p) for p in c["prints"]]} if c.get("prints") else {}),
              **({"beats": [beat_spec(b) for b in c["beats"]]} if c.get("beats") else {}), **({"dim": c["dim"]} if "dim" in c else {}),
              # sfx and music lifts exist for the mix only: at becomes a film frame
              **({"sfx": [{"name": x["name"], "db": x["db"], "at": pos[c["anchor"]] + fr(c.get("offset", 0)) + fr(x["at"])} for x in c["sfx"]]} if c.get("sfx") else {}),
              **({"musicDb": c["music_db"]} if "music_db" in c else {})} for c in edl.get("cards", [])]

    shots = []
    for s in segs:
        if s["kind"] not in ("video", "photo"):
            continue
        z = s.get("zoom", [1.0, 1.0])
        shot = {"id": s["id"], "kind": s["kind"], "src": s["_media"], "from": s["_T"], "dur": s["_n"] + tails[s["id"]],
                **({"trimStart": s["_trim"]} if s["kind"] == "video" else {}),
                "fadeIn": int(s.get("xfade_in", 0)), "zoomFrom": z[0], "zoomTo": z[1], "stamp": s.get("stamp", False)}
        if s["kind"] == "photo":
            shot["fit"] = s.get("fit", "cover")
            shot["posX"], shot["posY"] = s["_pos"]
        elif s.get("focus"):
            shot["focusX"], shot["focusY"] = s["focus"]
        if s["kind"] == "video" and s.get("freeze"):  # {"at": source second of the held frame, "from": source second the hold starts at}
            fz = s["freeze"]
            shot["freezeAt"] = s["_trim"] + fr(fz["at"] - s["source_start"])
            shot["freezeFrom"] = max(0, fr(fz.get("from", fz["at"]) - s["source_start"]))
        if s["kind"] == "video" and s.get("freeze_head"):  # {"at": source second}: from the shot's start until this frame, hold on this frame
            at = s["freeze_head"]["at"]
            shot["freezeAt"] = s["_trim"] + fr(at - s["source_start"])
            shot["freezeUntil"] = fr(at - s["source_start"])
        if s["kind"] == "video" and s.get("still"):  # {"at": source second}: the whole shot holds on another moment of this source while its sound plays
            at = s["still"]["at"]
            w2 = picked[f"{s['id']}:still"]
            shot.update(src=f"win/{w2[2].name}", trimStart=0, freezeFrom=0, freezeAt=int(round((at - w2[0]) * FPS)))
        shots.append(shot)

    for s in segs:  # cutaways: this segment's sound keeps playing while its picture cuts elsewhere
        if s["kind"] != "video":
            continue
        for i, cw in enumerate(s.get("cutaways", [])):  # {"at": source second in this segment, "to": source second, "source": picture source, "from": picture source second, "zoom": [a, b]}
            n = fr(cw["to"] - cw["at"])
            w = picked[f"{s['id']}:cut{i}"]
            z = cw.get("zoom", [1.0, 1.0])
            shots.append({"id": f"{s['id']}-cut{i}", "kind": "video", "src": f"win/{w[2].name}", "from": s["_T"] + fr(cw["at"] - s["source_start"]), "dur": n,
                          "trimStart": int(round((cw["from"] - w[0]) * FPS)), "fadeIn": 0, "zoomFrom": z[0], "zoomTo": z[1], "stamp": False,
                          # The privacy gate measures a zoomed cutaway around this point, so the render has to use the same one.
                          **({"focusX": cw["focus"][0], "focusY": cw["focus"][1]} if cw.get("focus") else {})})

    location, callouts, inserts = interview_layers(edl, pos, public)
    audio_rel = edl.get("preview_audio")
    tl = {"version": ver, "fps": FPS, "width": P.width, "height": P.height, "durationInFrames": total, "shots": shots, "subs": subs,
          "tags": tags, "cards": cards, "stampText": edl.get("stamp_text", P.get("brand.stamp", "")), **({"audio": audio_rel} if audio_rel else {}),
          **({"location": location} if location else {}), **({"callouts": callouts} if callouts else {}), **({"inserts": inserts} if inserts else {})}
    tdir = P.timelines
    atomic_write(tdir / f"{name}.json", json.dumps(tl, ensure_ascii=False, indent=1))
    names = sorted(f.stem for f in tdir.glob("[!.]*.json"))  # a timeline building in parallel has a temporary .<name>.<pid>.tmp.json here
    atomic_write(tdir / "index.ts", "// Generated by build_cut.py: one Composition per timeline\n"
                 + "".join(f"import t_{n} from './{n}.json';\n" for n in names)
                 + "export const timelines = {" + ", ".join(f"'{n}': t_{n}" for n in names) + "};\n")

    srt = []
    for i, x in enumerate(subs, 1):
        srt.append(f"{i}\n{srt_time(x['from'])} --> {srt_time(x['to'])}\n{x['text']}\n" + (f"{x['en']}\n" if x.get("en") else ""))
    atomic_write(P.path("project") / f"subs-{tag}.srt", "\n".join(srt))

    # film.json feeds the score gates.
    film = {"duration": total / FPS, "dialogue_language": P.language,
            "voice_spans": [{"t0": l["at"], "t1": l["at"] + (l["source_spans"][0][1] - l["source_spans"][0][0])} for l in lines],
            "text_spans": [{"t0": c["from"] / FPS, "t1": (c["from"] + c["dur"]) / FPS, "text": " ".join(c.get("lines", []))} for c in cards],
            "shots": [{"t0": s["_T"] / FPS, "t1": (s["_T"] + s["_n"]) / FPS, "source": s.get("source", s.get("file", "card"))}
                      for s in segs],
            "throughline": edl.get("throughline", [])}
    atomic_write(P.path("music") / f"film-{tag}.json", json.dumps(film, ensure_ascii=False, indent=1))

    print(json.dumps({"version": ver, "name": name, "frames": total, "seconds": round(total / FPS, 2), "shots": len(shots), "subs": len(subs),
                      "lines": len(lines), "tags": len(tags), "cards": len(cards), "asr_failures": len(asr_failures), "asr_empty": len(asr_empty), "asr_mismatch": len(asr_mismatch), "subs_dropped": dropped,
                      "windows_missing": len(missing)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
