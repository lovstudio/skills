#!/usr/bin/env python3
"""Deterministic tests for the mobile info card CLI.

These cover template assembly, brand resolution, canvas math, and the audit
scoring rules. Browser-dependent checks stay in the Skill workflow because they
need Playwright and a real render; the one exception is rendered-line
measurement, which is skipped when Playwright or Chromium is unavailable.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import infographic_cli as cli  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - environment dependent
    sync_playwright = None


def good_measurement(**overrides):
    measurement = {
        "canvas": {
            "w": 1080,
            "h": 1440,
            "ratio": "3:4",
            "template": "single-claim",
            "series_index": "1",
            "series_size": "1",
            "background": "rgb(247, 244, 239)",
        },
        "text_entries": [
            {"role": "title", "text": "标题", "font_size": 72, "font_weight": "700",
             "contrast": 12.0, "lines": [8], "max_units": 8, "rect": {"x": 88, "y": 96, "w": 900, "h": 90}},
            {"role": "body", "text": "正文", "font_size": 40, "font_weight": "450",
             "contrast": 7.0, "lines": [18], "max_units": 18, "rect": {"x": 88, "y": 300, "w": 900, "h": 60}},
        ],
        "overflow": [],
        "out_of_bounds": [],
        "safe_violations": [],
        "counts": {
            "claims": 1,
            "sources": 3,
            "encodings": 1,
            "encodings_linked": 1,
            "annotations": 1,
            "skeletons": 0,
            "blocks": 2,
        },
        "logo": {"present": True, "natural_w": 320, "natural_h": 109},
        "attribution": "Powered by · lovstudio.ai/skills/mobile-infographic",
        "page_mark": "1/3",
        "visible_text_length": 120,
        "title": "信息图主题示例",
    }
    measurement.update(overrides)
    return measurement


class CanvasMathTests(unittest.TestCase):
    def test_ratios_use_fixed_1080_width(self):
        for ratio, (width, height) in cli.RATIOS.items():
            self.assertEqual(width, 1080, ratio)
            if ratio == "long":
                self.assertEqual(height, 0, ratio)
            else:
                self.assertGreaterEqual(height, width, ratio)

    def test_page_mark(self):
        self.assertEqual(cli.page_mark(2, 3), "2/3")
        self.assertEqual(cli.page_mark(1, 1), "1/1")

    def test_png_size_reads_case_asset(self):
        asset = cli.SKILL_ROOT / "cases" / "assets" / "harness-action-guide-01.png"
        self.assertEqual(cli.png_size(asset), (2160, 2880))

    def test_device_pixel_snapping_keeps_capture_exact(self):
        for value in (4188.0469, 1440.0, 1234.567, 5738.999):
            snapped = cli.snap_to_device_pixels(value, 2)
            self.assertEqual(round(snapped * 2), round(value * 2), value)

class TemplateAssemblyTests(unittest.TestCase):
    def test_every_template_renders_without_leftover_tokens(self):
        brand = json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8"))
        for template in cli.TEMPLATES:
            html = cli.build_card_html(
                template=template,
                ratio="3:4",
                title="标题",
                claim="结论",
                eyebrow="标签",
                source="来源",
                source_id="S1",
                brand=brand,
                series_index=1,
                series_size=3,
            )
            self.assertNotIn("{{", html, template)
            self.assertIn("data-card", html)
            self.assertIn('data-ratio="3:4"', html)
            self.assertIn('data-series-size="3"', html)
            self.assertEqual(html.count("data-claim"), 1, template)
            self.assertRegex(html, r'class="claim"[^>]*data-claim')
            self.assertNotRegex(html, r'card-title[^>]*data-claim')
            self.assertIn("data:image/png;base64,", html)
            self.assertNotIn('data-role="source"', html, template)
            self.assertIn('data-style="stage"', html, template)
            self.assertNotIn("{{ACCENT_DEEP}}", html, template)
            self.assertNotIn('class="appendix', html.split("</style>")[-1], template)

    def test_base_css_ships_the_matrix_component(self):
        css = (cli.ASSETS_DIR / "card-base.css").read_text(encoding="utf-8")
        for selector in (".matrix {", ".mx-cell {", ".mx-head {", ".mx-sym {", ".mx-num {", ".mx-bar {", ".mx-c4 {"):
            self.assertIn(selector, css)

    def test_metric_focus_opens_with_a_hero_number(self):
        brand = json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8"))
        html = cli.build_card_html(
            template="metric-focus", ratio="long", title="标题", claim="结论", eyebrow="标签",
            source="来源", source_id="S1", brand=brand, series_index=1, series_size=1,
        )
        self.assertIn('class="hero"', html)
        self.assertIn('class="hero-value"', html)

    def test_paper_style_keeps_the_brand_palette(self):
        brand = json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8"))
        html = cli.build_card_html(
            template="single-claim", ratio="long", title="标题", claim="结论", eyebrow="标签",
            source="来源", source_id="S1", brand=brand, series_index=1, series_size=1, style="paper",
        )
        self.assertIn('data-style="paper"', html)
        self.assertIn(f"--paper: {brand['paper']};", html)
        palette = cli.style_palette("paper", brand)
        self.assertIn(f"--accent-ink: {palette['accent_ink']};", html)
        # the brand accent ink is kept when it already reads on the accent tint, else darkened just enough
        self.assertGreaterEqual(cli.contrast_ratio(palette["accent_ink"], palette["accent_soft"]), 4.5)

    def test_long_ratio_leaves_height_to_content(self):
        brand = json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8"))
        html = cli.build_card_html(
            template="single-claim",
            ratio="long",
            title="标题",
            claim="结论",
            eyebrow="标签",
            source="来源",
            source_id="S1",
            brand=brand,
            series_index=1,
            series_size=1,
        )
        self.assertIn("--canvas-height: 0px", html)

    def _build(self, brand: dict) -> str:
        return cli.build_card_html(
            template="single-claim",
            ratio="3:4",
            title="标题",
            claim="结论",
            eyebrow="标签",
            source="来源：群聊记录",
            source_id="S1",
            brand=brand,
            series_index=1,
            series_size=1,
        )

    def test_credit_link_is_opt_in_and_drops_scheme(self):
        brand = dict(json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8")))
        brand["credit_link"] = True
        html = self._build(brand)
        self.assertNotIn("https://lovstudio.ai", html)  # scheme is stripped
        self.assertIn("lovstudio.ai/skills/mobile-infographic", html)
        self.assertNotIn("<a href", html)  # a PNG cannot be clicked

    def test_default_footer_is_logo_only(self):
        # provenance ships in source.md, so the packaged footer stays empty
        brand = dict(json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8")))
        html = self._build(brand)
        self.assertIn('<span class="attribution" data-attribution></span>', html)

    def test_credit_can_be_omitted(self):
        brand = dict(json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8")))
        brand["credit"] = ""
        brand["credit_link"] = False
        html = self._build(brand)
        self.assertIn('<span class="attribution" data-attribution></span>', html)

    def test_bar_rows_become_bars_with_length_encoding(self):
        brand = dict(json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8")))
        html = cli.build_card_html(
            template="bar-ranking",
            ratio="long",
            title="最受欢迎的是继续做事的那类城",
            claim="前三类合计 41 人",
            eyebrow="调研",
            source="来源：群聊记录",
            source_id="S1",
            brand=brand,
            series_index=1,
            series_size=1,
            rows=cli.build_bar_rows(
                [
                    "01 新海|25|New Harbor · AI 进入工作|早＊ · 南艺 89|voice",
                    "04 新界|13|Nexus · 低税低监管|刘＊畅 · Cakinna|civic",
                ],
                "S1",
            ),
        )
        self.assertIn('data-encoding="长度 = 数值"', html)
        self.assertIn("bar-head", html)
        self.assertIn("bar-desc", html)
        self.assertIn("bar-note", html)
        self.assertIn('style="width:100.0%"', html)
        self.assertIn('style="width:52.0%"', html)
        self.assertIn("（25 人）", html)
        self.assertIn('bar-track"><span class="bar-fill" style="width:100.0%"></span></span>\n            <span class="bar-value"', html)
        # three stacked full-width lines: head, metric, roster (no side-by-side columns)
        self.assertNotIn("bar-line", html)
        self.assertNotIn("data-source-ref=\"{{SOURCE_ID}}\"", html)


class StylePaletteTests(unittest.TestCase):
    def setUp(self):
        self.brand = json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8"))

    def test_default_style_is_stage(self):
        self.assertEqual(cli.DEFAULT_STYLE, "stage")
        self.assertEqual(cli.STYLES[0], "stage")

    def test_every_style_keeps_text_contrast(self):
        for style in cli.STYLES:
            for accent in (None, "#D97757", "#2F6FEB", "#F5C518"):
                palette = cli.style_palette(style, self.brand, accent)
                self.assertGreaterEqual(cli.contrast_ratio(palette["ink"], palette["paper"]), 7, (style, accent))
                self.assertGreaterEqual(cli.contrast_ratio(palette["muted"], palette["paper"]), 4.5, (style, accent))
                self.assertGreaterEqual(cli.contrast_ratio(palette["accent_ink"], palette["paper"]), 4.5, (style, accent))
                self.assertGreaterEqual(cli.contrast_ratio(palette["accent_ink"], palette["accent_soft"]), 4.5, (style, accent))
                self.assertGreaterEqual(cli.contrast_ratio("#FFFFFF", palette["accent_deep"]), 4.5, (style, accent))

    def test_stage_is_dark_and_vivid_is_light(self):
        self.assertLess(cli.relative_luminance(cli.style_palette("stage", self.brand)["paper"]), 0.05)
        self.assertGreater(cli.relative_luminance(cli.style_palette("vivid", self.brand)["paper"]), 0.8)

    def test_accent_override_wins(self):
        palette = cli.style_palette("stage", self.brand, "#2f6feb")
        self.assertEqual(palette["accent"], "#2F6FEB")

    def test_unknown_style_is_rejected(self):
        with self.assertRaises(SystemExit):
            cli.style_palette("neon", self.brand)

    def test_stage_uses_logo_on_dark_when_given(self):
        brand = dict(self.brand)
        brand["logo_on_dark"] = "data:image/png;base64,REFSSw=="
        html = cli.build_card_html(
            template="single-claim", ratio="long", title="标题", claim="结论", eyebrow="标签",
            source="来源", source_id="S1", brand=brand, series_index=1, series_size=1,
        )
        self.assertIn("data:image/png;base64,REFSSw==", html)


class BrandResolutionTests(unittest.TestCase):
    def test_explicit_profile_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "brand.json"
            path.write_text(json.dumps({"name": "测试品牌", "accent": "#123456"}), encoding="utf-8")
            brand, origin = cli.resolve_brand(str(path))
            self.assertEqual(brand["name"], "测试品牌")
            self.assertEqual(brand["accent"], "#123456")
            self.assertTrue(origin.startswith("flag:"))

    def test_env_profile_is_used_when_no_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "brand.json"
            path.write_text(json.dumps({"name": "环境品牌"}), encoding="utf-8")
            os.environ["SKILL_MOBILE_INFOGRAPHIC_BRAND_PROFILE"] = str(path)
            try:
                brand, origin = cli.resolve_brand(None)
            finally:
                os.environ.pop("SKILL_MOBILE_INFOGRAPHIC_BRAND_PROFILE", None)
            self.assertEqual(brand["name"], "环境品牌")
            self.assertTrue(origin.startswith("env:"))

    def test_shared_profile_brand_scope_overrides_packaged_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "profile.json"
            shared.write_text(
                json.dumps({"brand": {"name": "共享品牌", "site": "https://example.com"}}),
                encoding="utf-8",
            )
            os.environ["SKILL_PROFILE_PATH"] = str(shared)
            try:
                brand, origin = cli.resolve_brand(None)
            finally:
                os.environ.pop("SKILL_PROFILE_PATH", None)
            self.assertEqual(brand["name"], "共享品牌")
            self.assertEqual(brand["site"], "https://example.com")
            self.assertTrue(origin.startswith("shared-profile:"))

    def test_logo_resolves_to_data_url(self):
        brand = json.loads((cli.ASSETS_DIR / "brand-profile.json").read_text(encoding="utf-8"))
        self.assertTrue(cli.logo_data_url(brand).startswith("data:image/png;base64,"))


class AuditScoringTests(unittest.TestCase):
    def audit(self, measurement, **kwargs):
        defaults = {"ratio_expected": cli.RATIOS["3:4"], "image_px": (2160, 2880), "scale": 2}
        defaults.update(kwargs)
        checks, _ = cli.audit_measurements(measurement, **defaults)
        return {check["id"]: check for check in checks}

    def test_clean_card_passes_every_check(self):
        checks = self.audit(good_measurement())
        failed = [check_id for check_id, check in checks.items() if check["status"] == "fail"]
        self.assertEqual(failed, [])

    def test_small_text_is_critical(self):
        measurement = good_measurement()
        measurement["text_entries"][1]["font_size"] = 24
        checks = self.audit(measurement)
        self.assertEqual(checks["font_floor"]["status"], "fail")
        self.assertEqual(checks["font_floor"]["level"], "critical")

    def test_overlong_line_fails(self):
        measurement = good_measurement()
        measurement["text_entries"][1]["max_units"] = 40
        checks = self.audit(measurement)
        self.assertEqual(checks["line_length"]["status"], "fail")

    def test_ellipsis_truncation_is_a_warning_not_overflow(self):
        measurement = good_measurement()
        measurement["overflow"] = [
            {"tag": "span", "cls": "attribution", "ellipsis": True, "dy": 0, "dx": 12}
        ]
        checks = self.audit(measurement)
        self.assertEqual(checks["overflow"]["status"], "pass")
        self.assertEqual(checks["truncation"]["status"], "fail")
        self.assertEqual(checks["truncation"]["level"], "warning")

    def test_clipping_is_critical(self):
        measurement = good_measurement()
        measurement["overflow"] = [
            {"tag": "div", "cls": "card-body", "ellipsis": False, "clips": True, "dy": 40, "dx": 0}
        ]
        checks = self.audit(measurement)
        self.assertEqual(checks["overflow"]["status"], "fail")
        self.assertEqual(checks["overflow"]["level"], "critical")

    def test_glyph_overflow_without_clipping_is_a_warning(self):
        measurement = good_measurement()
        measurement["overflow"] = [
            {"tag": "span", "cls": "metric-value", "ellipsis": False, "clips": False, "dy": 18, "dx": 0}
        ]
        checks = self.audit(measurement)
        self.assertEqual(checks["overflow"]["status"], "pass")
        self.assertEqual(checks["glyph_overflow"]["status"], "fail")
        self.assertEqual(checks["glyph_overflow"]["level"], "warning")

    def test_two_claims_fail_the_single_claim_rule(self):
        measurement = good_measurement()
        measurement["counts"]["claims"] = 2
        checks = self.audit(measurement)
        self.assertEqual(checks["single_claim"]["status"], "fail")

    def test_no_claim_line_is_allowed(self):
        measurement = good_measurement()
        measurement["counts"]["claims"] = 0
        checks = self.audit(measurement)
        self.assertEqual(checks["single_claim"]["status"], "pass")

    def test_unlinked_encoding_fails_evidence_linkage(self):
        measurement = good_measurement()
        measurement["counts"]["encodings"] = 3
        measurement["counts"]["encodings_linked"] = 2
        checks = self.audit(measurement)
        self.assertEqual(checks["evidence_linkage"]["status"], "fail")

    def test_series_page_must_match_declared_index(self):
        measurement = good_measurement()
        measurement["canvas"]["series_size"] = "3"
        measurement["page_mark"] = "1/2"
        checks = self.audit(measurement)
        self.assertEqual(checks["series_page"]["status"], "fail")

    def test_long_card_has_no_height_ceiling(self):
        measurement = good_measurement()
        measurement["canvas"]["ratio"] = "long"
        measurement["canvas"]["h"] = 9600
        checks, context = cli.audit_measurements(measurement, cli.RATIOS["long"], None, 2)
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["long_height"]["status"], "pass")
        self.assertIn("9600", by_id["long_height"]["detail"])
        self.assertEqual(context["canvas_px"]["height"], 9600)

    def test_bar_order_is_checked_per_chart_group(self):
        measurement = good_measurement(bars=[
            {"label": "监控", "value": 10, "group": 0},
            {"label": "影响行动", "value": 9, "group": 0},
            {"label": "阿里", "value": 15100, "group": 1},
            {"label": "Moonshot", "value": 2300, "group": 1},
        ])
        checks = self.audit(measurement)
        self.assertEqual(checks["bar_order"]["status"], "pass")

    def test_bar_order_fails_inside_one_group(self):
        measurement = good_measurement(bars=[
            {"label": "监控", "value": 9, "group": 0},
            {"label": "影响行动", "value": 10, "group": 0},
        ])
        checks = self.audit(measurement)
        self.assertEqual(checks["bar_order"]["status"], "fail")

    def test_unparsed_bar_value_fails(self):
        measurement = good_measurement(bars=[
            {"label": "监控", "value": None, "group": 0},
        ])
        checks = self.audit(measurement)
        self.assertEqual(checks["bar_value"]["status"], "fail")

    def test_bar_value_reads_bracketed_numbers(self):
        for text, want in [("（178235 人）", 178235), ("(17.8 万)", 17.8), ("1,234 次", 1234), (" 42 起", 42)]:
            self.assertEqual(cli.parse_bar_value(text), want)
        self.assertIsNone(cli.parse_bar_value("约十人"))

    def test_scaffolded_bar_values_pass_their_own_audit(self):
        rows = cli.build_bar_rows(["新海|25|说明|名单|voice", "新界|13|说明|名单|civic"], "S1")
        texts = re.findall(r'<span class="bar-value"[^>]*>([^<]*)</span>', "\n".join(rows))
        self.assertEqual(len(texts), 2)
        measurement = good_measurement(bars=[
            {"label": "新海", "value_text": texts[0], "group": 0},
            {"label": "新界", "value_text": texts[1], "group": 0},
        ])
        checks = self.audit(measurement)
        self.assertEqual(checks["bar_value"]["status"], "pass")
        self.assertEqual(checks["bar_order"]["status"], "pass")

    def test_bare_number_title_fails(self):
        checks = self.audit(good_measurement(title="44 起"))
        self.assertEqual(checks["title_is_subject"]["status"], "fail")

    def test_subject_title_passes(self):
        checks = self.audit(good_measurement(title="七类 AI 滥用与蒸馏指控"))
        self.assertEqual(checks["title_is_subject"]["status"], "pass")

    def test_filler_title_fails(self):
        checks = self.audit(good_measurement(title="七类 AI 滥用要点速览"))
        self.assertEqual(checks["title_filler"]["status"], "fail")

    def test_image_size_mismatch_fails(self):
        checks = self.audit(good_measurement(), image_px=(1080, 1440))
        self.assertEqual(checks["image_size"]["status"], "fail")

    def test_proportional_columns_pass_scale_integrity(self):
        measurement = good_measurement()
        measurement["scales"] = [{"kind": "columns", "items": [
            {"label": "a", "value": 0.38, "size": 68}, {"label": "b", "value": 2.02, "size": 360},
        ]}]
        self.assertEqual(self.audit(measurement)["scale_integrity"]["status"], "pass")

    def test_disproportionate_split_fails_scale_integrity(self):
        measurement = good_measurement()
        measurement["scales"] = [{"kind": "split", "items": [
            {"label": "segment 1", "value": 1.47, "size": 658}, {"label": "segment 2", "value": 0.55, "size": 400},
        ]}]
        checks = self.audit(measurement)
        self.assertEqual(checks["scale_integrity"]["status"], "fail")
        self.assertEqual(checks["scale_integrity"]["level"], "error")

    def test_unparsed_column_value_fails_scale_integrity(self):
        measurement = good_measurement()
        measurement["scales"] = [{"kind": "columns", "items": [
            {"label": "a", "value": float("nan"), "size": 68}, {"label": "b", "value": 2.0, "size": 360},
        ]}]
        self.assertEqual(self.audit(measurement)["scale_integrity"]["status"], "fail")

    def test_sources_on_the_card_are_flagged(self):
        measurement = good_measurement()
        measurement["counts"]["source_blocks"] = 2
        checks = self.audit(measurement)
        self.assertEqual(checks["source_offcard"]["status"], "fail")
        self.assertEqual(checks["source_offcard"]["level"], "warning")

    def test_card_without_sources_passes_source_offcard(self):
        measurement = good_measurement()
        measurement["counts"]["source_blocks"] = 0
        checks = self.audit(measurement)
        self.assertEqual(checks["source_offcard"]["status"], "pass")

    def test_score_threshold_and_deductions(self):
        self.assertEqual(cli.SCORE_THRESHOLD, 85)
        self.assertEqual(cli.SCORE_DEDUCTION["critical"], 12)
        measurement = good_measurement()
        measurement["counts"]["skeletons"] = 2
        checks = self.audit(measurement)
        self.assertEqual(checks["skeleton_replaced"]["status"], "fail")


@unittest.skipUnless(sync_playwright, "Playwright is not installed")
class LineMeasurementTests(unittest.TestCase):
    """`line_length` is a property of the rendered line, so it needs a real layout."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.playwright = sync_playwright().start()
            cls.browser = cls.playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            raise unittest.SkipTest(f"Chromium is not available: {exc}") from exc
        cls.page = cls.browser.new_page(viewport={"width": 1080, "height": 1600})

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def measure(self, body: str) -> dict:
        # nowrap keeps every paragraph on one rendered line unless it breaks explicitly
        self.page.set_content(
            '<article data-card style="width:1080px;font-size:20px;white-space:nowrap">'
            f"{body}</article>"
        )
        return self.page.evaluate(cli.MEASURE_JS)

    @staticmethod
    def entry(measured: dict, prefix: str) -> dict:
        return next(item for item in measured["text_entries"] if item["text"].startswith(prefix))

    def line_length(self, measured: dict) -> dict:
        checks, _ = cli.audit_measurements(measured, None, None, 2)
        return {check["id"]: check for check in checks}["line_length"]

    def test_inline_children_count_toward_the_same_line(self):
        # 10 + 10 + 10 characters on one line: each piece is short, the line is not
        measured = self.measure(
            '<p data-role="body">前半句十个字前半句十<b>加粗的十个字加粗的十</b>后半句十个字后半句十</p>'
        )
        self.assertEqual(self.entry(measured, "前半句")["max_units"], 30)
        self.assertEqual(self.entry(measured, "加粗的")["max_units"], 30)
        check = self.line_length(measured)
        self.assertEqual(check["status"], "fail")
        # the paragraph and its <b> share one line: it is listed once, not twice
        self.assertEqual(check["detail"].count("最长"), 1)

    def test_explicit_break_keeps_lines_apart(self):
        measured = self.measure(
            '<p data-role="body">第一行十个字第一行十<br><b>第二行十个字第二行十</b></p>'
        )
        self.assertEqual(self.entry(measured, "第一行")["max_units"], 10)
        self.assertEqual(self.entry(measured, "第二行")["max_units"], 10)
        self.assertEqual(self.line_length(measured)["status"], "pass")

    def test_mixed_font_sizes_share_one_line(self):
        measured = self.measure(
            '<p data-role="label"><span style="font-size:54px">大字十个大字十个大字</span>小字五个字</p>'
        )
        self.assertEqual(self.entry(measured, "大字十个")["max_units"], 15)
        self.assertEqual(self.entry(measured, "小字五个")["max_units"], 15)

    def test_flex_items_keep_their_own_lines(self):
        measured = self.measure(
            '<p style="display:flex">'
            '<span data-role="label">左栏十个字左栏十个字</span>'
            '<span data-role="note">右栏十个字右栏十个字</span></p>'
        )
        self.assertEqual(self.entry(measured, "左栏")["max_units"], 10)
        self.assertEqual(self.entry(measured, "右栏")["max_units"], 10)


class CliParserTests(unittest.TestCase):
    def test_subcommands_exist(self):
        parser = cli.build_parser()
        for command in ("init-brand", "scaffold", "render", "audit"):
            args = parser.parse_args(
                {
                    "init-brand": ["init-brand", "--name", "brand"],
                    "scaffold": ["scaffold", "--title", "t", "--output-dir", "out"],
                    "render": ["render", "--input", "a.html", "--output", "a.png"],
                    "audit": ["audit", "--input", "a.html"],
                }[command]
            )
            self.assertEqual(args.command, command)

    def test_scaffold_keeps_source_in_brief_not_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli.build_parser().parse_args([
                "scaffold", "--template", "single-claim", "--title", "主题示例",
                "--source", "来源：示例报告", "--output-dir", tmp,
            ])
            with redirect_stdout(io.StringIO()):
                cli.cmd_scaffold(args)
            card = (Path(tmp) / "card.html").read_text(encoding="utf-8")
            brief = (Path(tmp) / "card.brief.md").read_text(encoding="utf-8")
            self.assertNotIn("来源：示例报告", card)
            self.assertIn("来源：示例报告", brief)

    def test_scaffold_rejects_unknown_template(self):
        parser = cli.build_parser()
        with tempfile.TemporaryFile(mode="w") as sink, redirect_stderr(sink):
            with self.assertRaises(SystemExit):
                parser.parse_args(
                    ["scaffold", "--template", "nope", "--title", "t", "--output-dir", "out"]
                )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the mobile-infographic CLI regression suite")
    parser.add_argument("-v", "--verbose", type=int, default=2, choices=(0, 1, 2),
                        help="unittest verbosity (default 2)")
    parser.add_argument("pattern", nargs="?", help="only run test names containing this substring")
    args = parser.parse_args()
    argv = [sys.argv[0]] + ([args.pattern] if args.pattern else [])
    unittest.main(verbosity=args.verbose, argv=argv)
