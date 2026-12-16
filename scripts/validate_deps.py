#!/usr/bin/env python3
"""Validate relationships and public pricing fields in skills.yaml.

Rules:
  - Every name in depends_on / related must exist in skills.yaml.
  - related must be symmetric: if A lists B, B must list A.
  - depends_on graph must be acyclic.
  - Public product prices must use Credits fields and Credits-only copy.

Run standalone; both render-marketplace.py and render-readme.py import
validate() so CI rejects bad states before regenerating outputs.
"""
from __future__ import annotations

import sys
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
YAML_PATH = ROOT / "skills.yaml"

FIAT_PRICE_KEYS = {
    "price_cny",
    "list_price_cny",
    "launch_price_cny",
    "price_range_cny",
    "price_usd",
    "list_price_usd",
    "launch_price_usd",
    "price_range_usd",
}
PUBLIC_COPY_FIELDS = {
    "tagline_en",
    "tagline_zh",
    "delivery_unit_en",
    "delivery_unit_zh",
    "value_en",
    "value_zh",
    "anchor_en",
    "anchor_zh",
    "basis_en",
    "basis_zh",
    "boundary_en",
    "boundary_zh",
    "maintenance_en",
    "maintenance_zh",
    "review_trigger_en",
    "review_trigger_zh",
}
FIAT_COPY = re.compile(r"(?:¥|￥|CNY|RMB|人民币|HK\$|US\$|[$€£]\s*\d)", re.IGNORECASE)


def load_skills() -> list[dict]:
    with YAML_PATH.open() as f:
        return yaml.safe_load(f)["skills"]


def validate(skills: list[dict]) -> list[str]:
    errors: list[str] = []
    by_name = {s["name"]: s for s in skills}
    ranks = set()
    families = {}

    for s in skills:
        if "portfolio" not in s:
            continue
        name, product = s["name"], s["portfolio"]
        if not isinstance(product, dict):
            errors.append(f"{name}.portfolio: expected a mapping")
            continue
        rank = product.get("rank")
        if type(rank) is not int or rank < 1 or rank in ranks:
            errors.append(f"{name}.portfolio: expected a unique positive rank")
        else:
            ranks.add(rank)
        for key in ("zh", "en", "label_zh", "label_en", "summary_zh", "summary_en"):
            if not isinstance(product.get(key), str) or not product[key].strip():
                errors.append(f"{name}.portfolio: missing {key}")
        members = product.get("members")
        if not isinstance(members, list) or not all(isinstance(x, str) for x in members):
            errors.append(f"{name}.portfolio: expected member IDs")
            continue
        for ref in [name, *members]:
            target = by_name.get(ref)
            if not target or target.get("test") or (target.get("pricing") or {}).get("visibility") == "internal":
                errors.append(f"{name}.portfolio: unknown or non-public member {ref}")
            if ref in families:
                errors.append(f"{name}.portfolio: {ref} already listed in {families[ref]}")
            families[ref] = name

    for s in skills:
        name = s["name"]
        pricing = s.get("pricing") or {}
        # Paid Skills are private sources behind an entitlement-gated download;
        # the old per-entry delivery modes no longer exist.
        for key in ("encrypted_bundle", "public_source"):
            if key in s:
                errors.append(f"{name}.{key}: retired; paid Skills are delivered by lovstudio.ai after purchase")
        if s.get("paid") and (not isinstance(s.get("repo"), str) or not s["repo"].strip()):
            errors.append(f"{name}.repo: paid Skills need their private source repository")
        for key in FIAT_PRICE_KEYS.intersection(s):
            errors.append(f"{name}.{key}: public product prices must use Credits")
        for key in FIAT_PRICE_KEYS.intersection(pricing):
            errors.append(f"{name}.pricing.{key}: public product prices must use Credits")

        for key in PUBLIC_COPY_FIELDS:
            value = s.get(key)
            if isinstance(value, str) and FIAT_COPY.search(value):
                errors.append(f"{name}.{key}: public product pricing copy must use Credits")
            value = pricing.get(key)
            if isinstance(value, str) and FIAT_COPY.search(value):
                errors.append(f"{name}.pricing.{key}: public product pricing copy must use Credits")

        for field in ("depends_on", "related"):
            for ref in s.get(field) or []:
                if ref not in by_name:
                    errors.append(f"{name}.{field}: unknown skill '{ref}'")
                if ref == name:
                    errors.append(f"{name}.{field}: self-reference")

        for ref in s.get("related") or []:
            if ref in by_name:
                back = by_name[ref].get("related") or []
                if name not in back:
                    errors.append(
                        f"related asymmetry: {name} → {ref} but {ref} does not list {name}"
                    )

    # DFS cycle detection on depends_on graph.
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {s["name"]: WHITE for s in skills}

    def visit(n: str, path: list[str]) -> None:
        if color[n] == GRAY:
            cycle = path[path.index(n):] + [n]
            errors.append(f"depends_on cycle: {' → '.join(cycle)}")
            return
        if color[n] == BLACK:
            return
        color[n] = GRAY
        for dep in by_name[n].get("depends_on") or []:
            if dep in by_name:
                visit(dep, path + [n])
        color[n] = BLACK

    for s in skills:
        if color[s["name"]] == WHITE:
            visit(s["name"], [])

    return errors


def main() -> int:
    errors = validate(load_skills())
    if errors:
        print("Dependency validation failed:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print("Dependency validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
