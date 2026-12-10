#!/usr/bin/env python3
"""给旁白稿写念法：合成念 tts，字幕仍用 text，原文一个字不改。

usage: reading_form.py SCRIPT [--out OUT.json]

规则（都来自合成旁白时实际念错或念得别扭的地方）：
- 人名去掉间隔号：安娜·李 → 安娜李。间隔号会被念成一个停顿。
- 引号去掉，“说：“” 改成逗号：她说：“各位……” → 她说，各位……
- 数字按口语念：20 年前 → 二十年前，50 亿 → 五十亿，91 票对 3 票 → 九十一票对三票，2 个 → 两个，
  2000 → 两千，3.5 → 三点五，30% → 百分之三十；四位数后面跟“年”按位念：2020 年 → 二零二零年。
  数字两边的空格一起去掉。
- 英文词照原样念，拆成字母的缩写并回去：A.I. → AI，N A S A → NASA。
- 不碰：贴着字母、横杠、冒号、斜杠的数字（MP3、A4、Model 3、12:30、2024-12-10），按位念的号码、编号。
  这些要念法时手写进 tts。

不给 --out 时只列出要改的地方；给了就写一份带 tts 的稿子（JSON），原稿不动。已有 tts 的句子不覆盖。
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_lib as vl  # noqa: E402

DIG = "零一二三四五六七八九"
MEASURE = set("个年天次票家位部场条本只件种名张分小岁周月倍人块台款句段页篇点辆架艘颗杯碗双对封层级")
CJK = re.compile(r"[一-鿿]")
NUM = re.compile(r"(?P<lsp> ?)(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?P<pct>%?)(?P<rsp> ?)")


def _small(n):
    out, zero, started = "", False, False
    for v, u in ((1000, "千"), (100, "百"), (10, "十"), (1, "")):
        d, n = divmod(n, v)
        if d:
            if zero and started:
                out += "零"
            out += DIG[d] + u
            started, zero = True, False
        elif started:
            zero = True
    return out


def cn_int(n):
    """整数的口语读法：10 → 十，105 → 一百零五，10050 → 一万零五十，2000 → 两千。"""
    if n == 0:
        return "零"
    yi, rest = divmod(n, 10 ** 8)
    wan, low = divmod(rest, 10 ** 4)
    s = cn_int(yi) + "亿" if yi else ""
    if wan:
        if yi and wan < 1000:
            s += "零"
        s += _small(wan) + "万"
    if low:
        if (yi or wan) and (low < 1000 or (yi and not wan)):
            s += "零"
        s += _small(low)
    if s.startswith("一十"):
        s = s[1:]
    if len(s) > 1 and s[0] == "二" and s[1] in "百千万亿":
        s = "两" + s[1:]
    return s


def cn_digits(s):
    return "".join(DIG[int(c)] for c in s)


def read_number(num, pct, before, after):
    """一个数字的念法；返回 None 表示不改。before / after 是数字前后紧挨的字符（跳过一个空格）。"""
    plain = num.replace(",", "")
    if "." in plain:
        a, b = plain.split(".", 1)
        spoken = cn_int(int(a)) + "点" + cn_digits(b)
    elif after == "年" and len(plain) == 4 and not pct and plain[0] in "12":
        spoken = cn_digits(plain)
    else:
        n = int(plain)
        spoken = cn_int(n)
        if n == 2 and not pct and after in MEASURE and before != "第":
            spoken = "两"
    return ("百分之" + spoken) if pct else spoken


def _blocked(ch):
    return bool(ch) and (ch.isascii() and (ch.isalpha() or ch in "-_/:.#@"))


def convert_numbers(text):
    out, pos = [], 0
    for m in NUM.finditer(text):
        s, e = m.start("num"), m.end("pct") if m.group("pct") else m.end("num")
        left = text[m.start() - 1] if m.start() > 0 else ""
        left_tight = text[s - 1] if s > 0 else ""
        right_tight = text[e] if e < len(text) else ""
        right = text[m.end()] if m.end() < len(text) else ""
        if _blocked(left_tight) or _blocked(right_tight) or (m.group("lsp") and _blocked(left)) or (
                m.group("rsp") and _blocked(right)):
            continue
        before = left_tight if left_tight.strip() else left
        after = right_tight if right_tight.strip() else right
        spoken = read_number(m.group("num"), m.group("pct"), before, after)
        if spoken is None:
            continue
        lsp = "" if (not left or CJK.match(left) or not left.strip()) else m.group("lsp")
        rsp = "" if (not right or CJK.match(right) or right in "，。、；：！？）」』”") else m.group("rsp")
        out.append(text[pos:m.start()] + lsp + spoken + rsp)
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def reading(text):
    t = re.sub(r"(?<=\S)[·・‧•](?=\S)", "", text)
    t = re.sub(r"[:：]\s*[“「『\"]", "，", t)
    t = re.sub(r"[“”「」『』]", "", t)
    if CJK.search(t):
        t = t.replace('"', "")
    t = re.sub(r"\b((?:[A-Z]\.){2,})", lambda m: m.group(1).replace(".", ""), t)
    t = re.sub(r"\b([A-Z](?: [A-Z]){2,})\b", lambda m: m.group(1).replace(" ", ""), t)
    t = convert_numbers(t)
    return t


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script", help="旁白稿（.json 或 .txt）")
    ap.add_argument("--out", help="写一份带 tts 的稿子；不给就只列出要改的地方")
    a = ap.parse_args(argv)
    src = Path(a.script)
    if src.suffix.lower() == ".json":
        d = json.loads(src.read_text(encoding="utf-8"))
        items = d["lines"] if isinstance(d, dict) else d
    else:
        items = [{"id": l["id"], "text": l["text"]} for l in vl.load_script(src)]
        d = {"lines": items}
    changed = 0
    for it in items:
        if it.get("kind", "narration") != "narration":
            continue
        if it.get("tts"):
            print("%s：已有念法，不覆盖" % it.get("id"))
            continue
        r = reading(str(it["text"]))
        if r != it["text"]:
            changed += 1
            it["tts"] = r
            print("%s：%s\n    → %s" % (it.get("id"), it["text"], r))
    print("要改念法的 %d 句。字幕仍用原文。" % changed)
    if a.out:
        Path(a.out).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("写到 %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
