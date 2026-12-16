#!/usr/bin/env python3
"""Export the runtime subset of the free writing modules from a pinned public mirror."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import yaml

RUNTIME = {
    "human-writing": ["scripts/discourse_gate.py", "scripts/measure.py"],
    "writing-style": ["scripts/style_audit.py"],
    "style-clone": [],
    "blogger-cloner": ["scripts/cloner.py", "scripts/stylometry.py", "assets/writer-skill/"],
    "publish-wechat-article": ["scripts/prepare_cover.py"],
    "dev-blog": ["scripts/publish_blog_post.py", "scripts/upload_blog_assets.py"],
}


def export(catalog: Path, revision: str, target: Path) -> None:
    def git(*args):
        return subprocess.check_output(["git", "-C", str(catalog), *args])

    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    catalog_rows = yaml.safe_load(git("show", commit + ":skills.yaml"))["skills"]
    lock = {"source": "lovstudio/skills", "commit": commit, "modules": {}}
    for name, paths in RUNTIME.items():
        row = next(item for item in catalog_rows if item["name"] == name)
        if row["paid"] or row["pricing"]["visibility"] != "public":
            raise ValueError(f"expected a public free module: {name}")
        base = "skills/" + name + "/"
        files = {}
        for path in git("ls-tree", "-r", "--name-only", commit, base).decode().splitlines():
            relative = path[len(base):]
            if name == "publish-wechat-article" and relative not in {"LICENSE", "scripts/prepare_cover.py"}:
                continue
            if not (relative in {"LICENSE", "SKILL.md", "skill.yaml", "scripts/profile_store.py"}
                    or relative.startswith(("references/", *paths))):
                continue
            data = git("show", f"{commit}:{path}")
            if relative == "SKILL.md":
                _, props, body = data.decode().split("---", 2)
                meta = yaml.safe_load(props)
                if str(meta["metadata"]["version"]) != str(row["version"]) or meta["name"] != row["runtime_name"]:
                    raise ValueError(f"catalog identity mismatch: {name}")
                if name == "dev-blog":
                    # The standalone integration defaults to publication. The suite uses a local-first guide.
                    continue
                relative = "guide.md"
                body = body.replace("$SKILL_DIR", "$MODULE_DIR").replace("export SKILL_DIR=", "export MODULE_DIR=")
                body = body.replace("/path/to/lov-human-writing", "$SKILL_DIR/modules/human-writing")
                data = (body.strip() + "\n").encode()
            if name == "dev-blog" and relative.endswith(".py"):
                # In the suite the default must be safe even if a caller omits --dry-run.
                if data.count(b"    return parser.parse_args()") != 1:
                    raise ValueError("review blog write guard for updated upstream parser")
                data = data.replace(b"    return parser.parse_args()", b"""    parser.add_argument("--confirm-write", action="store_true", help="Explicitly authorized remote write")
    args = parser.parse_args()
    if not args.dry_run and not args.confirm_write:
        parser.error("use --dry-run for preview, or --confirm-write for an authorized operation")
    return args""")
                data = data.replace(b"    load_env_file(env_path)", b"    if not args.dry_run:\n        load_env_file(env_path)")
            if relative == "references/inline-media.md":
                data = data.replace(b"(<public-url>)", b"({public-url})")
            if relative.endswith(".md") and relative != "guide.md":
                data = data.replace(b"$SKILL_DIR/", b"$MODULE_DIR/")
            file = target / "modules" / name / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
            files[relative] = hashlib.sha256(data).hexdigest()
        if not files:
            raise ValueError(f"missing source: {name}")
        lock["modules"][name] = {"version": str(row["version"]), "files": files}
    (target / "modules.lock.json").write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=Path, required=True, help="Empty staging directory")
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{40}", args.commit):
        parser.error("expected the full public mirror commit")
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("use an empty directory to avoid overwriting local changes")
    export(args.catalog, args.commit, args.output)


if __name__ == "__main__":
    main()
