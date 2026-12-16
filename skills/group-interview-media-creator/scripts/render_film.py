#!/usr/bin/env python3
"""Render a film's picture with Remotion and put the approved mix on it, one film at a time.

  "$PY" scripts/render_film.py --mode review main guest_a guest_b [--project project.json]
  "$PY" scripts/render_film.py --mode review --dialogue-only main
  "$PY" scripts/render_film.py --mode final main
  "$PY" scripts/render_film.py --mode rescan main
  "$PY" scripts/render_film.py --mode patch [NAME] K1 K2 [--final FILM.mp4]

NAME is a timeline under src/timelines. main renders Composition MainVertical; any other key renders Clip-<key>.

review  At delivery.review_scale (0.5) and delivery.review_crf (23), then ffmpeg copies that picture next to the mix as AAC 160k.
        Output: <paths.renders>/draft-<version>-main-540p.mp4 or clip-<version>-<key>-540p.mp4. When the file is over delivery.phone_mb
        (28), it says so: package_deliverables.py makes the phone copy. Its true peak is measured as in final, and a film over -3 dBTP moves to
        <stem>-unverified.mp4 with <stem>-video.mp4 kept for --reuse-video.
        --dialogue-only shows the author the structure before there is any music: the sound is <paths.audio>/dialogue-<version>-<NAME>.wav as AAC
        160k, whether or not a mix exists, and the name gains -nomusic. package_deliverables.py does not package these, and the dialogue has no
        mastering ceiling, so their peak is not checked. Final does not take this flag.
final   The verified parameters, then ffmpeg copies that picture next to the mix as AAC 256k with bt709 tags, title and artist from brand. The picture
        is encoded once: this is what was published and accepted, and a second encode would only lose quality. The film is checked under a temporary
        name and only then takes <paths.renders>/final-<version>-<NAME>-1080p.mp4. Then its true peak (ebur128, -3 dBTP at most, printed with the
        second it occurs at), a full decode, the single-frame scan (lov-interview-media-creator's glitch_scan.py) and privacy_scan.py with its 5 fps
        contact sheets, reports in paths.qc. If any of these fails, or the run is stopped, the film moves to <stem>-unverified.mp4, which
        package_deliverables.py never takes, and <stem>-video.mp4 stays for --reuse-video. probe-<stem>.json is written last and names the film's
        SHA-256, so a report that matches means all of it passed on these bytes.
        AAC is AudioToolbox's aac_at where this ffmpeg has it, else ffmpeg's aac: on one master at -3.25 dBTP, aac at 256k came out at -0.86 dBTP
        and aac_at at -3.07.
        It stops before rendering while brand.series still starts with the template's 示例, privacy.edge_scan is malformed or OpenCV cannot be imported.
        Render this only after the author has approved the phone version.
rescan  No rendering: the same true peak, full decode, scans and report on the film at the final's name, or on <stem>-unverified.mp4 when that is all there is.
        A failure moves the film to -unverified as in final. A spliced film needs this, and package_deliverables.py stops until it has run.
patch   Only frames K1 to K2-1, with the same flags as the final, so that splice_patch.py accepts it. No audio: the splice keeps the final's.
        K1 must be a keyframe of the final (--final, default final-<version>-<NAME>-1080p.mp4), and K2 a keyframe or the film's frame count, for a patch
        that runs to the end. NAME defaults to main. This is only for changes that keep the film's length and sound: the final must have the timeline's
        frame count and an audio track as long as the current mix, or it stops, because the splice keeps every other frame and all of the final's audio.

The picture is always rendered muted, and the mix is <paths.audio>/mix-<version>-<NAME>/final-mix.wav: the sound was checked as that file, so a
new picture never recomputes or re-checks it. A mix whose length differs from the timeline's is stale, and that film stops. So does one whose
voice.sha256 (written beside it by build_clips.py and main_music.py) differs from the SHA-256 of voice-<version>-<NAME>.json; without that file
it warns and goes on.

Several names render one after another, and a second render_film on the same project stops unless --allow-parallel: it takes an flock on
<paths.cache>/render.lock, so two starts at once cannot both pass. Parallel was measured slower: a main film and 4 shorts in parallel took 27 minutes
at load 31, and a main film and all the shorts in series took 24 minutes.

Each render checks free space first: under render.min_free_gib (15) on the volume of paths.renders or paths.cache it stops and lists what is
taking the space. One run started at 35 GiB and fell to 0.21 GiB, and its failures read "Failed to fetch" and "Request closed" long before ENOSPC.

Remotion runs with a private TMPDIR, <paths.cache>/render-tmp/<pid>, removed on every way out, so an aborted render leaves no bundle behind.
One killed outright is swept by the next run, along with its <stem>.<pid>.tmp.mp4 and .part.mp4 in paths.renders. If the mux or a scan fails, the muted
picture stays as <stem>-video.mp4 and --reuse-video picks it up.
"""
from __future__ import annotations

import argparse
import fcntl
import functools
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

from project_config import add_project_arg, detach_links, load_project, replacing, validate_key

GIB = 1 << 30
MIN_FREE_GIB = 15.0
PHONE_MB = 28.0
CPU_RESERVE = 3
REVIEW_CONCURRENCY = 4
TIMEOUT_FLAG = "--timeout=240000"  # the default 30 s gave delayRender timeouts during partial re-renders under load
FINAL_FLAGS = ("--muted", "--codec=h264", "--crf=20", "--encoding-max-rate=9M", "--encoding-buffer-size=18M", "--color-space=bt709", TIMEOUT_FLAG)
COLOR_BSF = "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"
MIX_TOLERANCE_S = 0.05  # every approved mix measured within 1 ms of its timeline, so this much is already a different cut
TRUE_PEAK_CEILING = -3.0  # dBTP: the master's ceiling (references/sound.md), and the encode has to keep it too
PEAK_LIFT_DB = 60  # ebur128 prints the linear peak to three decimals, 0.01 dB at the ceiling; lifted first it keeps six, and the chain is double, so nothing clips
STOP_GRACE_S = (5, 3)  # after SIGINT, which lets Remotion run its own cleanup, then after SIGTERM
TEMP_LEFTOVERS = ("remotion-*", "react-motion-*", "puppeteer_dev_chrome_profile-*")
MIN_LISTED_GIB = 0.01
NOMUSIC_SUFFIX = "-nomusic"
UNVERIFIED_SUFFIX = "-unverified"
PLACEHOLDER_PREFIX = "示例"  # how assets/templates/project.example.json fills brand.series; package_deliverables.py holds the same word
TEMP_FILM = re.compile(r"\.(\d+)\.(?:tmp|part)\.mp4$")


class RenderFailed(Exception):
    """This film failed; the next one in the list can still run."""


class Aborted(Exception):
    """A signal reached this process: stop everything and clean up."""


# ---------- names and flags ----------
def composition_id(name: str) -> str:
    """Must match Root.tsx: Composition ids may not contain underscores, and timeline keys may."""
    return "MainVertical" if name == "main" else "Clip-" + name.replace("_", "-")


def review_label(project) -> str:
    return f"{round(project.width * project.get('delivery.review_scale', 0.5))}p"


def output_stem(project, name: str, version: str, mode: str, nomusic: bool = False) -> str:
    if mode == "review":
        return f"{'draft' if name == 'main' else 'clip'}-{version}-{name}-{review_label(project)}{NOMUSIC_SUFFIX if nomusic else ''}"
    return f"final-{version}-{name}-{project.width}p"


def unverified_path(final: Path) -> Path:
    return final.with_name(f"{final.stem}{UNVERIFIED_SUFFIX}{final.suffix}")


def default_concurrency(mode: str, cpus: int) -> int:
    return REVIEW_CONCURRENCY if mode == "review" else max(1, cpus - CPU_RESERVE)


def concurrency_for(project, mode: str, explicit: int | None = None) -> int:
    return explicit or project.get("render.concurrency") or default_concurrency(mode, os.cpu_count() or 4)


def remotion_flags(project, mode: str, concurrency: int, log: str = "error") -> list:
    if mode == "review":
        base = [f"--scale={project.get('delivery.review_scale', 0.5)}", "--muted", "--codec=h264",
                f"--crf={project.get('delivery.review_crf', 23)}", TIMEOUT_FLAG]
    else:
        base = list(FINAL_FLAGS)
    return base + [f"--concurrency={concurrency}", f"--log={log}"]


def parse_patch(names: list) -> tuple:
    """[K1, K2] or [NAME, K1, K2]."""
    if len(names) not in (2, 3):
        raise SystemExit("--mode patch takes [NAME] K1 K2")
    try:
        k1, k2 = int(names[-2]), int(names[-1])
    except ValueError:
        raise SystemExit(f"--mode patch: K1 and K2 must be frame numbers, got {names[-2:]}")
    return (names[0] if len(names) == 3 else "main"), k1, k2


# ---------- disk ----------
def nearest_existing(path: Path) -> Path:
    while not path.exists():
        path = path.parent
    return path


def disk_shortfalls(project, floor: float) -> list:
    """(path, free GiB) for each volume under the floor. Measured with statvfs: du counts APFS clones at full size."""
    short, seen = [], set()
    for key in ("renders", "cache"):
        p = nearest_existing(project.path(key))
        device = p.stat().st_dev
        if device in seen:
            continue
        seen.add(device)
        free = shutil.disk_usage(p).free / GIB
        if free < floor:
            short.append((p, free))
    return short


def disk_size_gib(path: Path) -> float:
    r = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True)
    return int(r.stdout.split()[0]) / (1 << 20) if r.stdout.split() else 0.0


def occupants(project) -> list:
    """Candidates a person can act on, largest first: (GiB, path, what it is)."""
    scratch = scratch_root(project)
    named = [(scratch, "aborted renders; safe to delete when no render is running"),
             (project.path("renders"), "earlier renders; only the current version is needed"),
             (project.path("qc"), "contact sheets and review frames; regenerable"),
             (project.path("frames"), "frame sheets; regenerable"),
             (project.path("covers"), "cover renders; regenerable"),
             (project.path("windows"), "mezzanine windows; regenerable, but slow"),
             (project.public / "win", "clones of the mezzanine windows; share space with them on APFS"),
             (project.path("deliverables"), "packaged rounds; older ones can be archived")]
    rows = [(disk_size_gib(p), p, what) for p, what in named if p.exists()]
    temp = Path(tempfile.gettempdir())
    leftovers = [p for pattern in TEMP_LEFTOVERS for p in temp.glob(pattern)]
    if leftovers:
        rows.append((sum(disk_size_gib(p) for p in leftovers), temp, f"{len(leftovers)} directories matching {' '.join(TEMP_LEFTOVERS)}, left by Remotion runs outside this script"))
    return sorted((r for r in rows if r[0] >= MIN_LISTED_GIB), key=lambda r: -r[0])


def disk_gate(project, floor: float) -> None:
    short = disk_shortfalls(project, floor)
    if not short:
        return
    lines = [f"STOP: {free:.1f} GiB free on the volume of {p}, under the {floor:g} GiB floor. Nothing was rendered." for p, free in short]
    lines.append("What this project and Remotion are holding (du counts APFS clones at full size, so deleting frees less than the sum):")
    lines += [f"  {size:7.2f} GiB  {p}  ({what})" for size, p, what in occupants(project)]
    lines.append("Free space and run again; --min-free-gib or render.min_free_gib changes the floor. A render that runs out of disk fails with errors that do not mention the disk.")
    raise SystemExit("\n".join(lines))


# ---------- scratch ----------
def scratch_root(project) -> Path:
    return project.path("cache") / "render-tmp"


def ps(*args: str) -> str:
    # Outside a UTF-8 locale ps escapes the non-ASCII bytes of a command line, so a project path holding CJK would never match. Agents and launchd run in C.
    return subprocess.run(["ps", *args], capture_output=True, encoding="utf-8", errors="replace", env={**os.environ, "LC_ALL": "en_US.UTF-8"}).stdout


def command_of(pid: int) -> str:
    return ps("-o", "command=", "-p", str(pid)).strip()


def sweep_scratch(root: Path, command=command_of) -> tuple:
    """Directories are named after their owner's pid. Remove those whose owner is gone; a recycled pid must also be a render_film to count as live."""
    removed, live = [], []
    if not root.is_dir():
        return removed, live
    for d in sorted(root.iterdir()):
        if not d.name.isdigit() or int(d.name) == os.getpid():
            continue
        if "render_film" in command(int(d.name)):
            live.append(int(d.name))
        else:
            kill_by_path(d)  # its browser can outlive a render_film that was killed outright
            shutil.rmtree(d, ignore_errors=True)
            removed.append(d)
    return removed, live


def sweep_temp_films(renders: Path, command=command_of) -> list:
    """Films a killed render left under a temporary name. The name holds the owner's pid, and owners are judged as in sweep_scratch. This runs at startup, so a file with this process's own pid has a recycled owner."""
    removed = []
    if not renders.is_dir():
        return removed
    for film in sorted(renders.glob("*.mp4")):
        owner = TEMP_FILM.search(film.name)
        if owner and (int(owner.group(1)) == os.getpid() or "render_film" not in command(int(owner.group(1)))):
            film.unlink(missing_ok=True)
            removed.append(film)
    return removed


def take_render_lock(path: Path):
    """The open lock file, or None when another process holds it. flock makes the check and the claim one step, which looking for a live pid cannot, and the kernel
    drops it however this process dies. The handle must stay open for the whole run. Children do not inherit it, so a Chrome left behind cannot keep the lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    detach_links(path)  # the pid below would go into whatever a link points at
    handle = open(path, "a+", encoding="ascii")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.truncate(0)
    handle.write(f"{os.getpid()}\n")
    handle.flush()
    return handle


def kill_by_path(directory: Path) -> None:
    """Remotion starts Chrome detached, so stopping the process group misses it. Its command line names our private temp directory, so it can be found exactly.
    The slash keeps the directory of pid 123 from matching that of pid 1234."""
    needle = f"{directory}/"
    me = os.getpid()
    for line in ps("-axo", "pid=,command=").splitlines():
        pid, _, command = line.strip().partition(" ")
        if needle in command and pid.isdigit() and int(pid) != me:
            try:
                os.kill(int(pid), signal.SIGKILL)
            except OSError:
                pass


class Scratch:
    """<root>/<pid> for the whole run: Remotion's TMPDIR, and also how a run under --allow-parallel, which may not hold the lock, shows that it is still working."""

    def __init__(self, root: Path):
        self.dir = root / str(os.getpid())

    def __enter__(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        return self

    def clear(self) -> None:
        """Between films, so that one film's bundle and assets do not count against the next one's disk check."""
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True, exist_ok=True)

    def __exit__(self, *exc):
        kill_by_path(self.dir)
        shutil.rmtree(self.dir, ignore_errors=True)


# ---------- running things ----------
def stop_process(proc: subprocess.Popen) -> None:
    for sig, grace in zip((signal.SIGINT, signal.SIGTERM), STOP_GRACE_S):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            return
        try:
            proc.wait(grace)
            return
        except subprocess.TimeoutExpired:
            pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    proc.wait()


def run(cmd, cwd=None, env=None) -> None:
    # Its own session, so that a signal to this script stops the child by way of stop_process and never leaves it running on its own.
    proc = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=env, start_new_session=True)
    try:
        code = proc.wait()
    except BaseException:
        stop_process(proc)
        raise
    if code:
        raise RenderFailed(f"exit status {code}: {' '.join(str(c) for c in cmd)[:200]}")


def ffprobe_json(path: Path, entries: str) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode:
        raise RenderFailed(f"ffprobe failed on {path}: {r.stderr[-400:]}")
    return json.loads(r.stdout)


def duration_of(path: Path) -> float:
    return float(ffprobe_json(path, "format=duration")["format"]["duration"])


def media_info(path: Path) -> dict:
    info = ffprobe_json(path, "format=duration:stream=codec_type,codec_name,width,height,nb_frames,sample_rate,channels,duration")
    video = next((s for s in info["streams"] if s.get("codec_type") == "video"), {})
    audio = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    return {"width": video.get("width"), "height": video.get("height"), "frames": int(video.get("nb_frames", 0)),
            "duration": float(info["format"]["duration"]), "audio": audio}


def output_errors(info: dict, frames: int, width: int, height: int) -> list:
    errs = []
    if (info["width"], info["height"]) != (width, height):
        errs.append(f"size {info['width']}x{info['height']}, expected {width}x{height}")
    if info["frames"] != frames:
        errs.append(f"{info['frames']} frames, the timeline has {frames}")
    if not info["audio"]:
        errs.append("no audio stream")
    return errs


def keyframes(path: Path, fps: int) -> list:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffprobe failed on {path}: {r.stderr[-400:]}")
    return [round(float(line.split(",")[0]) * fps) for line in r.stdout.splitlines() if line.strip()]


# ---------- the film ----------
def load_timeline(project, name: str) -> dict:
    file = project.timelines / f"{name}.json"
    if not file.is_file():
        have = sorted(p.stem for p in project.timelines.glob("*.json"))
        raise SystemExit(f"no timeline '{name}' in {project.timelines}; it has {have}. Run build_cut.py or build_clips.py first.")
    tl = json.loads(file.read_text(encoding="utf-8"))
    if tl["version"] != project.version:
        print(f"note: {name}: the timeline says {tl['version']} and project.json says {project.version}; files are named after the timeline")
    return tl


def check_length(track: Path, tl: dict) -> None:
    wanted = tl["durationInFrames"] / tl["fps"]
    got = duration_of(track)
    if abs(got - wanted) > MIX_TOLERANCE_S:
        raise RenderFailed(f"{track} is {got:.3f} s and the timeline is {wanted:.3f} s: it is from another cut, so rebuild it")


def check_voice_sidecar(mix: Path, voice: Path) -> None:
    """A mix can have the right length and still hold other words, because a replaced line can run just as long. The sidecar names the voice list that went into it."""
    sidecar = mix.parent / "voice.sha256"
    if not sidecar.is_file():
        print(f"WARN {sidecar} not found: only the length of this mix was compared with the cut, not its voice list", flush=True)
        return
    recorded = sidecar.read_text(encoding="utf-8").split()
    if not recorded or not voice.is_file() or recorded[0] != sha256_of(voice):
        raise RenderFailed(f"{mix} was mixed from another {voice.name}: the lines changed after the mix was made, so redo it with build_clips.py or main_music.py")


def approved_mix(project, name: str, tl: dict) -> Path:
    tag = project.tag(name, tl["version"])
    mix = project.path("audio") / f"mix-{tag}" / "final-mix.wav"
    if not mix.is_file():
        raise RenderFailed(f"approved mix not found: {mix}. Run build_clips.py or main_music.py; this script does not use Remotion's own audio. "
                           "--mode review --dialogue-only shows the structure before there is any music.")
    check_length(mix, tl)
    check_voice_sidecar(mix, project.path("audio") / f"voice-{tag}.json")
    return mix


def dialogue_track(project, name: str, tl: dict) -> Path:
    wav = project.path("audio") / f"dialogue-{project.tag(name, tl['version'])}.wav"
    if not wav.is_file():
        raise RenderFailed(f"dialogue track not found: {wav}. build_cut.py writes it with the timeline.")
    check_length(wav, tl)
    return wav


def require_real_series(project) -> None:
    series = project.get("brand.series") or ""
    if series.startswith(PLACEHOLDER_PREFIX):
        raise SystemExit(f"project.json: brand.series is still the template's placeholder ({series}), and it goes into the final's title and artist. Write the real name first.")


def film_title(project, name: str) -> str:
    brand = project.get("brand", {}) or {}
    if not brand.get("series"):
        raise SystemExit("project.json: brand.series is required: it goes into the final's title and artist")
    if name == "main":
        return " ".join(x for x in (brand["series"], brand.get("issue")) if x)
    return f"{brand['series']} · {project.clip_label(name)}"


def film_artist(project) -> str:
    return project.get("brand.artist") or project.get("brand.series")


def render_picture(project, name: str, video: Path, flags: list, scratch: Scratch) -> None:
    binary = project.path("remotion") / "node_modules" / ".bin" / "remotion"
    if not binary.exists():
        raise SystemExit(f"{binary} not found: run npm install in {binary.parents[2]}, or setup_project.py --node-modules PATH")
    video.parent.mkdir(parents=True, exist_ok=True)
    part = video.with_name(f"{video.stem}.{os.getpid()}.part.mp4")  # never a finished-looking name, because --reuse-video trusts <stem>-video.mp4
    try:
        run([binary, "render", "src/index.ts", composition_id(name), part, *flags],
            cwd=project.path("remotion"), env={**os.environ, "TMPDIR": str(scratch.dir)})
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        scratch.clear()
    os.replace(part, video)


def ensure_picture(project, a, name: str, tl: dict, video: Path, mode: str, scratch: Scratch) -> None:
    if a.reuse_video and video.is_file():
        timeline = project.timelines / f"{name}.json"
        if video.stat().st_mtime < timeline.stat().st_mtime:
            raise RenderFailed(f"{video} is older than {timeline}, so it shows another cut; leave out --reuse-video")
        print(f"reusing {video}", flush=True)
        return
    concurrency = concurrency_for(project, mode, a.concurrency)
    print(f"rendering {name}: {composition_id(name)}, {tl['durationInFrames']} frames, {concurrency} concurrent", flush=True)
    render_picture(project, name, video, remotion_flags(project, mode, concurrency, a.log), scratch)


def mux_checked(args: list, out: Path, frames: int, width: int, height: int) -> dict:
    """The check runs on a temporary name, so a mux that came out wrong never takes the film's name and a film already there survives it."""
    tmp = out.with_name(f"{out.stem}.{os.getpid()}.tmp.mp4")
    try:
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args, tmp])
        info = check_output(tmp, frames, width, height)
        os.replace(tmp, out)
        return info
    finally:
        tmp.unlink(missing_ok=True)


def pick_aac(encoders: str) -> str:
    """From `ffmpeg -encoders`: AudioToolbox's AAC when it is listed, ffmpeg's own otherwise."""
    return "aac_at" if re.search(r"^\s*A\S*\s+aac_at\s", encoders, re.M) else "aac"


@functools.lru_cache(maxsize=None)
def aac_encoder() -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    return pick_aac(r.stdout)


def true_peak(path: Path) -> tuple:
    """(dBTP, second) of the loudest true peak in the first audio track. ebur128 reports a running maximum per 100 ms block, so the second is the start of the block where it last rose."""
    chain = f"volume={PEAK_LIFT_DB}dB:precision=double,ebur128=peak=true:metadata=1:framelog=quiet,ametadata=mode=print:file=-"
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0", "-af", chain, "-f", "null", "-"], capture_output=True, text=True)
    if r.returncode:
        raise RenderFailed(f"cannot measure the true peak of {path}: {r.stderr[-400:]}")
    peak, at, t = 0.0, 0.0, 0.0
    for line in r.stdout.splitlines():
        if line.startswith("frame:"):
            t = float(line.rpartition("pts_time:")[2])
        elif line.startswith("lavfi.r128.true_peaks_ch"):
            value = float(line.partition("=")[2])
            if value > peak:
                peak, at = value, t
    return (20 * math.log10(peak) - PEAK_LIFT_DB if peak > 0 else -math.inf), at


def check_true_peak(out: Path) -> str:
    """A line for the log, or RenderFailed when the encoded film is over the ceiling: an AAC encode can overshoot a master that was under it."""
    db, at = true_peak(out)
    if db > TRUE_PEAK_CEILING:
        raise RenderFailed(f"{out.name}: true peak {db:.2f} dBTP at {at:.2f} s, over the {TRUE_PEAK_CEILING:g} dBTP ceiling, encoded with {aac_encoder()}. "
                           f"Measure the mix the same way: if it is under, the encoder overshot (ffmpeg's aac at 256k went 2.4 dB over one master, aac_at 0.2), "
                           f"so encode where aac_at is available or master with more headroom, then run again with --reuse-video")
    return f"true peak {db:.2f} dBTP at {at:.2f} s ({aac_encoder()}), within {TRUE_PEAK_CEILING:g} dBTP"


def mux_review(video: Path, sound: Path, out: Path, frames: int, width: int, height: int) -> dict:
    # No -shortest: a sound track 40 ms short would take the film's last frames with it.
    return mux_checked(["-i", video, "-i", sound, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", aac_encoder(), "-b:a", "160k",
                        "-map_metadata", "-1", "-movflags", "+faststart"], out, frames, width, height)


def mux_final(project, name: str, video: Path, mix: Path, out: Path, tl: dict) -> dict:
    return mux_checked(["-i", video, "-i", mix, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-bsf:v", COLOR_BSF,
                        "-c:a", aac_encoder(), "-b:a", "256k", "-ar", "48000", "-map_metadata", "-1", "-metadata", f"title={film_title(project, name)}",
                        "-metadata", f"artist={film_artist(project)}", "-movflags", "+faststart"], out, tl["durationInFrames"], tl["width"], tl["height"])


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_report(project, out: Path, name: str | None = None, version: str | None = None) -> Path:
    """What the report quotes, so that its numbers come from this file. The SHA-256 is what package_deliverables.py compares, so this runs only after every scan has passed.
    The timeline and mix hashes say which cut and which sound this film is: file times cannot, because rebuilding an unchanged timeline rewrites it with the same bytes."""
    probe = ffprobe_json(out, "format=duration,bit_rate:stream=codec_type,codec_name,profile,level,width,height,r_frame_rate,bit_rate,"
                              "color_primaries,color_transfer,color_space,sample_rate,channels")
    fields = {"file": str(out), "bytes": out.stat().st_size, "sha256": sha256_of(out), "probe": probe}
    if name:
        timeline = project.timelines / f"{name}.json"
        mix = project.path("audio") / f"mix-{project.tag(name, version)}" / "final-mix.wav"
        if timeline.is_file():
            fields["timeline_sha256"] = sha256_of(timeline)
        if mix.is_file():
            fields["mix_sha256"] = sha256_of(mix)
    report = project.path("qc") / f"probe-{out.stem}.json"
    with replacing(report) as tmp:
        tmp.write_text(json.dumps(fields, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def qc_preflight(project) -> Path:
    """What the scans need, checked before a render that takes 20 minutes rather than after it. Returns glitch_scan.py. privacy_scan.py imports OpenCV at the top, so importing it checks that too."""
    glitch = project.imc_script("glitch_scan.py")
    if not (project.path("bin") / "textscan").is_file() and not shutil.which("swiftc"):
        raise SystemExit("text_scan.py needs swiftc to build its Vision tool, and it is not on PATH. Install the Xcode command line tools.")
    try:
        from privacy_scan import edge_rule
    except ImportError as e:
        raise SystemExit(f"privacy_scan.py cannot run in {sys.executable}: {e}. Install opencv-python and numpy there, or run this with the interpreter that has them.")
    if not edge_rule(str(project.file)):
        print("note: privacy.edge_scan is not configured, so the edge colour scan will be skipped: say so in the report", flush=True)
    return glitch


def verify_final(project, name: str, tl: dict, out: Path, glitch: Path) -> Path:
    """Every check on a film at its official name. Any failure or signal takes it off that name: package_deliverables.py only looks there, so it cannot ship one that did not pass."""
    qc = project.path("qc")
    qc.mkdir(parents=True, exist_ok=True)
    parked = unverified_path(out)
    try:
        check_output(out, tl["durationInFrames"], tl["width"], tl["height"])
        print(f"{name}: {check_true_peak(out)}", flush=True)
        run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", out, "-f", "null", "-"])
        detach_links(qc / f"glitch-{out.stem}.json", qc / f"glitch-{out.stem}")  # it writes these names itself
        run([project.python, "-B", glitch, out, "--qc-dir", qc])
        run([project.python, "-B", project.script("privacy_scan.py"), out, qc / f"privacy-{name}", "--project", project.file])
        run([project.python, "-B", project.script("text_scan.py"), out, qc / f"text-{name}", "--timeline", name, "--project", project.file])
        report = write_report(project, out, name, tl["version"])
    except BaseException:
        os.replace(out, parked)
        print(f"{name}: the checks did not finish, so the film is now {parked}. It will not be packaged. Fix the cause, then --mode rescan {name}, or --mode final {name} --reuse-video.", flush=True)
        raise
    parked.unlink(missing_ok=True)
    return report


def announce_final(project, name: str, out: Path, report: Path) -> None:
    qc = project.path("qc")
    print(f"RENDERED {name}: {out}; report {report}", flush=True)
    print(f"next: read every contact sheet and edge sheet in {qc / f'privacy-{name}'}, every strip in {qc / f'glitch-{out.stem}'} and the words in {qc / f'text-{name}' / 'text.json'}. The detectors only pick frames.", flush=True)
    print(f'next: run lov-video-studio\'s audio_qc.py --input "{out}"', flush=True)


def check_output(out: Path, frames: int, width: int, height: int) -> dict:
    info = media_info(out)
    errs = output_errors(info, frames, width, height)
    if errs:
        raise RenderFailed(f"{out}: " + "; ".join(errs))
    return info


def phone_limit_mb(project) -> float:
    return float(project.get("delivery.phone_mb", PHONE_MB))


def phone_line(project, path: Path, packaged: bool = True) -> str:
    mb = path.stat().st_size / 1e6
    limit = phone_limit_mb(project)
    if mb <= limit:
        return f"{mb:.1f} MB, within the {limit:g} MB phone limit"
    remedy = "package_deliverables.py makes the phone copy" if packaged else "package_deliverables.py does not take a -nomusic film, so send this one another way"
    return f"{mb:.1f} MB, OVER the {limit:g} MB phone limit: {remedy}"


def render_review(project, a, name: str, floor: float, scratch: Scratch) -> None:
    tl = load_timeline(project, name)
    sound = dialogue_track(project, name, tl) if a.dialogue_only else approved_mix(project, name, tl)
    disk_gate(project, floor)
    stem = output_stem(project, name, tl["version"], "review", a.dialogue_only)
    renders = project.path("renders")
    video, out = renders / f"{stem}-video.mp4", renders / f"{stem}.mp4"
    ensure_picture(project, a, name, tl, video, "review", scratch)
    scale = project.get("delivery.review_scale", 0.5)
    info = mux_review(video, sound, out, tl["durationInFrames"], round(tl["width"] * scale), round(tl["height"] * scale))
    parked = unverified_path(out)
    if not a.dialogue_only:
        try:
            print(f"{name}: {check_true_peak(out)}", flush=True)
        except BaseException:
            os.replace(out, parked)
            print(f"{name}: the review is now {parked}, which package_deliverables.py does not take. Fix the cause, then --mode review {name} --reuse-video.", flush=True)
            raise
    parked.unlink(missing_ok=True)
    video.unlink()
    print(f"RENDERED {name}: {out}, {info['width']}x{info['height']}, {info['duration']:.2f} s, {phone_line(project, out, not a.dialogue_only)}", flush=True)


def render_final(project, a, name: str, floor: float, scratch: Scratch) -> None:
    tl = load_timeline(project, name)
    glitch = qc_preflight(project)
    require_real_series(project)
    film_title(project, name)
    mix = approved_mix(project, name, tl)
    disk_gate(project, floor)
    stem = output_stem(project, name, tl["version"], "final")
    renders = project.path("renders")
    video, out = renders / f"{stem}-video.mp4", renders / f"{stem}.mp4"
    ensure_picture(project, a, name, tl, video, "final", scratch)
    mux_final(project, name, video, mix, out, tl)
    report = verify_final(project, name, tl, out, glitch)
    video.unlink()
    announce_final(project, name, out, report)


def render_rescan(project, a, name: str, floor: float, scratch: Scratch) -> None:
    """Nothing is rendered, so there is no disk check and no brand check: this judges a film that already exists."""
    tl = load_timeline(project, name)
    glitch = qc_preflight(project)
    out = project.path("renders") / f"{output_stem(project, name, tl['version'], 'final')}.mp4"
    parked = unverified_path(out)
    if not out.is_file() and parked.is_file():
        print(f"{out.name} is not there, so checking {parked.name} again", flush=True)
        os.replace(parked, out)
    if not out.is_file():
        raise RenderFailed(f"no final to scan: {out}. Run --mode final first.")
    announce_final(project, name, out, verify_final(project, name, tl, out, glitch))


def require_same_cut(project, name: str, tl: dict, final: Path) -> None:
    """A splice keeps the final's audio and every frame outside the patch, so it can only be right when the timeline and the mix still describe that film."""
    info = media_info(final)
    if info["frames"] != tl["durationInFrames"]:
        raise SystemExit(f"{final.name} has {info['frames']} frames and the timeline has {tl['durationInFrames']}: the cut changed, so render a new final instead of a patch")
    mix = approved_mix(project, name, tl)
    got, wanted = float((info["audio"] or {}).get("duration", 0)), duration_of(mix)
    if abs(got - wanted) > MIX_TOLERANCE_S:
        raise SystemExit(f"the audio of {final.name} is {got:.3f} s and {mix} is {wanted:.3f} s: the sound changed, and a splice keeps the final's. Render a new final instead of a patch")
    report = project.path("qc") / f"probe-{final.stem}.json"
    recorded = json.loads(report.read_text(encoding="utf-8")).get("mix_sha256") if report.is_file() else None
    if recorded and recorded != sha256_of(mix):
        raise SystemExit(f"{mix} is not the mix {final.name} was made with: the sound changed, and a splice keeps the final's. Render a new final instead of a patch")
    if not recorded and mix.stat().st_mtime > final.stat().st_mtime:
        print(f"WARN {mix} is newer than {final.name}: if the sound changed, a splice keeps the old one, so render a new final instead", flush=True)


def render_patch(project, a, name: str, k1: int, k2: int, floor: float, scratch: Scratch) -> None:
    tl = load_timeline(project, name)
    frames = tl["durationInFrames"]
    if not 0 <= k1 < k2 <= frames:
        raise SystemExit(f"--mode patch: need 0 <= K1 < K2 <= {frames}, got {k1} {k2}")
    official = project.path("renders") / f"{output_stem(project, name, tl['version'], 'final')}.mp4"
    final = Path(a.final).resolve() if a.final else official
    if not final.is_file():
        raise SystemExit(f"final not found: {final}. A patch is spliced into a finished film; pass it with --final")
    require_same_cut(project, name, tl, final)
    keys = keyframes(final, tl["fps"])
    if k1 not in keys or (k2 != frames and k2 not in keys):
        raise SystemExit(f"K1 and K2 must be keyframes of {final.name} (K2 may also be {frames}, the end of the film): {k1} {k2}. Keyframes nearby: {[k for k in keys if k1 - 150 < k < k2 + 150]}")
    disk_gate(project, floor)
    renders = project.path("renders")
    out = renders / f"patch-{tl['version']}-{name}-{k1}-{k2}.mp4"
    flags = remotion_flags(project, "patch", concurrency_for(project, "patch", a.concurrency), a.log) + [f"--frames={k1}-{k2 - 1}"]
    print(f"rendering {name} frames {k1} to {k2 - 1}", flush=True)
    render_picture(project, name, out, flags, scratch)
    print(f"RENDERED patch: {out}, {k2 - k1} frames", flush=True)
    python = str(project.python)
    print("next: " + shlex.join([python, "-B", str(project.script("splice_patch.py")), str(final), str(out), str(k1), str(k2)]), flush=True)
    if final == official:
        print("next, after the splice: the scans have not seen the new frames, and package_deliverables.py stops until they have: "
              + shlex.join([python, "-B", str(project.script("render_film.py")), "--mode", "rescan", name, "--project", str(project.file)]), flush=True)
    else:
        print(f"note: package_deliverables.py only takes {official.name}, and --mode rescan only scans that name", flush=True)


def report_failure(project, name: str, error: Exception) -> None:
    free = shutil.disk_usage(nearest_existing(project.path("renders"))).free / GIB
    print(f"FAILED {name}: {error}\n  {free:.1f} GiB free now. A render short of disk can fail with 'Failed to fetch' or 'Request closed'.", flush=True)


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("--mode", choices=("review", "final", "rescan", "patch"), required=True)
    ap.add_argument("names", nargs="*", metavar="NAME", help="timeline names, or for patch [NAME] K1 K2")
    ap.add_argument("--dialogue-only", action="store_true", help="review only: use the dialogue track, not the mix; the output's name gains -nomusic and it is not packaged")
    ap.add_argument("--concurrency", type=int, help="Remotion concurrency (default: render.concurrency, then 4 for review and CPU cores minus 3 otherwise)")
    ap.add_argument("--min-free-gib", type=float, help=f"disk floor (default: render.min_free_gib, then {MIN_FREE_GIB:g})")
    ap.add_argument("--final", help="patch only: the finished film the patch goes into")
    ap.add_argument("--reuse-video", action="store_true", help="review and final: use <stem>-video.mp4 left by a failed mux or scan instead of rendering again")
    ap.add_argument("--allow-parallel", action="store_true", help="run even though another render_film is working on this project")
    ap.add_argument("--log", choices=("error", "info"), default="error",
                    help="Remotion's log level. info prints one 'Rendered N/M' line per frame: send it to a file and read the last line to report progress")
    a = ap.parse_args()
    if not a.names and a.mode != "patch":
        ap.error("name at least one timeline, such as main")
    if a.dialogue_only and a.mode != "review":
        ap.error("--dialogue-only is for --mode review: a final always carries the approved mix")
    if a.final and a.mode != "patch":
        ap.error("--final is for --mode patch")
    project = load_project(a.project)
    floor = a.min_free_gib if a.min_free_gib is not None else float(project.get("render.min_free_gib", MIN_FREE_GIB))

    lock_file = project.path("cache") / "render.lock"
    lock = take_render_lock(lock_file)  # stays open until this process ends
    if lock is None and not a.allow_parallel:
        raise SystemExit(f"another render_film is working on this project (pid {lock_file.read_text(encoding='ascii').strip()}). One at a time is faster; wait for it, or pass --allow-parallel.")
    removed, live = sweep_scratch(scratch_root(project))
    for d in removed:
        print(f"removed temp files of an aborted render: {d}")
    if live and not a.allow_parallel:
        raise SystemExit(f"another render_film is working on this project (pid {live[0]}). One at a time is faster; wait for it, or pass --allow-parallel.")
    for film in sweep_temp_films(project.path("renders")):
        print(f"removed a film an aborted render left unfinished: {film}")

    def on_signal(signum, _frame):
        raise Aborted(signal.Signals(signum).name)

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)

    failed = []
    t0 = time.time()
    with Scratch(scratch_root(project)) as scratch:
        try:
            if a.mode == "patch":
                name, k1, k2 = parse_patch(a.names)
                validate_key(name)
                try:
                    render_patch(project, a, name, k1, k2, floor, scratch)
                except RenderFailed as e:
                    report_failure(project, name, e)
                    failed.append(name)
            else:
                work = {"review": render_review, "final": render_final, "rescan": render_rescan}[a.mode]
                for name in a.names:
                    validate_key(name)
                    try:
                        work(project, a, name, floor, scratch)
                    except RenderFailed as e:
                        report_failure(project, name, e)
                        failed.append(name)
        except Aborted as e:
            print(f"aborted by {e}: stopped the render and removed its temp files", flush=True)
            sys.exit(130)
    print(f"done in {time.time() - t0:.0f} s" + (f"; failed: {failed}" if failed else ""), flush=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
