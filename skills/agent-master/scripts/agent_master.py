#!/usr/bin/env python3
"""Agent Master: inspect Codex discovery and route storage work to Agent Storage Butler."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Thread
from time import monotonic

from profile_store import profile_path, read_profile

BUTLER = "lov-agent-storage-butler"


def inventory(executable, cwd, timeout=25):
    """Use a fresh stdio server. Never start a model turn or return notification data."""
    proc = subprocess.Popen(
        [executable, "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
    )
    replies = Queue()
    deadline = monotonic() + timeout

    def collect():
        try:
            for line in proc.stdout:
                obj = json.loads(line)
                if isinstance(obj, dict) and "method" not in obj and "id" in obj:
                    replies.put(obj)
        finally:
            replies.put(None)

    reader = Thread(target=collect, daemon=True)
    reader.start()

    def request(method, params, ident=None):
        message = {"method": method, "params": params}
        if ident is not None:
            message["id"] = ident
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()
        if ident is not None:
            reply = replies.get(timeout=max(0, deadline - monotonic()))
            if not reply or reply.get("id") != ident or "result" not in reply:
                raise ValueError("Codex did not return a valid response for " + method)
            return reply["result"]

    try:
        request("initialize", {"clientInfo": {"name": "agent_master", "version": "0.1.1"}}, 1)
        request("initialized", None)
        result = request("skills/list", {"cwds": [str(cwd)], "forceReload": True}, 2)
        records = result.get("data", []) if isinstance(result, dict) else []
        if len(records) != 1 or not isinstance(records[0], dict):
            raise ValueError("Expected one workspace in skills/list.")
        return records[0]
    except Empty as exc:
        raise ValueError("Codex skills/list timed out.") from exc
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        reader.join(timeout=1)
        proc.stdout.close()


def summarize(record, paths=False):
    groups = {}
    rows = record.get("skills")
    if not isinstance(rows, list):
        raise ValueError("No skills array in this workspace.")
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"]:
            raise ValueError("Malformed Skill record.")
        if not isinstance(row.get("enabled"), bool):
            raise ValueError("Codex did not report enabled state.")
        if row["enabled"]:
            groups.setdefault(row["name"], []).append(row.get("path"))
    duplicates = []
    for name, files in sorted(groups.items()):
        if len(files) > 1:
            item = {"name": name, "entries": len(files)}
            if paths:
                item["paths"] = files
            duplicates.append(item)
    active = sum(map(len, groups.values()))
    return {"discovered": len(rows), "enabled": active, "disabled": len(rows) - active,
            "distinct_names": len(groups), "duplicates": duplicates,
            "discovery_errors": len(record.get("errors") or [])}


def storage_program(root):
    if root is not None:
        roots = [root.expanduser()]
    else:
        home = Path.home()
        # Follow the trusted installed entry, never the project being scanned.
        install = Path(__file__).resolve().parents[1]
        roots = [home / ".agents/skills" / BUTLER,
                 Path(os.environ.get("CODEX_HOME") or home / ".codex") / "skills" / BUTLER,
                 home / ".claude/skills" / BUTLER]
        if install.name == "lov-agent-master" and install.parent.name == "skills":
            roots.insert(0, install.parent / BUTLER)
    for candidate in roots:
        spec = candidate / "SKILL.md"
        script = candidate / "scripts/agent_storage_butler.py"
        if not spec.is_file() or not script.is_file():
            continue
        header = spec.read_text(encoding="utf-8").split("\n---", 1)[0]
        if re.search(r"^name:\s*lov-agent-storage-butler\s*$", header, re.M):
            return script.resolve()
    raise ValueError("Install Agent Storage Butler with npx lovstudio skills add agent-storage-butler -g -y "
                     "or specify its trusted --butler-root.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest="mode", required=True)
    audit = sub.add_parser("skills", help="Check enabled entries in the current Codex workspace.")
    audit.add_argument("--codex", default="codex", help="Trusted Codex executable")
    audit.add_argument("--cwd", type=Path, default=Path.cwd())
    audit.add_argument("--paths", action="store_true", help="Include local paths for duplicate names.")
    storage = sub.add_parser("storage", allow_abbrev=False, help="Use Agent Storage Butler in read-only mode.")
    storage.add_argument("operation", choices=["scan", "gui"], nargs="?", default="scan")
    storage.add_argument("--butler-root", type=Path)
    storage.add_argument("--root", action="append", default=[])
    storage.add_argument("--agent", choices=["Codex", "Claude", "Custom", "all"])
    storage.add_argument("--kind", choices=["all", "video", "image", "audio", "document", "archive", "other"])
    storage.add_argument("--min-size")
    storage.add_argument("--limit", type=int)
    storage.add_argument("--duplicates", action="store_true")
    storage.add_argument("--all-files", action="store_true")
    a = p.parse_args(argv)
    try:
        read_profile(profile_path())
        if a.mode == "skills":
            cwd = a.cwd.expanduser().resolve(strict=True)
            if not cwd.is_dir():
                raise ValueError("--cwd must be a directory.")
            report = summarize(inventory(a.codex, cwd), a.paths)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1 if report["discovery_errors"] else 0
        cmd = [sys.executable, "-B", str(storage_program(a.butler_root)), a.operation]
        if a.operation == "scan":
            cmd.append("--json")
        for directory in a.root:
            cmd.append("--root=" + directory)
        for name in ["agent", "kind", "min_size", "limit"]:
            value = getattr(a, name)
            if value is not None:
                cmd.append("--" + name.replace("_", "-") + "=" + str(value))
        for name in ["duplicates", "all_files"]:
            if getattr(a, name):
                cmd.append("--" + name.replace("_", "-"))
        return subprocess.run(cmd).returncode
    except (OSError, ValueError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
