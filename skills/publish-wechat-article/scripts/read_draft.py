#!/usr/bin/env python3
"""Read exactly one existing article. Snapshots are private and never overwritten."""
import argparse
import json
import os
from pathlib import Path

from draft_patch import tree, verify_delivery
from publish_via_gateway import (DEFAULT_GATEWAY_BASE, GatewayPublishError, WechatGatewayClient,
                                 resolve_env_manager_path, resolve_managed_secrets)


def capture(client, media_id, index, output, package=None):
    if index < 0 or not media_id.strip():
        raise ValueError("请指定原草稿和非负序号。")
    snapshot = client.get_draft(media_id, index)
    if snapshot.get("media_id") != media_id or snapshot.get("index") != index:
        raise ValueError("草稿目标不匹配。")
    tree(snapshot)
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(output, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, ensure_ascii=False)
    result = {"state": "draft_read", "articleSha256": snapshot["article_sha256"], "index": index}
    if package:
        result.update(verify_delivery(snapshot, package))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("media-id", "app-id", "wechat-secret-locator", "gateway-key-locator"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--index", type=int, default=0)
    parser.add_argument("--gateway-base", default=DEFAULT_GATEWAY_BASE)
    parser.add_argument("--env-manager-script")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--media-package", type=Path)
    args = parser.parse_args()
    try:
        secrets = resolve_managed_secrets(env_manager_script=resolve_env_manager_path(args.env_manager_script),
                                         wechat_secret_locator=args.wechat_secret_locator,
                                         gateway_key_locator=args.gateway_key_locator)
        client = WechatGatewayClient(args.gateway_base, args.app_id, secrets)
        print(json.dumps(capture(client, args.media_id, args.index, args.output, args.media_package)))
    except (ValueError, KeyError, IndexError, TypeError, OSError, GatewayPublishError) as exc:
        parser.exit(2, "读取或核验未完成，请核对目标、快照文件名与媒体绑定。类型 " + type(exc).__name__ + "\n")


if __name__ == "__main__":
    main()
