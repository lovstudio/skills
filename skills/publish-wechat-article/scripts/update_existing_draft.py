#!/usr/bin/env python3
"""Update one existing news draft through the gateway, then verify readback."""

import argparse
import handoff
import hashlib
import json
import os
import re
import tempfile
from draft_patch import protect_update
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup
from preflight_article import analyze_article
from publish_via_gateway import (
    DEFAULT_GATEWAY_BASE, GatewayPublishError, WechatGatewayClient,
    audit_remote_lovpen_fidelity, render_lovpen_wechat_html,
    resolve_env_manager_path, resolve_managed_secrets, utc_now,
    validate_wechat_content_size, verify_lovpen_fidelity,
)

METADATA_FIELDS = {"title", "author", "digest", "content_source_url", "thumb_media_id",
                   "need_open_comment", "only_fans_can_comment", "cover_info"}
# Observed live: a draft edited in 公众号助手 came back with thumb_media_id "",
# the gateway merges that "" into the update, and WeChat rejects "" with 40007.
BLANK_THUMB = ("目标草稿的 thumb_media_id 为空，封面只以编辑页 cdn_url 保存，并非封面丢失"
               "。网关会把空值原样并进更新请求，"
               "微信对空 thumb_media_id 返回 40007 invalid media_id。")
RECOVERY = ("可在 --metadata-json 里显式给出本公众号有效的永久图片素材 thumb_media_id（封面会换成该素材；"
            "原封面的素材 ID 可经网关 /material/list 按封面图比对找回，复用后封面不变），或改在网页编辑器里修改（references/editor-enrichment.md）。"
            "不要用 draft/add 新建替代稿。")
ORIGINAL_RESET = ("draft/update 会把网页端声明的原创重置为未声明；"
                  "草稿需要原创时，更新后按编辑器流程重新声明并 verify。")


def wechat_error_code(error):
    match = re.search(r"错误码：(\d+)", str(error))
    return int(match.group(1)) if match else None


def blank_thumb_blocker(before, metadata):
    fields = before.get("article_fields")
    if (not isinstance(fields, dict) or fields.get("article_type", "news") != "news"
            or fields.get("thumb_media_id") or metadata.get("thumb_media_id")):
        return None
    return BLANK_THUMB + "本次没有上传图片，也没有写入。" + RECOVERY


def diagnose_rejected_update(client, media_id, index, before, patch, error):
    """Explain 40007 from draft/update while draft/get on the same media_id still works."""
    if wechat_error_code(error) != 40007:
        return None
    try:
        latest = client.get_draft(media_id, index)
    except GatewayPublishError:
        return None
    unchanged = latest.get("article_sha256") == before.get("article_sha256")
    blank = not latest.get("article_fields", {}).get("thumb_media_id")
    message = "微信 draft/update 返回 40007（invalid media_id），但同一 media_id 的 draft/get 仍然正常。"
    if patch.get("thumb_media_id"):
        cause = "invalid_thumb_media_id"
        message += "补丁里的 thumb_media_id 不是本公众号有效的永久图片素材，换成有效素材后再试。"
    elif blank:
        cause = "blank_thumb_media_id"
        message += BLANK_THUMB + RECOVERY
    else:
        cause = "unknown"
        message += ("thumb_media_id 也不为空，原因未明。不要重试，也不要用 draft/add 新建替代稿；"
                    "可改在网页编辑器里修改（references/editor-enrichment.md）。")
    message += "回读确认草稿没有被改动。" if unchanged else "回读散列与更新前不同：草稿在本次读取后被改过，先重新读取再决定。"
    return {"code": 40007, "cause": cause, "draftGetOk": True, "draftUnchanged": unchanged,
            "thumbMediaIdEmpty": blank, "message": message}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
    Path(name).replace(path)


def validate_target(before, media_id, index, html):
    if before.get("media_id") != media_id or before.get("index") != index:
        raise GatewayPublishError("draft_get", "目标草稿 ID 或序号与回读不符。")
    try:
        protect_update(before, html)
    except ValueError as exc:
        raise GatewayPublishError("draft_protected", str(exc)) from None


def verify_update(before, after, patch):
    if after.get("media_id") != before.get("media_id") or after.get("index") != before.get("index"):
        raise GatewayPublishError("draft_verify", "回读的草稿或文章 index 与目标不一致。")
    expected = {**before["article_fields"], **patch}
    actual = after.get("article_fields", {})
    changed = [k for k, v in expected.items() if k != "content" and actual.get(k) != v]
    if changed:
        message = "回读字段不一致：" + ", ".join(changed)
        if "thumb_media_id" in changed and not actual.get("thumb_media_id"):
            message += ("。thumb_media_id 回读为空不等于封面丢失：草稿可能刚在公众号助手等处被改过，"
                        "封面只以编辑页 cdn_url 保存；用 enrich_via_wechat_web_api.py snapshot 在编辑页核对封面")
        raise GatewayPublishError("draft_verify", message)
    evidence = audit_remote_lovpen_fidelity(patch["content"], after.get("content", ""))
    def image_identity(image):
        url = str(image.get("data-src") or image.get("src") or "")
        parts = urlsplit(url)
        path = parts.path
        # WeChat readback uses lazy-load attributes and a resized CDN variant.
        if parts.hostname == "mmbiz.qpic.cn" and path.rsplit("/", 1)[-1] in {"0", "640"}:
            path = path.rsplit("/", 1)[0] + "/0"
        return urlunsplit(("https" if parts.scheme == "http" else parts.scheme,
                           parts.netloc, path, parts.query, parts.fragment))
    def images(html):
        return [image_identity(i) for i in BeautifulSoup(html, "html.parser").find_all("img")]
    if images(patch["content"]) != images(after.get("content", "")):
        raise GatewayPublishError("draft_verify", "回读图片 URL 或顺序不一致。")
    return {**evidence, "preservedFields": sorted(set(before["article_fields"]) - set(patch)),
            "imageUrlsVerified": True}


def body_hero_evidence(report):
    return {key: report[key] for key in ("bodyHeroVerified", "bodyHero", "publisherLogoPresent",
        "shareCoverLogoEnabled", "coverPolicySource", "coverArtifactSha256", "coverSquareSha256",
        "coverSourceSha256", "mediaTransferVerified", "mediaTransferSha256", "channelsRequired",
        "nativePlayersRequired", "nativePlayersPending", "editorialMode") if key in report}


def update_existing(client, media_id, index, before, content_html, images, metrics,
                    fingerprint, metadata, receipt_path, preflight_evidence=None):
    validate_target(before, media_id, index, content_html)
    if receipt_path.exists() or receipt_path.with_suffix(".before.json").exists():
        raise GatewayPublishError("draft_get", "发现上次操作的收据或快照，请先核对结果，另选新收据路径。")
    if not before.get("article_sha256") or not isinstance(before.get("article_fields"), dict):
        raise GatewayPublishError("draft_get", "网关尚未提供更新所需的快照字段，请先部署 /draft/update。")
    receipt = {"schemaVersion": 1, "action": "update_draft", "state": "draft_read",
               "transport": "uni-api-gateway", "mediaId": media_id, "index": index,
               "verificationPending": True, "checkedAt": utc_now(),
               "beforeArticleSha256": before["article_sha256"], "uploadedImages": [],
               **(preflight_evidence or {})}
    write_json(receipt_path, receipt)
    write_json(receipt_path.with_suffix(".before.json"), before)
    try:
        for image in images:
            url = client.upload_body_image(image)
            content_html = content_html.replace(image.placeholder, url)
            receipt["uploadedImages"].append({"sha256": hashlib.sha256(image.path.read_bytes()).hexdigest(),
                                              "url": url})
            write_json(receipt_path, receipt)
        verify_lovpen_fidelity(content_html, metrics, fingerprint)
        validate_wechat_content_size(content_html)
        patch = {**metadata, "content": content_html}
        write_json(receipt_path.with_suffix(".plan.json"), {
            "operation": "update_existing_draft", "mediaId": media_id, "index": index,
            "allowed_changes": sorted(patch),
            "preserve": sorted(set(before["article_fields"]) - set(patch)),
            "submittedHtmlSha256": hashlib.sha256(content_html.encode()).hexdigest(),
        })
        receipt.update(state="draft_editing", submittedHtmlSha256=hashlib.sha256(content_html.encode()).hexdigest())
        write_json(receipt_path, receipt)
        # No blind retries: an interrupted response may follow a successful write.
        try:
            result = client.update_draft(media_id, index, patch, before["article_sha256"])
        except GatewayPublishError as error:
            diagnosis = diagnose_rejected_update(client, media_id, index, before, patch, error)
            if diagnosis is None:
                raise
            if diagnosis["draftUnchanged"]:
                receipt.update(state="draft_read", verificationPending=False)
            receipt["diagnosis"] = diagnosis
            raise GatewayPublishError(error.stage, f"{diagnosis['message']}\n{error}", status=error.status) from None
        if result.get("media_id") != media_id:
            raise GatewayPublishError("draft_update", "更新返回的 media_id 与目标不一致。")
        after = client.get_draft(media_id, index)
        write_json(receipt_path.with_suffix(".after.json"), after)
        evidence = verify_update(before, after, patch)
        receipt.update(evidence, state="draft_saved", verificationPending=receipt.get("nativePlayersPending", False),
                       checkedAt=utc_now(), afterArticleSha256=after.get("article_sha256"),
                       warnings=[ORIGINAL_RESET])
        write_json(receipt_path, receipt)
        return receipt
    except GatewayPublishError as error:
        receipt.update(error={"stage": error.stage, "message": str(error), "status": error.status},
                       checkedAt=utc_now())
        write_json(receipt_path, receipt)
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    handoff.add_options(ap)
    ap.add_argument("markdown", type=Path)
    for key in ("media-id", "app-id", "wechat-secret-locator", "gateway-key-locator"):
        ap.add_argument("--" + key, required=True)
    ap.add_argument("--index", type=int, default=0)
    ap.add_argument("--gateway-base", default=DEFAULT_GATEWAY_BASE)
    ap.add_argument("--env-manager-script")
    for key in ("lovpen-wechat-html", "cover", "cover-composition-receipt", "brand-profile", "receipt"):
        ap.add_argument("--" + key, type=Path, required=True)
    ap.add_argument("--metadata-json", type=Path, help="Only explicit metadata changes; omitted fields are preserved.")
    ap.add_argument("--expected-title", help="Reject an unexpected target before uploading.")
    ap.add_argument("--expected-sha256", help="Apply only to the already reviewed read-only snapshot.")
    ap.add_argument("--apply", action="store_true", help="Write the prepared update; default is read and preflight only.")
    args = ap.parse_args(argv)
    if args.index < 0:
        raise GatewayPublishError("input", "index 不能小于 0。")
    metadata = json.loads(args.metadata_json.read_text()) if args.metadata_json else {}
    if not isinstance(metadata, dict) or set(metadata) - METADATA_FIELDS:
        raise GatewayPublishError("input", "metadata-json 包含不支持的字段。")
    secrets = resolve_managed_secrets(env_manager_script=resolve_env_manager_path(args.env_manager_script),
                                     wechat_secret_locator=args.wechat_secret_locator,
                                     gateway_key_locator=args.gateway_key_locator)
    client = WechatGatewayClient(args.gateway_base, args.app_id, secrets)
    before = client.get_draft(args.media_id, args.index)
    if args.expected_title is not None and before.get("title") != args.expected_title:
        raise GatewayPublishError("draft_get", "目标草稿标题与 --expected-title 不一致。")
    blocker = blank_thumb_blocker(before, metadata)
    if blocker:
        raise GatewayPublishError("draft_get", blocker)
    validate_target(before, args.media_id, args.index, "")
    if args.apply and (not args.expected_sha256 or args.expected_sha256 != before.get("article_sha256")):
        raise GatewayPublishError("draft_get", "需要只读预检返回的 --expected-sha256，原稿有变动时请重新核对。")
    proposed = {**before, **metadata}
    report = analyze_article(args.markdown, args.cover, title=proposed.get("title"),
                             author=proposed.get("author"), digest=proposed.get("digest"),
                             source_url=proposed.get("content_source_url"), transport="gateway",
                             lovpen_wechat_html=args.lovpen_wechat_html,
                             cover_composition_receipt=args.cover_composition_receipt,
                             require_lovpen=True, require_composed_cover=True, check_body_hero=True,
                             brand_profile=args.brand_profile, share_cover_logo=args.share_cover_logo,
                             media_package=args.media_package)
    if not report.get("ok"):
        raise GatewayPublishError("preflight", "；".join(report["errors"]))
    content, images, _, metrics, fingerprint = render_lovpen_wechat_html(args.lovpen_wechat_html, args.markdown)
    validate_target(before, args.media_id, args.index, content)
    if not args.apply:
        print(json.dumps({"state": "prepared", "mediaId": args.media_id, "index": args.index,
                          "preflight": True, "imageCount": len(images), "beforeArticleSha256": before.get("article_sha256"),
                          **body_hero_evidence(report)}, ensure_ascii=False))
        return 0
    result = update_existing(client, args.media_id, args.index, before, content, images,
                             metrics, fingerprint, metadata, args.receipt,
                             preflight_evidence=body_hero_evidence(report))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GatewayPublishError as error:
        print(json.dumps({"error": str(error), "stage": error.stage, "status": error.status}, ensure_ascii=False))
        raise SystemExit(1)
