#!/usr/bin/env python3
"""Regression tests for read_claude_session.py against a synthetic Claude data tree."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "read_claude_session.py"
LOCAL = "local_aaaaaaaa-1111-2222-3333-444444444444"
CLI_OLD = "bbbbbbbb-1111-2222-3333-444444444444"
CLI_NEW = "cccccccc-1111-2222-3333-444444444444"
OTHER = "local_dddddddd-1111-2222-3333-444444444444"
FAKE_KEY = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2"


def rec(kind: str, ts: str, content, **extra):
    data = {"type": kind, "timestamp": ts, "cwd": "/work/demo", "message": {"role": kind, "content": content}}
    data.update(extra)
    return data


def write_jsonl(path: Path, records) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    lines.insert(1, "{not json")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build(root: Path) -> tuple:
    home = root / "claude"
    app = root / "app"
    project = home / "projects" / "-work-demo"
    write_jsonl(project / f"{CLI_OLD}.jsonl", [
        {"type": "api-request-blob", "blob": "x" * 50},
        rec("user", "2026-12-01T00:00:00Z", "<system-reminder>noise</system-reminder>\n第一段：请整理笔记"),
        rec("assistant", "2026-12-01T00:00:01Z", [{"type": "thinking", "thinking": "secret plan"},
                                                  {"type": "text", "text": "好的，开始整理。"}]),
    ])
    write_jsonl(project / f"{CLI_NEW}.jsonl", [
        rec("user", "2026-12-02T00:00:00Z", "请修复 bug"),
        rec("user", "2026-12-02T00:00:00Z", [{"type": "text", "text": "Base directory for this skill"}], isMeta=True),
        rec("assistant", "2026-12-02T00:00:01Z", [
            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": f"export OPENAI_API_KEY={FAKE_KEY}", "description": "设置环境"}},
            {"type": "tool_use", "id": "t2", "name": "Edit", "input": {"file_path": "/work/demo/app.py", "old_string": "a", "new_string": "b"}},
        ]),
        rec("user", "2026-12-02T00:00:02Z", [
            {"type": "tool_result", "tool_use_id": "t1", "content": "```inner fence```\n" + "y" * 500, "is_error": True},
            {"type": "tool_result", "tool_use_id": "t2", "content": [{"type": "text", "text": "edited"}]},
        ]),
        rec("assistant", "2026-12-02T00:00:03Z", [{"type": "text", "text": "侧链内容"}], isSidechain=True),
        {"type": "system", "subtype": "compact_boundary", "timestamp": "2026-12-02T00:00:04Z"},
        rec("user", "2026-12-02T00:00:04Z", "This session is being continued from a previous conversation.",
            isCompactSummary=True, isVisibleInTranscriptOnly=True),
        rec("assistant", "2026-12-02T00:00:05Z", [{"type": "text", "text": "bug 已修复。"},
                                                  {"type": "tool_use", "id": "t3", "name": "Read", "input": {"file_path": "/x"}}]),
    ])
    write_jsonl(project / CLI_NEW / "subagents" / "agent-1.jsonl", [
        rec("user", "2026-12-02T00:00:01Z", "子代理任务"),
        rec("assistant", "2026-12-02T00:00:02Z", [{"type": "text", "text": "子代理完成"}]),
    ])
    meta_dir = app / "acct" / "org"
    meta_dir.mkdir(parents=True)
    (meta_dir / f"{LOCAL}.json").write_text(json.dumps({
        "sessionId": LOCAL, "cliSessionId": CLI_NEW, "priorCliSessionIds": [CLI_OLD],
        "title": "整理笔记与修复", "cwd": "/work/demo", "lastActivityAt": 1764633600000,
    }, ensure_ascii=False), encoding="utf-8")
    (meta_dir / f"{OTHER}.json").write_text(json.dumps({
        "sessionId": OTHER, "cliSessionId": "eeeeeeee-1111-2222-3333-444444444444",
        "title": "整理笔记与修复（副本）", "lastActivityAt": 1764633500000,
    }, ensure_ascii=False), encoding="utf-8")
    return home, app


def run(home: Path, app: Path, *args: str, env: dict = None):
    full_env = dict(os.environ)
    full_env.pop("CLAUDE_CODE_HOST_SESSION_ID", None)
    full_env.pop("CLAUDE_CODE_SESSION_ID", None)
    full_env.update(env or {})
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args, "--claude-home", str(home), "--app-data", str(app)],
        capture_output=True, text=True, env=full_env,
    )


def main() -> int:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        home, app = build(root)
        link = "claude://claude.ai/epitaxy/" + LOCAL

        result = run(home, app, "--link", "--json", env={"CLAUDE_CODE_SESSION_ID": CLI_NEW})
        assert result.returncode == 0, result.stderr
        data = json.loads(result.stdout)
        assert data["link"] == link and data["cli_session_ids"] == [CLI_OLD, CLI_NEW], data
        assert LOCAL in data["handoff"], data

        for target in (link, LOCAL, CLI_OLD, "整理笔记与修复", str(home / "projects" / "-work-demo" / f"{CLI_NEW}.jsonl")):
            result = run(home, app, target, "--json")
            assert result.returncode == 0, (target, result.stderr)
            report = json.loads(result.stdout)
            assert report["local_id"] == LOCAL, (target, report)

        report = json.loads(run(home, app, LOCAL, "--json").stdout)
        assert report["prompts"] == 2, report
        assert report["tool_calls"] == 3 and report["tool_errors"] == 1, report
        assert report["pending_tool_calls"] == 1 and report["compactions"] == 1, report
        assert report["files_touched"] == ["/work/demo/app.py"], report
        assert report["skipped"] == {"malformed_lines": 3, "sidechain_skipped": 1, "injected_skipped": 1}, report
        assert len(report["transcripts"][1]["subagent_transcripts"]) == 1, report
        assert report["turns"][0]["prompt"] == "第一段：请整理笔记", report
        assert report["turns"][-1]["latest"] == "bug 已修复。", report

        full = run(home, app, link, "--full", "--clip", "120")
        assert full.returncode == 0, full.stderr
        text = full.stdout
        assert "记录段 1/2" in text and "记录段 2/2" in text, text
        assert "会话在此处压缩" in text and "压缩摘要" in text, text
        assert "secret plan" not in text and "侧链内容" not in text and "Base directory" not in text, text
        assert FAKE_KEY not in text and "OPENAI_API_KEY=[已隐去" in text, text
        assert "````\n```inner fence```" in text, text
        assert "（已截断，原文" in text, text
        assert "子代理记录 · subagents/agent-1.jsonl" in text and "子代理完成" in text, text

        bare = run(home, app, link, "--full", "--no-tools", "--no-redact")
        assert "工具调用 ·" not in bare.stdout and "工具结果" not in bare.stdout and "bug 已修复。" in bare.stdout, bare.stdout

        ambiguous = run(home, app, "整理笔记")
        assert ambiguous.returncode == 2 and OTHER in ambiguous.stderr, ambiguous

        missing = run(home, app, "local_ffffffff-1111-2222-3333-444444444444")
        assert missing.returncode == 1 and "没有会话" in missing.stderr, missing

        inside = run(home, app, LOCAL, "--full", "--out", str(home / "projects" / "dump.md"))
        assert inside.returncode == 1 and "不往 Claude 数据目录" in inside.stderr, inside
        out = root / "handoff" / "session.md"
        first = run(home, app, LOCAL, "--full", "--out", str(out))
        assert first.returncode == 0 and out.read_text(encoding="utf-8").startswith("# Claude 会话"), first
        again = run(home, app, LOCAL, "--full", "--out", str(out))
        assert again.returncode == 1 and "--force" in again.stderr, again
        assert run(home, app, LOCAL, "--full", "--out", str(out), "--force").returncode == 0

        locked = root / "locked"
        locked.mkdir()
        locked.chmod(0o500)
        try:
            denied = run(home, app, LOCAL, "--full", "--out", str(locked / "session.md"))
        finally:
            locked.chmod(0o700)
        assert denied.returncode == 1 and "无法访问" in denied.stderr and "Traceback" not in denied.stderr, denied

        listing = run(home, app, "--list", "整理")
        assert listing.stdout.splitlines()[0].startswith(LOCAL), listing.stdout

        outside = run(home, app, "--link")
        assert outside.returncode == 1 and "不在 Claude Code 会话里" in outside.stderr, outside
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
