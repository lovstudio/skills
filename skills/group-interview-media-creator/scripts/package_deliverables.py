#!/usr/bin/env python3
"""Archive one round's deliverables by type under paths.deliverables, with uniform names and SHA-256, and every review film within the phone limit.

  "$PY" scripts/package_deliverables.py [VERSION] [--phone-mb 28] [--project project.json]

VERSION defaults to project.json's. Names are <brand.file_prefix>-<topic>-<VERSION>.<ext>. A prefix holding {topic} places the topic there instead:
"栏目-{topic}-2026-01-15" gives 栏目-主片字幕-2026-01-15-v0.1.srt. Guests appear under clips.<key>.label. The manifest is
<paths.deliverables>/data/<prefix>-文件清单-<VERSION>.json, and anything expected but absent is listed in it as missing, not dropped.

The review film of each timeline has to fit delivery.phone_mb (default 28, in MB of 10^6 bytes), because a host that rejects the file leaves the
author unable to watch on a phone. A review render within the limit is used as it is; a larger one gets a two-pass encode to the limit, written under a
temporary name and checked for size and length. It is kept and reused until the review render changes, if it can still be read and is as long as the review.
A -nomusic review is never packaged.

A subtitle file's role says 已批准 only when <paths.project>/approvals.json has subtitles.<NAME> with "status": "approved" and the SHA-256 of that very
file; otherwise it says 待确认, with a note when the approval names other bytes. A malformed approvals.json stops the round.

It stops, before writing anything, on any of these:
- brand.series or brand.file_prefix still starting with the template's 示例.
- A timeline whose version differs from VERSION: files are named after the version, so it would package another round's files.
- A final without a passing check: a -spliced or -unverified file newer than final-<VERSION>-<NAME>-1080p.mp4, which is the only name delivered, or a
  probe-<stem>.json in paths.qc whose SHA-256 is not the film's. render_film.py --mode rescan NAME writes that report, and splice_patch.py replaces the film for you.
- A QR code in the final that decodes, unless its value is listed in delivery.accept_qr.
- A banned term from privacy.banned_terms in a subtitle file or in what would be delivered of an EDL.

The EDLs go out without the fields written for people (rationale, note, why, reason, verification, trigger), which is where a cut's reasons name people. A
name tag's note stays, because the film shows it.

Other files are cloned where the volume supports it, since a full copy of each round is part of what runs a disk out.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

from privacy import term_hits, term_matchers
from project_config import add_project_arg, load_project, replacing

PHONE_MB = 28.0
PHONE_AUDIO_KBPS = 96
MIN_VIDEO_KBPS = 200  # below this a 540p film stops being readable, so the limit itself has to change
CONTAINER_MARGIN = 0.96
LENGTH_TOLERANCE_S = 0.1  # the phone copy re-encodes the AAC, which moves the end of the track by a frame or two
KINDS = ("videos", "subtitles", "images", "data")
UNSAFE_IN_NAME = re.compile(r"[\s/\\:_]+")
HUMAN_FIELDS = frozenset(("rationale", "note", "why", "reason", "verification", "trigger"))
PLACEHOLDER_PREFIX = "示例"  # how assets/templates/project.example.json fills these; render_film.py holds the same word


# ---------- names ----------
def clean_part(text: str) -> str:
    """No spaces or underscores in delivered names, and nothing that would start a subdirectory."""
    return UNSAFE_IN_NAME.sub("", text)


def deliverable_name(prefix: str, topic: str, version: str, ext: str) -> str:
    stem = prefix.replace("{topic}", topic) if "{topic}" in prefix else f"{prefix}-{topic}"
    return f"{stem}-{version}.{ext}"


def file_prefix(project) -> str:
    prefix = project.get("brand.file_prefix")
    if not prefix:
        raise SystemExit("project.json: brand.file_prefix is required: it starts every delivered file name")
    return prefix


def guest_topic(project, key: str) -> str:
    return f"单人{clean_part(project.clip_label(key))}"


# ---------- phone limit ----------
def phone_limit_bytes(project, explicit: float | None = None) -> int:
    return int((explicit if explicit is not None else float(project.get("delivery.phone_mb", PHONE_MB))) * 1e6)


def first_within(candidates: list, limit: int):
    """The first existing file at or under the limit, in the order given."""
    for path in candidates:
        if path.is_file() and path.stat().st_size <= limit:
            return path
    return None


def two_pass_kbps(duration: float, limit: int) -> int:
    kbps = int(limit * 8 / 1000 * CONTAINER_MARGIN / duration - PHONE_AUDIO_KBPS)
    if kbps < MIN_VIDEO_KBPS:
        raise SystemExit(f"{limit / 1e6:g} MB leaves {kbps} kbps for {duration:.0f} s of video: raise delivery.phone_mb or shorten the film")
    return kbps


def duration_of(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffprobe failed on {path}: {r.stderr[-400:]}")
    return float(r.stdout)


def run(cmd) -> None:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"FAILED {' '.join(str(c) for c in cmd)[:220]}\n{r.stderr[-1500:]}")


def same_length(a: Path, b: Path) -> bool:
    """False too when either cannot be read, which is what a killed encode leaves behind."""
    try:
        return abs(duration_of(a) - duration_of(b)) <= LENGTH_TOLERANCE_S
    except (SystemExit, ValueError):
        return False


def shrink(src: Path, dst: Path, limit: int) -> int:
    """AAC is re-encoded once more at 96k. That is fine here: the source is already a review AAC, loudness barely moves, and finals never come through this path."""
    kbps = two_pass_kbps(duration_of(src), limit)
    with tempfile.TemporaryDirectory() as td:
        log = str(Path(td) / "x264")
        base = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", src, "-c:v", "libx264", "-preset", "slow", "-b:v", f"{kbps}k",
                "-maxrate", f"{int(kbps * 1.6)}k", "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p",
                "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-passlogfile", log]
        run(base + ["-pass", "1", "-an", "-f", "mp4", os.devnull])
        run(base + ["-pass", "2", "-c:a", "aac", "-b:a", f"{PHONE_AUDIO_KBPS}k", "-movflags", "+faststart", dst])
    return kbps


def review_path(project, name: str, version: str) -> Path:
    """Where render_film.py --mode review leaves this timeline's film."""
    label = f"{round(project.width * project.get('delivery.review_scale', 0.5))}p"
    kind = "draft" if name == "main" else "clip"
    return project.path("renders") / f"{kind}-{version}-{name}-{label}.mp4"


class Package:
    def __init__(self, project, version: str, limit: int):
        self.project, self.version, self.limit = project, version, limit
        self.prefix = file_prefix(project)
        self.root = project.path("deliverables")
        self.items = []
        for kind in KINDS:
            (self.root / kind).mkdir(parents=True, exist_ok=True)

    def rel(self, path: Path) -> str:
        return os.path.relpath(path, self.project.root)

    def target(self, kind: str, topic: str, ext: str) -> Path:
        return self.root / kind / deliverable_name(self.prefix, topic, self.version, ext)

    def record(self, role: str, dst: Path, src: Path, note: str | None = None) -> None:
        self.items.append({"role": role, "file": self.rel(dst), "source": self.rel(src), "bytes": dst.stat().st_size, "sha256": sha256(dst),
                           **({"note": note} if note else {})})

    def put(self, src: Path, kind: str, topic: str, ext: str, role: str, note: str | None = None) -> None:
        if not src.is_file():
            self.items.append({"role": role, "missing": self.rel(src)})
            return
        dst = self.target(kind, topic, ext)
        clone(src, dst)
        self.record(role, dst, src, note)

    def put_edl(self, src: Path, topic: str, role: str) -> None:
        if not src.is_file():
            self.items.append({"role": role, "missing": self.rel(src)})
            return
        dst = self.target("data", topic, "json")
        with replacing(dst) as tmp:
            tmp.write_text(delivered_edl(src), encoding="utf-8")
        self.record(role, dst, src, "已去掉只给人看的说明字段")

    def put_review(self, name: str, topic: str, role: str) -> None:
        review = review_path(self.project, name, self.version)
        dst = self.target("videos", topic, "mp4")
        limit_mb = f"{self.limit / 1e6:g}"
        if not review.is_file():
            self.items.append({"role": role, "missing": self.rel(review)})
            return
        if first_within([review], self.limit):
            clone(review, dst)
            self.record(role, dst, review)
            return
        note = f"两遍 x264 + AAC {PHONE_AUDIO_KBPS}k，压到 {limit_mb} MB 内，仅供手机审片"
        if first_within([dst], self.limit) and dst.stat().st_mtime >= review.stat().st_mtime and same_length(dst, review):  # an older one shows an older cut
            self.record(role, dst, review, note)
            return
        with replacing(dst) as tmp:
            kbps = shrink(review, tmp, self.limit)
            if tmp.stat().st_size > self.limit:
                raise SystemExit(f"{dst.name}: two-pass encode came out at {tmp.stat().st_size / 1e6:.1f} MB, still over {limit_mb} MB")
            if not same_length(tmp, review):
                raise SystemExit(f"{dst.name}: the two-pass encode is not as long as {review.name}")
        self.record(role, dst, review, f"两遍 x264 {kbps} kbps + AAC {PHONE_AUDIO_KBPS}k，压到 {limit_mb} MB 内，仅供手机审片")

    def write_manifest(self) -> Path:
        path = self.target("data", "文件清单", "json")
        with replacing(path) as tmp:
            tmp.write_text(json.dumps({"version": self.version, "files": self.items}, ensure_ascii=False, indent=1), encoding="utf-8")
        return path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def clone(src: Path, dst: Path) -> None:
    """APFS clone when the volume supports it, plain copy otherwise."""
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    try:
        if subprocess.run(["cp", "-c", str(src), str(tmp)], capture_output=True).returncode:
            shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def main_edl(project, version: str) -> Path:
    plain = project.path("project") / "edl-main.json"
    versioned = project.path("project") / f"edl-{version}-main.json"
    return plain if plain.is_file() or not versioned.is_file() else versioned


def has_main(project, version: str) -> bool:
    review = review_path(project, "main", version)
    return main_edl(project, version).is_file() or review.is_file() or (project.timelines / "main.json").is_file()


def film_names(project, version: str) -> list:
    return (["main"] if has_main(project, version) else []) + project.clip_keys()


def edl_path(project, name: str, version: str) -> Path:
    return main_edl(project, version) if name == "main" else project.path("clips") / f"{name}.edl.json"


def subtitle_path(project, name: str, version: str) -> Path:
    return project.path("project") / f"subs-{project.tag(name, version)}.srt"


def load_approvals(project) -> dict:
    """<paths.project>/approvals.json, where an author's approval is written with the SHA-256 of what was approved. A project without one has approved nothing yet."""
    path = project.path("project") / "approvals.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit(f"STOP: nothing was packaged. {path} is not valid JSON: {e}")
    subtitles = data.get("subtitles", {}) if isinstance(data, dict) else None
    if not isinstance(subtitles, dict) or not all(isinstance(v, dict) for v in subtitles.values()):
        raise SystemExit(f'STOP: nothing was packaged. {path} must be an object whose "subtitles" maps each timeline to {{"status": "approved", "sha256": ...}}')
    return data


def subtitle_state(approvals: dict, name: str, srt: Path) -> tuple:
    """(已批准 or 待确认, a note or None). Approved means these bytes: a subtitle file changed after the author said yes is waiting again."""
    entry = approvals.get("subtitles", {}).get(name, {})
    if entry.get("status") != "approved" or not srt.is_file():
        return "待确认", None
    if entry.get("sha256") != sha256(srt):
        return "待确认", f"approvals.json 批准的是另一版字幕（SHA-256 {str(entry.get('sha256'))[:12]}），这一版还没批准"
    return "已批准", None


def final_path(project, name: str, version: str) -> Path:
    return project.path("renders") / f"final-{version}-{name}-{project.width}p.mp4"


def without_human_fields(value, parent: str | None = None):
    if isinstance(value, dict):
        return {k: without_human_fields(v, k) for k, v in value.items() if k not in HUMAN_FIELDS or (k == "note" and parent == "tag")}
    if isinstance(value, list):
        return [without_human_fields(v, parent) for v in value]
    return value


def delivered_edl(src: Path) -> str:
    return json.dumps(without_human_fields(json.loads(src.read_text(encoding="utf-8"))), ensure_ascii=False, indent=1)


# ---------- gates: everything that stops a round, before anything is written ----------
def placeholder_fields(project) -> list:
    return [key for key in ("brand.series", "brand.file_prefix") if str(project.get(key) or "").startswith(PLACEHOLDER_PREFIX)]


def timeline_problems(project, version: str) -> list:
    problems = []
    for name in ["main"] + project.clip_keys():
        file = project.timelines / f"{name}.json"
        if file.is_file():
            found = json.loads(file.read_text(encoding="utf-8")).get("version")
            if found != version:
                problems.append(f"the timeline {name} is {found} and this round is {version}: files are named after the version, so this would package another round's. "
                                "Build that film again, or name the version that matches")
    return problems


def final_problems(project, name: str, version: str) -> list:
    final = final_path(project, name, version)
    built = final.stat().st_mtime if final.is_file() else 0.0
    fixes = {"-spliced*.mp4": "Splice without OUT so that the film takes the name, or move this file away",
             "-unverified*.mp4": f"It failed its checks: fix the cause and run render_film.py --mode rescan {name}"}
    problems = [f"{p.name} is newer than {final.name}, and only that name is delivered. {fix}"
                for pattern, fix in fixes.items()
                for p in sorted(final.parent.glob(glob.escape(final.stem) + pattern)) if p.stat().st_mtime > built]
    if final.is_file():
        report = project.path("qc") / f"probe-{final.stem}.json"
        recorded = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
        if recorded.get("sha256") != sha256(final):
            problems.append(f"{final.name} has not passed its scans as it is now, which is how a splice leaves it: run render_film.py --mode rescan {name}")
        scan = project.path("qc") / f"privacy-{name}" / "scan.json"
        values = json.loads(scan.read_text(encoding="utf-8")).get("qr_decoded_values", []) if scan.is_file() else []
        accepted = project.get("delivery.accept_qr", []) or []
        unseen = [v for v in values if v["text"] not in accepted]
        if unseen:  # the values can hold contact details, so they stay in the scan's report
            problems.append(f"{final.name} shows {len(unseen)} QR code(s) that decode, the first at {unseen[0]['t0']} s. Cut them, or after looking at them list their values in "
                            f"delivery.accept_qr. They are in {scan}")
        timeline = project.timelines / f"{name}.json"
        mix = project.path("audio") / f"mix-{project.tag(name, version)}" / "final-mix.wav"
        for what, path, key in (("timeline", timeline, "timeline_sha256"), ("mix", mix, "mix_sha256")):
            if recorded.get(key) and path.is_file() and recorded[key] != sha256(path):
                problems.append(f"{final.name} was made from another {what}: {path.name} changed after it, so this is not the current cut. Render it again with render_film.py --mode final {name}")
    return problems


def term_problems(project, name: str, version: str) -> list:
    matchers = term_matchers(project)
    subtitles, edl = subtitle_path(project, name, version), edl_path(project, name, version)
    texts = {}
    if subtitles.is_file():
        texts[subtitles.name] = subtitles.read_text(encoding="utf-8")
    if edl.is_file():
        texts[edl.name] = delivered_edl(edl)
    problems = []
    for file, text in texts.items():
        hits = term_hits(text, matchers)
        if hits:
            problems.append(f"{file}: banned terms {sorted(set(hits))}. Change it and build it again")
    return problems


def require_clean_round(project, version: str) -> None:
    problems = timeline_problems(project, version)
    for name in film_names(project, version):
        problems += final_problems(project, name, version) + term_problems(project, name, version)
    if problems:
        raise SystemExit("STOP: nothing was packaged.\n" + "\n".join(f"  {p}" for p in problems))


def package(project, version: str, limit: int) -> Package:
    require_clean_round(project, version)
    approvals = load_approvals(project)
    box = Package(project, version, limit)
    covers = project.path("covers")
    if has_main(project, version):
        box.put(final_path(project, "main", version), "videos", "主片视频号终版", "mp4", f"主片视频号终版（{project.width}×{project.height}）")
        chosen = project.get("delivery.main_cover")  # the file picked in paths.covers, such as sign-A.png
        if chosen:
            box.put(covers / chosen, "images", "主片封面", Path(chosen).suffix.lstrip(".") or "png", "主片封面 3:4")
        else:
            box.items.append({"role": "主片封面 3:4", "missing": "delivery.main_cover 没有写"})
        box.put_review("main", "主片审阅版", "主片审阅版（手机可看）")
        srt = subtitle_path(project, "main", version)
        state, note = subtitle_state(approvals, "main", srt)
        box.put(srt, "subtitles", "主片字幕", "srt", f"主片字幕（{state}）", note)
        box.put_edl(edl_path(project, "main", version), "主片剪辑表", "主片剪辑表")
    for key in project.clip_keys():
        label = project.clip_label(key)
        topic = guest_topic(project, key)
        final = final_path(project, key, version)
        if final.is_file():  # shorts only get a final when they are going out, so its absence is normal
            box.put(final, "videos", f"{topic}视频号终版", "mp4", f"单人视频视频号终版：{label}")
        box.put_review(key, f"{topic}审阅版", f"单人视频审阅版（手机可看）：{label}")
        srt = subtitle_path(project, key, version)
        state, note = subtitle_state(approvals, key, srt)
        box.put(srt, "subtitles", f"{topic}字幕", "srt", f"单人视频字幕（{state}）：{label}", note)
        cover = (project.get("clips", {}) or {}).get(key, {}).get("cover") or f"{key}.png"  # sign-<plan>.png once a short goes out with the column's sign
        box.put(covers / cover, "images", f"{topic}封面", Path(cover).suffix.lstrip(".") or "png", f"单人视频封面 3:4：{label}")
        box.put_edl(edl_path(project, key, version), f"{topic}剪辑表", f"单人视频剪辑表：{label}")
    if (covers / "covers-wall.png").is_file():  # comes from an optional Skill, so its absence is not a gap in the delivery
        box.put(covers / "covers-wall.png", "images", "单人封面总览", "png", "单人封面主页预览")
    return box


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("version", nargs="?", metavar="VERSION", help="version to package (default: project.json's)")
    ap.add_argument("--phone-mb", type=float, help=f"phone limit in MB (default: delivery.phone_mb, then {PHONE_MB:g})")
    a = ap.parse_args()
    project = load_project(a.project)
    placeholders = placeholder_fields(project)
    if placeholders:
        raise SystemExit(f"project.json: the template's placeholder is still in {' and '.join(placeholders)}, which would go into delivered names and titles. Write the real values first.")
    box = package(project, a.version or project.version, phone_limit_bytes(project, a.phone_mb))
    manifest = box.write_manifest()
    for item in box.items:
        print(json.dumps(item, ensure_ascii=False))
    missing = sum(1 for item in box.items if "missing" in item)
    print(f"manifest: {manifest} ({len(box.items) - missing} files, {missing} missing)")


if __name__ == "__main__":
    main()
