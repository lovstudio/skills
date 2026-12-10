from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "notify_user.py"
SPEC = importlib.util.spec_from_file_location("notify_user", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
notify_user = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(notify_user)

VOLC_FAILED = {"spoken": False, "provider": "volcengine", "reason": "credentials unavailable"}


class SpeakTests(unittest.TestCase):
    def test_auto_prefers_volcengine_when_it_succeeds(self):
        with patch.object(
            notify_user,
            "speak_volcengine",
            return_value={"spoken": True, "provider": "volcengine"},
        ) as volcengine, patch.object(notify_user, "speak_system") as system:
            result = notify_user.speak("已准备好", "auto")

        self.assertTrue(result["spoken"])
        self.assertEqual(result["provider"], "volcengine")
        volcengine.assert_called_once_with("已准备好", notify_user.DEFAULT_SEED_VOICE)
        system.assert_not_called()

    def test_auto_falls_back_to_system_voice(self):
        with patch.object(notify_user, "speak_volcengine", return_value=dict(VOLC_FAILED)), patch.object(
            notify_user,
            "speak_system",
            return_value={"spoken": True, "provider": "system"},
        ) as system:
            result = notify_user.speak("请上传封面", "auto", "Tingting")

        self.assertTrue(result["spoken"])
        self.assertEqual(result["provider"], "system")
        system.assert_called_once_with("请上传封面", "Tingting")

    def test_auto_with_fallback_none_stays_silent(self):
        with patch.object(notify_user, "speak_volcengine", return_value=dict(VOLC_FAILED)), patch.object(
            notify_user, "speak_system"
        ) as system:
            result = notify_user.speak("请上传封面", "auto", fallback="none")

        self.assertFalse(result["spoken"])
        self.assertEqual(result["fallback"], "none")
        system.assert_not_called()

    def test_explicit_volcengine_does_not_fall_back(self):
        with patch.object(notify_user, "speak_volcengine", return_value=dict(VOLC_FAILED)), patch.object(
            notify_user, "speak_system"
        ) as system:
            result = notify_user.speak("请登录", "volcengine")

        self.assertEqual(result, VOLC_FAILED)
        system.assert_not_called()


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class SeedTtsTests(unittest.TestCase):
    def test_request_carries_voice_resource_and_tone_and_joins_chunks(self):
        lines = [
            {"code": 0, "data": base64.b64encode(b"ID3a").decode()},
            {"code": 0, "data": base64.b64encode(b"bc").decode()},
            {"code": 20000000, "message": "ok"},
        ]
        body = "\n".join(json.dumps(line) for line in lines).encode()
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return _FakeResponse(body)

        with patch.object(notify_user.urllib.request, "urlopen", side_effect=fake_urlopen):
            audio = notify_user.synthesize_seed_tts("请确认", "zh_female_xiaohe_uranus_bigtts", "key")

        self.assertEqual(audio, b"ID3abc")
        request = captured["request"]
        self.assertEqual(request.get_header("X-api-resource-id"), "seed-tts-2.0")
        params = json.loads(request.data.decode("utf-8"))["req_params"]
        self.assertEqual(params["speaker"], "zh_female_xiaohe_uranus_bigtts")
        self.assertEqual(json.loads(params["additions"])["context_texts"], [notify_user.SEED_TTS_TONE])

    def test_error_code_raises(self):
        body = json.dumps({"code": 45000000, "message": "speaker permission denied"}).encode()
        with patch.object(notify_user.urllib.request, "urlopen", return_value=_FakeResponse(body)):
            with self.assertRaises(ValueError):
                notify_user.synthesize_seed_tts("x", "bad_voice", "key")

    def test_failure_reports_voice_without_playing(self):
        with patch.dict(os.environ, {"VOICENGINE_API_KEY": "key"}), patch.object(
            notify_user, "synthesize_seed_tts", side_effect=ValueError("TTS returned no audio")
        ), patch.object(notify_user, "_play_audio_in_background") as play:
            result = notify_user.speak_volcengine("x", "zh_female_xiaohe_uranus_bigtts")

        self.assertFalse(result["spoken"])
        self.assertEqual(result["voice"], "zh_female_xiaohe_uranus_bigtts")
        play.assert_not_called()


class ProfileTests(unittest.TestCase):
    RECORD = {"skills": {"lov-media-publisher": {"records": {"notify_tts": {"voice": "zh_male_x", "fallback": "none"}}}}}

    def _speak_args(self, profile: dict | None, argv: list[str]) -> tuple:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            if profile is not None:
                path.write_text(json.dumps(profile), encoding="utf-8")
            with patch.dict(os.environ, {"SKILL_PROFILE_PATH": str(path)}), patch.object(
                notify_user, "send_notification", return_value={"sent": True}
            ), patch.object(
                notify_user, "speak", return_value={"spoken": True, "provider": "volcengine"}
            ) as speak, patch("sys.stdout", new_callable=io.StringIO):
                notify_user.main(["--message", "请确认", "--json", *argv])
        return speak.call_args.args[3:]

    def test_profile_record_sets_voice_and_fallback(self):
        self.assertEqual(self._speak_args(self.RECORD, []), ("zh_male_x", "none"))

    def test_flags_override_profile(self):
        argv = ["--tts-voice", "zh_female_y", "--fallback", "system"]
        self.assertEqual(self._speak_args(self.RECORD, argv), ("zh_female_y", "system"))

    def test_defaults_without_profile(self):
        self.assertEqual(self._speak_args(None, []), (notify_user.DEFAULT_SEED_VOICE, "system"))


if __name__ == "__main__":
    unittest.main()
