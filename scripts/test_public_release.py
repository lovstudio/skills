import tempfile
import unittest
from pathlib import Path

from public_release import check_public_release, digest


class PublicReleaseTest(unittest.TestCase):
    def test_reviewed_tree_and_metadata_are_bound(self):
        entry = dict(name="example", repo="owner/source", version="1.0", reviewed_release=True)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "SKILL.md").write_text("reviewed")
            releases = {"example": dict(repo=entry["repo"], version="1.0", sha256=digest(root))}
            self.assertTrue(check_public_release(entry, root, releases))
            for changed in [dict(version="2"), dict(repo="other"), dict(reviewed_release=False)]:
                with self.assertRaises(ValueError):
                    check_public_release({**entry, **changed}, root, releases)
            with self.assertRaises(ValueError):
                check_public_release(entry, root, {})
            (root / "extra").write_text("not reviewed")
            with self.assertRaises(ValueError):
                check_public_release(entry, root, releases)

    def test_regular_mirrors_are_unchanged(self):
        self.assertFalse(check_public_release(dict(name="ordinary"), None, {}))

    def test_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "SKILL.md").write_text("safe")
            (root / "link").symlink_to("SKILL.md")
            with self.assertRaises(ValueError):
                digest(root)

    def test_every_published_release(self):
        import json
        import yaml
        from public_release import RELEASES
        root = RELEASES.parent
        releases = json.loads(RELEASES.read_text())
        entries = {s["name"]: s for s in yaml.safe_load((root / "skills.yaml").read_text())["skills"]}
        self.assertEqual(set(releases), {k for k, v in entries.items() if v.get("reviewed_release")})
        for name, record in releases.items():
            with self.subTest(name=name):
                self.assertFalse(entries[name]["paid"])
                self.assertRegex(record["source_commit"], "^[a-f0-9]{40}$")
                self.assertTrue(check_public_release(entries[name], root / "skills" / name, releases))
