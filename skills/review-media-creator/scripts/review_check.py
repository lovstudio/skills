#!/usr/bin/env python3
"""产品实测片交审前的账本检查。

用法：
  review_check.py check review.json --subs 字幕.srt (--cards 字卡.txt | --no-cards) [--copy 标题简介.txt]
                        [--publish] [--on 2026-03-16] [--json]
  review_check.py table review.json [-o 实测账本.md]

check 的退出码：0 可以交审，1 还不能交审，2 文件读不了或格式不对。
没给 --subs，或者 --cards、--no-cards 都没给时，只检查账本本身，不算可以交审。
--publish 是发布当天的复查：价格和活动都要当天再看过一次。
账本的字段见 references/claims-ledger.md。
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import operator
import re
import sys
import unicodedata
from pathlib import Path

SCHEMA = "review-ledger/v1"
LABELS = ("实测", "体验")
TYPES = {"tested": "亲测结果", "screen": "界面原文", "vendor": "产品方的说法", "opinion": "个人看法"}
RELATIONS = {"bought": "自己花钱用的", "free": "用的免费版", "friend": "朋友做的",
             "gifted": "对方送的", "paid": "收费合作", "own": "自己的产品"}
MUST_SAY = {"friend", "gifted", "paid"}
RESULTS = {"done": "做成了", "partly": "做成一部分", "failed": "没做成"}
MEASURES = {"time", "spent"}
PRIVACY = {
    "account": "账号名、头像和 ID",
    "contact": "手机号和邮箱",
    "balance": "余额和账单",
    "invite": "邀请码和邀请链接",
    "qr": "二维码",
    "secret": "密钥和验证码",
    "others": "别人的信息",
    "banner": "过期的活动横幅",
}

CN = "零〇一二两三四五六七八九十百半几"
UNIT = r"分钟|分半|分(?!之)|秒|小时|块|元|毛|美元|美金|折|倍|积分|个月|天"
ARABIC = r"\d+(?:\.\d+)?%?"
NUMBER = re.compile(rf"百分之[{CN}]+|{ARABIC}|[{CN}]+(?:点[{CN}]+)?多?个?多?(?:{UNIT})")
HARMLESS = {"一块", "一天", "半天", "几天", "十分", "一分", "几分"}
EACH = re.compile(rf"一个?(?:{UNIT})")
QUICK = re.compile(r"钟?\|?(?:就|内|之内|以内|能|可以)?(?:出|搞定|完成|生成|做完|做好|学会|上手)")
LOUD = re.compile(
    "全球首|国内首|全网[最首]|唯一|最(?:快|好(?!先|别|不|是|能)|强|便宜|低|省|准)|百分百|永久|不限量|秒出|碾压|吊打|低至|限时|免费|快又省"
    "|更(?:快|慢|便宜|贵|省|准)|[很真挺太](?:快|慢)|有点慢|比较慢|快多了|慢多了|便宜|贵(?!州|宾|姓|公司|司|阳)|省钱|省时")
SPEED = re.compile("[很真挺太更最](?:快|慢)|有点慢|比较慢|快多了|慢多了|快又省|秒出")
ABSOLUTE = re.compile("全球首|国内首|全网[最首]|唯一|最(?:快|强|便宜|低|省|准)|百分百|永久|碾压|吊打")
OFFER = re.compile(r"折(?!腾|叠|磨|返|线)|限时|优惠|补贴|活动价|秒杀")
PRICE = re.compile(r"元|块钱|\d块|价|折(?!腾|叠|磨|返|线)|积分|免费|优惠|补贴")
TESTED_WORD = re.compile("实测|亲测|测评|评测")
PENDING = re.compile("待确认|待实测|待核实|待补")
ATTRIBUTED = re.compile("官方|官网|产品方|开发者|团队|他们|对方|宣传|海报|号称|据说|自称|写着|标着")
CLOCK = re.compile(r"(?:(\d{1,2}):)?(\d{1,3}):(\d{2})(?:\.\d+)?")
SECRETS = {
    "手机号": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "邮箱": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "密钥": re.compile(r"\bsk-[\w-]{12,}|\bgh[pousr]_\w{20,}|\bAKIA\w{16}\b"),
}
CONVERT = {7.0, 12.0, 24.0, 30.0, 60.0, 100.0, 365.0, 1000.0, 3600.0}


class BadInput(Exception):
    """文件读不了，或格式不对。"""


class Report:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.notes: list[str] = []
        self.missing: list[str] = []

    @property
    def status(self) -> str:
        if self.errors:
            return "fail"
        return "incomplete" if self.missing else "pass"

    def error(self, code: str, what: str, fix: str) -> None:
        item = {"code": code, "what": what, "fix": fix}
        if item not in self.errors:
            self.errors.append(item)


# ---------- 文字、数字和时间 ----------

def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def flat(text: str) -> str:
    """全角转半角、转小写；空白和标点换成 |，小数点和百分号留着。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    out = []
    for i, ch in enumerate(text):
        point = ch == "." and 0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit()
        keep = point or ch == "%" or unicodedata.category(ch)[0] not in "PSZC"
        out.append(ch if keep else "|")
    return re.sub(r"\|+", "|", "".join(out))


def join(lines: list[str]) -> str:
    return re.sub(r"\|+", "|", "|" + "|".join(flat(x) for x in lines) + "|")


def spans(phrase: str, film: str) -> list[tuple[int, int]]:
    """phrase 在片里出现的位置。字幕断行和标点不影响。"""
    chars = [c for c in flat(phrase) if c != "|"]
    if not chars:
        return []
    body = r"\|?".join(re.escape(c) for c in chars)
    head = r"(?<![\d.])" if chars[0].isdigit() else ""
    tail = r"(?!\d|\.\d)" if chars[-1].isdigit() else ""
    return [m.span() for m in re.finditer(head + body + tail, film)]


def cn_number(text: str):
    """三、十五、二十、一百二、半、三点五。认不出返回 None。"""
    digits = {c: i for i, c in enumerate("零一二三四五六七八九")}
    digits.update({"〇": 0, "两": 2})
    if text == "半":
        return 0.5
    if "点" in text:
        whole, _, rest = text.partition("点")
        head = cn_number(whole)
        if head is None or not rest or any(c not in digits for c in rest):
            return None
        return float(f"{int(head)}." + "".join(str(digits[c]) for c in rest))
    total, last, unit = 0, None, 0
    for ch in text:
        if ch in digits:
            last = digits[ch]
        elif ch in "十百":
            unit = 10 if ch == "十" else 100
            total += (1 if last is None else last) * unit
            last = None
        else:
            return None
    if last is not None:
        total += last * (unit // 10) if unit == 100 and text[-2:-1] == "百" else last
    return float(total) if text else None


def values(text: str) -> set[float]:
    found = set()
    for m in NUMBER.finditer(flat(text)):
        token = m.group()
        if token in HARMLESS or EACH.fullmatch(token):
            continue
        if token[0].isdigit():
            found.add(float(token.rstrip("%")))
            continue
        body = token[3:] if token.startswith("百分之") else re.match(rf"[{CN}点]+", token).group()
        number = cn_number(body)
        if number is not None:
            found.add(number)
    return found


def seconds(clock: str):
    m = CLOCK.fullmatch(_text(clock))
    if not m or int(m.group(3)) > 59:
        return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))


def show(sec: float) -> str:
    sec = int(round(sec))
    hour, minute, second = sec // 3600, sec % 3600 // 60, sec % 60
    parts = [f"{hour} 小时" if hour else "", f"{minute} 分" if minute else "", f"{second} 秒" if second else ""]
    return " ".join(p for p in parts if p) or "0 秒"


def spoken_time(text: str):
    """口播里说的时长，返回（秒数，允许的误差）。认不出返回 None。"""
    cn = CN.replace("半", "").replace("几", "")
    num = rf"(\d+(?:\.\d+)?|[{cn}]+(?:点[{cn}]+)?|半)多?"
    pattern = rf"(?:{num}个?多?(半)?小时(半)?)?(?:{num}分(半)?多?钟?)?(?:{num}秒)?"
    best = None
    for m in re.finditer(pattern, re.sub(r"\|(?!\d)|(?<!\d)\|", "", flat(text))):
        hour, hour_half, hour_half2, minute, minute_half, second = m.groups()
        if not (hour or minute or second):
            continue
        read = [None if x is None else (float(x) if x[0].isdigit() else cn_number(x)) for x in (hour, minute, second)]
        if any(raw and got is None for raw, got in zip((hour, minute, second), read)):
            continue
        total = (read[0] or 0) * 3600 + (read[1] or 0) * 60 + (read[2] or 0)
        total += 1800 if hour_half or hour_half2 else 0
        total += 30 if minute_half else 0
        loose = 2 if second else 15 if minute_half else 30 if minute else 900
        if total and (best is None or len(m.group()) > best[2]):
            best = (total, max(loose, total * 0.1), len(m.group()))
    return best[:2] if best else None


def day(value):
    try:
        return dt.date.fromisoformat(_text(value))
    except ValueError:
        return None


def calculate(expr: str):
    """只认数字、加减乘除和括号。返回（结果，用到的数）。"""
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
    used: list[float] = []

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            used.append(float(node.value))
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](walk(node.left), walk(node.right))
        raise ValueError

    try:
        return round(walk(ast.parse(expr.strip(), mode="eval")), 4), used
    except (ValueError, SyntaxError, ZeroDivisionError, RecursionError):
        return None, []


# ---------- 读文件 ----------

def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput(f"打不开 {path}：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise BadInput(f"{path} 第 {exc.lineno} 行不是合法的 JSON：{exc.msg}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise BadInput(f"{path} 不是实测账本：schema 应为 {SCHEMA}")

    problems: list[str] = []
    if not _text(data.get("product")):
        problems.append("product 没填产品名")
    if data.get("label") not in LABELS:
        problems.append("label 要写「实测」或「体验」")
    if not day(data.get("recorded_on")):
        problems.append("recorded_on 要写录制日期，例如 2026-03-14")
    for key in ("relation", "recording", "privacy"):
        if not isinstance(data.setdefault(key, {}), dict):
            problems.append(f"{key} 要是一组键值")
            data[key] = {}
    if data["relation"].get("kind") not in RELATIONS:
        problems.append(f"relation.kind 不认识：{data['relation'].get('kind')}（可选 {'、'.join(RELATIONS)}）")
    if _text(data["recording"].get("length")) and seconds(data["recording"]["length"]) is None:
        problems.append("recording.length 要写成 分:秒 或 时:分:秒")
    for key in ("tasks", "claims", "plain", "ask_author"):
        if not isinstance(data.setdefault(key, []), list):
            problems.append(f"{key} 要是列表")
            data[key] = []
    if not all(isinstance(x, str) for x in data["plain"]):
        problems.append("plain 要是一组词")
        data["plain"] = []

    seen: set[str] = set()
    for task in data["tasks"]:
        tid = _text(task.get("id")) if isinstance(task, dict) else ""
        if not tid or tid in seen:
            problems.append(f"tasks 里有一条没写 id，或 id 重复：{tid or '空'}")
        seen.add(tid)
    for claim in data["claims"]:
        if not isinstance(claim, dict) or not _text(claim.get("text")):
            problems.append("claims 里有一条没写 text")
        elif claim.get("type") not in TYPES:
            problems.append(f"「{claim['text']}」的 type 不认识：{claim.get('type')}（可选 {'、'.join(TYPES)}）")
        elif claim.get("measures") not in MEASURES | {None}:
            problems.append(f"「{claim['text']}」的 measures 不认识：{claim['measures']}（可选 time、spent）")
    if problems:
        raise BadInput(f"{path} 有 {len(problems)} 处格式不对：\n" + "\n".join(f"- {p}" for p in problems))
    data["_tasks"] = {t["id"]: t for t in data["tasks"]}
    return data


def read_lines(path: Path) -> list[str]:
    """字幕 .srt / .vtt，或者一行一句的 .txt；带 cards 列表的 .json 也行。"""
    try:
        raw = path.read_text(encoding="utf-8-sig")
        data = json.loads(raw) if path.suffix.lower() == ".json" else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadInput(f"读不了 {path}：{exc}") from exc
    if data is not None:
        items = data.get("cards", []) if isinstance(data, dict) else data
        lines: list[str] = []
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict):
                item = item.get("lines") or item.get("text") or []
            lines += [item] if isinstance(item, str) else [str(x) for x in item]
        return lines
    lines = [x.strip() for x in raw.splitlines()]
    if path.suffix.lower() in {".srt", ".vtt"}:
        kept = []
        for i, line in enumerate(lines):
            follows = i + 1 < len(lines) and "-->" in lines[i + 1]
            if line and "-->" not in line and line != "WEBVTT" and not (line.isdigit() and follows):
                kept.append(line)
        return kept
    return [x for x in lines if x]


# ---------- 检查 ----------

def phrases(claim: dict) -> list[str]:
    """同一条说法在片里的各种写法：口播一种，字卡可能另一种。"""
    also = claim.get("also")
    return [claim["text"], *(x for x in also if _text(x))] if isinstance(also, list) else [claim["text"]]


def found(claim: dict, film: str) -> list[tuple[int, int]]:
    return [s for text in phrases(claim) for s in spans(text, film)]


def dates(value: str) -> list[str]:
    """录制日期在画面上的几种写法，不用另外登记。"""
    when = day(value)
    return [f"{when:%Y-%m-%d}", f"{when:%m-%d}", f"{when.year}年{when.month}月{when.day}日",
            f"{when.month}月{when.day}日", f"{when.month}月{when.day}号"] if when else []


def task_problem(task: dict) -> str:
    start, end = seconds(task.get("start")), seconds(task.get("end"))
    if not _text(task.get("what")):
        return "没写测了什么（what）"
    if start is None or end is None or start >= end:
        return "没写从录屏的第几分几秒测到第几分几秒（start、end）"
    if task.get("result") not in RESULTS:
        return f"没写结果（result，可选 {'、'.join(RESULTS)}）"
    if not _text(task.get("saw")):
        return "没写看到的结果（saw）"
    return ""


def check_relation(ledger: dict, film: str, rep: Report) -> None:
    relation = ledger["relation"]
    kind, say = relation["kind"], _text(relation.get("say"))
    if kind == "own":
        rep.error("own-product", "测的是自己的产品，观众不会当成实测。", "改用产品宣传片。")
    elif kind in MUST_SAY and not (say and spans(say, film)):
        rep.error("relation", f"这款产品是{RELATIONS[kind]}，片里和文案里都没说。",
                  "在口播、字卡或发布文案里说清楚，再把那句话抄进 relation.say。")
    if kind == "paid":
        rep.notes.append("收费合作：发布时按平台规则声明。")


def check_label(ledger: dict, film: str, covered: list[tuple[int, int]], rep: Report) -> None:
    broken = {t["id"]: task_problem(t) for t in ledger["tasks"]}
    for tid, problem in broken.items():
        if problem:
            rep.error("task", f"任务 {tid} {problem}。", "补上；录屏里没有就补录，或者删掉这个任务。")
    proven = [c for c in ledger["claims"] if c["type"] == "tested" and broken.get(_text(c.get("task"))) == ""]
    if ledger["label"] == "实测" and not proven:
        rep.error("label", "没有一个从头测到尾的任务，不能叫「实测」。", "补测一个真实任务，或者把 label 改成「体验」。")
    if ledger["label"] == "体验":
        for m in TESTED_WORD.finditer(film):
            if not any(a <= m.start() and m.end() <= b for a, b in covered):
                rep.error("label", f"片子定的是「体验」，片里或文案里却写了「{m.group()}」。",
                          "改成「体验」「上手」；栏目名这类固定叫法，加进 plain。")


def check_numbers(claim: dict, evidence: str, owner: str, rep: Report) -> None:
    have = values(evidence)
    calc = _text(claim.get("calc"))
    if calc:
        result, used = calculate(calc)
        if result is None:
            rep.error("calc", f"{owner}的算式看不懂：{calc}", "只写数字、加减乘除和括号，例如 0.6*60。")
            return
        strange = [x for x in used if x not in have | CONVERT]
        if strange:
            rep.error("calc", f"{owner}的算式用了录屏里没有的数：{'、'.join(f'{x:g}' for x in strange)}",
                      "照录屏里看到的数重新算。")
            return
        have = have | {result}
    lost = [x for x in sorted(values(" ".join(phrases(claim)))) if not any(abs(x - y) < 0.005 for y in have)]
    if lost:
        shown = "、".join(f"{x:g}" for x in lost)
        extra = f"，算出来是 {calculate(calc)[0]:g}" if calc else ""
        rep.error("number", f"{owner}里的 {shown} 和录屏对不上：{evidence}{extra}",
                  "照录屏改；说错了就剪掉这句，不用字幕改口。算出来的数把算式写进 calc。")


def check_tested(ledger: dict, claim: dict, owner: str, rep: Report) -> None:
    task = ledger["_tasks"].get(_text(claim.get("task")))
    if not task:
        rep.error("no-evidence", f"{owner}写的是亲测，账本里没有对应的任务。", "登记是哪个任务测出来的；没测过就剪掉。")
        return
    if task_problem(task):
        return
    if claim.get("measures") == "time":
        real = seconds(task["end"]) - seconds(task["start"])
        said = spoken_time(claim["text"])
        if not said:
            rep.error("time", f"{owner}里听不出多长时间。", "说出具体的时长，或者去掉 measures。")
            return
        text = claim["text"]
        if re.search("不到|以内|之内", text):
            wrong = real > said[0]
        elif re.search("超过|多(?:分|秒|个?小时)|[分秒]多", text):
            wrong = real < said[0]
        else:
            wrong = abs(real - said[0]) > said[1]
        if wrong:
            rep.error("time", f"{owner}，录屏里实际用了{show(real)}。", "照实际的时间说。")
    elif claim.get("measures") == "spent":
        spent = task.get("spent") if isinstance(task.get("spent"), dict) else {}
        before, after = spent.get("before"), spent.get("after")
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (before, after)):
            rep.error("spent", f"{owner}没有测之前、测之后的余额。", "在任务的 spent 里补 before 和 after；没记下来就剪掉。")
            return
        real = abs(before - after)
        if not any(abs(x - real) < 0.005 for x in values(claim["text"])):
            rep.error("spent", f"{owner}，实际花了 {real:g}{_text(spent.get('unit'))}。", "照实际花的说。")
    else:
        check_numbers(claim, " ".join([task["what"], task["saw"], _text(claim.get("saw"))]), owner, rep)


def check_claims(ledger: dict, film: str, on: dt.date, publish: bool, rep: Report) -> None:
    length = seconds(ledger["recording"].get("length"))
    clocks = [(f"「{c['text']}」", c.get("at")) for c in ledger["claims"]]
    clocks += [(f"任务 {t['id']}", t.get(k)) for t in ledger["tasks"] for k in ("start", "end")]
    for owner, clock in clocks:
        if _text(clock) and length is not None and (seconds(clock) or 0) > length:
            rep.error("clock", f"{owner}写的时间 {clock} 超出了录屏（{ledger['recording']['length']}）。", "回录屏里重新找。")

    for claim in ledger["claims"]:
        text, kind = claim["text"], claim["type"]
        owner = f"「{text}」"
        if film and not found(claim, film):
            rep.notes.append(f"{owner}在账本里，片里没有。剪掉了就从账本删掉，改了说法就照片里的改。")
        if kind == "tested":
            check_tested(ledger, claim, owner, rep)
        elif kind == "opinion":
            if values(" ".join(phrases(claim))):
                rep.error("opinion-number", f"{owner}登记成看法，里面却有数字。", "数字要有出处，改成其他三类之一。")
        else:
            where = seconds(claim.get("at")) is not None or (kind == "vendor" and _text(claim.get("url")))
            if not where or not _text(claim.get("saw")):
                rep.error("no-evidence", f"{owner}没写在录屏哪一秒、看到的是什么字。",
                          "补 at 和 saw（照画面逐字抄）；找不到就剪掉。")
            else:
                check_numbers(claim, claim["saw"], owner, rep)
            if kind == "vendor" and not ATTRIBUTED.search(text):
                rep.error("vendor", f"{owner}是产品方的说法，听起来像你自己的结论。",
                          "说清是谁说的，例如「官网写着」；说不清就剪掉。")
        if kind in {"tested", "screen"} and ABSOLUTE.search(flat(text)):
            rep.error("absolute", f"{owner}说得太满，测一次证明不了。", "换成实际测到的结果；要引用产品方的话，说清是谁说的。")

        until = _text(claim.get("until"))
        if OFFER.search(text) and not until:
            rep.error("offer", f"{owner}是限时优惠，没写哪天截止。", "把截止日期写进 until；页面上没写，就填「没写」。")
        elif until and until != "没写":
            end = day(until)
            if not end:
                rep.error("offer", f"{owner}的 until 看不懂：{until}", "写成 2026-03-31，或者「没写」。")
            elif end < on:
                rep.error("expired", f"{owner}到 {until} 就截止了，今天是 {on}。", "剪掉这句，或者在口播里点明录制日期后问作者。")
        if publish and kind in {"screen", "vendor"} and (PRICE.search(flat(text)) or until) \
                and day(claim.get("checked_on")) != on:
            rep.error("recheck", f"{owner}今天还没复查。", "打开产品页再看一次，没变就把今天的日期写进 checked_on。")


def check_film(ledger: dict, film: str, covered: list[tuple[int, int]], rep: Report) -> None:
    def loose(m) -> bool:
        return not any(a <= m.start() and m.end() <= b for a, b in covered)

    def around(m) -> str:
        return film[max(0, m.start() - 8):m.end() + 8].replace("|", " ").strip()

    for m in NUMBER.finditer(film):
        each = EACH.fullmatch(m.group()) and not QUICK.match(film, m.end())
        if m.group() not in HARMLESS and not each and loose(m):
            rep.error("loose-number", f"「{around(m)}」里的 {m.group()} 没有登记。",
                      "登记出处；型号、栏目名这类不用证明的，加进 plain。")
    for m in LOUD.finditer(film):
        if loose(m):
            rep.error("loose-claim", f"「{around(m)}」里的「{m.group()}」没有登记。", "登记出处，或者剪掉。")
    for m in PENDING.finditer(film):
        rep.error("pending", f"画面上写了「{m.group()}」。", "没查清的内容剪掉，不贴标签。")

    vendor = [s for c in ledger["claims"] if c["type"] == "vendor" for s in found(c, film)]
    speed = [m for m in SPEED.finditer(film) if not any(a <= m.start() and m.end() <= b for a, b in vendor)]
    timed = any(c["type"] == "tested" and c.get("measures") == "time" and found(c, film)
                for c in ledger["claims"])
    if speed and not timed:
        rep.error("speed", f"「{around(speed[0])}」说了快慢，片里没有实际用时。", "补一句测出来的时长，或者剪掉。")


def check(ledger: dict, lines=None, cards=None, copy=None, on=None, publish=False) -> Report:
    """lines 是字幕，cards 是画面上其余的字（没有就给空列表），copy 是标题和简介。"""
    rep = Report()
    on = on or dt.date.today()
    if lines is None:
        rep.missing.append("字幕（--subs）")
    if cards is None:
        rep.missing.append("画面上的字（--cards，没有就用 --no-cards）")
    every = [*(lines or []), *(cards or []), *(copy or [])]
    film = join(every) if every else ""
    covered = [s for c in ledger["claims"] for s in found(c, film)]
    covered += [s for t in [*ledger["plain"], *dates(ledger["recorded_on"])] for s in spans(t, film)]

    if film or ledger["relation"]["kind"] == "own":
        check_relation(ledger, film, rep)
    check_label(ledger, film, covered, rep)
    check_claims(ledger, film, on, publish, rep)
    if film:
        check_film(ledger, film, covered, rep)
        for name, pattern in SECRETS.items():
            if any(pattern.search(x) for x in every):
                rep.error("private-text", f"字幕、字卡或文案里有{name}。", "去掉。")

    bad = [c for c in ledger["claims"] if c.get("bad") is True and (not film or found(c, film))]
    if not bad and not _text(ledger.get("one_sided")):
        what = "整条片子没有一处不满意或不适合的地方。"
        fix = "把真实的不足留下来，在那条 claim 上写 bad: true；真没有，就把原因写进 one_sided。"
        if ledger["label"] == "实测":
            rep.error("one-sided", what, fix)
        else:
            rep.notes.append(what + fix)
    for key, label in PRIVACY.items():
        if not _text(ledger["privacy"].get(key)):
            rep.error("privacy", f"没写{label}查过没有。", f"看一遍成片，把结果写进 privacy.{key}。")
    if len(ledger["ask_author"]) > 3:
        rep.notes.append(f"要作者定的事有 {len(ledger['ask_author'])} 件，先自己查清几件，最多留三件。")
    return rep


# ---------- 输出 ----------

def where(ledger: dict, claim: dict) -> str:
    task = ledger["_tasks"].get(_text(claim.get("task")))
    if claim["type"] == "tested" and task:
        return f"录屏 {_text(task.get('start'))}–{_text(task.get('end'))}"
    if _text(claim.get("at")):
        return f"录屏 {claim['at']}"
    return _text(claim.get("url"))


def evidence(ledger: dict, claim: dict) -> str:
    task = ledger["_tasks"].get(_text(claim.get("task")))
    if claim["type"] != "tested" or not task:
        return _text(claim.get("saw"))
    start, end = seconds(task.get("start")), seconds(task.get("end"))
    if claim.get("measures") == "time" and start is not None and end is not None:
        return f"实际用了{show(end - start)}"
    spent = task.get("spent")
    if claim.get("measures") == "spent" and isinstance(spent, dict):
        return f"余额从 {spent.get('before')} 到 {spent.get('after')} {_text(spent.get('unit'))}".strip()
    return _text(claim.get("saw")) or _text(task.get("saw"))


def pick(ledger: dict, count: int = 3) -> list[dict]:
    """抽几条回录屏核对：头、中、尾。"""
    items = [c for c in ledger["claims"] if c["type"] != "opinion"]
    if len(items) <= count:
        return items
    return [items[round(i * (len(items) - 1) / (count - 1))] for i in range(count)]


def render(rep: Report, ledger: dict, publish: bool = False) -> str:
    out, goal = [], "发布" if publish else "交审"
    if rep.status == "fail":
        out.append(f"不能{goal}，有 {len(rep.errors)} 处要改：\n")
        for i, item in enumerate(rep.errors, 1):
            out += [f"{i}. {item['what']}", f"   改法：{item['fix']}"]
    if rep.missing:
        out.append(("\n" if rep.errors else "") + f"还缺{'、'.join(rep.missing)}，补上再查一遍才能{goal}。")
    if rep.status == "pass":
        out.append(f"可以{goal}：{len(ledger['claims'])} 条说法都有出处。")
        out += ["抽这几条，回录屏看一眼："] + [f"- 「{c['text']}」：{where(ledger, c)}" for c in pick(ledger)]
    if rep.notes:
        out += ["", "提醒："] + [f"- {x}" for x in rep.notes]
    return "\n".join(out)


def table(ledger: dict) -> str:
    def cell(value) -> str:
        return _text(value).replace("|", "／").replace("\n", " ") or "—"

    out = [f"# 实测账本 · {ledger['product']}", "",
           f"{ledger['label']}，{ledger['recorded_on']} 录制，{RELATIONS[ledger['relation']['kind']]}。", ""]
    if ledger["tasks"]:
        out += ["## 测了什么", "", "| 任务 | 预期 | 结果 | 用时 | 花费 |", "| --- | --- | --- | --- | --- |"]
        for task in ledger["tasks"]:
            start, end = seconds(task.get("start")), seconds(task.get("end"))
            took = show(end - start) if start is not None and end is not None and end > start else "—"
            spent = task.get("spent") if isinstance(task.get("spent"), dict) else {}
            before, after = spent.get("before"), spent.get("after")
            cost = "—"
            if isinstance(before, (int, float)) and isinstance(after, (int, float)):
                cost = f"{abs(before - after):g} {_text(spent.get('unit'))}".strip()
            result = RESULTS.get(task.get("result"), "没写")
            out.append(f"| {cell(task.get('what'))} | {cell(task.get('expect'))} | "
                       f"{result}：{cell(task.get('saw'))} | {took} | {cost} |")
        out.append("")
    out += ["## 片里说了什么", "", "| 说法 | 类型 | 出处 | 看到的 |", "| --- | --- | --- | --- |"]
    for claim in ledger["claims"]:
        saw = evidence(ledger, claim)
        until = _text(claim.get("until"))
        saw += f"（截止：{until}）" if until else ""
        out.append(f"| {cell(claim['text'])} | {TYPES[claim['type']]} | {cell(where(ledger, claim))} | {cell(saw)} |")
    if _text(ledger.get("one_sided")):
        out += ["", f"没有写不足，原因：{ledger['one_sided']}"]
    if ledger["ask_author"]:
        out += ["", "## 请你定", ""] + [f"{i}. {x}" for i, x in enumerate(ledger["ask_author"], 1)]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="产品实测片交审前的账本检查")
    sub = parser.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("check", help="交审前检查")
    one.add_argument("ledger", type=Path, help="账本 review.json")
    one.add_argument("--subs", type=Path, help="字幕：.srt、.vtt，或一行一句的 .txt")
    group = one.add_mutually_exclusive_group()
    group.add_argument("--cards", type=Path, help="画面上除字幕以外的字：.txt 或带 cards 列表的 .json")
    group.add_argument("--no-cards", action="store_true", help="画面上除字幕以外没有字")
    one.add_argument("--copy", type=Path, help="要发布的标题和简介，.txt")
    one.add_argument("--publish", action="store_true", help="发布当天复查：价格和活动都要当天再看过")
    one.add_argument("--on", help="按哪一天查，默认今天，例如 2026-03-16")
    one.add_argument("--json", action="store_true", help="输出 JSON")
    two = sub.add_parser("table", help="生成给作者看的实测账本")
    two.add_argument("ledger", type=Path, help="账本 review.json")
    two.add_argument("-o", "--output", type=Path, help="写到文件；不写就打印")
    args = parser.parse_args(argv)
    try:
        ledger = load(args.ledger)
        if args.cmd == "table":
            text = table(ledger)
            if args.output:
                args.output.write_text(text, encoding="utf-8")
                print(f"已写到 {args.output}")
            else:
                print(text, end="")
            return 0
        on = dt.date.today()
        if args.on:
            on = day(args.on)
            if not on:
                raise BadInput(f"--on 要写成 2026-03-16 这样的日期：{args.on}")
        rep = check(
            ledger,
            read_lines(args.subs) if args.subs else None,
            read_lines(args.cards) if args.cards else [] if args.no_cards else None,
            read_lines(args.copy) if args.copy else None,
            on, args.publish)
    except BadInput as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"status": rep.status, "errors": rep.errors, "notes": rep.notes,
                          "missing": rep.missing}, ensure_ascii=False, indent=2))
    else:
        print(render(rep, ledger, args.publish))
    return 0 if rep.status == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
