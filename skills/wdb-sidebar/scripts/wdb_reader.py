#!/usr/bin/env python3
"""Read-only snapshot and message API, adapted from WDB CLI 0.7.1 (MIT)."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import urllib.parse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple


SCHEMA_VERSION = "lov-wdb-cli/v1"
MAX_BLOB_BYTES = 16 * 1024 * 1024
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
ZSTD_BATCH_BYTES = 64 * 1024 * 1024
CHAT_CONTENT_COLUMNS = ["message_content", "msgcontent", "strcontent", "content"]
CHAT_TIME_COLUMNS = [
    "create_time", "msgcreatetime", "createtime", "msg_time", "msgtime", "timestamp", "time"
]
CHAT_TYPE_COLUMNS = ["local_type", "messagetype", "message_type", "type", "msgtype", "msg_type"]
CHAT_DIRECTION_COLUMNS = ["mesdes", "direction", "is_send", "issend"]
CONTACT_USERNAME_COLUMNS = [
    "m_nsusrname", "m_nsusername", "username", "user_name", "usr_name", "usrname", "wxid",
    "contact_username",
]
CONTACT_NICKNAME_COLUMNS = ["nickname", "nick_name", "nickname", "m_nsnickname", "m_nsnick"]
CONTACT_REMARK_COLUMNS = ["m_nsremark", "remark", "conremark", "remark_name", "remarkname"]
CONTACT_ALIAS_COLUMNS = ["m_nsaliasname", "alias", "aliasname"]
CONTACT_PACKED_COLUMNS = ["_packed_wccontactdata", "packed_wccontactdata", "wccontactdata", "extra_buffer"]
WDB_PRO_MANAGED_KEYS_RELATIVE_PATHS = [
    Path("Library/Application Support/ai.lovstudio.wdb-pro/database-keys/wdb-pro-managed-keys.json"),
    Path("Library/Application Support/me.lovpen.wdb-pro/database-keys/wdb-pro-managed-keys.json"),
]
CONTACT_SKIP_TYPES = ("Message", "HeadImage", "Sns")
TIMELINE_SKIP_TYPES = ("Message", "HeadImage")
COVERAGE_ERROR = "密钥清单没有覆盖这些数据库，它们没有被读取，结果不完整；多为抓取密钥后微信新建的分库，重新抓取密钥后才能读取"
MISSING_KEY_ERROR = "密钥清单里没有这个数据库的 key，无法解密；多为抓取密钥后微信新建的分库，重新抓取密钥后才能读取"
CHAT_BODY_CHUNK_ROWS = 2000


class WdbError(RuntimeError):
    def __init__(self, message: str, stage: str, **debug: Any) -> None:
        super().__init__(message)
        self.stage = stage
        self.debug = {key: value for key, value in debug.items() if value is not None and key != "key"}


@dataclass(frozen=True)
class DatabaseSpec:
    path: Path
    key: Optional[str] = None
    cipher_compatibility: int = 3
    db_type: str = "unknown"
    source: str = "direct"

    def public(self) -> Dict[str, Any]:
        return {
            "path": str(self.path),
            "filename": self.path.name,
            "type": self.db_type,
            "encrypted": bool(self.key),
            "cipherCompatibility": self.cipher_compatibility if self.key else None,
            "exists": self.path.is_file(),
            "source": self.source,
        }


def eprint(message: str) -> None:
    print(message, file=sys.stderr)


def quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def sql_text(value: str) -> str:
    return "CAST(X'{}' AS TEXT)".format(value.encode("utf-8").hex())


def first_column(columns: Sequence[str], candidates: Sequence[str]) -> Optional[str]:
    by_lower = {column.lower(): column for column in columns}
    for candidate in candidates:
        if candidate.lower() in by_lower:
            return by_lower[candidate.lower()]
    return None


def normalize_timestamp(value: Any) -> Optional[int]:
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    if number <= 0:
        return None
    while number > 10_000_000_000:
        number //= 1000
    return number if 315_532_800 <= number <= 4_102_444_800 else None


def iso_local(seconds: Optional[int]) -> Optional[str]:
    if seconds is None:
        return None
    return dt.datetime.fromtimestamp(seconds).astimezone().isoformat(timespec="seconds")


def parse_day_or_range(date_value: Optional[str], start: Optional[str], end: Optional[str]) -> Tuple[Optional[int], Optional[int]]:
    if date_value:
        try:
            start_dt = dt.datetime.strptime(date_value, "%Y-%m-%d").astimezone()
        except ValueError as exc:
            raise WdbError("日期必须使用 YYYY-MM-DD", "arguments", date=date_value) from exc
        return int(start_dt.timestamp()), int((start_dt + dt.timedelta(days=1)).timestamp())
    if not start and not end:
        return None, None

    def parse_boundary(value: Optional[str], is_end: bool) -> Optional[int]:
        if not value:
            return None
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                parsed = dt.datetime.strptime(value, "%Y-%m-%d").astimezone()
                if is_end:
                    parsed += dt.timedelta(days=1)
            else:
                parsed = dt.datetime.fromisoformat(value)
                if parsed.tzinfo is None:
                    parsed = parsed.astimezone()
            return int(parsed.timestamp())
        except ValueError as exc:
            raise WdbError("时间边界必须是 YYYY-MM-DD 或 ISO 8601", "arguments", value=value) from exc

    start_ts, end_ts = parse_boundary(start, False), parse_boundary(end, True)
    if start_ts is not None and end_ts is not None and end_ts <= start_ts:
        raise WdbError("结束时间必须晚于开始时间", "arguments", start=start, end=end)
    return start_ts, end_ts


def infer_db_type(path: Path, explicit: Optional[str] = None) -> str:
    if explicit and explicit.lower() not in {"", "unknown", "data"}:
        return explicit
    text = str(path).lower()
    name = path.name.lower()
    if "contact" in text or "wccontact" in name:
        return "Contact"
    if "/message/" in text or name.startswith(("msg", "message", "biz_message")):
        return "Message"
    if "/sns/" in text or name.startswith("sns"):
        return "Sns"
    if "session" in text:
        return "Session"
    if "head_image" in text:
        return "HeadImage"
    return explicit or "unknown"


def _parse_toml_like(content: str, source: Path) -> List[DatabaseSpec]:
    specs: List[DatabaseSpec] = []
    current: Dict[str, Any] = {}
    current_type = "unknown"

    def flush() -> None:
        nonlocal current
        if current.get("path"):
            path = Path(os.path.expandvars(os.path.expanduser(str(current["path"]))))
            explicit = str(current.get("type") or current_type)
            specs.append(DatabaseSpec(
                path=path,
                key=str(current.get("key")) if current.get("key") else None,
                cipher_compatibility=int(current.get("cipher_compatibility") or 3),
                db_type=infer_db_type(path, explicit),
                source=str(source),
            ))
        current = {}

    for raw_line in content.splitlines():
        line = raw_line.strip()
        header = re.fullmatch(r"\[\[databases\.([^\]]+)\]\]", line)
        if header:
            flush()
            current_type = header.group(1)
            continue
        match = re.match(r"^(path|key|type|cipher_compatibility)\s*=\s*(.+?)\s*$", line)
        if not match:
            continue
        key, raw_value = match.groups()
        raw_value = raw_value.split(" #", 1)[0].strip()
        if len(raw_value) >= 2 and raw_value[0] == raw_value[-1] and raw_value[0] in "\"'":
            raw_value = raw_value[1:-1]
        current[key] = raw_value
    flush()
    return specs


def _parse_dtrace(content: str, source: Path) -> List[DatabaseSpec]:
    specs: List[DatabaseSpec] = []
    current_path: Optional[str] = None
    for line in content.splitlines():
        path_match = re.search(r"sqlcipher db path:\s*['\"](.+?)['\"]", line.strip(), re.I)
        if path_match:
            current_path = path_match.group(1)
            continue
        key_match = re.search(r"PRAGMA\s+key\s*=\s*[\"'](.+?)[\"']\s*;?", line.strip(), re.I)
        if key_match and current_path:
            path = Path(os.path.expandvars(os.path.expanduser(current_path)))
            specs.append(DatabaseSpec(path, key_match.group(1), 3, infer_db_type(path), str(source)))
            current_path = None
    return specs


def _load_keys_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WdbError("密钥 JSON 解析失败", "load_keys", keysSource=str(path), error=str(exc)) from exc


def _normalize_wdb_pro_key(value: Any, path: Path, index: int) -> str:
    key = str(value or "").strip()
    match = re.fullmatch(r"(?:[xX]'([0-9a-fA-F]{64})'|0[xX]([0-9a-fA-F]{64})|([0-9a-fA-F]{64}))", key)
    if not match:
        raise WdbError(
            "WDB Pro 管理副本中的密钥必须是 64 位十六进制字符串",
            "load_keys",
            keysSource=str(path),
            entry=index,
        )
    return "x'{}'".format(next(group for group in match.groups() if group).lower())


def _parse_wdb_pro_managed(path: Path, raw: Any) -> List[DatabaseSpec]:
    if not isinstance(raw, list):
        raise WdbError("WDB Pro 管理副本顶层必须是数组", "load_keys", keysSource=str(path))
    specs: List[DatabaseSpec] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise WdbError("WDB Pro 管理副本条目必须是对象", "load_keys", keysSource=str(path), entry=index)
        database_path = str(entry.get("path") or "").strip()
        if not database_path:
            raise WdbError("WDB Pro 管理副本中的数据库路径不能为空", "load_keys", keysSource=str(path), entry=index)
        try:
            compatibility = int(entry.get("cipherCompatibility", entry.get("cipher_compatibility", 4)))
        except (TypeError, ValueError) as exc:
            raise WdbError(
                "WDB Pro 管理副本中的 cipherCompatibility 必须是整数",
                "load_keys",
                keysSource=str(path),
                entry=index,
            ) from exc
        if compatibility <= 0:
            raise WdbError(
                "WDB Pro 管理副本中的 cipherCompatibility 必须大于 0",
                "load_keys",
                keysSource=str(path),
                entry=index,
            )
        full_path = Path(os.path.expandvars(os.path.expanduser(database_path)))
        specs.append(DatabaseSpec(
            full_path,
            _normalize_wdb_pro_key(entry.get("key"), path, index),
            compatibility,
            infer_db_type(full_path),
            str(path),
        ))
    if not specs:
        raise WdbError("WDB Pro 管理副本中没有可用数据库条目", "load_keys", keysSource=str(path))
    return specs


def _parse_wechat_cli(path: Path, raw: Any) -> List[DatabaseSpec]:
    if not isinstance(raw, dict):
        raise WdbError("wechat-cli all_keys.json 顶层必须是对象", "load_keys", keysSource=str(path))
    config_path = path.with_name("config.json")
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        db_dir = Path(os.path.expandvars(os.path.expanduser(str(config["db_dir"]))))
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise WdbError("wechat-cli config.json 缺失或 db_dir 无效", "load_keys", configPath=str(config_path), error=str(exc)) from exc
    specs: List[DatabaseSpec] = []
    for relative, key_info in raw.items():
        if not isinstance(key_info, dict) or not key_info.get("enc_key"):
            continue
        candidate = Path(str(relative))
        full_path = candidate if candidate.is_absolute() else db_dir / candidate
        key = str(key_info["enc_key"]).strip()
        if re.fullmatch(r"[0-9a-fA-F]+", key):
            key = "x'{}'".format(key)
        specs.append(DatabaseSpec(full_path, key, 4, infer_db_type(full_path), str(path)))
    return specs


def parse_keys_file(path: Path) -> List[DatabaseSpec]:
    if not path.is_file():
        raise WdbError("密钥文件不存在", "load_keys", keysSource=str(path))
    if path.suffix.lower() == ".json":
        raw = _load_keys_json(path)
        if path.name == "wdb-pro-managed-keys.json" or isinstance(raw, list):
            return _parse_wdb_pro_managed(path, raw)
        return _parse_wechat_cli(path, raw)
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise WdbError("密钥文件读取失败", "load_keys", keysSource=str(path), error=str(exc)) from exc
    specs = _parse_dtrace(content, path)
    if not specs:
        specs = _parse_toml_like(content, path)
    if not specs:
        raise WdbError("密钥文件中没有可用数据库条目", "load_keys", keysSource=str(path))
    return specs


def resolve_keys_path(explicit: Optional[str]) -> Optional[Path]:
    candidates: List[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    elif os.environ.get("WDB_KEYS_FILE"):
        candidates.append(Path(os.environ["WDB_KEYS_FILE"]).expanduser())
    else:
        candidates.extend(Path.home() / relative for relative in WDB_PRO_MANAGED_KEYS_RELATIVE_PATHS)
        candidates.extend([
            Path.home() / ".wechat-cli" / "all_keys.json",
            Path.cwd() / "keys.toml",
            Path.cwd() / "wdb.keys",
        ])
        key_files = sorted(Path.cwd().glob("*.keys"))
        if len(key_files) == 1:
            candidates.extend(key_files)
    return next((path.resolve() for path in candidates if path.is_file()), None)


def storage_root(path: Path) -> Optional[Path]:
    """The `db_storage` folder that holds every database of a 4.x account."""
    return next((parent for parent in path.parents if parent.name == "db_storage"), None)


def uncovered_databases(
    manifest: Sequence[DatabaseSpec],
    direct_paths: Sequence[Path],
    account: Optional[str],
) -> Optional[List[DatabaseSpec]]:
    """Databases on disk that the keys file does not list; None when nothing can be checked."""
    # A keys file lists the databases that existed at capture time. WeChat later
    # opens new shards (message_4.db) that only a new capture covers, and the
    # manifest alone would never show they exist.
    listed = {spec.path.expanduser().resolve() for spec in manifest}
    roots = {root for root in (storage_root(path) for path in listed) if root is not None}
    if not roots:
        return None
    if direct_paths:
        candidates = [path for path in direct_paths if storage_root(path) in roots]
    else:
        candidates = sorted({path.resolve() for root in roots for path in root.rglob("*.db") if path.is_file()})
    if account:
        candidates = [path for path in candidates if account.lower() in str(path).lower()]
    return [
        DatabaseSpec(path, db_type=infer_db_type(path), source="disk")
        for path in dict.fromkeys(candidates) if path not in listed
    ]


def load_specs(args: argparse.Namespace) -> Tuple[List[DatabaseSpec], Optional[Path], Optional[List[DatabaseSpec]]]:
    key_path = resolve_keys_path(args.keys)
    manifest = parse_keys_file(key_path) if key_path else []
    specs = manifest
    direct_paths = [Path(item).expanduser().resolve() for item in (args.database or [])]
    if direct_paths:
        by_path = {spec.path.expanduser().resolve(): spec for spec in specs}
        specs = [by_path.get(path, DatabaseSpec(path=path, db_type=infer_db_type(path))) for path in direct_paths]
    if args.account:
        needle = args.account.lower()
        specs = [spec for spec in specs if needle in str(spec.path).lower()]
    deduped: List[DatabaseSpec] = []
    seen = set()
    for spec in specs:
        resolved = spec.path.expanduser().resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        deduped.append(DatabaseSpec(resolved, spec.key, spec.cipher_compatibility, spec.db_type, spec.source))
    if not deduped:
        raise WdbError(
            "没有定位到数据库；请提供 --keys、WDB_KEYS_FILE 或 --database",
            "resolve_source",
            keysSource=str(key_path) if key_path else None,
            account=args.account,
        )
    return deduped, key_path, uncovered_databases(manifest, direct_paths, args.account)


class Database:
    def __init__(self, spec: DatabaseSpec, sqlcipher_path: Optional[str]) -> None:
        self.spec = spec
        self.sqlcipher_path = sqlcipher_path
        self.missing_key = False
        self.strategy: Optional[Tuple[List[str], List[str], str]] = None
        self._snapshot_dir: Optional[tempfile.TemporaryDirectory] = None
        self._snapshot_path: Optional[Path] = None

    def close(self) -> None:
        # Scans close each database mid-command. The cipher strategy belongs to
        # the key, not to the copy, so a later snapshot reuses it unprobed.
        if self._snapshot_dir is not None:
            self._snapshot_dir.cleanup()
            self._snapshot_dir = None
            self._snapshot_path = None

    def _read_path(self) -> Path:
        if self._snapshot_path is not None:
            return self._snapshot_path
        source = self.spec.path
        wal = Path(str(source) + "-wal")
        journal = Path(str(source) + "-journal")

        def signature(path: Path) -> Optional[Tuple[int, ...]]:
            try:
                info = path.stat()
            except FileNotFoundError:
                return None
            return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

        # Even read-only SQLite/SQLCipher can modify the live WAL index. Only
        # ordinary file reads touch the source; never copy or open its SHM.
        for _ in range(3):
            temporary = None
            try:
                before = [signature(path) for path in (source, wal, journal)]
                if before[0] is None:
                    raise WdbError("数据库文件不存在", "snapshot", databasePath=str(source))
                if before[2] is not None and before[2][2] > 0:
                    raise WdbError("存在回滚日志，无法安全复制；请使用已完成的离线副本", "snapshot")
                temporary = tempfile.TemporaryDirectory(prefix="wdb-cli-snapshot-")
                target = Path(temporary.name) / "database.db"
                shutil.copyfile(source, target)
                target.chmod(0o600)
                if before[1] is not None:
                    target_wal = Path(str(target) + "-wal")
                    shutil.copyfile(wal, target_wal)
                    target_wal.chmod(0o600)
                after = [signature(path) for path in (source, wal, journal)]
                if before != after:
                    continue
                self._snapshot_dir = temporary
                self._snapshot_path = target
                temporary = None
                return target
            except FileNotFoundError:
                # A WAL can disappear during a checkpoint. Retry a fresh pair.
                continue
            except OSError as exc:
                raise WdbError("数据库快照复制失败", "snapshot", errno=exc.errno) from exc
            finally:
                if temporary is not None:
                    temporary.cleanup()
        raise WdbError("数据库持续变化，未获得稳定副本；稍后重试或使用离线副本", "snapshot", attempts=3)

    def _plain_query(self, sql: str) -> List[Dict[str, Any]]:
        uri = self._read_path().as_uri() + "?mode=ro"
        try:
            connection = sqlite3.connect(uri, uri=True)
            connection.row_factory = sqlite3.Row
            try:
                connection.execute("PRAGMA query_only = ON")
                rows = connection.execute(sql).fetchall()
                return [dict(row) for row in rows]
            finally:
                connection.close()
        except sqlite3.Error as exc:
            raise WdbError("SQLite 查询失败", "query", databasePath=str(self.spec.path), error=str(exc)) from exc

    def _key_pragma(self) -> str:
        value = (self.spec.key or "").strip()
        if re.fullmatch(r"x'[0-9a-fA-F]+'", value):
            return 'PRAGMA key = "{}";'.format(value)
        if re.fullmatch(r"[0-9a-fA-F]{64,}", value):
            return 'PRAGMA key = "x\'{}\'";'.format(value)
        return "PRAGMA key = '{}';".format(value.replace("'", "''"))

    def _strategies(self) -> List[Tuple[List[str], List[str], str]]:
        compat = int(self.spec.cipher_compatibility or 3)
        raw = [
            ([], [], "native"),
            (["PRAGMA cipher_compatibility = {};".format(compat)], [], "declared-compatibility"),
            (["PRAGMA cipher_compatibility = 4;"], [], "sqlcipher4"),
            (["PRAGMA cipher_compatibility = 3;"], [], "sqlcipher3"),
            (["PRAGMA cipher_compatibility = 3;"], [
                "PRAGMA cipher_page_size = 1024;", "PRAGMA kdf_iter = 64000;",
                "PRAGMA cipher_hmac_algorithm = HMAC_SHA1;",
                "PRAGMA cipher_kdf_algorithm = PBKDF2_HMAC_SHA1;",
            ], "legacy-sqlcipher3"),
        ]
        unique: List[Tuple[List[str], List[str], str]] = []
        seen = set()
        for before, after, name in raw:
            signature = (tuple(before), tuple(after))
            if signature not in seen:
                seen.add(signature)
                unique.append((before, after, name))
        return unique

    def _cipher_query(self, sql: str, strategy: Tuple[List[str], List[str], str]) -> List[Dict[str, Any]]:
        if not self.sqlcipher_path:
            raise WdbError(
                "读取加密数据库需要 sqlcipher 命令",
                "dependency",
                install="brew install sqlcipher",
                databasePath=str(self.spec.path),
            )
        before, after, strategy_name = strategy
        script = "\n".join([
            ".bail on", ".timeout 5000", ".headers on", ".mode json",
            ".output /dev/null",
            *before, self._key_pragma(), *after, "PRAGMA query_only = ON;",
            ".output stdout",
            sql.rstrip(";") + ";",
        ]) + "\n"
        try:
            process = subprocess.run(
                [self.sqlcipher_path, "-readonly", str(self._read_path())],
                input=script,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=120,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WdbError("SQLCipher 进程执行失败", "query", databasePath=str(self.spec.path), error=str(exc)) from exc
        if process.returncode != 0:
            raise WdbError(
                "SQLCipher 查询失败", "query", databasePath=str(self.spec.path),
                backend="sqlcipher", strategy=strategy_name,
                error=process.stderr.strip()[-1500:] or "exit {}".format(process.returncode),
            )
        output = process.stdout.strip()
        if not output:
            return []
        try:
            decoder = json.JSONDecoder()
            parsed_values = []
            offset = 0
            while offset < len(output):
                while offset < len(output) and output[offset].isspace():
                    offset += 1
                if offset >= len(output):
                    break
                parsed_value, offset = decoder.raw_decode(output, offset)
                parsed_values.append(parsed_value)
            parsed = parsed_values[-1] if parsed_values else []
        except json.JSONDecodeError as exc:
            raise WdbError(
                "SQLCipher JSON 输出解析失败", "query", databasePath=str(self.spec.path),
                backend="sqlcipher", strategy=strategy_name, output=output[:500],
            ) from exc
        if not isinstance(parsed, list):
            raise WdbError("SQLCipher 返回结构异常", "query", databasePath=str(self.spec.path), backend="sqlcipher")
        return [row for row in parsed if isinstance(row, dict)]

    def _ensure_strategy(self) -> None:
        if not self.spec.key or self.strategy is not None:
            return
        errors = []
        for strategy in self._strategies():
            try:
                self._cipher_query("SELECT count(*) AS count FROM sqlite_master", strategy)
                self.strategy = strategy
                return
            except WdbError as exc:
                errors.append({"strategy": strategy[2], "error": exc.debug.get("error", str(exc))})
        raise WdbError(
            "所有 SQLCipher 兼容策略均未打开数据库",
            "open_database",
            databasePath=str(self.spec.path),
            backend="sqlcipher",
            attempts=errors,
        )

    def query(self, sql: str) -> List[Dict[str, Any]]:
        self._read_path()
        if not self.spec.key:
            try:
                return self._plain_query(sql)
            except WdbError as exc:
                # An encrypted file opened without its key reads as SQLITE_NOTADB.
                if self.missing_key and "file is not a database" in str(exc.debug.get("error", "")):
                    raise WdbError(
                        MISSING_KEY_ERROR, "coverage", databasePath=str(self.spec.path),
                        databaseType=self.spec.db_type, error=exc.debug.get("error"),
                    ) from exc
                raise
        self._ensure_strategy()
        assert self.strategy is not None
        return self._cipher_query(sql, self.strategy)

    @property
    def backend_name(self) -> str:
        if not self.spec.key:
            return "sqlite3"
        return self.strategy[2] if self.strategy else "sqlcipher"


class Context:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.specs, self.keys_path, self.uncovered = load_specs(args)
        sqlcipher_path = args.sqlcipher or os.environ.get("WDB_SQLCIPHER") or shutil.which("sqlcipher")
        self.databases = [Database(spec, sqlcipher_path) for spec in self.specs]
        uncovered_paths = {spec.path for spec in self.uncovered or []}
        for database in self.databases:
            database.missing_key = database.spec.path in uncovered_paths
        self._tables: Dict[str, List[str]] = {}
        self._columns: Dict[Tuple[str, str], List[str]] = {}
        self._column_details: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    def __enter__(self) -> "Context":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        for database in self.databases:
            database.close()

    def databases_except(self, db_types: Sequence[str]) -> List[Database]:
        # Listing tables snapshots the whole file, and one account's message
        # databases alone run to gigabytes, so a lookup skips the types that
        # cannot hold its table. --database picks, or a filter that leaves
        # nothing, read every database.
        if self.args.database:
            return self.databases
        skipped = {db_type.lower() for db_type in db_types}
        kept = [database for database in self.databases if database.spec.db_type.lower() not in skipped]
        return kept or self.databases

    def _load_schema(self, database: Database) -> None:
        database_key = str(database.spec.path)
        if database_key in self._tables:
            return
        rows = database.query(
            "SELECT m.name AS table_name, p.cid, p.name AS column_name, p.type AS column_type, "
            "p.\"notnull\" AS not_null, p.dflt_value, p.pk "
            "FROM sqlite_master m LEFT JOIN pragma_table_info(m.name) p "
            "WHERE m.type IN ('table','view') ORDER BY m.name, p.cid"
        )
        tables: List[str] = []
        details_by_table: Dict[str, List[Dict[str, Any]]] = {}
        for row in rows:
            table = str(row.get("table_name") or "")
            if not table:
                continue
            if table not in details_by_table:
                tables.append(table)
                details_by_table[table] = []
            if row.get("column_name") is not None:
                details_by_table[table].append({
                    "name": row.get("column_name"),
                    "type": row.get("column_type"),
                    "nullable": not bool(row.get("not_null")),
                    "primaryKey": bool(row.get("pk")),
                    "default": row.get("dflt_value"),
                })
        self._tables[database_key] = tables
        for table, details in details_by_table.items():
            cache_key = (database_key, table)
            self._column_details[cache_key] = details
            self._columns[cache_key] = [str(item["name"]) for item in details]

    def tables(self, database: Database) -> List[str]:
        key = str(database.spec.path)
        self._load_schema(database)
        return self._tables[key]

    def cached_tables(self, database: Database) -> Optional[List[str]]:
        """Use an already-read directory without opening another snapshot."""
        return self._tables.get(str(database.spec.path))

    def columns(self, database: Database, table: str) -> List[str]:
        key = (str(database.spec.path), table)
        self._load_schema(database)
        return self._columns[key]

    def column_details(self, database: Database, table: str) -> List[Dict[str, Any]]:
        key = (str(database.spec.path), table)
        self._load_schema(database)
        return self._column_details[key]


def one_snapshot_at_a_time(databases: Iterable[Database]) -> Iterator[Database]:
    """Yield each database and drop its snapshot once the caller moves on."""
    # One account's databases outgrow the free disk (24 of them, about 7 GB),
    # and keeping every copy until exit ran out of space mid-scan. The schema
    # cache is keyed by the source path, so it outlives the copy.
    for database in databases:
        try:
            yield database
        finally:
            database.close()


def read_varint(data: bytes, offset: int) -> Optional[Tuple[int, int]]:
    value = 0
    shift = 0
    for index in range(offset, min(len(data), offset + 10)):
        byte = data[index]
        value |= (byte & 0x7F) << shift
        if byte & 0x80 == 0:
            return value, index + 1
        shift += 7
    return None


def proto_field(data: bytes, target: int) -> Optional[bytes]:
    offset = 0
    fields = 0
    while offset < len(data) and fields < 512:
        key = read_varint(data, offset)
        if not key:
            return None
        key_value, offset = key
        field_number, wire_type = key_value // 8, key_value % 8
        fields += 1
        if wire_type == 0:
            value = read_varint(data, offset)
            if not value:
                return None
            offset = value[1]
        elif wire_type == 1:
            offset += 8
        elif wire_type == 2:
            length = read_varint(data, offset)
            if not length:
                return None
            size, start = length
            end = start + size
            if end > len(data):
                return None
            if field_number == target:
                return data[start:end]
            offset = end
        elif wire_type == 5:
            offset += 4
        else:
            return None
    return None


def packed_profile(hex_value: Optional[str]) -> Dict[str, Optional[str]]:
    result: Dict[str, Optional[str]] = {"signature": None, "momentsCoverUrl": None}
    if not hex_value or not re.fullmatch(r"[0-9a-fA-F]+", hex_value) or len(hex_value) % 2:
        return result
    try:
        data = bytes.fromhex(hex_value[: 128 * 1024])
    except ValueError:
        return result
    signature = proto_field(data, 4)
    if signature and len(signature) <= 1024:
        try:
            text = signature.decode("utf-8").strip()
            if text and len(text) <= 280 and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text):
                result["signature"] = text
        except UnicodeDecodeError:
            pass
    sns_profile = proto_field(data, 27)
    cover = proto_field(sns_profile, 2) if sns_profile else None
    if cover and len(cover) <= 4096:
        try:
            url = cover.decode("utf-8").strip()
            parsed = urllib.parse.urlparse(url)
            host = (parsed.hostname or "").lower()
            allowed = any(host == suffix or host.endswith("." + suffix) for suffix in ("qpic.cn", "wechat.com", "qq.com"))
            if parsed.scheme in {"http", "https"} and allowed:
                result["momentsCoverUrl"] = url
        except UnicodeDecodeError:
            pass
    return result


def decode_blob(hex_value: Optional[str]) -> Tuple[Optional[str], str]:
    if not hex_value or not re.fullmatch(r"[0-9a-fA-F]+", hex_value) or len(hex_value) % 2:
        return None, "invalid-blob"
    data = bytes.fromhex(hex_value)
    if len(data) > MAX_BLOB_BYTES:
        return None, "blob-too-large"
    if data.startswith(ZSTD_MAGIC):
        try:
            import zstandard  # type: ignore
            return zstandard.ZstdDecompressor().decompress(data, max_output_size=MAX_BLOB_BYTES).decode("utf-8", "replace"), "zstd"
        except Exception:
            binary = shutil.which("zstd")
            if binary:
                proc = subprocess.run([binary, "-q", "-d", "-c"], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
                if proc.returncode == 0 and len(proc.stdout) <= MAX_BLOB_BYTES:
                    return proc.stdout.decode("utf-8", "replace"), "zstd"
            return None, "zstd-unavailable"
    try:
        import lz4.block  # type: ignore
        decoded = lz4.block.decompress(data, uncompressed_size=min(len(data) * 256, MAX_BLOB_BYTES))
        text = decoded.rstrip(b"\x00").decode("utf-8", "replace")
        if "<" in text and ">" in text:
            return text, "lz4"
    except Exception:
        pass
    try:
        text = data.rstrip(b"\x00").decode("utf-8")
        printable = sum(char.isprintable() or char.isspace() for char in text)
        if text and printable / len(text) > 0.9:
            return text, "utf8-blob"
    except UnicodeDecodeError:
        pass
    return None, "binary"


def zstd_content_size(data: bytes) -> Optional[int]:
    """Frame_Content_Size from a zstd frame header (RFC 8878), or None when not declared."""
    if len(data) < 5 or not data.startswith(ZSTD_MAGIC):
        return None
    descriptor = data[4]
    single_segment = bool(descriptor & 0x20)
    width = (1 if single_segment else 0, 2, 4, 8)[descriptor >> 6]
    if not width:
        return None
    # Magic, descriptor, window descriptor (absent in single-segment frames), dictionary ID.
    start = 5 + (0 if single_segment else 1) + (0, 1, 2, 4)[descriptor & 0x03]
    field = data[start: start + width]
    if len(field) < width:
        return None
    return int.from_bytes(field, "little") + (256 if width == 2 else 0)


def predecode_zstd_rows(rows: Sequence[Dict[str, Any]], prefix: str = "content") -> None:
    """Without the zstandard module, decompress the rows' zstd bodies in shared zstd processes.

    decode_blob alone starts one process per body, which takes about an hour for a
    keyword scan of one 4.x shard. Frames are concatenated and the output is split
    back by each header's declared content size; rows without a declared size, and
    every row of a batch whose process fails or whose output does not add up, are
    left to decode_blob.
    """
    binary = shutil.which("zstd")
    if not binary or module_available("zstandard"):
        return
    batches: List[List[Tuple[Dict[str, Any], bytes, int]]] = [[]]
    budget = 0
    for row in rows:
        value = row.get("__{}".format(prefix))
        if str(row.get("__{}_type".format(prefix))) != "blob" or not isinstance(value, str):
            continue
        if len(value) % 2 or len(value) // 2 > MAX_BLOB_BYTES or not re.fullmatch(r"[0-9a-fA-F]+", value):
            continue
        data = bytes.fromhex(value)
        size = zstd_content_size(data)
        if size is None or size > MAX_BLOB_BYTES:
            continue
        if batches[-1] and budget + size > ZSTD_BATCH_BYTES:
            batches.append([])
            budget = 0
        batches[-1].append((row, data, size))
        budget += size
    for batch in batches:
        if not batch:
            continue
        try:
            proc = subprocess.run(
                [binary, "-q", "-d", "-c"], input=b"".join(data for _, data, _ in batch),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode != 0 or len(proc.stdout) != sum(size for _, _, size in batch):
            continue
        offset = 0
        for row, _, size in batch:
            row["__{}_decoded".format(prefix)] = (proc.stdout[offset: offset + size].decode("utf-8", "replace"), "zstd")
            offset += size


def content_from_row(row: Dict[str, Any], prefix: str = "content") -> Tuple[Optional[str], str]:
    kind = str(row.get("__{}_type".format(prefix)) or "null")
    value = row.get("__{}".format(prefix))
    if value is None:
        return None, kind
    if kind == "blob":
        return row.get("__{}_decoded".format(prefix)) or decode_blob(str(value))
    return str(value), "text"


def find_contact_table(ctx: Context, database: Database) -> Optional[str]:
    tables = ctx.tables(database)
    exact = next((table for table in tables if table.lower() == "wccontact"), None)
    if exact:
        return exact
    for table in tables:
        if "contact" in table.lower():
            columns = [column.lower() for column in ctx.columns(database, table)]
            if any(name in columns for name in CONTACT_USERNAME_COLUMNS):
                return table
    return None


def contact_rows(ctx: Context, match: Optional[str], limit: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    results: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    # Contact-like tables also live in session.db and general.db, so skip only
    # the types that never hold one.
    for database in one_snapshot_at_a_time(ctx.databases_except(CONTACT_SKIP_TYPES)):
        try:
            table = find_contact_table(ctx, database)
            if not table:
                continue
            columns = ctx.columns(database, table)
            username = first_column(columns, CONTACT_USERNAME_COLUMNS)
            if not username:
                continue
            nickname = first_column(columns, CONTACT_NICKNAME_COLUMNS)
            remark = first_column(columns, CONTACT_REMARK_COLUMNS)
            alias = first_column(columns, CONTACT_ALIAS_COLUMNS)
            packed = first_column(columns, CONTACT_PACKED_COLUMNS)
            added = first_column(columns, ["m_uiaddtime", "m_uicreatetime", "add_time", "addtime", "create_time", "createtime"])
            con_type = first_column(columns, ["m_uicontype", "local_type", "contacttype", "type"])
            notify = first_column(columns, ["chat_room_notify", "chatroomnotify"])
            select = [
                "rowid AS __rowid",
                "{} AS username".format(quote_identifier(username)),
                "{} AS nickname".format(quote_identifier(nickname)) if nickname else "NULL AS nickname",
                "{} AS remark".format(quote_identifier(remark)) if remark else "NULL AS remark",
                "{} AS alias".format(quote_identifier(alias)) if alias else "NULL AS alias",
                "{} AS added_time".format(quote_identifier(added)) if added else "NULL AS added_time",
                "{} AS contact_type".format(quote_identifier(con_type)) if con_type else "NULL AS contact_type",
                "{} AS chat_room_notify".format(quote_identifier(notify)) if notify else "NULL AS chat_room_notify",
                "hex({}) AS packed_hex".format(quote_identifier(packed)) if packed else "NULL AS packed_hex",
            ]
            where = ""
            if match:
                searchable = [column for column in (username, nickname, remark, alias) if column]
                conditions = ["instr(CAST({} AS TEXT), {}) > 0".format(quote_identifier(column), sql_text(match)) for column in searchable]
                where = " WHERE " + " OR ".join(conditions)
            sql = "SELECT {} FROM {}{} LIMIT {}".format(", ".join(select), quote_identifier(table), where, limit + 1)
            for row in database.query(sql):
                username_value = str(row.get("username") or "").strip()
                if not username_value:
                    continue
                nickname_value = str(row.get("nickname") or "").strip() or None
                remark_value = str(row.get("remark") or "").strip() or None
                alias_value = str(row.get("alias") or "").strip() or None
                profile = packed_profile(str(row.get("packed_hex") or ""))
                added_ts = normalize_timestamp(row.get("added_time"))
                contact_kind = "group" if "@chatroom" in username_value.lower() else "official" if username_value.lower().startswith("gh_") else "user"
                notify_value = row.get("chat_room_notify")
                results.append({
                    "displayName": remark_value or nickname_value or alias_value or username_value,
                    "username": username_value,
                    "nickname": nickname_value,
                    "remark": remark_value,
                    "alias": alias_value,
                    "contactType": contact_kind,
                    "signature": profile["signature"],
                    "momentsCoverUrl": profile["momentsCoverUrl"],
                    "addedTime": iso_local(added_ts),
                    "isMuted": None if notify_value is None else int(notify_value) == 0,
                    "source": {"databasePath": str(database.spec.path), "tableName": table, "rowid": int(row["__rowid"])},
                })
        except WdbError as exc:
            errors.append({"databasePath": str(database.spec.path), "stage": exc.stage, **exc.debug})
    if match:
        needle = match.casefold()
        results.sort(key=lambda item: (
            0 if item["username"].casefold() == needle else
            1 if str(item.get("alias") or "").casefold() == needle else
            2 if item["displayName"].casefold() == needle else 3,
            item["displayName"].casefold(), item["username"].casefold(),
        ))
    else:
        results.sort(key=lambda item: (item["displayName"].casefold(), item["username"].casefold()))
    return results[:limit], errors


def is_chat_table(name: str) -> bool:
    lower = name.lower()
    return (
        lower.startswith(("chat_", "msg_", "message_", "chatroom_")) or lower == "chat" or
        (lower.startswith("chat") and lower[4:].isdigit()) or ("chat" in lower and "room" in lower)
    )


def valid_chat_columns(columns: Sequence[str]) -> bool:
    lower = [column.lower() for column in columns]
    return bool(first_column(lower, CHAT_CONTENT_COLUMNS)) and (
        bool(first_column(lower, CHAT_TIME_COLUMNS)) or any("msg" in column for column in lower)
    )


def table_variants(identifier: str) -> List[str]:
    value = identifier.strip()
    match = re.fullmatch(r"(?:Chat|Msg)_([a-fA-F0-9]{32})(?:_dels)?", value)
    raw_hash = value if re.fullmatch(r"[a-fA-F0-9]{32}", value) else match.group(1) if match else hashlib.md5(value.encode("utf-8")).hexdigest()
    raw_hash = raw_hash.lower()
    return ["Chat_" + raw_hash, "Msg_" + raw_hash, "Chat_Chat_" + raw_hash + "_dels"]


GROUP_SENDER_PREFIX_RE = re.compile(r"^([A-Za-z0-9_@\.\-]{2,64}):[ \t]*\r?\n")
# Only map appmsg types verified against real WeChat payloads. Anything else
# keeps the generic "app" label so we never invent a wrong meaning; `appType`
# always carries the raw `<appmsg><type>` value for the caller to inspect.
APPMSG_LABELS = {
    57: "quote",
    62: "pat",
}


def split_group_sender_prefix(content: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Split WeChat's stored group prefix (`<sender username>:\\n`) from the body.

    Group messages persist the sender ahead of the payload, which hides the
    real `<msg>` XML from naive `startswith("<")` detection. Plain text bodies
    are unaffected because the prefix only matches a username-like token.
    """
    if not content:
        return None, content
    match = GROUP_SENDER_PREFIX_RE.match(content)
    if not match:
        return None, content
    body = content[match.end():]
    if not body.strip():
        return None, content
    return match.group(1), body


def appmsg_type(content: Optional[str]) -> Optional[int]:
    """Return `<appmsg><type>` for an appmsg payload, else None."""
    if not content or "<appmsg" not in content[:2000].casefold():
        return None
    raw = xml_value(content, "type")
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def appmsg_quote(content: Optional[str]) -> Optional[Dict[str, Any]]:
    """Return the quoted (`refermsg`) block of an appmsg payload, else None."""
    if not content or "<refermsg" not in content.casefold():
        return None
    block = re.search(r"<refermsg(?:\s[^>]*)?>([\s\S]*?)</refermsg>", content, re.I)
    if not block:
        return None
    body = block.group(1)
    # Some clients write the quoted time in milliseconds.
    created_ts = normalize_timestamp(xml_value(body, "createtime"))
    return {
        "senderUsername": xml_value(body, "chatusr") or xml_value(body, "fromusr"),
        "senderName": xml_value(body, "displayname"),
        "content": xml_value(body, "content"),
        "rawType": xml_value(body, "type"),
        "createTime": iso_local(created_ts),
        "timestampUnix": created_ts,
        "serverId": xml_value(body, "svrid"),
    }


def message_type_label(raw: Any, content: Optional[str]) -> str:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = -1
    labels = {1: "text", 3: "image", 34: "voice", 43: "video", 47: "emoji", 49: "app", 10000: "system"}
    app_type = appmsg_type(content)
    if app_type is not None:
        return APPMSG_LABELS.get(app_type, "app")
    if value in labels:
        return labels[value]
    if content and content.lstrip().startswith("<"):
        return "xml"
    return "unknown"


def xml_value(content: str, tag: str) -> Optional[str]:
    match = re.search(r"<{}(?:\s[^>]*)?>([\s\S]*?)</{}>".format(re.escape(tag), re.escape(tag)), content, re.I)
    if not match:
        return None
    value = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", match.group(1))
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(re.sub(r"\s+", " ", value)).strip()
    return value or None


def message_text(content: Optional[str], label: str) -> Optional[str]:
    if not content:
        return None
    if not content.lstrip().startswith("<"):
        return content
    for tag in ("title", "content", "des", "displayname"):
        value = xml_value(content, tag)
        if value:
            return value
    return "[{}]".format(label)


def account_username(path: Path) -> Optional[str]:
    """Own account id of a 4.x database stored under `xwechat_files/<account folder>/`."""
    folders = path.parts[:-1]
    if "xwechat_files" not in folders[:-1]:
        return None
    # The folder appends `_` and four hex digits to the id (wxid_x_ab12 -> wxid_x).
    # Any other name stays unknown: a wrong guess would mark every message as foreign.
    match = re.fullmatch(r"(.+)_[0-9a-fA-F]{4}", folders[folders.index("xwechat_files") + 1])
    return match.group(1) if match else None


def _chat_hit(
    row: Dict[str, Any],
    database: Database,
    table: str,
    conversation_id: Optional[str],
    query_text: Optional[str],
    own_username: Optional[str],
) -> Optional[Dict[str, Any]]:
    content, encoding = content_from_row(row)
    prefix, body = split_group_sender_prefix(content)
    label = message_type_label(row.get("local_type"), body)
    text = message_text(body, label)
    if query_text:
        haystack = "\n".join(part for part in (text, body, content) if part).casefold()
        if query_text.casefold() not in haystack:
            return None
    timestamp = normalize_timestamp(row.get("create_time"))
    sender = row.get("sender_username") or prefix
    direction = row.get("direction")
    try:
        is_own = int(direction) == 0 if direction is not None else None
    except (TypeError, ValueError):
        is_own = None
    # 4.x Msg_ tables have no direction column; only the sender tells the sides apart.
    if direction is None and own_username and sender and label != "system":
        is_own = sender == own_username
    return {
        "timestamp": iso_local(timestamp),
        "timestampUnix": timestamp,
        "conversationId": conversation_id,
        "senderUsername": sender,
        "isOwn": is_own,
        "messageType": label,
        "rawType": row.get("local_type"),
        "appType": appmsg_type(body),
        "quoted": appmsg_quote(body),
        "text": text,
        "contentEncoding": encoding,
        "rawContent": content,
        "source": {
            "databasePath": str(database.spec.path),
            "tableName": table,
            "rowid": int(row["__rowid"]),
        },
    }


def message_rows(
    ctx: Context,
    contact: Optional[str],
    query_text: Optional[str],
    start_ts: Optional[int],
    end_ts: Optional[int],
    limit: int,
    include_deleted: bool,
    *,
    exact_tables: Optional[Sequence[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    errors: List[Dict[str, Any]] = []
    contacts, contact_errors = contact_rows(ctx, contact, 1000) if contact else ([], [])
    errors.extend(contact_errors)
    identifiers = [item["username"] for item in contacts]
    # Contacts match by substring, so the value can hit other people while its own
    # account (a deleted friend, an old id) is missing; the value always counts too.
    if contact and contact not in identifiers:
        identifiers.append(contact)
    allowed_tables = {variant.lower() for identity in identifiers for variant in table_variants(identity)} if contact else None
    if exact_tables is not None:
        # Page selections have already been resolved. Never expand a display
        # name to partial contact matches when reading an individual thread.
        allowed_tables = {table.lower() for table in exact_tables}
    table_to_identity = {
        variant.lower(): item["username"] for item in contacts for variant in table_variants(item["username"])
    }
    hits: List[Dict[str, Any]] = []
    scan: Dict[str, Any] = {"scannedTables": 0, "truncated": False}
    # SQLite's lower() folds ASCII only. A keyword with other cased letters (É, Ж)
    # would lose case variants in SQL, so TEXT rows then go to the Python match.
    prefilter_text_rows = bool(query_text) and not any(
        not char.isascii() and (char.lower() != char or char.upper() != char or char.casefold() != char)
        for char in query_text or ""
    )
    for database in one_snapshot_at_a_time(ctx.databases):
        try:
            tables = ctx.tables(database)
        except WdbError as exc:
            errors.append({"databasePath": str(database.spec.path), "stage": exc.stage, **exc.debug})
            scan["truncated"] = True
            continue
        name2id = next((table for table in tables if table.lower() == "name2id"), None)
        name2id_columns = ctx.columns(database, name2id) if name2id else []
        name2id_username = first_column(name2id_columns, ["user_name", "username", "name"])
        own_username = account_username(database.spec.path)
        # (table, candidate SQL, body SQL); a plan's index tags its candidate rows.
        query_plans: List[Tuple[str, str, str]] = []
        for table in tables:
            if not is_chat_table(table) or (not include_deleted and table.lower().endswith("_dels")):
                continue
            if allowed_tables is not None and table.lower() not in allowed_tables:
                continue
            columns = ctx.columns(database, table)
            if not valid_chat_columns(columns):
                continue
            content_col = first_column(columns, CHAT_CONTENT_COLUMNS)
            assert content_col is not None
            time_col = first_column(columns, CHAT_TIME_COLUMNS)
            type_col = first_column(columns, CHAT_TYPE_COLUMNS)
            direction_col = first_column(columns, CHAT_DIRECTION_COLUMNS)
            sender_id_col = first_column(columns, ["real_sender_id"])
            join = ""
            sender_expr = "NULL AS sender_username"
            if name2id and name2id_username and sender_id_col:
                join = " LEFT JOIN {} n ON n.rowid = m.{}".format(
                    quote_identifier(name2id), quote_identifier(sender_id_col)
                )
                sender_expr = "n.{} AS sender_username".format(quote_identifier(name2id_username))
            where_parts = []
            if time_col and start_ts is not None:
                time_expr = "m." + quote_identifier(time_col)
                where_parts.append(
                    "({t} >= {v} OR {t} >= {ms})".format(t=time_expr, v=start_ts, ms=start_ts * 1000)
                )
            if time_col and end_ts is not None:
                time_expr = "m." + quote_identifier(time_col)
                where_parts.append(
                    "({t} < {v} OR ({t} >= 1000000000000 AND {t} < {ms}))".format(
                        t=time_expr, v=end_ts, ms=end_ts * 1000
                    )
                )
            if prefilter_text_rows:
                content_expr = "m." + quote_identifier(content_col)
                where_parts.append(
                    "(typeof({c})='blob' OR instr(lower(CAST({c} AS TEXT)), lower({q})) > 0)".format(
                        c=content_expr, q=sql_text(query_text)
                    )
                )
            where = " WHERE " + " AND ".join(where_parts) if where_parts else ""
            content_q = quote_identifier(content_col)
            index = len(query_plans)
            time_select = "m.{} AS create_time".format(quote_identifier(time_col)) if time_col else "NULL AS create_time"
            select = [
                "m.rowid AS __rowid",
                "{} AS __table".format(index),
                "typeof(m.{c}) AS __content_type, CASE WHEN typeof(m.{c})='blob' "
                "THEN hex(m.{c}) ELSE CAST(m.{c} AS TEXT) END AS __content".format(c=content_q),
                time_select,
                "m.{} AS local_type".format(quote_identifier(type_col)) if type_col else "NULL AS local_type",
                "m.{} AS direction".format(quote_identifier(direction_col)) if direction_col else "NULL AS direction",
                sender_expr,
            ]
            query_plans.append((
                table,
                "SELECT m.rowid AS __rowid, {} AS __table, {} FROM {} m{}".format(
                    index, time_select, quote_identifier(table), where
                ),
                "SELECT {} FROM {} m{}".format(", ".join(select), quote_identifier(table), join),
            ))

        # 4.x keeps most bodies as compressed BLOBs that SQL cannot search, so a
        # keyword query must not LIMIT in SQL: list every candidate newest first,
        # then decode bodies chunk by chunk until limit + 1 hits are found.
        for batch_start in range(0, len(query_plans), 400):
            batch = query_plans[batch_start: batch_start + 400]
            sql = "SELECT * FROM ({}) ORDER BY COALESCE(create_time, 0) DESC, __table DESC, __rowid DESC".format(
                " UNION ALL ".join(plan for _, plan, _ in batch)
            )
            if not query_text:
                sql += " LIMIT {}".format(limit + 1)
            try:
                candidates = database.query(sql)
            except WdbError as exc:
                errors.append({
                    "databasePath": str(database.spec.path),
                    "tableNames": [table for table, _, _ in batch],
                    "stage": exc.stage,
                    **exc.debug,
                })
                scan["truncated"] = True
                continue
            scan["scannedTables"] += len(batch)
            found: List[Dict[str, Any]] = []
            for offset in range(0, len(candidates), CHAT_BODY_CHUNK_ROWS):
                chunk = candidates[offset: offset + CHAT_BODY_CHUNK_ROWS]
                rowids: Dict[int, List[int]] = {}
                for candidate in chunk:
                    rowids.setdefault(int(candidate["__table"]), []).append(int(candidate["__rowid"]))
                try:
                    rows = database.query(" UNION ALL ".join(
                        "{} WHERE m.rowid IN ({})".format(query_plans[index][2], ",".join(str(rowid) for rowid in ids))
                        for index, ids in rowids.items()
                    ))
                except WdbError as exc:
                    errors.append({
                        "databasePath": str(database.spec.path),
                        "tableNames": [query_plans[index][0] for index in rowids],
                        "stage": exc.stage,
                        **exc.debug,
                    })
                    scan["truncated"] = True
                    break
                predecode_zstd_rows(rows)
                bodies = {(int(row["__table"]), int(row["__rowid"])): row for row in rows}
                for candidate in chunk:
                    index = int(candidate["__table"])
                    table = query_plans[index][0]
                    hit = _chat_hit(
                        bodies[(index, int(candidate["__rowid"]))], database, table,
                        table_to_identity.get(table.lower()), query_text, own_username,
                    )
                    if hit:
                        found.append(hit)
                        if len(found) > limit:
                            break
                if len(found) > limit:
                    scan["truncated"] = True
                    break
            hits.extend(found)
    hits.sort(key=lambda item: (
        item.get("timestampUnix") or 0,
        item["source"]["databasePath"], item["source"]["tableName"], item["source"]["rowid"],
    ), reverse=True)
    scan["truncated"] = scan["truncated"] or len(hits) > limit
    return hits[:limit][::-1], errors, scan


def module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False
