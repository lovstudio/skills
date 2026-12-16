#!/usr/bin/env python3
"""Resolve the per-article switches shared by the build, cover, and quality scripts.

The share cover is a platform requirement and has no switch. The body opening
hero and the reader-facing cover note are optional blocks: each is decided by
the first source that states it, in the order command line, article manifest,
Skill records in the shared Profile, shared preferences, default (enabled).
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from profile_store import profile_path, read_profile


SKILL_ID = "lov-article-creator"
PREFERENCES_NAMESPACE = "lov_article_creator"
# switch -> (Profile key, manifest block that records an article-level decision)
SWITCHES = {
    "opening_hero": ("opening_hero_enabled", "opening_image"),
    "cover_note": ("cover_note_enabled", "cover_note"),
}


def add_switch_arguments(parser: argparse.ArgumentParser, *names: str) -> None:
    parser.add_argument(
        "--profile",
        type=Path,
        default=None,
        help="shared Profile JSON; defaults to the host Profile",
    )
    for name in names:
        parser.add_argument(
            "--" + name.replace("_", "-"),
            choices=("on", "off"),
            default=None,
            help=f"force the {name.replace('_', ' ')} on or off for this article; "
            "defaults to the manifest record, then the Profile, then on",
        )


def profile_layers(explicit: Path | None) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Return Skill records, shared preferences, and a problem note if the Profile is unreadable."""
    try:
        profile = read_profile(profile_path(explicit))
    except ValueError:
        return {}, {}, "shared Profile could not be read; switches fall back to their defaults"
    skill = profile.get("skills", {})
    skill = skill.get(SKILL_ID, {}) if isinstance(skill, dict) else {}
    records = skill.get("records", {}) if isinstance(skill, dict) else {}
    preferences = profile.get("preferences", {})
    preferences = preferences.get(PREFERENCES_NAMESPACE, {}) if isinstance(preferences, dict) else {}
    return (
        records if isinstance(records, dict) else {},
        preferences if isinstance(preferences, dict) else {},
        "",
    )


def resolve_switch(
    name: str,
    cli: str | None,
    manifest: dict[str, Any] | None,
    records: dict[str, Any],
    preferences: dict[str, Any],
) -> dict[str, Any]:
    """Return {"enabled": bool, "decided_by": str} without leaking local paths."""
    key, block = SWITCHES[name]
    if cli in ("on", "off"):
        return {"enabled": cli == "on", "decided_by": "cli"}
    recorded = manifest.get(block) if isinstance(manifest, dict) else None
    if isinstance(recorded, dict) and isinstance(recorded.get("enabled"), bool):
        return {"enabled": recorded["enabled"], "decided_by": f"manifest:{block}.enabled"}
    if isinstance(records.get(key), bool):
        return {"enabled": records[key], "decided_by": f"profile:skills.{SKILL_ID}.records.{key}"}
    if isinstance(preferences.get(key), bool):
        return {
            "enabled": preferences[key],
            "decided_by": f"profile:preferences.{PREFERENCES_NAMESPACE}.{key}",
        }
    return {"enabled": True, "decided_by": "default"}


def share_logo_enabled(cli: str | None, records: dict[str, Any]) -> bool:
    if cli in ("on", "off"):
        return cli == "on"
    policy = records.get("cover_art_policy", {})
    return not (isinstance(policy, dict) and policy.get("share_cover_logo_enabled") is False)
