#!/usr/bin/env python3
"""Regressions for Chinese punctuation line breaking and for the bookmark outline."""

import contextlib
import importlib.util
import io
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from reportlab.lib import textsplit as TS
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import paragraph as P


ROOT = Path(__file__).resolve().parents[1]
BANNER = ROOT / "assets" / "backcover-banner.jpg"
SPEC = importlib.util.spec_from_file_location("any2pdf_md2pdf_cjk_layout", ROOT / "scripts" / "md2pdf.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)

NO_START = "，。、；：！？）」』】》〉〕｝］％…・"
NO_END = "（「『【《〈〔｛［"
TEXT = ("剪辑这一步交给 ChatCut）；字幕交给 Whisper（本地运行），两边都能导出 SRT。素材按「镜头、口播、空镜」"
        "三类放好。他说：「先完成，再完美。」我们用《一人公司》里的方法……注意：客户的 Logo 和原话，"
        "必须等对方书面同意！如果 API 报 429，等 1 分钟再试；还不行，就换一个 Key。")


def builder(theme="songti-reading"):
    return MODULE.PDFBuilder({"theme": MODULE.load_theme(theme), "page_size": MODULE.A4})


def lines_of(markup, style, width):
    """(text, extraSpace) of each line reportlab breaks the paragraph into."""
    p = MODULE.Paragraph(markup, style)
    p.wrap(width, 10 ** 6)
    bl = p.blPara
    if bl.kind == 0:
        return [("".join(words), extra) for extra, words in bl.lines]
    return [("".join(w.text for w in line.words), line.extraSpace) for line in bl.lines]


class KinsokuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        MODULE.register_fonts("sans")
        if not MODULE._install_kinsoku():
            raise unittest.SkipTest("kinsoku is not installed for this reportlab")
        cls.ST = builder().ST

    def sweep(self, markup, style, widths):
        for width in widths:
            lines = lines_of(markup, style, width)
            texts = [t.strip() for t, _ in lines]
            self.assertEqual(re.sub(r"\s", "", "".join(texts)), re.sub(r"\s", "", TEXT))
            yield width, texts, [extra for _, extra in lines]

    def test_marks_never_open_a_line_and_brackets_never_end_one(self):
        for style in ("body", "tc", "code"):
            for width, texts, _ in self.sweep(MODULE.md_inline(TEXT), self.ST[style], range(90, 460, 3)):
                for t in texts[1:]:
                    self.assertNotIn(t[0], NO_START, f"{style} at {width}pt: {t}")
                for t in texts[:-1]:
                    self.assertNotIn(t[-1], NO_END, f"{style} at {width}pt: {t}")

    def test_single_font_paragraph_uses_the_same_rules(self):
        st = MODULE.ParagraphStyle("plain", fontName="CJK", fontSize=10, leading=14, wordWrap="CJK")
        cjk_only = re.sub(r"[A-Za-z0-9 ]", "", TEXT)
        for width in range(60, 300, 7):
            texts = [t for t, _ in lines_of(cjk_only, st, width)]
            self.assertEqual("".join(texts), cjk_only)
            self.assertFalse([t for t in texts[1:] if t[0] in NO_START], width)

    def test_latin_words_move_whole_in_narrow_cells(self):
        st = self.ST["tc"]
        for width, texts, _ in self.sweep(MODULE.md_inline(TEXT), st, range(70, 240, 2)):
            for word in set(re.findall(r"[A-Za-z]+", TEXT)):
                if stringWidth(word, "Serif", st.fontSize) < width:
                    self.assertTrue(any(word in t for t in texts), f"{word} cut at {width}pt: {texts}")

    def test_hanging_mark_does_not_squeeze_the_line(self):
        for width, texts, extras in self.sweep(MODULE.md_inline(TEXT), self.ST["body"], range(90, 460, 3)):
            self.assertFalse([e for e in extras if e < -1e-6], f"overfull line at {width}pt")

    def test_inline_image_at_line_end_does_not_raise(self):
        img = f'<img src="{BANNER}" width="12" height="10"/>'
        for markup in (MODULE.md_inline("中文" * 6) + img + "Pythonic words",
                       MODULE.md_inline("中文") + " " + img + "Pythonic words here and there"):
            for width in range(40, 200, 5):
                lines_of(markup, self.ST["body"], width)

    def test_splitter_error_falls_back_to_reportlab(self):
        installed = TS.dumbSplit.__globals__  # the md2pdf module that installed the splitters

        def boom(*_):
            raise RuntimeError("boom")

        with patch.dict(installed, {"_kinsoku_dumbSplit": boom}), patch.dict(installed["_KINSOKU"], {"warned": True}):
            self.assertEqual(TS.dumbSplit("中中中，中", [10] * 5, 30), [[0, "中中中"], [10, "，中"]])
        self.assertEqual(TS.dumbSplit("中中中，中", [10] * 5, 30), [[0, "中中中，"], [20, "中"]])

    def test_unchecked_reportlab_keeps_its_own_splitters(self):
        self.assertIsNone(MODULE._kinsoku_unsupported("4.4.10", TS, P))
        self.assertIn("not 4.x", MODULE._kinsoku_unsupported("5.0.1", TS, P))

        class Changed:
            ALL_CANNOT_START = ""

            @staticmethod
            def dumbSplit(word, widths, maxWidths, hyphen=None):
                return []

        self.assertIn("changed dumbSplit", MODULE._kinsoku_unsupported("4.4.10", Changed, P))
        stock = (TS.dumbSplit, P.cjkFragSplit)
        err = io.StringIO()
        with patch.object(MODULE, "_KINSOKU", {}), patch("reportlab.Version", "5.0.0"), \
                contextlib.redirect_stderr(err):
            self.assertFalse(MODULE._install_kinsoku())
        self.assertEqual((TS.dumbSplit, P.cjkFragSplit), stock)
        self.assertIn("WARN", err.getvalue())

    def test_tables_and_code_wrap_like_prose(self):
        self.assertEqual({self.ST[k].wordWrap for k in ("th", "tc", "code")}, {"CJK"})


def outline(md, theme):
    """Outline entries, the final page of every destination, and where each heading was drawn."""
    seen = {"outline": [], "dest": {}, "heading": {}, "mark": {}}

    class RecordingDoc(MODULE.BaseDocTemplate):
        def afterFlowable(self, f):
            if isinstance(f, MODULE.ChapterMark):
                seen["mark"][f.key] = self.page
            key = getattr(f, "anchor", None) or getattr(f, "_anchor", None)
            if key:
                seen["heading"][key] = self.page

    bind, add = Canvas.bookmarkPage, Canvas.addOutlineEntry

    def bookmark(canv, key, *a, **k):
        seen["dest"][key] = canv.getPageNumber()
        return bind(canv, key, *a, **k)

    def entry(canv, title, key, level=0, closed=None):
        seen["outline"].append((title, key, level))
        return add(canv, title, key, level, closed)

    cfg = {"theme": MODULE.load_theme(theme), "page_size": MODULE.A4, "title": "回归", "cover": True,
           "toc": True, "banner": "", "input_dir": str(ROOT), "code_max_lines": 30, "heading_top_spacer": 5}
    with tempfile.TemporaryDirectory() as tmp, patch.object(MODULE, "BaseDocTemplate", RecordingDoc), \
            patch.object(Canvas, "bookmarkPage", bookmark), patch.object(Canvas, "addOutlineEntry", entry), \
            contextlib.redirect_stdout(io.StringIO()):
        MODULE.PDFBuilder(cfg).build(md, str(Path(tmp) / "out.pdf"))
    return seen


def chapters(n, h3=True):
    """Chapters whose headings walk down the page, so some land at its bottom."""
    filler = "填充正文，用来把后面的标题推到页面底部附近，看书签是否跟着标题走。"
    out = []
    for k in range(1, n + 1):
        out.append(f"## 第 {k} 章\n\n" + "\n\n".join(filler * (1 + k % 3) for _ in range(k)))
        if h3:
            out.append(f"### {k}.1 小节\n\n{filler * 3}")
    return "\n\n".join(out)


class BookmarkTests(unittest.TestCase):
    def assert_on_heading_page(self, seen):
        self.assertTrue(seen["heading"])
        for key, page in seen["heading"].items():
            self.assertEqual(seen["dest"][key], page, key)

    def test_without_h1_chapters_are_top_level_and_sections_one_below(self):
        for theme in ("songti-reading", "warm-academic", "consulting-navy"):
            seen = outline(chapters(14), theme)
            levels = [(title, lvl) for title, _, lvl in seen["outline"]]
            self.assertEqual(len(levels), 28, theme)
            self.assertEqual([lvl for _, lvl in levels], [1 if t[0].isdigit() else 0 for t, _ in levels], theme)
            self.assert_on_heading_page(seen)

    def test_destination_follows_a_heading_pushed_past_its_mark(self):
        seen = outline(chapters(30, h3=False), "songti-reading")
        moved = [k for k, page in seen["mark"].items() if seen["heading"].get(k, page) != page]
        self.assertTrue(moved, "no heading left its mark behind; the test would pass vacuously")
        self.assert_on_heading_page(seen)

    def test_h1_keeps_chapters_one_level_below(self):
        md = "# 报告\n\n导言。\n\n# 第一部分\n\n" + chapters(4) + "\n\n# 第二部分\n\n" + chapters(2)
        seen = outline(md, "warm-academic")
        levels = [(title.split()[0], lvl) for title, _, lvl in seen["outline"]]
        self.assertEqual(levels[:5], [("报告", 0), ("第一部分", 0), ("第", 1), ("1.1", 2), ("第", 1)])
        self.assert_on_heading_page(seen)

    def test_only_h3_headings_stay_flat(self):
        seen = outline("\n\n".join(f"### 节 {k}\n\n正文。" for k in range(4)), "songti-reading")
        self.assertEqual([lvl for *_, lvl in seen["outline"]], [0, 0, 0, 0])


if __name__ == "__main__":
    unittest.main()
