#!/usr/bin/env python3
"""Splice a re-rendered stretch back into a finished film: only frames [K1, K2) change, every other frame and the audio stay byte for byte.

  "$PY" scripts/splice_patch.py FINAL.mp4 PATCH.mp4 K1 K2 [OUT.mp4]

K1 and K2 are frame numbers at 30 fps. K1 must be a keyframe of FINAL, and K2 a keyframe or FINAL's frame count, for a patch that runs to the end
of the film. PATCH holds exactly the frames K1 to K2-1, rendered with the same encoding parameters as FINAL.

Checks: frame count and even timestamps, the whole film decodes, per-frame MD5 outside the range equals FINAL, per-frame MD5 inside
equals PATCH, audio stream bytes equal FINAL. Any failure exits non-zero and nothing is written or replaced.

Without OUT the spliced film takes FINAL's name once the checks pass, because that is the name package_deliverables.py delivers, and the old film stays
as <stem>-pre-splice-<n>.mp4 with the first free n. With OUT the spliced film goes there and FINAL stays as it was. Either way the scans have not seen the
new frames: run render_film.py --mode rescan next.
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

FPS = 30
COLOR = "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"
FINAL_NAME = re.compile(r"final-.+-([a-z][a-z0-9_]*)-\d+p\.mp4")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"FAILED {' '.join(map(str, cmd))[:220]}\n{r.stderr[-1500:]}")
    return r.stdout


def time_base(p) -> Fraction:
    return Fraction(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=time_base", "-of", "csv=p=0", str(p)]).strip().split(",")[0])


def ticks_per_frame(p) -> int:
    """Timestamps count in the stream's own time base: an MP4 can carry 1/15360, 1/90000 or anything else."""
    tb = time_base(p)
    ticks = 1 / (tb * FPS)
    if ticks.denominator != 1:
        raise SystemExit(f"{Path(p).name}: 时基 {tb} 下每帧不是整数 tick，无法按帧校验")
    return int(ticks)


def key_frames(p):
    ticks = ticks_per_frame(p)
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries", "frame=pts", "-of", "csv=p=0", str(p)])
    return [int(line.split(",")[0]) // ticks for line in out.splitlines() if line.strip()]


def frame_count(p) -> int:
    return int(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(p)]).strip().split(",")[0])


def extradata(p):
    return run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_data", "-show_entries", "stream=extradata", "-of", "default=nw=1", str(p)])


def frame_md5(p, stream="v:0"):
    out = run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(p), "-map", f"0:{stream}", "-f", "framemd5", "-"])
    return [line.split(",")[-1].strip() for line in out.splitlines() if line and not line.startswith("#")]


def audio_md5(p):
    return run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(p), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"]).strip()


def concat_line(p) -> str:
    """One entry of a concat list. Inside single quotes only a quote needs care, and it has to step outside them."""
    return "file '" + str(p).replace("'", "'\\''") + "'\n"


def set_aside(final: Path) -> Path:
    """Give FINAL its <stem>-pre-splice-<n>.mp4 name. A hard link, so that the official name is never empty even if this is killed before the replace
    that follows, and link refuses a name already taken, so an earlier one is never overwritten."""
    n = 1
    while True:
        kept = final.with_name(f"{final.stem}-pre-splice-{n}{final.suffix}")
        try:
            os.link(final, kept)
            return kept
        except FileExistsError:
            n += 1
        except OSError:  # a volume without hard links, such as exFAT
            if not kept.exists():
                os.rename(final, kept)
                return kept
            n += 1


def rescan_command(film: Path) -> str:
    named = FINAL_NAME.fullmatch(film.name)
    project = next((d / "project.json" for d in film.resolve().parents if (d / "project.json").is_file()), None)
    cmd = [sys.executable, "-B", str(Path(__file__).resolve().parent / "render_film.py"), "--mode", "rescan", named.group(1) if named else "NAME"]
    return shlex.join(cmd + (["--project", str(project)] if project else []))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("final", type=Path, metavar="FINAL")
    ap.add_argument("patch", type=Path, metavar="PATCH")
    ap.add_argument("k1", type=int, metavar="K1")
    ap.add_argument("k2", type=int, metavar="K2")
    ap.add_argument("out", type=Path, nargs="?", metavar="OUT", help="write here and leave FINAL alone (default: take FINAL's name and keep the old film as <stem>-pre-splice-<n>.mp4)")
    a = ap.parse_args()
    final, patch, k1, k2, out = a.final, a.patch, a.k1, a.k2, a.out
    if out and out.resolve() == final.resolve():
        raise SystemExit("OUT 不能是 FINAL：要就地替换就不写 OUT，脚本会先把原片留成 -pre-splice-<n>.mp4")
    workdir = (out or final).parent
    if not workdir.is_dir():
        raise SystemExit(f"OUT 所在目录不存在：{workdir}")
    total = frame_count(final)
    if not 0 <= k1 < k2 <= total:
        raise SystemExit(f"需要 0 <= K1 < K2 <= {total}：{k1} {k2}")
    keys = key_frames(final)
    if k1 not in keys or (k2 != total and k2 not in keys):
        raise SystemExit(f"K1 必须是关键帧，K2 必须是关键帧或总帧数 {total}：{k1} {k2}；附近关键帧 {[k for k in keys if k1 - 150 < k < k2 + 150]}")
    with tempfile.TemporaryDirectory(dir=workdir) as td:
        td = Path(td).resolve()  # relative paths in a concat list resolve against the list's own directory, so use absolute paths throughout
        pc = td / "patch.mp4"
        # concat does not rescale between files, so the patch takes FINAL's time base here
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(patch), "-map", "0:v:0", "-c:v", "copy", "-bsf:v", COLOR,
             "-video_track_timescale", str(time_base(final).denominator), str(pc)])
        a_data, b_data = extradata(final), extradata(pc)
        if a_data != b_data:
            raise SystemExit(f"SPS/PPS 不同，不能直接拼：\n{a_data}\n{b_data}")
        # Not concat's inpoint/outpoint: outpoint compares DTS, so with B-frames it carries a few frames of the next GOP.
        # Cutting into segments at the keyframes and replacing a whole segment has no such edge.
        cuts = [k for k in (k1, k2) if 0 < k < total]  # the segment muxer refuses frame 0, and a patch of the opening has nothing before it; one running to the end has nothing after it
        if cuts:
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(final), "-map", "0:v:0", "-c", "copy", "-f", "segment",
                 "-segment_frames", ",".join(map(str, cuts)), "-reset_timestamps", "1", "-segment_format", "mp4", str(td / "seg_%03d.mp4")])
            if not all((td / f"seg_{i:03d}.mp4").exists() for i in range(len(cuts) + 1)):
                raise SystemExit(f"切段失败：没有得到 {len(cuts) + 1} 段")
        parts = ([td / "seg_000.mp4"] if k1 > 0 else []) + [pc] + ([td / f"seg_{len(cuts):03d}.mp4"] if k2 < total else [])
        lst = td / "list.txt"
        lst.write_text("".join(concat_line(p) for p in parts), encoding="utf-8")
        tmp = td / "out.mp4"
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(final),
             "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-map_metadata", "1", "-movflags", "+faststart", str(tmp)])

        ticks = ticks_per_frame(tmp)
        pts = [int(line.split(",")[0]) for line in run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts", "-of", "csv=p=0", str(tmp)]).splitlines() if line.strip()]
        n = len(pts)
        old = frame_md5(final)
        if n != len(old):
            raise SystemExit(f"帧数不符：{n} vs {len(old)}")
        if any(pts[i + 1] - pts[i] != ticks for i in range(n - 1)) or pts[0] != 0:
            raise SystemExit(f"时间戳不均匀：首帧 {pts[0]}，步长 {sorted(set(pts[i + 1] - pts[i] for i in range(n - 1)))[:6]}")
        new = frame_md5(tmp)
        pm = frame_md5(pc)
        if len(pm) != k2 - k1:
            raise SystemExit(f"补丁帧数 {len(pm)} ≠ {k2 - k1}")
        outside = [i for i in list(range(k1)) + list(range(k2, n)) if new[i] != old[i]]
        inside = [i for i in range(k1, k2) if new[i] != pm[i - k1]]
        if outside or inside:
            raise SystemExit(f"逐帧不符：区间外 {outside[:10]}，区间内 {inside[:10]}")
        if audio_md5(tmp) != audio_md5(final):
            raise SystemExit("音频流字节不同")
        kept = None if out else set_aside(final)
        tmp.replace(out or final)
    film = out or final
    print(f"OK frames={n} replaced=[{k1},{k2}) outside_identical={n - (k2 - k1)} size={film.stat().st_size}")
    if kept:
        print(f"{film.name} is now the spliced film; the old one is {kept}")
        print("next: the scans have not seen the new frames, and package_deliverables.py stops until they have: " + rescan_command(film))
    else:
        print(f"{final.name} is unchanged, so package_deliverables.py does not deliver {film.name}. Leave out OUT to replace it.")


if __name__ == "__main__":
    main()
