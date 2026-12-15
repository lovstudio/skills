#!/usr/bin/env python3
"""Local text checks. Never print the submitted prompt or silently shorten it."""
import argparse
import json
import re
import sys
from pathlib import Path


RISKS = {
    "context_reference": re.compile(
        r"照(?:着)?(?:刚才|上次|上一版)|按(?:之前|上次|刚才)(?:的|那)|"
        r"如上所述|参考上文|这版照旧|跟上次一样|"
        r"\b(?:as (?:above|before)|per our (?:previous )?conversation|same as last time)\b",
        re.IGNORECASE,
    ),
    "local_path": re.compile(r"(?:/(?:Users|home)/[^\s/]+/|[A-Za-z]:\\Users\\[^\\\n]+\\|file://)"),
    "possible_secret": re.compile(
        r"(?:authorization\s*:\s*bearer\s+\S+|(?:api[_-]?key|access[_-]?token|xsec_token)"
        r"\s*[=:]\s*\S+|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----)", re.I,
    ),
}


def evaluate(text, maximum=None, unit="chars"):
    lengths = {
        "chars": len(text),
        "utf16": len(text.encode("utf-16-le")) // 2,
        "utf8": len(text.encode("utf-8")),
    }
    errors, warnings = [], []
    if not text.strip():
        errors.append("empty_prompt")
    if maximum is not None and lengths[unit] > maximum:
        errors.append("over_limit")
    for kind, pattern in RISKS.items():
        lines = [n for n, line in enumerate(text.splitlines(), 1) if pattern.search(line)]
        if lines:
            warnings.append({"check": kind, "lines": lines})
    return {"lengths": lengths, "unit": unit, "limit": maximum, "errors": errors,
            "review": warnings, "editorial_quality": "not_measured"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", default="-", help="UTF-8 file or - for stdin")
    parser.add_argument("--max-chars", type=int, help="limit in the selected unit")
    parser.add_argument("--unit", choices=("chars", "utf16", "utf8"), default="chars",
                        help="Unicode code points (default), UTF-16 units, or UTF-8 bytes")
    parser.add_argument("--strict", action="store_true", help="also fail for review flags")
    args = parser.parse_args()
    if args.max_chars is not None and args.max_chars < 1:
        parser.error("expected a positive limit")
    try:
        raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
        text = raw.decode("utf-8-sig")
    except (UnicodeError, OSError):
        print(json.dumps({"errors": ["unreadable_utf8"]}), file=sys.stderr)
        return 2
    result = evaluate(text, args.max_chars, args.unit)
    print(json.dumps(result, ensure_ascii=False))
    return int(bool(result["errors"] or (args.strict and result["review"])))


if __name__ == "__main__":
    sys.exit(main())
