#!/usr/bin/env python3
"""Load and validate project.json, the one configuration file every script in this Skill reads.

Run directly to validate a project and print its resolved paths:

  "$PY" scripts/project_config.py [--project project.json]

Resolution order for the file: --project, then $GROUP_FILM_PROJECT, then the nearest
project.json walking up from the current directory. Relative paths in the file resolve
against the directory that holds it, so a project can be moved as a whole.

The Skill source holds no project values. Series names, sources, banned terms, tracks and
per-person constraints all live in the project's own project.json, which is never committed
with the Skill.
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = "lovstudio/group-interview-project/v1"
KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
TOOLS_DIR = SKILL_DIR / "assets" / "tools"

DEFAULT_PATHS = {
    "sources": ".",
    "cache": "work/cache",
    "windows": "work/cache/win",
    "photos": "work/cache/photos-hq",
    "audio_cache": "work/cache/audio",
    "asr": "work/cache/asr",
    "faces": "work/cache/faces",
    "frames": "work/cache/frames",
    "covers": "work/cache/covers",
    "bin": "work/cache/bin",
    "audio": "work/audio",
    "music": "work/music",
    "qc": "work/qc",
    "project": "work/project",
    "clips": "work/project/clips",
    "remotion": "work/remotion",
    "renders": "work/renders",
    "deliverables": "deliverables",
    "ledger": "ledger",
}
DEFAULT_VOICE_CHAIN = (
    "highpass=f=75:poles=2,afftdn=nr=6:nf=-58:tn=1,"
    "equalizer=f=300:t=q:w=1.2:g=-1.5,equalizer=f=3500:t=q:w=1.0:g=1.5,deesser=i=0.3,"
    "acompressor=threshold=-26dB:ratio=2.5:attack=8:release=150:makeup=2"
)
DEFAULT_ASR_MODELS = {
    "v3": "mlx-community/whisper-large-v3-mlx",
    "turbo": "mlx-community/whisper-large-v3-turbo",
}


class Project:
    """A validated project.json. Paths come back absolute; missing keys fall back to defaults."""

    def __init__(self, file: Path, data: dict):
        self.file = file
        self.root = file.parent
        self.data = data
        self.version = data["version"]
        target = data.get("target", {})
        self.fps = int(target.get("fps", 30))
        self.sr = int(target.get("sample_rate", 48000))
        self.width = int(target.get("width", 1080))
        self.height = int(target.get("height", 1920))
        self.spf = self.sr // self.fps
        self.language = data.get("language", "zh")
        self.voice_chain = data.get("voice_chain") or DEFAULT_VOICE_CHAIN
        self.scripts_dir = SCRIPTS_DIR
        self.python = sys.executable  # one interpreter for all scripts, including short-window ASR

    def get(self, dotted: str, default=None):
        cur = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def path(self, key: str) -> Path:
        """paths.<key> as an absolute path. Unknown keys raise so that typos fail loudly."""
        paths = self.data.get("paths", {})
        if key in paths:
            rel = paths[key]
        elif key in DEFAULT_PATHS:
            rel = DEFAULT_PATHS[key]
        else:
            raise SystemExit(f"project.json: unknown path key '{key}'")
        p = Path(os.path.expandvars(os.path.expanduser(rel)))
        return p if p.is_absolute() else self.root / p

    def file_at(self, dotted: str, default: str | None = None) -> Path | None:
        """A file named by a dotted config key, resolved against the project root."""
        rel = self.get(dotted, default)
        if rel is None:
            return None
        p = Path(os.path.expandvars(os.path.expanduser(rel)))
        return p if p.is_absolute() else self.root / p

    @property
    def public(self) -> Path:
        return self.path("remotion") / "public"

    @property
    def timelines(self) -> Path:
        return self.path("remotion") / "src" / "timelines"

    @property
    def sources(self) -> dict:
        return self.data.get("sources", {})

    def source_names(self) -> list:
        """Source keys in the author's order (sources.<name>.order, then name)."""
        return sorted(self.sources, key=lambda k: (self.sources[k].get("order", 1 << 30), k))

    def source_file(self, name: str) -> Path:
        if name not in self.sources:
            raise SystemExit(f"project.json: source '{name}' is not listed under sources")
        return self.path("sources") / self.sources[name]["file"]

    def voice_wav(self, name: str) -> Path:
        return self.path("audio_cache") / f"{name}.voice.wav"

    def wav_48k(self, name: str) -> Path:
        return self.path("audio_cache") / f"{name}.48k.wav"

    def wav_16k(self, name: str) -> Path:
        return self.path("audio_cache") / f"{name}.16k.wav"

    def tag(self, name: str, version: str | None = None) -> str:
        return f"{version or self.version}-{name}"

    def asr_model(self, alias: str) -> str:
        """A local directory for a model alias when the model is on disk, else its Hugging Face repo. The alias is part of ASR cache keys."""
        models = {**DEFAULT_ASR_MODELS, **self.get("asr.models", {})}
        if alias not in models:
            raise SystemExit(f"project.json: asr.models has no '{alias}'")
        value = os.path.expandvars(os.path.expanduser(models[alias]))
        snapshot = None if Path(value).exists() else _cached_snapshot(value)
        return str(snapshot) if snapshot else value

    def clip_keys(self) -> list:
        return list(self.get("clips", {}) or {})

    def clip_label(self, key: str) -> str:
        return (self.get("clips", {}) or {}).get(key, {}).get("label", key)

    def media_creator_dir(self) -> Path:
        return _sibling("MEDIA_CREATOR_DIR", self.get("runtime.media_creator_dir"), "lov-video-studio")

    def logo_sting_dir(self) -> Path:
        return _sibling("LOGO_STING_DIR", self.get("runtime.logo_sting_dir"), "lov-logo-sting")

    def interview_dir(self) -> Path:
        return _sibling("INTERVIEW_MEDIA_CREATOR_DIR", self.get("runtime.interview_creator_dir"), "lov-interview-media-creator")

    def mc_script(self, name: str) -> Path:
        return _existing(self.media_creator_dir() / "scripts" / name, "lov-video-studio", "MEDIA_CREATOR_DIR")

    def imc_script(self, name: str) -> Path:
        return _existing(self.interview_dir() / "scripts" / name, "lov-interview-media-creator", "INTERVIEW_MEDIA_CREATOR_DIR")

    def script(self, name: str) -> Path:
        """A script in this Skill, for subprocess calls."""
        return _existing(self.scripts_dir / name, "this Skill", "SKILL_DIR")

    def tool(self, name: str) -> Path:
        """A Swift helper compiled from assets/tools on first use and cached in paths.bin (never shipped as a binary)."""
        src = TOOLS_DIR / f"{name}.swift"
        if not src.is_file():
            raise SystemExit(f"missing helper source: assets/tools/{name}.swift")
        out = self.path("bin") / name
        if not out.is_file() or out.stat().st_mtime < src.stat().st_mtime:
            out.parent.mkdir(parents=True, exist_ok=True)
            with replacing(out) as tmp:  # two builds starting at once must never run a half-written binary
                r = subprocess.run(["swiftc", "-O", str(src), "-o", str(tmp)], capture_output=True, text=True)
                if r.returncode:
                    raise SystemExit(f"swiftc failed for {name}:\n{r.stderr[-1500:]}")
        return out

    def score_mix(self, voice: Path, cues: Path, tracks: Path, mix_dir: Path) -> None:
        """lov-video-studio's score_mix.py, whose files all land in mix_dir at the end or not at all, and then voice.sha256, which names the voice list that went in.
        render_film.py reads it because a recut of the same length holds other words. It goes last: a run killed in between leaves a sidecar that stops the render, never one that vouches for an old mix."""
        if not Path(voice).is_file():
            raise SystemExit(f"voice list not found: {voice} (run build_cut.py first)")
        digest = file_sha256(voice)
        with replacing_dir(mix_dir) as tmp:
            cmd = [self.python, str(self.mc_script("score_mix.py")), "--voice", str(voice), "--cues", str(cues), "--tracks", str(tracks), "--out-dir", str(tmp), "--stems"]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode:
                raise SystemExit(f"FAILED {' '.join(cmd)[:200]}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
            report = tmp / "mix-report.json"
            if report.is_file():  # it records where the mix went, and so far that is the temporary folder
                as_json = lambda folder: json.dumps(str(folder), ensure_ascii=False)[1:-1]  # noqa: E731
                report.write_text(report.read_text(encoding="utf-8").replace(as_json(tmp), as_json(mix_dir)), encoding="utf-8")
        write_text(Path(mix_dir) / "voice.sha256", digest + "\n")

    def write_preview(self, mix: Path, tag: str) -> Path:
        """The approved mix as AAC under public/, which Studio plays. public/ gets cloned and linked between projects, so this goes through a temporary name too."""
        preview = self.public / "audio" / f"preview-{tag}.m4a"
        with replacing(preview) as tmp:
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(mix), "-c:a", "aac", "-b:a", "256k", str(tmp)], capture_output=True, text=True)
            if r.returncode:
                raise SystemExit(f"cannot write {preview}:\n{r.stderr[-800:]}")
        return preview


@contextlib.contextmanager
def replacing(path: Path):
    """Yield a temporary name beside path, then replace path with it. A cache entry may be a link into another project, and writing to it
    directly (ffmpeg -y, write_text) goes through the link and changes that project's file; replacing the directory entry cannot."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.tmp{path.suffix}")
    try:
        yield tmp
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_text(path: Path, text: str) -> None:
    """UTF-8 text through replacing()."""
    with replacing(path) as tmp:
        tmp.write_text(text, encoding="utf-8")


@contextlib.contextmanager
def replacing_dir(path: Path):
    """replacing() for a tool that fills a folder and takes no file names: it writes into a temporary folder beside path, and each file then replaces the one of that
    name. A folder that is itself a link becomes a real one first, or the files would land in the folder it points at. On an exception nothing in path has changed."""
    path = Path(path)
    _sweep_killed_runs(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        yield tmp
        if path.is_symlink():
            path.unlink()
        path.mkdir(exist_ok=True)
        for f in sorted(tmp.iterdir()):
            os.replace(f, path / f.name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _sweep_killed_runs(path: Path) -> None:
    """replacing_dir()'s folders from runs that were killed outright. Nothing else would ever remove them, and a mix's run to hundreds of MB."""
    for old in path.parent.glob(f".{glob.escape(path.name)}.*.tmp"):
        pid = old.name[len(path.name) + 2:-len(".tmp")]
        if not pid.isdigit():
            continue
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            shutil.rmtree(old, ignore_errors=True)
        except PermissionError:  # alive, and somebody else's
            pass


def detach_links(*paths) -> None:
    """For a tool that writes to fixed names in place and cannot be given a temporary one: a link there would be written through, so the link goes first, and never what it
    points at. A folder loses the links inside it."""
    for path in map(Path, paths):
        if path.is_symlink():
            path.unlink()
        elif path.is_dir():
            for entry in path.iterdir():
                if entry.is_symlink():
                    entry.unlink()


def run_with_report(cmd: list, report: Path) -> subprocess.CompletedProcess:
    """A tool whose last argument names its report, through a temporary name as in replacing(). A gate's report is read when the gate fails,
    so whatever the tool wrote lands whatever its exit status, and judging that status is left to the caller."""
    report = Path(report)
    report.parent.mkdir(parents=True, exist_ok=True)
    tmp = report.with_name(f".{report.stem}.{os.getpid()}.tmp{report.suffix}")
    try:
        r = subprocess.run([str(c) for c in (*cmd, tmp)], capture_output=True, text=True)
        if tmp.exists():
            os.replace(tmp, report)
        return r
    finally:
        tmp.unlink(missing_ok=True)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _cached_snapshot(repo: str) -> Path | None:
    """The complete snapshot of a Hugging Face repo in the local cache. Handing the loader a repo name costs an online check per process even for a
    cached model, and behind a SOCKS proxy without httpx's socks extra it raises ImportError, which HF_HUB_OFFLINE=1 does not prevent."""
    home = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")
    root = Path(os.environ.get("HF_HUB_CACHE") or Path(home) / "hub") / f"models--{repo.replace('/', '--')}"
    ref = root / "refs" / "main"
    candidates = [root / "snapshots" / ref.read_text(encoding="utf-8").strip()] if ref.is_file() else sorted((root / "snapshots").glob("*"))
    for snapshot in candidates:
        if (snapshot / "config.json").is_file() and any((snapshot / w).is_file() for w in ("weights.safetensors", "weights.npz")):
            return snapshot
    return None


def _sibling(env: str, configured, skill: str) -> Path:
    value = os.environ.get(env) or configured or str(Path.home() / ".agents" / "skills" / skill)
    return Path(os.path.expandvars(os.path.expanduser(value)))


def _existing(path: Path, owner: str, env: str) -> Path:
    if not path.is_file():
        raise SystemExit(f"missing {path.name}: expected in {owner} at {path.parent}. Install it, or set {env}.")
    return path


def validate_key(name: str) -> str:
    """Timeline names become TypeScript identifiers in timelines/index.ts, so they must be plain ASCII."""
    if not KEY_RE.match(name):
        raise SystemExit(f"invalid timeline key '{name}': use lowercase ASCII matching {KEY_RE.pattern}")
    return name


def _validate(data: dict, file: Path) -> None:
    if data.get("schema") != SCHEMA:
        raise SystemExit(f"{file}: schema must be {SCHEMA}")
    if not data.get("version"):
        raise SystemExit(f"{file}: version is required")
    if not isinstance(data.get("sources"), dict):
        raise SystemExit(f"{file}: sources must map each source name to its file")
    for name, src in data["sources"].items():
        if not isinstance(src, dict) or not src.get("file"):
            raise SystemExit(f"{file}: sources.{name}.file is required")
    target = data.get("target", {})
    if int(target.get("fps", 30)) != 30:
        raise SystemExit(f"{file}: target.fps must be 30 (the HDR reader, frame grid and splice tool all assume it)")
    if int(target.get("sample_rate", 48000)) != 48000:
        raise SystemExit(f"{file}: target.sample_rate must be 48000")
    for key in data.get("clips", {}) or {}:
        validate_key(key)


def find_project(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if not p.is_file():
            raise SystemExit(f"project file not found: {p}")
        return p
    env = os.environ.get("GROUP_FILM_PROJECT")
    if env:
        return find_project(env)
    cur = Path.cwd().resolve()
    for d in (cur, *cur.parents):
        if (d / "project.json").is_file():
            return d / "project.json"
    raise SystemExit("no project.json found: pass --project, set GROUP_FILM_PROJECT, or run scripts/setup_project.py")


def load_project(explicit: str | None = None) -> Project:
    file = find_project(explicit)
    data = json.loads(file.read_text(encoding="utf-8"))
    _validate(data, file)
    return Project(file, data)


def add_project_arg(ap: argparse.ArgumentParser) -> argparse.ArgumentParser:
    ap.add_argument("--project", help="path to project.json (default: $GROUP_FILM_PROJECT, then nearest project.json upward)")
    return ap


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    a = ap.parse_args()
    p = load_project(a.project)
    print(json.dumps({
        "file": str(p.file),
        "version": p.version,
        "target": [p.width, p.height, p.fps, p.sr],
        "sources": p.source_names(),
        "clips": p.clip_keys(),
        "paths": {k: str(p.path(k)) for k in DEFAULT_PATHS},
        "asr_models": {alias: p.asr_model(alias) for alias in {**DEFAULT_ASR_MODELS, **p.get("asr.models", {})}},
        "media_creator_dir": str(p.media_creator_dir()),
        "interview_dir": str(p.interview_dir()),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
