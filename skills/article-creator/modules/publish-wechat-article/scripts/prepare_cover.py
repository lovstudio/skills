#!/usr/bin/env python3
"""Export two independent, unbranded crops from a reviewed local image."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps


COVER_COMPOSITION_SCHEMA = "lov-wechat-cover-composition/v1"
SIZES = {"wide": (1880, 800), "square": (800, 800)}


def image_evidence(data: bytes, size: tuple[int, int]) -> dict[str, Any]:
    return {"size": list(size), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def render_crops(background: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    if not background.is_file():
        raise ValueError("无标原图必须是本地文件。")
    data = background.read_bytes()
    with Image.open(io.BytesIO(data)) as original:
        if getattr(original, "is_animated", False):
            raise ValueError("请先确认一张静态无标原图。")
        source = image_evidence(data, original.size)
        image = ImageOps.exif_transpose(original)
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            image = Image.new("RGB", image.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        else:
            image = image.convert("RGB")

    exports = {}
    for role, size in SIZES.items():
        crop = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
        output = io.BytesIO()
        crop.save(output, "JPEG", quality=92, subsampling=0, optimize=True)
        exports[role] = output.getvalue()
    return source, exports


def prepare_cover(background: Path, output_dir: Path, *, confirm_logo_free: bool) -> dict[str, Any]:
    if confirm_logo_free is not True:
        raise ValueError("请人工核对发布身份和原图无标后使用 --confirm-logo-free。")
    background = background.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    paths = {role: output_dir / f"share-cover-{role}.jpg" for role in SIZES}
    receipt_path = output_dir / "cover-composition.json"
    for path in (*paths.values(), receipt_path):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"为保护原图和旧版封面，请换用新输出目录。已存在 {path.name}")

    source, exports = render_crops(background)
    output_dir.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    for role, data in exports.items():
        path = paths[role]
        with path.open("xb") as file:
            file.write(data)
        artifacts[role] = {"jpg": str(path), **image_evidence(data, SIZES[role])}

    receipt = {
        "schema": COVER_COMPOSITION_SCHEMA,
        "publisherLogoPresent": False,
        "backgroundLogoFreeConfirmed": True,
        "background": str(background),
        "backgroundSha256": source["sha256"],
        "backgroundBytes": source["bytes"],
        "backgroundSize": source["size"],
        "shareCoverUpload": str(paths["wide"]),
        "artifacts": artifacts,
    }
    with receipt_path.open("x", encoding="utf-8") as file:
        json.dump(receipt, file, ensure_ascii=False, indent=2)
        file.write("\n")
    return {**receipt, "receipt": str(receipt_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description="从已审核的无标原图独立导出横方两版分享封面。")
    parser.add_argument("--background", type=Path, required=True, help="已确认的无标静态图片")
    parser.add_argument("--output-dir", type=Path, required=True, help="保存两张 JPG 和收据的目录")
    parser.add_argument("--confirm-logo-free", action="store_true", required=True,
                        help="确认已人工核对发布身份、本篇无标要求和原图无标")
    args = parser.parse_args()
    try:
        result = prepare_cover(args.background, args.output_dir, confirm_logo_free=args.confirm_logo_free)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
