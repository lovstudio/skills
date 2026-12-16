#!/usr/bin/env python3
"""Dialogue QC on a built film: transcribe the whole dialogue track and each line again, compare with the subtitles, scan for banned terms.

  "$PY" scripts/qc_dialogue.py [VERSION] [NAME] [--model v3] [--project project.json]

VERSION defaults to the timeline's and NAME to main; a single argument that names an existing timeline is taken as NAME.
Reads <paths.audio>/dialogue-<tag>.wav, voice-<tag>.json and the timeline <NAME>.json; writes <paths.qc>/dialogue-<tag>.json.
Exits 1 when a banned term is heard.

Banned terms come from privacy.banned_terms in project.json and match as text and as pinyin, because transcription writes
proper nouns as homophones. A clean result covers only the listed terms, so the film still has to be listened to.
"""
from __future__ import annotations

import argparse
import difflib
import fcntl
import json
import os
import re
import sys
import tempfile
import wave
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np
import opencc

from privacy import term_hits, term_matchers
from project_config import add_project_arg, load_project, write_text

PUNCT = re.compile(r"[\s，。、！？,.!?：:；;“”\"'‘’（）()…—\-·~～]")
PAD_S = 0.25  # each line is cut with this much on both sides, clamped to the film
T2S = opencc.OpenCC("t2s").convert


def norm(s: str) -> str:
    return PUNCT.sub("", T2S(s)).lower()


def load(path, t0: float, t1: float):
    with wave.open(str(path)) as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        w.setpos(int(t0 * sr))
        x = np.frombuffer(w.readframes(int((t1 - t0) * sr)), {2: np.int16, 4: np.int32}[sw]).astype(np.float32) / (2 ** (8 * sw - 1))
    return x.reshape(-1, ch).mean(1), sr


def read_json(path, what: str) -> dict:
    if not path.is_file():
        raise SystemExit(f"{what} not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("version", nargs="?", metavar="VERSION", help="version in artifact names (default: the timeline's version)")
    ap.add_argument("name", nargs="?", metavar="NAME", help="timeline name: main (default) or a clip key")
    ap.add_argument("--model", default="v3", help="model alias under asr.models (default: v3)")
    a = ap.parse_args()
    project = load_project(a.project)
    version, name = a.version, a.name
    if name is None and version and (project.timelines / f"{version}.json").is_file():
        version, name = None, version
    name = name or "main"
    tl = read_json(project.timelines / f"{name}.json", "timeline")
    version = version or tl.get("version") or project.version
    tag = project.tag(name, version)
    wav = project.path("audio") / f"dialogue-{tag}.wav"
    if not wav.is_file():
        raise SystemExit(f"dialogue track not found: {wav}")
    voice = read_json(project.path("audio") / f"voice-{tag}.json", "voice list")
    matchers = term_matchers(project)
    if not any(matchers):
        print("privacy.banned_terms 未配置：只算字错率，禁用词没有扫描")

    model = project.asr_model(a.model)
    if Path(model).is_dir():
        os.environ.setdefault("HF_HUB_OFFLINE", "1")  # a local model needs no hub lookup, which can stall behind a proxy
    import mlx_whisper

    lock = project.path("asr") / ".gpu.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)

    def transcribe(x, sr: int) -> tuple:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            tmp = f.name
        with wave.open(tmp, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
        with open(lock, "a") as lk:  # the same queue as asr_window.py: two transcriptions at once exhaust the GPU. "a", because "w" would truncate through a link
            fcntl.flock(lk, fcntl.LOCK_EX)
            r = mlx_whisper.transcribe(tmp, path_or_hf_repo=model, language=project.language, condition_on_previous_text=False, verbose=None)
        os.unlink(tmp)
        return T2S(r["text"]), r["segments"]

    def banned(text: str) -> list:
        return term_hits(text, matchers)

    report = {"version": version, "segments": [], "full": {}}
    with wave.open(str(wav)) as w:
        dur = w.getnframes() / w.getframerate()
    x, sr = load(wav, 0, dur)
    full_text, full_segs = transcribe(x, sr)
    report["full"] = {"text": full_text, "banned": banned(full_text),
                      "segments": [{"t0": round(s["start"], 2), "t1": round(s["end"], 2), "text": T2S(s["text"])} for s in full_segs]}

    fps = tl["fps"]
    shots = {s["id"]: s for s in tl["shots"]}
    for ln in voice["lines"]:
        if ln["id"] not in shots:
            raise SystemExit(f"voice line {ln['id']} has no shot in the timeline: rebuild it first")
        at = ln["at"]
        d = ln["source_spans"][0][1] - ln["source_spans"][0][0]
        piece, _ = load(wav, max(0, at - PAD_S), min(dur, at + d + PAD_S))
        text, _ = transcribe(piece, sr)
        f0 = shots[ln["id"]]["from"]
        f1 = f0 + int(round(d * fps))
        ref = "".join(s["text"] for s in tl["subs"] if f0 <= s["from"] < f1 - 3)
        cer = None
        if norm(ref):
            cer = round(1 - difflib.SequenceMatcher(None, norm(ref), norm(text), autojunk=False).ratio(), 3)
        report["segments"].append({"id": ln["id"], "at": round(at, 2), "dur": round(d, 2), "asr": text, "subs": ref, "cer_like": cer, "banned": banned(text),
                                   **({"bleeps": ln["bleeps"]} if ln.get("bleeps") else {})})

    report["banned_total"] = sum(len(s["banned"]) for s in report["segments"]) + len(report["full"]["banned"])
    write_text(project.path("qc") / f"dialogue-{tag}.json", json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({"banned_total": report["banned_total"], "full_banned": report["full"]["banned"],
                      "worst": sorted([(s["id"], s["cer_like"]) for s in report["segments"] if s["cer_like"] is not None], key=lambda v: -v[1])[:8]},
                     ensure_ascii=False))
    sys.exit(1 if report["banned_total"] else 0)


if __name__ == "__main__":
    main()
