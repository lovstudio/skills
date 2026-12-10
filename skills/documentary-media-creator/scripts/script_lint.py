#!/usr/bin/env python3
"""Lint a documentary narration script before it is voiced.

The rules come from three drafts the author rejected as sounding machine-written.
One concluded on the viewer's behalf (slogans, staged reveals, mirrored couplets,
teasing colons). One was a string of file labels: a date, a place, who was
there, and nobody telling it. The third had a teller and still read as machine
copy: maxims, the viewer's thoughts supplied for them, a word set against its own
negation, answers held back behind "……的，是……". --teller says which way the script is told:
  record   facts only, for a film in tribute to a person
  blogger  someone who knows the field talking to the people who follow them

Findings are prompts to re-read a line, not verdicts. Standard library only.

Input
  * JSON: an object with a "lines" list, or a bare list. Each line has "text"
    and optionally "id" and "kind". Only kinds in --kinds are linted.
  * Markdown / text: one narration line per paragraph line. Lines starting with
    ">", "#", "|" or "```" are skipped (recorded speech, headings, tables).

Usage
  script_lint.py script.json [--teller blogger] [--kinds narration,card] [--out report.json] [--strict]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

CJK_RE = re.compile(r"[一-鿿]")
DIGIT_RE = re.compile(r"[0-9０-９]")
NUMERAL_RUN_RE = re.compile(r"[0-9０-９〇零一二三四五六七八九十百千万两]+")
# Chinese numerals followed by a unit are facts too ("第三次", "九十四岁").
NUMERAL_FACT_RE = re.compile(r"[〇零一二三四五六七八九十百千万两]+(?:岁|年|次|月|日|号|个|位|天|股|场|届|名|倍|成|美元|元|人|家|条|票)")
SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?])")
CLAUSE_SPLIT_RE = re.compile(r"[，、；,;]")
LEADING_ID_RE = re.compile(r"^\s*(?:[-*]\s+)?(?:\d+[.、)]\s*|[a-zA-Z]{1,3}\d{1,3}\s+)")

# A colon is a quotation colon when the words right before it name an act of
# saying or writing. Everything after it is treated as quoted material.
QUOTE_LEAD_RE = re.compile(
    r"(写道|写到|写|说过|说道|说|问道|问他|问她|问|回答|答道|答|喊道|喊|念道|"
    r"一句话|一句|两句是|一句是|标题是|原话是|原文是|写着|题为|回信|表示|宣布|承认|提醒)$"
)
# Paired marks whose content is quoted or a title: masked before content rules.
PAIRED_MARKS = [("“", "”"), ("「", "」"), ("『", "』"), ("《", "》"), ('"', '"')]

REVERSAL_PATTERNS = [
    "只是这一次", "不是.{0,12}而是", "不是.{0,10}，是", "说的不是", "并不是", "只是没有",
    "然而", "殊不知", "没想到", "谁也没想到", "没有人知道", "没人知道", "但真正", "真正的",
    "其实", "恰恰", "偏偏", "才是", "原来", "答案是", "答案很简单",
]
CLICHE_PATTERNS = [
    "命运的齿轮", "那一刻", "这一刻", "见证", "传奇", "诠释", "书写", "注定", "时代的", "岁月",
    "初心", "热爱", "不仅.{0,12}更", "值得一提", "毫无疑问", "事实上", "某种意义上", "这就是",
    "这意味着", "让我们", "不禁", "一辈子", "从未改变", "始终如一", "永远", "伟大",
]
INTERIORITY_PATTERNS = [
    "意识到", "心里", "内心", "暗自", "想到了", "明白了", "他明白", "她明白", "他知道", "她知道",
    "他相信", "她相信", "感到", "觉得", "他想", "她想",
]
SECOND_PERSON_PATTERNS = ["你", "我们", "咱们"]
# The third draft the author sent back ("AI 味还是太浓") was told by a blogger and passed
# every rule above. What gave it away: a law of nature in place of an event, the
# viewer's memories and thoughts supplied for them, one word set against its own
# negation, and the answer held back behind "……的，是……".
MAXIM_PATTERNS = ["早晚", "迟早", "总会", "一个都跑不了", "谁也跑不了", "谁都跑不了", "逃不过", "从来都是", "向来如此"]
PRESUME_PATTERNS = [
    "你肯定", "你一定", "你应该(?:刷到|见过|听过|看过)", "你可能(?:会)?(?:觉得|以为|想)", "你以为",
    "看到这儿", "看到这里", "说到这儿", "说到这里", "没错，", "大家都(?:见过|知道|刷到)",
]
CLEFT_RES = [
    re.compile(r"[一-鿿]的，(?:其实|也|正|就|还)?是"),
    re.compile(r"的(?:其实|就|正)是"),
    # "先动手的是法院": the doer withheld to the end. "他拿的是一张单子" names the doer first.
    re.compile(r"(?:^|[，。！？])(?![他她它我你咱])[^，。！？]{1,4}的是"),
]
NEGATIONS = "没不别难无"
# Characters that repeat in any sentence without being a figure of speech.
ECHO_STOP = set(
    "的了是在有不没别难无一这那他她它们就也都还又很说个家年天月日人上下来去到会能要得着过和与及把被让给对为以从向于之其"
    "而但可再才只已所如若因么什怎哪谁我你您咱自己吗呢吧啊呀哦嗯〇零二三四五六七八九十百千万两半几多少出起开回进用法看"
)

TELLERS = ("record", "blogger")
# Told by a blogger, a script may speak to the viewer, ask, and use a short sentence.
BLOGGER_ALLOWS = {"short-abstract", "second-person", "rhetorical"}
# Turns of ordinary speech. In a facts-only record they are staged reveals.
SPOKEN_TURNS = {"其实", "原来", "没想到", "才是", "并不是", "偏偏"}
TELLER_RE = re.compile(r"[你我咱]")
OWN_OPINION_RE = re.compile(r"(?:我|你|你们|你可能|大家)(?:觉得|感到)")
DATE_LED_RE = re.compile(
    r"^(?:到了|到|在|从)?\s*(?:(?:[0-9０-９]{4}\s*年\s*)?[0-9０-９]{1,2}\s*月\s*[0-9０-９]{1,2}\s*[日号]|[0-9０-９]{4}\s*年\s*[0-9０-９]{1,2}\s*月)"
)

RULES: Dict[str, Dict[str, str]] = {
    "short-abstract": {
        "label": "短句里没有时间、数字或引语",
        "advice": "这类短句多半在替观众下结论或当章节口号。删掉，不用别的话顶上；真有事实就把时间、数字写进去。",
    },
    "reversal": {
        "label": "反转或揭晓的句式",
        "advice": "把“只是这一次”“不是……而是”这类转折拿掉，只说发生了什么。",
    },
    "parallel": {
        "label": "对仗或排比",
        "advice": "两句镜像、三连同构是写给眼睛看的。留下带事实的那一句，或改成平铺的陈述。",
    },
    "colon-tease": {
        "label": "冒号前面不是“谁说了或写了”",
        "advice": "冒号只用来引出原话。先卖关子再给答案的冒号，改成一句直说。",
    },
    "cliche": {
        "label": "套话",
        "advice": "换成具体的时间、数字、动作，或者删掉。",
    },
    "interiority": {
        "label": "替人物写内心",
        "advice": "除非当事人自己在录音或文字里说过，并且账本里有出处，否则不写。",
    },
    "second-person": {
        "label": "旁白对观众说话",
        "advice": "旁白不劝、不许诺。对观众说话的事交给当事人的原话。",
    },
    "rhetorical": {
        "label": "旁白设问",
        "advice": "自问自答是在卖关子。把答案当成一件事直接说，或让画面和原声去回答。",
    },
    "date-led": {
        "label": "日期打头",
        "advice": "日期、地点、头衔写到画面上。嘴里说“上周”“二十年前”，接着说发生了什么。",
    },
    "no-teller": {
        "label": "全稿没有人在讲",
        "advice": "没有一个“你”或“我”，听着像档案。找出该有判断的地方，把判断说出来。",
    },
    "long-line": {
        "label": "一句话太长",
        "advice": "一句一个意思，写给耳朵听。拆开，或把一部分交给画面上的字。",
    },
    "maxim": {
        "label": "格言式的断言",
        "advice": "把“早晚”“一个都跑不了”这类规律换成这一回具体发生的事：谁、哪一年、结果是多少。",
    },
    "presume": {
        "label": "替观众预设经历或想法",
        "advice": "不替观众说他刷到过什么、心里怎么想，也不替他接话（“没错”）。直接说事，结论让观众自己得出。",
    },
    "echo": {
        "label": "一个字前后一正一反",
        "advice": "“笑完……笑不出来”“求……没求来”是金句腔。两件事各自说清楚，不靠字面对上。",
    },
    "cleft": {
        "label": "“……的，是……”先藏后揭",
        "advice": "按“谁做了什么”的顺序直接说，不先把答案藏到逗号后面。",
    },
}


def cjk_len(text: str) -> int:
    return len(CJK_RE.findall(text))


def mask_paired(text: str) -> str:
    """Replace quoted or titled spans with a neutral placeholder of the same role."""
    out = text
    for left, right in PAIRED_MARKS:
        if left == right:
            out = re.sub(re.escape(left) + r"[^" + re.escape(left) + r"]*" + re.escape(right), "〔引〕", out)
        else:
            out = re.sub(re.escape(left) + r"[^" + re.escape(right) + r"]*" + re.escape(right), "〔引〕", out)
    return out


def split_quote(text: str) -> Tuple[str, List[str], bool]:
    """Return (own part, tease-colon lead-ins, whether a quotation colon ended it).

    The own part is the narrator's wording: quoted spans are masked and anything
    after the first quotation colon is dropped. Colons that do not follow a
    saying/writing word are returned as teases.
    """
    masked = mask_paired(text)
    teases: List[str] = []
    own = masked
    quoted = False
    pos = 0
    while True:
        idx = masked.find("：", pos)
        if idx == -1:
            alt = masked.find(":", pos)
            # ASCII colons inside times ("3:52") or URLs are not prose colons.
            if alt == -1 or (alt > 0 and masked[alt - 1].isdigit()):
                break
            idx = alt
        start = max(masked.rfind(mark, 0, idx) for mark in "。！？!?") + 1
        lead = masked[start:idx].strip()
        if QUOTE_LEAD_RE.search(lead):
            own = masked[:idx]
            quoted = True
            break
        teases.append(lead[-16:])
        pos = idx + 1
    return own, teases, quoted


def signature(sentence: str) -> str:
    return NUMERAL_RUN_RE.sub("N", sentence.strip())


def common_prefix(a: str, b: str) -> str:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return a[:n]


def find_patterns(text: str, patterns: List[str]) -> List[str]:
    hits: List[str] = []
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            hits.append(match.group(0))
    return hits


def negation_marks(clause: str) -> List[bool]:
    """Which characters of a clause negate. The 不 of "快不快" asks a question; it negates nothing."""
    marks = [c in NEGATIONS for c in clause]
    for i in range(1, len(clause) - 1):
        if clause[i] == "不" and clause[i - 1] == clause[i + 1]:
            marks[i] = False
    return marks


def echoes(text: str) -> List[str]:
    """A content character said plainly in one clause and negated in another."""
    clauses = [c for c in re.split(r"[，。！？；、,;!?]", text) if c.strip()]
    marks = [negation_marks(c) for c in clauses]
    hits: List[str] = []
    seen = set()
    for clause in clauses:
        for ch in clause:
            if not CJK_RE.match(ch) or ch in ECHO_STOP or ch in seen:
                continue
            plain, negated = [], []
            for k, other in enumerate(clauses):
                for m, c2 in enumerate(other):
                    if c2 == ch:
                        # "笑不出来": the negation can also come right after the verb.
                        after_bu = other[m + 1:m + 2] == "不" and marks[k][m + 1]
                        before_neg = any(marks[k][max(0, m - 3):m])
                        (negated if before_neg or after_bu else plain).append(k)
            if negated and any(k not in negated for k in plain):
                seen.add(ch)
                p = next(k for k in plain if k not in negated)
                hits.append(clauses[p].strip()[:12] + " / " + clauses[negated[0]].strip()[:12])
    return hits


def date_led(text: str) -> bool:
    """Does any sentence of the line open on a date with a month in it?"""
    return any(DATE_LED_RE.match(s.strip()) for s in SENT_SPLIT_RE.split(text))


def lint_line(line_id: str, text: str, short_max: int, long_max: int, teller: str = "record") -> List[Dict[str, str]]:
    found: Dict[str, List[str]] = {}

    def add(rule: str, excerpt: str) -> None:
        found.setdefault(rule, [])
        excerpt = excerpt.strip()[:40]
        if excerpt not in found[rule]:
            found[rule].append(excerpt)

    own, teases, quoted = split_quote(text)
    for lead in teases:
        add("colon-tease", lead + "：")

    sentences = [s for s in SENT_SPLIT_RE.split(own) if cjk_len(s) > 0]
    # The words that introduce a quotation ("信里写道") are not a sentence of their own.
    judged = sentences[:-1] if quoted and sentences else sentences
    for sentence in judged:
        n = cjk_len(sentence)
        has_fact = bool(DIGIT_RE.search(sentence) or NUMERAL_FACT_RE.search(sentence)) or "〔引〕" in sentence
        if n <= short_max and not has_fact:
            add("short-abstract", sentence)
        if n > long_max:
            add("long-line", sentence)
        if sentence.rstrip().endswith(("？", "?")):
            add("rhetorical", sentence)

    blogger = teller == "blogger"
    for hit in find_patterns(own, [p for p in REVERSAL_PATTERNS if not (blogger and p in SPOKEN_TURNS)]):
        add("reversal", hit)
    for hit in find_patterns(own, CLICHE_PATTERNS):
        add("cliche", hit)
    for hit in find_patterns(OWN_OPINION_RE.sub("", own) if blogger else own, INTERIORITY_PATTERNS):
        add("interiority", hit)
    for hit in find_patterns(own, SECOND_PERSON_PATTERNS):
        add("second-person", hit)
    if blogger and date_led(own):
        add("date-led", own)
    for hit in find_patterns(own, MAXIM_PATTERNS):
        add("maxim", hit)
    for hit in find_patterns(own, PRESUME_PATTERNS):
        add("presume", hit)
    for hit in echoes(own):
        add("echo", hit)
    for pattern in CLEFT_RES:
        match = pattern.search(own)
        if match:
            add("cleft", match.group(0).lstrip("，。！？"))

    # Mirrored consecutive sentences: same opening once numerals are normalised.
    sigs = [signature(s) for s in sentences]
    for first, second in zip(sigs, sigs[1:]):
        prefix = common_prefix(first, second)
        if len(prefix) >= 2 and ("N" in prefix or len(prefix) >= 3):
            add("parallel", first[:14] + " / " + second[:14])
            break
    # Three clauses in one line opening with the same two characters.
    clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(re.sub(r"[。！？!?]", "，", own)) if cjk_len(c) >= 2]
    heads: Dict[str, int] = {}
    for clause in clauses:
        heads[clause[:2]] = heads.get(clause[:2], 0) + 1
    for head, count in heads.items():
        if count >= 3:
            add("parallel", head + "…… ×" + str(count))
            break
    return [
        {
            "line": line_id,
            "rule": rule,
            "label": RULES[rule]["label"],
            "excerpt": " / ".join(excerpts)[:80],
            "advice": RULES[rule]["advice"],
        }
        for rule, excerpts in found.items()
        if not (blogger and rule in BLOGGER_ALLOWS)
    ]


def lint_whole(lines: List[Tuple[str, str]], teller: str) -> List[Dict[str, str]]:
    """What only shows when the script is read through."""
    def finding(line_id: str, rule: str, excerpt: str) -> Dict[str, str]:
        return {"line": line_id, "rule": rule, "label": RULES[rule]["label"], "excerpt": excerpt[:80], "advice": RULES[rule]["advice"]}

    out: List[Dict[str, str]] = []
    if teller == "blogger":
        if lines and not any(TELLER_RE.search(mask_paired(text)) for _, text in lines):
            out.append(finding("全稿", "no-teller", lines[0][1][:40]))
    else:
        for (_, before), (line_id, text) in zip(lines, lines[1:]):
            if DATE_LED_RE.match(before.strip()) and DATE_LED_RE.match(text.strip()):
                out.append(finding(line_id, "date-led", text[:40]))
    return out


def script_teller(path: Path) -> str:
    """The way of telling a JSON script names for itself; a plain text script names none."""
    if path.suffix.lower() != ".json":
        return ""
    data = json.loads(path.read_text(encoding="utf-8"))
    return str(data.get("teller") or "") if isinstance(data, dict) else ""


def load_lines(path: Path, kinds: List[str]) -> List[Tuple[str, str]]:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(raw)
        items = data.get("lines", []) if isinstance(data, dict) else data
        lines: List[Tuple[str, str]] = []
        for index, item in enumerate(items, 1):
            if not isinstance(item, dict) or not item.get("text"):
                continue
            kind = item.get("kind", "narration")
            if kind not in kinds:
                continue
            lines.append((str(item.get("id") or index), str(item["text"])))
        return lines
    lines = []
    in_code = False
    counter = 0
    for row in raw.splitlines():
        stripped = row.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not stripped or stripped[0] in ">#|":
            continue
        text = LEADING_ID_RE.sub("", stripped)
        if cjk_len(text) == 0:
            continue
        counter += 1
        lines.append((str(counter), text))
    return lines


def build_report(lines: List[Tuple[str, str]], short_max: int, long_max: int, teller: str = "record") -> Dict[str, object]:
    findings: List[Dict[str, str]] = []
    for line_id, text in lines:
        findings.extend(lint_line(line_id, text, short_max, long_max, teller))
    findings.extend(lint_whole(lines, teller))
    by_rule: Dict[str, int] = {}
    for finding in findings:
        by_rule[finding["rule"]] = by_rule.get(finding["rule"], 0) + 1
    flagged_lines = sorted({f["line"] for f in findings}, key=lambda v: (len(v), v))
    return {
        "schema": "documentary-script-lint/v1",
        "teller": teller,
        "lines": len(lines),
        "characters": sum(cjk_len(text) for _, text in lines),
        "findings": findings,
        "by_rule": by_rule,
        "flagged_lines": flagged_lines,
        "verdict": "clean" if not findings else "review",
        "note": "每条都要重读：改掉，或写一句为什么保留。没有发现不等于文字已经过关，定稿仍要作者确认。",
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Lint a documentary narration script for conclusion-first writing.")
    parser.add_argument("script", help="Script JSON, Markdown or text file")
    parser.add_argument("--kinds", default="narration", help="Comma-separated kinds to lint in JSON input (default: narration)")
    parser.add_argument("--teller", default="", choices=("",) + TELLERS, help="Who is telling it (default: the script's own `teller`, else record)")
    parser.add_argument("--short-max", type=int, default=11, help="CJK characters at or below which a factless sentence is flagged (default: 11)")
    parser.add_argument("--long-max", type=int, default=45, help="CJK characters above which a sentence is flagged (default: 45)")
    parser.add_argument("--out", default="", help="Write the JSON report here instead of stdout")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when there are findings")
    args = parser.parse_args(argv)

    path = Path(args.script)
    if not path.is_file():
        print(f"error: script not found: {path}", file=sys.stderr)
        return 2
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    try:
        lines = load_lines(path, kinds)
        teller = args.teller or script_teller(path) or "record"
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"error: cannot read script: {exc}", file=sys.stderr)
        return 2
    if teller not in TELLERS:
        print(f"error: unknown teller in the script: {teller}", file=sys.stderr)
        return 2
    if not lines:
        print("error: no narration lines found (check --kinds or the file format)", file=sys.stderr)
        return 2

    report = build_report(lines, args.short_max, args.long_max, teller)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(f"teller={teller} lines={report['lines']} findings={len(report['findings'])} verdict={report['verdict']} out={args.out}")
    else:
        print(payload)
    return 1 if (args.strict and report["findings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
