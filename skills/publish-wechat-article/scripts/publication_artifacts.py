#!/usr/bin/env python3
"""Validate upstream article artifacts without performing remote writes."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any

from PIL import Image

from prepare_cover import COVER_COMPOSITION_SCHEMA, SIZES, image_evidence, render_crops


class ArtifactContractError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise ArtifactContractError(f"{label}不存在：{path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ArtifactContractError(f"{label}无法读取：{error}") from None
    if not isinstance(value, dict):
        raise ArtifactContractError(f"{label}必须是 JSON 对象。")
    return value


def _shared_profile() -> Path | None:
    configured = os.getenv("SKILL_PROFILE_PATH") or os.getenv("SKILLS_PROFILE_PATH")
    if configured:
        return Path(os.path.expandvars(configured)).expanduser()
    home = Path.home()
    config = os.getenv("SKILLS_CONFIG_DIR")
    xdg = os.getenv("XDG_CONFIG_HOME") or str(home / ".config")
    config_dir = Path(os.path.expandvars(config or xdg)).expanduser()
    candidates = (
        home / ".lovstudio" / "skills" / "profile.json",
        home / ".skill-publisher" / "skills" / "profile.json",
        (config_dir if config else config_dir / "agent-skills") / "profile.json",
    )
    return next((path for path in candidates if path.exists()), None)


def _logo_setting(profile: dict[str, Any], key: str) -> bool | None:
    value = profile
    for field in key.split("."):
        if not isinstance(value, dict):
            raise ArtifactContractError(f"封面策略结构无效，请检查 {key}。")
        if field not in value:
            return None
        value = value[field]
    if not isinstance(value, bool):
        raise ArtifactContractError(f"{key} 必须是布尔值 true 或 false。")
    return value


def _cover_policy(brand_profile: Path | None, share_cover_logo: bool | None) -> tuple[bool, str]:
    if share_cover_logo is not None:
        if not isinstance(share_cover_logo, bool):
            raise ArtifactContractError("share_cover_logo 必须是布尔值。")
        return share_cover_logo, "override"
    key = "cover_art_policy.share_cover_logo_enabled"
    shared_key = "skills.lov-article-creator.records." + key
    if brand_profile is not None:
        profile = _read_object(brand_profile.expanduser(), "品牌 Profile")
        for field in (key, shared_key):
            value = _logo_setting(profile, field)
            if value is not None:
                return value, "brand-profile"
    shared = _shared_profile()
    if shared is not None:
        value = _logo_setting(_read_object(shared, "共享 Profile"), shared_key)
        if value is not None:
            return value, "shared-profile"
    return True, "default"


def _validate_unbranded(receipt: dict[str, Any], cover: Path) -> dict[str, Any]:
    if receipt.get("backgroundLogoFreeConfirmed") is not True:
        raise ArtifactContractError("缺少人工核对无标原图的确认。")
    artifacts = receipt["artifacts"]
    if not isinstance(artifacts.get("square"), dict):
        raise ArtifactContractError("无标封面收据缺少独立方版 artifacts.square。")
    for record in (receipt, artifacts["wide"], artifacts["square"]):
        if any(key.lower().startswith("logo") for key in record) or record.get("publisherLogoPresent", False) is not False:
            raise ArtifactContractError("无标封面收据不得包含 Logo 合成信息。")
    background = receipt.get("background")
    square = artifacts["square"].get("jpg")
    if not isinstance(background, str) or not isinstance(square, str):
        raise ArtifactContractError("缺少无标原图或方版路径。")
    source_path = Path(background).expanduser().resolve()
    square_path = Path(square).expanduser().resolve()
    if not source_path.is_file() or not square_path.is_file():
        raise ArtifactContractError("无标原图或方版文件不存在。")
    if source_path.samefile(cover) or source_path.samefile(square_path) or cover.samefile(square_path):
        raise ArtifactContractError("无标原图、横版和方版必须是三个独立文件。")

    # Reproduce both exports so replacing an image and updating its digest cannot pass.
    source, exports = render_crops(source_path)
    if (
        receipt.get("backgroundSha256") != source["sha256"]
        or receipt.get("backgroundBytes") != source["bytes"]
        or receipt.get("backgroundSize") != source["size"]
    ):
        raise ArtifactContractError("无标原图 SHA-256、字节数或尺寸与收据不一致。")
    for role, path in (("wide", cover), ("square", square_path)):
        data = path.read_bytes()
        with Image.open(io.BytesIO(data)) as image:
            if image.format != "JPEG" or image.size != SIZES[role] or path.suffix.lower() not in (".jpg", ".jpeg"):
                raise ArtifactContractError(f"{role} 封面必须是 {SIZES[role]} 的 JPG。")
            evidence = image_evidence(data, image.size)
        if any(artifacts[role].get(key) != value for key, value in evidence.items()):
            raise ArtifactContractError(f"{role} 封面 SHA-256、字节数或尺寸与收据不一致。")
        if data != exports[role]:
            raise ArtifactContractError(f"{role} 封面与原图裁切结果不一致，请用相同环境重新导出并验收。")
    return {
        "coverArtifactSha256": artifacts["wide"]["sha256"],
        "coverSourceSha256": source["sha256"],
        "coverSquareSha256": artifacts["square"]["sha256"],
        "coverLogoSha256": None,
        "coverLogoVariant": None,
    }


def validate_cover_composition_receipt(
    receipt_path: Path,
    cover: Path,
    *,
    brand_profile: Path | None = None,
    share_cover_logo: bool | None = None,
) -> dict[str, Any]:
    receipt_path = receipt_path.expanduser().resolve()
    cover = cover.expanduser().resolve()
    receipt = _read_object(receipt_path, "品牌封面合成收据")
    if receipt.get("schema") != COVER_COMPOSITION_SCHEMA:
        raise ArtifactContractError(
            f"品牌封面合成收据 schema 必须为 {COVER_COMPOSITION_SCHEMA}。"
        )
    enabled, policy_source = _cover_policy(brand_profile, share_cover_logo)
    if receipt.get("publisherLogoPresent") is not enabled:
        raise ArtifactContractError(f"封面收据必须明确声明 publisherLogoPresent={str(enabled).lower()}，与当前策略一致。")

    upload_value = receipt.get("shareCoverUpload")
    if not isinstance(upload_value, str) or not upload_value.strip():
        raise ArtifactContractError("品牌封面合成收据缺少 shareCoverUpload。")
    upload_path = Path(upload_value).expanduser().resolve()
    if not upload_path.is_file():
        raise ArtifactContractError(f"品牌封面上传件不存在：{upload_path}")
    if upload_path != cover:
        raise ArtifactContractError(
            f"--cover 必须使用合成收据中的 shareCoverUpload：{upload_path}"
        )

    wide = receipt.get("artifacts", {}).get("wide") if isinstance(receipt.get("artifacts"), dict) else None
    wide_jpg = wide.get("jpg") if isinstance(wide, dict) else None
    if not isinstance(wide_jpg, str) or Path(wide_jpg).expanduser().resolve() != cover:
        raise ArtifactContractError("品牌封面合成收据中的 artifacts.wide.jpg 与上传件不一致。")

    evidence = {
        "coverCompositionVerified": True,
        "coverCompositionReceipt": str(receipt_path),
        "coverCompositionSchema": COVER_COMPOSITION_SCHEMA,
        "publisherLogoPresent": enabled,
        "shareCoverLogoEnabled": enabled,
        "coverPolicySource": policy_source,
    }
    if not enabled:
        try:
            return {**evidence, **_validate_unbranded(receipt, cover)}
        except ArtifactContractError:
            raise
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise ArtifactContractError(f"无标封面图像读取失败：{error}") from None

    logo_value = receipt.get("logo")
    logo_sha256 = receipt.get("logoSha256")
    if not isinstance(logo_value, str) or not isinstance(logo_sha256, str):
        raise ArtifactContractError("品牌封面合成收据缺少 Logo 路径或 SHA-256。")
    logo_path = Path(logo_value).expanduser().resolve()
    if not logo_path.is_file() or sha256_file(logo_path) != logo_sha256:
        raise ArtifactContractError("品牌封面 Logo 文件或 SHA-256 与合成收据不一致。")

    return {
        **evidence,
        "coverArtifactSha256": sha256_file(cover),
        "coverLogoSha256": logo_sha256,
        "coverLogoVariant": receipt.get("logoVariant"),
    }
