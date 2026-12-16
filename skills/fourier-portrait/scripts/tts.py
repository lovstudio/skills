"""Narration lines -> per-line WAV files with Doubao Seed-TTS 2.0 (Volcengine).

Each line is cached by speaker, rate and text under <cache>/, so a rerun with unchanged lines makes
no request. The key is read only from VOICENGINE_API_KEY and never printed. The provider bills per
character; every request is appended to the optional ledger.
Adapted from lov-koubo-media-creator's tts.py (same author, MIT).
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
import uuid
from pathlib import Path

URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
SR = 48000
DEFAULT_SPEAKER = "zh_male_jieshuoxiaoming_uranus_bigtts"


def synth(text, speaker, rate):
    body = json.dumps({"user": {"uid": "fourier-portrait"}, "req_params": {
        "text": text, "speaker": speaker,
        "audio_params": {"format": "mp3", "sample_rate": 24000, "speech_rate": rate}}}).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "X-Api-Key": os.environ["VOICENGINE_API_KEY"], "X-Api-Resource-Id": "seed-tts-2.0",
        "X-Api-Request-Id": str(uuid.uuid4()), "Content-Type": "application/json"})
    raw = urllib.request.urlopen(req, timeout=120).read().decode()
    audio = b""
    for line in raw.splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        if d.get("code") not in (0, 20000000, None):
            raise RuntimeError(line[:200])
        if d.get("data"):
            audio += base64.b64decode(d["data"])
    if not audio:
        raise RuntimeError("empty audio: " + raw[:200])
    return audio


def to_wav(mp3: bytes, out: Path):
    """Trim leading/trailing silence, resample to 48 kHz mono."""
    with tempfile.NamedTemporaryFile(suffix=".mp3") as f:
        f.write(mp3)
        f.flush()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f.name, "-af",
                        "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
                        "silenceremove=start_periods=1:start_threshold=-45dB,areverse",
                        "-ac", "1", "-ar", str(SR), str(out)], check=True)


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def synthesize(lines, cache: Path, *, speaker=DEFAULT_SPEAKER, rate=10, ledger: Path | None = None, dry_run=False):
    """lines: [{"text", "say"?}] -> [{"wav", "seconds"}]; `say` overrides the spoken form of `text`."""
    cache.mkdir(parents=True, exist_ok=True)
    out, need = [], []
    for ln in lines:
        spoken = ln.get("say") or ln["text"]
        key = hashlib.sha1(f"{speaker}|{rate}|{spoken}".encode()).hexdigest()[:12]
        wav = cache / f"{key}.wav"
        out.append({"wav": wav, "spoken": spoken})
        if not wav.exists():
            need.append((spoken, wav))
    chars = sum(len(s) for s, _ in need)
    if dry_run:
        return {"requests": len(need), "chars": chars, "cached": len(lines) - len(need)}
    if need and not os.environ.get("VOICENGINE_API_KEY"):
        raise SystemExit(f"{len(need)} narration lines need VOICENGINE_API_KEY (or pass --narration none)")
    for spoken, wav in need:
        to_wav(synth(spoken, speaker, rate), wav)
        if ledger:
            ledger.parent.mkdir(parents=True, exist_ok=True)
            with open(ledger, "a") as f:
                f.write(json.dumps({"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                    "service": "volcengine-seed-tts-2.0", "speaker": speaker, "chars": len(spoken)},
                                   ensure_ascii=False) + "\n")
    for o in out:
        o["seconds"] = duration(o["wav"])
    return out
