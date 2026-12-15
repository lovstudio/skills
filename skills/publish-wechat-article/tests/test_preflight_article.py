from __future__ import annotations

import io
import sys
import tempfile
import unittest
import json
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from preflight_article import analyze_article, main  # noqa: E402


class PreflightArticleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.cover = self.root / "cover.jpg"
        self.cover.write_bytes(b"cover")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_accepts_simple_markdown_and_infers_title(self) -> None:
        source = self.root / "article.md"
        source.write_text("# 阳台上的三盆花\n\n正文。\n", encoding="utf-8")

        report = analyze_article(source, self.cover)

        self.assertTrue(report["ok"])
        self.assertEqual(report["title"], "阳台上的三盆花")
        self.assertEqual(report["titleOrigin"], "markdown_h1")

    def test_blocks_oneshot_when_body_contains_image(self) -> None:
        image = self.root / "body.png"
        image.write_bytes(b"image")
        source = self.root / "article.md"
        source.write_text("# 标题\n\n![正文图](body.png)\n", encoding="utf-8")

        report = analyze_article(source, self.cover, transport="oneshot")

        self.assertFalse(report["ok"])
        self.assertTrue(any("只上传封面" in item for item in report["errors"]))

    def test_warns_that_remote_images_need_rewriting(self) -> None:
        source = self.root / "article.md"
        source.write_text("# 标题\n\n![图](https://example.com/image.png)\n", encoding="utf-8")

        report = analyze_article(source, self.cover, transport="auto")

        self.assertTrue(report["ok"])
        self.assertEqual(report["remoteImageCount"], 1)
        self.assertTrue(any("media/uploadimg" in item for item in report["warnings"]))

    def test_detects_markdown_reference_and_inline_html_images(self) -> None:
        reference = self.root / "reference.png"
        inline_html = self.root / "inline.jpg"
        reference.write_bytes(b"image")
        inline_html.write_bytes(b"image")
        source = self.root / "article.md"
        source.write_text(
            "# 标题\n\n![引用图][hero]\n\n<img src=\"inline.jpg\" alt=\"内嵌图\">\n\n"
            "[hero]: reference.png \"封面\"\n",
            encoding="utf-8",
        )

        report = analyze_article(source, self.cover, transport="oneshot")

        self.assertFalse(report["ok"])
        self.assertEqual(report["localImageCount"], 2)
        self.assertEqual(
            {Path(item["path"]).name for item in report["images"]},
            {"reference.png", "inline.jpg"},
        )

    def test_rejects_field_limits(self) -> None:
        source = self.root / "article.txt"
        source.write_text("正文", encoding="utf-8")

        report = analyze_article(
            source,
            self.cover,
            title="题" * 33,
            author="作" * 17,
            digest="摘" * 121,
        )

        self.assertFalse(report["ok"])
        self.assertEqual(len(report["errors"]), 3)

    def test_large_source_is_deferred_to_rendered_content_validation(self) -> None:
        source = self.root / "article.md"
        source.write_text("# 标题\n\n" + "<!-- padding -->" * 2_000 + "正文", encoding="utf-8")

        report = analyze_article(source, self.cover)

        self.assertTrue(report["ok"])
        self.assertTrue(any("不按原始 HTML/Markdown 计数" in item for item in report["warnings"]))

    def test_reports_file_read_errors_without_traceback(self) -> None:
        source = self.root / "article.md"
        source.write_text("# 标题\n", encoding="utf-8")

        with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            report = analyze_article(source, self.cover)

        self.assertFalse(report["ok"])
        self.assertTrue(any("读取正文文件失败" in item for item in report["errors"]))

    def test_requires_upstream_artifacts_when_requested(self) -> None:
        source = self.root / "article.md"
        source.write_text("# 标题\n\n正文。\n", encoding="utf-8")

        report = analyze_article(
            source,
            self.cover,
            require_lovpen=True,
            require_composed_cover=True,
        )

        self.assertFalse(report["ok"])
        self.assertTrue(any("--lovpen-wechat-html" in item for item in report["errors"]))
        self.assertTrue(any("--cover-composition-receipt" in item for item in report["errors"]))

    def test_requires_independent_4x3_body_hero_for_normal_publish(self) -> None:
        hero = self.root / "hero.jpg"
        Image.new("RGB", (1600, 1200), "white").save(hero)
        source = self.root / "article.md"
        source.write_text("# 标题\n\n![正文首图](hero.jpg)\n\n导语。\n", encoding="utf-8")

        report = analyze_article(source, self.cover, check_body_hero=True)

        self.assertTrue(report["ok"])
        self.assertTrue(report["bodyHeroVerified"])
        self.assertEqual(report["bodyHero"]["width"], 1600)
        self.assertEqual(report["bodyHero"]["height"], 1200)

    def test_rejects_missing_or_portrait_body_hero(self) -> None:
        portrait = self.root / "portrait.jpg"
        Image.new("RGB", (1200, 1600), "white").save(portrait)
        missing = self.root / "missing.md"
        missing.write_text("# 标题\n\n导语。\n", encoding="utf-8")
        wrong_ratio = self.root / "wrong-ratio.md"
        wrong_ratio.write_text("# 标题\n\n![正文首图](portrait.jpg)\n\n导语。\n", encoding="utf-8")

        missing_report = analyze_article(missing, self.cover, check_body_hero=True)
        ratio_report = analyze_article(wrong_ratio, self.cover, check_body_hero=True)

        self.assertFalse(missing_report["ok"])
        self.assertTrue(any("正文第一块" in item for item in missing_report["errors"]))
        self.assertFalse(ratio_report["ok"])
        self.assertTrue(any("4:3" in item for item in ratio_report["errors"]))

    def _profile(self, opening_hero: object | None) -> Path:
        blocks = {} if opening_hero is None else {"opening_hero": opening_hero}
        profile = self.root / "brand.json"
        profile.write_text(json.dumps({"blocks": blocks}), encoding="utf-8")
        return profile

    def _hero_article(self) -> Path:
        Image.new("RGB", (1600, 1200), "white").save(self.root / "hero.jpg")
        source = self.root / "with-hero.md"
        source.write_text("# 标题\n\n![正文首图](hero.jpg)\n\n导语。\n", encoding="utf-8")
        return source

    def _hero_less_article(self) -> Path:
        source = self.root / "without-hero.md"
        source.write_text("# 标题\n\n导语。\n\n## 正文\n\n内容。\n", encoding="utf-8")
        return source

    def test_profile_enabled_body_hero_present_passes(self) -> None:
        profile = self._profile({"enabled": True, "ratio": "4:3"})

        report = analyze_article(
            self._hero_article(), self.cover, check_body_hero=True, brand_profile=profile
        )

        self.assertTrue(report["ok"], report["errors"])
        self.assertTrue(report["bodyHeroVerified"])
        self.assertTrue(report["bodyHero"]["required"])
        self.assertEqual(report["bodyHero"]["decidedBy"], "brand-profile")
        self.assertIs(report["bodyHero"]["openingHeroEnabled"], True)
        self.assertEqual(report["bodyHero"]["brandProfile"], str(profile.resolve()))
        self.assertEqual(report["bodyHero"]["width"], 1600)

    def test_profile_enabled_body_hero_missing_fails(self) -> None:
        profile = self._profile({"enabled": True})

        report = analyze_article(
            self._hero_less_article(), self.cover, check_body_hero=True, brand_profile=profile
        )

        self.assertFalse(report["ok"])
        self.assertTrue(any("正文第一块" in item for item in report["errors"]))
        self.assertFalse(report["bodyHeroVerified"])
        self.assertTrue(report["bodyHero"]["required"])

    def test_profile_disabled_body_hero_missing_passes(self) -> None:
        profile = self._profile({"enabled": False, "ratio": "4:3"})

        report = analyze_article(
            self._hero_less_article(), self.cover, check_body_hero=True, brand_profile=profile
        )

        self.assertTrue(report["ok"], report["errors"])
        self.assertFalse(report["bodyHeroVerified"])
        self.assertEqual(
            report["bodyHero"],
            {
                "required": False,
                "decidedBy": "brand-profile",
                "brandProfile": str(profile.resolve()),
                "openingHeroEnabled": False,
            },
        )

    def test_unset_opening_hero_defaults_to_required(self) -> None:
        for opening_hero in (None, {"ratio": "4:3"}, "no-profile"):
            with self.subTest(opening_hero=opening_hero):
                profile = None if opening_hero == "no-profile" else self._profile(opening_hero)
                report = analyze_article(
                    self._hero_less_article(),
                    self.cover,
                    check_body_hero=True,
                    brand_profile=profile,
                )

                self.assertFalse(report["ok"])
                self.assertTrue(any("正文第一块" in item for item in report["errors"]))
                self.assertEqual(report["bodyHero"]["decidedBy"], "default-enabled")
                self.assertIsNone(report["bodyHero"]["openingHeroEnabled"])

    def test_non_boolean_opening_hero_switch_fails_closed(self) -> None:
        profile = self._profile({"enabled": "false"})

        report = analyze_article(
            self._hero_less_article(), self.cover, check_body_hero=True, brand_profile=profile
        )

        self.assertFalse(report["ok"])
        self.assertTrue(any("blocks.opening_hero.enabled" in item for item in report["errors"]))

    def _run_cli(self, *extra: str) -> tuple[int, dict[str, object]]:
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(
                [
                    str(self._hero_less_article()),
                    "--cover", str(self.cover),
                    "--allow-compact-markdown",
                    "--allow-unverified-cover",
                    "--json",
                    *extra,
                ]
            )
        return code, json.loads(output.getvalue())

    def test_cli_follows_profile_switch_without_allow_flag(self) -> None:
        profile = self._profile({"enabled": False})

        code, report = self._run_cli("--brand-profile", str(profile))

        self.assertEqual(code, 0, report["errors"])
        self.assertEqual(report["bodyHero"]["decidedBy"], "brand-profile")
        self.assertFalse(report["bodyHero"]["required"])

    def test_cli_legacy_allow_flag_still_skips_and_is_recorded(self) -> None:
        code, report = self._run_cli("--allow-unverified-body-hero")

        self.assertEqual(code, 0, report["errors"])
        self.assertFalse(report["bodyHero"]["required"])
        self.assertEqual(report["bodyHero"]["decidedBy"], "allow-unverified-body-hero")

    def test_rejects_incomplete_benchmark_article(self) -> None:
        source = self.root / "benchmark.md"
        source.write_text("# 我调研了几种计时器\n\n## 测试结果\n\n第一名。\n", encoding="utf-8")

        report = analyze_article(source, self.cover)

        self.assertFalse(report["ok"])
        self.assertTrue(any("测试方法" in item for item in report["errors"]))

    def test_validates_profile_driven_editorial_components(self) -> None:
        card = self.root / "card.jpg"
        card.write_bytes(b"card")
        profile = self.root / "brand.json"
        profile.write_text(
            json.dumps(
                {
                    "blocks": {
                        "endcap": {
                            "enabled": True,
                            "title": "关于示例号",
                            "paragraphs": ["长期介绍。"],
                            "links": [{"url": "https://example.com/about"}],
                            "card": {"asset": str(card), "marker": "个人介绍卡片"},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        source = self.root / "article.md"
        source.write_text(
            "# 标题\n\n## 关于示例号\n\n长期介绍。\n\n"
            '<img src="card.jpg" aria-label="个人介绍卡片">\n\n'
            "https://example.com/about\n",
            encoding="utf-8",
        )

        report = analyze_article(source, self.cover, brand_profile=profile)

        self.assertTrue(report["ok"])
        self.assertTrue(report["publicationComponentsVerified"])


if __name__ == "__main__":
    unittest.main()
