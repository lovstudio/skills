from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from prepare_cover import prepare_cover
from publication_artifacts import ArtifactContractError, validate_cover_composition_receipt


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CoverPolicyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        isolated = mock.patch.dict(os.environ, {"HOME": str(self.root)}, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.source = self.root / "source.png"
        image = Image.new("RGB", (960, 600), "#345678")
        image.paste("#abcdef", (0, 0, 960, 70))
        image.save(self.source)
        self.source_hash = digest(self.source)
        self.directory = self.root / "exports"
        result = prepare_cover(self.source, self.directory, confirm_logo_free=True)
        self.receipt = Path(result["receipt"])
        self.data = json.loads(self.receipt.read_text(encoding="utf-8"))
        self.wide = Path(self.data["shareCoverUpload"])
        self.square = Path(self.data["artifacts"]["square"]["jpg"])

    def save(self):
        self.receipt.write_text(json.dumps(self.data), encoding="utf-8")

    def validate(self, **kwargs):
        return validate_cover_composition_receipt(self.receipt, self.wide, **kwargs)

    def test_cli_exports_independent_crops_without_changing_source(self):
        command = [sys.executable, str(SCRIPTS / "prepare_cover.py"), "--background",
                   str(self.source), "--output-dir", str(self.root / "second")]
        rejected = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("--confirm-logo-free", rejected.stderr)
        run = subprocess.run([*command, "--confirm-logo-free"], capture_output=True, text=True, check=True)
        result = json.loads(run.stdout)
        self.assertEqual(digest(self.source), self.source_hash)
        self.assertIs(result["publisherLogoPresent"], False)
        self.assertNotIn("logo", result)
        self.assertNotIn("logoSha256", result)
        for role, size, path in (("wide", (1880, 800), self.wide), ("square", (800, 800), self.square)):
            item = result["artifacts"][role]
            self.assertEqual(item["bytes"], path.stat().st_size)
            self.assertEqual(item["sha256"], digest(path))
            self.assertEqual(Path(item["jpg"]).read_bytes(), path.read_bytes())
            with Image.open(path) as crop:
                self.assertEqual(crop.size, size)
                # The top stripe survives only when the square is taken directly from the source.
                self.assertEqual(crop.getpixel((400, 10))[0] > 130, role == "square")

    def test_repeat_or_overlapping_export_cannot_overwrite_files(self):
        before = [digest(p) for p in (self.wide, self.square, self.receipt)]
        with self.assertRaises(FileExistsError):
            prepare_cover(self.wide, self.directory, confirm_logo_free=True)
        self.assertEqual(before, [digest(p) for p in (self.wide, self.square, self.receipt)])
        with self.assertRaisesRegex(ValueError, "--confirm-logo-free"):
            prepare_cover(self.source, self.root, confirm_logo_free=False)

    def test_default_and_logo_hash_contract(self):
        with self.assertRaisesRegex(ArtifactContractError, "publisherLogoPresent=true"):
            self.validate()
        logo = self.root / "logo.png"
        Image.new("RGBA", (8, 8), "white").save(logo)
        self.data = {
            "schema": self.data["schema"], "publisherLogoPresent": True,
            "shareCoverUpload": str(self.wide), "artifacts": {"wide": {"jpg": str(self.wide)}},
            "logo": str(logo), "logoSha256": digest(logo), "logoVariant": "white",
        }
        self.save()
        self.assertEqual(self.validate()["coverPolicySource"], "default")
        self.assertEqual(self.validate()["coverLogoSha256"], digest(logo))
        with self.assertRaisesRegex(ArtifactContractError, "publisherLogoPresent=false"):
            self.validate(share_cover_logo=False)
        logo.write_bytes(b"changed")
        with self.assertRaisesRegex(ArtifactContractError, "SHA-256"):
            self.validate()

    def test_shared_profile_brand_profile_and_per_article_override(self):
        disabled = {"cover_art_policy": {"share_cover_logo_enabled": False}}
        shared = self.root / ".lovstudio" / "skills" / "profile.json"
        shared.parent.mkdir(parents=True)
        shared.write_text(json.dumps({"skills": {"lov-article-creator": {"records": disabled}}}))
        brand = self.root / "brand.json"
        brand.write_text("{}")
        evidence = self.validate(brand_profile=brand)
        self.assertEqual(evidence["coverPolicySource"], "shared-profile")
        self.assertIs(evidence["publisherLogoPresent"], False)
        self.assertIsNone(evidence["coverLogoSha256"])
        self.assertEqual(evidence["coverSourceSha256"], self.source_hash)
        self.assertEqual(evidence["coverArtifactSha256"], digest(self.wide))
        self.assertEqual(evidence["coverSquareSha256"], digest(self.square))
        brand.write_text(json.dumps({"cover_art_policy": {"share_cover_logo_enabled": True}}))
        with self.assertRaisesRegex(ArtifactContractError, "publisherLogoPresent=true"):
            self.validate(brand_profile=brand)
        self.assertEqual(self.validate(brand_profile=brand, share_cover_logo=False)["coverPolicySource"], "override")
        brand.write_text(json.dumps(disabled))
        self.assertEqual(self.validate(brand_profile=brand)["coverPolicySource"], "brand-profile")
        with self.assertRaisesRegex(ArtifactContractError, "publisherLogoPresent=true"):
            self.validate(brand_profile=brand, share_cover_logo=True)

    def test_strict_flags_and_broken_profile(self):
        brand = self.root / "brand.json"
        for invalid in ("false", None, 0):
            with self.subTest(invalid=invalid):
                brand.write_text(json.dumps({"cover_art_policy": {"share_cover_logo_enabled": invalid}}))
                with self.assertRaisesRegex(ArtifactContractError, "布尔值"):
                    self.validate(brand_profile=brand)
                self.data["publisherLogoPresent"] = invalid
                self.save()
                with self.assertRaisesRegex(ArtifactContractError, "publisherLogoPresent=false"):
                    self.validate(share_cover_logo=False)
        os.environ["SKILL_PROFILE_PATH"] = str(brand)
        brand.write_text("{")
        with self.assertRaisesRegex(ArtifactContractError, "共享 Profile"):
            self.validate()

    def test_receipt_requires_complete_unambiguous_evidence(self):
        for key, value in (("logo", "extra.png"), ("logoSha256", ""), ("backgroundLogoFreeConfirmed", False),
                           ("backgroundSize", [42, 42]), ("backgroundSha256", ""), ("backgroundBytes", 0)):
            with self.subTest(key=key), mock.patch.dict(self.data, {key: value}):
                self.save()
                with self.assertRaises(ArtifactContractError):
                    self.validate(share_cover_logo=False)
        for role in ("wide", "square"):
            item = self.data["artifacts"][role]
            for key, value in (("size", [42, 42]), ("sha256", ""), ("bytes", 0), ("logoBBox", [0, 0, 5, 5])):
                with self.subTest(role=role, key=key), mock.patch.dict(item, {key: value}):
                    self.save()
                    with self.assertRaises(ArtifactContractError):
                        self.validate(share_cover_logo=False)

    def test_reject_changed_source_or_output_even_with_rewritten_hashes(self):
        original = self.source.read_bytes()
        Image.new("RGB", (960, 600), "red").save(self.source)
        with self.assertRaisesRegex(ArtifactContractError, "原图 SHA-256"):
            self.validate(share_cover_logo=False)
        self.source.write_bytes(original)
        for role, path in (("wide", self.wide), ("square", self.square)):
            original = path.read_bytes()
            item = self.data["artifacts"][role]
            with self.subTest(role=role), mock.patch.dict(item):
                for size in (tuple(item["size"]), (128, 128)):
                    Image.new("RGB", size, "red").save(path)
                    item.update(sha256=digest(path), bytes=path.stat().st_size, size=list(size))
                    self.save()
                    with self.assertRaisesRegex(ArtifactContractError, "裁切结果|JPG"):
                        self.validate(share_cover_logo=False)
                path.write_bytes(original)

    def test_wrong_upload_and_duplicate_files(self):
        for path in (self.source, self.square):
            with self.assertRaisesRegex(ArtifactContractError, "shareCoverUpload"):
                validate_cover_composition_receipt(self.receipt, path, share_cover_logo=False)
        self.data["artifacts"]["square"]["jpg"] = str(self.source)
        self.save()
        with self.assertRaisesRegex(ArtifactContractError, "独立文件"):
            self.validate(share_cover_logo=False)
        del self.data["artifacts"]["square"]
        self.save()
        with self.assertRaisesRegex(ArtifactContractError, "artifacts.square"):
            self.validate(share_cover_logo=False)

    def test_unreadable_or_animated_sources_fail_validation(self):
        self.source.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ArtifactContractError, "读取失败"):
            self.validate(share_cover_logo=False)
        first = Image.new("RGB", (12, 12), "red")
        second = Image.new("RGB", (12, 12), "blue")
        first.save(self.source, format="GIF", save_all=True, append_images=[second])
        with self.assertRaisesRegex(ArtifactContractError, "静态"):
            self.validate(share_cover_logo=False)
