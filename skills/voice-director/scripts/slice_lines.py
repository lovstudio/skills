#!/usr/bin/env python3
"""把整段一次合成的旁白切成一句一个文件。不重新合成任何一句。

usage: slice_lines.py PASSAGE.json --out DIR [--thr -45] [--tol 0.45] [--asr auto|mlx|none]
                      [--asr-model MODEL] [--min-match 0.9]

PASSAGE.json 是 synth_passage.py 写的说明，同目录下有它的 WAV。

切法：
1. 服务返回的逐字时间按换行归到各句，只用来定“在哪儿找切点”。两个常见的偏差照顾到了：
   换行被交给了下一句的开头（"\\n可是……"），这句仍算上一句结束；某句的第一小句服务没给时间，
   但音频里有，这句就从上一句结束后 0.25 秒算起，并把缺的字说出来。
2. 真正的切点由音频定：在服务给的句末附近（--tol 秒内）找 150 毫秒以上的静音，切在静音中点。
   句中的停顿可能比句间的还长，所以找离句末最近的那段，不找最长的。
3. 每句只裁到有声的部分，前留 60 毫秒、后留 120 毫秒；句中停顿原样保留。

写出 DIR/<id>.wav（48 kHz 单声道）和 DIR/takes.json：每句的时长、每秒字数、句中停顿、在整段里的位置、
和下一句之间的静音、服务时间的偏差，以及“覆盖检查”：整段里有没有声音落在所有句子之外（切丢了字）。
--asr 回听：mlx 用 mlx-whisper 转写每句，去掉标点、归一常见同音字（他她它、的地得）后和原文比相似度，
低于 --min-match 的标出来；--asr-model 可以给 Hugging Face 上的模型名，也可以给本机的模型目录；
auto 时装了 mlx-whisper 才做，没装就跳过并写明；回听出错时切好的文件照样留下，原因写进 takes.json。
给的是模型名、本机 Hugging Face 缓存里又已经有这个模型时，直接用缓存目录，不联网（试跑时联网取模型那一步撞上过
代理报错）；缓存里没有才下载。
"""
import argparse
import difflib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_lib as vl  # noqa: E402

CN = "零一二三四五六七八九"
# 转写常把这些同音字互换，比较前先归一：他她它、的地得，“两”按“二”算。
HOMOPHONES = str.maketrans("她它地得两", "他他的的二")


def lines_from_timings(ids, text, sentences):
    """服务的句子时间 → 每句的大致起止（秒）。返回 (列表, 说明)。"""
    groups, cur = [], []
    for s in sentences:
        if not s.get("words"):  # 流的最后常有一个空句子
            continue
        if s.get("text", "").startswith("\n") and cur:
            groups.append(cur)
            cur = []
        cur.append(s)
        if s.get("text", "").endswith("\n"):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    if len(groups) != len(ids):
        raise SystemExit("服务的时间分出 %d 句，稿子是 %d 句：先核对换行和念法" % (len(groups), len(ids)))
    texts = text.split("\n")
    res, notes = [], []
    for lid, want, group in zip(ids, texts, groups):
        got = "".join(s["text"] for s in group).strip()
        want = want.strip()
        words = [w for s in group for w in s["words"]]
        start, end = float(words[0]["startTime"]), float(words[-1]["endTime"])
        if got != want:
            if not (want.endswith(got) and res):
                raise SystemExit("%s 的文字和服务返回的对不上：%r / %r" % (lid, want[:30], got[:30]))
            start = res[-1]["end"] + 0.25
            notes.append("%s：服务没给“%s”的时间，这句从 %s 结束后算起" % (lid, want[: len(want) - len(got)], res[-1]["id"]))
        res.append({"id": lid, "start": round(start, 3), "end": round(end, 3)})
    return res, notes


def find_cuts(db, approx, thr, tol):
    """每两句之间的切点（帧号）：离上一句句末最近、长于 150 毫秒的静音段的中点。"""
    quiet = vl.runs(db <= thr)
    cuts = [0]
    for m in approx[:-1]:
        end = m["end"] * 100
        cand = [(abs(s - end), s, e) for s, e in quiet if e - s >= 15 and abs(s - end) <= tol * 100]
        if not cand:
            raise SystemExit("%s 句末 %.2f 秒附近（±%.2f 秒）没有 150 毫秒以上的静音：可以放宽 --tol，"
                             "或者这两句念连了，回到稿子加标点后整段重新合成" % (m["id"], m["end"], tol))
        _, s, e = min(cand)
        cuts.append((s + e) // 2)
    cuts.append(len(db))
    return cuts


def norm(s):
    return re.sub(r"[^一-鿿A-Za-z0-9]", "", s).lower().translate(HOMOPHONES)


def digits(s):
    return "".join(str(CN.index(c)) if c in CN else c for c in s)


def similarity(hyp, refs):
    return round(max(difflib.SequenceMatcher(None, digits(norm(hyp)), digits(norm(r))).ratio() for r in refs), 3)


def slice_passage(x, approx, out, thr=vl.SPEECH_DB, tol=0.45):
    """按切点切句并写文件，返回 takes 和覆盖检查。"""
    np = vl.np
    db = vl.frame_db(x)
    cuts = find_cuts(db, approx, thr, tol)
    out.mkdir(parents=True, exist_ok=True)
    takes, spans = {}, []
    for i, m in enumerate(approx):
        c0, c1 = cuts[i], cuts[i + 1]
        on = np.where(db[c0:c1] > thr)[0] + c0
        if not len(on):
            raise SystemExit("%s 在切出来的范围里没有声音" % m["id"])
        f0, f1 = max(c0, on[0] - 6), min(c1, on[-1] + 1 + 12)
        y = x[f0 * vl.HOP: f1 * vl.HOP].copy()
        n_in, n_out = int(0.005 * vl.SR), int(0.010 * vl.SR)
        y[:n_in] *= np.linspace(0, 1, n_in)
        y[-n_out:] *= np.linspace(1, 0, n_out)
        vl.write_wav(out / (m["id"] + ".wav"), y)
        seg = db[f0:f1] <= thr
        pz = [[round(s / 100.0, 2), round((e - s) / 100.0, 2)] for s, e in vl.runs(seg)
              if s > 0 and e < len(seg) and e - s >= 12]
        spans.append((int(on[0]), int(on[-1]) + 1, f0, f1))
        takes[m["id"]] = {"wav": m["id"] + ".wav", "dur": round(len(y) / vl.SR, 3), "pauses": pz,
                          "src": [round(f0 / 100.0, 2), round(f1 / 100.0, 2)],
                          "edge_db": [round(float(db[f0:f0 + 2].max()), 1), round(float(db[f1 - 2:f1].max()), 1)],
                          "peak_db": vl.peak_db(y)}
    for i, m in enumerate(approx):
        t = takes[m["id"]]
        t["gap_after"] = round((spans[i + 1][0] - spans[i][1]) / 100.0, 2) if i + 1 < len(approx) else None
        t["service_off"] = [round(spans[i][0] / 100.0 - m["start"], 2), round(spans[i][1] / 100.0 - m["end"], 2)]
    covered = np.zeros(len(db), dtype=bool)
    for _, _, f0, f1 in spans:
        covered[f0:f1] = True
    voiced = vl.speech_mask(db, thr)
    outside = voiced & ~covered
    coverage = {"speech_outside_s": round(float(outside.sum()) / 100.0, 2),
                "at": [[round(s / 100.0, 2), round(e / 100.0, 2)] for s, e in vl.runs(outside)][:10]}
    coverage["ok"] = coverage["speech_outside_s"] <= 0.03
    return takes, coverage


def local_model(name, hub=None):
    """模型名在本机 Hugging Face 缓存里已有快照时，返回那个目录；否则原样返回。"""
    if Path(name).is_dir() or "/" not in name:
        return name
    if hub is None:
        home = os.environ.get("HF_HOME", os.path.join(os.path.expanduser("~"), ".cache", "huggingface"))
        hub = os.environ.get("HF_HUB_CACHE") or os.path.join(home, "hub")
    base = Path(hub) / ("models--" + name.replace("/", "--"))
    found = []
    ref = base / "refs" / "main"
    if ref.is_file():
        found.append(base / "snapshots" / ref.read_text(encoding="utf-8").strip())
    if (base / "snapshots").is_dir():
        found += sorted((base / "snapshots").iterdir())
    for snap in found:
        weights = list(snap.glob("*.safetensors")) + list(snap.glob("*.npz"))
        if (snap / "config.json").is_file() and weights:
            return str(snap)
    return name


def asr_check(takes, out, lines, mode, model, min_match):
    if mode == "none":
        return {"done": False, "reason": "没有要求回听"}
    try:
        import mlx_whisper  # noqa: F401
    except ImportError:
        if mode == "mlx":
            raise SystemExit("要求 --asr mlx，但没装 mlx-whisper")
        return {"done": False, "reason": "没装 mlx-whisper，跳过回听"}
    import mlx_whisper
    low = []
    path = local_model(model)
    try:
        for l in lines:
            t = takes[l["id"]]
            r = mlx_whisper.transcribe(str(out / t["wav"]), path_or_hf_repo=path, language="zh",
                                       initial_prompt="以下是普通话旁白，用简体中文。", condition_on_previous_text=False)
            t["asr"] = r["text"].strip()
            t["match"] = similarity(t["asr"], [l["text"], l["reading"]])
            if t["match"] < min_match:
                low.append(l["id"])
    except Exception as e:  # noqa: BLE001 - 切好的文件照样留下，回听失败写明原因
        for l in lines:
            takes[l["id"]].pop("asr", None)
            takes[l["id"]].pop("match", None)
        return {"done": False, "error": True, "reason": "回听出错：%s: %s" % (type(e).__name__, str(e)[:200])}
    return {"done": True, "model": model, "local_cache": path != model, "min_match": min_match, "below": low,
            "lowest": min(takes[l["id"]]["match"] for l in lines)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("passage", help="synth_passage.py 写的 NAME.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--thr", type=float, default=vl.SPEECH_DB, help="静音门限 dBFS")
    ap.add_argument("--tol", type=float, default=0.45, help="切点离服务给的句末最远几秒")
    ap.add_argument("--asr", choices=["auto", "mlx", "none"], default="auto")
    ap.add_argument("--asr-model", default="mlx-community/whisper-large-v3-turbo")
    ap.add_argument("--min-match", type=float, default=0.9)
    a = ap.parse_args(argv)
    vl.need_numpy()
    meta_path = Path(a.passage)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    x = vl.read_wav48(meta_path.parent / meta.get("wav", meta["name"] + ".wav"))
    approx, notes = lines_from_timings(meta["ids"], meta["text"], meta["sentences"])
    out = Path(a.out)
    takes, coverage = slice_passage(x, approx, out, a.thr, a.tol)
    lines = meta.get("lines") or [{"id": i, "text": t, "reading": t} for i, t in zip(meta["ids"], meta["text"].split("\n"))]
    for l in lines:
        t = takes[l["id"]]
        t["chars"] = vl.spoken_len(l["reading"])
        t["cps"] = round(t["chars"] / t["dur"], 2) if t["dur"] else None
    asr = asr_check(takes, out, lines, a.asr, a.asr_model, a.min_match)
    report = {"passage": meta_path.name, "voice": meta.get("voice"), "lines": takes, "coverage": coverage,
              "asr": asr, "notes": notes}
    (out / "takes.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for n in notes:
        print("说明：" + n)
    for lid in meta["ids"]:
        t = takes[lid]
        print("%-6s %6.2f 秒  每秒 %5.2f 字  停顿 %d  与下句隔 %s 秒%s" % (
            lid, t["dur"], t["cps"] or 0, len(t["pauses"]), t["gap_after"],
            ("  回听 %.2f %s" % (t["match"], "← 核对" if t["match"] < a.min_match else "")) if "match" in t else ""))
    print("覆盖检查：%s" % ("没有切丢声音" if coverage["ok"] else "有 %.2f 秒声音在所有句子之外：%s" % (
        coverage["speech_outside_s"], coverage["at"])))
    print("回听：%s" % (("最低 %.2f，低于 %.2f 的：%s" % (asr["lowest"], a.min_match, asr["below"] or "没有"))
                       if asr["done"] else asr["reason"]))
    bad_asr = (asr["done"] and asr["below"]) or (asr.get("error") and a.asr == "mlx")
    return 0 if coverage["ok"] and not bad_asr else 3


if __name__ == "__main__":
    sys.exit(main())
