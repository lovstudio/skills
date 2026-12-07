#!/usr/bin/env python3
"""对方说的那一秒，在新版里是哪一秒。

用法：
  find_moment.py --old 他看的那版.srt --at 0:50-0:58 [--new 最新版.srt]

先列出旧版那一段说了哪几句，再到新版里找同样的话。那一段没人说话时，列出前后各一句。
退出码：0 找到了，1 旧版那一段附近没有字幕，2 文件或时间写得不对。
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
import unicodedata
from pathlib import Path

STAMP = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")


class BadInput(Exception):
    """文件或时间写得不对。"""


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(ch for ch in text if unicodedata.category(ch)[0] not in "PSZC")


def read_srt(path: Path) -> list[tuple[float, float, str]]:
    try:
        raw = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput(f"字幕读不了：{path}：{exc}") from exc
    cues = []
    for block in re.split(r"\n\s*\n", raw):
        found = STAMP.search(block)
        if not found:
            continue
        h1, m1, s1, f1, h2, m2, s2, f2 = found.groups()
        start = int(h1) * 3600 + int(m1) * 60 + int(s1) + int(f1.ljust(3, "0")) / 1000
        end = int(h2) * 3600 + int(m2) * 60 + int(s2) + int(f2.ljust(3, "0")) / 1000
        text = " ".join(x.strip() for x in block[found.end():].splitlines() if x.strip())
        if text:
            cues.append((start, end, text))
    if not cues:
        raise BadInput(f"{path} 里没有字幕。")
    return sorted(cues)


def parse_clock(value: str) -> float:
    """1:15、01:15.5、1:02:03、1分15秒、75（秒）都认。"""
    value = value.strip().replace("：", ":").replace("分钟", ":").replace("分", ":").replace("秒", "")
    parts = (value + "0" if value.endswith(":") else value).split(":")
    try:
        numbers = [float(x) for x in parts]
    except ValueError as exc:
        raise BadInput(f"时间看不懂：{value}（写成 1:15 或 0:50-0:58）") from exc
    if len(numbers) > 3 or any(n < 0 for n in numbers):
        raise BadInput(f"时间看不懂：{value}（写成 1:15 或 0:50-0:58）")
    seconds = 0.0
    for n in numbers:
        seconds = seconds * 60 + n
    return seconds


def parse_range(value: str) -> tuple[float, float]:
    ends = re.split(r"\s*[-–—~～到]\s*", value.strip())
    if len(ends) > 2 or not all(ends):
        raise BadInput(f"时间看不懂：{value}（写成 1:15 或 0:50-0:58）")
    start = parse_clock(ends[0])
    end = parse_clock(ends[-1])
    if end < start:
        raise BadInput(f"结束比开始早：{value}")
    return start, end


def clock(seconds: float) -> str:
    tenths = int(seconds * 10 + 0.5)
    minutes, rest = divmod(tenths, 600)
    return f"{minutes}:{rest // 10:02d}.{rest % 10}"


def pick(cues, start: float, end: float):
    """返回 (那一段里的字幕, 前一句, 后一句)。"""
    inside = [c for c in cues if c[0] <= end and c[1] >= start]
    before = [c for c in cues if c[1] < start]
    after = [c for c in cues if c[0] > end]
    return inside, before[-1] if before else None, after[0] if after else None


def locate(cue, new_cues, shift: float):
    """在新版里找同一句；有几句一样的，取离预计位置最近的。"""
    key = norm(cue[2])
    same = [c for c in new_cues if norm(c[2]) == key]
    if not same:
        same = [c for c in new_cues if difflib.SequenceMatcher(None, norm(c[2]), key).ratio() >= 0.8]
    return min(same, key=lambda c: abs(c[0] - cue[0] - shift)) if same else None


def describe(cue, new_cues, shift: float) -> tuple[str, float]:
    hit = locate(cue, new_cues, shift)
    if not hit:
        return f"  {clock(cue[0])}  {cue[2]}  → 新版里没有这句，可能已经删了", shift
    moved = hit[0] - cue[0]
    word = "时间没变" if abs(moved) < 0.05 else f"{'晚' if moved > 0 else '早'} {abs(moved):.1f} 秒"
    changed = "" if norm(hit[2]) == norm(cue[2]) else f"，现在写的是「{hit[2]}」"
    return f"  {clock(cue[0])}  {cue[2]}  → 新版 {clock(hit[0])}（{word}{changed}）", moved


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="对方说的那一秒，在新版里是哪一秒")
    parser.add_argument("--old", type=Path, required=True, help="对方看的那一版的字幕")
    parser.add_argument("--at", required=True, help="他说的时间：1:15 或 0:50-0:58")
    parser.add_argument("--new", type=Path, help="最新版的字幕；不给就只看旧版说了什么")
    args = parser.parse_args(argv)
    try:
        start, end = parse_range(args.at)
        old = read_srt(args.old)
        new = read_srt(args.new) if args.new else None
    except BadInput as exc:
        print(exc, file=sys.stderr)
        return 2

    inside, before, after = pick(old, start, end)
    span = clock(start) if start == end else f"{clock(start)}–{clock(end)}"
    if inside:
        print(f"旧版 {span} 说的是：")
        chosen = inside
    else:
        chosen = [c for c in (before, after) if c]
        if not chosen:
            print(f"旧版 {span} 附近没有字幕。")
            return 1
        print(f"旧版 {span} 没人说话，前后两句是：")
    shift = 0.0
    for cue in chosen:
        if new is None:
            print(f"  {clock(cue[0])}  {cue[2]}")
        else:
            line, shift = describe(cue, new, shift)
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
