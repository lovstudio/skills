#!/usr/bin/env python3
"""查旁白念得平不平、前后像不像同一个人、快慢在不在范围里。只量，不评好不好听。

usage: voice_check.py WAV [WAV ...] [--same-voice] [--passage FULL.wav] [--takes takes.json]
                      [--reference WAV] [--min-cps 3.0] [--max-cps N] [--json OUT]

每个文件报音高起伏（半音）和音量起伏（dB），第 10 到第 90 百分位；两项都低于 10 算“平”，平的声音听起来像机器念的；
只有一项低于 10 算“偏平”，只提示，不算问题（作者认过的音色在短段落上量出过 9.5 个半音）。
--same-voice  这几个文件是同一条旁白切出来的各句：某句的音高中位数离全体超过 4 个半音，标“漂移”。
              这时不按句判平不平：两三秒的一句量不出起伏，平不平看 --passage 给的整段。
              一次合成的旁白，各句大多在 2 个半音以内，加重语气的一两句会高出 3 个多；中途换了语气指令的那段
              差出过 8 个半音，听着像换了一个人。分几次合成带来的 2 到 3 个半音的差，这道检查抓不住，只能靠一次
              合成来避免。标了漂移的，整段重新合成，不单补那几句。
--passage     整段旁白（synth_passage.py 写的 NAME.wav）：在它上面判平不平。
--takes       slice_lines.py 写的 takes.json：每句的每秒字数低于 --min-cps 算问题，可能多念了东西（比如把写进
              正文的指令念了出来）。偏快不判：作者认过并发布的一条旁白，29 句的中位数是每秒 5.96 字；
              给了 --max-cps 才把更快的句子列为提示。
--reference   上一版认过的整段旁白：报这次全体的音高中位数比它高或低几个半音。同一个音色、同一条指令，两次整段
              合成之间也差过近 2 个半音；超过 1.5 个半音时请人听一下，这一项不判对错。
有问题时退出码为 3。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_lib as vl  # noqa: E402

REFERENCE_NOTE = 1.5  # 半音


def judge_flat(r, findings, notes):
    if r["flat"]:
        findings.append({"code": "flat", "file": r["file"],
                         "message": "音高起伏 %.1f 半音、音量起伏 %.1f dB，平" % (r["pitch"], r["loudness"])})
    elif r["marginal"]:
        notes.append({"code": "marginal", "file": r["file"],
                      "message": "音高起伏 %.1f 半音、音量起伏 %.1f dB，偏平，听一下" % (r["pitch"], r["loudness"])})


def check(paths, same_voice=False, takes=None, reference=None, min_cps=3.0, max_cps=None, passage=None):
    rows, findings, notes = [], [], []
    whole = None
    if passage:
        x, rate = vl.read_wav(passage)
        whole = dict(file=Path(passage).name, **vl.liveliness(x, rate))
        judge_flat(whole, findings, notes)
    for p in paths:
        x, rate = vl.read_wav(p)
        r = {"file": Path(p).name}
        try:
            r.update(vl.liveliness(x, rate))
        except ValueError as e:
            r["error"] = str(e)
            findings.append({"code": "unmeasured", "file": r["file"], "message": str(e)})
            rows.append(r)
            continue
        if not same_voice:
            judge_flat(r, findings, notes)
        elif "flat" in r:
            r["flat"] = r["marginal"] = None  # 逐句不判平不平，免得报告里留着没用的 true
        rows.append(r)
    measured = [r for r in rows if "median_hz" in r]
    middle = None
    if same_voice and measured:
        middle = float(vl.np.median([r["median_hz"] for r in measured]))
        for r in measured:
            r["drift_st"] = vl.semitones(r["median_hz"], middle)
            r["drift"] = abs(r["drift_st"]) > vl.DRIFT
            if r["drift"]:
                findings.append({"code": "drift", "file": r["file"],
                                 "message": "音高中位数离全体 %+.1f 个半音，像换了一个人" % r["drift_st"]})
    if takes:
        d = json.loads(Path(takes).read_text(encoding="utf-8"))
        lines = d.get("lines", d)
        for lid, t in lines.items():
            cps = t.get("cps")
            if cps is None:
                continue
            if cps < min_cps:
                findings.append({"code": "pace_low", "file": t.get("wav", lid),
                                 "message": "每秒 %.2f 字，低于 %.1f：听一下是不是多念了东西" % (cps, min_cps)})
            elif max_cps is not None and cps > max_cps:
                notes.append({"code": "pace_high", "file": t.get("wav", lid),
                              "message": "每秒 %.2f 字，高于 %.1f：听一下有没有吞字" % (cps, max_cps)})
    ref = None
    if reference:
        x, rate = vl.read_wav(reference)
        rr = vl.liveliness(x, rate)
        now = middle if middle is not None else (
            float(vl.np.median([r["median_hz"] for r in measured])) if measured else None)
        if now is not None:
            shift = vl.semitones(now, rr["median_hz"])
            ref = {"file": Path(reference).name, "reference_hz": rr["median_hz"], "now_hz": round(now, 1),
                   "shift_st": shift, "listen": abs(shift) > REFERENCE_NOTE}
    return {"passage": whole, "files": rows, "median_hz": round(middle, 1) if middle is not None else None, "reference": ref,
            "findings": findings, "notes": notes, "ok": not findings}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wav", nargs="+")
    ap.add_argument("--same-voice", action="store_true", help="这些文件是同一条旁白的各句，查漂移")
    ap.add_argument("--takes", help="slice_lines.py 的 takes.json，查每秒字数")
    ap.add_argument("--reference", help="上一版认过的整段旁白，比整体音高")
    ap.add_argument("--passage", help="整段旁白，在它上面判平不平")
    ap.add_argument("--min-cps", type=float, default=3.0)
    ap.add_argument("--max-cps", type=float, help="给了才把更快的句子列为提示")
    ap.add_argument("--json", help="结果写成 JSON")
    a = ap.parse_args(argv)
    vl.need_numpy()
    res = check(a.wav, a.same_voice, a.takes, a.reference, a.min_cps, a.max_cps, a.passage)
    if res["passage"]:
        w = res["passage"]
        print("整段 %-23s 音高起伏 %4.1f 半音  音量起伏 %4.1f dB  中位 %5.1f Hz  %s" % (
            w["file"][:23], w["pitch"], w["loudness"], w["median_hz"],
            "平" if w["flat"] else ("偏平" if w["marginal"] else "有起伏")))
    for r in res["files"]:
        if "error" in r:
            print("%-28s 量不出：%s" % (r["file"][:28], r["error"]))
            continue
        judged = "" if a.same_voice else ("  平" if r["flat"] else ("  偏平" if r["marginal"] else "  有起伏"))
        line = "%-28s 音高起伏 %4.1f 半音  音量起伏 %4.1f dB  中位 %5.1f Hz%s" % (
            r["file"][:28], r["pitch"], r["loudness"], r["median_hz"], judged)
        if "drift_st" in r:
            line += "  离全体 %+5.1f 半音%s" % (r["drift_st"], "  漂移" if r["drift"] else "")
        print(line)
    if res["median_hz"] is not None:
        print("全体音高中位数 %.1f Hz" % res["median_hz"])
    if res["reference"]:
        rf = res["reference"]
        print("和上一版（%s，%.1f Hz）比：%+.2f 个半音%s" % (rf["file"], rf["reference_hz"], rf["shift_st"],
                                                    "，请人听一下" if rf["listen"] else ""))
    for f in res["findings"]:
        print("问题 %-10s %s：%s" % (f["code"], f["file"], f["message"]))
    for n in res["notes"]:
        print("提示 %-10s %s：%s" % (n["code"], n["file"], n["message"]))
    if res["ok"]:
        print("没有问题。")
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if res["ok"] else 3


if __name__ == "__main__":
    sys.exit(main())
