#!/usr/bin/env python3
"""Generate one instrumental music candidate with Google Lyria 3 through OpenRouter.

  python3 bgm.py --prompt "Instrumental ... no vocals ..." --out work/music/a [--ledger work/costs.jsonl]

Observed 2026-10/11: about $0.08 per full track with google/lyria-3-pro-preview. Tell the user the
unit price before the first paid call. The request streams; audio arrives as delta.audio.data chunks
(MP3 bytes even when WAV is asked). A stream that ends with only structure text and no audio is a
failed call: retry once. The key is read only from OPENROUTER_API_KEY and never printed.
Adapted from lov-koubo-media-creator's gen_bgm.py (same author, MIT).
"""
import argparse
import base64
import datetime
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://openrouter.ai/api/v1/chat/completions"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--model", default="google/lyria-3-pro-preview")
    ap.add_argument("--out", required=True, help="output path without extension")
    ap.add_argument("--ledger")
    a = ap.parse_args()
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set")
    body = {"model": a.model, "modalities": ["text", "audio"], "stream": True, "audio": {"format": "wav"},
            "messages": [{"role": "user", "content": a.prompt}]}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    t0 = time.time()
    audio, usage, status = bytearray(), None, "ok"
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                ev = json.loads(payload)
                usage = ev.get("usage") or usage
                for c in ev.get("choices") or []:
                    au = (c.get("delta") or {}).get("audio") or {}
                    if au.get("data"):
                        audio.extend(base64.b64decode(au["data"]))
    except urllib.error.HTTPError as e:
        status = f"http {e.code}"
        print(status, e.read()[:300])
    head = bytes(audio[:12])
    ext = ("mp3" if head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2") else
           "wav" if head[:4] == b"RIFF" else "ogg" if head[:4] == b"OggS" else "bin")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if audio:
        out.with_suffix("." + ext).write_bytes(bytes(audio))
    elif status == "ok":
        status = "no-audio"
    cost = (usage or {}).get("cost")
    if a.ledger:
        Path(a.ledger).parent.mkdir(parents=True, exist_ok=True)
        with open(a.ledger, "a") as f:
            f.write(json.dumps({"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                "service": "openrouter", "model": a.model, "item": out.name, "status": status,
                                "cost_usd": cost}, ensure_ascii=False) + "\n")
    print(json.dumps({"status": status, "file": str(out.with_suffix("." + ext)) if audio else None,
                      "bytes": len(audio), "cost_usd": cost, "seconds": round(time.time() - t0, 1)}))
    if status != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
