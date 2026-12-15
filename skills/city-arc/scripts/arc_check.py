#!/usr/bin/env python3
"""Check a frame-based shot list and build local cut proofs for human review."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
from fractions import Fraction


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


def check(plan, tol=.06, sync_ms=60, hold=3):
    require(isinstance(plan, dict), "expected a JSON object")
    fps, total, rows = (plan.get(k) for k in ("fps", "frames", "shots"))
    require(number(fps) and fps > 0 and type(total) is int and total > 0,
            "positive fps and integer frames required")
    require(isinstance(rows, list) and len(rows) >= 2, "need two or more shots")
    require(all(isinstance(s, dict) and type(s.get("at")) is int for s in rows),
            "each shot needs its first frame (at)")
    starts = [s["at"] for s in rows] + [total]
    require(starts[0] == 0 and all(a < b for a, b in zip(starts, starts[1:])),
            "shots must start at 0 and increase strictly before the end")
    notes = []
    if plan.get("rights") != "documented":
        notes.append("rights unresolved: local planning only")
    if not isinstance(plan.get("recording"), str) or not plan["recording"].strip():
        notes.append("missing arrival source reference")
    prev = None
    for i, (a, b, shot) in enumerate(zip(starts, starts[1:], rows), 1):
        tag = f"shot {i} at {a}"
        for k in ("zh", "en", "sound", "edge", "cue", "motion"):
            require(isinstance(shot.get(k), str) and shot[k].strip(), f"{tag}: missing {k}")
        require(shot["motion"] in ("steady", "follow", "turn"), f"{tag}: invalid motion")
        if i == len(rows):
            if shot["motion"] != "steady":
                notes.append(tag + ": stabilize the ending")
            if (b-a)/fps < hold:
                notes.append(tag + ": short ending")
        if (b-a)/fps < 1:
            notes.append(tag + ": check title reading time")
        if "sync" in shot:
            pair = shot["sync"]
            require(isinstance(pair, list) and len(pair) == 2 and
                    all(type(f) is int and a <= f < b for f in pair),
                    tag + ": sync must contain two frames in the shot")
            if abs(pair[0]-pair[1])*1000/fps > sync_ms:
                notes.append(tag + ": check action sync")
        for field in ("in", "out"):
            arc = shot.get(field)
            if arc is None:
                if (field == "in" and i > 1) or (field == "out" and i < len(rows)):
                    notes.append(tag + ": inspect unmeasured " + field + " edge")
                continue
            require(isinstance(arc, list) and len(arc) == 5 and
                    all(number(y) and 0 <= y <= 1 for y in arc), tag + ": expected five y values")
            if not (arc[0] > arc[1] > arc[2] < arc[3] < arc[4]) or abs(arc[2]-.5) > tol:
                notes.append(f"{tag}: check {field} crest and slope")
            if field == "in" and prev is not None:
                diff = max(abs(x-y) for x, y in zip(prev, arc))
                if diff > tol:
                    notes.append(f"{tag}: arc mismatch {diff:.3f}")
        prev = shot.get("out")
    return {"shots": len(rows), "cuts": starts[1:-1], "review": notes}


def inspect(path, plan, result, out, threshold):
    import numpy as np
    from PIL import Image, ImageDraw
    name = str(path.resolve(strict=True))
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", name]))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    require(video is not None, "no video stream")
    require(any(s["codec_type"] == "audio" for s in info["streams"]), "no audio stream")
    fps = plan["fps"]
    require(abs(float(Fraction(video["avg_frame_rate"])) - fps) < .001,
            "frame rate differs: use a constant frame rate master")
    w, h = video["width"], video["height"]
    scale = min(480/max(w,h), 1)
    w, h = max(2, round(w*scale)), max(2, round(h*scale))
    cuts = set(result["cuts"])
    want = {c+j for c in cuts for j in (-2, -1, 0, 1)}
    frames, jumps = {}, []
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", name]
    args = ["-map", f"0:{video['index']}", "-vf", f"scale={w}:{h}:flags=area",
            "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    count, prev = 0, None
    with subprocess.Popen(cmd+args, stdout=subprocess.PIPE) as proc:
        try:
            while True:
                data = proc.stdout.read(w*h*3)
                if not data:
                    break
                require(len(data) == w*h*3, "partial video frame")
                if count in want:
                    frames[count] = Image.frombytes("RGB", (w,h), data)
                pixels = np.frombuffer(data, dtype=np.uint8).reshape(h,w,3)[::3,::3].astype(np.int16)
                if prev is not None and np.abs(pixels-prev).mean() >= threshold:
                    jumps.append(count)
                count += 1
                prev = pixels
        except BaseException:
            proc.kill()
            raise
        require(proc.wait() == 0, "video decode failed")
    require(count == plan["frames"], f"decoded {count} frames, expected {plan['frames']}")
    samples, active = 0, set()
    with subprocess.Popen(cmd+["-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                          stdout=subprocess.PIPE) as proc:
        while True:
            block = proc.stdout.read(3200)
            if not block:
                break
            pcm = np.frombuffer(block, dtype="<i2")
            if np.max(np.abs(pcm.astype(np.int32))) > 32:
                active.add(int(samples * fps / 16000))
            samples += len(pcm)
        require(proc.wait() == 0, "audio decode failed")
    require(samples > 0 and active, "no audible audio samples")
    if abs(samples/16000-count/fps) > max(.1, 2/fps):
        result["review"].append("check audio duration against picture")
    for a,b in zip([0]+sorted(cuts), sorted(cuts)+[count]):
        if not any(a <= f < b for f in active):
            result["review"].append(f"check quiet shot at {a}")
    result.update(decoded=count, audio_s=round(samples/16000,3), jumps=jumps)
    for f in sorted(set(jumps)-cuts):
        result["review"].append(f"unexpected change at frame {f}")
    for f in sorted(cuts-set(jumps)):
        result["review"].append(f"subtle or missing cut at frame {f}")
    # Preserve both actual sides of every edit. Never blend these proofs into the film.
    for c in sorted(cuts):
        strip = Image.new("RGB", (5*w, h+24), "#181818")
        draw = ImageDraw.Draw(strip)
        panels = [(str(i),frames.get(i)) for i in (c-2,c-1)]
        panels.append(("50% overlay",Image.blend(frames[c-1],frames[c],.5)))
        panels.extend((str(i),frames.get(i)) for i in (c,c+1))
        for j,(label,frame) in enumerate(panels):
            if frame is not None:
                strip.paste(frame,(j*w,0))
                draw.text((j*w+4,h+5),label,fill="white")
        strip.save(out / f"cut-{c:06d}.jpg",quality=93)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("--video", type=Path, help="local CFR movie with audio")
    p.add_argument("--out", type=Path, help="new review directory, required with --video")
    for name, default in [("tol",.06),("sync-ms",60),("hold",3),("jump",24)]:
        p.add_argument("--"+name,type=float,default=default)
    args = p.parse_args()
    try:
        require(all(number(v) and v>=0 for v in (args.tol,args.sync_ms,args.hold,args.jump)),
                "thresholds must be finite and nonnegative")
        require(not args.video or args.out, "use --out with --video")
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        result = check(plan,args.tol,args.sync_ms,args.hold)
        if args.out:
            args.out.mkdir(parents=True,exist_ok=False)
        if args.video:
            inspect(args.video,plan,result,args.out,args.jump)
        report = json.dumps(result,ensure_ascii=False,indent=2)
        if args.out:
            (args.out/"report.json").write_text(report+"\n", encoding="utf-8")
        print(report)
        return 1 if result["review"] else 0
    except (ValueError, OSError, KeyError, ImportError, ArithmeticError, subprocess.SubprocessError) as e:
        print("Check failed:", e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
