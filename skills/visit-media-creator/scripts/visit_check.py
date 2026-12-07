#!/usr/bin/env python3
"""企业探访片交审前的出处检查。

用法：
  visit_check.py check visit.json [--cards 字卡文件] [--subs 字幕.srt] [--video 成片.mp4] [--json]
  visit_check.py table visit.json [-o 出处表.md]

check 的退出码：0 可以交审，1 还不能交审，2 文件读不了或格式不对。
没给 --cards 时只检查出处表本身，不算可以交审。
字卡文件可以是 .txt（一行一句，卡与卡之间空一行），也可以是带 cards 列表的 .json。
出处表的字段见 references/source-ledger.md。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

SCHEMA = "visit-ledger/v1"
KINDS = {
    "written": "对方写的",
    "public": "公开资料",
    "reviewer": "对方审片时给的",
    "spoken": "讲解原话",
    "transcript": "机器转写",
    "ours": "我们自己的说法",
}
STRONG = {"written", "public", "reviewer"}
WEAK = {"transcript", "ours"}
ROLES = {
    "name": "名字",
    "idea": "理念",
    "number": "数字",
    "award": "奖项",
    "quote": "引用",
    "other": "其他",
    "plain": "没有事实的字",
}
PRIVACY = {
    "qr": "二维码",
    "contact": "地址和电话",
    "screen": "屏幕上的内部信息",
    "faces": "认得出脸的员工",
}
CLOCK = re.compile(r"\d{1,2}:\d{2}")
CJK_TERM = re.compile(r"[\u3400-\u9fff]+")
COINED = re.compile(r"主义|理念|哲学|美学|宣言")
LETTER_LINE = re.compile(r"([A-Z])\s*[·:：=|–—-]\s*(.+)")


class BadInput(Exception):
    """文件读不了，或格式不对。"""


class Report:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.notes: list[str] = []
        self.unchecked: list[str] = []
        self.cards_given = True

    @property
    def status(self) -> str:
        if self.errors:
            return "fail"
        return "pass" if self.cards_given else "incomplete"

    def error(self, code: str, what: str, fix: str) -> None:
        item = {"code": code, "what": what, "fix": fix}
        if item not in self.errors:
            self.errors.append(item)


# ---------- 文字和时间 ----------

def norm(text: str) -> str:
    """去掉空白和标点，全角转半角，方便逐字比。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    return "".join(ch for ch in text if unicodedata.category(ch)[0] not in "PSZC")


def parse_time(value: str):
    """只取当地的钟表时间，忽略时区后缀：照片里记的也是当地时间。"""
    found = re.search(
        r"(\d{4})[-:/](\d{1,2})[-:/](\d{1,2})[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?",
        value or "",
    )
    if not found:
        return None
    year, month, day, hour, minute = (int(x) for x in found.groups()[:5])
    try:
        return dt.datetime(year, month, day, hour, minute, int(found.group(6) or 0))
    except ValueError:
        return None


def _run(*cmd: str) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout


def capture_time(path: Path):
    """从文件里读拍摄时间，读不到返回 None。"""
    if shutil.which("exiftool"):
        taken = parse_time(_run("exiftool", "-s3", "-DateTimeOriginal", "-CreationDate", str(path)))
        if taken:
            return taken
    if path.suffix.lower() in {".mov", ".mp4", ".m4v"}:
        return parse_time(_run(
            "ffprobe", "-v", "error", "-show_entries",
            "format_tags=com.apple.quicktime.creationdate",
            "-of", "default=nw=1:nk=1", str(path)))
    if shutil.which("sips"):
        return parse_time(_run("sips", "-g", "creation", str(path)))
    return None


def video_title(path: Path) -> str:
    return _run("ffprobe", "-v", "error", "-show_entries", "format_tags=title",
                "-of", "default=nw=1:nk=1", str(path)).strip()


# ---------- 读文件 ----------

def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput(f"打不开 {path}：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise BadInput(f"{path} 第 {exc.lineno} 行不是合法的 JSON：{exc.msg}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise BadInput(f"{path} 不是出处表：schema 应为 {SCHEMA}")

    problems: list[str] = []
    host = data.get("host")
    if not isinstance(host, dict):
        host = {}
    if not _text(host.get("name")):
        problems.append("host.name 没填公司名")
    aliases = host.setdefault("aliases", [])
    if not isinstance(aliases, list) or not all(isinstance(x, str) for x in aliases):
        problems.append("host.aliases 要是一组名字")
        host["aliases"] = []
    visit = host.get("visit")
    if not isinstance(visit, dict):
        visit = {}
    start, end = parse_time(_text(visit.get("from"))), parse_time(_text(visit.get("to")))
    if not start or not end or start >= end:
        problems.append("host.visit 的 from、to 要写参观的起止时间，例如 2026-03-14 10:00")
    title = data.get("title")
    if not isinstance(title, dict) or not _text(title.get("text")):
        problems.append("title.text 没填片名")
    for key in ("sources", "claims", "acronyms", "subject_shots", "similar_ok", "ask_author"):
        value = data.setdefault(key, [])
        if not isinstance(value, list):
            problems.append(f"{key} 要是列表")
            data[key] = []
    if not isinstance(data.setdefault("privacy", {}), dict):
        problems.append("privacy 要是一组键值")
        data["privacy"] = {}

    seen: set[str] = set()
    for item in data["sources"]:
        sid = _text(item.get("id")) if isinstance(item, dict) else ""
        if not sid or sid in seen:
            problems.append(f"sources 里有一条没写 id，或 id 重复：{sid or '空'}")
            continue
        seen.add(sid)
        if item.get("kind") not in KINDS:
            problems.append(f"出处 {sid} 的 kind 不认识：{item.get('kind')}（可选 {'、'.join(KINDS)}）")
        for key in ("where", "text"):
            if not _text(item.get(key)):
                problems.append(f"出处 {sid} 没填 {key}")
    for item in data["claims"]:
        if not isinstance(item, dict) or not _text(item.get("text")):
            problems.append("claims 里有一条没写 text")
        elif item.get("role") not in ROLES:
            problems.append(f"「{item['text']}」的 role 不认识：{item.get('role')}（可选 {'、'.join(ROLES)}）")
    for item in data["acronyms"]:
        parts = item.get("parts") if isinstance(item, dict) else None
        if not isinstance(parts, list) or not _text(item.get("letters")):
            problems.append("acronyms 里有一条缺 letters 或 parts")
        elif not all(isinstance(p, dict) and _text(p.get("letter")) and _text(p.get("text")) for p in parts):
            problems.append(f"缩写 {item['letters']} 的每一项都要写 letter 和 text")
    for item in data["subject_shots"]:
        if not isinstance(item, dict) or not _text(item.get("for")):
            problems.append("subject_shots 里有一条没写 for")
    if problems:
        raise BadInput(f"{path} 有 {len(problems)} 处格式不对：\n" + "\n".join(f"- {p}" for p in problems))
    data["_dir"] = path.resolve().parent
    data["_sources"] = {item["id"]: item for item in data["sources"]}
    return data


def read_cards(path: Path) -> list[list[str]]:
    """返回若干张字卡，每张是几行文字。"""
    try:
        raw = path.read_text(encoding="utf-8")
        if path.suffix.lower() != ".json":
            blocks = re.split(r"\n\s*\n", raw)
            return [[x.strip() for x in b.splitlines() if x.strip()] for b in blocks if b.strip()]
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadInput(f"字卡文件读不了：{path}：{exc}") from exc
    items = data.get("cards", []) if isinstance(data, dict) else data
    cards = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            item = item.get("lines") or item.get("text") or []
        cards.append([item] if isinstance(item, str) else [str(x) for x in item])
    return cards


def read_srt(path: Path) -> list[str]:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput(f"字幕读不了：{path}：{exc}") from exc
    lines = [x.strip() for x in raw.splitlines()]
    return [x for x in lines if x and "-->" not in x and not x.isdigit()]


# ---------- 检查 ----------

def find_file(ledger: dict, name: str):
    """先按出处表所在的文件夹找，再按当前文件夹找。"""
    return next((base / name for base in (ledger["_dir"], Path.cwd()) if (base / name).is_file()), None)


def check_source(ledger: dict, sid: str, owner: str, rep: Report):
    """找到出处并检查它自己站不站得住；站不住时记错，返回 None。"""
    source = ledger["_sources"].get(sid or "")
    if not source:
        rep.error("no-source", f"{owner}没有出处。", "登记它是从哪里来的；查不到就从画面上拿掉。")
        return None
    kind = source["kind"]
    if kind in {"written", "public"}:
        file, url = _text(source.get("file")), _text(source.get("url"))
        if not file and not url:
            rep.error("source-file", f"出处 {sid} 没写是哪个文件或网址。",
                      "在 sources 里补 file 或 url，让别人能打开来看。")
        elif file and not find_file(ledger, file):
            rep.error("source-file", f"出处 {sid} 的文件打不开：{file}", "改成能打开的路径。")
    if kind == "spoken" and not CLOCK.search(source["where"]):
        rep.error("source-clock", f"出处 {sid} 是讲解原话，没写在录音的第几分几秒。",
                  "听一遍原声，把时间写进 where，例如「讲解录音 00:12:31」。")
    return source


def check_title(ledger: dict, rep: Report) -> None:
    title = ledger["title"]
    text = title["text"]
    if not _text(title.get("author_said")):
        source = check_source(ledger, _text(title.get("source")), f"片名「{text}」", rep)
        if source and source["kind"] not in STRONG:
            rep.error("title-source",
                      f"片名「{text}」的出处是{KINDS[source['kind']]}，不是对方写出来的名字或理念。",
                      "换成对方的名字或理念；作者就要用这个片名，把他的原话记进 title.author_said。")
        elif source and norm(text) not in norm(source["text"]):
            rep.error("title-source", f"片名「{text}」和出处写的不一样：{source['text']}",
                      "照对方的写法逐字改。")
    appears = title.get("appears")
    appears = appears if isinstance(appears, dict) else {}
    for place, value in appears.items():
        if norm(text) not in norm(_text(value)):
            rep.error("title-mismatch", f"{place}上写的是「{value}」，片名是「{text}」。",
                      "首帧、片名卡、封面、文件名和文件信息一起改成同一个片名。")
    if len(appears) < 3:
        rep.notes.append("片名只登记了不到三处。首帧、片名卡、封面、文件名都看一眼，写进 title.appears。")


def check_claims(ledger: dict, rep: Report) -> None:
    for claim in ledger["claims"]:
        role, text = claim["role"], claim["text"]
        if role == "plain":
            continue
        owner = f"{ROLES[role]}「{text}」" if role != "other" else f"「{text}」"
        source = check_source(ledger, _text(claim.get("source")), owner, rep)
        if not source:
            continue
        kind = source["kind"]
        if kind in WEAK or (role in {"name", "idea"} and kind == "spoken"):
            fix = "去对方的展板、演示屏、官网找原文；找不到就先不写。" if role in {"name", "idea"} \
                else "听原声核实，记下时间；核不实就不写。"
            rep.error("claim-source", f"{owner}的出处只有{KINDS[kind]}。", fix)
        elif role in {"name", "idea", "quote"} and norm(text) not in norm(source["text"]):
            rep.error("claim-text", f"{owner}和出处写的不一样：{source['text']}", "照出处逐字改。")
        elif role in {"number", "award", "other"}:
            have = set(re.findall(r"\d+", norm(source["text"])))
            lost = [x for x in re.findall(r"\d+", norm(text)) if x not in have]
            if lost:
                rep.error("claim-number", f"{owner}里的 {'、'.join(lost)} 在出处里找不到：{source['text']}",
                          "照出处改数字。")
        if role in {"other", "quote"} and kind == "spoken" and COINED.search(text):
            rep.notes.append(f"{owner}像是对方的理念。是的话 role 写 idea，去找他们写的原文。")


def _missing(part: str, full: str):
    """part 是 full 按顺序缺了几个字母时，返回缺的字母，否则返回 None。"""
    lost, i = [], 0
    for ch in full:
        if i < len(part) and part[i] == ch:
            i += 1
        else:
            lost.append(ch)
    return lost if i == len(part) and lost else None


def known_acronyms(ledger: dict) -> list[str]:
    names = [ledger["host"]["name"], *ledger["host"]["aliases"]]
    words = [w for n in names for w in re.findall(r"[A-Z]+", n) if 2 <= len(w) <= 6]
    words += [re.sub(r"[^A-Z]", "", a["letters"].upper()) for a in ledger["acronyms"]]
    return list(dict.fromkeys(w for w in words if w))


def _check_letters(letters: list[str], known: list[str], owner: str, rep: Report) -> None:
    joined = "".join(letters)
    if joined in known:
        return
    for full in known:
        lost = _missing(joined, full)
        if lost:
            rep.error("acronym", f"{owner}把 {full} 拆成了 {'、'.join(letters)}，少了 {'、'.join(lost)}。",
                      "有几个字母就写几项，每一项都找到出处。")
            return
    rep.notes.append(f"{owner}里的字母 {'、'.join(letters)} 拼不出对方的名字，看看是不是写错了。")


def check_acronyms(ledger: dict, rep: Report) -> None:
    known = known_acronyms(ledger)
    for item in ledger["acronyms"]:
        full = re.sub(r"[^A-Z]", "", item["letters"].upper())
        letters = [p["letter"].strip().upper() for p in item["parts"]]
        _check_letters(letters, [full, *known], "缩写登记", rep)
        for part in item["parts"]:
            owner = f"缩写里的 {part['letter']}（{part['text']}）"
            source = check_source(ledger, _text(part.get("source")), owner, rep)
            if source and source["kind"] in WEAK:
                rep.error("claim-source", f"{owner}的出处只有{KINDS[source['kind']]}。", "听原声或找对方写的核实。")


def check_shots(ledger: dict, rep: Report) -> int:
    visit = ledger["host"]["visit"]
    start, end = parse_time(visit["from"]), parse_time(visit["to"])
    if not any("片名" in s["for"] for s in ledger["subject_shots"]):
        rep.error("shot-missing", "没有登记片名底下是哪个画面。", "在 subject_shots 里写上文件和画面里能看到的对方标识。")
    from_file = 0
    for shot in ledger["subject_shots"]:
        owner = f"「{shot['for']}」的画面"
        if not _text(shot.get("mark")):
            rep.error("shot-mark", f"{owner}里看不到对方的标识。", "换成门头、品牌墙这类带对方招牌或 Logo 的画面。")
        if shot.get("provided_by_host"):
            continue
        stated, taken = parse_time(_text(shot.get("taken"))), None
        name = _text(shot.get("original")) or _text(shot.get("file"))
        path = find_file(ledger, name) if name else None
        if path:
            taken = capture_time(path)
            from_file += bool(taken)
        elif name:
            rep.error("shot-file", f"{owner}打不开：{name}", "改成能打开的路径，最好指向带拍摄时间的原片。")
        if taken and stated and abs((taken - stated).total_seconds()) > 300:
            rep.error("shot-time",
                      f"{owner}登记的时间是 {stated:%m-%d %H:%M}，文件里记的是 {taken:%m-%d %H:%M}。",
                      "以文件里的时间为准，看看是不是拿错了图。")
        when = taken or stated
        if not when:
            rep.error("shot-time", f"{owner}不知道是什么时候拍的。", "填 taken，或用 original 指向带拍摄时间的原片。")
        elif not start <= when <= end:
            until = f"{end:%H:%M}" if start.date() == end.date() else f"{end:%m-%d %H:%M}"
            rep.error("shot-time",
                      f"{owner}拍于 {when:%m-%d %H:%M}，不在参观时间里（{start:%m-%d %H:%M} 到 {until}）。",
                      "看清招牌是不是别家的；换成参观时拍的画面。")
    return from_file


def _one_edit(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:]
    return (a[i + 1:] == b[i:]) if len(a) > len(b) else (a[i:] == b[i + 1:])


def check_similar(ledger: dict, texts: list[str], rep: Report) -> None:
    """找和对方写法只差一两个字的词，多半是写错了。"""
    terms = [ledger["host"]["name"], *ledger["host"]["aliases"], ledger["title"]["text"]]
    for claim in ledger["claims"]:
        source = ledger["_sources"].get(_text(claim.get("source")))
        if claim["role"] in {"name", "idea"} and source and source["kind"] in STRONG \
                and norm(claim["text"]) in norm(source["text"]):
            terms.append(claim["text"])
    allowed = {norm(x) for x in ledger["similar_ok"] if isinstance(x, str)}
    exact = {norm(t) for t in terms}
    for term in dict.fromkeys(t for t in terms if t):
        key = norm(term)
        for text in dict.fromkeys(texts):
            hits: list[str] = []
            if CJK_TERM.fullmatch(key) and len(key) >= 4:
                body, limit = norm(text), 1 if len(key) < 7 else 2
                for i in range(len(body) - len(key) + 1):
                    window = body[i:i + len(key)]
                    if 0 < sum(x != y for x, y in zip(key, window)) <= limit:
                        hits.append(window)
            elif re.fullmatch(r"[a-z]{5,}", key):
                words = re.findall(r"[a-z]+", unicodedata.normalize("NFKC", text).lower())
                hits = [w for w in words if len(w) >= 5 and _one_edit(w, key)]
            for hit in hits:
                if hit not in allowed and hit not in exact:
                    rep.error("similar", f"「{text}」里的「{hit}」，和对方写的「{term}」只差一点，多半写错了。",
                              "照对方的写法改；确实是另一个词，就加进 similar_ok。")


def split_letters(card: list[str]) -> list[str]:
    """把「S · 向阳」拆成「S」和「向阳」，方便认出缩写。"""
    lines: list[str] = []
    for line in card:
        found = LETTER_LINE.fullmatch(line.strip())
        lines += list(found.groups()) if found else [line.strip()]
    return lines


def check_cards(ledger: dict, cards: list[list[str]], rep: Report) -> None:
    names = [ledger["host"]["name"], *ledger["host"]["aliases"], ledger["title"]["text"]]
    said = [c["text"] for c in ledger["claims"]]
    said += [p["text"] for a in ledger["acronyms"] for p in a["parts"]]
    known = [x for x in (norm(t) for t in names + said) if x]
    acronyms = known_acronyms(ledger)
    singles: list[str] = []
    for card in map(split_letters, cards):
        letters = [x for x in card if re.fullmatch(r"[A-Z]", x)]
        if len(letters) >= 2:
            _check_letters(letters, acronyms, "字卡", rep)
        else:
            singles += letters
        for line in card:
            key = norm(line)
            if not key or re.fullmatch(r"[A-Z]", line) or any(key in k for k in known):
                continue
            rest = key
            for item in sorted(known, key=len, reverse=True):
                rest = rest.replace(item, "")
            if rest:
                rep.error("card", f"字卡上的「{line}」没有登记出处。", "在 claims 里补上；没有事实的字，role 写 plain。")
    if len(singles) >= 2:
        _check_letters(singles, acronyms, "字卡", rep)


def check_video(ledger: dict, path: Path, rep: Report) -> None:
    text = ledger["title"]["text"]
    if not path.is_file():
        raise BadInput(f"找不到成片：{path}")
    if norm(text) not in norm(path.stem):
        rep.error("title-mismatch", f"成片的文件名是「{path.name}」，里面没有片名「{text}」。", "文件名改成同一个片名。")
    if not shutil.which("ffprobe"):
        rep.unchecked.append("没装 ffprobe，文件信息里的片名没查。")
        return
    tag = video_title(path)
    if tag and norm(text) not in norm(tag):
        rep.error("title-mismatch", f"成片的文件信息里写的片名是「{tag}」，应是「{text}」。", "重新封装，把片名改过来。")
    elif not tag:
        rep.notes.append("成片的文件信息里没有片名。")


def check(ledger: dict, cards=None, subs=None, video=None) -> Report:
    rep = Report()
    check_title(ledger, rep)
    check_claims(ledger, rep)
    check_acronyms(ledger, rep)
    from_file = check_shots(ledger, rep)
    texts = [c["text"] for c in ledger["claims"]]
    appears = ledger["title"].get("appears")
    texts += [v for v in appears.values() if isinstance(v, str)] if isinstance(appears, dict) else []
    if cards is not None:
        check_cards(ledger, cards, rep)
        texts += [line for card in cards for line in card]
    else:
        rep.cards_given = False
    if subs is not None:
        texts += subs
    else:
        rep.unchecked.append("没给字幕（--subs），字幕里有没有写错对方的名字没查。")
    check_similar(ledger, texts, rep)
    if video is not None:
        check_video(ledger, video, rep)
    else:
        rep.unchecked.append("没给成片（--video），文件名和文件信息里的片名没查。")
    if ledger["subject_shots"] and not from_file:
        rep.unchecked.append("拍摄时间都是手填的，没能从文件里读到。")
    for key, label in PRIVACY.items():
        if not _text(ledger["privacy"].get(key)):
            rep.error("privacy", f"没写{label}查过没有。", f"看一遍成片，把结果写进 privacy.{key}。")
    if len(ledger["ask_author"]) > 3:
        rep.notes.append(f"要作者定的事有 {len(ledger['ask_author'])} 件，先自己查清几件，最多留三件。")
    return rep


# ---------- 输出 ----------

def render(rep: Report, ledger: dict) -> str:
    out = []
    if rep.status == "fail":
        out.append(f"不能交审，有 {len(rep.errors)} 处要改：\n")
        for i, item in enumerate(rep.errors, 1):
            out += [f"{i}. {item['what']}", f"   改法：{item['fix']}"]
    if not rep.cards_given:
        out.append(("\n" if rep.errors else "") + "还没对字卡：加上 --cards 再查一遍，才能交审。")
    if rep.status == "pass":
        count = sum(c["role"] != "plain" for c in ledger["claims"])
        out.append(f"可以交审：片名和画面上登记的 {count} 条内容都有出处。")
        out.append("还要自己看一遍：片名画面的招牌、首帧和封面上的字。")
    if rep.notes:
        out += ["", "提醒："] + [f"- {x}" for x in rep.notes]
    if rep.unchecked:
        out += ["", "这次没查到的："] + [f"- {x}" for x in rep.unchecked]
    return "\n".join(out)


def table(ledger: dict) -> str:
    def cell(value) -> str:
        return _text(value).replace("|", "／").replace("\n", " ") or "—"

    def row(text, at, sid) -> str:
        source = ledger["_sources"].get(_text(sid))
        kind = KINDS[source["kind"]] if source else "没有出处"
        return f"| {cell(text)} | {cell(at)} | {kind} | {cell(source['where']) if source else '—'} |"

    title = ledger["title"]
    said = _text(title.get("author_said"))
    out = [f"# 出处表 · {title['text']}", "", "| 画面上的内容 | 时间 | 出处 | 在哪里看到的 |", "| --- | --- | --- | --- |"]
    if said:
        out.append(f"| 片名：{cell(title['text'])} | {cell(title.get('at'))} | 作者定的 | {cell(said)} |")
    else:
        out.append(row(f"片名：{title['text']}", title.get("at"), title.get("source")))
    out += [row(c["text"], c.get("at"), c.get("source")) for c in ledger["claims"] if c["role"] != "plain"]
    for item in ledger["acronyms"]:
        out += [row(f"{item['letters']} 的 {p['letter']}：{p['text']}", item.get("at"), p.get("source"))
                for p in item["parts"]]
    if ledger["ask_author"]:
        out += ["", "## 请你定", ""] + [f"{i}. {x}" for i, x in enumerate(ledger["ask_author"], 1)]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="企业探访片交审前的出处检查")
    sub = parser.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("check", help="交审前检查")
    one.add_argument("ledger", type=Path, help="出处表 visit.json")
    one.add_argument("--cards", type=Path, help="字卡：.txt 或带 cards 列表的 .json")
    one.add_argument("--subs", type=Path, help="字幕 .srt")
    one.add_argument("--video", type=Path, help="审片版成片")
    one.add_argument("--json", action="store_true", help="输出 JSON")
    two = sub.add_parser("table", help="生成给作者看的出处表")
    two.add_argument("ledger", type=Path, help="出处表 visit.json")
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
        rep = check(ledger,
                    read_cards(args.cards) if args.cards else None,
                    read_srt(args.subs) if args.subs else None,
                    args.video)
    except BadInput as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"status": rep.status, "errors": rep.errors, "notes": rep.notes,
                          "unchecked": rep.unchecked}, ensure_ascii=False, indent=2))
    else:
        print(render(rep, ledger))
    return 0 if rep.status == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
