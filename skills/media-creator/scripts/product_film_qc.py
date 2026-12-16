#!/usr/bin/env python3
"""Check local product cuts and optionally sample the final QR code. Never opens a URL."""
import argparse
import json
import subprocess
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlsplit

from media_probe import build_report, run_ffprobe


def check_media(path, orientation):
    info = build_report(path, run_ffprobe(path))
    if len(info["video"]) != 1 or len(info["audio"]) != 1:
        raise ValueError(f"{orientation}: expected one video and one mixed audio track")
    video, audio = info["video"][0], info["audio"][0]
    width, height = video["width"], video["height"]
    if width == height or (width > height) != (orientation == "landscape"):
        raise ValueError(f"{orientation}: unexpected frame dimensions {width}x{height}")
    fps = float(Fraction(video.get("avg_frame_rate") or "0"))
    seconds = video.get("duration")
    sound = audio.get("duration")
    if not fps > 0 or not seconds or not sound or abs(seconds - sound) > 1 / fps + .001:
        raise ValueError(f"{orientation}: missing duration or A/V drift over one frame")
    return {"dimensions": [width, height], "fps": fps, "seconds": seconds}


def audio_hash(path):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:a:0",
           "-c:a", "pcm_s16le", "-f", "hash", "-hash", "sha256", "pipe:1"]
    return subprocess.check_output(cmd).decode("ascii").strip()


def check_qr(path, start, end, duration, target):
    if not 0 <= start < end <= duration:
        raise ValueError("QR window must fall within the encoded video")
    try:
        import cv2
    except ImportError as exc:
        raise ValueError("QR checks require opencv-python and numpy") from exc
    decoder = cv2.QRCodeDetector()
    samples = []
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError("Cannot open video for QR checks")
        for fraction in (.1, .5, .9):
            t = start + (end - start) * fraction
            if not cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000):
                raise ValueError(f"Cannot seek to {t:.3f}s")
            ok, frame = cap.read()
            frame_id = int(cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1
            if not ok or frame_id < 0 or (samples and frame_id <= samples[-1]["frame"]):
                raise ValueError("QR check needs three distinct readable frames")
            decoded = decoder.detectAndDecode(frame)[0]
            if not decoded:
                small = cv2.resize(frame, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
                decoded = decoder.detectAndDecode(small)[0]
            if decoded != target:
                raise ValueError(f"QR missing or wrong at frame {frame_id} ({t:.3f}s)")
            samples.append({"frame": frame_id, "target_matches": True})
    finally:
        cap.release()
    return samples


def audit(cuts, url=None, window=None):
    if not cuts:
        raise ValueError("Pass --landscape and/or --portrait")
    if (url is None) != (window is None):
        raise ValueError("Pass --qr-url and --qr-window together")
    if url is not None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
            raise ValueError("Use an HTTP(S) destination without credentials")
    results = {}
    for orientation, path in cuts.items():
        path = path.resolve(strict=True)
        if not path.is_file():
            raise ValueError("Expected a local file")
        report = check_media(path, orientation)
        if window is not None:
            report["qr_samples"] = check_qr(path, *window, report["seconds"], url)
        results[orientation] = report
    if len(results) == 2:
        a, b = results.values()
        if abs(a["seconds"] - b["seconds"]) > 1 / min(a["fps"], b["fps"]) + .001:
            raise ValueError("Cuts differ by more than one frame")
        if len({audio_hash(path.resolve()) for path in cuts.values()}) != 1:
            raise ValueError("Cuts have different decoded audio")
    return {"cuts": results, "same_audio": True if len(cuts) == 2 else None,
            "qr": "matched" if window is not None else "not_checked", "url_access": "not_checked"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--landscape", type=Path)
    parser.add_argument("--portrait", type=Path)
    parser.add_argument("--qr-url")
    parser.add_argument("--qr-window", nargs=2, type=float, metavar=("START", "END"))
    args = parser.parse_args()
    cuts = {k: v for k, v in vars(args).items() if k in ("landscape", "portrait") and v}
    try:
        print(json.dumps(audit(cuts, args.qr_url, args.qr_window), indent=2))
    except (OSError, ValueError, KeyError, RuntimeError, ZeroDivisionError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
