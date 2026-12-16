"""Validate a reviewed public distribution without copying a private working tree."""
import hashlib
import json
from pathlib import Path

RELEASES = Path(__file__).resolve().parent.parent / "public-releases.json"


def digest(directory):
    """Hash portable names, contents and the executable bit, independent of mtime."""
    h = hashlib.sha256()
    if directory.is_symlink() or not (directory / "SKILL.md").is_file():
        raise ValueError("missing public Skill")
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("unsafe public link")
        if not path.is_file() or "__pycache__" in path.parts or path.name == ".DS_Store":
            continue
        rel = path.relative_to(directory).as_posix()
        h.update(rel.encode("utf-8") + b"\0")
        h.update(b"x" if path.stat().st_mode & 0o111 else b"-")
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def check_public_release(entry, directory, releases=None):
    if releases is None:
        releases = json.loads(RELEASES.read_text(encoding="utf-8"))
    name = entry["name"]
    record = releases.get(name)
    if not record and not entry.get("reviewed_release"):
        return False
    if (not record or not entry.get("reviewed_release") or
            record["repo"] != entry["repo"] or record["version"] != str(entry["version"]) or
            record["sha256"] != digest(directory)):
        raise ValueError("public distribution changed; review and repack the release before updating it")
    return True
