#!/usr/bin/env python3
"""Keep a film's published numbers next to the film, and compare films.

A rule only earns its place if films made with it travel further than films
made without it. This CLI appends platform readings to a JSON Lines ledger and
prints the latest reading per film and platform with simple rates, so the next
film starts from numbers instead of impressions.

Standard library only.

Usage
  retro.py add --file metrics.jsonl --film "片名" --platform bilibili --views 1200 \
      [--likes 36 --shares 4 --comments 2 --favorites 9 --completion 0.31] \
      [--published-at 2026-01-01T20:00:00+08:00] [--read-at ISO] [--source "公开接口"] [--note "..."]
  retro.py report --file metrics.jsonl [--file other.jsonl ...] [--film "片名"] [--format table|json]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

COUNT_FIELDS = ["views", "likes", "shares", "comments", "favorites"]


def parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def load(paths: List[str]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for name in paths:
        path = Path(name)
        if not path.is_file():
            raise FileNotFoundError(name)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{name}:{number}: {exc}") from exc
            if isinstance(row, dict) and row.get("film") and row.get("platform"):
                rows.append(row)
    return rows


def cmd_add(args: argparse.Namespace) -> int:
    read_at = parse_time(args.read_at) if args.read_at else datetime.now(timezone.utc).astimezone()
    row: Dict[str, Any] = {
        "schema": "documentary-metrics/v1",
        "film": args.film,
        "platform": args.platform,
        "read_at": read_at.isoformat(timespec="seconds"),
    }
    if args.published_at:
        row["published_at"] = parse_time(args.published_at).isoformat(timespec="seconds")
    for field in COUNT_FIELDS:
        value = getattr(args, field)
        if value is not None:
            if value < 0:
                print(f"error: --{field} cannot be negative", file=sys.stderr)
                return 2
            row[field] = value
    if args.completion is not None:
        if not 0.0 <= args.completion <= 1.0:
            print("error: --completion is a share between 0 and 1", file=sys.stderr)
            return 2
        row["completion"] = args.completion
    if "views" not in row:
        print("error: --views is required", file=sys.stderr)
        return 2
    if args.source:
        row["source"] = args.source
    if args.note:
        row["note"] = args.note
    path = Path(args.file[0])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"recorded film={args.film} platform={args.platform} views={row['views']} file={path}")
    return 0


def summarize(rows: List[Dict[str, Any]], film: Optional[str]) -> List[Dict[str, Any]]:
    latest: Dict[tuple, Dict[str, Any]] = {}
    published: Dict[tuple, str] = {}
    for row in rows:
        if film and row["film"] != film:
            continue
        key = (row["film"], row["platform"])
        if row.get("published_at"):
            published[key] = row["published_at"]
        if key not in latest or parse_time(row["read_at"]) >= parse_time(latest[key]["read_at"]):
            latest[key] = row
    out: List[Dict[str, Any]] = []
    for key, row in sorted(latest.items()):
        views = row.get("views", 0)
        item: Dict[str, Any] = {"film": key[0], "platform": key[1], "read_at": row["read_at"], "views": views}
        for field in COUNT_FIELDS[1:]:
            if field in row:
                item[field] = row[field]
                item[field[:-1] + "_rate"] = round(row[field] / views, 4) if views else None
        if "completion" in row:
            item["completion"] = row["completion"]
        if key in published:
            days = (parse_time(row["read_at"]) - parse_time(published[key])).total_seconds() / 86400.0
            if days > 0:
                item["days_since_publish"] = round(days, 1)
                item["views_per_day"] = round(views / days, 1)
        out.append(item)
    return out


def cmd_report(args: argparse.Namespace) -> int:
    try:
        rows = load(args.file)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    summary = summarize(rows, args.film)
    if args.format == "json":
        print(json.dumps({"schema": "documentary-retro/v1", "readings": len(rows), "latest": summary}, ensure_ascii=False, indent=2))
        return 0
    if not summary:
        print("没有读数。先用 add 记一次。")
        return 0
    header = ["片子", "平台", "读取时间", "播放", "点赞", "转发", "评论", "收藏", "完播", "发布后天数", "日均播放"]
    print(" | ".join(header))
    print(" | ".join("---" for _ in header))
    for item in summary:
        completion = f"{item['completion']:.0%}" if "completion" in item else "—"
        print(" | ".join(str(v) for v in [
            item["film"], item["platform"], item["read_at"][:16], item["views"],
            item.get("likes", "—"), item.get("shares", "—"), item.get("comments", "—"), item.get("favorites", "—"),
            completion, item.get("days_since_publish", "—"), item.get("views_per_day", "—"),
        ]))
    print("\n只有同一平台、发布后天数相近的读数才好比。数字说明走了多远，不说明为什么。")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Record and compare published numbers for documentary films.")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="Append one platform reading")
    add.add_argument("--file", action="append", required=True, help="JSON Lines ledger to append to")
    add.add_argument("--film", required=True)
    add.add_argument("--platform", required=True, help="e.g. wechat-channels, bilibili, douyin, xiaohongshu, youtube")
    for field in COUNT_FIELDS:
        add.add_argument("--" + field, type=int)
    add.add_argument("--completion", type=float, help="Completion rate as a share between 0 and 1")
    add.add_argument("--published-at", default="", help="ISO time the film went public on this platform")
    add.add_argument("--read-at", default="", help="ISO time of the reading (default: now)")
    add.add_argument("--source", default="", help="Where the numbers were read from")
    add.add_argument("--note", default="")
    add.set_defaults(func=cmd_add)

    rep = sub.add_parser("report", help="Latest reading per film and platform")
    rep.add_argument("--file", action="append", required=True, help="One or more ledgers; repeat to compare films")
    rep.add_argument("--film", default="")
    rep.add_argument("--format", choices=["table", "json"], default="table")
    rep.set_defaults(func=cmd_report)

    args = parser.parse_args(argv)
    if args.command == "report" and not args.film:
        args.film = None
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
