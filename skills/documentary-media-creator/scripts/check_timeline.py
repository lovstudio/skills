#!/usr/bin/env python3
"""Check a documentary-timeline/v1 file before it goes to a renderer.

The timeline is the editing intent, not a project file of any editor. This
check answers the questions that decided earlier films: does it open on a real
moment, is most of the picture real footage, is the music one continuous bed,
does narration stay off recorded speech, does it end on a person rather than a
data card, and are facts and rights accounted for.

Errors make the timeline invalid (exit code 1). Warnings are prompts to look.
Standard library only.

Usage
  check_timeline.py timeline.json [--forbid-black-cards] [--min-real-share 0.7] [--out report.json]
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCHEMA = "documentary-timeline/v1"

COMMON_ROLES = {"hook", "cold-open", "title", "question", "setup", "turn", "echo", "address", "coda", "end-card"}
ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "portrait": {
        "roles": COMMON_ROLES | {"wound", "abyss", "climb", "peak"},
        "required": ["hook", "turn", "peak", "coda"],
    },
    "chronicle": {
        "roles": COMMON_ROLES | {"round", "montage", "payoff"},
        "required": ["hook", "round", "turn", "payoff", "coda"],
    },
}
VOICE_MODES = {"own-words-led", "narration-led", "no-narration"}
TELLERS = {"blogger", "record"}
VOICE_KINDS = {"narration", "own-words", "commentary", "dialogue"}
RECORDED_KINDS = {"own-words", "commentary", "dialogue"}
REAL_SHOT_KINDS = {"footage", "photo", "document"}
MADE_SHOT_KINDS = {"graphic", "card", "black"}
SOURCE_KIND_TO_SHOT = {
    "own-footage": "footage",
    "third-party-footage": "footage",
    "interview": "footage",
    "archival": "document",
    "generated": "graphic",
}
RIGHTS_CLEARED = {"owned", "licensed", "permitted", "public-domain"}
RIGHTS_REVIEW_ONLY = {"unclear", "risk-accepted"}
CLAIM_STATUS = {"verified", "single-source", "disputed"}
STATUS_ORDER = ["draft", "review", "publishable"]
TOPIC_GATE_KEYS = ["recognition", "why_now", "audience_question", "iconic_moments", "new_fact"]
SHORT_BEAT_EXEMPT = {"title", "end-card", "turn", "echo", "address", "question"}
PORTRAIT_DIRECTION = {"wound": "down", "abyss": "down", "climb": "up", "peak": "up"}

CJK_RE = re.compile(r"[一-鿿]")
DIGIT_RE = re.compile(r"[0-9０-９]")


class Report:
    def __init__(self) -> None:
        self.errors: List[Dict[str, str]] = []
        self.warnings: List[Dict[str, str]] = []
        self.metrics: Dict[str, Any] = {}

    def error(self, code: str, message: str) -> None:
        self.errors.append({"code": code, "message": message})

    def warn(self, code: str, message: str) -> None:
        self.warnings.append({"code": code, "message": message})


def num(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def span(item: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    start, end = num(item.get("start")), num(item.get("end"))
    if start is None or end is None or end <= start:
        return None
    return start, end


def overlap(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def reading_units(text: str) -> int:
    """CJK characters plus digits: a rough count of syllables read aloud."""
    return len(CJK_RE.findall(text)) + len(DIGIT_RE.findall(text))


def fmt(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def collect(timeline: Dict[str, Any], key: str, report: Report) -> List[Dict[str, Any]]:
    """Return the well-formed timed items of a list field, reporting the rest."""
    items = timeline.get(key) or []
    if not isinstance(items, list):
        report.error("structure." + key, f"`{key}` 必须是数组")
        return []
    good: List[Dict[str, Any]] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict) or span(item) is None:
            ident = item.get("id", index) if isinstance(item, dict) else index
            report.error("structure." + key, f"`{key}` 第 {ident} 项缺少有效的 start/end（秒，end 大于 start）")
            continue
        good.append(item)
    return sorted(good, key=lambda x: x["start"])


def shot_kind(shot: Dict[str, Any], sources: Dict[str, Dict[str, Any]]) -> str:
    kind = shot.get("kind")
    if kind:
        return str(kind)
    source = sources.get(str(shot.get("source", "")), {})
    return SOURCE_KIND_TO_SHOT.get(str(source.get("kind", "")), "footage")


def check_structure(tl: Dict[str, Any], report: Report) -> Optional[float]:
    if tl.get("schema") != SCHEMA:
        report.error("structure.schema", f"`schema` 应为 {SCHEMA}")
    archetype = tl.get("archetype")
    if archetype not in ARCHETYPES:
        report.error("structure.archetype", "`archetype` 应为 portrait（人物）或 chronicle（编年回顾）")
    mode = tl.get("voice_mode", "narration-led")
    if mode not in VOICE_MODES:
        report.error("structure.voice-mode", "`voice_mode` 应为 own-words-led、narration-led 或 no-narration")
    if tl.get("teller") is not None and tl.get("teller") not in TELLERS:
        report.error("structure.teller", "`teller` 应为 blogger（博主讲述）或 record（只陈述事实）")
    status = tl.get("status", "draft")
    if status not in STATUS_ORDER:
        report.error("structure.status", "`status` 应为 draft、review 或 publishable")
    duration = num(tl.get("duration_s"))
    if duration is None or duration <= 0:
        report.error("structure.duration", "`duration_s` 必填，单位秒")
        return None
    return duration


def check_beats(tl: Dict[str, Any], beats: List[Dict[str, Any]], duration: float, report: Report) -> None:
    archetype = tl.get("archetype")
    spec = ARCHETYPES.get(archetype)
    if not beats:
        report.error("structure.beats", "没有节拍")
        return
    for beat in beats:
        role = beat.get("role")
        if spec and role not in spec["roles"]:
            report.error("structure.role", f"节拍 {beat.get('id')} 的角色 `{role}` 不属于 {archetype}")
        if beat["end"] > duration + 0.05:
            report.error("structure.beats", f"节拍 {beat.get('id')} 超出片长")
    for prev, cur in zip(beats, beats[1:]):
        if cur["start"] < prev["end"] - 0.05:
            report.error("structure.beats", f"节拍 {prev.get('id')} 与 {cur.get('id')} 重叠")
        elif cur["start"] - prev["end"] > 1.0:
            report.warn("structure.gap", f"节拍 {prev.get('id')} 与 {cur.get('id')} 之间空了 {cur['start'] - prev['end']:.1f} 秒")
    if not spec:
        return

    roles = [("hook" if b.get("role") == "cold-open" else b.get("role")) for b in beats]
    for required in spec["required"]:
        if required not in roles:
            report.error("structure.required-role", f"{archetype} 必须有 `{required}` 一拍")
    if archetype == "chronicle" and roles.count("round") < 3:
        report.error("structure.rounds", f"编年回顾至少三个回合（`round`），现在是 {roles.count('round')} 个")
    if archetype == "portrait" and not ({"wound", "abyss"} & set(roles)):
        report.warn("structure.no-wound", "没有 `wound` 或 `abyss`：没有阻力，观众没有理由等转折")

    def first(role: str) -> Optional[int]:
        return roles.index(role) if role in roles else None

    def last(role: str) -> Optional[int]:
        return len(roles) - 1 - roles[::-1].index(role) if role in roles else None

    story = [r for r in roles if r not in ("title", "end-card")]
    if story and story[-1] != "coda":
        report.error("ending.coda-last", f"最后一个故事拍应是 `coda`，现在是 `{story[-1]}`")
    if archetype == "portrait":
        if first("wound") is not None and first("turn") is not None and first("wound") > first("turn"):
            report.error("structure.order", "`wound` 要在 `turn` 之前")
        for role in ("wound", "turn", "climb"):
            if first(role) is not None and first("peak") is not None and first(role) > first("peak"):
                report.error("structure.order", f"`{role}` 要在 `peak` 之前")
    if archetype == "chronicle":
        turn_at = first("turn")
        if turn_at is not None and roles[:turn_at].count("round") < 2:
            report.error("structure.order", "`turn` 之前至少要有两个回合，观众才看得出规律被打破")
        if turn_at is not None and first("payoff") is not None and first("payoff") < turn_at:
            report.error("structure.order", "`payoff` 要在 `turn` 之后")
        if tl.get("order", "chronological") == "chronological":
            dated = [(str(b.get("date")), b.get("id")) for b in beats if b.get("role") == "round" and b.get("date")]
            for (d1, i1), (d2, i2) in zip(dated, dated[1:]):
                if d2 < d1:
                    report.error("structure.order", f"回合 {i2}（{d2}）排在 {i1}（{d1}）之后；按主题排序时写 `order: thematic`")

    story_beats = [b for b in beats if b.get("role") not in ("title", "end-card")]
    per_minute = len(story_beats) / (duration / 60.0)
    report.metrics["beats.story"] = len(story_beats)
    report.metrics["beats.per_minute"] = round(per_minute, 2)
    if per_minute > 3.5:
        report.warn("fragment.beats", f"每分钟 {per_minute:.1f} 个故事拍，偏碎。把同一场戏并成一拍，一拍讲完一件事")
    for beat in story_beats:
        length = beat["end"] - beat["start"]
        if length < 6.0 and beat.get("role") not in SHORT_BEAT_EXEMPT:
            report.warn("fragment.short-beat", f"节拍 {beat.get('id')}（{beat.get('role')}）只有 {length:.1f} 秒，还没讲完就切走了")
    intensities = [num(b.get("intensity")) for b in story_beats]
    if all(v is not None for v in intensities) and len(intensities) >= 4:
        peak_at = max(range(len(intensities)), key=lambda i: intensities[i])
        before = intensities[:peak_at]
        # Largest fall from an earlier high to a later beat, all before the peak.
        dip, running = 0.0, before[0] if before else 0.0
        for value in before[1:]:
            dip = max(dip, running - value)
            running = max(running, value)
        report.metrics["arc.peak_position"] = round((story_beats[peak_at]["start"] + story_beats[peak_at]["end"]) / 2 / duration, 3)
        report.metrics["arc.pre_peak_dip"] = dip
        if peak_at < len(intensities) // 2:
            report.warn("arc.early-peak", "强度最高的一拍落在前半，后半会一路往下走")
        if before and dip < 2:
            report.warn("arc.no-dip", "峰之前没有一拍比前面低 2 级以上：没有谷，峰起不来")


def check_hook(tl: Dict[str, Any], beats: List[Dict[str, Any]], shots: List[Dict[str, Any]],
               voice: List[Dict[str, Any]], titles: List[Dict[str, Any]],
               sources: Dict[str, Dict[str, Any]], report: Report) -> None:
    if not beats:
        return
    position = tl.get("title_position", "after-hook")
    first_beat = beats[0]
    hook = next((b for b in beats if b.get("role") in ("hook", "cold-open")), None)
    if first_beat.get("role") == "title":
        length = first_beat["end"] - first_beat["start"]
        message = f"片名卡排在钩子之前，开头 {length:.1f} 秒观众只看到片名"
        if position == "opening":
            report.warn("hook.title-first", message + "（已声明 title_position: opening）")
        else:
            report.error("hook.title-first", message + "。把片名放到钩子之后或片尾；作者要片名开场时写 `title_position: opening`")
    elif first_beat.get("role") not in ("hook", "cold-open"):
        report.error("hook.first", f"第一拍应是 `hook`，现在是 `{first_beat.get('role')}`")
    for beat in beats:
        if beat.get("role") == "title" and beat["end"] - beat["start"] > 6.0:
            report.warn("title.length", f"片名卡 {beat['end'] - beat['start']:.1f} 秒，超过 6 秒")
    if hook is None:
        return
    start = hook["start"]
    report.metrics["hook.start_s"] = round(start, 2)
    report.metrics["hook.length_s"] = round(hook["end"] - hook["start"], 2)
    if hook["end"] - hook["start"] > 20.0:
        report.warn("hook.length", f"钩子 {hook['end'] - hook['start']:.1f} 秒，超过 20 秒就不再是钩子，是第一场戏")
    window = (start, start + 3.0)
    opening = [s for s in shots if overlap(span(s), window) > 0]
    if shots and not opening:
        report.error("hook.picture", "钩子的前 3 秒没有镜头")
    elif opening:
        kind = shot_kind(opening[0], sources)
        if kind not in REAL_SHOT_KINDS:
            report.error("hook.picture", f"钩子的第一个镜头是 `{kind}`，要用真实影像开场")
    spoken = [v for v in voice if window[0] - 0.01 <= v["start"] <= window[1]]
    written = [t for t in titles if window[0] - 0.01 <= t["start"] <= window[1] and t.get("kind") != "title"]
    if not spoken and not written:
        report.warn("hook.line", "钩子的前 3 秒既没有人声也没有字：观众不知道在看什么")
    first_voice = min((v["start"] for v in voice), default=None)
    if first_voice is not None:
        report.metrics["hook.first_voice_s"] = round(first_voice, 2)
    recorded_in_hook = [v for v in voice if v.get("kind") in RECORDED_KINDS and overlap(span(v), span(hook)) > 0.5]
    if not recorded_in_hook:
        report.warn("hook.own-words", "钩子里没有当事人的原声。手里有名场面时，把最强的一句放在这里")


def check_picture(tl: Dict[str, Any], beats: List[Dict[str, Any]], shots: List[Dict[str, Any]],
                  titles: List[Dict[str, Any]], sources: Dict[str, Dict[str, Any]],
                  duration: float, args: argparse.Namespace, report: Report) -> None:
    if not shots:
        report.warn("footage.no-shots", "没有 `shots`，算不出真实影像占比和镜头长度")
    for shot in shots:
        source = shot.get("source")
        kind = shot.get("kind")
        if kind and kind not in REAL_SHOT_KINDS | MADE_SHOT_KINDS:
            report.error("footage.kind", f"镜头 {shot.get('id')} 的 `kind` 不认识：{kind}")
        if source and source not in sources:
            report.error("footage.unknown-source", f"镜头 {shot.get('id')} 引用的素材 {source} 不在 `sources` 里")
        if not source and shot_kind(shot, sources) in REAL_SHOT_KINDS:
            report.error("footage.unknown-source", f"镜头 {shot.get('id')} 是真实影像却没有 `source`")
    packaging = [span(b) for b in beats if b.get("role") in ("title", "end-card")]
    real = made = black = 0.0
    lengths: List[float] = []
    for shot in shots:
        s = span(shot)
        body = (s[1] - s[0]) - sum(overlap(s, p) for p in packaging)
        if body <= 0:
            continue
        lengths.append(s[1] - s[0])
        kind = shot_kind(shot, sources)
        if kind in REAL_SHOT_KINDS:
            real += body
        else:
            made += body
            if kind == "black":
                black += body
    total = real + made
    if total > 0:
        share = real / total
        report.metrics["footage.real_share"] = round(share, 3)
        report.metrics["footage.made_s"] = round(made, 1)
        if share < 0.5:
            report.error("footage.share", f"真实影像只占 {share:.0%}，不到一半：这是动画片，不是纪录片")
        elif share < args.min_real_share:
            report.warn("footage.share", f"真实影像占 {share:.0%}，低于 {args.min_real_share:.0%}。图表和字卡只留给那一个核心数字和没有影像的文字出处")
    if lengths:
        report.metrics["shots.count"] = len(lengths)
        report.metrics["shots.median_s"] = round(statistics.median(lengths), 2)
        report.metrics["shots.longest_s"] = round(max(lengths), 2)
        quarter = duration / 4.0
        first_q = [span(s)[1] - span(s)[0] for s in shots if s["start"] < quarter]
        last_q = [span(s)[1] - span(s)[0] for s in shots if s["start"] >= duration - quarter]
        if first_q and last_q:
            report.metrics["shots.q4_over_q1"] = round(statistics.mean(last_q) / statistics.mean(first_q), 2)
    if black > 0:
        report.metrics["footage.black_s"] = round(black, 1)
    black_cards = [t for t in titles if t.get("over") == "black" and t.get("kind") not in ("end-card", "turn-card")]
    turn_cards = [t for t in titles if t.get("kind") == "turn-card"]
    if black_cards:
        message = f"{len(black_cards)} 张黑底字卡（{', '.join(str(t.get('id')) for t in black_cards[:6])}）。日期和说明压在画面上，黑卡只留给转折"
        if args.forbid_black_cards:
            report.error("fragment.black-cards", message)
        else:
            report.warn("fragment.black-cards", message)
    if len(turn_cards) > 1:
        report.warn("fragment.turn-cards", f"转折卡有 {len(turn_cards)} 张，转折只发生一次")
    for title in titles:
        text = str(title.get("text", ""))
        if title.get("kind") in ("caption", "lower-third") and len(CJK_RE.findall(text)) > 24:
            report.warn("text.caption-long", f"画面字 {title.get('id')} 有 {len(CJK_RE.findall(text))} 个字，手机上一眼读不完")


def check_music(beats: List[Dict[str, Any]], music: List[Dict[str, Any]],
                sources: Dict[str, Dict[str, Any]], report: Report) -> None:
    report.metrics["music.segments"] = len(music)
    seen: Dict[str, str] = {}
    for seg in music:
        source = str(seg.get("source", ""))
        if source not in sources:
            report.error("music.unknown-source", f"音乐 {seg.get('id')} 引用的素材 {source} 不在 `sources` 里")
        if source in seen:
            report.error("music.remount", f"同一首歌挂了两次（{seen[source]} 与 {seg.get('id')}）。每首歌一条连续的音乐床")
        seen[source] = str(seg.get("id"))
        if seg.get("polarity") not in (None, "up", "down", "flat"):
            report.error("music.polarity", f"音乐 {seg.get('id')} 的 `polarity` 应为 up、down 或 flat")
    if len(music) > 2:
        report.error("music.count", f"全片 {len(music)} 段音乐。最多两首，只在转折处换一次")
    turn_edges = [b["start"] for b in beats if b.get("role") == "turn"] + [b["end"] for b in beats if b.get("role") == "turn"]
    for prev, cur in zip(music, music[1:]):
        gap = cur["start"] - prev["end"]
        if gap < -4.0:
            report.error("music.overlap", f"音乐 {prev.get('id')} 与 {cur.get('id')} 重叠 {-gap:.1f} 秒")
        at_turn = any(prev["end"] - 3.0 <= edge <= cur["start"] + 3.0 for edge in turn_edges)
        if not at_turn:
            report.warn("music.change-off-turn", f"换歌点（{fmt(prev['end'])}）不在转折处")
        if gap > 2.0 and not at_turn:
            report.warn("music.gap", f"两段音乐之间空了 {gap:.1f} 秒，听起来会一段一段的")
    for beat in beats:
        direction = beat.get("direction")
        if direction not in ("up", "down"):
            continue
        b = span(beat)
        for seg in music:
            polarity = seg.get("polarity")
            if polarity in ("up", "down") and polarity != direction and overlap(b, span(seg)) >= 0.5 * (b[1] - b[0]):
                report.warn("polarity.mismatch", f"节拍 {beat.get('id')} 往{'上' if direction == 'up' else '下'}走，压在它上面的音乐 {seg.get('id')} 是{'上扬' if polarity == 'up' else '下沉'}的")


def check_voice(tl: Dict[str, Any], beats: List[Dict[str, Any]], voice: List[Dict[str, Any]],
                sources: Dict[str, Dict[str, Any]], claims: Dict[str, Dict[str, Any]],
                duration: float, report: Report) -> None:
    mode = tl.get("voice_mode", "narration-led")
    narration = [v for v in voice if v.get("kind") == "narration"]
    recorded = [v for v in voice if v.get("kind") in RECORDED_KINDS]
    for item in voice:
        kind = item.get("kind")
        if kind not in VOICE_KINDS:
            report.error("voice.kind", f"人声 {item.get('id')} 的 `kind` 不认识：{kind}")
            continue
        if kind in RECORDED_KINDS:
            source = item.get("source")
            if not source or source not in sources:
                report.error("voice.source", f"录音人声 {item.get('id')} 没有出处，或出处不在 `sources` 里")
            text = str(item.get("text", ""))
            foreign = item.get("lang", "zh" if CJK_RE.search(text) else "other") != "zh"
            if foreign and not item.get("subtitle"):
                report.warn("voice.subtitle", f"人声 {item.get('id')} 不是中文，没有中文字幕")
            if item.get("spliced"):
                report.warn("voice.spliced", f"人声 {item.get('id')} 是拼接的。一段原声只取一句完整的话，不同场合的句子不接在一起")
        for claim_id in item.get("claims") or []:
            claim = claims.get(str(claim_id))
            if claim is None:
                report.error("claims.unknown", f"人声 {item.get('id')} 引用的事实 {claim_id} 不在 `claims` 里")
            elif claim.get("status") == "disputed":
                report.error("claims.disputed", f"人声 {item.get('id')} 用了有争议的事实 {claim_id}。有争议的说法不进旁白")
            elif claim.get("status") == "single-source":
                report.warn("claims.single-source", f"人声 {item.get('id')} 的事实 {claim_id} 只有一个来源，措辞要软（“据……”“约”）")
        if kind == "narration":
            text = str(item.get("tts") or item.get("text", ""))
            if DIGIT_RE.search(str(item.get("text", ""))) and not item.get("claims"):
                report.warn("claims.missing", f"旁白 {item.get('id')} 里有数字，却没有引用事实账本")
            length = item["end"] - item["start"]
            if length >= 1.5:
                pace = reading_units(text) / length
                if pace < 3.0 or pace > 6.5:
                    report.warn("voice.pace", f"旁白 {item.get('id')} 每秒 {pace:.1f} 字，{'太赶' if pace > 6.5 else '太慢或留白太多'}")

    for i, a in enumerate(voice):
        for b in voice[i + 1:]:
            if b["start"] >= a["end"]:
                break
            lap = overlap(span(a), span(b))
            if lap <= 0.15:
                continue
            if "narration" in (a.get("kind"), b.get("kind")):
                report.error("voice.overlap", f"旁白压在别的人声上：{a.get('id')} 与 {b.get('id')} 重叠 {lap:.2f} 秒")
            else:
                report.warn("voice.overlap", f"两段录音人声重叠 {lap:.2f} 秒：{a.get('id')} 与 {b.get('id')}")

    narration_s = sum(v["end"] - v["start"] for v in narration)
    recorded_s = sum(v["end"] - v["start"] for v in recorded)
    report.metrics["voice.narration_s"] = round(narration_s, 1)
    report.metrics["voice.recorded_s"] = round(recorded_s, 1)
    report.metrics["voice.coverage"] = round((narration_s + recorded_s) / duration, 3)
    if narration_s + recorded_s > 0:
        share = narration_s / (narration_s + recorded_s)
        report.metrics["voice.narration_share"] = round(share, 3)
        if mode == "own-words-led" and share > 0.5:
            report.warn("voice.narration-share", f"声音来源写的是原声为主，旁白却占人声的 {share:.0%}")
    if mode == "no-narration" and narration:
        report.error("voice.narration-share", f"声音来源写的是零旁白，时间线里有 {len(narration)} 句旁白")
    if not recorded:
        report.warn("voice.no-recorded", "全片没有当事人的原声。转折、峰和结尾至少各要一句")
    iconic = [v for v in recorded if v.get("iconic")]
    report.metrics["iconic.count"] = len(iconic)
    if len(iconic) < 3:
        report.warn("iconic.count", f"标了 `iconic` 的名场面只有 {len(iconic)} 个。少于三个，这个题材撑不起一条片子，或者还没找够素材")
    if tl.get("archetype") == "portrait":
        for beat in beats:
            if beat.get("role") != "peak":
                continue
            covered = sum(overlap(span(v), span(beat)) for v in narration)
            if covered > 0.5 * (beat["end"] - beat["start"]):
                report.warn("voice.over-peak", f"峰（{beat.get('id')}）有一半以上压着旁白。决定性的时刻让原声、画面和音乐走")


def check_ending(beats: List[Dict[str, Any]], shots: List[Dict[str, Any]], voice: List[Dict[str, Any]],
                 sources: Dict[str, Dict[str, Any]], report: Report) -> None:
    coda = next((b for b in reversed(beats) if b.get("role") == "coda"), None)
    if coda is None:
        return
    window = span(coda)
    real = [s for s in shots if shot_kind(s, sources) in REAL_SHOT_KINDS and overlap(span(s), window) >= 2.0]
    recorded = [v for v in voice if v.get("kind") in RECORDED_KINDS and overlap(span(v), window) > 0.5]
    narration = [v for v in voice if v.get("kind") == "narration" and overlap(span(v), window) > 0.5]
    if shots and not real and not recorded:
        report.error("ending.card-only", "结尾只有字卡或图表。最后要落在一个人说的话或一个真实的画面上")
    elif not recorded:
        report.warn("ending.own-words", "结尾没有当事人的原声。有的话，最后一句留给他自己")
    if len(narration) > 2:
        report.warn("ending.narration", f"结尾有 {len(narration)} 句旁白，收尾最多一两句")


def check_ledger(tl: Dict[str, Any], shots: List[Dict[str, Any]], voice: List[Dict[str, Any]],
                 music: List[Dict[str, Any]], sources: Dict[str, Dict[str, Any]],
                 claims: Dict[str, Dict[str, Any]], report: Report) -> str:
    for claim_id, claim in claims.items():
        if claim.get("status") not in CLAIM_STATUS:
            report.error("claims.status", f"事实 {claim_id} 的 `status` 应为 verified、single-source 或 disputed")
    for source_id, source in sources.items():
        if source.get("rights") not in RIGHTS_CLEARED | RIGHTS_REVIEW_ONLY:
            report.error("rights.value", f"素材 {source_id} 的 `rights` 不认识：{source.get('rights')}")
    used = {str(x.get("source")) for x in shots + voice + music if x.get("source")}
    uncleared = sorted(s for s in used if sources.get(s, {}).get("rights") in RIGHTS_REVIEW_ONLY)
    declared = tl.get("status", "draft")
    if declared not in STATUS_ORDER:
        declared = "draft"
    status = declared
    if uncleared:
        if declared == "publishable":
            report.error("rights.status", f"状态写的是可发布，但这些素材没有清权：{', '.join(uncleared)}")
            status = "review"
        report.warn("rights.review-only", f"{len(uncleared)} 个素材没有清权（{', '.join(uncleared[:8])}）：最高到审片版，发布要作者本人明确授权")
    unverified = sorted(str(v.get("id")) for v in voice if v.get("kind") in RECORDED_KINDS
                        and sources.get(str(v.get("source")), {}).get("verified") is False)
    if unverified:
        report.warn("voice.unverified", f"这些原声还没有对着录音逐句核过：{', '.join(unverified[:8])}")

    sensitive = tl.get("sensitive") or {}
    if sensitive.get("suicide_or_self_harm"):
        if not sensitive.get("safe_messaging_reviewed") or not sensitive.get("help_card"):
            report.error("sensitive.self-harm", "涉及自杀或自伤：要有安全审查（safe_messaging_reviewed）和核实过的求助信息（help_card）")
    if sensitive.get("recent_death") and not sensitive.get("official_wording_only"):
        report.error("sensitive.recent-death", "主人公刚去世：只用官方声明的表述，不猜死因、不用家属画面（official_wording_only）")
    if sensitive.get("minors") and not sensitive.get("minors_consent_or_masked"):
        report.warn("sensitive.minors", "画面里有可识别的未成年人：取得同意，或裁切、打码")
    if sensitive.get("ongoing_legal") and not sensitive.get("allegations_attributed"):
        report.warn("sensitive.legal", "涉及未结的诉讼或指控：每条指控都要写明是谁说的、处于什么阶段")
    return status


def check_gate(tl: Dict[str, Any], duration: float, args: argparse.Namespace, report: Report) -> None:
    gate = tl.get("topic_gate")
    if not isinstance(gate, dict):
        report.warn("gate.topic", "没有 `topic_gate`：选题的五个问题还没回答")
    else:
        passed = []
        for key in TOPIC_GATE_KEYS:
            value = gate.get(key)
            ok = (isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 3) if key == "iconic_moments" else bool(value)
            if ok:
                passed.append(key)
        report.metrics["gate.passed"] = len(passed)
        missing = [k for k in TOPIC_GATE_KEYS if k not in passed]
        if len(passed) < 4:
            report.warn("gate.topic", f"选题五问只过了 {len(passed)} 项，缺：{', '.join(missing)}。不到四项先别开工")
    if not tl.get("premise"):
        report.warn("gate.premise", "没有 `premise`：一句话说不出这条片子回答观众的哪个问题")
    report.metrics["duration_s"] = round(duration, 2)
    if duration < args.min_duration or duration > args.max_duration:
        report.warn("duration.range", f"片长 {fmt(duration)}，在 {fmt(args.min_duration)}–{fmt(args.max_duration)} 之外")


def check(tl: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    report = Report()
    duration = check_structure(tl, report)
    sources = {str(s.get("id")): s for s in (tl.get("sources") or []) if isinstance(s, dict)}
    claims = {str(c.get("id")): c for c in (tl.get("claims") or []) if isinstance(c, dict)}
    status = tl.get("status", "draft")
    if duration is not None:
        beats = collect(tl, "beats", report)
        voice = collect(tl, "voice", report)
        music = collect(tl, "music", report)
        shots = collect(tl, "shots", report)
        titles = collect(tl, "titles", report)
        check_beats(tl, beats, duration, report)
        check_hook(tl, beats, shots, voice, titles, sources, report)
        check_picture(tl, beats, shots, titles, sources, duration, args, report)
        check_music(beats, music, sources, report)
        check_voice(tl, beats, voice, sources, claims, duration, report)
        check_ending(beats, shots, voice, sources, report)
        status = check_ledger(tl, shots, voice, music, sources, claims, report)
        check_gate(tl, duration, args, report)
    return {
        "schema": "documentary-timeline-check/v1",
        "valid": not report.errors,
        "status": status,
        "archetype": tl.get("archetype"),
        "voice_mode": tl.get("voice_mode", "narration-led"),
        "errors": report.errors,
        "warnings": report.warnings,
        "metrics": report.metrics,
        "note": "体检通过只说明时间线没有违反规则，不等于片子好看；没人从头到尾看过、听过，就写“未经人审”。",
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check a documentary-timeline/v1 file.")
    parser.add_argument("timeline", help="Path to timeline.json")
    parser.add_argument("--forbid-black-cards", action="store_true", help="Treat black title cards (other than the turn card and end card) as errors")
    parser.add_argument("--min-real-share", type=float, default=0.7, help="Warn when real footage is below this share of the body (default: 0.7)")
    parser.add_argument("--min-duration", type=float, default=90.0, help="Warn below this length in seconds (default: 90)")
    parser.add_argument("--max-duration", type=float, default=330.0, help="Warn above this length in seconds (default: 330)")
    parser.add_argument("--out", default="", help="Write the JSON report here instead of stdout")
    args = parser.parse_args(argv)

    path = Path(args.timeline)
    if not path.is_file():
        print(f"error: timeline not found: {path}", file=sys.stderr)
        return 2
    try:
        timeline = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"error: cannot read timeline: {exc}", file=sys.stderr)
        return 2
    if not isinstance(timeline, dict):
        print("error: timeline must be a JSON object", file=sys.stderr)
        return 2

    result = check(timeline, args)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(f"valid={str(result['valid']).lower()} status={result['status']} errors={len(result['errors'])} warnings={len(result['warnings'])} out={args.out}")
    else:
        print(payload)
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
