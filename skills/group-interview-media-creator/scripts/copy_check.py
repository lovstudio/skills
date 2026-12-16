#!/usr/bin/env python3
"""The copy gate for covers, short titles and descriptions: machine-sounding reversal lines and the project's banned terms.

  "$PY" scripts/copy_check.py TEXT [TEXT ...] [--project project.json]
  "$PY" scripts/copy_check.py --file FILE [--project project.json]

Prints why each line fails and exits 1 when any does. In a file, blank lines separate texts and the lines of one text are read as one sentence,
because a cover's two lines are read as one: a reversal split across them still reads as a reversal. The same goes for a line break inside TEXT.

Passing says nothing about whether a line is good. Hooks, width and whether someone actually said it are still judged by a person. Outside any
project only the reversal lines can be checked, and the script says so; a project named by --project or $GROUP_FILM_PROJECT has to load.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import privacy
from project_config import add_project_arg, find_project, load_project


def texts_in(content: str) -> list:
    blocks = re.split(r"\n\s*\n", content.replace("\r\n", "\n"))
    return [t for t in (one_line(b) for b in blocks) if t]


def one_line(text: str) -> str:
    return "".join(line.strip() for line in text.splitlines())


def term_matchers(explicit: str | None) -> tuple:
    if not explicit and not os.environ.get("GROUP_FILM_PROJECT"):
        try:
            find_project()
        except SystemExit:
            print("note: no project.json found, so banned terms were not checked; only reversal lines were")
            return [], []
    return privacy.term_matchers(load_project(explicit))


def main() -> None:
    ap = add_project_arg(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("texts", nargs="*", metavar="TEXT")
    ap.add_argument("--file", help="a text file to check instead of TEXT")
    a = ap.parse_args()
    if bool(a.texts) == bool(a.file):
        ap.error("give TEXT, or --file FILE")
    if a.file:
        file = Path(a.file)
        if not file.is_file():
            raise SystemExit(f"file not found: {file}")
        texts = texts_in(file.read_text(encoding="utf-8"))
    else:
        texts = [t for t in (one_line(x) for x in a.texts) if t]
    if not texts:
        raise SystemExit("nothing to check: every text is empty")
    matchers = term_matchers(a.project)
    failed = 0
    for text in texts:
        problems = privacy.copy_problems(text, matchers)
        if problems:
            failed += 1
            print(f"NO  {text}")
            for p in problems:
                print(f"    {p}")
        else:
            print(f"OK  {text}")
    print(f"{len(texts) - failed} of {len(texts)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
