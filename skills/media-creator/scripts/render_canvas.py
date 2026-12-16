#!/usr/bin/env python3
"""Render an offline canvas cut as a review MP4. Never execute the embedded JS."""
import argparse
import base64
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

from concept_canvas import TYPES


def read_project(path):
    text = path.read_text(encoding="utf-8")
    marker = '<script type="application/json" id="plan">'
    if marker not in text:
        raise ValueError("缺少画布数据")
    return json.loads(text.split(marker, 1)[1].split("</script>", 1)[0])


def number(value, upper):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= upper:
        raise ValueError("无效的时长、时间点或音量")
    return value


def command(data, folder, dest, size):
    """Use only explicit embedded media. Never pass source names or URLs to FFmpeg."""
    if not re.fullmatch(r"[1-9]\d{1,3}x[1-9]\d{1,3}", size):
        raise ValueError("请指定偶数宽高，如 540x960")
    width, height = map(int, size.split("x"))
    if width % 2 or height % 2 or max(width, height) > 4096:
        raise ValueError("宽高须为不超过 4096 的偶数")
    args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n"]
    cache = {}

    def media(idx, audio=False):
        if type(idx) is not int or not 0 <= idx < len(data["assets"]):
            raise ValueError("选中的镜头缺少素材")
        head, _, body = data["assets"][idx]["url"].partition(",")
        ext = next((k for k, v in TYPES.items() if head == "data:"+v+";base64"), None)
        if not ext or head.startswith("data:audio/") != audio:
            raise ValueError("素材必须是画布内嵌的媒体")
        if idx not in cache:
            local = folder / ("asset%d." % idx + ext)
            local.write_bytes(base64.b64decode(body, validate=True))
            args.extend(["-protocol_whitelist", "file", "-format_whitelist",
                         "mov,matroska,mp3,wav,ogg,image2,jpeg_pipe,png_pipe,webp_pipe",
                         "-i", str(local)])
            cache[idx] = len(cache)
        return cache[idx]

    tracks = data["tracks"]
    cuts = data["shots"]
    order = data["order"]
    if any(type(i) is not int for i in order) or sorted(order) != list(range(len(cuts))):
        raise ValueError("时间线顺序无效")
    visual, spoken, filters = [], [], []
    voice = tracks["voice"]
    bgm = tracks["music"]
    frames, end = 0, 0
    for i in order:
        s = cuts[i]
        if not s["enabled"]:
            continue
        start = number(s["start"], 86400)
        end += number(s["duration"], 86400)
        count = round(end * 30) - frames
        if count < 1:
            raise ValueError("镜头过短")
        frames += count
        dur = count / 30
        stream = media(s["use"])
        filters.append(f"[{stream}:v]setpts=PTS-STARTPTS,scale={width}:{height}:"
                       f"force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
                       f"setsar=1,format=yuv420p,fps=30,tpad=stop_mode=clone:stop_duration={dur},"
                       f"trim=end_frame={count},setpts=PTS-STARTPTS[v{i}]")
        visual.append(f"[v{i}]")
        if voice["id"] is not None:
            stream = media(voice["id"], True)
            filters.append(f"[{stream}:a]aresample=48000,apad,atrim=start={start}:duration={dur},"
                           f"asetpts=PTS-STARTPTS[a{i}]")
            spoken.append(f"[a{i}]")
    if not visual:
        raise ValueError("没有启用的镜头")
    filters.append("".join(visual) + f"concat=n={len(visual)}:v=1:a=0[v]")
    mix = []
    if spoken:
        filters.append("".join(spoken) + f"concat=n={len(spoken)}:v=0:a=1,"
                       f"volume={number(voice['gain'], 1)}[voice]")
        mix.append("[voice]")
    if bgm["id"] is not None:
        stream = media(bgm["id"], True)
        filters.append(f"[{stream}:a]aresample=48000,apad,atrim=duration={frames/30},"
                       f"volume={number(bgm['gain'], 1)}[music]")
        mix.append("[music]")
    if mix:
        filters.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0,"
                       "alimiter=limit=0.655:level=false:latency=true[mix]")
    args.extend(["-filter_complex_threads", "3", "-filter_complex", ";".join(filters), "-map", "[v]"])
    if mix:
        args.extend(["-map", "[mix]", "-c:a", "aac", "-b:a", "160k"])
    return args + ["-map_metadata", "-1", "-c:v", "libx264", "-preset", "veryfast",
                   "-threads", "4", "-crf", "18", "-movflags", "+faststart", str(dest)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("canvas", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--size", default="540x960")
    args = p.parse_args()
    try:
        dest = args.output
        if dest.exists() or dest.is_symlink() or dest.suffix.lower() != ".mp4":
            raise ValueError("请选择未使用的 MP4 文件名")
        with tempfile.TemporaryDirectory() as tmp:
            cmd = command(read_project(args.canvas), Path(tmp), dest.absolute(), args.size)
            subprocess.run(cmd, check=True)
        print(dest)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
