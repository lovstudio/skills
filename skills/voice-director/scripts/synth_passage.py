#!/usr/bin/env python3
"""把整段旁白放进一次请求合成：一个音色、一条语气指令管到底，前后才像同一个人念的。

usage: synth_passage.py SCRIPT --voice ID --out DIR --name NAME
                        [--instruction TEXT] [--rate 0] [--provider doubao-seed-tts-2]
                        [--only n01,n02] [--ledger FILE] [--price-per-10k-chars N]
                        [--retries 3] [--timeout 300] [--dry-run]

各句的念法用换行连起来，一次发出去。分句合成每句的起调和力度都重新开始，听得出接缝；分几次合成，
同一个音色、同一条指令，音高也会差出几个半音。所以改了一句稿也整段重新合成，不单补那一句。

写出：
  DIR/NAME.wav   48 kHz 单声道 16 位，服务返回什么就是什么，不剪停顿
  DIR/NAME.json  请求参数、发出去的全文、时长、语速、服务返回的逐字时间（切句要用）
原始音频按“服务商 + 音色 + 语速 + 指令 + 全文”缓存在 DIR/raw，参数不变重跑不花钱。

密钥只从环境变量读（豆包：VOICENGINE_API_KEY），不打印、不写进任何文件。没有密钥时停下并报告缺这一项。
--ledger 记账：每发出一次请求记一行（含失败的那次：连接中途断掉的请求也可能已经计费）。
--price-per-10k-chars 给了单价才报估价；单价以服务商的计费页或控制台为准，没给就只报字数。
--dry-run 只报字数和估价，不发请求。
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.request
import uuid
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_lib as vl  # noqa: E402


def _doubao_request(text, voice, rate, instruction, sample_rate=vl.SR):
    """豆包语音合成 2.0 的 HTTP 单向流式接口（v3）。语气指令放在 additions.context_texts 第一条。"""
    additions = {"disable_markdown_filter": False}
    if instruction:
        additions["context_texts"] = [instruction]
    body = {
        "user": {"uid": "lov-voice-director"},
        "req_params": {
            "text": text,
            "speaker": voice,
            "audio_params": {"format": "pcm", "sample_rate": sample_rate, "speech_rate": int(rate),
                             "enable_subtitle": True},
            "additions": json.dumps(additions, ensure_ascii=False),
        },
    }
    headers = {"X-Api-Resource-Id": "seed-tts-2.0", "Content-Type": "application/json"}
    return json.dumps(body, ensure_ascii=False).encode("utf-8"), headers


def _doubao_parse(raw):
    """接口按行返回 JSON：音频分块 base64 放在 data，带时间的句子放在 sentence。"""
    audio, sentences = b"", []
    for line in raw.splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        if d.get("code") not in (0, 20000000, None):
            raise RuntimeError("服务返回错误 %s：%s" % (d.get("code"), str(d.get("message", ""))[:200]))
        if d.get("data"):
            audio += base64.b64decode(d["data"])
        if d.get("sentence"):
            sentences.append(d["sentence"])
    if not audio:
        raise RuntimeError("服务没有返回音频")
    return audio, sentences


PROVIDERS = {
    "doubao-seed-tts-2": {
        "url": "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
        "env": "VOICENGINE_API_KEY",
        "key_header": "X-Api-Key",
        "request": _doubao_request,
        "parse": _doubao_parse,
    },
}


def cache_key(provider, voice, rate, instruction, text):
    s = "%s|%s|%d|%s|%s|pcm48" % (provider, voice, int(rate), instruction, text)
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def estimate(chars, price_per_10k):
    return None if price_per_10k is None else round(chars * price_per_10k / 10000, 4)


def send(url, body, headers, timeout):
    """发一次请求，返回响应文本。测试里替换它。"""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def ledger_line(path, row):
    if not path:
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def synthesize(text, voice, out_dir, *, provider="doubao-seed-tts-2", rate=0, instruction="", label="",
               ledger=None, retries=3, timeout=300, sleep=time.sleep):
    """合成或取缓存，返回 (pcm 字节, 句子时间, 是否来自缓存, 缓存键)。"""
    spec = PROVIDERS[provider]
    raw_dir = Path(out_dir) / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    key = cache_key(provider, voice, rate, instruction, text)
    pcm_path, meta_path = raw_dir / (key + ".pcm"), raw_dir / (key + ".json")
    if pcm_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else []
        return pcm_path.read_bytes(), meta, True, key
    api_key = os.environ.get(spec["env"])
    if not api_key:
        raise SystemExit(2)
    body, headers = spec["request"](text, voice, rate, instruction)
    last = None
    for attempt in range(1, retries + 1):
        h = dict(headers)
        h[spec["key_header"]] = api_key
        h["X-Api-Request-Id"] = str(uuid.uuid4())
        row = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "provider": provider, "voice": voice,
               "label": label, "chars": len(text), "rate": int(rate), "attempt": attempt}
        try:
            audio, sentences = spec["parse"](send(spec["url"], body, h, timeout))
        except Exception as e:  # noqa: BLE001 - 整段重试，不拆开补
            last = e
            row.update(status="failed", error="%s: %s" % (type(e).__name__, str(e)[:160]),
                       note="请求已发出，可能已计费")
            ledger_line(ledger, row)
            print("第 %d 次失败：%s" % (attempt, row["error"]), file=sys.stderr)
            if attempt < retries:
                sleep(3 + 4 * (attempt - 1))
            continue
        row["status"] = "ok"
        ledger_line(ledger, row)
        pcm_path.write_bytes(audio)
        meta_path.write_text(json.dumps(sentences, ensure_ascii=False), encoding="utf-8")
        return audio, sentences, False, key
    raise RuntimeError("整段合成 %d 次都失败：%s" % (retries, last))


def render(name, out_dir, audio, sentences, *, provider, voice, rate, instruction, lines, text, key):
    """把 PCM 写成 WAV，并写出这次合成的说明。"""
    np = vl.np
    pcm = np.frombuffer(audio, dtype="<i2")
    out = Path(out_dir)
    with wave.open(str(out / (name + ".wav")), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(vl.SR)
        w.writeframes(pcm.tobytes())
    x = pcm.astype(np.float64) / 32768
    dur = len(x) / vl.SR
    info = {"name": name, "provider": provider, "voice": voice, "rate": int(rate), "instruction": instruction,
            "ids": [l["id"] for l in lines], "lines": lines, "text": text, "dur": round(dur, 3), "chars": len(text),
            "spoken_chars": vl.spoken_len(text), "cps": round(vl.spoken_len(text) / dur, 2) if dur else None,
            "peak_db": vl.peak_db(x) if len(x) else None, "raw": key, "wav": name + ".wav", "sentences": sentences}
    (out / (name + ".json")).write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return info


def warnings_for(rate, instruction):
    out = []
    if int(rate) < 0:
        out.append("语速调慢了（%d）。调慢过的旁白被听成过机器念的；要慢，写进语气指令。" % int(rate))
    if not instruction:
        out.append("没有语气指令。没有指令的旁白被听成过机器念的；写一句像谁在讲、什么口气、不要什么。")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script", help="旁白稿（.json 或 .txt）")
    ap.add_argument("--voice", required=True, help="服务商的音色 ID")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--name", required=True, help="输出文件名（不带扩展名）")
    ap.add_argument("--instruction", default="", help="语气指令：像谁在讲、什么口气、不要什么")
    ap.add_argument("--rate", type=int, default=0, help="语速参数，默认 0；不往慢里调")
    ap.add_argument("--provider", default="doubao-seed-tts-2", choices=sorted(PROVIDERS))
    ap.add_argument("--only", default="", help="只念这些 id，逗号分隔（试听用；正式合成念全部）")
    ap.add_argument("--ledger", help="记账文件（JSON Lines）")
    ap.add_argument("--price-per-10k-chars", type=float, help="每万字符的单价，用来报估价")
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--dry-run", action="store_true", help="只报字数和估价，不发请求")
    a = ap.parse_args(argv)
    vl.need_numpy()
    lines = vl.load_script(a.script, [x for x in a.only.split(",") if x] or None)
    text = vl.passage_text(lines)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    key = cache_key(a.provider, a.voice, a.rate, a.instruction, text)
    cached = (out / "raw" / (key + ".pcm")).exists()
    head = {"name": a.name, "lines": len(lines), "chars": len(text), "spoken_chars": vl.spoken_len(text),
            "cached": cached, "estimate": None if cached else estimate(len(text), a.price_per_10k_chars)}
    if head["estimate"] is None and not cached and a.price_per_10k_chars is None:
        head["estimate_note"] = "没有单价，只报字数"
    print(json.dumps(head, ensure_ascii=False))
    for w in warnings_for(a.rate, a.instruction):
        print("提醒：" + w, file=sys.stderr)
    if a.dry_run:
        return 0
    try:
        audio, sentences, cached, key = synthesize(text, a.voice, out, provider=a.provider, rate=a.rate,
                                                   instruction=a.instruction, label=a.name, ledger=a.ledger,
                                                   retries=a.retries, timeout=a.timeout)
    except SystemExit as e:
        if e.code == 2:
            print("缺少 %s：没有合成。旁白停在这里，请先配好密钥（只放环境变量）。" % PROVIDERS[a.provider]["env"],
                  file=sys.stderr)
        raise
    info = render(a.name, out, audio, sentences, provider=a.provider, voice=a.voice, rate=a.rate,
                  instruction=a.instruction, lines=lines, text=text, key=key)
    print("%s  %.2f 秒  每秒 %.2f 字  峰值 %.1f dB  带时间的句子 %d  %s" % (
        a.name, info["dur"], info["cps"] or 0, info["peak_db"] or -120, len(sentences), "缓存" if cached else "新合成"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
