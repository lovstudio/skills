#!/usr/bin/env python3
"""发系统通知 + 语音播报，用于需要用户到场的交互卡点。

这个脚本存在的理由是「被叫到」这件事不能靠记得：发布流程里有两处必须让用户
真的看见——交出浏览器控制权等扫码，以及提交前确认终稿。两处都可能发生在用户
不看终端的时候，光把文字打在对话里等于没通知。

只做通知，不做等待，也不做任何页面操作。等待逻辑留给调用方（控制权轮询 /
停下来等用户回话），这样通知失败不会连带阻塞流程。

行为：
- `--tts-provider auto` 先用火山云端语音：有 `VOICENGINE_API_KEY` 时调豆包语音合成 2.0
  （`seed-tts-2.0`，默认音色小何，带一条“像同事当面提醒”的语气指令）；否则有
  `VOLC_APPID` / `VOLC_TOKEN` 时调旧版 v1 接口。拿到音频后用 `afplay` 后台播放。
- 云端没配或请求失败时按 `--fallback` 处理：`system` 降级到 macOS `say`（默认中文语音
  Tingting），`none` 不出声、只发通知。
- 音色和降级方式的取值顺序：命令行参数 > 共享 Profile 的
  `skills.lov-media-publisher.records.notify_tts`（`voice`、`fallback`）> 默认值（小何、`system`）。
- 其他平台只在 stdout 打印，退出码仍为 0——通知不是任务的一部分，缺它不该让
  发布失败。
- 播报在后台起，不等它念完；通知与播报各自失败都只降级为 warning。

用法：

    python3 notify_user.py --title "视频号发布" \
        --message "终稿待确认：短标题/描述/话题/封面已就绪，等你确认后再发表" \
        --speech "视频号终稿已准备好，请确认后我再发表"
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path

SEED_TTS_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
SEED_TTS_RESOURCE = "seed-tts-2.0"
DEFAULT_SEED_VOICE = "zh_female_xiaohe_uranus_bigtts"  # 小何
SEED_TTS_TONE = "像同事当面提醒你一件事：语气自然、平和，语速正常，不要播音腔。"
FALLBACKS = ("system", "none")
PROFILE_RECORD = ("skills", "lov-media-publisher", "records", "notify_tts")


def _osascript_literal(text: str) -> str:
    """转义成 AppleScript 字符串字面量，避免文案里的引号截断脚本。"""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def send_notification(title: str, message: str, sound: str = "Ping") -> dict:
    if platform.system() != "Darwin" or not shutil.which("osascript"):
        return {"sent": False, "reason": "osascript unavailable"}
    script = (
        f'display notification "{_osascript_literal(message)}"'
        f' with title "{_osascript_literal(title)}"'
        f' sound name "{_osascript_literal(sound)}"'
    )
    try:
        subprocess.run(
            ["osascript", "-e", script],
            check=True, capture_output=True, timeout=10,
        )
        return {"sent": True}
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        return {"sent": False, "reason": str(exc)}


def _profile_path() -> Path:
    """与共享 Profile 的读写脚本同一套解析顺序。"""
    configured = os.environ.get("SKILL_PROFILE_PATH") or os.environ.get("SKILLS_PROFILE_PATH")
    if configured:
        return Path(os.path.expandvars(configured)).expanduser()
    config_dir = os.environ.get("SKILLS_CONFIG_DIR")
    if config_dir:
        config_root = Path(os.path.expandvars(config_dir)).expanduser()
    elif os.environ.get("XDG_CONFIG_HOME"):
        config_root = Path(os.path.expandvars(os.environ["XDG_CONFIG_HOME"])).expanduser() / "agent-skills"
    else:
        config_root = Path.home() / ".config" / "agent-skills"
    candidates = (
        Path.home() / ".lovstudio" / "skills" / "profile.json",
        Path.home() / ".skill-publisher" / "skills" / "profile.json",
        config_root / "profile.json",
    )
    return next((c for c in candidates if c.exists()), candidates[-1])


def load_notify_prefs() -> dict:
    """读作者在 Profile 里定过的播报偏好；读不到就当没有，通知照发。"""
    try:
        node = json.loads(_profile_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    for key in PROFILE_RECORD:
        node = node.get(key) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else {}


def _play_audio_in_background(audio: bytes, suffix: str = ".mp3") -> dict:
    if platform.system() != "Darwin" or not shutil.which("afplay"):
        return {"spoken": False, "provider": "volcengine", "reason": "afplay unavailable"}
    try:
        with tempfile.NamedTemporaryFile(prefix="lov-publisher-tts-", suffix=suffix, delete=False) as handle:
            handle.write(audio)
            audio_path = handle.name
        cleanup_program = (
            "import os,subprocess,sys; "
            "p=sys.argv[1]; "
            "subprocess.run(['/usr/bin/afplay', p], check=False, "
            "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); "
            "os.unlink(p) if os.path.exists(p) else None"
        )
        subprocess.Popen(
            [sys.executable, "-c", cleanup_program, audio_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"spoken": True, "provider": "volcengine"}
    except OSError as exc:
        return {"spoken": False, "provider": "volcengine", "reason": str(exc)}


def synthesize_seed_tts(text: str, voice: str, api_key: str) -> bytes:
    """调豆包语音合成 2.0，返回 mp3 字节。接口按行返回 JSON，音频分块放在 `data` 里。"""
    body = {
        "user": {"uid": "lov-media-publisher"},
        "req_params": {
            "text": text,
            "speaker": voice,
            "audio_params": {"format": "mp3", "sample_rate": 24000},
            # 语气指令放在 context_texts 第一条，不计费。
            "additions": json.dumps({"context_texts": [SEED_TTS_TONE]}, ensure_ascii=False),
        },
    }
    request = urllib.request.Request(
        SEED_TTS_URL,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Api-Key": api_key,
            "X-Api-Resource-Id": SEED_TTS_RESOURCE,
            "X-Api-Request-Id": str(uuid.uuid4()),
        },
        method="POST",
    )
    # 试听时有一次请求用了 17.8 秒，15 秒会把它当成失败。
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read().decode("utf-8")
    audio = b""
    for line in raw.splitlines():
        if not line.strip():
            continue
        chunk = json.loads(line)
        if chunk.get("code") not in (0, 20000000, None):
            raise ValueError(f"TTS response code {chunk.get('code')}: {chunk.get('message', 'unknown')}")
        if chunk.get("data"):
            audio += base64.b64decode(chunk["data"])
    if not audio:
        raise ValueError("TTS returned no audio")
    return audio


def speak_volcengine_v1(text: str) -> dict:
    app_id = os.environ.get("VOLC_APPID")
    token = os.environ.get("VOLC_TOKEN")
    if not app_id or not token:
        return {"spoken": False, "provider": "volcengine", "reason": "credentials unavailable"}

    body = {
        "app": {"appid": app_id, "token": token, "cluster": os.environ.get("VOLC_TTS_CLUSTER", "volcano_tts")},
        "user": {"uid": "lov-media-publisher"},
        "audio": {
            "voice_type": os.environ.get("VOLC_TTS_VOICE", "zh_female_wanqudashu_moon_bigtts"),
            "encoding": "mp3",
            "speed_ratio": 1.0,
            "rate": 24000,
            "bitrate": 160,
        },
        "request": {"reqid": str(uuid.uuid4()), "text": text, "operation": "query"},
    }
    request = urllib.request.Request(
        "https://openspeech.bytedance.com/api/v1/tts",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer;{token}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("code") != 3000 or not payload.get("data"):
            return {
                "spoken": False,
                "provider": "volcengine",
                "reason": f"TTS response code {payload.get('code')}: {payload.get('message', 'unknown')}",
            }
        return _play_audio_in_background(base64.b64decode(payload["data"]))
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        return {"spoken": False, "provider": "volcengine", "reason": str(exc)}


def speak_volcengine(text: str, voice: str = DEFAULT_SEED_VOICE) -> dict:
    api_key = os.environ.get("VOICENGINE_API_KEY")
    if not api_key:
        return speak_volcengine_v1(text)
    meta = {"api": SEED_TTS_RESOURCE, "voice": voice}
    try:
        audio = synthesize_seed_tts(text, voice, api_key)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return {"spoken": False, "provider": "volcengine", **meta, "reason": str(exc)}
    return {**_play_audio_in_background(audio), **meta}


def speak_system(text: str, voice: str = "Tingting") -> dict:
    if platform.system() != "Darwin" or not shutil.which("say"):
        return {"spoken": False, "provider": "system", "reason": "say unavailable"}
    try:
        # 不等播报结束：它可能念好几秒，而调用方要立刻进入等待逻辑。
        subprocess.Popen(
            ["say", "-v", voice, text],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return {"spoken": True, "provider": "system"}
    except OSError as exc:
        return {"spoken": False, "provider": "system", "reason": str(exc)}


def speak(text: str, provider: str = "auto", voice: str = "Tingting",
          tts_voice: str = DEFAULT_SEED_VOICE, fallback: str = "system") -> dict:
    if provider in {"auto", "volcengine"}:
        result = speak_volcengine(text, tts_voice)
        if result["spoken"] or provider == "volcengine":
            return result
        if fallback == "none":
            return {**result, "fallback": "none"}
    return speak_system(text, voice)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="系统通知 + 语音播报")
    p.add_argument("--title", default="视频号发布", help="通知标题")
    p.add_argument("--message", required=True, help="通知正文，一行，简短")
    p.add_argument("--speech", default=None,
                   help="播报文本；缺省时用 --message")
    p.add_argument("--voice", default="Tingting", help="macOS 语音名")
    p.add_argument(
        "--tts-provider",
        choices=("auto", "volcengine", "system"),
        default="auto",
        help="语音提供方；auto 先用火山云端语音，失败时按 --fallback 处理",
    )
    p.add_argument("--tts-voice", default=None,
                   help="豆包语音合成 2.0 的音色 ID；缺省取 Profile，再缺省用小何")
    p.add_argument("--fallback", choices=FALLBACKS, default=None,
                   help="云端语音失败时：system 用 macOS say，none 只发通知；缺省取 Profile，再缺省 system")
    p.add_argument("--sound", default="Ping", help="通知提示音")
    p.add_argument("--no-speech", action="store_true", help="只发通知，不播报")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    prefs = load_notify_prefs()
    tts_voice = args.tts_voice or prefs.get("voice") or DEFAULT_SEED_VOICE
    fallback = args.fallback or prefs.get("fallback")
    if fallback not in FALLBACKS:
        fallback = "system"

    result = {
        "platform": platform.system(),
        "notification": send_notification(args.title, args.message, args.sound),
        "speech": {"spoken": False, "reason": "disabled"} if args.no_speech
        else speak(args.speech or args.message, args.tts_provider, args.voice, tts_voice, fallback),
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        n, s = result["notification"], result["speech"]
        print(f"通知：{'已发' if n['sent'] else '未发（' + n.get('reason', '') + '）'}"
              f" · 播报：{'已起' if s['spoken'] else '未起（' + s.get('reason', '') + '）'}"
              f" · TTS：{s.get('provider', 'disabled')}")
        if not n["sent"]:
            print(f"[fallback] {args.title}：{args.message}", file=sys.stderr)

    # 通知失败不阻塞发布流程。
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
