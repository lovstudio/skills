#!/usr/bin/env python3
"""Replay delivered EDLs through this Skill's build_cut.py in a sandbox and compare the artifacts byte for byte.

  "$PY" scripts/regress_replay.py --baseline PROJECT_ROOT --sandbox DIR KEY=EDL [KEY=EDL ...]
                                  [--path KEY=REL ...] [--source NAME=FILE ...] [--negative-controls]

KEY is the timeline name and EDL a path relative to the baseline root (an absolute path also works). Each replay runs
build_cut.py with --no-render --asr-cache-only and compares the timeline, subtitles, voice manifest, dialogue WAV, film and
seams with what the baseline holds. Nothing renders and no model loads. Exit status 0 means every artifact is identical.

The baseline's layout comes from its project.json when it has one, otherwise from the Skill's default paths; --path
overrides single keys. Sources come from its project.json, the audio cache file names, the privacy files and the EDL, with
--source to name their files. The baseline is read through per-file symlinks only: a linked directory would let any file the
build creates land inside the delivered project, so directories here are always real, and whatever a build or a control may
rewrite is copied rather than linked.

Every file under the baseline root, under each path key and among the sources, wherever those are, is listed by size and
mtime before the first build and compared again at the end, even when a run stops early. Any difference fails the run: a write
through a link is worse than any diff.

--negative-controls then proves the comparator and the gates can fail:
  shift-in, edit-sub, tighter-window, no-window-asr   a real change must show up as DIFF in the expected artifacts
  lock-holds                                          the same tighter window, with the lock in place, must change nothing
  gate-*                                              a cutaway, still, freeze, photo or print pushed into a restricted area
                                                      must stop the build
"""
from __future__ import annotations

import argparse
import copy
import filecmp
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from project_config import DEFAULT_PATHS, SCHEMA, SCRIPTS_DIR, Project

ARTIFACTS = ("timeline", "subs", "voice", "dialogue", "film", "seams")
VIDEO_SUFFIXES = {".mov", ".mp4", ".m4v", ".mkv"}
AUDIO_CACHE_NAME = re.compile(r"^(.+)\.(?:48k|16k|voice)\.wav$")


def fail_usage(message):
    print(message, file=sys.stderr)
    sys.exit(2)


def parse_pairs(items, what):
    pairs = {}
    for item in items or []:
        if "=" not in item:
            fail_usage(f"{what} must look like NAME=VALUE: {item}")
        name, value = item.split("=", 1)
        pairs[name] = value
    return pairs


def artifact_paths(project, key, tag):
    return {
        "timeline": project.timelines / f"{key}.json",
        "subs": project.path("project") / f"subs-{tag}.srt",
        "voice": project.path("audio") / f"voice-{tag}.json",
        "dialogue": project.path("audio") / f"dialogue-{tag}.wav",
        "film": project.path("music") / f"film-{tag}.json",
        "seams": project.path("qc") / f"seams-{tag}.json",
    }


def file_state(path):
    """Size and mtime of the entry, and of what it points at when it is a link: a write through a link changes only the second."""
    try:
        entry = os.lstat(path)
    except OSError:
        return None
    state = (entry.st_size, entry.st_mtime_ns)
    if stat.S_ISLNK(entry.st_mode):
        try:
            target = os.stat(path)
        except OSError:
            return state + (None,)
        return state + (target.st_size, target.st_mtime_ns)
    return state


def snapshot(roots):
    """The state of every file under the given files and folders except dependencies, by absolute path: enough to notice a write through a sandbox link."""
    seen = {}
    for root in roots:
        if not os.path.isdir(root):
            state = file_state(root)
            if state is not None:
                seen[str(root)] = state
            continue
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d != "node_modules"]
            for name in files:
                path = os.path.join(folder, name)
                state = file_state(path)
                if state is not None:
                    seen[path] = state
    return seen


def changed_files(before, after):
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def link_files(src_dir, dst_dir, patterns):
    dst_dir.mkdir(parents=True, exist_ok=True)
    for pattern in patterns:
        for f in src_dir.glob(pattern):
            if f.is_file():
                (dst_dir / f.name).symlink_to(f)


class Baseline:
    def __init__(self, root, path_overrides, source_files):
        self.root = root
        file = root / "project.json"
        self.data = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
        data = {**self.data, "version": self.data.get("version", "baseline"), "paths": {**self.data.get("paths", {}), **path_overrides}}
        self.project = Project(file, data)
        self.source_files = source_files

    def sources_for(self, edl):
        """Every source the project knows of plus every one this EDL names, each with its media file where it can be found."""
        table = copy.deepcopy(self.data.get("sources", {}))
        names = set(self.source_files) | self.privacy_sources()
        audio_dir = self.project.path("audio_cache")
        if audio_dir.is_dir():
            names |= {m.group(1) for m in map(AUDIO_CACHE_NAME.match, (f.name for f in audio_dir.iterdir())) if m}
        for s in edl["segments"]:
            if s["kind"] == "video":
                names.add(s["source"])
                names |= {cw["source"] for cw in s.get("cutaways", []) if "source" in cw}
        for name in sorted(names):
            if name in self.source_files:
                table[name] = {**table.get(name, {}), "file": self.source_files[name]}
            elif name not in table:
                table[name] = {"file": self.find_media(name) or f"{name}.mov"}
        return table

    def privacy_sources(self):
        """Sources the privacy files name. The loaders refuse a zone or a frame region on a source the project does not list, and such a source may be in no EDL and have no WAV."""
        project_dir = self.project.path("project")
        names = set()
        if (project_dir / "privacy.json").is_file():
            names |= {z["source"] for z in json.loads((project_dir / "privacy.json").read_text(encoding="utf-8")).get("zones", []) if "source" in z}
        if (project_dir / "photo-privacy.json").is_file():
            names |= set(json.loads((project_dir / "photo-privacy.json").read_text(encoding="utf-8")).get("frames", {}))
        return names

    def guarded(self):
        """What a sandbox can link to, as a list with nothing inside anything else. --path and paths.sources may point outside the root."""
        media = self.project.path("sources")
        named = [*self.data.get("sources", {}).values(), *({"file": f} for f in self.source_files.values())]
        candidates = {self.root, media, *(self.project.path(key) for key in {*DEFAULT_PATHS, *self.data.get("paths", {})})}
        candidates |= {media / entry["file"] for entry in named if "file" in entry}
        kept = []
        for path in sorted({p.resolve() for p in candidates}, key=lambda p: len(p.parts)):
            if not any(k in path.parents for k in kept):
                kept.append(path)
        return kept

    def find_media(self, name):
        hits = [f for f in sorted(self.project.path("sources").glob(f"{glob.escape(name)}.*")) if f.suffix.lower() in VIDEO_SUFFIXES]
        return hits[0].name if hits else None


class Replay:
    """One sandbox, one build. Everything the build writes lands under the sandbox root."""

    def __init__(self, baseline, sandbox_root, label, key, edl, with_window_asr=True):
        self.baseline, self.key, self.edl = baseline, key, copy.deepcopy(edl)
        self.tag = f"{edl['version']}-{key}"
        self.root = sandbox_root / label
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.project = self.write_project()
        self.link_baseline(with_window_asr)
        self.edl_file = self.project.path("project") / f"{key}.edl.json"

    def write_project(self):
        base = self.baseline
        data = copy.deepcopy(base.data)
        data.update(schema=SCHEMA, version=self.edl["version"], paths={"sources": "sources"}, sources=base.sources_for(self.edl))
        data.pop("runtime", None)
        tl = artifact_paths(base.project, self.key, self.tag)["timeline"]
        if "stamp" not in data.get("brand", {}) and tl.is_file():
            data.setdefault("brand", {})["stamp"] = json.loads(tl.read_text(encoding="utf-8")).get("stampText", "")
        file = self.root / "project.json"
        file.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return Project(file, data)

    def link_baseline(self, with_window_asr):
        b, s = self.baseline.project, self.project
        link_files(b.path("audio_cache"), s.path("audio_cache"), ("*.wav", "*.chain"))
        link_files(b.path("asr"), s.path("asr"), ("*.json",))
        if with_window_asr:
            link_files(b.path("asr") / "windows", s.path("asr") / "windows", ("*.json",))
        link_files(b.path("windows"), s.path("windows"), ("*.mp4",))
        link_files(b.path("windows"), s.public / "win", ("*.mp4",))
        link_files(b.path("photos"), s.path("photos"), ("*.jpg",))
        link_files(b.path("photos"), s.public / "photos", ("*.jpg",))
        s.path("sources").mkdir(parents=True, exist_ok=True)
        for name in s.sources:
            media = b.path("sources") / s.sources[name]["file"]
            if media.is_file() and not (s.path("sources") / media.name).is_symlink():
                (s.path("sources") / media.name).symlink_to(media.resolve())
        s.path("project").mkdir(parents=True, exist_ok=True)
        for name in ("privacy.json", "photo-privacy.json"):
            if not (b.path("project") / name).is_file():
                fail_usage(f"the baseline has no {name} under paths.project: {b.path('project')}")
            shutil.copyfile(b.path("project") / name, s.path("project") / name)  # copies, so that the gate controls can edit them here

    def build(self):
        self.edl_file.write_text(json.dumps(self.edl, ensure_ascii=False, indent=1), encoding="utf-8")
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, "-B", str(SCRIPTS_DIR / "build_cut.py"), str(self.edl_file), "--project", str(self.project.file),
                               "--name", self.key, "--no-render", "--asr-cache-only"], capture_output=True, text=True, env=env)

    def compare(self):
        ours = artifact_paths(self.project, self.key, self.tag)
        theirs = artifact_paths(self.baseline.project, self.key, self.tag)
        diffs, broken = [], []
        for name in ARTIFACTS:
            if not theirs[name].is_file():
                broken.append(f"{name}: no baseline file")
            elif not ours[name].is_file():
                broken.append(f"{name}: not built")
            elif not filecmp.cmp(theirs[name], ours[name], shallow=False):
                diffs.append(name)
        return diffs, broken

    def add_window(self, a, b, beauty, like):
        """A window only as far as selection can tell: a link to some existing render, under a name that claims another span."""
        name = f"{like['source']}_{a:.2f}_{b:.2f}_b{beauty:.2f}.mp4"
        real = (self.project.path("windows") / like["file"]).resolve()
        for d in (self.project.path("windows"), self.project.public / "win"):
            (d / name).symlink_to(real)


def build_summary(result):
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {}


def replay_one(replay):
    """(ok, line): identical artifacts, or the first thing that went wrong."""
    r = replay.build()
    if r.returncode:
        return False, f"BUILD FAILED (exit {r.returncode}): {r.stderr.strip()[-1500:]}"
    diffs, broken = replay.compare()
    if broken:
        return False, "BROKEN " + "; ".join(broken)
    summary = build_summary(r)
    note = f"frames={summary.get('frames')} subs={summary.get('subs')} asr_failures={summary.get('asr_failures')}"
    return (False, f"DIFF {' '.join(diffs)} ({note})") if diffs else (True, f"OK ({note})")


# ---------- negative controls ----------
def video_lines(edl):
    return [s for s in edl["segments"] if s["kind"] == "video" and s.get("audio", True)]


def mutate_shift_in(edl, _baseline_tl):
    s = next(x for x in video_lines(edl) if x["source_end"] - x["source_start"] > 1.0)
    s["source_start"] = round(s["source_start"] + 0.5, 3)


def mutate_edit_sub(edl, baseline_tl):
    """Only punctuation, which alignment strips, so that the text is the one thing that can change."""
    shown = {x["text"] for x in baseline_tl["subs"]}
    for s in video_lines(edl):
        for i, cue in enumerate(s.get("subs", [])):
            text = cue["text"] if isinstance(cue, dict) else cue
            if text in shown:
                if isinstance(cue, dict):
                    cue["text"] = text + "…"
                else:
                    s["subs"][i] = text + "…"
                return
    raise SystemExit("no subtitle in this EDL reaches the timeline")


def tighter_window_for(replay, voice, edl):
    """A span shorter than the locked window of some line, whose frame grid differs from it, so that the audio offset must move if it gets chosen."""
    lock = json.loads((replay.project.path("project") / f"windows-{replay.tag}.lock.json").read_text(encoding="utf-8"))
    segs = edl["segments"]
    for line in voice["lines"]:
        start, end = line["source_spans"][0]
        idx = next(i for i, s in enumerate(segs) if s["id"] == line["id"])
        tail = int(segs[idx + 1].get("xfade_in", 0)) / replay.project.fps if idx + 1 < len(segs) else 0.0
        parts = lock[line["id"]][:-4].rsplit("_", 3)
        old_a, old_b, beauty = float(parts[1]), float(parts[2]), float(parts[3][1:])
        for i in range(5):
            a = round(start - 0.05 - i * 0.01, 2)
            b = round(end + tail + 0.06, 2)
            grid = (a - old_a) * replay.project.fps % 1
            if 0.3 <= grid <= 0.7 and b - a < old_b - old_a and a >= 0:
                return a, b, beauty, {"source": line["source"], "file": lock[line["id"]]}
    raise SystemExit("no line has room for a tighter window")


def run_change_control(name, must, must_not, replay):
    """A control passes when the expected artifacts differ and the ones that should not move have not."""
    r = replay.build()
    if r.returncode:
        return False, f"control {name}: build failed instead of differing: {r.stderr.strip()[-600:]}"
    diffs, broken = replay.compare()
    missing = sorted(set(must) - set(diffs))
    leaked = sorted(set(must_not) & set(diffs))
    ok = not broken and not missing and not leaked and bool(diffs)
    detail = f"DIFF {' '.join(diffs) or '(none)'}" + (f"; expected also {' '.join(missing)}" if missing else "") + (f"; should not differ: {' '.join(leaked)}" if leaked else "")
    return ok, f"control {name}: {'PASS' if ok else 'FAIL'} {detail} (asr_failures={build_summary(r).get('asr_failures')})"


def run_gate_control(name, replay):
    r = replay.build()
    ok = r.returncode != 0 and "PRIVACY GATE FAILED" in r.stderr
    tail = "stopped at the gate" if ok else f"exit {r.returncode}: {r.stderr.strip()[-300:]}"
    return ok, f"control {name}: {'PASS' if ok else 'FAIL'} {tail}"


def is_video(segment):
    return segment["kind"] == "video"


def first_key_with(edls, predicate):
    for key, edl in edls.items():
        if any(predicate(s) for s in edl["segments"]):
            return key
    return None


def restricted_time(zones, source=None):
    """A time inside some av zone, on the given source if asked."""
    for z in zones:
        if z.get("scope", "av") == "av" and (source is None or z["source"] == source):
            return z["source"], round(z["start"] + min(0.5, (z["end"] - z["start"]) / 2), 2)
    return None, None


def edit_photo_config(replay, change):
    path = replay.project.path("project") / "photo-privacy.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    change(cfg)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")


def gate_controls(baseline, sandbox, edls):
    """Yields (name, Replay) ready to build, or (name, None) when the project has nothing to test that gate on."""
    zones = json.loads((baseline.project.path("project") / "privacy.json").read_text(encoding="utf-8"))["zones"]
    for feature in ("still", "freeze", "freeze_head"):
        key = first_key_with(edls, lambda s: is_video(s) and s.get(feature))
        if key is None:
            yield f"gate-{feature}", None
            continue
        rep = Replay(baseline, sandbox, f"control-gate-{feature}", key, edls[key])
        s = next(x for x in rep.edl["segments"] if is_video(x) and x.get(feature))
        src, t = restricted_time(zones, s["source"])
        if src is None:
            yield f"gate-{feature}", None
            continue
        s[feature]["at"] = t
        yield f"gate-{feature}", rep

    key = first_key_with(edls, lambda s: is_video(s) and s.get("cutaways"))
    src, t = restricted_time(zones)
    if key and src:
        rep = Replay(baseline, sandbox, "control-gate-cutaway", key, edls[key])
        cw = next(x for x in rep.edl["segments"] if is_video(x) and x.get("cutaways"))["cutaways"][0]
        cw.update(source=src, **{"from": t})
        yield "gate-cutaway", rep
    else:
        yield "gate-cutaway", None

    key = next(iter(edls))
    rep = Replay(baseline, sandbox, "control-gate-frames", key, edls[key])
    s = next(x for x in rep.edl["segments"] if is_video(x))
    edit_photo_config(rep, lambda cfg: cfg.setdefault("frames", {}).setdefault(s["source"], []).append(
        {"start": s["source_start"], "end": s["source_end"], "box": [0.48, 0.48, 0.52, 0.52], "kind": "restricted_body"}))
    yield "gate-frames", rep

    key = first_key_with(edls, lambda s: s["kind"] == "photo")
    if key:
        rep = Replay(baseline, sandbox, "control-gate-photo", key, edls[key])
        photo = next(x for x in rep.edl["segments"] if x["kind"] == "photo")
        edit_photo_config(rep, lambda cfg: cfg.setdefault("boxes", {}).setdefault(photo["file"], []).append({"box": [0.0, 0.0, 1.0, 1.0], "kind": "restricted_face"}))
        yield "gate-photo", rep
    else:
        yield "gate-photo", None

    key = next((k for k, e in edls.items() if any(c.get("prints") for c in e.get("cards", []))), None)
    if key:
        rep = Replay(baseline, sandbox, "control-gate-print", key, edls[key])
        p = next(c for c in rep.edl["cards"] if c.get("prints"))["prints"][0]
        edit_photo_config(rep, lambda cfg: cfg.setdefault("banned", {}).update({p["file"]: "negative control"}))
        yield "gate-print", rep
    else:
        yield "gate-print", None


def negative_controls(baseline, sandbox, edls, main_replay):
    """All on the first KEY, except gates, which go to the first EDL that has the feature. Returns the number of failures."""
    key = main_replay.key
    edl = edls[key]
    paths = artifact_paths(baseline.project, key, main_replay.tag)
    tl = json.loads(paths["timeline"].read_text(encoding="utf-8"))
    voice = json.loads(paths["voice"].read_text(encoding="utf-8"))
    results = []

    rep = Replay(baseline, sandbox, "control-shift-in", key, edl)
    mutate_shift_in(rep.edl, tl)
    results.append(run_change_control("shift-in", ("timeline", "subs", "voice", "dialogue", "film"), (), rep))

    rep = Replay(baseline, sandbox, "control-edit-sub", key, edl)
    mutate_edit_sub(rep.edl, tl)
    results.append(run_change_control("edit-sub", ("timeline", "subs"), ("voice", "dialogue", "film", "seams"), rep))

    a, b, beauty, like = tighter_window_for(main_replay, voice, edl)
    rep = Replay(baseline, sandbox, "control-tighter-window", key, edl)
    rep.add_window(a, b, beauty, like)
    results.append(run_change_control("tighter-window", ("timeline", "voice", "dialogue"), (), rep))

    rep = Replay(baseline, sandbox, "control-no-window-asr", key, edl, with_window_asr=False)
    results.append(run_change_control("no-window-asr", ("timeline", "subs"), ("voice", "dialogue", "film", "seams"), rep))

    rep = Replay(baseline, sandbox, "control-lock-holds", key, edl)
    rep.add_window(a, b, beauty, like)
    lock = f"windows-{rep.tag}.lock.json"
    shutil.copyfile(main_replay.project.path("project") / lock, rep.project.path("project") / lock)
    ok, line = replay_one(rep)
    results.append((ok, f"control lock-holds: {'PASS' if ok else 'FAIL'} {line}"))

    for name, rep in gate_controls(baseline, sandbox, edls):
        results.append((True, f"control {name}: SKIP nothing in these EDLs or zones to test it on") if rep is None else run_gate_control(name, rep))

    for _, line in results:
        print(line, flush=True)
    return sum(not ok for ok, _ in results)


def run_replays(baseline, sandbox, edls, with_controls):
    """Every replay, then the controls. Returns the number of failures."""
    bad, first = 0, None
    for i, (key, edl) in enumerate(edls.items(), 1):
        replay = Replay(baseline, sandbox, key, key, edl)
        ok, line = replay_one(replay)
        first = first or replay
        bad += not ok
        print(f"{i}/{len(edls)} {key}: {line}", flush=True)
    print(f"replays: {len(edls) - bad} of {len(edls)} identical", flush=True)
    if with_controls:
        if bad:
            print("negative controls skipped: the replays must be clean first", flush=True)
        else:
            bad += negative_controls(baseline, sandbox, edls, first)
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baseline", required=True, help="root of a delivered project")
    ap.add_argument("--sandbox", required=True, help="directory for the replays, outside the baseline; one subfolder per replay is recreated on each run")
    ap.add_argument("specs", nargs="+", metavar="KEY=EDL", help="timeline name and EDL path relative to the baseline")
    ap.add_argument("--path", action="append", metavar="KEY=REL", help="override one path key of the baseline's layout")
    ap.add_argument("--source", action="append", metavar="NAME=FILE", help="name a source and its media file in the baseline")
    ap.add_argument("--negative-controls", action="store_true", help="after clean replays, check that real changes are caught and restricted picture stops the build")
    a = ap.parse_args()

    root = Path(a.baseline).expanduser().resolve()
    sandbox = Path(a.sandbox).expanduser().resolve()
    if not root.is_dir():
        fail_usage(f"baseline not found: {root}")
    if sandbox == root or root in sandbox.parents or sandbox in root.parents:
        fail_usage(f"the sandbox must not overlap the baseline: {sandbox}")
    overrides = parse_pairs(a.path, "--path")
    unknown = set(overrides) - set(DEFAULT_PATHS)
    if unknown:
        fail_usage(f"unknown path keys: {' '.join(sorted(unknown))}")
    baseline = Baseline(root, overrides, parse_pairs(a.source, "--source"))
    specs = parse_pairs(a.specs, "KEY=EDL")
    edls = {key: json.loads((root / rel).read_text(encoding="utf-8")) for key, rel in specs.items()}
    guarded = baseline.guarded()
    before = snapshot(guarded)
    bad = 0
    try:
        bad = run_replays(baseline, sandbox, edls, a.negative_controls)
    finally:  # a control that stops the run is just when a write through a link would otherwise go unreported
        changed = changed_files(before, snapshot(guarded))
        if changed:
            print(f"BASELINE CHANGED, {len(changed)} file(s) touched by this run: " + " ".join(changed[:20]), flush=True)
            bad += 1
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
