#!/usr/bin/env python3
"""Create or refresh a group-film project: project.json, the work directories and the Remotion starter.

  "$PY" scripts/setup_project.py --dir PROJECT_DIR --font-sans PATH --font-serif PATH --logo PATH [--node-modules PATH] [--force]
  "$PY" scripts/setup_project.py --project path/to/project.json

PROJECT_DIR can also be given as a plain argument. Without either, the project is $GROUP_FILM_PROJECT, then the current directory.

What it writes:

- project.json from assets/templates/project.example.json, only when the file does not exist. --force never touches it.
- Every directory under paths in project.json, except paths.sources, which has to exist already.
- assets/starter into paths.remotion. Timelines start as an empty table, which build_cut.py rewrites.
- src/BeatCard.tsx from lov-video-studio, and render-stills.mjs from lov-interview-media-creator (for pixel comparisons). These are
  not kept in this Skill, so a fix there reaches new projects.
- public/<theme.font_sans>, public/<theme.font_serif> and public/<theme.logo_white> from the three flags. No font or logo ships
  with this Skill. What is still missing, and where to get it, is listed at the end of the run.
- src/theme.json from project.json: brand, palette and asset paths for the film and the covers.

Running it again never replaces a file you changed. A file that differs is kept and listed, and --force replaces it after moving
the old one to <paths.cache>/setup-backup/. Two files are special: theme.json follows project.json unless it was edited by hand,
and src/timelines/index.ts belongs to build_cut.py once a timeline exists.

--node-modules links an existing node_modules with the same Remotion version (saves about 500 MB). The link is not read-only:
Remotion writes its webpack cache and browser download inside that directory. Without the flag, run npm install in paths.remotion.

Keep real files under public/, or APFS clones. Remotion's render server answers 404 for a path whose last component is a symlink, so
linked mezzanines fail at render time. The cloned render scripts bundle with symlinkPublicDir, so public/ is not copied per bundle.
"""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True  # importing project_config must not leave __pycache__ in the Skill directory
from project_config import DEFAULT_PATHS, SKILL_DIR, load_project  # noqa: E402

STARTER = SKILL_DIR / "assets" / "starter"
TEMPLATE = SKILL_DIR / "assets" / "templates" / "project.example.json"
TIMELINE_INDEX = Path("src/timelines/index.ts")
INTERVIEW_RENDER_FILES = ("render-stills.mjs",)  # for pixel comparisons of Film.tsx; render_film.py runs the renders
PUBLIC_DIRS = ("audio", "brand", "cover", "fonts", "photos", "win")
DEFAULT_PALETTE = {"paper": "#F6EFE2", "ink": "#1F1A14", "ember": "#FF8A2A", "logo": "#D97757", "stamp": "#F0612A", "issue": "#B8401E"}
HASH_KEY = "_generated_sha256"
PUBLIC_DIR_ARG = "publicDir: path.join(root, 'public')"
FONT_SUFFIXES = (".ttf", ".otf")
FONT_HELP = {
    "sans": "pass --font-sans PATH: a variable CJK sans covering weights 100-900, such as Noto Sans SC (SIL OFL), https://fonts.google.com/noto/specimen/Noto+Sans+SC",
    "serif": "pass --font-serif PATH: a variable CJK serif covering weights 200-900, such as Noto Serif SC (SIL OFL), https://fonts.google.com/noto/specimen/Noto+Serif+SC",
}
LOGO_HELP = "pass --logo PATH: the series' official white logo on transparency, from brand.logo in the user profile or from the author. Never draw or generate a logo."
# In this order because each step reads what the one before it wrote: prepare_sources.py stops on placeholder asr.nouns, the photo boxes are drawn on prepare_photos.py's sheet,
# and a zone can only be written once the survey of the transcripts has found what to ban. The builds stop while either privacy file is missing, so no step can be skipped by accident.
NEW_PROJECT_STEPS = """in this order, with templates in assets/templates/*.example.json
  1. fill in project.json: sources, brand, clips, asr.nouns, privacy.banned_terms
  2. write constraints.md and roster.json in paths.project, before any cutting
  3. run prepare_sources.py, then prepare_photos.py
  4. after the transcript survey, write the zones in privacy.json (nothing to restrict: {"zones": []}); from the photo sheets, photo-privacy.json (nothing to restrict: {})
  5. optional: proxy-windows.json in paths.project, to render the windows ahead of the first build"""


class Log:
    """What the run did, printed once at the end, so that a kept file or a missing asset is not lost in the output."""

    def __init__(self):
        self.written, self.same, self.kept, self.backups, self.missing, self.notes = [], [], [], [], [], []


def apfs_clone(src: Path, dst: Path) -> bool:
    try:
        return subprocess.run(["cp", "-c", str(src), str(dst)], capture_output=True).returncode == 0
    except OSError:
        return False


def clone(src: Path, dst: Path) -> None:
    """APFS clone when the volume supports it, plain copy otherwise. Through a temp name, so a symlink at dst is replaced and never written through.
    The copy is always writable by its owner, even when the Skill was installed read-only, because these files are the project's to edit."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    try:
        if not apfs_clone(src, tmp):
            shutil.copy2(src, tmp)
        tmp.chmod(tmp.stat().st_mode | 0o200)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def occupied(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def back_up(project, path: Path, stamp: str, log: Log) -> None:
    rel = path.relative_to(project.root) if project.root in path.parents else Path(path.name)
    dst = project.path("cache") / "setup-backup" / stamp / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(dst))
    log.backups.append(str(dst))


def install_file(project, src: Path, dst: Path, force: bool, stamp: str, log: Log) -> None:
    if occupied(dst):
        if dst.exists() and filecmp.cmp(src, dst, shallow=False):
            log.same.append(dst)
            return
        if not force:
            log.kept.append(dst)
            return
        back_up(project, dst, stamp, log)
    clone(src, dst)
    log.written.append(dst)


def install_text(project, text: str, dst: Path, force: bool, stamp: str, log: Log) -> None:
    if occupied(dst):
        if dst.exists() and dst.read_text(encoding="utf-8") == text:
            log.same.append(dst)
            return
        if not force:
            log.kept.append(dst)
            return
        back_up(project, dst, stamp, log)
    write_text(dst, text)
    log.written.append(dst)


# ---------- starter ----------
def install_starter(project, remotion: Path, force: bool, stamp: str, log: Log) -> None:
    has_timelines = any(project.timelines.glob("*.json"))
    for src in sorted(STARTER.rglob("*")):
        rel = src.relative_to(STARTER)
        if not src.is_file() or rel.name.startswith(".") or "node_modules" in rel.parts:
            continue
        if rel == TIMELINE_INDEX and has_timelines and (remotion / rel).exists():  # the empty table would drop every timeline from Root
            continue
        install_file(project, src, remotion / rel, force, stamp, log)


def share_public(text: str, name: str, log: Log) -> str:
    """Without symlinkPublicDir each bundle copies public/ with all its mezzanines, and a chunked render bundles once per chunk."""
    if PUBLIC_DIR_ARG not in text:
        log.notes.append(f"{name}: did not find {PUBLIC_DIR_ARG!r}, so it still copies public/ on every bundle")
        return text
    return text.replace(PUBLIC_DIR_ARG, f"{PUBLIC_DIR_ARG}, symlinkPublicDir: true")


def sibling_assets(project) -> list:
    """(source, path under paths.remotion) for what this Skill clones from its sibling Skills."""
    render_dir = project.interview_dir() / "assets" / "starter"
    return [(project.media_creator_dir() / "assets" / "overlay-cards" / "BeatCard.tsx", Path("src/BeatCard.tsx"))] + \
        [(render_dir / name, Path(name)) for name in INTERVIEW_RENDER_FILES] + \
        [(project.logo_sting_dir() / "assets" / "remotion" / "LogoSting.tsx", Path("src/LogoSting.tsx"))]


# lov-logo-sting is optional: without it the film ends on the end card, and Film.tsx still needs something to import.
OPTIONAL_SIBLINGS = {Path("src/LogoSting.tsx")}
LOGO_STING_STUB = """// Stub written by setup_project.py because lov-logo-sting is not installed: a sting card renders nothing.
// Install lov-logo-sting and run setup_project.py --force to get the brand outro (lov-interview-media-creator Profile records.outro).
import React from 'react';
export const LogoSting: React.FC<{spec: unknown; timing: unknown; intro?: 'point' | 'black'; audioSrc?: string; gain?: number}> = () => null;
"""


def check_siblings(project, remotion: Path, force: bool) -> None:
    """Stop before writing anything, since Film.tsx does not compile without BeatCard.tsx. Files already in the project need no source, unless --force will replace them."""
    missing = [src for src, rel in sibling_assets(project)
               if rel not in OPTIONAL_SIBLINGS and not src.is_file() and (force or not (remotion / rel).exists())]
    if missing:
        names = "\n  ".join(str(m) for m in missing)
        raise SystemExit(f"missing files from sibling Skills:\n  {names}\nInstall lov-video-studio and lov-interview-media-creator, or set MEDIA_CREATOR_DIR and INTERVIEW_MEDIA_CREATOR_DIR.")


def install_siblings(project, remotion: Path, force: bool, stamp: str, log: Log) -> None:
    for src, rel in sibling_assets(project):
        if not src.is_file():
            if rel in OPTIONAL_SIBLINGS and not (remotion / rel).exists():
                install_text(project, LOGO_STING_STUB, remotion / rel, force, stamp, log)
                log.notes.append(f"{src.parent.parent.parent.name or 'lov-logo-sting'} not found: wrote a stub {rel}, so a sting card renders nothing")
            continue
        dst = remotion / rel
        if src.suffix == ".mjs":
            install_text(project, share_public(src.read_text(encoding="utf-8"), src.name, log), dst, force, stamp, log)
        else:
            install_file(project, src, dst, force, stamp, log)


# ---------- fonts and logo ----------
def is_variable_font(path: Path) -> bool:
    """True when the sfnt table directory lists fvar."""
    with path.open("rb") as f:
        head = f.read(12)
        if len(head) < 12:
            return False
        count = struct.unpack(">H", head[4:6])[0]
        return any(f.read(16)[:4] == b"fvar" for _ in range(count))


def check_logo_type(project, a) -> None:
    if not a.logo:
        return
    wanted = Path((project.get("theme", {}) or {}).get("logo_white", "brand/logo-white.svg"))
    if Path(a.logo).suffix.lower() != wanted.suffix.lower():
        raise SystemExit(f"--logo is {Path(a.logo).suffix} but theme.logo_white in project.json is {wanted.name}: the file type has to match, so change one of them")


def check_asset_args(a) -> None:
    for flag, value in (("--font-sans", a.font_sans), ("--font-serif", a.font_serif), ("--logo", a.logo), ("--node-modules", a.node_modules)):
        if value and not Path(value).expanduser().exists():
            raise SystemExit(f"{flag}: not found: {value}")
    for flag, value in (("--font-sans", a.font_sans), ("--font-serif", a.font_serif)):
        if value and Path(value).suffix.lower() not in FONT_SUFFIXES:
            raise SystemExit(f"{flag}: expected a {' or '.join(FONT_SUFFIXES)} file, got {value}")
    if a.node_modules and not Path(a.node_modules).expanduser().is_dir():
        raise SystemExit(f"--node-modules: not a directory: {a.node_modules}")


def install_assets(project, a, public: Path, force: bool, stamp: str, log: Log) -> None:
    theme = project.get("theme", {}) or {}
    fonts = (("sans", a.font_sans, theme.get("font_sans", "fonts/sans.ttf")), ("serif", a.font_serif, theme.get("font_serif", "fonts/serif.ttf")))
    for role, given, rel in fonts:
        dst = public / rel
        if given:
            src = Path(given).expanduser()
            install_file(project, src, dst, force, stamp, log)
            if not is_variable_font(src):
                log.notes.append(f"{src.name} is not a variable font: titles use weight 900 and captions weight 600, and every weight will look the same")
        elif not dst.exists():
            log.missing.append(f"{dst}: {FONT_HELP[role]}")
    dst = public / theme.get("logo_white", "brand/logo-white.svg")
    if a.logo:
        install_file(project, Path(a.logo).expanduser(), dst, force, stamp, log)
    elif not dst.exists():
        log.missing.append(f"{dst}: {LOGO_HELP}")


# ---------- theme ----------
def build_theme(project) -> dict:
    brand = project.get("brand", {}) or {}
    theme = project.get("theme", {}) or {}
    return {
        "series": brand.get("series", ""),
        "issue": brand.get("issue", ""),
        "stamp": brand.get("stamp", ""),
        "logo": theme.get("logo_white", "brand/logo-white.svg"),
        "fontSans": theme.get("font_sans", "fonts/sans.ttf"),
        "fontSerif": theme.get("font_serif", "fonts/serif.ttf"),
        "palette": {**DEFAULT_PALETTE, **(theme.get("palette") or {})},
    }


def theme_hash(theme: dict) -> str:
    body = {k: v for k, v in theme.items() if k != HASH_KEY}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def hand_edited(path: Path) -> bool:
    """The file records a hash of what this script wrote. Without that match it is someone's edit, and it stays."""
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    return not isinstance(current, dict) or current.get(HASH_KEY) != theme_hash(current)


def install_theme(project, remotion: Path, force: bool, stamp: str, log: Log) -> None:
    theme = build_theme(project)
    theme[HASH_KEY] = theme_hash(theme)
    text = json.dumps(theme, ensure_ascii=False, indent=1) + "\n"
    dst = remotion / "src" / "theme.json"
    if occupied(dst) and dst.exists() and dst.read_text(encoding="utf-8") == text:
        log.same.append(dst)
        return
    if occupied(dst) and hand_edited(dst):
        if not force:
            log.kept.append(dst)
            log.notes.append(f"{dst} was edited by hand and now differs from project.json: move the edit into project.json, or pass --force")
            return
        back_up(project, dst, stamp, log)
    write_text(dst, text)
    log.written.append(dst)


# ---------- node_modules ----------
def link_node_modules(a, remotion: Path, force: bool, log: Log) -> None:
    link = remotion / "node_modules"
    if not a.node_modules:
        if not link.exists():
            log.missing.append(f"{link}: run npm install in {remotion}, or pass --node-modules PATH to reuse one with the same Remotion version")
        return
    target = Path(a.node_modules).expanduser().resolve()
    if link.is_symlink() and link.resolve() == target:
        log.same.append(link)
    elif link.exists() and not link.is_symlink():
        log.notes.append(f"{link} is a real directory, so it was left alone and --node-modules was not used. Remove it yourself to link instead.")
    elif link.is_symlink() and not force:
        log.kept.append(link)
    else:
        if link.is_symlink():
            link.unlink()
        os.symlink(target, link)
        log.written.append(link)
    check_remotion_version(target, remotion, log)


def check_remotion_version(node_modules: Path, remotion: Path, log: Log) -> None:
    try:
        have = json.loads((node_modules / "remotion" / "package.json").read_text(encoding="utf-8"))["version"]
        want = json.loads((remotion / "package.json").read_text(encoding="utf-8"))["dependencies"]["remotion"]
    except (OSError, ValueError, KeyError):
        log.notes.append(f"could not read the Remotion version from {node_modules}: check that it holds a Remotion install")
        return
    if have != want:
        log.notes.append(f"{node_modules} has Remotion {have}, and the starter pins {want}: the starter has only been checked on {want}")


# ---------- main ----------
def project_file(a) -> Path:
    if a.project:
        return Path(a.project).expanduser().resolve()
    if a.dir or a.project_dir:
        return Path(a.dir or a.project_dir).expanduser().resolve() / "project.json"
    env = os.environ.get("GROUP_FILM_PROJECT")
    return Path(env).expanduser().resolve() if env else Path.cwd().resolve() / "project.json"


def report(project, created: bool, log: Log, hint: str) -> None:
    def show(p):
        p = Path(p)
        return str(p.relative_to(project.root)) if project.root in p.parents else str(p)

    print(f"project: {project.file}{' (created from the template)' if created else ''}")
    print(f"files: {len(log.written)} written, {len(log.same)} already current, {len(log.kept)} kept")
    for p in log.kept:
        print(f"  kept (differs; --force replaces it): {show(p)}")
    for p in log.backups:
        print(f"  backup: {show(p)}")
    for n in log.notes:
        print(f"note: {n}")
    if log.missing:
        print("NOT READY, still missing:")
        for m in log.missing:
            print(f"  {m}")
    else:
        print("ready: starter, theme, fonts, logo and node_modules are in place")
    print(f"next: {hint}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("project_dir", nargs="?", help="same as --dir")
    ap.add_argument("--dir", help="project directory, created if needed (default: directory of $GROUP_FILM_PROJECT, then the current directory)")
    ap.add_argument("--project", help="path to project.json, as an alternative to --dir")
    ap.add_argument("--font-sans", help="caption and body font, copied to public/<theme.font_sans>")
    ap.add_argument("--font-serif", help="title and sign font, copied to public/<theme.font_serif>")
    ap.add_argument("--logo", help="official white logo on transparency, copied to public/<theme.logo_white>")
    ap.add_argument("--node-modules", help="existing node_modules with the same Remotion version; linked instead of installed")
    ap.add_argument("--force", action="store_true", help="replace files that differ, after backing them up. project.json is never replaced")
    a = ap.parse_args()
    if sum(1 for v in (a.project, a.dir, a.project_dir) if v) > 1:
        ap.error("name the project once: PROJECT_DIR, --dir or --project")
    check_asset_args(a)

    file = project_file(a)
    created = not file.exists()
    if created:
        write_text(file, TEMPLATE.read_text(encoding="utf-8"))
    project = load_project(str(file))
    remotion = project.path("remotion")
    check_logo_type(project, a)
    check_siblings(project, remotion, a.force)

    log = Log()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for key in sorted({*DEFAULT_PATHS, *(project.get("paths", {}) or {})}):
        if key != "sources":
            project.path(key).mkdir(parents=True, exist_ok=True)
    if not project.path("sources").is_dir():
        log.notes.append(f"paths.sources does not exist yet: {project.path('sources')}")
    public = project.public
    for sub in PUBLIC_DIRS:
        (public / sub).mkdir(parents=True, exist_ok=True)

    install_starter(project, remotion, a.force, stamp, log)
    install_siblings(project, remotion, a.force, stamp, log)
    install_assets(project, a, public, a.force, stamp, log)
    install_theme(project, remotion, a.force, stamp, log)
    link_node_modules(a, remotion, a.force, log)

    # The gates fail while the privacy files are absent. That is deliberate, so they are not stubbed here: an empty file would pass every gate.
    report(project, created, log, NEW_PROJECT_STEPS if created else "node_modules/.bin/tsc --noEmit in paths.remotion to check the starter")


if __name__ == "__main__":
    main()
