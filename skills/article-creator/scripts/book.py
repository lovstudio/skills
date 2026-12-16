#!/usr/bin/env python3
"""Start a standalone manuscript. Locate the optional licensed typesetter without running it."""
import argparse
import json
from pathlib import Path
import yaml


def single_line(value):
    if not value.strip() or any(ord(c) < 32 for c in value):
        raise ValueError("use a non-empty, single-line title or audience")
    return value.strip()


def init(root, title, reader, chapters):
    title, reader = map(single_line, (title, reader))
    names = [single_line(ch) for ch in chapters]
    if not names:
        raise ValueError("provide a chapter")
    root.mkdir()
    src = root / "src"
    src.mkdir()

    def write(path, text):
        path.write_text(text + "\n", encoding="utf-8")

    # JSON strings are valid TOML basic strings and protect quotes in the title.
    write(root / "book.toml", '[book]\ntitle = ' + json.dumps(title, ensure_ascii=False) + '\nsrc = "src"')
    write(root / "typeset.yaml", yaml.safe_dump({"title": title, "chapters": list(range(1, len(names)+1))},
                                               allow_unicode=True, sort_keys=False))
    summary, outline, progress = ["# Summary\n"], [f"# {title}\n\n读者　{reader}\n"], ["# 续写记录\n"]
    for number, name in enumerate(names, 1):
        folder = src / f"chapter-{number:02}"
        folder.mkdir()
        write(folder / "README.md", "# " + name + "\n")
        label = name.replace("\\","\\\\").replace("[",r"\[").replace("]",r"\]")
        summary.append(f"- [{label}]({folder.name}/README.md)")
        outline.append(f"## {number}　{name}\n\n要回答的问题\n\n读者已经知道什么\n\n本章用到的材料\n")
        progress.append(f"## {number}　{name}\n\n待写\n")
    for path, lines in [(src / "SUMMARY.md", summary), (root / "OUTLINE.md", outline),
                        (root / "BOOK_SUMMARY.md", progress)]:
        write(path, "\n".join(lines))
    write(root / "glossary.md", "# 全书术语与首次出现位置\n")
    return {"book": str(root), "chapters": len(names), "remote_write": False}


def tools(roots=None):
    if roots is None:
        roots = [Path(__file__).resolve().parents[2], Path.home()/".agents/skills", Path.home()/".codex/skills"]
    required = ["references/workflow.md", "scripts/build-pdf.py", "scripts/build-docx.py",
                "scripts/pdfcheck.py", "scripts/booklib.py", "templates/typeset.yaml", "templates/header.tex"]
    for base in roots:
        book = base / "lov-write-professional-book"
        if all((book / f).is_file() for f in required):
            return {"typesetter": str(book.resolve()), "files": required, "remote_write": False}
    return {"typesetter": None, "install": "npx lovstudio skills add write-professional-book --project",
            "remote_write": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    new = commands.add_parser("init")
    new.add_argument("directory", type=Path)
    new.add_argument("--title", required=True)
    new.add_argument("--reader", required=True)
    new.add_argument("--chapter", action="append", required=True)
    commands.add_parser("tools")
    args = parser.parse_args()
    try:
        data = tools() if args.action == "tools" else init(args.directory, args.title, args.reader, args.chapter)
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
