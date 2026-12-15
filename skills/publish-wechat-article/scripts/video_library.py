#!/usr/bin/env python3
"""Check one reviewed video. Only an explicit, file-bound upload can write to WeChat."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from article_media import verify_transfer
from publish_via_gateway import (DEFAULT_GATEWAY_BASE, GatewayPublishError, WechatGatewayClient,
                                 resolve_env_manager_path, resolve_managed_secrets)
from reuse_editor import compact, fingerprint, read_json

BRIDGE = Path(__file__).with_name("ui") / "video-library.mjs"
REPORT = "video-result "
HASH = re.compile("[0-9a-f]{64}")


class Blocked(ValueError):
    """Only report fixed diagnostic codes."""


def require(ok, code):
    if not ok:
        raise Blocked(code)


def video_file(folder, label):
    root = folder.resolve()
    verify_transfer(root)
    rows = [row for row in read_json(root / "editor/files.json") if row["label"] == label]
    require(len(rows) == 1, "ambiguous_attachment")
    row = rows[0]
    path = (root / row["file"]).resolve()
    require(root in path.parents and path.is_file() and path.suffix.lower() == ".mp4", "expected_mp4")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    require(digest == row["sha256"], "file_changed")
    binding = root / "editor/bindings.json"
    known = set()
    if binding.exists():
        entries = read_json(binding)["entries"]
        require(isinstance(entries, list), "invalid_binding")
        for entry in entries:
            if entry["label"] == label or entry["fileHash"] == digest:
                require(entry["type"] == "video" and entry["fileHash"] == digest
                        and HASH.fullmatch(entry["mediaHash"]), "binding_changed")
                known.add(entry["mediaHash"])
    require(len(known) <= 1, "conflicting_bindings")
    return path, digest, next(iter(known), None), row["after"]


def inventory(client):
    """Reject incomplete, overlapping or moving pages. Never retry a write."""
    rows, seen, total = [], set(), None
    while total is None or len(rows) < total:
        page = client.list_videos(len(rows))
        items = page["item_list"]
        if total is None:
            total = page["total_count"]
            require(type(total) is int and 0 <= total <= 10000, "library_size")
        require(isinstance(items, list) and len(items) == page["item_count"] <= 20
                and total == page["total_count"] and len(rows) + len(items) <= total
                and (items or not total), "library_changed")
        for item in items:
            key = item["media_id"]
            require(isinstance(key, str) and key and key not in seen, "library_changed")
            seen.add(key)
            require(isinstance(item["name"], str) and isinstance(item.get("vid", ""), str), "invalid_item")
            rows.append(item)
    return rows


def select(rows, title, known):
    matches = [v for v in rows if compact(v["name"]) == title]
    require(len(matches) <= 1, "duplicate_title")
    if known:
        bound = [v for v in rows if v.get("vid") and fingerprint(v["vid"]) == known]
        require(len(bound) == 1 and bound == matches, "binding_not_matched")
    return next(iter(matches), None)


def classify(item):
    if item is None:
        return "not_found"
    if not re.fullmatch(r"wxv_[0-9]+", item.get("vid", "")):
        return "other_video_id"
    return "candidate" if item.get("cover_url") else "cover_pending"


def reservation(state, app, digest, title, create=False):
    """One permanent local attempt guard per account/file and account/title."""
    parent = state / fingerprint(app)
    keys = [parent / digest, parent / fingerprint(["title", title])]
    if not create:
        return any(k.exists() for k in keys)
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    for key in keys:
        try:
            fd = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise Blocked("attempt_exists") from None
        with os.fdopen(fd, "w") as handle:
            json.dump(dict(fileHash=digest, titleHash=fingerprint(title), started=int(time.time())), handle)
            handle.flush()
            os.fsync(handle.fileno())
    return True


def browser(config):
    try:
        guide = subprocess.run(["ego-browser", "skill"], capture_output=True, text=True, timeout=15)
        require(guide.returncode == 0 and "[ego-browser:skill] end of guide" in guide.stdout, "ego_guide")
        code = "const cfg = " + json.dumps(config, ensure_ascii=True) + ";\n" + BRIDGE.read_text()
        proc = subprocess.run(["ego-browser", "nodejs"], input=code, capture_output=True,
                              text=True, timeout=300 if config["mode"] == "upload" else 75)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Blocked("browser_unavailable") from exc
    lines = [s[len(REPORT):] for s in (proc.stdout + "\n" + proc.stderr).splitlines() if s.startswith(REPORT)]
    require(proc.returncode == 0 and len(lines) == 1, "browser_unknown")
    data = json.loads(lines[0])
    if data.get("status") == "blocked":
        code = data.get("code", "")
        raise Blocked(code if re.fullmatch("[a-z_]{1,48}", code) else "browser_unknown")
    require(data.get("status") in ("approved", "pending", "unverified", "not_visible",
                                   "form_ready", "save_requested"), "browser_unknown")
    return data["status"]


def run(args, client, state, ui=browser, pause=time.sleep):
    path, digest, known, anchor = video_file(args.folder, args.label)
    title = compact(args.title)
    require(title and title == args.title and len(title) <= 64, "invalid_title")
    upload = args.upload_sha256 is not None
    require(not (upload and args.check_form), "mode_conflict")
    require(not upload or (digest == args.upload_sha256 and args.confirm_rights
                           and args.agree_video_rules), "approval_required")
    require(not (upload or args.check_form) or args.space, "space_required")
    if args.space is not None:
        require(args.space > 0 and compact(args.account_name or ""), "account_required")
    attempted = reservation(state, client.app_id, digest, title)
    before = inventory(client)
    item = select(before, title, known)
    result = dict(fileHash=digest, library=classify(item), moderation="unchecked", attempted=attempted,
                  playbackVerified=False, draftChanged=False)
    if not item and attempted:
        result["library"] = "attempt_unresolved"
    config = dict(space=args.space, account=compact(args.account_name or ""), title=title,
                  # Match the logged-in library to the API without exporting account credentials.
                  controls=[fingerprint(r["vid"]) for r in before[:20] if r.get("vid")])
    if upload or args.check_form:
        require(not item, "already_listed")
        require(not attempted, "attempt_exists")
        require(config["controls"], "library_identity_unavailable")
        require(1 <= args.cover_index <= 10, "invalid_cover")
        if args.check_form:
            require(ui(dict(config, mode="form")) == "form_ready", "form_unverified")
            return dict(result, form="ready")
        reservation(state, client.app_id, digest, title, create=True)
        result["attempted"] = True
        saved = ui(dict(config, mode="upload", source=str(path), sha=digest,
                        cover=args.cover_index, agreementFor=args.upload_sha256))
        require(saved == "save_requested", "save_unverified")
        for delay in (0, 2, 5, 10):
            if delay:
                pause(delay)
            current = inventory(client)
            item = select(current, title, None)
            if item:
                require(all(v["media_id"] != item["media_id"] and
                            (not item.get("vid") or v.get("vid") != item["vid"]) for v in before),
                        "old_identity")
                break
        if not item:
            return dict(result, library="attempt_unresolved")
        result["library"] = classify(item)
        config["controls"] = [fingerprint(item.get("vid"))] if item.get("vid") else []
    if item and item.get("vid"):
        media_hash = fingerprint(item["vid"])
        if args.space:
            result["moderation"] = ui(dict(config, mode="audit", expected=media_hash))
        if result["library"] == "candidate" and result["moderation"] == "approved":
            result["bindingForReview"] = dict(label=args.label, type="video", fileHash=digest,
                                              anchor=anchor, title=title, mediaHash=media_hash)
            result["bindingMatched"] = known == media_hash
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    for key in ("label", "title", "app-id", "wechat-secret-locator", "gateway-key-locator"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--env-manager-script")
    parser.add_argument("--space", type=int)
    parser.add_argument("--account-name")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check-form", action="store_true", help="Inspect an empty form without selecting a file")
    modes.add_argument("--upload-sha256", help="Authorize one upload for this exact approved attachment")
    parser.add_argument("--confirm-rights", action="store_true")
    parser.add_argument("--agree-video-rules", action="store_true")
    parser.add_argument("--cover-index", type=int, default=4, help="One-based recommended cover, default 4")
    args = parser.parse_args(argv)
    try:
        secrets = resolve_managed_secrets(env_manager_script=resolve_env_manager_path(args.env_manager_script),
                                         wechat_secret_locator=args.wechat_secret_locator,
                                         gateway_key_locator=args.gateway_key_locator)
        client = WechatGatewayClient(DEFAULT_GATEWAY_BASE, args.app_id, secrets)
        state = Path.home() / ".local/state/lov-publish-wechat-article/video-attempts"
        result = run(args, client, state)
    except (Blocked, GatewayPublishError, OSError, ValueError, KeyError, IndexError,
            AttributeError, TypeError) as exc:
        result = dict(library="blocked", code=str(exc) if isinstance(exc, Blocked) else type(exc).__name__,
                      playbackVerified=False, recovery="先只读核对素材库与上传页，禁止自动重传。")
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result["library"] in ("blocked", "attempt_unresolved") else 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
