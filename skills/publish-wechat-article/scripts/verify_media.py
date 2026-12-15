#!/usr/bin/env python3
"""离线检查审稿页、媒体解码与微信导出的一致性。"""

import argparse
import base64
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from article_media import asset, check, js, load, sha, verify_transfer, write
from bs4 import BeautifulSoup


def audit(root):
    root = Path(root).resolve()
    wx = verify_transfer(root)
    proof = load(root / "check/players.json")
    soup = BeautifulSoup((root / "preview.html").read_text(encoding="utf-8"), "html.parser")
    media = soup.select("video,audio")
    check([x["id"] for x in media] == list(proof["players"]), "媒体漏项或顺序错误")
    check(
        [x["id"] for x in soup.select("figure.soundslot")] == ["media-" + x["slot"] for x in wx["media"]],
        "媒体位置或顺序错误",
    )
    for el in soup.select("button[data-for]"):
        check(
            el["data-for"] in proof["players"]
            and 0 <= float(el.get("data-seek", "0")) < proof["players"][el["data-for"]]["seconds"],
            "播放定位错误",
        )
    for im in soup.select("img[src],video[poster]"):
        v = im.get("poster", im["src"])
        check(
            v.startswith("data:image/")
            and sha(base64.b64decode(v.split(",", 1)[1], validate=True))
            in [x["sha256"] for x in proof["assets"].values()],
            "图片资源不匹配",
        )

    def inspect(el):
        key = el["id"]
        data = proof["players"][key]
        path = asset(root, data["src"])
        raw = base64.b64decode(el["src"].split(",", 1)[1], validate=True)
        check(path.read_bytes() == raw and el.name == data["type"], key + " 和原始文件不一致")
        check(0 <= float(el.get("data-start", "0")) < data["seconds"], "开始时间错误")
        streams = ["-map", "0:a:0"] if el.name == "audio" else ["-map", "0:v:0", "-map", "0:a?"]
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(path),
                *streams,
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            check=False,
        )
        check(result.returncode == 0, key + " 解码失败")
        return {"id": key, "sha256": sha(raw), "seconds": data["seconds"], "decoded": True}

    with ThreadPoolExecutor(4) as pool:
        reported = list(pool.map(inspect, media))
    report = {
        "audio": len(soup.select("audio")),
        "video": len(soup.select("video")),
        "images": len(wx["images"]),
        "anchors": len(wx["media"]),
        "media": reported,
        "previewSha256": wx["previewSha256"],
        "lovpenSha256": wx["lovpenSha256"],
    }
    check(not (root / "check").is_symlink(), "校验目录不能是符号链接")
    write(root / "check/media-audit.json", js(report))
    return report


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path.cwd())
    try:
        report = audit(parser.parse_args().folder)
        print({k: v for k, v in report.items() if k != "media"})
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        parser.exit(
            1, str(exc) + "\n" if isinstance(exc, ValueError) else "检查失败，请核对文件和 FFmpeg 环境\n"
        )
