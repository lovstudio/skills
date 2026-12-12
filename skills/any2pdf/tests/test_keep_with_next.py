#!/usr/bin/env python3
"""Regressions for headings orphaned at the page bottom and for image caption modes."""

import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "md2pdf.py"
BANNER = ROOT / "assets" / "backcover-banner.jpg"
SPEC = importlib.util.spec_from_file_location("any2pdf_md2pdf_keep_with_next", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)

# Section k starts on a fresh page (H2 page break) with k one-line paragraphs, so the
# sweep walks the heading across every vertical position, including the page bottom.
SWEEP = range(1, 46)


def filler(n):
    return "\n\n".join(f"第 {k + 1} 段填充正文，用来把后面的小标题推到页面底部附近。" for k in range(n))


def table(rows):
    body = "\n".join(f"| 第 {k + 1} 行 | 数据 {k + 1} | 说明 {k + 1} |" for k in range(rows))
    return f"| 列一 | 列二 | 列三 |\n|---|---|---|\n{body}"


def sections(kind, block):
    return "\n\n".join(f"## {kind} {k:02d}\n\n{filler(k)}\n\n{block(k)}\n\n收尾正文。" for k in SWEEP)


def render(md, theme="warm-academic"):
    placements = []

    class RecordingDoc(MODULE.BaseDocTemplate):
        def afterFlowable(self, flowable):
            placements.append((self.page, flowable))

    MODULE._outline_level[0] = -1
    cfg = {
        "theme": MODULE.load_theme(theme), "page_size": MODULE.A4, "title": "回归",
        "cover": True, "toc": False, "banner": "", "input_dir": str(ROOT),
        "code_max_lines": 30, "heading_top_spacer": 5,
    }
    with tempfile.TemporaryDirectory() as tmp, patch.object(MODULE, "BaseDocTemplate", RecordingDoc), \
            contextlib.redirect_stdout(io.StringIO()):
        MODULE.PDFBuilder(cfg).build(md, str(Path(tmp) / "out.pdf"))
    return placements


def text_of(flowable):
    return flowable.getPlainText().strip() if isinstance(flowable, MODULE.Paragraph) else None


def pairs(placements, heading, partner):
    """(heading page, page of the first partner flowable after it, page of the filler before it) per section.

    `heading` is a text prefix of a heading Paragraph, or a predicate for other heading flowables."""
    is_heading = heading if callable(heading) else lambda f: (text_of(f) or "").startswith(heading)
    out = []
    for i, (page, f) in enumerate(placements):
        if not is_heading(f):
            continue
        before = next(p for p, g in reversed(placements[:i]) if (text_of(g) or "").startswith("第 "))
        after = next(p for p, g in placements[i + 1:] if partner(g))
        out.append((page, after, before))
    return out


class HeadingKeepWithNextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        md = "# 回归\n\n" + "\n\n".join([
            sections("短表", lambda k: f"#### 短表标题 {k:02d}\n\n{table(3)}"),
            sections("长表", lambda k: f"#### 长表标题 {k:02d}\n\n{table(60)}"),
            sections("插图", lambda k: f"#### 插图标题 {k:02d}\n\n![插图 {k:02d}]({BANNER})"),
            sections("段落", lambda k: f"### 段落标题 {k:02d}\n\n" + "紧跟三级标题的正文。" * 30),
        ])
        cls.placements = render(md)

    def assert_same_page(self, prefix, partner):
        rows = pairs(self.placements, prefix, partner)
        self.assertEqual(len(rows), len(SWEEP))
        orphans = [k for k, (h, p, _) in zip(SWEEP, rows) if h != p]
        self.assertEqual(orphans, [], f"{prefix} separated from its content at sections {orphans}")
        moved = [k for k, (h, _, b) in zip(SWEEP, rows) if h != b]
        self.assertTrue(moved, "sweep never reached the page bottom; the test would pass vacuously")
        return moved

    def test_h4_stays_with_short_table(self):
        self.assert_same_page("短表标题", lambda f: isinstance(f, MODULE.Table))

    def test_h4_stays_with_image(self):
        self.assert_same_page("插图标题", lambda f: isinstance(f, MODULE.RLImage))

    def test_h3_stays_with_paragraph_despite_trailing_spacer(self):
        self.assert_same_page("段落标题", lambda f: (text_of(f) or "").startswith("紧跟三级标题"))

    def test_long_table_splits_instead_of_pushing_heading_to_next_page(self):
        short = self.assert_same_page("短表标题", lambda f: isinstance(f, MODULE.Table))
        long = self.assert_same_page("长表标题", lambda f: isinstance(f, MODULE.Table))
        # Only the header and first body row must fit next to the heading, so a 60-row
        # table moves the heading to a new page no more often than a 3-row table does.
        self.assertLessEqual(len(long), len(short))

    def test_image_caption_stays_with_image(self):
        rows = pairs(self.placements, "插图标题", lambda f: isinstance(f, MODULE.RLImage))
        captions = pairs(self.placements, "插图标题", lambda f: getattr(getattr(f, "style", None), "name", "") == "Caption")
        self.assertEqual([p for _, p, _ in rows], [p for _, p, _ in captions])


class SectionBannerKeepWithNextTests(unittest.TestCase):
    def test_banner_stays_with_following_paragraph(self):
        # consulting-navy H2s are inline SectionBanners with no page break, so the
        # growing filler alone walks each banner down to the page bottom.
        md = "# 回归\n\n" + "\n\n".join(f"{filler(k)}\n\n## 色块 {k:02d}\n\n紧跟色块标题的正文。" for k in SWEEP)
        rows = pairs(render(md, "consulting-navy"), lambda f: isinstance(f, MODULE.SectionBanner),
                     lambda f: (text_of(f) or "").startswith("紧跟色块标题"))
        self.assertEqual(len(rows), len(SWEEP))
        orphans = [k for k, (h, p, _) in zip(SWEEP, rows) if h != p]
        self.assertEqual(orphans, [], f"banner separated from its content at sections {orphans}")
        moved = [k for k, (h, _, b) in zip(SWEEP, rows) if h != b]
        self.assertTrue(moved, "sweep never reached the page bottom; the test would pass vacuously")


class ImageCaptionModeTests(unittest.TestCase):
    def caption(self, mode, src, alt):
        builder = MODULE.PDFBuilder({"theme": MODULE.load_theme("warm-academic"), "page_size": MODULE.A4,
                                     "image_captions": mode} if mode else
                                    {"theme": MODULE.load_theme("warm-academic"), "page_size": MODULE.A4})
        return builder._image_caption(src, alt)

    def test_default_keeps_alt_as_caption(self):
        self.assertEqual(self.caption(None, "a.png", "架构图"), "架构图")
        self.assertEqual(self.caption("alt", 'a.png "图 1"', "架构图"), "架构图")

    def test_title_mode_uses_only_explicit_markdown_title(self):
        self.assertEqual(self.caption("title", 'a.png "图 1 来源：内部"', "架构图"), "图 1 来源：内部")
        self.assertEqual(self.caption("title", "<my fig.png> '图 2'", "架构图"), "图 2")
        self.assertEqual(self.caption("title", "a.png", "架构图"), "")

    def test_none_mode_drops_captions(self):
        self.assertEqual(self.caption("none", 'a.png "图 1"', "架构图"), "")

    def run_main(self, frontmatter, *argv):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "in.md"
            md.write_text(f"---\n{frontmatter}\n---\n\n# T\n\n正文\n", encoding="utf-8")
            seen = {}
            with patch.object(MODULE.PDFBuilder, "build", lambda self, *_: seen.update(self.cfg)), \
                    patch.object(sys, "argv", ["md2pdf.py", "-i", str(md), *argv]), \
                    contextlib.redirect_stderr(io.StringIO()):
                MODULE.main()
            return seen["image_captions"]

    def test_frontmatter_and_cli_resolution(self):
        self.assertEqual(self.run_main("title: T"), "alt")
        self.assertEqual(self.run_main("image-captions: Title"), "title")
        self.assertEqual(self.run_main("image_captions: none"), "none")
        self.assertEqual(self.run_main("image-captions: none", "--image-captions", "alt"), "alt")
        with self.assertRaises(SystemExit):
            self.run_main("image-captions: bogus")


if __name__ == "__main__":
    unittest.main()
