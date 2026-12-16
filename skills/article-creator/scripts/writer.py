#!/usr/bin/env python3
"""Resolve a local writing task, verify modules and compare an author's two drafts."""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re

import yaml

from article_text import reading_view
from package_policy import profile_layers
from profile_store import record_command

ROOT = Path(__file__).resolve().parents[1]


def read_config(root=ROOT):
    return yaml.safe_load((root / "writer.yaml").read_text(encoding="utf-8"))


def verify(root=ROOT):
    config = read_config(root)
    if {p.relative_to(root).as_posix() for p in root.rglob("SKILL.md")} != {"SKILL.md"}:
        raise ValueError("exactly one root SKILL.md is required")
    if config["entrypoint"] != "lov-article-creator":
        raise ValueError("wrong entrypoint")
    for path in config["modules"].values():
        file = (root / path).resolve()
        if not file.is_relative_to(root.resolve()) or not file.is_file():
            raise ValueError(f"invalid module {path}")
    for name, items in config["pipelines"].items():
        if not items or set(items) - config["modules"].keys() or len(set(items)) != len(items):
            raise ValueError(f"invalid pipeline {name}")
    for alias, route in config["aliases"].items():
        if route not in config["pipelines"] or alias in config["pipelines"]:
            raise ValueError(f"invalid alias {alias}")
    lock = json.loads((root / "modules.lock.json").read_text())
    expected = set()
    for name, module in lock["modules"].items():
        for rel, digest in module["files"].items():
            file = root / "modules" / name / rel
            if not file.resolve().is_relative_to((root / "modules").resolve()) or file.is_symlink():
                raise ValueError(f"unsafe module file {file.name}")
            if sha256(file.read_bytes()).hexdigest() != digest:
                raise ValueError(f"checksum mismatch: {name}/{rel}")
            expected.add(file)
    actual = {p for p in (root / "modules").rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"}
    if actual != expected:
        raise ValueError("module inventory differs from lock")
    return {"entrypoint": config["entrypoint"], "routes": len(config["pipelines"]),
            "aliases": len(config["aliases"]), "verified_files": len(expected)}


def plan(task, profile=None):
    cfg = read_config()
    task = task.strip().lstrip("/$")
    aliases = cfg["aliases"]
    name = aliases.get(task, aliases.get("lov-" + task, task))
    if name not in cfg["pipelines"]:
        raise ValueError("unknown task, choose one of: " + ", ".join(cfg["pipelines"]))
    guides = [cfg["modules"][item] for item in cfg["pipelines"][name]]
    result = {"pipeline": name, "read": guides, "remote_write": False}
    if name == "book":
        from book import tools
        result["book_tools"] = tools()
    if "voice" in cfg["pipelines"][name]:
        records, _, problem = profile_layers(profile)
        if problem:
            raise ValueError(problem)
        result["confirmed_edits"] = records.get("editorial_choices", {})
    return result


def describe(path):
    data = path.read_bytes()
    text = data.decode("utf-8-sig").strip()
    if not text:
        raise ValueError("empty draft")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return paragraphs, {
        "sha256": sha256(data).hexdigest(),
        "nonspace": len(re.sub(r"\s+", "", text)), "paragraphs": len(paragraphs),
        "headings": len(re.findall(r"(?m)^#{2,6}\s+\S", text)),
        "images": len(re.findall(r"!\[[^\]]*\]\(|<img\b", text, re.I)),
        "reading": reading_view(paragraphs),
    }


def compare(before, after):
    old, a = describe(before)
    new, b = describe(after)
    # A paragraph can shift down because of an insertion. Only a change of order is a move.
    old_left, new_left = set(range(len(old))), set(range(len(new)))
    changes = []
    def pair(i, j, kind):
        old_left.remove(i)
        new_left.remove(j)
        changes.append({"before": i + 1, "after": j + 1, "kind": kind})

    for i, j, size in SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks():
        for k in range(size):
            pair(i + k, j + k, "kept")
    positions = defaultdict(deque)
    for i in sorted(old_left):
        positions[old[i]].append(i)
    for j in sorted(new_left):
        if positions[new[j]]:
            pair(positions[new[j]].popleft(), j, "moved")
    candidates = []
    for i in old_left:
        for j in new_left:
            match = SequenceMatcher(None, old[i], new[j])
            if match.quick_ratio() >= 0.55:
                ratio = match.ratio()
                if ratio >= 0.55:
                    candidates.append((-ratio, i, j))
    for score, i, j in sorted(candidates):
        if i in old_left and j in new_left:
            pair(i, j, "possible_edit")
            changes[-1]["similarity"] = round(-score, 3)
    changes.extend({"before": i + 1, "kind": "removed"} for i in sorted(old_left))
    changes.extend({"after": j + 1, "kind": "added"} for j in sorted(new_left))
    return {"draft": a, "final": b, "alignment": changes}


def remember(args):
    if not args.confirm or not args.rule.strip() or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", args.key):
        raise ValueError("requires an author-confirmed rule and stable key")
    evidence = compare(args.before, args.after)
    if evidence["draft"]["sha256"] == evidence["final"]["sha256"]:
        raise ValueError("identical samples carry no edit evidence")
    value = {"rule": args.rule.strip(), "scope": args.scope, "source_sha256":
             [evidence[k]["sha256"] for k in ("draft", "final")]}
    return record_command(argparse.Namespace(profile=args.profile, skill_id="lov-article-creator",
                          path="records.editorial_choices." + args.key, confirm=True,
                          value=json.dumps(value, ensure_ascii=False)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("verify")
    subs.add_parser("list")
    route = subs.add_parser("plan")
    route.add_argument("task")
    route.add_argument("--profile", type=Path)
    for action in ("compare", "remember"):
        command = subs.add_parser(action)
        command.add_argument("before", type=Path)
        command.add_argument("after", type=Path)
        if action == "remember":
            command.add_argument("--profile", type=Path)
            command.add_argument("--key", required=True)
            command.add_argument("--scope", required=True)
            command.add_argument("--rule", required=True)
            command.add_argument("--confirm", action="store_true", required=True)
    args = parser.parse_args()
    try:
        result = {"verify": verify, "list": read_config, "plan": lambda: plan(args.task, args.profile),
                  "compare": lambda: compare(args.before, args.after), "remember": lambda: remember(args)}[args.action]()
    except (OSError, ValueError, PermissionError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
