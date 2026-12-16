#!/usr/bin/env python3
"""Transcribe one time span of a source, or of any media file, with word timestamps and a cache shared by all scripts.

  "$PY" scripts/asr_window.py SRC START END [--model v3] [--prompt none|plain] [--cache-only] [--project project.json]

SRC is a source name from project.json, or a path to a media file such as a rendered mix. Output is JSON on stdout, with
times absolute to SRC and text in simplified Chinese. The cache key is <src>_<start>_<end>.<model>.<prompt>.json under
paths.asr/windows; a file path keys on path, size and mtime.

--cache-only reads the cache and fails on a miss, without extracting audio or loading a model.

asr.models maps an alias to a local directory or a Hugging Face repo. A repo already in the Hugging Face cache loads from its
local snapshot, so no window makes an online check once the model is on disk.

A file lock serialises model use, so concurrent builds queue instead of loading several large models into memory.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import opencc

from project_config import add_project_arg, load_project

MAX_WINDOW_S = 120
# Measured: on short windows large-v3 with an initial_prompt tends to hallucinate sign-off boilerplate, so the default is no prompt.
PROMPTS = {"none": None, "plain": "以下是普通话的句子，使用简体中文。"}


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def cut_wav(in_file: str, start: float, end: float, wav: Path) -> None:
    tmp = wav.with_name(f".{wav.stem}.{os.getpid()}.tmp.wav")
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start}", "-t", f"{end - start}",
                        "-i", in_file, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)])
    if r.returncode:
        tmp.unlink(missing_ok=True)
        sys.exit(f"ffmpeg could not cut {in_file}: exit status {r.returncode}")
    os.replace(tmp, wav)


def transcribe(wav: Path, model: str, language: str, prompt: str | None) -> dict:
    if Path(model).is_dir():
        os.environ.setdefault("HF_HUB_OFFLINE", "1")  # a local model needs no hub lookup
    import mlx_whisper  # slow to import and needs Apple GPU memory: only loaded on a real cache miss

    return mlx_whisper.transcribe(str(wav), path_or_hf_repo=model, language=language,
                                  initial_prompt=prompt, word_timestamps=True,
                                  condition_on_previous_text=False, verbose=None)


def cache_record(r: dict, a: argparse.Namespace) -> dict:
    conv = opencc.OpenCC("t2s").convert
    return {"src": a.src, "start": a.start, "end": a.end, "model": a.model, "prompt": a.prompt,
            "text": conv(r["text"]),
            "segments": [{"start": round(a.start + s["start"], 2), "end": round(a.start + s["end"], 2),
                          "text": conv(s["text"]), "avg_logprob": round(s.get("avg_logprob", 0), 2),
                          "no_speech_prob": round(s.get("no_speech_prob", 0), 2),
                          "words": [{"w": conv(w["word"]), "s": round(a.start + w["start"], 2),
                                     "e": round(a.start + w["end"], 2), "p": round(w.get("probability", 0), 2)}
                                    for w in s.get("words", [])]} for s in r["segments"]]}


def main():
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("src", help="source name, or a path to a media file")
    ap.add_argument("start", type=float, help="start, seconds")
    ap.add_argument("end", type=float, help="end, seconds")
    ap.add_argument("--model", default="v3", help="model alias from asr.models (part of the cache key)")
    ap.add_argument("--prompt", default="none", choices=sorted(PROMPTS))
    ap.add_argument("--cache-only", action="store_true", help="read the cache only; a miss is an error")
    a = ap.parse_args()
    if a.end <= a.start or a.end - a.start > MAX_WINDOW_S:
        sys.exit(f"window must be 0-{MAX_WINDOW_S} s")

    project = load_project(a.project)
    win_dir = project.path("asr") / "windows"
    src_path = Path(a.src)
    if src_path.is_file():
        st = src_path.stat()
        digest = hashlib.sha1(f"{src_path.resolve()}:{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:10]
        key, in_file = f"file{digest}_{a.start:.2f}_{a.end:.2f}", str(src_path)
    else:
        key, in_file = f"{a.src}_{a.start:.2f}_{a.end:.2f}", str(project.wav_16k(a.src))
    out = win_dir / f"{key}.{a.model}.{a.prompt}.json"

    if not out.exists():
        if a.cache_only:
            sys.exit(f"no cached window ASR: {out.name}")
        model = project.asr_model(a.model)
        win_dir.mkdir(parents=True, exist_ok=True)
        wav = win_dir / f"{key}.wav"
        if not wav.exists():
            cut_wav(in_file, a.start, a.end, wav)
        with open(project.path("asr") / ".gpu.lock", "a") as lock:  # "a", because "w" would truncate through a link
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not out.exists():  # another process may have finished this window while this one queued
                r = transcribe(wav, model, project.language, PROMPTS[a.prompt])
                atomic_write(out, json.dumps(cache_record(r, a), ensure_ascii=False))
    print(out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
