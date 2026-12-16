#!/usr/bin/env python3
"""Load a style module of Video Studio on demand.

The root Skill ships the shared start (environment, workspace, base workflow)
and the shared finish (QC, delivery, outro). Each video style lives in its own
Skill and is fetched when a run needs it, pinned by version and SHA-256 in
modules.json. Standard library only, so it runs on any host with Python 3.8+.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

SKILL_DIR = Path(__file__).resolve().parent.parent
MANIFEST = SKILL_DIR / "modules.json"
MARKER = ".lov-module.json"
MASTER = "lov-video-studio"
MASTER_NAMES = (MASTER, "lov-media-creator")
# Hosts install Skills in different places; the modules were written against
# these. They are rewritten to the real location after download.
HOME_SKILL_RE = re.compile(
    r"(?:\$HOME|\$\{HOME\}|~)/\.(?:agents|claude|codex)/skills/(lov-[a-z0-9-]+)"
)
TEXT_SUFFIXES = {
    ".md", ".py", ".sh", ".json", ".yaml", ".yml", ".txt", ".ts", ".tsx",
    ".js", ".mjs", ".cjs", ".html", ".css",
}
USER_AGENT = "lov-video-studio-module-loader"


class LoaderError(Exception):
    def __init__(self, stage: str, message: str, **debug: Any) -> None:
        super().__init__(message)
        self.stage = stage
        self.debug = debug


def emit(payload: dict[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def read_manifest(path: Path = MANIFEST) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "lov-media-creator/modules/v1":
        raise LoaderError("manifest", f"unsupported manifest schema in {path}")
    return data


def default_cache_dir() -> Path:
    configured = os.environ.get("LOV_MODULE_CACHE")
    if configured:
        return Path(configured).expanduser()
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".cache"
    return root / "lovstudio" / "media-creator" / "modules"


def installed_dirs() -> list[Path]:
    """Skill folders a host may already hold, checked before downloading."""
    extra = os.environ.get("LOV_SKILLS_DIRS", "")
    dirs = [Path(p).expanduser() for p in extra.split(os.pathsep) if p]
    home = Path.home()
    dirs += [home / ".agents" / "skills", home / ".claude" / "skills", home / ".codex" / "skills"]
    return dirs


def find_module(manifest: dict[str, Any], key: str) -> dict[str, Any]:
    for module in manifest["modules"]:
        if key in (module["id"], module["skill"], module["skill"][len("lov-"):]):
            return module
    raise LoaderError("resolve", f"unknown module: {key}", known=[m["id"] for m in manifest["modules"]])


def closure(manifest: dict[str, Any], module: dict[str, Any]) -> list[dict[str, Any]]:
    """The module and the modules it needs, dependencies first."""
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()

    def visit(item: dict[str, Any], path: tuple[str, ...]) -> None:
        if item["skill"] in path:
            raise LoaderError("resolve", "dependency cycle", path=list(path) + [item["skill"]])
        if item["skill"] in seen:
            return
        for need in item.get("requires", []):
            if need in MASTER_NAMES:
                continue
            visit(find_module(manifest, need), path + (item["skill"],))
        seen.add(item["skill"])
        ordered.append(item)

    visit(module, ())
    return ordered


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(urls: list[str], expected_sha: str, dest: Path, timeout: float) -> dict[str, Any]:
    attempts = []
    for url in urls:
        started = time.monotonic()
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response, dest.open("wb") as out:
                shutil.copyfileobj(response, out)
        except (urllib.error.URLError, OSError) as exc:
            attempts.append({"url": url, "error": str(exc)[:200]})
            continue
        actual = sha256_file(dest)
        elapsed = round(time.monotonic() - started, 2)
        if actual != expected_sha:
            # A blocked mirror can answer 200 with an HTML page; never use it.
            attempts.append({"url": url, "error": "sha256 mismatch", "got": actual})
            continue
        return {"url": url, "seconds": elapsed, "attempts": attempts}
    raise LoaderError("download", "every source failed", attempts=attempts)


def safe_extract(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            name = PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts:
                raise LoaderError("extract", f"unsafe path in archive: {info.filename}")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise LoaderError("extract", f"symlink in archive: {info.filename}")
            out = target.joinpath(*name.parts)
            if info.is_dir():
                out.mkdir(parents=True, exist_ok=True)
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            if mode & 0o111:
                out.chmod(out.stat().st_mode | 0o111)


def rewrite_paths(root: Path, locations: dict[str, Path]) -> int:
    """Point references to sibling Skills at where this run actually has them."""
    changed = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES or path.name == MARKER:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue

        def replace(match: re.Match[str]) -> str:
            where = locations.get(match.group(1))
            return where.as_posix() if where else match.group(0)

        updated = HOME_SKILL_RE.sub(replace, text)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed


def installed_copy(module: dict[str, Any]) -> Path | None:
    for base in installed_dirs():
        candidate = base / module["skill"]
        if (candidate / "SKILL.md").is_file():
            return candidate.resolve()
    return None


def dependency_paths(module: dict[str, Any], locations: dict[str, Path]) -> dict[str, str]:
    return {need: locations[need].as_posix() for need in module.get("requires", []) if need in locations}


def cached_copy(cache: Path, module: dict[str, Any], locations: dict[str, Path] | None = None) -> Path | None:
    folder = cache / f"{module['skill']}@{module['version']}"
    marker = folder / MARKER
    if not marker.is_file():
        return None
    try:
        record = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if record.get("sha256") != module["sha256"] or record.get("master") != SKILL_DIR.as_posix():
        return None
    # Its files were rewritten to point at these folders; any move means rewrite again.
    if locations is not None and record.get("deps") != dependency_paths(module, locations):
        return None
    return folder


def fetch_module(
    manifest: dict[str, Any], module: dict[str, Any], cache: Path,
    locations: dict[str, Path], sources: list[str], timeout: float,
) -> dict[str, Any]:
    urls = [template.format(object=module["object"]) for template in sources]
    cache.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".loading-", dir=cache))
    try:
        archive = work / "module.zip"
        fetched = download(urls, module["sha256"], archive, timeout)
        unpack = work / "unpack"
        safe_extract(archive, unpack)
        roots = [p for p in unpack.iterdir() if p.is_dir()]
        if len(roots) != 1 or not (roots[0] / "SKILL.md").is_file():
            raise LoaderError("extract", "archive must hold one Skill folder with SKILL.md")
        folder = cache / f"{module['skill']}@{module['version']}"
        locations[module["skill"]] = folder
        rewritten = rewrite_paths(roots[0], locations)
        (roots[0] / MARKER).write_text(json.dumps({
            "skill": module["skill"], "version": module["version"], "sha256": module["sha256"],
            "master": SKILL_DIR.as_posix(), "deps": dependency_paths(module, locations),
            "source": fetched["url"],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        if folder.exists():
            shutil.rmtree(folder)
        roots[0].rename(folder)
        return {"origin": "downloaded", "source": fetched["url"], "seconds": fetched["seconds"],
                "files_rewritten": rewritten}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def load(manifest: dict[str, Any], key: str, cache: Path, prefer_installed: bool,
         sources: list[str], timeout: float) -> dict[str, Any]:
    target = find_module(manifest, key)
    locations: dict[str, Path] = dict.fromkeys(MASTER_NAMES, SKILL_DIR)
    loaded = []
    for module in closure(manifest, target):
        record: dict[str, Any] = {"skill": module["skill"], "id": module["id"], "version": module["version"]}
        found = installed_copy(module) if prefer_installed else None
        if found:
            record.update(origin="installed", dir=found.as_posix())
            locations[module["skill"]] = found
        elif (hit := cached_copy(cache, module, locations)):
            record.update(origin="cache", dir=hit.as_posix())
            locations[module["skill"]] = hit
        else:
            record.update(fetch_module(manifest, module, cache, locations, sources, timeout))
            record["dir"] = locations[module["skill"]].as_posix()
        loaded.append(record)
    main = loaded[-1]
    return {
        "status": "ok",
        "module": main,
        "requires": loaded[:-1],
        "skill_md": f"{main['dir']}/SKILL.md",
        "env": {"SKILL_DIR": main["dir"], "VIDEO_STUDIO_DIR": SKILL_DIR.as_posix(),
                "MEDIA_CREATOR_DIR": SKILL_DIR.as_posix()},
        "next": "完整读取 skill_md 并按它的流程做这一片型；SKILL_DIR 换成 env.SKILL_DIR，"
                "共享门禁与收尾回到 Video Studio。",
    }


def list_modules(manifest: dict[str, Any], cache: Path) -> dict[str, Any]:
    rows = []
    for module in manifest["modules"]:
        state = "installed" if installed_copy(module) else ("cached" if cached_copy(cache, module) else "remote")
        rows.append({"id": module["id"], "skill": module["skill"], "name": module["name"],
                     "version": module["version"], "role": module["role"], "state": state})
    return {"status": "ok", "styles": manifest["styles"], "modules": rows, "cache": cache.as_posix()}


def verify(manifest: dict[str, Any], sources: list[str], timeout: float) -> dict[str, Any]:
    """Download every module from every source and check its hash (release QA)."""
    report = []
    with tempfile.TemporaryDirectory() as tmp:
        for module in manifest["modules"]:
            for template in sources:
                url = template.format(object=module["object"])
                dest = Path(tmp) / "probe.zip"
                try:
                    got = download([url], module["sha256"], dest, timeout)
                    report.append({"skill": module["skill"], "url": url, "ok": True, "seconds": got["seconds"]})
                except LoaderError as exc:
                    report.append({"skill": module["skill"], "url": url, "ok": False,
                                   "error": exc.debug.get("attempts", [{}])[0].get("error")})
    failed = [row for row in report if not row["ok"]]
    return {"status": "ok" if not failed else "failed", "checked": len(report), "failed": failed, "rows": report}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--cache", type=Path, default=None, help="module cache (default: LOV_MODULE_CACHE or ~/.cache/lovstudio/...)")
    parser.add_argument("--source", action="append", default=None,
                        help="URL template with {object}; repeat to set the order (default: modules.json sources)")
    parser.add_argument("--timeout", type=float, default=60.0)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="styles, modules and whether each is installed, cached or remote")
    load_parser = sub.add_parser("load", help="make a module and its dependencies ready, print where")
    load_parser.add_argument("module", help="module id (e.g. interview) or Skill name")
    load_parser.add_argument("--fresh", action="store_true", help="ignore Skills the host already installed")
    sub.add_parser("verify", help="download every module from every source and check hashes")
    args = parser.parse_args(argv)

    try:
        manifest = read_manifest(args.manifest)
        cache = (args.cache or default_cache_dir()).expanduser()
        sources = args.source or manifest["sources"]
        if args.command == "list":
            return emit(list_modules(manifest, cache))
        if args.command == "load":
            return emit(load(manifest, args.module, cache, not args.fresh, sources, args.timeout))
        result = verify(manifest, sources, args.timeout)
        return emit(result, 0 if result["status"] == "ok" else 1)
    except LoaderError as exc:
        return emit({"status": "error", "error": {"stage": exc.stage, "message": str(exc), "debug": exc.debug}}, 1)


if __name__ == "__main__":
    sys.exit(main())
