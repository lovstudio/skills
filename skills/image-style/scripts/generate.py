#!/usr/bin/env python3
"""Generate or transform an image through an OpenRouter image model.

Image-to-image: pass one or more --image references. Text-to-image: omit --image.
The prompt is read from a UTF-8 file so long style prompts stay reviewable.

Examples:
  python3 generate.py --prompt-file prompt.txt --image photo.jpg --out out/poster --aspect 2:3
  python3 generate.py --prompt-file prompt.txt --out out/scene --aspect 16:9 --size 1K
  python3 generate.py --prompt-file prompt.txt --image photo.jpg --out out/x --dry-run

The output extension follows the MIME type the model returns (.png, .jpg or .webp).
The script never opens the result in a viewer.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-5.4-image-2"
MIME_BY_SUFFIX = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
EXT_BY_MIME = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
FATAL_HTTP = {400, 401, 402, 403, 404}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--prompt-file", required=True, help="UTF-8 text file holding the final prompt")
    p.add_argument("--image", action="append", default=[], help="Reference image path; repeat for several")
    p.add_argument("--out", required=True, help="Output path without extension (an extension is replaced)")
    p.add_argument("--aspect", default=None, help="Aspect ratio such as 2:3, 3:4, 1:1, 16:9")
    p.add_argument("--size", default="2K", help="image_config.image_size; 2K is verified, use none to omit")
    p.add_argument("--model", default=os.environ.get("IMAGE_STYLE_MODEL", DEFAULT_MODEL))
    p.add_argument("--max-tokens", type=int, default=None, help="Cap completion tokens when credit is tight")
    p.add_argument("--retries", type=int, default=3)
    p.add_argument("--timeout", type=int, default=400, help="Per-request timeout in seconds")
    p.add_argument("--dry-run", action="store_true", help="Print the request summary without calling the API")
    return p.parse_args()


def data_url(path: Path) -> str:
    mime = MIME_BY_SUFFIX.get(path.suffix.lower())
    if not mime:
        raise SystemExit(f"unsupported image type: {path.name} (use png, jpg or webp)")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def image_dimensions(raw: bytes) -> tuple[int, int] | None:
    if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) >= 24:
        return struct.unpack(">II", raw[16:24])
    if raw[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                i += 1
                continue
            marker = raw[i + 1]
            length = struct.unpack(">H", raw[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", raw[i + 5:i + 9])
                return w, h
            i += 2 + length
    return None


def build_payload(args: argparse.Namespace, prompt: str) -> dict:
    content: list[dict] = [{"type": "text", "text": prompt}]
    for ref in args.image:
        content.append({"type": "image_url", "image_url": {"url": data_url(Path(ref).expanduser())}})
    image_config: dict = {}
    if args.aspect:
        image_config["aspect_ratio"] = args.aspect
    if args.size and args.size.lower() != "none":
        image_config["image_size"] = args.size
    payload: dict = {
        "model": args.model,
        "messages": [{"role": "user", "content": content}],
        "modalities": ["image", "text"],
    }
    if image_config:
        payload["image_config"] = image_config
    if args.max_tokens:
        payload["max_tokens"] = args.max_tokens
    return payload


def main() -> int:
    args = parse_args()
    prompt = Path(args.prompt_file).expanduser().read_text(encoding="utf-8").strip()
    if not prompt:
        raise SystemExit("prompt file is empty")
    for ref in args.image:
        if not Path(ref).expanduser().is_file():
            raise SystemExit(f"reference image not found: {ref}")
    payload = build_payload(args, prompt)

    if args.dry_run:
        summary = {
            "model": payload["model"],
            "image_config": payload.get("image_config", {}),
            "references": [Path(r).name for r in args.image],
            "prompt_chars": len(prompt),
            "out": args.out,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set")
    body = json.dumps(payload).encode()
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    for attempt in range(1, args.retries + 1):
        try:
            req = urllib.request.Request(ENDPOINT, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=args.timeout) as resp:
                data = json.loads(resp.read())
            message = data["choices"][0]["message"]
            images = message.get("images") or []
            if not images:
                print(f"attempt {attempt}: no image returned; text={str(message.get('content'))[:400]}", file=sys.stderr)
                continue
            header, b64 = images[0]["image_url"]["url"].split(",", 1)
            mime = header.split(":", 1)[-1].split(";", 1)[0]
            raw = base64.b64decode(b64)
            out = Path(args.out).expanduser()
            ext = "." + EXT_BY_MIME.get(mime, "png")
            # Only strip a real image extension: "poster-v0.2" must keep its ".2".
            out = out.with_suffix(ext) if out.suffix.lower() in MIME_BY_SUFFIX else out.with_name(out.name + ext)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)
            dims = image_dimensions(raw)
            usage = data.get("usage", {})
            print(json.dumps({
                "saved": str(out),
                "width": dims[0] if dims else None,
                "height": dims[1] if dims else None,
                "bytes": len(raw),
                "cost": usage.get("cost"),
            }, ensure_ascii=False))
            return 0
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:400].decode("utf-8", "replace")
            print(f"attempt {attempt}: HTTP {exc.code} {detail}", file=sys.stderr)
            if exc.code in FATAL_HTTP:
                return 1
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            print(f"attempt {attempt}: {type(exc).__name__}: {exc}", file=sys.stderr)
        time.sleep(5 * attempt)
    return 1


if __name__ == "__main__":
    sys.exit(main())
