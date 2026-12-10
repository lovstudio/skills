#!/usr/bin/env python3
"""试听包：同一段文字，每个候选音色各念一条，响度对齐，挨个放进一个文件里给人听。

usage: audition.py SCRIPT --voice 名字=音色ID [--voice 名字=音色ID ...] --out DIR
                   [--instruction TEXT] [--rate 0] [--only n04,n05,n06]
                   [--before CLIP] [--after CLIP] [--gap 0.6] [--between 1.5] [--target-lufs -19]
                   [--from-wav 名字=WAV ...] [--ledger FILE] [--price-per-10k-chars N] [--dry-run]

试听用片子里真实的一段（--only 选句），前后接上原声（--before / --after）：单独念的短样听不出机器味，
挨着真人原声才听得出来。每个音色用同一条语气指令、同一个语速，只有音色不同。
已经有的录音用 --from-wav 名字=路径 放进来，不重新合成（比如上一部认过的那条，用来对照）。

写出：
  DIR/<名字>.wav      每个音色一条：原声 + 旁白 + 原声，旁白和原声都调到同一个响度
  DIR/audition.wav    全部按顺序连起来，中间空 --between 秒
  DIR/audition.json   每条从第几秒开始、测量结果、字数与估价
  DIR/audition.md     对比表：时长、每秒字数、停顿、音高起伏、音量起伏、是否平、估价
对比表只是测量：音高和音量起伏都不到门槛的算平，先拿掉；只有一项不到的标偏平，照常送听。好不好听由人听了定。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth_passage as sp  # noqa: E402
import voice_lib as vl  # noqa: E402


def parse_pairs(items, what):
    out = []
    for it in items or []:
        if "=" not in it:
            raise SystemExit("%s 要写成 名字=值：%s" % (what, it))
        name, value = it.split("=", 1)
        if not name.strip() or not value.strip():
            raise SystemExit("%s 要写成 名字=值：%s" % (what, it))
        out.append((name.strip(), value.strip()))
    names = [n for n, _ in out]
    if len(set(names)) != len(names):
        raise SystemExit("%s 里名字重复了" % what)
    return out


def safe_name(name):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)


def stats_for(x, text):
    r = {"seconds": round(len(x) / vl.SR, 2), "chars": len(text), "spoken_chars": vl.spoken_len(text)}
    try:
        r.update(vl.liveliness(x, vl.SR))
    except ValueError as e:
        r["error"] = str(e)
    pz = vl.pauses(x)
    r["pauses"] = {k: pz[k] for k in ("count", "total", "longest")}
    r["cps"] = round(r["spoken_chars"] / pz["span"], 2) if pz["span"] else None  # 第一个字到最后一个字，含句中停顿
    r["peak_db"] = vl.peak_db(x) if len(x) else None
    return r


def build(entries, before, after, target, gap, between):
    """entries: [(名字, 音频)]。返回 (每条的成品, 连起来的整条, 索引)。"""
    np = vl.np
    silence = np.zeros(int(gap * vl.SR))
    ctx_b = vl.match_loudness(before, target)[0] if before is not None else None
    ctx_a = vl.match_loudness(after, target)[0] if after is not None else None
    parts, index, t = [], [], 0.0
    singles = {}
    for name, x in entries:
        y, gain, method = vl.match_loudness(x, target)
        seq = []
        if ctx_b is not None:
            seq += [ctx_b, silence]
        voice_at = sum(len(s) for s in seq) / vl.SR
        seq.append(y)
        if ctx_a is not None:
            seq += [silence, ctx_a]
        one = np.concatenate(seq)
        singles[name] = one
        index.append({"name": name, "start": round(t, 2), "voice_start": round(t + voice_at, 2),
                      "end": round(t + len(one) / vl.SR, 2), "gain_db": gain, "loudness_method": method})
        parts.append(one)
        t += len(one) / vl.SR
        if between > 0:
            parts.append(np.zeros(int(between * vl.SR)))
            t += between
    if between > 0 and parts:
        parts.pop()
    return singles, np.concatenate(parts), index


def table(rows, price):
    head = "| 音色 | 音色 ID | 从第几秒 | 时长 | 每秒字数 | 停顿（次 / 最长） | 音高起伏 | 音量起伏 | 平不平 | 字数 | 估价 |\n"
    head += "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | ---: |\n"
    body = ""
    for r in rows:
        s = r["stats"]
        flat = "—" if "flat" not in s else ("平，先拿掉" if s["flat"] else ("偏平，听时留意" if s["marginal"] else "有起伏"))
        est = "已有录音" if r.get("source") == "wav" else ("缓存" if r.get("cached") else (
            "%.4f" % r["estimate"] if r.get("estimate") is not None else ("没有单价" if price is None else "—")))
        body += "| %s | %s | %.2f | %.2f 秒 | %s | %d / %.2f 秒 | %s 半音 | %s dB | %s | %d | %s |\n" % (
            r["name"], r.get("voice", "（已有录音）"), r["voice_start"], s["seconds"], s.get("cps") or "—",
            s["pauses"]["count"], s["pauses"]["longest"], s.get("pitch", "—"), s.get("loudness", "—"), flat,
            s["spoken_chars"], est)
    note = ("\n只是测量：音高起伏不到 %g 个半音、音量起伏也不到 %g dB 的算平，先拿掉；只有一项不到的算偏平，照常送听。"
            "每秒字数按第一个字到最后一个字的时长算，含句中停顿。好不好听由人听了定。\n" % (vl.FLAT_PITCH, vl.FLAT_LOUDNESS))
    return head + body + note


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script", help="旁白稿（.json 或 .txt）")
    ap.add_argument("--voice", action="append", default=[], help="名字=音色ID，可以写多个")
    ap.add_argument("--from-wav", action="append", default=[], help="名字=已有录音的路径，不重新合成")
    ap.add_argument("--out", required=True)
    ap.add_argument("--instruction", default="")
    ap.add_argument("--rate", type=int, default=0)
    ap.add_argument("--provider", default="doubao-seed-tts-2", choices=sorted(sp.PROVIDERS))
    ap.add_argument("--only", default="", help="试听哪几句，逗号分隔；用片子里真实的一段")
    ap.add_argument("--before", help="旁白前面接的原声")
    ap.add_argument("--after", help="旁白后面接的原声")
    ap.add_argument("--gap", type=float, default=0.6, help="原声和旁白之间空几秒")
    ap.add_argument("--between", type=float, default=1.5, help="两个音色之间空几秒")
    ap.add_argument("--target-lufs", type=float, default=-19.0)
    ap.add_argument("--ledger")
    ap.add_argument("--price-per-10k-chars", type=float)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--dry-run", action="store_true", help="只报每个音色的字数和估价，不发请求")
    a = ap.parse_args(argv)
    vl.need_numpy()
    voices = parse_pairs(a.voice, "--voice")
    wavs = parse_pairs(a.from_wav, "--from-wav")
    if len(voices) + len(wavs) < 2:
        raise SystemExit("试听至少要两个音色（--voice 和 --from-wav 加起来）")
    clash = {n for n, _ in voices} & {n for n, _ in wavs}
    if clash:
        raise SystemExit("名字重复了：%s" % "、".join(sorted(clash)))
    lines = vl.load_script(a.script, [x for x in a.only.split(",") if x] or None)
    text = vl.passage_text(lines)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plan = []
    for name, vid in voices:
        key = sp.cache_key(a.provider, vid, a.rate, a.instruction, text)
        cached = (out / "raw" / (key + ".pcm")).exists()
        plan.append({"name": name, "voice": vid, "cached": cached,
                     "estimate": None if cached else sp.estimate(len(text), a.price_per_10k_chars)})
    total = sum(p["estimate"] or 0 for p in plan)
    print(json.dumps({"voices": [p["name"] for p in plan] + [n for n, _ in wavs], "chars_each": len(text),
                      "to_synthesize": sum(1 for p in plan if not p["cached"]),
                      "estimate_total": round(total, 4) if a.price_per_10k_chars is not None else None},
                     ensure_ascii=False))
    for w in sp.warnings_for(a.rate, a.instruction):
        print("提醒：" + w, file=sys.stderr)
    if a.dry_run:
        return 0
    entries, rows = [], []
    for p in plan:
        try:
            audio, _sent, cached, _key = sp.synthesize(text, p["voice"], out, provider=a.provider, rate=a.rate,
                                                       instruction=a.instruction, label="audition:" + p["name"],
                                                       ledger=a.ledger, retries=a.retries, timeout=a.timeout)
        except SystemExit as e:
            if e.code == 2:
                print("缺少 %s：没有合成。可以先用 --from-wav 放已有录音。" % sp.PROVIDERS[a.provider]["env"],
                      file=sys.stderr)
            raise
        x = vl.np.frombuffer(audio, dtype="<i2").astype(vl.np.float64) / 32768
        entries.append((p["name"], x))
        rows.append(dict(p, cached=cached, source="tts", stats=stats_for(x, text)))
    for name, path in wavs:
        x = vl.read_wav48(vl.to_48k_mono(path, out))
        entries.append((name, x))
        rows.append({"name": name, "source": "wav", "path": str(path), "stats": stats_for(x, text)})
    before = vl.read_wav48(vl.to_48k_mono(a.before, out)) if a.before else None
    after = vl.read_wav48(vl.to_48k_mono(a.after, out)) if a.after else None
    singles, whole, index = build(entries, before, after, a.target_lufs, a.gap, a.between)
    for name, y in singles.items():
        vl.write_wav(out / (safe_name(name) + ".wav"), y)
    vl.write_wav(out / "audition.wav", whole)
    by = {i["name"]: i for i in index}
    for r in rows:
        r.update({k: by[r["name"]][k] for k in ("start", "voice_start", "end", "gain_db", "loudness_method")})
        r["file"] = safe_name(r["name"]) + ".wav"
    report = {"text": text, "ids": [l["id"] for l in lines], "instruction": a.instruction, "rate": a.rate,
              "target_lufs": a.target_lufs, "context": {"before": a.before, "after": a.after}, "voices": rows}
    (out / "audition.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "audition.md").write_text(table(rows, a.price_per_10k_chars), encoding="utf-8")
    for r in rows:
        s = r["stats"]
        print("%-10s 从 %6.2f 秒  每秒 %s 字  音高起伏 %s 半音  音量起伏 %s dB  %s" % (
            r["name"], r["voice_start"], s.get("cps") or "—", s.get("pitch", "—"), s.get("loudness", "—"),
            "平" if s.get("flat") else ("偏平" if s.get("marginal") else "有起伏")))
    print("试听包：%s（%d 条，共 %.1f 秒）" % (out / "audition.wav", len(rows), len(whole) / vl.SR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
