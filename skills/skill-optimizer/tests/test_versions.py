import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

SKILL_MD = """---
name: lov-demo
description: >
  Demo skill used by version tests. Use when the user mentions "demo skill".
license: MIT
metadata:
  author: lovstudio
  version: "0.1.1"
  tags: demo
---

# Demo
"""

PRICING_CARD = """schema: lovstudio/pricing-card/v1
version: "0.1.0"
model: one_time
list_price_cny: 19.9
credits: 280
distribution:
  version: "keep-nested"
"""


def card_md(version_line, level=2):
    """A skill-card.md whose other sections carry version-like numbers that must not move."""
    h = "#" * level
    return (
        "# Demo · Skill Card\n\n"
        f"{h} Description\n\nMentions 0.1.1 before the section.\n\n"
        f"{h} Skill Version\n\n{version_line}\n\n"
        f"{h} Ethical Considerations\n\nKeep 0.1.0 here.\n"
    )


def run(script, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        capture_output=True,
        text=True,
    )


def json_report(result):
    return json.loads(result.stdout[result.stdout.index("{"):])


class VersionSetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.skill = self.new_skill()

    def new_skill(self, card=None):
        skill = Path(tempfile.mkdtemp(dir=self.tmp.name)) / "demo-skill"
        skill.mkdir()
        (skill / "SKILL.md").write_text(SKILL_MD, encoding="utf-8")
        (skill / "README.md").write_text(
            "# Demo\n\n![Version](https://img.shields.io/badge/version-0.1.1-CC785C)\n",
            encoding="utf-8",
        )
        (skill / "skill.yaml").write_text('id: lov-demo\nversion: "0.1.1"\n', encoding="utf-8")
        (skill / "skill-card.yaml").write_text(
            'schema: lovstudio/skill-card/v1\nversion: "0.1.1"\n', encoding="utf-8"
        )
        (skill / "pricing-card.yaml").write_text(PRICING_CARD, encoding="utf-8")
        if card is not None:
            (skill / "skill-card.md").write_text(card, encoding="utf-8")
        return skill

    def card_findings(self, skill):
        result = run("lint_skill.py", "--path", str(skill), "--json")
        findings = json.loads(result.stdout)["findings"]
        return [(f["code"], f["severity"], f["message"]) for f in findings if f["code"].startswith("SKILL_CARD_")]

    def version_of(self, name):
        for line in (self.skill / name).read_text(encoding="utf-8").splitlines():
            if line.startswith("version:"):
                return line.split(":", 1)[1].strip().strip('"')
        return None

    def test_bump_moves_both_cards_with_the_version_set(self):
        result = run(
            "bump_version.py", "--path", str(self.skill), "--type", "patch", "-m", "fix", "--json"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout[result.stdout.index("{"):])
        self.assertIn("skill-card.yaml", report["changed"])
        self.assertIn("pricing-card.yaml", report["changed"])
        self.assertEqual(report["versions_before"]["pricing-card.yaml"], "0.1.0")
        for name in ("skill.yaml", "skill-card.yaml", "pricing-card.yaml"):
            self.assertEqual(self.version_of(name), "0.1.2", name)
        pricing = (self.skill / "pricing-card.yaml").read_text(encoding="utf-8")
        self.assertIn("list_price_cny: 19.9", pricing)
        self.assertIn("credits: 280", pricing)
        self.assertIn('  version: "keep-nested"', pricing)

    def test_card_without_version_stays_without_one(self):
        (self.skill / "pricing-card.yaml").write_text(
            "schema: lovstudio/pricing-card/v1\nmodel: free\n", encoding="utf-8"
        )
        result = run("bump_version.py", "--path", str(self.skill), "--type", "patch", "-m", "fix")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(self.version_of("pricing-card.yaml"))

    def test_lint_reports_a_stale_pricing_card(self):
        result = run("lint_skill.py", "--path", str(self.skill), "--json")
        report = json.loads(result.stdout)
        drift = [f for f in report["findings"] if f["code"] == "VERSION_DRIFT"]
        self.assertEqual(len(drift), 1, report["findings"])
        self.assertIn("pricing-card.yaml=0.1.0", drift[0]["message"])

    def test_lint_accepts_an_aligned_version_set(self):
        (self.skill / "pricing-card.yaml").write_text(
            PRICING_CARD.replace('version: "0.1.0"', 'version: "0.1.1"'), encoding="utf-8"
        )
        result = run("lint_skill.py", "--path", str(self.skill), "--json")
        codes = [f["code"] for f in json.loads(result.stdout)["findings"]]
        self.assertNotIn("VERSION_DRIFT", codes)

    def test_bump_moves_only_the_first_version_of_the_card_section(self):
        # Written forms found in real cards; the second one starts out drifted.
        cases = (
            (2, "0.1.1（2026-11-17）", "0.1.1", "0.1.2（2026-11-17）"),
            (2, "0.1.0，2026-10-24。", "0.1.0", "0.1.2，2026-10-24。"),
            (
                2,
                "0.1.1。由本地通用名 frontend-design 0.0.9 的工作室方法整理而来，新包独立命名和安装。",
                "0.1.1",
                "0.1.2。由本地通用名 frontend-design 0.0.9 的工作室方法整理而来，新包独立命名和安装。",
            ),
            (1, "0.1.1. This release makes aria2 the primary transport.", "0.1.1",
             "0.1.2. This release makes aria2 the primary transport."),
        )
        for level, line, before, expected in cases:
            with self.subTest(line=line):
                skill = self.new_skill(card_md(line, level))
                result = run("bump_version.py", "--path", str(skill), "--type", "patch", "-m", "fix", "--json")
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json_report(result)
                self.assertIn("skill-card.md", report["changed"])
                self.assertEqual(report["versions_before"]["skill-card.md"], before)
                self.assertEqual(
                    (skill / "skill-card.md").read_text(encoding="utf-8"), card_md(expected, level)
                )
                self.assertEqual(self.card_findings(skill), [])

    def test_bump_leaves_a_card_without_a_section_version_alone(self):
        cases = (
            ("no section", "# Demo · Skill Card\n\n## Description\n\nShips 0.1.1 today.\n", False),
            ("empty section", card_md(""), True),
        )
        for label, card, warns in cases:
            with self.subTest(label):
                skill = self.new_skill(card)
                result = run("bump_version.py", "--path", str(skill), "--type", "patch", "-m", "fix", "--json")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("skill-card.md", json_report(result)["changed"])
                self.assertEqual((skill / "skill-card.md").read_text(encoding="utf-8"), card)
                self.assertEqual("warning" in result.stderr, warns, result.stderr)

    def test_dry_run_reports_the_card_without_writing_it(self):
        card = card_md("0.1.1（2026-11-17）")
        skill = self.new_skill(card)
        common = ("bump_version.py", "--path", str(skill), "--type", "minor", "-m", "add", "--dry-run")
        text = run(*common)
        self.assertEqual(text.returncode, 0, text.stderr)
        changed_line = next(line for line in text.stdout.splitlines() if line.startswith("changed:"))
        self.assertIn("skill-card.md", changed_line)
        report = json_report(run(*common, "--json"))
        self.assertTrue(report["dry_run"])
        self.assertIn("skill-card.md", report["changed"])
        self.assertEqual((skill / "skill-card.md").read_text(encoding="utf-8"), card)

    def test_lint_warns_on_a_drifted_or_empty_card_section(self):
        drift = self.card_findings(self.new_skill(card_md("0.1.0，2026-10-24。")))
        self.assertEqual([code for code, _, _ in drift], ["SKILL_CARD_VERSION_DRIFT"])
        self.assertEqual(drift[0][1], "warn")
        self.assertIn("'Skill Version' is 0.1.0, SKILL.md metadata.version is 0.1.1", drift[0][2])
        empty = self.card_findings(self.new_skill(card_md("")))
        self.assertEqual([(code, severity) for code, severity, _ in empty], [("SKILL_CARD_VERSION_EMPTY", "warn")])

    def test_lint_is_quiet_for_an_aligned_or_absent_card_section(self):
        aligned = self.new_skill(card_md("0.1.1（2026-11-17）"))
        absent = self.new_skill("# Demo · Skill Card\n\n## Description\n\nShips 0.1.0 today.\n")
        for skill in (aligned, absent, self.skill):
            self.assertEqual(self.card_findings(skill), [], skill)


if __name__ == "__main__":
    unittest.main()
