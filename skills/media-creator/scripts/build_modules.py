#!/usr/bin/env python3
"""Maintainer tool: pack each style module from its released git ref and publish it.

Reads modules.json, archives every module's pinned ref (never a working tree),
keeps only the files a run needs, scans them for private data, writes a
deterministic zip, and records version, commit, size, SHA-256 and the storage
object back into modules.json. With --upload it puts the zips into the public
Storage bucket the loader reads from. End users never run this.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

SKILL_DIR = Path(__file__).resolve().parent.parent
MANIFEST = SKILL_DIR / "modules.json"
BUCKET = "skill-modules"
PREFIX = "media-creator"
MASTER = "lov-video-studio"
MASTER_NAMES = {MASTER, "lov-media-creator"}
# Runtime files only. Cases, tests, changelogs and trust cards stay in the source
# repos: they carry real people's names and quotes that a public archive must not.
INCLUDE_TOP = {"SKILL.md", "skill.yaml", "LICENSE", "NOTICE", "README.md",
               "references", "scripts", "assets", "templates"}
JUNK = {"__pycache__", ".DS_Store", "node_modules", ".pytest_cache"}
HOME_SKILL_RE = re.compile(
    r"(?:\$HOME|\$\{HOME\}|~)/\.(?:agents|claude|codex)/skills/(lov-[a-z0-9-]+)"
)
PRIVATE_PATTERNS = {
    "home path": re.compile(r"/(?:Users|home)/(?!x/|you/|me/|name/|user/|<)[A-Za-z][\w.-]*/"),
    "wechat id": re.compile(r"wxid_[0-9a-z]{6,}|\d{6,}@chatroom"),
    "phone": re.compile(r"(?<![\d.])1[3-9]\d{9}(?!\d)"),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.|users\.noreply\.github\.com|anthropic\.com)"
                        r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b"),
    "secret": re.compile(r"sb_secret_\w+|ghp_\w{20,}|github_pat_\w{20,}|sk-[A-Za-z0-9]{24,}|AKIA[0-9A-Z]{16}|eyJhbGciOi\w{20,}"),
}
TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".yaml", ".yml", ".txt", ".ts", ".tsx",
                 ".js", ".mjs", ".cjs", ".html", ".css", ".svg"}
ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout


def frontmatter(text: str) -> str:
    if not text.startswith("---\n"):
        return ""
    end = text.find("\n---\n", 4)
    return text[4:end] if end > 0 else ""


def skill_version(text: str) -> str:
    match = re.search(r'(?m)^\s+version:\s*"?([0-9]+\.[0-9]+\.[0-9]+)', frontmatter(text))
    if not match:
        raise SystemExit("SKILL.md frontmatter has no metadata.version")
    return match.group(1)


def depends_on(text: str) -> list[str]:
    block = re.search(r"(?m)^depends_on:\n((?:[ \t]+-[^\n]*\n)+)", frontmatter(text) + "\n")
    return [line.strip()[1:].strip() for line in block.group(1).splitlines()] if block else []


def wanted(path: str, extra: list[str]) -> bool:
    parts = PurePosixPath(path).parts
    if any(part in JUNK or part.endswith((".pyc", ".pyo")) for part in parts):
        return False
    if parts[0] in INCLUDE_TOP:
        return True
    return any(path == e or path.startswith(e.rstrip("/") + "/") for e in extra)


def scan(name: str, data: bytes) -> list[str]:
    if PurePosixPath(name).suffix not in TEXT_SUFFIXES:
        return []
    text = data.decode("utf-8", errors="ignore")
    hits = []
    for label, pattern in PRIVATE_PATTERNS.items():
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            hits.append(f"{name}:{line}: {label}: {match.group(0)[:60]}")
    return hits


def pack(module: dict[str, Any], repo: Path, skill_names: set[str]) -> dict[str, Any]:
    commit = git(repo, "rev-parse", f"{module['ref']}^{{commit}}").decode().strip()
    tar_bytes = git(repo, "archive", "--format=tar", commit)
    files: list[tuple[str, bytes, int]] = []
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        for member in tar.getmembers():
            if member.isfile() and wanted(member.name, module.get("extra_paths", [])):
                files.append((member.name, tar.extractfile(member).read(), member.mode))
    names = {name for name, _, _ in files}
    if "SKILL.md" not in names:
        raise SystemExit(f"{module['skill']}: SKILL.md missing at {module['ref']}")
    skill_md = next(data for name, data, _ in files if name == "SKILL.md").decode("utf-8")

    findings = [hit for name, data, _ in files for hit in scan(name, data)]
    referenced = set()
    for _, data, _ in files:
        referenced |= set(HOME_SKILL_RE.findall(data.decode("utf-8", errors="ignore")))
    requires = sorted((set(depends_on(skill_md)) | referenced) & skill_names - {module["skill"]})
    if MASTER_NAMES & (set(depends_on(skill_md)) | referenced):
        requires = [MASTER] + requires

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for name, data, mode in sorted(files):
            info = zipfile.ZipInfo(f"{module['skill']}/{name}", date_time=ZIP_TIME)
            info.external_attr = ((mode & 0o777) | 0o100000) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            bundle.writestr(info, data)
    payload = buffer.getvalue()
    sha = hashlib.sha256(payload).hexdigest()
    version = skill_version(skill_md)
    return {
        "payload": payload, "findings": findings,
        "fields": {
            "version": version, "commit": commit[:12], "files": len(files), "bytes": len(payload),
            "sha256": sha, "requires": requires,
            "object": f"{BUCKET}/{PREFIX}/{module['skill']}-{version}-{sha[:12]}.zip",
        },
    }


def storage_request(method: str, url: str, key: str, body: bytes | None = None,
                    content_type: str = "application/json", extra: dict[str, str] | None = None) -> tuple[int, bytes]:
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": content_type}
    headers.update(extra or {})
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def ensure_bucket(base: str, key: str) -> str:
    status, body = storage_request("GET", f"{base}/storage/v1/bucket/{BUCKET}", key)
    if status == 200:
        if not json.loads(body).get("public"):
            raise SystemExit(f"bucket {BUCKET} exists but is not public")
        return "exists"
    spec = {"id": BUCKET, "name": BUCKET, "public": True, "file_size_limit": 52428800,
            "allowed_mime_types": ["application/zip"]}
    status, body = storage_request("POST", f"{base}/storage/v1/bucket", key, json.dumps(spec).encode())
    if status not in (200, 201):
        raise SystemExit(f"create bucket failed: {status} {body[:200]!r}")
    return "created"


def upload(base: str, key: str, obj: str, payload: bytes) -> str:
    path = obj.split("/", 1)[1]
    status, body = storage_request("POST", f"{base}/storage/v1/object/{BUCKET}/{path}", key, payload,
                                   "application/zip", {"x-upsert": "false", "Cache-Control": "max-age=31536000, immutable"})
    if status in (200, 201):
        return "uploaded"
    # Object names carry the hash, so an existing one already holds these bytes.
    if status in (400, 409) and b"exists" in body.lower():
        return "exists"
    raise SystemExit(f"upload {obj} failed: {status} {body[:200]!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sources-root", type=Path, required=True,
                        help="folder holding the module repos as <repo-name>/ clones")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--out", type=Path, help="also write the zips here")
    parser.add_argument("--only", action="append", help="module id to (re)build; repeatable")
    parser.add_argument("--upload", action="store_true", help="put zips into the public bucket")
    parser.add_argument("--allow-findings", action="store_true",
                        help="write the zips although the private-data scan found something")
    args = parser.parse_args(argv)

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    skill_names = {m["skill"] for m in manifest["modules"]}
    built, all_findings = {}, []
    for module in manifest["modules"]:
        if args.only and module["id"] not in args.only:
            continue
        repo = args.sources_root / module["repo"].split("/", 1)[1]
        result = pack(module, repo, skill_names)
        built[module["id"]] = result
        all_findings += [f"{module['skill']}: {hit}" for hit in result["findings"]]

    if all_findings and not args.allow_findings:
        print("\n".join(all_findings), file=sys.stderr)
        print(f"private-data scan: {len(all_findings)} finding(s); review, then rerun with --allow-findings", file=sys.stderr)
        return 1

    if args.upload:
        base = (os.environ.get("SUPABASE_URL") or os.environ.get("NEXT_PUBLIC_SUPABASE_URL", "")).rstrip("/")
        key = os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
        if not base or not key:
            raise SystemExit("set SUPABASE_URL and SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY)")
        print(f"bucket {BUCKET}: {ensure_bucket(base, key)}")

    for module in manifest["modules"]:
        result = built.get(module["id"])
        if not result:
            continue
        module.update(result["fields"])
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / Path(module["object"]).name).write_bytes(result["payload"])
        state = upload(base, key, module["object"], result["payload"]) if args.upload else "built"
        print(f"{module['skill']}@{module['version']} {module['bytes']}B {module['sha256'][:12]} {state}")
    args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
