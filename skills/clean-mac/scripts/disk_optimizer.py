#!/usr/bin/env python3
"""Plan and execute guarded macOS disk-space recovery operations."""

from __future__ import annotations

import argparse
import functools
import hashlib
import heapq
import json
import os
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple


DECIMAL_GB = 1_000_000_000
DEFAULT_DATA_VOLUME = Path("/System/Volumes/Data")


def default_preferences_path() -> Path:
    explicit = os.environ.get("SKILL_PREFERENCES_PATH")
    if explicit:
        return Path(explicit).expanduser()
    config_dir = os.environ.get("SKILLS_CONFIG_DIR")
    if config_dir:
        return Path(config_dir).expanduser() / "preferences.json"
    return Path.home() / ".config" / "agent-skills" / "preferences.json"


DEFAULT_PROFILE = default_preferences_path()
PROFILE_KEY = "macos_disk_optimizer"
PURGE_CONFIRM = "PURGE_STAGED"
JOURNAL_NAME = ".lov-disk-optimizer-journal.jsonl"
CLEANUP_SUFFIX = ".cleanup"
MIGRATED_SUFFIX = ".migrated"
STAGED_SUFFIXES = (CLEANUP_SUFFIX, MIGRATED_SUFFIX)

REBUILDABLE_NAMES = {
    ".next",
    ".turbo",
    ".venv",
    "Caches",
    "DerivedData",
    "DeviceSupport",
    "build",
    "dist",
    "models",
    "node_modules",
    "target",
    "_npx",
}
PROTECTED_PARTS = {
    ".git",
    "Keychains",
    "Mail",
    "Messages",
    "Photos Library.photoslibrary",
    "sessions",
}
BUILTIN_PROTECTED_RELATIVE_PATHS = (
    Path("Library") / "Application Support" / "Screen Studio" / "Screen Studio Recordings",
)
SKIP_DISCOVERY = {".git", ".Trash", "Library", "Photos Library.photoslibrary"}

CANDIDATE_REASONS = {
    "protected": "命中保护路径或敏感数据类型",
    "in-use": "其它应用正从该路径加载插件、扩展或链接命令",
    "recently-accessed": "名称可重建，但近期仍被读取；需人工确认",
    "rebuildable": "可重新生成的依赖、缓存或构建产物",
    "review-for-archive": "体积较大；需结合活跃状态与用户价值判断迁移",
}

ACTIVE_ACCESS_DAYS = 30
ACCESS_SAMPLE_LIMIT = 400
UNPACKED_EXTENSION_LOCATION = 4

# Chromium 系浏览器把未打包扩展的绝对路径写进 profile，目录本身没有链接可循。
CHROMIUM_PROFILE_GLOBS = (
    "Library/Application Support/Google/Chrome*/*/Secure Preferences",
    "Library/Application Support/Chromium/*/Secure Preferences",
    "Library/Application Support/BraveSoftware/*/*/Secure Preferences",
    "Library/Application Support/Microsoft Edge*/*/Secure Preferences",
    "Library/Application Support/Vivaldi/*/Secure Preferences",
    "Library/Application Support/Arc/User Data/*/Secure Preferences",
    "Library/Application Support/Citro Labs/*/*/Secure Preferences",
)

# 以符号链接安装插件、扩展或全局命令的宿主位置。
LINK_HOST_GLOBS = (
    ".vscode/extensions/*",
    ".vscode-insiders/extensions/*",
    ".claude/skills/*",
    ".claude/plugins/*",
    ".agents/skills/*",
    ".local/bin/*",
    "bin/*",
    "Library/pnpm/global/*/node_modules/*",
    "Library/pnpm/global/*/node_modules/@*/*",
)
ABSOLUTE_LINK_HOST_GLOBS = (
    "opt/homebrew/lib/node_modules/*",
    "opt/homebrew/lib/node_modules/@*/*",
    "usr/local/lib/node_modules/*",
    "usr/local/lib/node_modules/@*/*",
)
OBSIDIAN_REGISTRY_RELATIVE = Path("Library/Application Support/obsidian/obsidian.json")
OBSIDIAN_PLUGIN_RELATIVE = Path(".obsidian") / "plugins"

# 云盘迁移与项目瘦身
STAGE_APPROVED_CONFIRM = "STAGE_APPROVED_PATHS"
RELEASE_CONFIRM = "RELEASE_ARCHIVED"
DEDUPE_CONFIRM = "LINK_DUPLICATES"
ARCHIVE_STUB_JSON = ".lov-clean-mac-archived.json"
ARCHIVE_STUB_NOTE = "已归档-如何取回.md"
COMPLETE_MARKER = ".lov-clean-mac-complete.json"
RCLONE_LINK_SUFFIX = ".rclonelink"
ICLOUD_DRIVE_RELATIVE = Path("Library") / "Mobile Documents" / "com~apple~CloudDocs"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
# 项目里的 models 可能是训练或购买所得的权重，上传前不按可重建处理。
UPLOAD_SKIP_NAMES = REBUILDABLE_NAMES - {"models"}
# 这些目录名默认视为原始素材或交付物，整棵子树在任何一档都保留。
KEEP_HINT_NAMES = {"deliverable", "deliverables", "final", "finals", "footage", "originals", "raw"}
# 只凭目录名就能判为迭代过程产物；其余候选必须在同一目录里有更新的版本。
SCRATCH_DIR_NAMES = {"chunks", "qc", "seg", "segs", "segments"}
SCRATCH_DIR_SUFFIXES = ("-chunks", "_chunks")
SCRATCH_DIR_PREFIXES = ("discarded",)
VERSIONED_NAME = re.compile(
    r"^(?:(?P<stem>.*?)[-_. ])?v(?P<version>\d+(?:\.\d+)*)(?P<variant>[a-z]?)(?P<tail>(?:[-_. ].*)?)$",
    re.IGNORECASE,
)
# 小于此值的版本化文件多是工程文本，不自动列为候选。
CANDIDATE_FILE_MIN_BYTES = 1_000_000
TIER_LAYERS = {
    "lean": (),
    "recommended": ("intermediate",),
    "max": ("intermediate", "working"),
}

# 流入巡检与内容项目生命周期
# 同时有 work 与交付目录才算内容项目；单有 work 的目录太常见，不足以判定。
CONTENT_WORK_NAME = "work"
CONTENT_OUTPUT_NAMES = {"deliverable", "deliverables", "final", "finals", "output", "outputs"}
DRIFT_WINDOW_DAYS = 30
LIFECYCLE_ORDER = {"slim-candidate": 0, "active": 1, "slim": 2, "archived": 3, "protected": 4}


class OptimizerError(RuntimeError):
    """User-facing operational error."""


def emit(payload: Dict[str, Any], output: Optional[Path] = None) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if output:
        output = output.expanduser()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def decimal_gb(value: int) -> float:
    return round(value / DECIMAL_GB, 2)


def resolved(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def lexical(path: Path) -> Path:
    """Normalize a path without resolving symlinks."""
    return Path(os.path.abspath(os.path.expanduser(str(path))))


def is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def builtin_protected_paths() -> Tuple[Path, ...]:
    """Return application-managed workspaces that cleanup must never mutate."""
    return tuple(lexical(Path.home() / relative) for relative in BUILTIN_PROTECTED_RELATIVE_PATHS)


def paths_overlap(left: Path, right: Path) -> bool:
    """Return whether either path contains the other."""
    return left == right or is_relative_to(left, right) or is_relative_to(right, left)


def protected(path: Path, extra: Sequence[Path]) -> bool:
    path_variants = {lexical(path), resolved(path)}
    if any(part in PROTECTED_PARTS for variant in path_variants for part in variant.parts):
        return True
    protected_roots = (*builtin_protected_paths(), *extra)
    root_variants = {
        variant
        for root in protected_roots
        for variant in (lexical(root), resolved(root))
    }
    return any(paths_overlap(path_variant, root_variant) for path_variant in path_variants for root_variant in root_variants)


def chromium_unpacked_paths() -> List[Path]:
    """Directories a Chromium-family browser currently loads as unpacked extensions."""
    found: List[Path] = []
    home = Path.home()
    for pattern in CHROMIUM_PROFILE_GLOBS:
        for profile in home.glob(pattern):
            try:
                data = json.loads(profile.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            settings = (data.get("extensions") or {}).get("settings")
            if not isinstance(settings, dict):
                continue
            for entry in settings.values():
                if not isinstance(entry, dict) or entry.get("location") != UNPACKED_EXTENSION_LOCATION:
                    continue
                raw = entry.get("path")
                if isinstance(raw, str) and os.path.isabs(raw):
                    found.append(lexical(Path(raw)))
    return found


def obsidian_vault_roots() -> List[Path]:
    """Vault roots to inspect: the registry plus the home directory.

    A vault only reaches obsidian.json once it has been opened from that copy of the
    app, so the home directory is checked unconditionally — it is the common vault
    location that the registry keeps missing.
    """
    roots: List[Path] = [Path.home()]
    registry = Path.home() / OBSIDIAN_REGISTRY_RELATIVE
    try:
        data = json.loads(registry.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return roots
    vaults = data.get("vaults")
    if not isinstance(vaults, dict):
        return roots
    for vault in vaults.values():
        if isinstance(vault, dict) and isinstance(vault.get("path"), str):
            roots.append(Path(vault["path"]))
    return roots


def obsidian_plugin_entries() -> List[Path]:
    """Plugin entries of every Obsidian vault this machine knows about."""
    entries: List[Path] = []
    for root in obsidian_vault_roots():
        try:
            entries.extend((root / OBSIDIAN_PLUGIN_RELATIVE).iterdir())
        except OSError:
            continue
    return entries


def link_host_entries() -> List[Path]:
    """Installed-plugin and linked-command slots that may point at a project directory."""
    home = Path.home()
    entries: List[Path] = []
    for pattern in LINK_HOST_GLOBS:
        entries.extend(home.glob(pattern))
    for pattern in ABSOLUTE_LINK_HOST_GLOBS:
        entries.extend(Path("/").glob(pattern))
    entries.extend(obsidian_plugin_entries())
    return entries


@functools.lru_cache(maxsize=1)
def referenced_paths() -> Tuple[Path, ...]:
    """Directories another application loads from right now, by symlink or recorded path.

    A build directory is only rebuildable in isolation: once a plugin host, browser or
    global link points at it, deleting it uninstalls that integration instead.
    """
    targets: List[Path] = list(chromium_unpacked_paths())
    for entry in link_host_entries():
        try:
            if not entry.is_symlink():
                continue
            targets.append(lexical(Path(os.path.realpath(str(entry)))))
        except OSError:
            continue
    unique: Dict[str, Path] = {str(item): item for item in targets}
    return tuple(unique.values())


def referenced(path: Path) -> bool:
    """Whether removing this path would break an installed plugin, extension or command."""
    path_variants = {lexical(path), resolved(path)}
    root_variants = {
        variant for root in referenced_paths() for variant in (lexical(root), resolved(root))
    }
    return any(
        paths_overlap(path_variant, root_variant)
        for path_variant in path_variants
        for root_variant in root_variants
    )


def last_access(path: Path, limit: int = ACCESS_SAMPLE_LIMIT) -> Optional[float]:
    """Newest access time across a bounded sample of files under path."""
    path = path.expanduser()
    try:
        if path.is_symlink():
            return None
        if path.is_file():
            return path.stat().st_atime
    except OSError:
        return None
    newest: Optional[float] = None
    scanned = 0
    for current, dirs, files in os.walk(str(path), followlinks=False):
        dirs[:] = [name for name in dirs if name not in SKIP_DISCOVERY]
        for name in files:
            try:
                stamp = os.lstat(os.path.join(current, name)).st_atime
            except OSError:
                continue
            if newest is None or stamp > newest:
                newest = stamp
            scanned += 1
            if scanned >= limit:
                return newest
    return newest


def recently_accessed(path: Path, days: int = ACTIVE_ACCESS_DAYS) -> bool:
    """Whether anything under path was read recently enough to still look in use.

    Modification time only records when a build ran; access time records whether
    anything has read it since.
    """
    if days <= 0:
        return False
    stamp = last_access(path)
    if stamp is None:
        return False
    return (datetime.now(timezone.utc).timestamp() - stamp) <= days * 86400


def guard_mutation_target(path: Path) -> Path:
    path = resolved(path)
    forbidden = {Path("/"), Path.home(), DEFAULT_DATA_VOLUME}
    if path in forbidden or len(path.parts) < 4:
        raise OptimizerError(f"拒绝过宽的修改目标：{path}")
    return path


def tree_stats(path: Path) -> Tuple[int, int]:
    """Return logical bytes and file-like entry count without following symlinks."""
    path = path.expanduser()
    if path.is_symlink():
        return 0, 1
    if path.is_file():
        return path.stat().st_size, 1
    total = 0
    count = 0
    for root, dirs, files in os.walk(str(path), followlinks=False):
        dirs[:] = [name for name in dirs if not (Path(root) / name).is_symlink()]
        for name in files:
            item = Path(root) / name
            try:
                total += item.lstat().st_size
                count += 1
            except (FileNotFoundError, PermissionError):
                continue
    return total, count


def du_bytes(path: Path) -> int:
    try:
        result = subprocess.run(
            ["du", "-sk", str(path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=300,
        )
        if result.stdout.strip():
            return int(result.stdout.strip().splitlines()[-1].split()[0]) * 1024
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return tree_stats(path)[0]


def classify(path: Path, extra_protected: Sequence[Path]) -> str:
    if protected(path, extra_protected):
        return "protected"
    if referenced(path):
        return "in-use"
    if path.name in REBUILDABLE_NAMES:
        if recently_accessed(path):
            return "recently-accessed"
        return "rebuildable"
    return "review-for-archive"


def mounted_volume(path: Path) -> Path:
    current = resolved(path)
    while current != current.parent and not os.path.ismount(str(current)):
        current = current.parent
    return current


def existing_ancestor(path: Path) -> Path:
    current = resolved(path)
    while current != current.parent and not current.exists():
        current = current.parent
    if not current.exists():
        raise OptimizerError(f"找不到可用的目标父目录：{path}")
    return current


def run_status(args: argparse.Namespace) -> int:
    volume = resolved(args.volume)
    usage = shutil.disk_usage(str(volume))
    payload = {
        "volume": str(volume),
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "total_gb": decimal_gb(usage.total),
        "used_gb": decimal_gb(usage.used),
        "free_gb": decimal_gb(usage.free),
    }
    emit(payload, args.output)
    return 0


def discover_artifacts(root: Path, minimum_bytes: int, extra_protected: Sequence[Path]) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    for current, dirs, _files in os.walk(str(root), followlinks=False):
        current_path = Path(current)
        kept: List[str] = []
        for name in dirs:
            child = current_path / name
            if child.is_symlink() or name in SKIP_DISCOVERY or protected(child, extra_protected):
                continue
            if name in REBUILDABLE_NAMES:
                if referenced(child):
                    continue
                size = du_bytes(child)
                if size >= minimum_bytes:
                    category = "recently-accessed" if recently_accessed(child) else "rebuildable"
                    found.append(candidate(child, size, category, CANDIDATE_REASONS[category]))
                continue
            kept.append(name)
        dirs[:] = kept
    return found


def candidate(path: Path, size: int, category: str, reason: str) -> Dict[str, Any]:
    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    except OSError:
        mtime = None
    stamp = last_access(path)
    return {
        "path": str(path),
        "size_bytes": size,
        "size_gb": decimal_gb(size),
        "category": category,
        "reason": reason,
        "modified_at": mtime,
        "accessed_at": datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp else None,
    }


def run_inventory(args: argparse.Namespace) -> int:
    roots = [resolved(item) for item in args.root]
    extra_protected = [item.expanduser() for item in args.protected]
    minimum_bytes = int(args.min_gb * DECIMAL_GB)
    items: List[Dict[str, Any]] = []
    seen = set()
    for root in roots:
        if not root.is_dir():
            raise OptimizerError(f"扫描根目录不存在：{root}")
        children = sorted(root.iterdir(), key=lambda item: item.name.lower())
        for child in children:
            if child.is_symlink() or (child.name.startswith(".") and not args.include_hidden):
                continue
            size = du_bytes(child)
            if size < minimum_bytes:
                continue
            category = classify(child, extra_protected)
            items.append(candidate(child, size, category, CANDIDATE_REASONS[category]))
            seen.add(str(resolved(child)))
        if not args.no_artifacts:
            for item in discover_artifacts(root, minimum_bytes, extra_protected):
                if str(resolved(Path(item["path"]))) not in seen:
                    items.append(item)
    data_volume = resolved(args.volume)
    usage = shutil.disk_usage(str(data_volume))
    items.sort(key=lambda item: item["size_bytes"], reverse=True)
    emit(
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "volume": str(data_volume),
            "free_bytes": usage.free,
            "free_gb": decimal_gb(usage.free),
            "roots": [str(item) for item in roots],
            "candidates": items,
            "notes": [
                "修改日期只作判断信号，不自动等同于闲置或可删除。",
                "protected 与 in-use 候选永不进入自动清理计划。",
                f"recently-accessed 表示近 {ACTIVE_ACCESS_DAYS} 天仍被读取，只进人工复核；"
                "一次全盘备份或迁移会刷新访问时间，该字段不能单独证明目录仍在使用。",
                "目录大小可能包含嵌套候选，计划值是保守估算而非可相加账单。",
            ],
        },
        args.output,
    )
    return 0


def load_json(path: Path) -> Dict[str, Any]:
    data = json.loads(path.expanduser().read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise OptimizerError(f"JSON 根节点必须是对象：{path}")
    return data


def run_plan(args: argparse.Namespace) -> int:
    inventory = load_json(args.inventory)
    free_bytes = int(inventory.get("free_bytes", 0))
    target_bytes = int(args.target_free_gb * DECIMAL_GB)
    buffer_bytes = int(args.buffer_gb * DECIMAL_GB)
    need = max(0, target_bytes + buffer_bytes - free_bytes)
    candidates = inventory.get("candidates", [])
    if not isinstance(candidates, list):
        raise OptimizerError("inventory.candidates 必须是数组")
    ordered = sorted(
        (item for item in candidates if item.get("category") not in {"protected", "in-use"}),
        key=lambda item: (0 if item.get("category") == "rebuildable" else 1, -int(item.get("size_bytes", 0))),
    )
    selected: List[Dict[str, Any]] = []
    estimated = 0
    selected_paths: List[Path] = []
    for item in ordered:
        path = resolved(Path(str(item.get("path", ""))))
        if any(is_relative_to(path, parent) or is_relative_to(parent, path) for parent in selected_paths):
            continue
        if estimated >= need:
            break
        action = "stage-cleanup" if item.get("category") == "rebuildable" else "review-for-archive"
        selected.append({**item, "recommended_action": action})
        selected_paths.append(path)
        estimated += int(item.get("size_bytes", 0))
    emit(
        {
            "target_free_gb": args.target_free_gb,
            "buffer_gb": args.buffer_gb,
            "current_free_gb": decimal_gb(free_bytes),
            "required_reclaim_gb": decimal_gb(need),
            "estimated_selected_gb": decimal_gb(estimated),
            "target_already_met": need == 0,
            "sufficient_candidates": estimated >= need,
            "actions": selected,
            "execution_rule": "先执行 rebuildable；archive 候选需结合上下文确认，计划本身不删除或迁移。",
        },
        args.output,
    )
    return 0 if estimated >= need else 3


def run_preflight(args: argparse.Namespace) -> int:
    root = resolved(args.archive_root)
    if not root.exists() or not root.is_dir():
        raise OptimizerError(f"归档根目录不存在：{root}")
    usage = shutil.disk_usage(str(root))
    mount = mounted_volume(root)
    writable = False
    try:
        with tempfile.NamedTemporaryFile(prefix=".lov-disk-check-", dir=str(root)):
            writable = True
    except OSError:
        writable = False
    payload = {
        "archive_root": str(root),
        "mount_point": str(mount),
        "writable": writable,
        "free_bytes": usage.free,
        "free_gb": decimal_gb(usage.free),
        "required_gb": args.required_gb,
        "enough_space": writable and usage.free >= int(args.required_gb * DECIMAL_GB),
    }
    emit(payload, args.output)
    return 0 if payload["enough_space"] else 3


def nfc(value: str) -> str:
    """HFS+ stores names in NFD while APFS keeps them as written, so compare in NFC."""
    return unicodedata.normalize("NFC", value)


def metadata_manifest(path: Path) -> Tuple[Dict[str, Tuple[str, int]], Dict[str, Path]]:
    """Map NFC-normalized relative paths to (kind, size) and to the path as listed on disk."""
    manifest: Dict[str, Tuple[str, int]] = {}
    on_disk: Dict[str, Path] = {}

    def record(item: Path, relative: str, entry: Tuple[str, int]) -> None:
        key = nfc(relative)
        if key in on_disk:
            raise OptimizerError(f"Unicode 规范化后路径冲突，无法可靠比对：{on_disk[key]} 与 {item}")
        manifest[key] = entry
        on_disk[key] = item

    if path.is_file():
        record(path, path.name, ("file", path.stat().st_size))
        return manifest, on_disk
    for root, dirs, files in os.walk(str(path), followlinks=False):
        root_path = Path(root)
        for name in dirs:
            item = root_path / name
            record(item, str(item.relative_to(path)), ("symlink" if item.is_symlink() else "dir", 0))
        for name in files:
            item = root_path / name
            # Broken links and links to files land here; record them as links, not files.
            if item.is_symlink():
                record(item, str(item.relative_to(path)), ("symlink", 0))
                continue
            try:
                size = item.lstat().st_size
            except OSError:
                continue
            record(item, str(item.relative_to(path)), ("file", size))
    return manifest, on_disk


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(8 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def appledouble_sidecars(source_manifest: Dict[str, Tuple[str, int]], destination_manifest: Dict[str, Tuple[str, int]]) -> List[str]:
    """Destination-only `._name` files that ExFAT/FAT write to hold `name`'s extended attributes.

    macOS attaches `com.apple.provenance` to files written from provenance-tracked apps, so a
    copy onto a volume without native xattrs gains one sidecar per file. Only a sidecar whose
    paired entry exists in the source is ignored; an unpaired `._` file still counts as extra.
    """
    sidecars = []
    for key in destination_manifest:
        parent, _, name = key.rpartition("/")
        if not name.startswith("._") or key in source_manifest:
            continue
        paired = f"{parent}/{name[2:]}" if parent else name[2:]
        if paired in source_manifest:
            sidecars.append(key)
    return sidecars


def verify_copy(source: Path, destination: Path, level: str) -> Dict[str, Any]:
    source_manifest, source_paths = metadata_manifest(source)
    destination_manifest, destination_paths = metadata_manifest(destination)
    sidecars = appledouble_sidecars(source_manifest, destination_manifest)
    for key in sidecars:
        del destination_manifest[key]
    if source_manifest != destination_manifest:
        missing = sorted(set(source_manifest) - set(destination_manifest))[:20]
        extra = sorted(set(destination_manifest) - set(source_manifest))[:20]
        changed = sorted(
            key for key in set(source_manifest) & set(destination_manifest)
            if source_manifest[key] != destination_manifest[key]
        )[:20]
        raise OptimizerError(f"复制校验差异：missing={missing}, extra={extra}, changed={changed}")
    checked = 0
    links = 0
    if level == "checksum":
        # Pair by normalized key: `destination / rel` spelled from the source may not be
        # the name the destination file system actually stores.
        for key, (kind, _size) in source_manifest.items():
            left, right = source_paths[key], destination_paths[key]
            if kind == "symlink":
                # The manifest already proved both sides are links. Compare where they point and
                # never open them: the target may sit on a volume that is not mounted.
                if os.readlink(str(left)) != os.readlink(str(right)):
                    raise OptimizerError(f"符号链接目标不一致：{left}")
                links += 1
            elif kind == "file":
                if hash_file(left) != hash_file(right):
                    raise OptimizerError(f"内容哈希不一致：{left}")
                checked += 1
    total_bytes, file_count = tree_stats(source)
    return {
        "level": level,
        "bytes": total_bytes,
        "files": file_count,
        "checksummed_files": checked,
        "checked_symlinks": links,
        "ignored_appledouble": len(sidecars),
    }


def unique_child(root: Path, label: str) -> Path:
    """Return a free child path, keeping the label's trailing suffix intact.

    The rollback validators match an exact trailing suffix (".cleanup", ".migrated"),
    so a disambiguating index must be inserted before it rather than appended.
    """
    candidate_path = root / label
    if not (candidate_path.exists() or candidate_path.is_symlink()):
        return candidate_path
    stem, dot, suffix = label.rpartition(".")
    index = 2
    while True:
        variant = f"{stem}-{index}{dot}{suffix}" if dot else f"{label}-{index}"
        candidate_path = root / variant
        if not (candidate_path.exists() or candidate_path.is_symlink()):
            return candidate_path
        index += 1


def append_journal(root: Path, event: Dict[str, Any]) -> None:
    journal = root / JOURNAL_NAME
    with journal.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def run_migrate(args: argparse.Namespace) -> int:
    source = guard_mutation_target(args.source)
    archive_root = resolved(args.archive_root)
    if not source.exists() or source.is_symlink():
        raise OptimizerError(f"源路径不存在或已经是链接：{source}")
    extra_protected = [item.expanduser() for item in getattr(args, "protected", [])]
    if protected(source, extra_protected):
        raise OptimizerError(f"迁移源命中保护边界：{source}")
    if referenced(source):
        raise OptimizerError(f"迁移源正被其它应用加载，移动后链接会失效：{source}")
    if not archive_root.is_dir():
        raise OptimizerError(f"归档根目录不存在：{archive_root}")
    destination = resolved(args.destination) if args.destination else archive_root / args.category / source.name
    if destination.exists() or destination.is_symlink():
        raise OptimizerError(f"目标已存在，先判断正式归档或不完整副本：{destination}")
    source_bytes, source_files = tree_stats(source)
    destination_ancestor = existing_ancestor(destination.parent)
    free = shutil.disk_usage(str(destination_ancestor)).free
    if free < source_bytes + int(args.reserve_gb * DECIMAL_GB):
        raise OptimizerError("归档卷剩余空间不足")
    same_device = source.stat().st_dev == destination_ancestor.stat().st_dev
    if same_device and not args.allow_same_volume:
        raise OptimizerError("源与归档目标位于同一卷，迁移不会释放该卷空间")
    plan = {
        "operation": "migrate",
        "source": str(source),
        "destination": str(destination),
        "source_bytes": source_bytes,
        "source_gb": decimal_gb(source_bytes),
        "source_files": source_files,
        "verify": args.verify,
        "create_symlink": not args.no_link,
        "execute": args.execute,
    }
    if not args.execute:
        emit(plan, args.output)
        return 0
    if args.confirm_source != str(source):
        raise OptimizerError("执行迁移时 --confirm-source 必须等于规范化源路径")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        destination.mkdir(parents=True)
        command = ["rsync", "-a", "--partial", f"{source}/", f"{destination}/"]
        if args.preserve_xattrs:
            command.insert(2, "-E")
        result = subprocess.run(command, check=False)
        if result.returncode:
            raise OptimizerError(f"复制失败，rsync exit={result.returncode}；源目录保持原状")
    else:
        shutil.copy2(str(source), str(destination))
    verification = verify_copy(source, destination, args.verify)
    rollback_root = resolved(args.rollback_root)
    rollback_root.mkdir(parents=True, exist_ok=True)
    rollback = unique_child(rollback_root, f"{source.name}{MIGRATED_SUFFIX}")
    shutil.move(str(source), str(rollback))
    if not args.no_link:
        source.symlink_to(destination, target_is_directory=destination.is_dir())
        if not source.exists():
            raise OptimizerError(f"链接验证失败；回滚副本仍在 {rollback}")
    event = {
        **plan,
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "rollback": str(rollback),
        "verification": verification,
        "status": "migrated",
    }
    append_journal(archive_root, event)
    emit(event, args.output)
    return 0


def allowed_rebuildable(path: Path) -> bool:
    if path.name in REBUILDABLE_NAMES:
        return True
    suffixes = {
        ("CoreSimulator", "Devices"),
        ("Xcode", "iOS DeviceSupport"),
    }
    return any(tuple(path.parts[-len(suffix):]) == suffix for suffix in suffixes)


def run_stage_cleanup(args: argparse.Namespace) -> int:
    paths = [guard_mutation_target(item) for item in args.path]
    extra_protected = [item.expanduser() for item in args.protected]
    actions: List[Dict[str, Any]] = []
    for path in paths:
        if not path.exists() or path.is_symlink():
            raise OptimizerError(f"清理候选不存在或是链接：{path}")
        if protected(path, extra_protected):
            raise OptimizerError(f"候选命中保护边界：{path}")
        if referenced(path):
            raise OptimizerError(f"候选正被其它应用加载，清理会直接破坏该安装：{path}")
        if not allowed_rebuildable(path):
            raise OptimizerError(f"候选名称不在可重建白名单：{path}")
        size, files = tree_stats(path)
        actions.append({"path": str(path), "bytes": size, "gb": decimal_gb(size), "files": files})
    payload: Dict[str, Any] = {
        "operation": "stage-cleanup",
        "execute": args.execute,
        "estimated_gb": decimal_gb(sum(item["bytes"] for item in actions)),
        "items": actions,
        "note": "该操作只把明确的可重建目录移入回滚区，不清空废纸篓。",
    }
    if not args.execute:
        emit(payload, args.output)
        return 0
    if args.confirm != "STAGE_REBUILDABLES":
        raise OptimizerError("执行清理时必须传入 --confirm STAGE_REBUILDABLES")
    moved, error, rollback_errors = move_to_rollback(paths, resolved(args.rollback_root), args.recreate)
    return finish_staging(payload, actions, paths, moved, error, rollback_errors, args.output)


def move_to_rollback(
    paths: Sequence[Path], rollback_root: Path, recreate: bool
) -> Tuple[List[Tuple[Path, Path]], Optional[str], List[Dict[str, str]]]:
    """Move every path into the rollback root; if one move fails, undo the ones already made."""
    rollback_root.mkdir(parents=True, exist_ok=True)
    moved: List[Tuple[Path, Path]] = []
    try:
        for path in paths:
            rollback = unique_child(rollback_root, f"{path.parent.name}-{path.name}{CLEANUP_SUFFIX}")
            shutil.move(str(path), str(rollback))
            moved.append((path, rollback))
            if recreate:
                path.mkdir(parents=True, exist_ok=True)
    except (OSError, shutil.Error) as exc:
        return moved, str(exc), undo_moves(moved, recreate)
    return moved, None, []


def undo_moves(moved: Sequence[Tuple[Path, Path]], recreate: bool) -> List[Dict[str, str]]:
    rollback_errors: List[Dict[str, str]] = []
    for path, rollback in reversed(moved):
        try:
            if recreate and path.exists() and path.is_dir() and not path.is_symlink():
                if any(path.iterdir()):
                    raise OSError("重建路径在回滚前已有新内容")
                path.rmdir()
            shutil.move(str(rollback), str(path))
        except (OSError, shutil.Error) as rollback_exc:
            rollback_errors.append({"path": str(path), "rollback": str(rollback), "error": str(rollback_exc)})
    return rollback_errors


def finish_staging(
    payload: Dict[str, Any],
    actions: Sequence[Dict[str, Any]],
    paths: Sequence[Path],
    moved: Sequence[Tuple[Path, Path]],
    error: Optional[str],
    rollback_errors: List[Dict[str, str]],
    output: Optional[Path],
    success_status: str = "staged",
) -> int:
    if error is not None:
        moved_paths = {path for path, _rollback in moved}
        payload["status"] = "rolled-back" if not rollback_errors else "partial-failure"
        payload["items"] = [
            {**item, "status": "rolled-back" if path in moved_paths else "not-started"}
            for item, path in zip(actions, paths)
        ]
        payload["error"] = error
        payload["rollback_errors"] = rollback_errors
        emit(payload, output)
        return 2
    payload["items"] = [
        {**item, "rollback": str(rollback), "status": "staged"} for item, (_path, rollback) in zip(actions, moved)
    ]
    payload["status"] = success_status
    emit(payload, output)
    return 0


def staged_path(path: Path, rollback_root: Path) -> Path:
    """Accept only an explicit top-level rollback entry under the rollback root."""
    root = lexical(rollback_root)
    candidate = lexical(path if path.is_absolute() else root / path)
    canonical_root = root.resolve(strict=False)
    canonical_candidate = candidate.resolve(strict=False)
    if canonical_candidate.parent != canonical_root:
        raise OptimizerError(f"回滚清理目标必须是回滚根目录的直接子项：{candidate}")
    if not candidate.name.endswith(STAGED_SUFFIXES):
        raise OptimizerError(f"回滚清理目标必须以 .cleanup 或 .migrated 结尾：{candidate}")
    if candidate.is_symlink():
        raise OptimizerError(f"回滚清理目标不能是符号链接：{candidate}")
    return candidate


def rollback_key(path: Path) -> str:
    return nfc(str(resolved(path.parent) / path.name))


def load_migrations(archive_roots: Sequence[Path]) -> Dict[str, Dict[str, Any]]:
    """Latest migrated journal event per rollback entry, keyed by rollback_key."""
    events: Dict[str, Dict[str, Any]] = {}
    for root in archive_roots:
        try:
            lines = (resolved(root) / JOURNAL_NAME).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if (
                isinstance(event, dict)
                and event.get("status") == "migrated"
                and all(isinstance(event.get(key), str) for key in ("rollback", "source", "destination"))
            ):
                events[rollback_key(Path(event["rollback"]))] = event
    return events


def migration_rollback_check(path: Path, migrations: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Prove from the journal that a .migrated entry is no longer the only copy.

    The rollback entry is the original data; it is redundant only while the original
    path is still a link that reaches the archived copy recorded for it.
    """
    event = migrations.get(rollback_key(path))
    if event is None:
        raise OptimizerError(
            f"迁移日志中没有该回滚项的 migrated 记录（--archive-root 需指向迁移时的归档根目录）：{path}"
        )
    source = Path(event["source"])
    destination = Path(event["destination"])
    if not source.is_symlink():
        raise OptimizerError(f"原路径已不是指向归档的符号链接：{source}")
    if destination.is_symlink() or not destination.exists():
        raise OptimizerError(f"归档目标不存在或归档卷未挂载：{destination}")
    if nfc(os.path.realpath(str(source))) != nfc(os.path.realpath(str(destination))):
        raise OptimizerError(f"原路径链接未指向日志记录的归档目标：{source} -> {os.readlink(str(source))}")
    if destination.is_dir() != path.is_dir():
        raise OptimizerError(f"归档目标与回滚项类型不一致：{destination}")
    return {"source": str(source), "destination": str(destination), "migrated_at": event.get("executed_at")}


def staged_entry(path: Path) -> Dict[str, Any]:
    exists = path.exists() and not path.is_symlink()
    size, files = tree_stats(path) if exists else (0, 0)
    return {
        "path": str(path),
        "bytes": size,
        "gb": decimal_gb(size),
        "files": files,
        "status": "pending" if exists else "already-absent",
    }


def run_list_staged(args: argparse.Namespace) -> int:
    rollback_root = resolved(args.rollback_root)
    if not rollback_root.is_dir():
        raise OptimizerError(f"回滚根目录不存在：{rollback_root}")
    archive_roots = getattr(args, "archive_root", [])
    migrations = load_migrations(archive_roots)
    items: List[Dict[str, Any]] = []
    for child in sorted(rollback_root.iterdir(), key=lambda item: item.name.lower()):
        if child.is_symlink() or not child.name.endswith(STAGED_SUFFIXES):
            continue
        item = staged_entry(child)
        if child.name.endswith(MIGRATED_SUFFIX) and item["status"] == "pending":
            try:
                item["migration"] = migration_rollback_check(child, migrations)
            except OptimizerError as exc:
                item["status"] = "blocked"
                item["reason"] = str(exc)
        items.append(item)
    purgeable_bytes = sum(int(item["bytes"]) for item in items if item["status"] == "pending")
    emit(
        {
            "operation": "list-staged",
            "rollback_root": str(rollback_root),
            "archive_roots": [str(resolved(root)) for root in archive_roots],
            "items": items,
            "total_bytes": purgeable_bytes,
            "total_gb": decimal_gb(purgeable_bytes),
        },
        args.output,
    )
    return 0


def run_purge_staged(args: argparse.Namespace) -> int:
    rollback_root = resolved(args.rollback_root)
    if not rollback_root.is_dir():
        raise OptimizerError(f"回滚根目录不存在：{rollback_root}")
    paths: List[Path] = []
    seen = set()
    for raw_path in args.path:
        candidate_path = staged_path(raw_path, rollback_root)
        if str(candidate_path) in seen:
            raise OptimizerError(f"回滚清理目标重复：{candidate_path}")
        seen.add(str(candidate_path))
        paths.append(candidate_path)

    archive_roots = getattr(args, "archive_root", [])
    migrations = load_migrations(archive_roots)
    items: List[Dict[str, Any]] = []
    for path in paths:
        item = staged_entry(path)
        if path.name.endswith(MIGRATED_SUFFIX) and item["status"] == "pending":
            item["migration"] = migration_rollback_check(path, migrations)
        items.append(item)
    payload: Dict[str, Any] = {
        "operation": "purge-staged",
        "execute": args.execute,
        "method": "direct-filesystem",
        "finder": False,
        "retry": False,
        "rollback_root": str(rollback_root),
        "archive_roots": [str(resolved(root)) for root in archive_roots],
        "items": items,
        "estimated_gb": decimal_gb(sum(int(item["bytes"]) for item in items)),
        "note": "只处理显式 .cleanup 路径与经迁移日志验证的 .migrated 路径；不会清空其他废纸篓项目。",
    }
    if not args.execute:
        emit(payload, args.output)
        return 0
    if args.confirm != PURGE_CONFIRM:
        raise OptimizerError(f"执行回滚区清理时必须传入 --confirm {PURGE_CONFIRM}")

    errors: List[Dict[str, str]] = []
    for item, path in zip(items, paths):
        if not path.exists():
            item["status"] = "already-absent"
            continue
        try:
            # Earlier deletions can take long enough for the archive volume to be ejected.
            if path.name.endswith(MIGRATED_SUFFIX):
                migration_rollback_check(path, migrations)
            if path.is_dir():
                shutil.rmtree(str(path))
            else:
                path.unlink()
            if path.exists() or path.is_symlink():
                raise OSError("删除后路径仍存在")
            item["status"] = "purged"
        except (OSError, OptimizerError) as exc:
            item["status"] = "error"
            errors.append({"path": str(path), "error": str(exc)})
            break

    payload["status"] = "purged" if not errors else "partial-failure"
    payload["errors"] = errors
    emit(payload, args.output)
    return 0 if not errors else 2


def run_verify(args: argparse.Namespace) -> int:
    volume = resolved(args.volume)
    usage = shutil.disk_usage(str(volume))
    required = int((args.target_free_gb + args.buffer_gb) * DECIMAL_GB)
    link_results = []
    for path in args.link:
        item = path.expanduser()
        link_results.append({
            "path": str(item),
            "is_symlink": item.is_symlink(),
            "resolves": item.exists(),
            "target": os.readlink(str(item)) if item.is_symlink() else None,
        })
    passed = usage.free >= required and all(item["is_symlink"] and item["resolves"] for item in link_results)
    emit(
        {
            "passed": passed,
            "volume": str(volume),
            "free_bytes": usage.free,
            "free_gb": decimal_gb(usage.free),
            "target_free_gb": args.target_free_gb,
            "buffer_gb": args.buffer_gb,
            "required_gb": args.target_free_gb + args.buffer_gb,
            "links": link_results,
        },
        args.output,
    )
    return 0 if passed else 3


def parse_icloud_quota(text: str) -> Optional[int]:
    match = re.search(r"(\d+)\s+bytes of quota remaining", text)
    return int(match.group(1)) if match else None


def parse_remote_endpoint(text: str) -> Optional[Dict[str, Any]]:
    """Scheme, port and loopback flag of the `url` in `rclone config redacted` output.

    Only the shape of the endpoint leaves this function: user info, paths and non-loopback
    host names are dropped.
    """
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() != "url":
            continue
        parts = urllib.parse.urlsplit(value.strip())
        try:
            port = parts.port
        except ValueError:
            port = None
        port = port or {"http": 80, "https": 443}.get(parts.scheme)
        loopback = parts.hostname in LOOPBACK_HOSTS
        endpoint: Dict[str, Any] = {"scheme": parts.scheme, "port": port, "loopback": loopback}
        if loopback:
            endpoint["host"] = parts.hostname
        return endpoint
    return None


def port_listening(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def capture(command: Sequence[str], timeout: int) -> Optional[str]:
    try:
        result = subprocess.run(list(command), check=False, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def run_resolve_cloud(args: argparse.Namespace) -> int:
    required = max(int(args.required_gb * DECIMAL_GB), 1)
    drive = Path.home() / ICLOUD_DRIVE_RELATIVE
    free = parse_icloud_quota(capture(["brctl", "quota"], 30) or "") if shutil.which("brctl") else None
    icloud = {
        "drive_present": drive.is_dir(),
        "free_bytes": free,
        "free_gb": decimal_gb(free) if free is not None else None,
        "usable": drive.is_dir() and free is not None and free >= required,
        "field_tested": False,
    }
    remotes: List[Dict[str, Any]] = []
    rclone_installed = shutil.which("rclone") is not None
    if rclone_installed:
        for line in (capture(["rclone", "listremotes", "--long"], 30) or "").splitlines():
            name, _, kind = line.partition(":")
            name = name.strip()
            if not name:
                continue
            entry: Dict[str, Any] = {"remote": f"{name}:", "type": kind.strip()}
            endpoint = parse_remote_endpoint(capture(["rclone", "config", "redacted", name], 30) or "")
            if endpoint is not None:
                if endpoint["loopback"] and endpoint["port"]:
                    endpoint["listening"] = port_listening(endpoint["host"], endpoint["port"])
                entry["endpoint"] = endpoint
            remotes.append(entry)
    usable = (["icloud-drive"] if icloud["usable"] else []) + [entry["remote"] for entry in remotes]
    emit(
        {
            "operation": "resolve-cloud",
            "required_gb": args.required_gb,
            "icloud": icloud,
            "rclone_installed": rclone_installed,
            "rclone_remotes": remotes,
            "usable": usable,
            "notes": [
                "本命令不读取、不输出任何凭据；不要用 rclone config show/dump 代替它。",
                "endpoint.loopback=true 表示该远端经本机网关访问：按需启动、只监听回环、去掉代理变量、用完即停。",
                "rclone 远端的剩余空间在网关可用时用 `rclone about REMOTE:` 读取；读不到不阻塞，但要在报告里说明。",
                "iCloud 通道（同卷移动后释放本地副本）尚未实测，优先使用 rclone 远端。",
            ],
        },
        args.output,
    )
    return 0 if usable else 3


def under_any(path: Path, roots: Iterable[Path]) -> bool:
    return any(is_relative_to(path, root) for root in roots)


def inode(info: os.stat_result) -> Tuple[int, int]:
    return info.st_dev, info.st_ino


def entry_size(path: Path, info: os.stat_result) -> int:
    """Bytes the remote holds for an entry; rclone --links stores a link as its target text."""
    if stat.S_ISLNK(info.st_mode):
        return len(os.fsencode(os.readlink(str(path))))
    return info.st_size


def scratch_dir(name: str) -> bool:
    lowered = name.lower()
    return lowered in SCRATCH_DIR_NAMES or lowered.endswith(SCRATCH_DIR_SUFFIXES) or lowered.startswith(SCRATCH_DIR_PREFIXES)


def version_key(name: str, is_dir: bool) -> Optional[Tuple[Tuple[str, str, str, bool], Tuple[Tuple[int, ...], str]]]:
    """Split `mix-v0.3` or `podcast-v0.2b-video.mp4` into a series key and a sortable version."""
    base, extension = (name, "") if is_dir else os.path.splitext(name)
    match = VERSIONED_NAME.match(base)
    if match is None:
        return None
    series = ((match.group("stem") or "").lower(), match.group("tail").lower(), extension.lower(), is_dir)
    version = tuple(int(part) for part in match.group("version").split("."))
    return series, (version, match.group("variant").lower())


def project_root(raw: Path, extra_protected: Sequence[Path]) -> Path:
    root = resolved(raw)
    if not root.is_dir():
        raise OptimizerError(f"项目目录不存在：{root}")
    if protected(root, extra_protected):
        raise OptimizerError(f"项目命中保护边界：{root}")
    if referenced(root):
        raise OptimizerError(f"项目正被其它应用加载，瘦身或迁移会破坏该安装：{root}")
    return root


def inside_root(raw: Path, root: Path, label: str) -> Path:
    path = resolved(raw)
    if path == root or not is_relative_to(path, root):
        raise OptimizerError(f"{label}必须位于项目目录之内：{path}")
    if not (path.exists() or path.is_symlink()):
        raise OptimizerError(f"{label}不存在：{path}")
    return path


def scan_project(
    root: Path, keep_roots: Sequence[Path]
) -> Tuple[Dict[Path, os.stat_result], List[Path], List[Tuple[Path, List[str], List[str]]], List[Path]]:
    """Walk a project once without following links.

    Returns its files and links, the rebuildable directories left out of the walk, every directory
    level with its regular children, and the directories kept by name.
    """
    entries: Dict[Path, os.stat_result] = {}
    rebuildable: List[Path] = []
    levels: List[Tuple[Path, List[str], List[str]]] = []
    keep = list(keep_roots)
    hinted: List[Path] = []
    for current, dirs, names in os.walk(str(root), followlinks=False):
        here = Path(current)
        kept: List[str] = []
        for name in dirs:
            child = here / name
            try:
                info = child.lstat()
            except OSError:
                continue
            if stat.S_ISLNK(info.st_mode):
                entries[child] = info
                continue
            if name.lower() in KEEP_HINT_NAMES and not under_any(child, keep):
                keep.append(child)
                hinted.append(child)
            if name in UPLOAD_SKIP_NAMES and not under_any(child, keep):
                rebuildable.append(child)
                continue
            kept.append(name)
        dirs[:] = kept
        files: List[str] = []
        for name in names:
            item = here / name
            try:
                info = item.lstat()
            except OSError:
                continue
            if stat.S_ISLNK(info.st_mode):
                entries[item] = info
            elif stat.S_ISREG(info.st_mode):
                entries[item] = info
                files.append(name)
        levels.append((here, list(kept), files))
    return entries, rebuildable, levels, hinted


def iteration_marks(
    levels: Sequence[Tuple[Path, List[str], List[str]]],
    entries: Dict[Path, os.stat_result],
    no_mark: Sequence[Path],
) -> Dict[Path, Tuple[str, str]]:
    """Name-based candidates: scratch directories, and members of a version series in one directory."""
    marks: Dict[Path, Tuple[str, str]] = {}
    for here, dirs, files in levels:
        if PROTECTED_PARTS.intersection(here.parts) or under_any(here, no_mark):
            continue
        series: Dict[Tuple[str, str, str, bool], List[Tuple[Tuple[Tuple[int, ...], str], str]]] = {}
        for name, is_dir in [(name, True) for name in dirs] + [(name, False) for name in files]:
            path = here / name
            if name in PROTECTED_PARTS or under_any(path, no_mark):
                continue
            if is_dir and scratch_dir(name):
                marks[path] = ("intermediate", "迭代过程目录：分块、切段、质检帧或废弃版本")
            parsed = version_key(name, is_dir)
            if parsed is not None:
                series.setdefault(parsed[0], []).append((parsed[1], name))
        for (_stem, _tail, _extension, is_dir), members in series.items():
            if len(members) < 2:
                continue
            newest = max(version for version, _name in members)
            newest_name = min(name for version, name in members if version == newest)
            for version, name in members:
                path = here / name
                if path in marks or (not is_dir and entries[path].st_size < CANDIDATE_FILE_MIN_BYTES):
                    continue
                if version == newest:
                    marks[path] = ("working", "同系列最新版本：重做当前版本时需要")
                else:
                    marks[path] = ("intermediate", f"已被同目录的 {newest_name} 取代")
    return marks


def duplicate_groups(entries: Dict[Path, os.stat_result], minimum_bytes: int) -> List[List[Path]]:
    """Regular files with identical content spread over more than one inode; size first, then SHA-256."""
    by_size: Dict[int, List[Path]] = {}
    for path, info in entries.items():
        if (
            stat.S_ISREG(info.st_mode)
            and info.st_size >= max(minimum_bytes, 1)
            and not PROTECTED_PARTS.intersection(path.parts)
        ):
            by_size.setdefault(info.st_size, []).append(path)
    groups: List[List[Path]] = []
    for size in sorted(by_size, reverse=True):
        paths = sorted(by_size[size], key=str)
        if len({inode(entries[path]) for path in paths}) < 2:
            continue
        digests: Dict[Tuple[int, int], str] = {}
        by_digest: Dict[str, List[Path]] = {}
        for path in paths:
            key = inode(entries[path])
            if key not in digests:
                try:
                    digests[key] = hash_file(path)
                except OSError:
                    continue
            by_digest.setdefault(digests[key], []).append(path)
        groups.extend(
            members for members in by_digest.values() if len({inode(entries[path]) for path in members}) > 1
        )
    return groups


def topmost(paths: Iterable[Path]) -> List[Path]:
    chosen: List[Path] = []
    for path in sorted(paths, key=lambda item: (len(item.parts), str(item))):
        if not under_any(path, chosen):
            chosen.append(path)
    return sorted(chosen, key=str)


def read_pace(args: argparse.Namespace) -> Optional[Tuple[float, float, float]]:
    values = (args.upload_mb_s, args.download_mb_s, args.file_seconds)
    if all(value is None for value in values):
        return None
    if any(value is None for value in values) or min(values[0], values[1]) <= 0 or values[2] < 0:
        raise OptimizerError("实测速率需同时提供正数的 --upload-mb-s、--download-mb-s 与非负的 --file-seconds")
    return values[0] * 1_000_000, values[1] * 1_000_000, values[2]


def duration_text(seconds: float) -> str:
    minutes = int(round(seconds / 60))
    return f"{minutes // 60}h{minutes % 60:02d}m"


def transfer_estimate(total_bytes: int, files: int, pace: Tuple[float, float, float]) -> Dict[str, Any]:
    """Upload plus a full download read-back; keeping the tree also pays a per-file cost."""
    upload, download, per_file = pace
    packed = total_bytes / upload + total_bytes / download
    tree = packed + files * per_file
    return {
        "tree_seconds": round(tree),
        "tree": duration_text(tree),
        "packed_seconds": round(packed),
        "packed": duration_text(packed),
    }


def file_heavy_dirs(paths: Iterable[Path], root: Path, depth: int = 3, limit: int = 5) -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for path in paths:
        key = "/".join(path.parent.relative_to(root).parts[:depth]) or "."
        counts[key] = counts.get(key, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return [{"dir": key, "files": count} for key, count in ranked]


def rclone_glob_escape(text: str) -> str:
    return re.sub(r"([\\*?\[\]{}])", r"\\\1", text)


class ProjectLayers(NamedTuple):
    entries: Dict[Path, os.stat_result]
    rebuildable: List[Path]
    hinted: List[Path]
    marks: Dict[Path, Tuple[str, str]]
    dropped: List[Dict[str, str]]
    sizes: Dict[Path, int]
    tallies: Dict[Path, List[int]]
    layer_of: Dict[Path, str]


def project_layers(
    root: Path,
    keep_roots: Sequence[Path],
    explicit: Dict[Path, Tuple[str, str]],
    extra_protected: Sequence[Path],
) -> ProjectLayers:
    """Assign every file of a project to the keep, working or intermediate layer."""
    entries, rebuildable, levels, hinted = scan_project(root, keep_roots)
    keep_all = [*keep_roots, *hinted]
    protected_inside = [resolved(item) for item in extra_protected if is_relative_to(resolved(item), root)]
    marks = iteration_marks(levels, entries, [*keep_all, *protected_inside])
    marks.update(explicit)
    dropped: List[Dict[str, str]] = []
    for path in sorted(marks, key=str):
        if any(is_relative_to(keep, path) for keep in keep_all) or protected(path, extra_protected):
            dropped.append({"path": str(path), "reason": "包含保留或保护路径，不能整体删除；需逐项标记"})
            del marks[path]

    sizes = {path: entry_size(path, info) for path, info in entries.items()}
    tallies = {path: [0, 0] for path in marks}
    layer_of: Dict[Path, str] = {}
    for path in entries:
        layer = "keep"
        node = path
        while node != root and node != node.parent:
            hit = marks.get(node)
            if hit is not None:
                tallies[node][0] += sizes[path]
                tallies[node][1] += 1
                if hit[0] == "intermediate":
                    layer = "intermediate"
                elif layer == "keep":
                    layer = "working"
            node = node.parent
        layer_of[path] = layer
    return ProjectLayers(entries, rebuildable, hinted, marks, dropped, sizes, tallies, layer_of)


def run_tier_plan(args: argparse.Namespace) -> int:
    extra_protected = [item.expanduser() for item in args.protected]
    root = project_root(args.root, extra_protected)
    pace = read_pace(args)
    keep_roots = [inside_root(item, root, "保留路径") for item in args.keep]
    explicit: Dict[Path, Tuple[str, str]] = {}
    for layer, raw_paths in (("intermediate", args.intermediate), ("working", args.working)):
        for raw in raw_paths:
            path = inside_root(raw, root, "标记路径")
            if under_any(path, keep_roots):
                raise OptimizerError(f"标记路径位于保留路径之内：{path}")
            explicit[path] = (layer, "用户指定")
    layers = project_layers(root, keep_roots, explicit, extra_protected)
    entries, rebuildable, hinted, marks = layers.entries, layers.rebuildable, layers.hinted, layers.marks
    sizes, tallies, layer_of = layers.sizes, layers.tallies, layers.layer_of
    groups = duplicate_groups(entries, int(args.min_dup_mb * 1_000_000))

    def summarize(layers: Tuple[str, ...]) -> Dict[str, Any]:
        deleted = [path for path in entries if layer_of[path] in layers]
        remaining = [path for path in entries if layer_of[path] not in layers]
        delete_bytes = sum(sizes[path] for path in deleted)
        upload_bytes = sum(sizes[path] for path in remaining)
        dedupe_bytes = 0
        for group in groups:
            alive = {inode(entries[path]) for path in group if layer_of[path] not in layers}
            if len(alive) > 1:
                dedupe_bytes += (len(alive) - 1) * entries[group[0]].st_size
        unique: Dict[Tuple[int, int], int] = {}
        for path in remaining:
            unique.setdefault(inode(entries[path]), sizes[path])
        summary: Dict[str, Any] = {
            "delete_layers": list(layers),
            "stage_paths": [
                str(path) for path in topmost(path for path, (layer, _reason) in marks.items() if layer in layers)
            ],
            "delete_bytes": delete_bytes,
            "delete_gb": decimal_gb(delete_bytes),
            "delete_files": len(deleted),
            "upload_bytes": upload_bytes,
            "upload_gb": decimal_gb(upload_bytes),
            "upload_files": len(remaining),
            "dedupe_bytes": dedupe_bytes,
            "hardlink_aware_upload_bytes": sum(unique.values()) - dedupe_bytes,
            "file_heavy_dirs": file_heavy_dirs(remaining, root),
        }
        if pace is not None:
            summary["estimate"] = transfer_estimate(upload_bytes, len(remaining), pace)
        return summary

    rebuild_items = []
    for path in sorted(rebuildable, key=str):
        size, count = tree_stats(path)
        relative = str(path.relative_to(root))
        rebuild_items.append({"path": str(path), "relative": relative, "bytes": size, "gb": decimal_gb(size), "files": count})
    rebuild_bytes = sum(item["bytes"] for item in rebuild_items)
    rebuild_files = sum(item["files"] for item in rebuild_items)
    total_bytes = sum(sizes.values())
    as_is: Dict[str, Any] = {
        "upload_bytes": total_bytes + rebuild_bytes,
        "upload_gb": decimal_gb(total_bytes + rebuild_bytes),
        "upload_files": len(entries) + rebuild_files,
    }
    if pace is not None:
        as_is["estimate"] = transfer_estimate(total_bytes + rebuild_bytes, len(entries) + rebuild_files, pace)
    candidates = sorted(
        (
            {
                "path": str(path),
                "layer": layer,
                "reason": reason,
                "bytes": tallies[path][0],
                "gb": decimal_gb(tallies[path][0]),
                "files": tallies[path][1],
            }
            for path, (layer, reason) in marks.items()
        ),
        key=lambda item: (-item["bytes"], item["path"]),
    )
    emit(
        {
            "operation": "tier-plan",
            "root": str(root),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "files": len(entries),
            "bytes": total_bytes,
            "gb": decimal_gb(total_bytes),
            "keep": [str(path) for path in keep_roots],
            "auto_kept": [str(path) for path in hinted],
            "rebuildable": {
                "items": rebuild_items,
                "bytes": rebuild_bytes,
                "files": rebuild_files,
                "exclude_paths": [item["relative"] for item in rebuild_items],
                "rclone_excludes": [f"/{rclone_glob_escape(item['relative'])}/**" for item in rebuild_items],
            },
            "candidates": candidates,
            "dropped_candidates": layers.dropped,
            "duplicates": {
                "group_count": len(groups),
                "groups": [
                    {"bytes_each": entries[group[0]].st_size, "paths": [str(path) for path in group]}
                    for group in groups[:20]
                ],
            },
            "pace": None
            if pace is None
            else {"upload_mb_s": args.upload_mb_s, "download_mb_s": args.download_mb_s, "file_seconds": args.file_seconds},
            "as_is": as_is,
            "tiers": {name: summarize(layers) for name, layers in TIER_LAYERS.items()},
            "notes": [
                "候选只按目录名与同目录版本号识别：展示前逐项复核，原始素材和交付物用 --keep 排除，漏掉的用 --intermediate/--working 补。",
                "可重建目录在任何一档都不上传；释放项目时随项目一起删除，取回后需重建。",
                "rclone 按路径上传，硬链接仍各传一份；能识别硬链接的归档工具按 hardlink_aware_upload_bytes 计。",
                "删除量按逻辑字节计；APFS 克隆、硬链接与并发写入会让数据卷的真实增量不同。",
                "耗时 = 字节/上传速率 + 字节/回读速率（+ 文件数 × 每文件开销，仅保持原结构）。"
                if pace is not None
                else "未提供实测速率，未估算耗时；长传输前先实测。",
            ],
        },
        args.output,
    )
    return 0


def link_duplicate(keeper: Path, path: Path, expected: str) -> Dict[str, Any]:
    """Replace path with a hard link to keeper after re-checking both still hold the same bytes."""
    keeper_info = keeper.lstat()
    info = path.lstat()
    result: Dict[str, Any] = {"path": str(path), "keep": str(keeper), "bytes": info.st_size}
    if not stat.S_ISREG(info.st_mode) or not stat.S_ISREG(keeper_info.st_mode):
        return {**result, "status": "skipped-not-regular"}
    if inode(info) == inode(keeper_info):
        return {**result, "status": "already-linked"}
    if info.st_size != keeper_info.st_size or hash_file(path) != expected:
        return {**result, "status": "skipped-changed"}
    temporary = path.with_name(f".{path.name}.lov-link-tmp")
    if temporary.exists() or temporary.is_symlink():
        raise OSError(f"临时链接路径已存在：{temporary}")
    os.link(str(keeper), str(temporary))
    try:
        os.replace(str(temporary), str(path))
    except OSError:
        temporary.unlink()
        raise
    if inode(path.lstat()) != inode(keeper.lstat()):
        raise OSError(f"替换后与保留文件不是同一 inode：{path}")
    return {**result, "status": "linked"}


def run_dedupe_hardlink(args: argparse.Namespace) -> int:
    extra_protected = [item.expanduser() for item in args.protected]
    root = project_root(args.root, extra_protected)
    protected_inside = [resolved(item) for item in extra_protected if is_relative_to(resolved(item), root)]
    entries, _rebuildable, _levels, _hinted = scan_project(root, [])
    entries = {path: info for path, info in entries.items() if not under_any(path, protected_inside)}
    plans: List[Tuple[Path, List[Path], int, int]] = []
    for group in duplicate_groups(entries, int(args.min_mb * 1_000_000)):
        keeper = min(group, key=lambda path: (-entries[path].st_nlink, str(path)))
        keeper_inode = inode(entries[keeper])
        replace = [
            path
            for path in group
            if inode(entries[path]) != keeper_inode and entries[path].st_dev == entries[keeper].st_dev
        ]
        if replace:
            size = entries[keeper].st_size
            plans.append((keeper, replace, size, len({inode(entries[path]) for path in replace}) * size))
    saved = sum(plan[3] for plan in plans)
    payload: Dict[str, Any] = {
        "operation": "dedupe-hardlink",
        "root": str(root),
        "execute": args.execute,
        "groups": [
            {"keep": str(keeper), "replace": [str(path) for path in replace], "bytes_each": size, "saved_bytes": gain}
            for keeper, replace, size, gain in plans
        ],
        "estimated_saved_bytes": saved,
        "estimated_saved_gb": decimal_gb(saved),
        "note": "硬链接让多个路径共用一份内容：之后原地改写任一路径，其它路径会一起改变；只用于不再原地修改的渲染、导出和素材副本。",
    }
    if not args.execute:
        emit(payload, args.output)
        return 0
    if args.confirm != DEDUPE_CONFIRM:
        raise OptimizerError(f"执行去重时必须传入 --confirm {DEDUPE_CONFIRM}")
    results: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    for keeper, replace, _size, _gain in plans:
        try:
            expected = hash_file(keeper)
            for path in replace:
                results.append(link_duplicate(keeper, path, expected))
        except OSError as exc:
            errors.append({"keep": str(keeper), "error": str(exc)})
            break
    payload["results"] = results
    payload["linked_bytes"] = sum(item["bytes"] for item in results if item["status"] == "linked")
    payload["status"] = "linked" if not errors else "partial-failure"
    payload["errors"] = errors
    emit(payload, args.output)
    return 0 if not errors else 2


def local_listing(root: Path, excluded: Sequence[str]) -> Dict[str, int]:
    """NFC relative path -> size the remote must hold; links take rclone's `.rclonelink` form."""
    skip = {nfc(item.strip("/")) for item in excluded}
    listing: Dict[str, int] = {}
    for current, dirs, names in os.walk(str(root), followlinks=False):
        here = Path(current)
        kept: List[str] = []
        for name in dirs:
            child = here / name
            relative = nfc(str(child.relative_to(root)))
            if relative in skip:
                continue
            if child.is_symlink():
                listing[relative + RCLONE_LINK_SUFFIX] = len(os.fsencode(os.readlink(str(child))))
                continue
            kept.append(name)
        dirs[:] = kept
        for name in names:
            item = here / name
            relative = nfc(str(item.relative_to(root)))
            if relative in skip:
                continue
            try:
                info = item.lstat()
            except OSError:
                continue
            if stat.S_ISLNK(info.st_mode):
                listing[relative + RCLONE_LINK_SUFFIX] = len(os.fsencode(os.readlink(str(item))))
            elif stat.S_ISREG(info.st_mode):
                listing[relative] = info.st_size
    return listing


def listing_fingerprint(listing: Dict[str, int]) -> str:
    digest = hashlib.sha256()
    for key in sorted(listing):
        digest.update(f"{key}\t{listing[key]}\n".encode("utf-8"))
    return digest.hexdigest()


def run_verify_remote(args: argparse.Namespace) -> int:
    local_root = resolved(args.local)
    if not local_root.is_dir():
        raise OptimizerError(f"本机目录不存在：{local_root}")
    skip = sorted({nfc(item.strip("/")) for item in args.exclude_path})
    local = local_listing(local_root, skip)
    if args.listing is not None:
        raw = json.loads(args.listing.expanduser().read_text(encoding="utf-8"))
    else:
        if shutil.which("rclone") is None:
            raise OptimizerError("未安装 rclone；改用 --listing 传入已保存的 rclone lsjson 输出")
        # --links lists symlinks as `.rclonelink` objects on backends that recreate real links.
        result = subprocess.run(
            ["rclone", "lsjson", "-R", "--files-only", "--links", args.remote],
            check=False,
            capture_output=True,
            text=True,
            timeout=3600,
        )
        if result.returncode:
            raise OptimizerError(f"读取云端清单失败，rclone exit={result.returncode}：{result.stderr.strip()[-300:]}")
        raw = json.loads(result.stdout)
    if not isinstance(raw, list):
        raise OptimizerError("云端清单必须是 rclone lsjson 输出的数组")
    remote: Dict[str, int] = {}
    for entry in raw:
        if not isinstance(entry, dict) or entry.get("IsDir"):
            continue
        path, size = entry.get("Path"), entry.get("Size")
        key = nfc(path) if isinstance(path, str) else ""
        # Directories left out of the upload may still hold stale objects on the remote.
        if isinstance(size, int) and key and not any(key == item or key.startswith(item + "/") for item in skip):
            remote[key] = size
    parts: Dict[str, List[str]] = {}
    if args.part_marker:
        for key in remote:
            if args.part_marker in key:
                parts.setdefault(key.rsplit(args.part_marker, 1)[0], []).append(key)
    missing: List[str] = []
    mismatched: List[Dict[str, Any]] = []
    matched: set = set()
    split_files = 0
    for key, size in sorted(local.items()):
        if key in remote:
            matched.add(key)
            if remote[key] != size:
                mismatched.append({"path": key, "local": size, "remote": remote[key]})
        elif key in parts:
            matched.update(parts[key])
            split_files += 1
            total = sum(remote[part] for part in parts[key])
            if total != size:
                mismatched.append({"path": key, "local": size, "remote": total, "parts": len(parts[key])})
        else:
            missing.append(key)
    markers = {nfc(item.strip("/")): nfc(item.strip("/")) in remote for item in args.marker}
    extra = sorted(key for key in remote if key not in matched and key not in markers and key != COMPLETE_MARKER)
    passed = bool(local) and not missing and not mismatched and all(markers.values())
    emit(
        {
            "operation": "verify-remote",
            "local": str(local_root),
            "remote": args.remote,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "excluded_paths": skip,
            "local_files": len(local),
            "local_bytes": sum(local.values()),
            "local_gb": decimal_gb(sum(local.values())),
            "remote_files": len(remote),
            "remote_bytes": sum(remote.values()),
            "split_files": split_files,
            "missing_count": len(missing),
            "missing": missing[:50],
            "mismatch_count": len(mismatched),
            "size_mismatch": mismatched[:50],
            "extra_count": len(extra),
            "extra": extra[:20],
            "markers": markers,
            "fingerprint": listing_fingerprint(local),
            "passed": passed,
        },
        args.output,
    )
    return 0 if passed else 3


def check_release_report(report: Dict[str, Any], path: Path) -> None:
    """A project may be released only against a passing report that still describes its contents."""
    if report.get("operation") != "verify-remote" or report.get("passed") is not True:
        raise OptimizerError("云端核对报告未通过，不能释放本机副本")
    if report.get("local") != str(path):
        raise OptimizerError(f"核对报告针对的是 {report.get('local')}，不是 {path}")
    if not isinstance(report.get("remote"), str) or not report["remote"]:
        raise OptimizerError("核对报告缺少云端位置")
    excluded = report.get("excluded_paths")
    if not isinstance(excluded, list) or not all(isinstance(item, str) for item in excluded):
        raise OptimizerError("核对报告缺少 excluded_paths")
    if listing_fingerprint(local_listing(path, excluded)) != report.get("fingerprint"):
        raise OptimizerError("核对之后本机目录有变化：先补传差异并重新核对")


def write_archive_stub(path: Path, report: Dict[str, Any]) -> List[Path]:
    """Leave a restore note where the released project used to be."""
    released_at = datetime.now(timezone.utc).isoformat()
    excluded = list(report.get("excluded_paths", []))
    record = {
        "schema": "lov-clean-mac/archived-v1",
        "remote": report["remote"],
        "local": str(path),
        "files": report.get("local_files"),
        "bytes": report.get("local_bytes"),
        "fingerprint": report.get("fingerprint"),
        "verified_at": report.get("checked_at"),
        "released_at": released_at,
        "not_uploaded": excluded,
    }
    rebuild = "、".join(f"`{item}`" for item in excluded) if excluded else "无"
    note = "\n".join(
        [
            "# 已归档到云端",
            "",
            f"本目录的内容已上传到 `{report['remote']}`，云端逐项核对通过后释放了本机副本。",
            "",
            f"- 归档内容：{report.get('local_files')} 个文件，{decimal_gb(int(report.get('local_bytes') or 0))} GB",
            f"- 核对时间：{report.get('checked_at')}；释放时间：{released_at}",
            f"- 未上传、取回后需重建的目录：{rebuild}",
            "",
            "## 取回",
            "",
            "```bash",
            f"rclone copy {shlex.quote(report['remote'])} {shlex.quote(str(path))} --links "
            f"--exclude {shlex.quote('/' + COMPLETE_MARKER)} --progress",
            "```",
            "",
            "取回前确认本机空间足够、云端可访问；经本机网关访问的云盘先启动网关。云端的完成标记 "
            f"`{COMPLETE_MARKER}` 留在云端，不取回。取回后可删除本说明和同目录的 `{ARCHIVE_STUB_JSON}`。",
            "",
        ]
    )
    written: List[Path] = []
    try:
        for name, text in (
            (ARCHIVE_STUB_JSON, json.dumps(record, ensure_ascii=False, indent=2) + "\n"),
            (ARCHIVE_STUB_NOTE, note),
        ):
            target = path / name
            target.write_text(text, encoding="utf-8")
            written.append(target)
    except OSError:
        for target in written:
            target.unlink()
        raise
    return written


def load_tier_paths(plan_path: Path, tier: str, root: Path, with_rebuildable: bool) -> List[Path]:
    plan = load_json(plan_path)
    if plan.get("operation") != "tier-plan" or plan.get("root") != str(root):
        raise OptimizerError(f"分档计划不是针对 {root} 生成的")
    tiers = plan.get("tiers")
    if not isinstance(tiers, dict) or not isinstance(tiers.get(tier), dict):
        raise OptimizerError(f"分档计划中没有档位：{tier}")
    paths = tiers[tier].get("stage_paths")
    if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
        raise OptimizerError("分档计划的 stage_paths 必须是路径数组")
    chosen = [Path(item) for item in paths]
    if not with_rebuildable:
        return chosen
    items = (plan.get("rebuildable") or {}).get("items")
    if not isinstance(items, list) or not all(isinstance(item, dict) and isinstance(item.get("path"), str) for item in items):
        raise OptimizerError("分档计划的 rebuildable.items 必须是带 path 的对象数组")
    tier_paths = list(chosen)
    for item in items:
        path = Path(item["path"])
        if not under_any(path, tier_paths):
            chosen.append(path)
    return chosen


def run_stage_paths(args: argparse.Namespace) -> int:
    extra_protected = [item.expanduser() for item in args.protected]
    root = resolved(args.root)
    if not root.is_dir():
        raise OptimizerError(f"--root 不是目录：{root}")
    raw_paths = list(args.path)
    if args.plan is not None:
        if not args.tier:
            raise OptimizerError("使用 --plan 时必须同时给出 --tier")
        raw_paths.extend(load_tier_paths(args.plan, args.tier, root, args.with_rebuildable))
    elif args.with_rebuildable:
        raise OptimizerError("--with-rebuildable 只能与 --plan 一起使用")
    if not raw_paths:
        raise OptimizerError("没有要暂存的路径：传入 --path，或 --plan 与 --tier")
    report = load_json(args.verified_report) if args.verified_report is not None else None
    paths: List[Path] = []
    for raw in raw_paths:
        if lexical(raw).is_symlink():
            raise OptimizerError(f"暂存路径不能是链接：{raw}")
        path = guard_mutation_target(raw)
        if path == root or not is_relative_to(path, root):
            raise OptimizerError(f"暂存路径必须位于 --root 之内：{path}")
        if not path.exists():
            raise OptimizerError(f"暂存路径不存在：{path}")
        if protected(path, extra_protected):
            raise OptimizerError(f"暂存路径命中保护边界：{path}")
        if referenced(path):
            raise OptimizerError(f"暂存路径正被其它应用加载：{path}")
        if any(paths_overlap(path, other) for other in paths):
            raise OptimizerError(f"暂存路径互相包含或重复：{path}")
        paths.append(path)
    rollback_root = resolved(args.rollback_root)
    device = existing_ancestor(rollback_root).stat().st_dev
    for path in paths:
        if path.stat().st_dev != device:
            raise OptimizerError(f"回滚区与暂存路径不在同一卷，移动会复制数据而不是释放空间：{path}")
    if report is not None:
        if len(paths) != 1:
            raise OptimizerError("释放已归档项目时只能传入一个项目目录")
        check_release_report(report, paths[0])
    actions: List[Dict[str, Any]] = []
    for path in paths:
        size, files = tree_stats(path)
        actions.append({"path": str(path), "bytes": size, "gb": decimal_gb(size), "files": files})
    payload: Dict[str, Any] = {
        "operation": "stage-paths",
        "mode": "release" if report is not None else "approved",
        "execute": args.execute,
        "root": str(root),
        "estimated_gb": decimal_gb(sum(item["bytes"] for item in actions)),
        "items": actions,
        "note": "只把列出的路径同卷移入回滚区，回收用 purge-staged；释放模式还会在原路径留下取回说明。",
    }
    if report is not None:
        payload["remote"] = report.get("remote")
    if not args.execute:
        emit(payload, args.output)
        return 0
    expected = RELEASE_CONFIRM if report is not None else STAGE_APPROVED_CONFIRM
    if args.confirm != expected:
        raise OptimizerError(f"执行时必须传入 --confirm {expected}")
    moved, error, rollback_errors = move_to_rollback(paths, rollback_root, recreate=report is not None)
    if error is None and report is not None:
        try:
            payload["stub"] = [str(item) for item in write_archive_stub(paths[0], report)]
        except OSError as exc:
            error = f"写入取回说明失败：{exc}"
            rollback_errors = undo_moves(moved, recreate=True)
    success = "released" if report is not None else "staged"
    return finish_staging(payload, actions, paths, moved, error, rollback_errors, args.output, success)


def watermark(free: int, healthy_gb: float, alert_gb: float, floor_gb: float) -> Dict[str, Any]:
    if not 0 <= floor_gb <= alert_gb <= healthy_gb:
        raise OptimizerError("水位线需满足 0 ≤ --floor-gb ≤ --alert-gb ≤ --healthy-gb")
    thresholds = ((healthy_gb, "healthy"), (alert_gb, "watch"), (floor_gb, "alert"))
    level = next((name for limit, name in thresholds if free >= limit * DECIMAL_GB), "critical")
    return {
        "level": level,
        "free_bytes": free,
        "free_gb": decimal_gb(free),
        "healthy_gb": healthy_gb,
        "alert_gb": alert_gb,
        "floor_gb": floor_gb,
    }


def content_project(dir_names: Iterable[str]) -> bool:
    lowered = {name.lower() for name in dir_names}
    return CONTENT_WORK_NAME in lowered and bool(lowered & CONTENT_OUTPUT_NAMES)


def growth_owner(parts: Tuple[str, ...]) -> str:
    """Where recent writes become actionable: an app's own folder under Library, otherwise two levels down."""
    depth = 3 if parts[:1] == ("Library",) else 2
    return "/".join(parts[:depth]) or "."


def recent_writes(
    root: Path, cutoff: float, unreadable: List[str]
) -> Iterable[Tuple[Path, str, Optional[Path], bool, int]]:
    """Files under root modified since cutoff, with owner key, enclosing content project and rebuildable flag.

    Stays on root's volume and never follows links. Allocated blocks are counted, so a rewritten
    file counts in full and an APFS clone counts again: the result is an upper bound on new data.
    """
    device = root.stat().st_dev
    context: Dict[str, Tuple[bool, Optional[Path]]] = {}
    for current, dirs, files in os.walk(
        str(root), followlinks=False, onerror=lambda error: unreadable.append(str(error.filename))
    ):
        here = Path(current)
        rebuild, project = context.pop(current, (False, None))
        if project is None and content_project(dirs):
            project = here
        kept: List[str] = []
        for name in dirs:
            child = os.path.join(current, name)
            try:
                info = os.lstat(child)
            except OSError:
                continue
            if stat.S_ISLNK(info.st_mode) or info.st_dev != device:
                continue
            kept.append(name)
            context[child] = (rebuild or name in UPLOAD_SKIP_NAMES, project)
        dirs[:] = kept
        owner = growth_owner(here.relative_to(root).parts)
        for name in files:
            path = os.path.join(current, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode) and info.st_mtime >= cutoff:
                yield Path(path), owner, project, rebuild, info.st_blocks * 512


def read_ledger(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    entries: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and isinstance(item.get("epoch"), (int, float)) and isinstance(item.get("free_bytes"), int):
            entries.append(item)
    return entries


def drift_between(old: Dict[str, Any], free: int, now: float) -> Optional[Dict[str, Any]]:
    days = (now - old["epoch"]) / 86400
    if days <= 0:
        return None
    change = free - old["free_bytes"]
    return {
        "since": old.get("at"),
        "days": round(days, 2),
        "free_change_gb": decimal_gb(change),
        "per_day_gb": round(change / days / DECIMAL_GB, 2),
    }


def water_drift(entries: Sequence[Dict[str, Any]], free: int, now: float, floor_bytes: int) -> Optional[Dict[str, Any]]:
    """Net change of real free space against the last ledger point and the oldest one in the window."""
    if not entries:
        return None
    window = [item for item in entries if now - item["epoch"] <= DRIFT_WINDOW_DAYS * 86400] or list(entries[-1:])
    since_last = drift_between(entries[-1], free, now)
    over_window = drift_between(window[0], free, now)
    basis = over_window or since_last
    days_to_floor = None
    if basis is not None and basis["per_day_gb"] < 0:
        days_to_floor = max(0.0, round((free - floor_bytes) / DECIMAL_GB / -basis["per_day_gb"], 1))
    return {"since_last": since_last, "window": over_window, "days_to_floor": days_to_floor, "points": len(entries)}


def growth_row(path: Path, tally: Sequence[int]) -> Dict[str, Any]:
    return {
        "path": str(path),
        "bytes": tally[0],
        "gb": decimal_gb(tally[0]),
        "files": tally[1],
        "rebuildable_bytes": tally[2],
        "rebuildable_gb": decimal_gb(tally[2]),
    }


def run_growth(args: argparse.Namespace) -> int:
    if args.days <= 0 or args.top <= 0:
        raise OptimizerError("--days 与 --top 必须为正数")
    extra_protected = [item.expanduser() for item in args.protected]
    roots = [resolved(item) for item in (args.root or [Path.home()])]
    for index, root in enumerate(roots):
        if not root.is_dir():
            raise OptimizerError(f"扫描根目录不存在：{root}")
        if any(paths_overlap(root, other) for other in roots[:index]):
            raise OptimizerError(f"扫描根目录互相包含，会重复计数：{root}")
    usage = shutil.disk_usage(str(resolved(args.volume)))
    level = watermark(usage.free, args.healthy_gb, args.alert_gb, args.floor_gb)
    now = datetime.now(timezone.utc)
    cutoff = now.timestamp() - args.days * 86400
    owners: Dict[Tuple[Path, str], List[int]] = {}
    projects: Dict[Path, List[int]] = {}
    largest: List[Tuple[int, str]] = []
    unreadable: List[str] = []
    total = files = 0
    for root in roots:
        for path, owner, project, rebuild, size in recent_writes(root, cutoff, unreadable):
            total += size
            files += 1
            tallies = [owners.setdefault((root, owner), [0, 0, 0])]
            if project is not None:
                tallies.append(projects.setdefault(project, [0, 0, 0]))
            for tally in tallies:
                tally[0] += size
                tally[1] += 1
                tally[2] += size if rebuild else 0
            heapq.heappush(largest, (size, str(path)))
            if len(largest) > args.top:
                heapq.heappop(largest)
    owner_rows = []
    for (root, key), tally in sorted(owners.items(), key=lambda item: (-item[1][0], str(item[0][1])))[: args.top]:
        path = root if key == "." else root / key
        owner_rows.append(
            {
                **growth_row(path, tally),
                "owner": key,
                "app_managed": key.split("/")[0] == "Library",
                "protected": protected(path, extra_protected),
            }
        )
    project_rows = [
        growth_row(path, tally)
        for path, tally in sorted(projects.items(), key=lambda item: (-item[1][0], str(item[0])))[: args.top]
    ]
    drift = None
    if args.ledger is not None:
        ledger = args.ledger.expanduser()
        drift = water_drift(read_ledger(ledger), usage.free, now.timestamp(), int(args.floor_gb * DECIMAL_GB))
        ledger.parent.mkdir(parents=True, exist_ok=True)
        point = {
            "at": now.isoformat(),
            "epoch": now.timestamp(),
            "free_bytes": usage.free,
            "days": args.days,
            "recent_bytes": total,
            "top": [{"path": row["path"], "bytes": row["bytes"]} for row in owner_rows[:5]],
        }
        with ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(point, ensure_ascii=False) + "\n")
    emit(
        {
            "operation": "growth",
            "generated_at": now.isoformat(),
            "roots": [str(root) for root in roots],
            "days": args.days,
            "watermark": level,
            "drift": drift,
            "recent_bytes": total,
            "recent_gb": decimal_gb(total),
            "recent_files": files,
            "owners": owner_rows,
            "content_projects": project_rows,
            "largest_files": [
                {"path": path, "bytes": size, "gb": decimal_gb(size)} for size, path in sorted(largest, reverse=True)
            ],
            "unreadable": {"count": len(unreadable), "sample": unreadable[:10]},
            "notes": [
                "recent_bytes 按文件分配块累加：被改写的旧文件整份计入，APFS 克隆重复计入，是写入量上限；净变化看 drift。",
                "rebuildable_bytes 位于依赖、构建产物或 .venv 目录下，清理后会随下次构建回来，治理要改构建方式而不是反复删。",
                "app_managed 的来源由应用自己管理，用应用内的存储管理清理；protected 的来源只报告不处理。",
                "unreadable 非空时，受隐私保护或无权限的目录没有计入。",
            ],
        },
        args.output,
    )
    return 3 if level["level"] in {"alert", "critical"} else 0


def find_content_projects(root: Path, max_depth: int) -> List[Path]:
    """Content projects (or released stubs) under root, without descending into one once found."""
    found: List[Path] = []
    for current, dirs, files in os.walk(str(root), followlinks=False):
        here = Path(current)
        if ARCHIVE_STUB_JSON in files or content_project(dirs):
            found.append(here)
            dirs[:] = []
            continue
        if len(here.relative_to(root).parts) >= max_depth:
            dirs[:] = []
            continue
        dirs[:] = [
            name
            for name in dirs
            if not name.startswith(".")
            and name not in SKIP_DISCOVERY
            and name not in UPLOAD_SKIP_NAMES
            and not os.path.islink(os.path.join(current, name))
        ]
    return found


def project_lifecycle(
    path: Path, now: float, idle_days: float, min_reclaim: int, extra_protected: Sequence[Path]
) -> Dict[str, Any]:
    if (path / ARCHIVE_STUB_JSON).exists():
        return {"path": str(path), "state": "archived"}
    if protected(path, extra_protected) or referenced(path):
        return {"path": str(path), "state": "protected"}
    layers = project_layers(path, [], {}, extra_protected)
    rebuild_bytes = sum(tree_stats(item)[0] for item in layers.rebuildable)
    by_layer = {"keep": 0, "working": 0, "intermediate": 0}
    for item, layer in layers.layer_of.items():
        by_layer[layer] += layers.sizes[item]
    newest = max((info.st_mtime for info in layers.entries.values()), default=None)
    idle = None if newest is None else round((now - newest) / 86400, 1)
    reclaim = rebuild_bytes + by_layer["intermediate"]
    if idle is not None and idle < idle_days:
        state = "active"
    elif reclaim >= min_reclaim:
        state = "slim-candidate"
    else:
        state = "slim"
    total = sum(layers.sizes.values()) + rebuild_bytes
    return {
        "path": str(path),
        "state": state,
        "idle_days": idle,
        "last_write": None if newest is None else datetime.fromtimestamp(newest, timezone.utc).isoformat(),
        "bytes": total,
        "gb": decimal_gb(total),
        "rebuildable_bytes": rebuild_bytes,
        "intermediate_bytes": by_layer["intermediate"],
        "working_bytes": by_layer["working"],
        "reclaim_bytes": reclaim,
        "reclaim_gb": decimal_gb(reclaim),
        "auto_kept": [str(item) for item in layers.hinted],
    }


def run_lifecycle(args: argparse.Namespace) -> int:
    if min(args.max_depth, args.idle_days, args.min_reclaim_gb, args.min_project_gb) < 0:
        raise OptimizerError("--max-depth、--idle-days、--min-reclaim-gb 与 --min-project-gb 不能为负数")
    extra_protected = [item.expanduser() for item in args.protected]
    roots = [resolved(item) for item in args.root]
    projects: Dict[str, Path] = {}
    for root in roots:
        if not root.is_dir():
            raise OptimizerError(f"项目根目录不存在：{root}")
        for path in find_content_projects(root, args.max_depth):
            projects.setdefault(str(path), path)
    now = datetime.now(timezone.utc)
    min_reclaim = int(args.min_reclaim_gb * DECIMAL_GB)
    rows = [project_lifecycle(path, now.timestamp(), args.idle_days, min_reclaim, extra_protected) for path in projects.values()]
    rows.sort(key=lambda row: (LIFECYCLE_ORDER[row["state"]], -row.get("reclaim_bytes", 0), row["path"]))
    counts = {state: sum(1 for row in rows if row["state"] == state) for state in LIFECYCLE_ORDER}
    reclaim = sum(row["reclaim_bytes"] for row in rows if row["state"] == "slim-candidate")
    # 会话工具常为每次对话建空的 work/outputs，列出它们只会淹没真正的候选。
    min_project = int(args.min_project_gb * DECIMAL_GB)
    listed = [row for row in rows if "bytes" not in row or row["bytes"] >= min_project]
    emit(
        {
            "operation": "lifecycle",
            "generated_at": now.isoformat(),
            "roots": [str(root) for root in roots],
            "idle_days": args.idle_days,
            "summary": {
                "counts": counts,
                "candidate_reclaim_bytes": reclaim,
                "candidate_reclaim_gb": decimal_gb(reclaim),
                "hidden_small": len(rows) - len(listed),
            },
            "projects": listed,
            "notes": [
                "只按目录结构识别内容项目（同时有 work 与交付目录）；最后写入时间只作信号，是否已发布以用户确认或发布记录为准。",
                "reclaim = 依赖、构建产物与 .venv + 被同目录新版本取代的过程产物，即 tier-plan 的 recommended 档加可重建目录；"
                "已发布的旧版成片要在 tier-plan 里用 --keep 保留。",
                "本命令只读；瘦身走 tier-plan → stage-paths --with-rebuildable → purge-staged。",
            ],
        },
        args.output,
    )
    return 0


def read_profile(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise OptimizerError("共享 profile 根节点必须是对象")
    return data


def run_profile(args: argparse.Namespace) -> int:
    path = resolved(args.profile)
    data = read_profile(path)
    skills = data.get("skills", {})
    if not isinstance(skills, dict):
        raise OptimizerError("profile.skills 必须是对象")
    current = skills.get(PROFILE_KEY, {})
    if not isinstance(current, dict):
        current = {}
    if args.profile_action == "show":
        emit({"profile": str(path), "settings": current}, args.output)
        return 0
    settings = {
        "target_free_gb": args.target_free_gb,
        "buffer_gb": args.buffer_gb,
        "archive_volume": str(args.archive_volume.expanduser()) if args.archive_volume else None,
        "cloud_remote": args.cloud_remote,
        "protected_paths": [str(item.expanduser()) for item in args.protected],
        "cleanup_policy": args.cleanup_policy,
        "alert_free_gb": args.alert_free_gb,
        "content_roots": [str(item.expanduser()) for item in args.content_root],
    }
    emit({"profile": str(path), "settings_to_persist": settings}, None)
    if not args.write:
        return 0
    skills[PROFILE_KEY] = settings
    data["skills"] = skills
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    emit({"profile": str(path), "status": "saved", "settings": settings}, args.output)
    return 0


def add_output(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", type=Path, help="可选 JSON 输出文件；默认输出到 stdout")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    status = commands.add_parser("status", help="读取数据卷真实可用空间")
    status.add_argument("--volume", type=Path, default=DEFAULT_DATA_VOLUME)
    add_output(status)
    status.set_defaults(func=run_status)

    inventory = commands.add_parser("inventory", help="只读扫描大目录和可重建产物")
    inventory.add_argument("--root", type=Path, action="append", required=True)
    inventory.add_argument("--volume", type=Path, default=DEFAULT_DATA_VOLUME)
    inventory.add_argument("--protected", type=Path, action="append", default=[])
    inventory.add_argument("--min-gb", type=float, default=0.5)
    inventory.add_argument("--include-hidden", action="store_true")
    inventory.add_argument("--no-artifacts", action="store_true")
    add_output(inventory)
    inventory.set_defaults(func=run_inventory)

    plan = commands.add_parser("plan", help="按容量缺口生成最小清理与归档建议")
    plan.add_argument("--inventory", type=Path, required=True)
    plan.add_argument("--target-free-gb", type=float, required=True)
    plan.add_argument("--buffer-gb", type=float, default=15.0)
    add_output(plan)
    plan.set_defaults(func=run_plan)

    preflight = commands.add_parser("preflight-volume", help="检查归档卷容量与可写性")
    preflight.add_argument("--archive-root", type=Path, required=True)
    preflight.add_argument("--required-gb", type=float, required=True)
    add_output(preflight)
    preflight.set_defaults(func=run_preflight)

    migrate = commands.add_parser("migrate", help="事务式复制、校验、回滚与原路径链接")
    migrate.add_argument("--source", type=Path, required=True)
    migrate.add_argument("--archive-root", type=Path, required=True)
    migrate.add_argument("--category", default="projects")
    migrate.add_argument("--destination", type=Path)
    migrate.add_argument("--protected", type=Path, action="append", default=[])
    migrate.add_argument("--rollback-root", type=Path, default=Path.home() / ".Trash")
    migrate.add_argument("--verify", choices=("metadata", "checksum"), default="metadata")
    migrate.add_argument("--reserve-gb", type=float, default=10.0)
    migrate.add_argument("--preserve-xattrs", action="store_true")
    migrate.add_argument("--no-link", action="store_true")
    migrate.add_argument("--allow-same-volume", action="store_true", help=argparse.SUPPRESS)
    migrate.add_argument("--execute", action="store_true")
    migrate.add_argument("--confirm-source", default="")
    add_output(migrate)
    migrate.set_defaults(func=run_migrate)

    cleanup = commands.add_parser("stage-cleanup", help="把白名单内可重建目录移入回滚区")
    cleanup.add_argument("--path", type=Path, action="append", required=True)
    cleanup.add_argument("--protected", type=Path, action="append", default=[])
    cleanup.add_argument("--rollback-root", type=Path, default=Path.home() / ".Trash")
    cleanup.add_argument("--recreate", action="store_true")
    cleanup.add_argument("--execute", action="store_true")
    cleanup.add_argument("--confirm", default="")
    add_output(cleanup)
    cleanup.set_defaults(func=run_stage_cleanup)

    archive_root_help = "迁移时使用的归档根目录；读取其迁移日志以验证 .migrated 回滚项"

    staged = commands.add_parser("list-staged", help="列出回滚区内的 .cleanup 与 .migrated 回滚项")
    staged.add_argument("--rollback-root", type=Path, default=Path.home() / ".Trash")
    staged.add_argument("--archive-root", type=Path, action="append", default=[], help=archive_root_help)
    add_output(staged)
    staged.set_defaults(func=run_list_staged)

    purge = commands.add_parser(
        "purge-staged", help="直接回收显式 .cleanup 项与经日志验证的 .migrated 项，不调用 Finder"
    )
    purge.add_argument("--path", type=Path, action="append", required=True)
    purge.add_argument("--rollback-root", type=Path, default=Path.home() / ".Trash")
    purge.add_argument("--archive-root", type=Path, action="append", default=[], help=archive_root_help)
    purge.add_argument("--execute", action="store_true")
    purge.add_argument("--confirm", default="")
    add_output(purge)
    purge.set_defaults(func=run_purge_staged)

    verify = commands.add_parser("verify", help="按十进制 GB 与链接状态完成真实验收")
    verify.add_argument("--volume", type=Path, default=DEFAULT_DATA_VOLUME)
    verify.add_argument("--target-free-gb", type=float, required=True)
    verify.add_argument("--buffer-gb", type=float, default=15.0)
    verify.add_argument("--link", type=Path, action="append", default=[])
    add_output(verify)
    verify.set_defaults(func=run_verify)

    cloud = commands.add_parser("resolve-cloud", help="只读判定云端通道：iCloud 剩余配额与已配置的 rclone 远端")
    cloud.add_argument("--required-gb", type=float, default=1.0)
    add_output(cloud)
    cloud.set_defaults(func=run_resolve_cloud)

    tiers = commands.add_parser("tier-plan", help="只读给出项目瘦身三档：分层、重复文件与上传耗时预估")
    tiers.add_argument("--root", type=Path, required=True)
    tiers.add_argument("--keep", type=Path, action="append", default=[], help="原始素材、交付物等任何一档都保留的路径")
    tiers.add_argument("--intermediate", type=Path, action="append", default=[], help="补充标记为迭代过程产物的路径")
    tiers.add_argument("--working", type=Path, action="append", default=[], help="补充标记为当前版本工作集的路径")
    tiers.add_argument("--protected", type=Path, action="append", default=[])
    tiers.add_argument("--min-dup-mb", type=float, default=1.0)
    tiers.add_argument("--upload-mb-s", type=float, help="实测上传速率，十进制 MB/s")
    tiers.add_argument("--download-mb-s", type=float, help="实测回读速率，十进制 MB/s")
    tiers.add_argument("--file-seconds", type=float, help="实测每文件固定开销，秒")
    add_output(tiers)
    tiers.set_defaults(func=run_tier_plan)

    dedupe = commands.add_parser("dedupe-hardlink", help="复核 SHA-256 后把完全相同的文件原子替换为硬链接")
    dedupe.add_argument("--root", type=Path, required=True)
    dedupe.add_argument("--protected", type=Path, action="append", default=[])
    dedupe.add_argument("--min-mb", type=float, default=1.0)
    dedupe.add_argument("--execute", action="store_true")
    dedupe.add_argument("--confirm", default="")
    add_output(dedupe)
    dedupe.set_defaults(func=run_dedupe_hardlink)

    stage_paths = commands.add_parser(
        "stage-paths", help="把用户批准的路径同卷移入回滚区；带核对报告时释放整个项目并留下取回说明"
    )
    stage_paths.add_argument("--root", type=Path, required=True, help="暂存路径必须位于其中的项目目录或其父目录")
    stage_paths.add_argument("--path", type=Path, action="append", default=[])
    stage_paths.add_argument("--plan", type=Path, help="tier-plan 输出；与 --tier 一起取该档的 stage_paths")
    stage_paths.add_argument("--tier", choices=tuple(TIER_LAYERS))
    stage_paths.add_argument(
        "--with-rebuildable", action="store_true", help="与 --plan 一起，把计划列出的依赖、构建产物与 .venv 一并暂存"
    )
    stage_paths.add_argument("--protected", type=Path, action="append", default=[])
    stage_paths.add_argument("--rollback-root", type=Path, default=Path.home() / ".Trash")
    stage_paths.add_argument("--verified-report", type=Path, help="verify-remote 输出；通过时才释放整个项目")
    stage_paths.add_argument("--execute", action="store_true")
    stage_paths.add_argument("--confirm", default="")
    add_output(stage_paths)
    stage_paths.set_defaults(func=run_stage_paths)

    remote = commands.add_parser("verify-remote", help="云端清单与本机清单逐项比对：数量、大小、分段合计与完成标记")
    remote.add_argument("--local", type=Path, required=True)
    remote.add_argument("--remote", required=True, help="rclone 远端路径，如 REMOTE:Archive/PROJECT")
    remote.add_argument(
        "--listing", type=Path, help="已保存的 rclone lsjson -R --files-only --links 输出；省略时直接调用 rclone"
    )
    remote.add_argument("--exclude-path", action="append", default=[], help="未上传的相对路径，取自 tier-plan 的 exclude_paths")
    remote.add_argument("--part-marker", help="分段对象名中的分隔标记，如 .rclone_chunk.")
    remote.add_argument("--marker", action="append", default=[], help="云端必须存在的完成标记相对路径")
    add_output(remote)
    remote.set_defaults(func=run_verify_remote)

    growth = commands.add_parser("growth", help="只读流入巡检：水位等级、近期写入按来源与内容项目汇总、水位趋势")
    growth.add_argument("--root", type=Path, action="append", help="扫描根目录，可重复；默认用户主目录")
    growth.add_argument("--volume", type=Path, default=DEFAULT_DATA_VOLUME)
    growth.add_argument("--days", type=float, default=7.0, help="统计最近多少天写入的文件")
    growth.add_argument("--top", type=int, default=15)
    growth.add_argument("--healthy-gb", type=float, default=100.0, help="高于此值为 healthy")
    growth.add_argument("--alert-gb", type=float, default=50.0, help="低于此值为 alert，退出码 3")
    growth.add_argument("--floor-gb", type=float, default=20.0, help="低于此值为 critical，退出码 3")
    growth.add_argument("--ledger", type=Path, help="水位账本 JSONL；读取历史算趋势，并追加本次读数")
    growth.add_argument("--protected", type=Path, action="append", default=[])
    add_output(growth)
    growth.set_defaults(func=run_growth)

    lifecycle = commands.add_parser("lifecycle", help="只读列出内容项目的生命周期状态与可瘦身量")
    lifecycle.add_argument("--root", type=Path, action="append", required=True, help="存放内容项目的目录，可重复")
    lifecycle.add_argument("--max-depth", type=int, default=3, help="在根目录下向下找项目的最大层数")
    lifecycle.add_argument("--idle-days", type=float, default=7.0, help="最后写入距今少于此天数视为 active")
    lifecycle.add_argument("--min-reclaim-gb", type=float, default=0.5, help="可瘦身量低于此值视为已瘦身")
    lifecycle.add_argument("--min-project-gb", type=float, default=0.1, help="小于此值的项目只计数、不列出")
    lifecycle.add_argument("--protected", type=Path, action="append", default=[])
    add_output(lifecycle)
    lifecycle.set_defaults(func=run_lifecycle)

    profile = commands.add_parser("profile", help="查看或初始化可移植默认配置")
    profile.add_argument("profile_action", choices=("show", "init"))
    profile.add_argument(
        "--profile",
        "--preferences",
        dest="profile",
        type=Path,
        default=DEFAULT_PROFILE,
    )
    profile.add_argument("--target-free-gb", type=float, default=200.0)
    profile.add_argument("--buffer-gb", type=float, default=15.0)
    profile.add_argument("--archive-volume", type=Path)
    profile.add_argument("--cloud-remote", help="默认云端位置，如 REMOTE:Archive")
    profile.add_argument("--protected", type=Path, action="append", default=[])
    profile.add_argument("--cleanup-policy", choices=("conservative", "balanced", "aggressive"), default="balanced")
    profile.add_argument("--alert-free-gb", type=float, default=50.0, help="流入巡检的警戒线")
    profile.add_argument("--content-root", type=Path, action="append", default=[], help="存放内容项目的目录，可重复")
    profile.add_argument("--write", action="store_true")
    add_output(profile)
    profile.set_defaults(func=run_profile)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except (OptimizerError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
