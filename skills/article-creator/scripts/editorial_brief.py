"""Check private editorial constraints against a draft without publishing the brief."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from article_text import FENCE, NON_READER, without_targets

MODES = ("auto", "case-study", "benchmark")
EVIDENCE = ("conditions", "result", "limitation")
FIELDS = {"mode", "title", "excerpt", "verbatim", "questions", *EVIDENCE}
H2 = re.compile(r"^##[ \t]+(.+?)[ \t]*$", re.MULTILINE)


def input_digest(article: str, title: str, excerpt: str) -> str:
    text = json.dumps([article, title, excerpt], ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def check_brief(article: str, brief: object, title: str, excerpt: str) -> dict:
    """Return only non-sensitive counts and a digest. Never interpolate private text in errors."""
    if not isinstance(brief, dict) or not brief or brief.keys() - FIELDS:
        raise ValueError("empty or unknown editorial brief fields")
    mode = brief.get("mode", "auto")
    if mode not in MODES:
        raise ValueError("unknown editorial mode")
    for name, field in (("title", title), ("excerpt", excerpt)):
        if name in brief and (not nonempty(brief[name]) or brief[name] != field):
            raise ValueError(f"locked {name} changed")
    if "title" in brief and not re.search(r"^# " + re.escape(title) + r"$", article, re.M):
        raise ValueError("locked title differs from Markdown H1")

    passages = brief.get("verbatim", [])
    questions = brief.get("questions", [])
    for name, items in (("verbatim", passages), ("questions", questions)):
        if name in brief and (not isinstance(items, list) or not items):
            raise ValueError(f"{name} must be a nonempty list")
    # Do not count a passage retained only in an editor's HTML comment.
    visible = NON_READER.sub("", article)
    cursor = 0
    for index, passage in enumerate(passages, 1):
        if not nonempty(passage) or visible.count(passage) != 1 or visible.find(passage) < cursor:
            raise ValueError(f"verbatim[{index}] changed, repeated or out of order")
        cursor = visible.index(passage) + len(passage)

    # Check the same visible evidence in an unsectioned note and a full report.
    prose = FENCE.sub("", visible)
    prose = without_targets(re.sub(r"(?m)^[ \t]*::[A-Za-z].*$|<[^>\n]+>", "", prose))
    headings = list(H2.finditer(prose))
    intro = prose[:headings[0].start()] if headings else prose
    seen = set()
    for index, item in enumerate(questions, 1):
        if (not isinstance(item, dict) or set(item) not in ({"question", "answer"}, {"question", "heading", "answer"})
                or not all(nonempty(value) for value in item.values())):
            raise ValueError(f"questions[{index}] needs question, answer and optionally heading")
        question = item["question"]
        if intro.count(question) != 1 or question in seen:
            raise ValueError(f"questions[{index}] missing or ambiguous in opening")
        seen.add(question)
        if "heading" not in item:
            # A short post may end with a separate H2 for the author bio.
            if intro.partition(question)[2].count(item["answer"]) != 1:
                raise ValueError(f"questions[{index}] inline answer missing or ambiguous before first H2")
            continue
        matches = [i for i, heading in enumerate(headings) if heading[1] == item["heading"]]
        if len(matches) != 1:
            raise ValueError(f"questions[{index}] needs one matching H2")
        i = matches[0]
        end = headings[i + 1].start() if i + 1 < len(headings) else len(prose)
        if item["answer"] not in prose[headings[i].end():end]:
            raise ValueError(f"questions[{index}] answer missing in its section")

    for key in EVIDENCE:
        if mode == "case-study" or key in brief:
            if not nonempty(brief.get(key)) or brief[key] not in prose:
                raise ValueError(f"editorial evidence missing in article: {key}")
    if mode == "case-study" and len({brief[key] for key in EVIDENCE}) != len(EVIDENCE):
        raise ValueError("case-study requires three distinct evidence excerpts")
    return {
        "mode": mode,
        "verbatim_count": len(passages),
        "question_count": len(questions),
        "input_sha256": input_digest(article, title, excerpt),
    }


def verify_receipt(article: str, manifest: dict) -> str:
    """Return the declared mode only when the check still covers the packaged text."""
    if "editorial_review" not in manifest:
        return "auto"
    receipt = manifest["editorial_review"]
    if (not isinstance(receipt, dict) or receipt.get("mode") not in MODES
            or any(type(receipt.get(k)) is not int or receipt[k] < 0
                   for k in ("verbatim_count", "question_count"))):
        raise ValueError("invalid editorial review receipt")
    expected = input_digest(article, manifest.get("title", ""), manifest.get("excerpt", ""))
    if receipt.get("input_sha256") != expected:
        raise ValueError("editorial review is stale; rebuild with the approved --editorial-brief")
    return receipt["mode"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--article", type=Path, required=True)
    parser.add_argument("--editorial-brief", type=Path, required=True)
    parser.add_argument("--title", default="")
    parser.add_argument("--excerpt", default="")
    args = parser.parse_args()
    try:
        receipt = check_brief(args.article.read_text(encoding="utf-8"),
                              json.loads(args.editorial_brief.read_text(encoding="utf-8")),
                              args.title, args.excerpt)
    except (OSError, UnicodeError):
        parser.error("cannot read article or private brief as UTF-8")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(receipt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
