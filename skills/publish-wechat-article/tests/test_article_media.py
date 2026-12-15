"""No browser, credentials, external account or network required."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import article_media as media
import verify_media


def render(root, job, src, out, config):
    lines = src.read_text(encoding="utf-8").splitlines()[1:]
    body = "".join(f"<p>{line}</p>" for line in lines if line)
    body = re.sub(r"!\[\]\((\w+\.png)\)", r'<img src="\1">', body)
    body = re.sub(
        r"::wechat-channels\{.*?\}",
        '<mp-common-videosnap data-id="demo" data-nonceid="n" data-username="example"></mp-common-videosnap>',
        body,
    )
    text = '<section class="lovpen-renderer" style="color:black">' + body + "</section>"
    media.write(out, text)
    return text


class ArticleMediaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = {
            "kit": "demo",
            "slots": {
                "listen": {
                    "items": [{"src": "clip.mp3", "title": "环境声", "jumps": [[0.2, "片段"]]}],
                    "wechat": {"method": "native", "attach": [0]},
                },
                "private": {
                    "samples": [{"src": "check.wav", "title": "本地对照"}],
                    "wechat": {"method": "review-only"},
                },
                "watch": {
                    "items": [{"src": "movie.mp4", "title": "画面"}],
                    "wechat": {
                        "method": "companion",
                        "target": "https://example.invalid/view",
                        "markdown": "![](poster.png)\nhttps://example.invalid/view",
                    },
                },
            },
        }
        media.write(
            self.root / "manuscript.md",
            "# 声景\n\n原声\n\n::media[listen]\n\n::media[private]\n\n现场\n\n::media[watch]\n",
        )
        self.save_config()
        for name in ["clip.mp3", "check.wav", "movie.mp4", "poster.png"]:
            media.write(self.root / name, "fixture-" + name)
        for mock in [
            patch.object(media, "lovpen", side_effect=render),
            patch.object(media, "cmd", return_value={"format": {"duration": "1"}}),
        ]:
            mock.start()
            self.addCleanup(mock.stop)

    def save_config(self):
        media.write(self.root / "media.json", json.dumps(self.cfg))

    def test_round_trip_and_stale_files(self):
        media.review(self.root)
        page = (self.root / "preview.html").read_text()
        for part in ["<audio", "<video", "playsinline", "data-seek", "Content-Security-Policy"]:
            self.assertIn(part, page)
        self.assertNotIn("<details", page)
        media.export(self.root)
        with (
            patch.object(media, "write", side_effect=AssertionError),
            patch.object(media, "cmd", side_effect=AssertionError),
        ):
            receipt = media.verify_transfer(self.root)
        self.assertEqual(
            [entry["route"] for entry in receipt["media"]], ["native", "review-only", "companion"]
        )
        self.assertEqual([row["file"] for row in media.load(self.root / "editor/files.json")], ["clip.mp3"])
        self.assertNotIn("check.wav", (self.root / "article.lovpen.wechat.html").read_text())
        for name in [
            "manuscript.md",
            "check.wav",
            "poster.png",
            "clip.mp3",
            "movie.mp4",
            "article.md",
            "preview.html",
            "article.lovpen.wechat.html",
            "editor/files.json",
            "check/players.json",
            "check/transfer.json",
        ]:
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_bytes()
                media.write(path, original + b"x")
                with self.assertRaises(ValueError):
                    media.verify_transfer(self.root)
                media.write(path, original)
        media.write(self.root / "work/appearance.css.txt", "p{}")
        with self.assertRaises(ValueError):
            media.verify_transfer(self.root)

    def test_stale_preview_prevents_render(self):
        media.review(self.root)
        self.cfg["slots"]["private"]["note"] = "修改"
        self.save_config()
        with self.assertRaises(ValueError):
            media.export(self.root)
        self.assertFalse((self.root / "article.md").exists())

    def test_private_and_invalid_indices(self):
        for method, attach in [
            ("review-only", [0]),
            ("native", [-1]),
            ("native", [False]),
            ("native", [2]),
            ("native", [0, 0]),
        ]:
            self.cfg["slots"]["listen"]["wechat"] = {"method": method, "attach": attach}
            self.save_config()
            with self.assertRaises(ValueError):
                media.review(self.root)

    def test_duplicate_content_and_path_escape(self):
        media.write(self.root / "clip.mp3", (self.root / "check.wav").read_bytes())
        with self.assertRaisesRegex(ValueError, "重复登记"):
            media.review(self.root)
        self.cfg["slots"]["listen"]["items"][0]["src"] = "../clip.mp3"
        self.save_config()
        with self.assertRaises(ValueError):
            media.review(self.root)

    def test_allow_only_verified_channel_cover(self):
        url = "https://cdn.qq.com/fixture.png?token=demo"
        payload = {"channels": {"watch": {"markdown": '::wechat-channels{ cover="' + url + '"}'}}}
        media.check_public(url, payload)
        for text in [
            url + "extra",
            url.replace("demo", "other"),
            url.replace("token", "access_token"),
            url.replace("cdn.qq.com", "example.invalid"),
        ]:
            with self.assertRaises(ValueError):
                media.check_public(text, payload)

    def test_channels_identity_and_no_local_copy(self):
        self.cfg["slots"]["watch"] = {"wechat": {"method": "channels", "component": "fixture"}}
        self.save_config()
        directive = '::wechat-channels{id="demo" nonce-id="n" username="example"}'
        response = {
            "ok": True,
            "schema": "lovpen/wechat-channel-component/v1",
            "content": directive,
            "component_id": "demo",
            "sha256": media.sha(directive),
        }
        with patch.object(
            media, "cmd", side_effect=lambda args, *rest: response if rest else {"format": {"duration": "1"}}
        ):
            media.review(self.root)
        self.assertIn("微信中播放", (self.root / "preview.html").read_text())
        media.export(self.root)
        _, payload = media.reviewed(self.root)
        plan, _, _ = media.convert(payload)
        with self.assertRaisesRegex(ValueError, "视频号身份"):
            media.validate_render(
                self.root, '<mp-common-videosnap data-id="other"></mp-common-videosnap>', plan, payload
            )

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_real_decode_and_transcode(self):
        with wave.open(str(self.root / "tone.wav"), "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(bytes(16000))
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=blue:s=64x64:d=1",
                "-an",
                "-c:v",
                "mpeg4",
                str(self.root / "silent.mp4"),
            ],
            check=True,
        )
        self.cfg["slots"]["listen"]["items"][0]["src"] = "tone.wav"
        self.cfg["slots"]["watch"]["items"][0]["src"] = "silent.mp4"
        with wave.open(str(self.root / "check.wav"), "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(bytes(8000))
        self.save_config()
        media.cmd.side_effect = lambda args: json.loads(subprocess.check_output(args))
        media.review(self.root)
        media.export(self.root)
        self.assertTrue(all(row["decoded"] for row in verify_media.audit(self.root)["media"]))
        dst = media.load(self.root / "editor/files.json")[0]["file"]
        media.write(self.root / dst, "replaced")
        with self.assertRaises(ValueError):
            media.verify_transfer(self.root)
