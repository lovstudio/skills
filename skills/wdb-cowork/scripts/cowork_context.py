#!/usr/bin/env python3
"""微信工作搭子 · 会话上下文构建器（lov-wdb-cowork）。

通过 lov-wdb-cli 只读访问本地微信数据（隔离的 DB+WAL 副本），为 Agent 准备
“谁在什么时候说了什么、哪些在等我回应、我平时在这个会话里怎么说话”的上下文：

  doctor   检查 lov-wdb-cli、密钥就绪状态与 zstd 解压能力
  inbox    列出最近会话：未读数、最后一条是谁说的、是否像在等我回复
  resolve  把人名、备注、群名或账号解析为候选会话
  context  为一个会话写出 transcript.md 与 context.json，并在标准输出给摘要
  record   读出 context 里一张聊天记录卡片的每条消息，写出 record-<序号>.json 与 .md；
           加 --images 时把里面的图片解码到私有目录并逐个用 md5 校验
  voice    把 context 窗口里的语音（媒体库 media_N.db）解码并在本机转成文字，写出 voice.json 与 voice.md，
           每条对上 transcript 里的消息或断档
  leakcheck 检查给第三方的成品里有没有账号、头像或媒体地址、本机路径（只报类别与行号）
  clean    删除本脚本创建的上下文目录

微信新建的消息分库还没有密钥时，context 与 inbox 从已有密钥的搜索索引 message_fts.db
补读带文字的消息，并标明哪些来自索引、有多少条非文字消息看不到。聊天记录卡片在读得到的
分库里时 record 直接读消息库；读不到时读用户收藏的同一张卡片（收藏库）。

本脚本不发送消息、不直接打开微信数据库、不输出密钥。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import parse_qsl, unquote, urlsplit

SCHEMA = "lov-wdb-cowork/v1"
MARKER = ".lov-wdb-cowork"
CLI_CANDIDATES = (
    "~/.agents/skills/lov-wdb-cli/skills/wdb-query/scripts/wdb_cli.py",
    "~/.claude/skills/lov-wdb-cli/skills/wdb-query/scripts/wdb_cli.py",
    "~/.codex/skills/lov-wdb-cli/skills/wdb-query/scripts/wdb_cli.py",
)
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
QUOTE_LOCAL_TYPE = 244813135921
GAP_SECONDS = 300
INDEX_DB = "message_fts.db"
INDEX_SHARDS = 4
INDEX_SOURCE = "search-index"
DB_SOURCE = "message-db"
INDEX_PROBE = "SELECT count(*) AS n FROM sqlite_master WHERE name IN ('name2id', %s)" % ", ".join(
    "'message_fts_v4_%d_content'" % shard for shard in range(INDEX_SHARDS))
SYSTEM_SESSIONS = {
    "filehelper", "fmessage", "floatbottle", "medianote", "newsapp", "notifymessage",
    "notification_messages", "brandsessionholder", "qqmail", "qmessage", "tmessage",
    "weixin", "mphelper", "qqsafe", "exmail_tool", "officialaccounts", "helper_entry",
}
# 只给在真实微信载荷里核对过 <appmsg><type> 与内容的编号起名，其余显示为“卡片·编号”。
# 核对特征见 references/context-contract.md 的“消息渲染”一节。
APP_LABELS = {
    3: "音乐", 4: "视频链接", 5: "链接", 6: "文件", 19: "聊天记录", 24: "笔记",
    33: "小程序", 36: "小程序", 51: "视频号", 53: "接龙", 74: "文件", 2000: "转账", 2001: "红包",
}
APP_WITH_DESC = {3, 4, 5, 19, 33, 36, 2000, 2001}
APP_FULL_TITLE = {53}
LOCAL_TYPE_LABELS = {3: "图片", 34: "语音", 43: "视频", 47: "表情", 42: "名片", 48: "位置", 50: "通话"}
WEEKDAYS = "一二三四五六日"
TEXT_LIMIT = 800
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
BRACKET_EMOJI_RE = re.compile(r"\[[一-龥A-Za-z]{1,4}\]")
FAVORITE_SOURCE = "favorite"
FAVORITE_RECORD_TYPE = 14
FAVORITE_SCAN = 50
FAVORITE_CANDIDATES = 5
RECORD_DEPTH_LIMIT = 12
# 聊天记录里一条消息的 datatype → 类型。只收核对过的编号：微信在卡片预览里给这条消息写的标签
# （[图片]、[小程序]…）与条目里的特征元素一致。依据见 references/context-contract.md 的“record”一节。
RECORD_TYPES = {
    "1": "text", "2": "image", "4": "video", "5": "link", "6": "location", "8": "file", "16": "namecard",
    "17": "record", "19": "miniprogram", "21": "note", "22": "finder", "23": "finder-live", "29": "music",
    "32": "music", "36": "link", "37": "sticker", "38": "product",
}
RECORD_LABELS = {
    "image": "图片", "video": "视频", "link": "链接", "location": "位置", "file": "文件", "namecard": "名片",
    "record": "聊天记录", "miniprogram": "小程序", "note": "笔记", "finder": "视频号", "finder-live": "视频号直播",
    "music": "音乐", "sticker": "表情", "product": "商品", "unrecognized": "未识别的消息",
}
# 这些类型只给占位：内容不在记录里（图片、视频只有云端引用），或不在白名单字段里。
RECORD_PLACEHOLDERS = ("image", "video", "location", "namecard", "note", "music", "sticker", "product")
QUOTE_NOT_TEXT = "[引用了一条非文字消息]"
XML_DECL_RE = re.compile(r"<\?xml[^>]*\?>")
XML_CHAR_REF_RE = re.compile(r"&#(?:x([0-9a-fA-F]+)|([0-9]+));")
XML_CDATA_RE = re.compile(r"(<!\[CDATA\[[\s\S]*?\]\]>)")
# 给第三方的成品里不能出现的内容，与 references/chat-record-card.md 的交付前检查是同一组：
# record 写文件前用它查自己，leakcheck 用它查 Agent 另写的成品。
LEAK_CATEGORIES = (
    ("wxid", "wxid_ 账号", r"wxid_"),
    ("gh", "gh_ 账号", r"gh_[0-9a-f]{6,}"),
    ("chatroom", "@chatroom 群账号", r"@chatroom"),
    ("finder", "@finder 账号", r"@finder"),
    ("media-url", "带 encfilekey 的媒体下载地址", r"encfilekey"),
    ("avatar", "头像地址", r"qlogo\.cn"),
    ("local-path", "本机微信目录的路径", r"xwechat_files"),
)
RECORD_FORBIDDEN_RE = re.compile("|".join(pattern for _, _, pattern in LEAK_CATEGORIES))
# 内嵌图片的 base64 里会碰巧出现这些字符串，查之前先去掉。
DATA_URI_RE = re.compile(r"data:[\w/+.\-]+;base64,[A-Za-z0-9+/=]+")
LEAK_LINES = 20
RECORD_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://[^\s<>\"']+")
# 公众号文章地址里偶尔带着当时的登录态，不属于链接本身。
URL_SECRET_PARAM_RE = re.compile(r"(?<=[?&])(?:key|uin|pass_ticket|exportkey)=[^&#]*&?")
# 分享参数不是账号，但能指向分享的人：留在地址里，另外标出来让用户决定去不去掉。
URL_SHARE_PARAMS = ("srcid", "sharer_shareinfo", "sharer_shareinfo_first", "share_code", "sharer_shareid",
                    "sharer_sharetime")
MEDIA_DECODER = "decode_wechat_v4_dat.py"
MEDIA_FORMATS = ("jpg", "png", "gif", "webp", "bmp")
MD5_RE = re.compile(r"[0-9a-f]{32}")
RECORD_REDACTIONS = (
    (re.compile(r"(?:~|/)[^\s<>\"']*xwechat_files[^\s<>\"']*"), "[本机路径已隐去]"),
    (re.compile(r"[A-Za-z0-9_\-]*@chatroom"), "[群账号已隐去]"),
    (re.compile(r"wxid_[A-Za-z0-9_\-]*"), "[账号已隐去]"),
    (re.compile(r"gh_[0-9a-f]{6,}[A-Za-z0-9_@]*"), "[账号已隐去]"),
    (re.compile(r"[A-Za-z0-9_\-]*@finder"), "[账号已隐去]"),
    (RECORD_FORBIDDEN_RE, "[已隐去]"),
)
# 语音不在消息库里：每条语音的原始数据在 message/media_N.db 的 VoiceInfo，消息分库没有密钥时它也常常读得到。
VOICE_RATE = 16000
SILK_MAGIC = b"#!SILK_V3"
# 2026-11 起出现的新格式：魔数后 3 字节头（只见过 02 01 00），再是「2 字节小端长度 + 一个 Opus 包」直到文件末尾。
OPUS_MAGIC = b"#!OPUS_RAW_V1"
OPUS_HEADER = b"\x02\x01\x00"
OPUS_PAGE_PACKETS = 50
PILK_DECODE = "import sys, pilk; pilk.decode(sys.argv[1], sys.argv[2], pcm_rate=int(sys.argv[3]))"
PILK_VENV = "~/.cache/lov-wdb-cowork/voice-venv/bin/python"
WHISPER_MODEL_DIRS = ("~/.cache/whisper.cpp", "~/.cache/whisper-cpp", "~/.local/share/whisper.cpp",
                      "~/whisper.cpp/models", "/opt/homebrew/share/whisper-cpp", "/usr/local/share/whisper-cpp")
WHISPER_PREFERENCE = ("large-v3", "large-v3-turbo", "turbo", "large-v2", "large", "medium", "small", "base", "tiny")
# 其他应用自带的 whisper.cpp 模型（如 Screen Studio 的 models/ggml-base.bin）：找不到模型时列给用户选，不自动用。
WHISPER_APP_MODEL_DIRS = ("~/Library/Application Support",)
WHISPER_APP_MODEL_PATTERN = "*/models/ggml-*.bin"
# 不给提示时 whisper 偶尔输出繁体；提示里只放语言与字形，人名等热词由调用方按会话传，免得被凭空写进结果。
VOICE_PROMPT = "以下是普通话的语音消息，使用简体中文和标点。"
VOICE_MAX = 50
VOICE_STATUS_LABELS = {
    "decoder-missing": "缺少解码器，没有转写", "decode-failed": "解码失败，没有转写",
    "unknown-format": "格式没核对过，没有转写", "asr-failed": "识别失败",
}


def _ogg_crc_table() -> List[int]:
    table = []
    for index in range(256):
        value = index << 24
        for _ in range(8):
            value = ((value << 1) ^ 0x04C11DB7 if value & 0x80000000 else value << 1) & 0xFFFFFFFF
        table.append(value)
    return table


OGG_CRC_TABLE = _ogg_crc_table()


class CoworkError(Exception):
    def __init__(self, stage: str, message: str, exit_code: int = 1, **debug: Any) -> None:
        super().__init__(message)
        self.stage = stage
        self.message = message
        self.exit_code = exit_code
        self.debug = debug


# ---------------------------------------------------------------------------
# lov-wdb-cli access
# ---------------------------------------------------------------------------

def resolve_cli(explicit: Optional[str]) -> Path:
    for candidate in (explicit, os.environ.get("WDB_CLI"), *CLI_CANDIDATES):
        if candidate and Path(candidate).expanduser().is_file():
            return Path(candidate).expanduser().resolve()
    raise CoworkError(
        "runtime",
        "找不到 lov-wdb-cli 的 wdb_cli.py：先安装并完成 lov-wdb-cli 的密钥准备，或用 --wdb-cli / WDB_CLI 指定路径。",
        searched=[c for c in CLI_CANDIDATES],
    )


def resolve_init(cli: Path) -> Optional[Path]:
    env = os.environ.get("WDB_INIT")
    if env and Path(env).expanduser().is_file():
        return Path(env).expanduser().resolve()
    # wdb_cli.py 位于 <kit>/skills/wdb-query/scripts/，init 模块在同一个 Kit 里。
    candidate = cli.parents[2] / "wdb-init" / "scripts" / "wdb_init.py"
    return candidate if candidate.is_file() else None


class Wdb:
    def __init__(self, cli: Path, init: Optional[Path], keys: Optional[str]) -> None:
        self.cli = cli
        self.init = init
        self.keys = keys
        self.account: Optional[str] = None
        self.calls = 0

    def _base(self) -> List[str]:
        base = [sys.executable, str(self.cli)]
        if self.keys:
            base += ["--keys", self.keys]
        if self.account:
            base += ["--account", self.account]
        return base

    def run(self, args: Sequence[str]) -> Dict[str, Any]:
        self.calls += 1
        proc = subprocess.run(self._base() + list(args), capture_output=True, encoding="utf-8", errors="replace")
        try:
            doc = json.loads(proc.stdout)
        except json.JSONDecodeError:
            doc = None
        if doc is None:
            # 命令级失败时 lov-wdb-cli 把错误对象写到 stderr，转成与正常输出一致的 meta.errors。
            try:
                failure = json.loads(proc.stderr)
            except json.JSONDecodeError:
                failure = None
            if isinstance(failure, dict) and failure.get("error"):
                debug = failure.get("debug") if isinstance(failure.get("debug"), dict) else {}
                return {"data": [], "meta": {"errors": [dict(debug, error=debug.get("error") or failure["error"],
                                                             message=failure["error"])]}}
            raise CoworkError(
                "wdb-cli",
                "lov-wdb-cli 的输出无法解析",
                command=args[0] if args else None,
                exitCode=proc.returncode,
                stderr=proc.stderr.strip()[-600:],
            )
        if not isinstance(doc, dict):
            raise CoworkError("wdb-cli", "lov-wdb-cli 返回了非对象 JSON", command=args[0] if args else None)
        return doc

    def sql(self, database: Path, query: str, limit: int = 100000) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        doc = self.run(["sql", "--database", str(database), "--query", query, "--limit", str(limit), "--format", "json"])
        meta = doc.get("meta") or {}
        return list(doc.get("data") or []), list(meta.get("errors") or [])

    def status(self) -> Dict[str, Any]:
        if not self.init:
            raise CoworkError("runtime", "找不到 lov-wdb-cli 的 wdb_init.py，无法确认账号与密钥状态。", cli=str(self.cli))
        proc = subprocess.run([sys.executable, str(self.init), "status"], capture_output=True,
                              encoding="utf-8", errors="replace")
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise CoworkError("status", "wdb_init.py status 的输出无法解析", stderr=proc.stderr.strip()[-600:]) from exc


def sql_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def table_for(username: str) -> str:
    return "Msg_" + hashlib.md5(username.encode("utf-8")).hexdigest()


def chunks(items: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for index in range(0, len(items), size):
        yield items[index:index + size]


def is_missing_table(error: Dict[str, Any]) -> bool:
    return "no such table" in json.dumps(error, ensure_ascii=False).lower()


# ---------------------------------------------------------------------------
# Decoding helpers
# ---------------------------------------------------------------------------

def zstd_decode(data: bytes) -> Optional[bytes]:
    if not data.startswith(ZSTD_MAGIC):
        return data
    try:
        import zstandard  # type: ignore

        return zstandard.ZstdDecompressor().decompress(data, max_output_size=16 << 20)
    except ImportError:
        pass
    except Exception:
        return None
    binary = shutil.which("zstd")
    if not binary:
        return None
    proc = subprocess.run([binary, "-dcq"], input=data, capture_output=True)
    return proc.stdout if proc.returncode == 0 else None


def zstd_available() -> str:
    try:
        import zstandard  # type: ignore  # noqa: F401

        return "zstandard"
    except ImportError:
        return "zstd-cli" if shutil.which("zstd") else "none"


def hex_text(value: Any) -> Optional[str]:
    if not value:
        return None
    try:
        raw = bytes.fromhex(str(value))
    except ValueError:
        return None
    decoded = zstd_decode(raw)
    if decoded is None:
        return None
    return decoded.decode("utf-8", "replace")


def xml_value(content: str, tag: str) -> Optional[str]:
    match = re.search(r"<{0}(?:\s[^>]*)?>([\s\S]*?)</{0}>".format(re.escape(tag)), content, re.I)
    if not match:
        return None
    value = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", match.group(1))
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(re.sub(r"\s+", " ", value)).strip()
    return value or None


def xml_value_raw(content: str, tag: str) -> Optional[str]:
    """与 xml_value 相同，但保留换行（接龙名单按行排列）。"""
    match = re.search(r"<{0}(?:\s[^>]*)?>([\s\S]*?)</{0}>".format(re.escape(tag)), content, re.I)
    if not match:
        return None
    value = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", match.group(1))
    return html.unescape(value).strip() or None


def attr_value(content: str, name: str) -> Optional[str]:
    match = re.search(r'\b%s\s*=\s*"([^"]*)"' % re.escape(name), content)
    value = html.unescape(match.group(1)).strip() if match else ""
    return value or None


def strip_group_prefix(content: str) -> str:
    match = re.match(r"^[A-Za-z0-9_\-@.]{2,80}:\n", content)
    return content[match.end():] if match else content


def varint(buf: bytes, index: int) -> Tuple[int, int]:
    result = shift = 0
    while index < len(buf):
        byte = buf[index]
        index += 1
        result |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            return result, index
    raise ValueError("truncated varint")


def proto_fields(buf: bytes) -> List[Tuple[int, Any]]:
    out: List[Tuple[int, Any]] = []
    index = 0
    while index < len(buf):
        key, index = varint(buf, index)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, index = varint(buf, index)
        elif wire == 2:
            length, index = varint(buf, index)
            value = buf[index:index + length]
            index += length
        elif wire == 5:
            value, index = buf[index:index + 4], index + 4
        elif wire == 1:
            value, index = buf[index:index + 8], index + 8
        else:
            raise ValueError("unsupported wire type %d" % wire)
        out.append((field, value))
    return out


def room_members(ext_hex: Optional[str]) -> Dict[str, Optional[str]]:
    """chat_room.ext_buffer：顶层字段 1 为成员，成员字段 1 是账号、字段 2 是群昵称。"""
    members: Dict[str, Optional[str]] = {}
    if not ext_hex:
        return members
    try:
        for field, value in proto_fields(bytes.fromhex(ext_hex)):
            if field != 1 or not isinstance(value, bytes):
                continue
            sub = dict((f, v) for f, v in proto_fields(value) if isinstance(v, bytes))
            username = sub.get(1, b"").decode("utf-8", "replace").strip()
            if username:
                nick = sub.get(2, b"").decode("utf-8", "replace").strip() or None
                members[username] = nick
    except (ValueError, IndexError):
        return members
    return members


# ---------------------------------------------------------------------------
# Account and database layout
# ---------------------------------------------------------------------------

class Ctx:
    def __init__(self, args: argparse.Namespace) -> None:
        cli = resolve_cli(getattr(args, "wdb_cli", None))
        self.wdb = Wdb(cli, resolve_init(cli), getattr(args, "keys", None))
        status = self.wdb.status()
        account = pick_account(status, getattr(args, "account", None), bool(self.wdb.keys))
        self.account_id = str(account.get("id") or account.get("account"))
        self.wdb.account = self.account_id
        self.db_storage = Path(str(account.get("dbDir")))
        match = re.match(r"^(.+)_[0-9a-fA-F]{4}$", self.account_id)
        self.self_username = match.group(1) if match else None
        self.contact_db = self.db_storage / "contact" / "contact.db"
        self.session_db = self.db_storage / "session" / "session.db"
        self.index_db = self.db_storage / "message" / INDEX_DB
        self.key_coverage = {"databaseCount": account.get("databaseCount"), "keyCount": account.get("keyCount")}
        self.errors: List[Dict[str, Any]] = []
        self.unreadable: Dict[str, str] = {}
        self._contacts: Dict[str, Dict[str, Any]] = {}

    def message_dbs(self, biz: bool = False) -> List[Path]:
        pattern = re.compile(r"^%smessage_(\d+)\.db$" % ("biz_" if biz else ""))
        found = []
        folder = self.db_storage / "message"
        if folder.is_dir():
            for path in folder.iterdir():
                match = pattern.match(path.name)
                if match:
                    found.append((int(match.group(1)), path))
        return [path for _, path in sorted(found, reverse=True)]

    def sql(self, database: Path, query: str, stage: str, limit: int = 100000,
            missing_ok: bool = False) -> List[Dict[str, Any]]:
        if str(database) in self.unreadable:
            return []
        rows, errors = self.wdb.sql(database, query, limit)
        for error in errors:
            if missing_ok and is_missing_table(error):
                continue
            text = json.dumps(error, ensure_ascii=False).lower()
            if "not a database" in text or "file is encrypted" in text:
                self.mark_unreadable(database)
                continue
            self.errors.append({"stage": stage, "database": database.name, **{k: v for k, v in error.items() if k != "databasePath"}})
        return rows

    def mark_unreadable(self, database: Path) -> None:
        if str(database) in self.unreadable:
            return
        # 典型原因：微信新建了分库，而密钥清单还没有它的 key。只记一次，后续跳过。
        self.unreadable[str(database)] = "no-key-or-unreadable"
        self.errors.append({"stage": "coverage", "database": database.name,
                            "error": "数据库无法解密（多半是新分库还没有密钥）",
                            "fix": "用 lov-wdb-cli 的 wdb_init.py 重新 scan/capture 后再查"})

    def mark_uncovered(self, meta: Dict[str, Any]) -> bool:
        """chats 的 meta 已列出密钥清单没覆盖的库，据此标记读不到的消息分库；逐库探测每次都要复制约 1 GB。"""
        if "uncoveredDatabases" not in meta:
            return False
        for item in meta.get("uncoveredDatabases") or []:
            name = str(item.get("filename") or "") if isinstance(item, dict) else ""
            if re.fullmatch(r"(?:biz_)?message_\d+\.db", name):
                self.mark_unreadable(self.db_storage / "message" / name)
        return True

    def index_sql(self, query: str, limit: int) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
        """只读查询搜索索引；成功返回 (行, None)，失败返回 (None, 原因)。"""
        if not self.index_db.is_file():
            return None, "本机没有这个库"
        reason = None
        for _ in range(2):
            rows, errors = self.wdb.sql(self.index_db, query, limit)
            if not errors:
                return rows, None
            reason = index_failure(errors)
            # 微信一直在写索引，偶尔拿不到稳定副本，重试一次；其他错误重试也没用。
            if not any(e.get("stage") == "snapshot" and not e.get("errno") for e in errors):
                break
        return None, reason

    def probe_message_dbs(self) -> Dict[str, bool]:
        result = {}
        for database in self.message_dbs() + self.message_dbs(biz=True):
            self.sql(database, "SELECT count(*) AS n FROM sqlite_master", "probe")
            result[database.name] = str(database) not in self.unreadable
        return result

    def contacts(self, usernames: Iterable[str]) -> Dict[str, Dict[str, Any]]:
        wanted = sorted({u for u in usernames if u and u not in self._contacts})
        for part in chunks(wanted, 300):
            query = (
                "SELECT username, remark, nick_name, alias, local_type, chat_room_notify, delete_flag "
                "FROM contact WHERE username IN (%s)" % ",".join(sql_quote(u) for u in part)
            )
            for row in self.sql(self.contact_db, query, "contact-names"):
                self._contacts[str(row.get("username"))] = row
            for username in part:
                self._contacts.setdefault(username, {})
        return {u: self._contacts.get(u, {}) for u in usernames if u}

    def sessions(self, usernames: Optional[Sequence[str]] = None, limit: int = 200) -> List[Dict[str, Any]]:
        where = "is_hidden = 0"
        if usernames is not None:
            if not usernames:
                return []
            where = "username IN (%s)" % ",".join(sql_quote(u) for u in usernames)
        query = (
            "SELECT username, unread_count, draft, last_timestamp, sort_timestamp, summary, "
            "last_msg_sender, last_sender_display_name, last_msg_type, is_hidden FROM SessionTable "
            "WHERE %s ORDER BY sort_timestamp DESC LIMIT %d" % (where, limit)
        )
        return self.sql(self.session_db, query, "session", limit=limit)


def pick_account(status: Dict[str, Any], wanted: Optional[str], has_keys: bool) -> Dict[str, Any]:
    accounts = [a for a in status.get("accounts") or [] if isinstance(a, dict)]
    summary = [{"id": a.get("id"), "keyCount": a.get("keyCount"), "databaseCount": a.get("databaseCount")} for a in accounts]
    if wanted:
        matches = [a for a in accounts if wanted in str(a.get("id") or "")]
    else:
        matches = [a for a in accounts if (a.get("keyCount") or 0) > 0]
    if not matches:
        raise CoworkError(
            "account",
            "没有可用的微信账号密钥：先运行 lov-wdb-cli 的 wdb_init.py status / scan / capture 完成密钥准备。",
            accounts=summary,
        )
    if len(matches) > 1:
        raise CoworkError("account", "检测到多个可用账号，请用 --account 指定一个。", accounts=summary)
    account = matches[0]
    if not has_keys and not (account.get("keyCount") or 0):
        raise CoworkError("account", "该账号还没有密钥：先用 lov-wdb-cli 完成密钥准备。", accounts=summary)
    if not account.get("dbDir"):
        raise CoworkError("account", "status 没有给出该账号的数据目录。", accounts=summary)
    return account


# ---------------------------------------------------------------------------
# Names and kinds
# ---------------------------------------------------------------------------

def kind_of(username: str) -> str:
    lowered = username.lower()
    if lowered.endswith("@chatroom"):
        return "group"
    if lowered.startswith("gh_"):
        return "official"
    if lowered.endswith("@openim"):
        return "work-contact"
    if lowered in SYSTEM_SESSIONS or lowered.startswith("@") or lowered.startswith("brandse"):
        return "system"
    return "private"


def display_of(row: Dict[str, Any], username: str) -> str:
    for key in ("remark", "nick_name", "alias"):
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return username


def iso_from_unix(value: Any) -> Optional[str]:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if number > 10 ** 12:
        number //= 1000
    return dt.datetime.fromtimestamp(number).astimezone().isoformat(timespec="seconds")


def clip(text: Optional[str], size: int) -> str:
    value = re.sub(r"\s+", " ", text or "").strip()
    return value if len(value) <= size else value[: size - 1] + "…"


# ---------------------------------------------------------------------------
# resolve
# ---------------------------------------------------------------------------

def match_level(query: str, row: Dict[str, Any]) -> int:
    needle = query.strip().lower()
    values = [str(row.get(k) or "").strip().lower() for k in ("remark", "nickname", "alias", "username", "displayName")]
    values = [v for v in values if v]
    if needle in values:
        return 3
    if any(v.startswith(needle) for v in values):
        return 2
    if any(needle in v for v in values):
        return 1
    return 0


def resolve_target(ctx: Ctx, target: str, kind: str = "any", limit: int = 50) -> Dict[str, Any]:
    doc = ctx.wdb.run(["contacts", "--match", target, "--limit", str(limit), "--format", "json"])
    for error in (doc.get("meta") or {}).get("errors") or []:
        ctx.errors.append({"stage": "resolve", **{k: v for k, v in error.items() if k != "databasePath"}})
    merged: Dict[str, Dict[str, Any]] = {}
    for row in doc.get("data") or []:
        username = str(row.get("username") or "").strip()
        if not username:
            continue
        current = merged.get(username)
        primary = (row.get("source") or {}).get("tableName") == "contact"
        if current is None or (primary and not current.get("_primary")):
            merged[username] = dict(row, _primary=primary)
    # 原值本身可能就是完整账号（例如已删除的好友或旧账号），也作为候选。
    if target not in merged and re.fullmatch(r"[A-Za-z0-9_\-@.]{4,80}", target) and (
        target.endswith("@chatroom") or target.startswith("wxid_") or target.startswith("gh_")
    ):
        merged[target] = {"username": target, "displayName": target, "_primary": False, "_raw": True}
    sessions = {str(r.get("username")): r for r in ctx.sessions(list(merged.keys()))}
    candidates = []
    for username, row in merged.items():
        item_kind = kind_of(username)
        if kind != "any" and item_kind != kind and not (kind == "private" and item_kind == "work-contact"):
            continue
        session = sessions.get(username) or {}
        level = 3 if row.get("_raw") else match_level(target, row)
        candidates.append({
            "displayName": row.get("displayName") or username,
            "kind": item_kind,
            "username": username,
            "remark": row.get("remark"),
            "nickname": row.get("nickname"),
            "alias": row.get("alias"),
            "isMuted": row.get("isMuted"),
            "hasSession": bool(session),
            "unreadCount": session.get("unread_count"),
            "lastActiveAt": iso_from_unix(session.get("last_timestamp")),
            "match": {3: "exact", 2: "prefix", 1: "contains"}.get(level, "other"),
            "_level": level,
            "_ts": int(session.get("last_timestamp") or 0),
        })
    candidates.sort(key=lambda c: (c["_level"], c["hasSession"], c["_ts"]), reverse=True)
    status, chosen = "not_found", None
    if candidates:
        exact = [c for c in candidates if c["_level"] == 3]
        if len(exact) == 1:
            status, chosen = "resolved", exact[0]
        elif len(candidates) == 1:
            status, chosen = "resolved", candidates[0]
        else:
            status = "ambiguous"
    for item in candidates:
        item.pop("_level", None)
        item.pop("_ts", None)
    return {"status": status, "target": chosen, "candidates": candidates[:15], "candidateCount": len(candidates)}


# ---------------------------------------------------------------------------
# Search-index fallback（message_fts.db）
# ---------------------------------------------------------------------------

def scrub(text: str) -> str:
    """错误信息里的路径只留文件名，账号打码。"""
    text = re.sub(r"(?:~|/)[^\s\"']*/([^\s\"'/]+)", r"\1", text)
    return re.sub(r"wxid_[A-Za-z0-9_-]+", "wxid_***", text)


def index_failure(errors: Sequence[Dict[str, Any]]) -> str:
    text = json.dumps(list(errors), ensure_ascii=False)
    lowered = text.lower()
    if any(e.get("errno") == 28 for e in errors):
        return "磁盘空间不足，复制不了隔离副本（约 1 GB）"
    if "not a database" in lowered or "file is encrypted" in lowered or "密钥清单里没有" in text:
        return "没有可用的密钥"
    if "no such table" in lowered or "no such column" in lowered:
        return "表结构与预期不同"
    if any(e.get("stage") == "snapshot" for e in errors):
        return "一直在写入，没拿到稳定的副本"
    first = errors[0] if errors else {}
    return scrub(clip(str(first.get("error") or first.get("message") or "未知错误"), 160))


def index_union(columns: str, where: str) -> str:
    # 正文在 FTS5 的内容影子表里：c0 正文、c1 本地编号、c2 sort_seq、c3 local_type、c4 会话、
    # c5 发送者（c4、c5 都是 name2id 的 rowid）、c6 时间（秒）。直接查虚表要微信自带的分词器。
    return " UNION ALL ".join(
        "SELECT %s FROM message_fts_v4_%d_content WHERE %s" % (columns, shard, where)
        for shard in range(INDEX_SHARDS)
    )


def index_session_query(username: str, since: int, limit: int) -> str:
    return (
        "WITH s AS (SELECT rowid AS sid FROM name2id WHERE username = %s), m AS (%s) "
        "SELECT m.c1 AS lid, m.c2 AS seq, m.c3 AS lt, m.c6 AS ts, hex(m.c0) AS h, n.username AS sender "
        "FROM m LEFT JOIN name2id n ON n.rowid = m.c5 ORDER BY m.c6 DESC, m.c2 DESC LIMIT %d" % (
            sql_quote(username),
            index_union("c0, c1, c2, c3, c5, c6", "c4 = (SELECT sid FROM s) AND c6 >= %d" % since),
            limit,
        )
    )


def index_latest_query(usernames: Sequence[str], since: int) -> str:
    return (
        "WITH s AS (SELECT rowid AS sid, username FROM name2id WHERE username IN (%s)), m AS (%s), "
        "r AS (SELECT c4, c5, c6, row_number() OVER (PARTITION BY c4 ORDER BY c6 DESC, c2 DESC) AS k FROM m) "
        "SELECT s.username AS u, r.c6 AS ts, n.username AS sender FROM r JOIN s ON s.sid = r.c4 "
        "LEFT JOIN name2id n ON n.rowid = r.c5 WHERE r.k = 1" % (
            ",".join(sql_quote(u) for u in usernames),
            index_union("c2, c4, c5, c6", "c4 IN (SELECT sid FROM s) AND c6 >= %d" % since),
        )
    )


def index_text(value: Any) -> str:
    try:
        return bytes.fromhex(str(value or "")).decode("utf-8", "replace")
    except ValueError:
        return ""


def index_appmsg(app: int, title: str, des: str) -> str:
    """重建最小的 appmsg 载荷，让索引行与正常读到的卡片走同一套标签。"""
    def esc(value: str) -> str:
        return html.escape(value, quote=False)

    if app == 51:
        return ("<msg><appmsg><finderFeed><nickname>%s</nickname><desc>%s</desc></finderFeed>"
                "<type>51</type></appmsg></msg>" % (esc(title), esc(des)))
    return "<msg><appmsg><title>%s</title><des>%s</des><type>%d</type></appmsg></msg>" % (esc(title), esc(des), app)


def index_message(row: Dict[str, Any], self_username: Optional[str]) -> Dict[str, Any]:
    """一行搜索索引 → 与 lov-wdb-cli chats 同形的消息。"""
    local_type = int(row.get("lt") or 0)
    ts = int(row.get("ts") or 0)
    content = index_text(row.get("h"))
    # 卡片与位置的正文是“标题 \x08 说明”，文本消息没有分隔符。
    title, _, des = content.partition("\x08")
    title, des = title.strip(), des.strip()
    app = local_type >> 32 if local_type >> 32 and local_type & 0xFFFFFFFF == 49 else None
    sender = str(row.get("sender") or "") or None
    message: Dict[str, Any] = {
        "timestamp": iso_from_unix(ts),
        "timestampUnix": ts,
        "senderUsername": sender,
        "isOwn": (sender == self_username) if sender and self_username else None,
        "messageType": "unknown",
        "appType": app,
        "rawType": local_type,
        "text": title,
        "rawContent": "",
        "quoted": None,
        "origin": INDEX_SOURCE,
        "source": {"origin": INDEX_SOURCE, "localId": int(row.get("lid") or 0), "sortSeq": row.get("seq")},
    }
    if local_type == 1:
        message.update(messageType="text", text=content.rstrip("\x08"))
    elif app == 57:
        message["messageType"] = "quote"  # 只有回复的字，被引用的原话不在索引里
    elif app == 62:
        message["messageType"] = "pat"
    elif app is not None:
        message.update(messageType="app", rawContent=index_appmsg(app, title, des))
    elif local_type == 42:
        message.update(messageType="xml", rawContent='<msg nickname="%s" />' % html.escape(title))
    elif local_type == 48:
        # 位置：标题是地址、说明是地点名。
        message.update(messageType="xml", rawContent='<msg><location poiname="%s" label="%s" /></msg>' % (
            html.escape(des), html.escape(title)))
    else:
        message["text"] = " ".join(v for v in (title, des) if v)
    return message


def unix_of(message: Dict[str, Any]) -> int:
    value = message.get("timestampUnix")
    if isinstance(value, (int, float)) and value > 0:
        return int(value // 1000 if value > 10 ** 12 else value)
    stamp = parse_time(message.get("timestamp"))
    return int(stamp.timestamp()) if stamp else 0


def recover_from_index(ctx: Ctx, username: str, readable: Sequence[Dict[str, Any]], since: int, limit: int,
                       session_ts: int, from_start: bool) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """消息分库读不到时，从搜索索引补读这个会话 since 之后带文字的消息。

    from_start 表示补读从新分库的第一条开始（窗口里有读到的消息，或没有起始时间过滤），
    这时第一条之前的编号断档也能算出来。
    """
    info: Dict[str, Any] = {"status": "unavailable", "source": INDEX_SOURCE, "textOnly": True,
                            "since": iso_from_unix(since), "recoveredCount": 0, "hiddenCount": 0,
                            "hiddenTail": None, "truncated": False, "error": None}
    seen = {(unix_of(m), int((m.get("source") or {}).get("rowid") or 0)) for m in readable}
    fetch = limit + 1 + sum(1 for ts, _ in seen if ts >= since)
    rows, reason = ctx.index_sql(index_session_query(username, since, fetch), fetch)
    if rows is None:
        info["error"] = reason
        ctx.errors.append({"stage": "search-index", "error": reason})
        return [], info
    # 边界那一秒可能和读到的最后几条是同一条：按（时间, 本地编号）去重，索引的编号就是消息表的 rowid。
    fresh = [r for r in rows if (int(r.get("ts") or 0), int(r.get("lid") or 0)) not in seen]
    truncated = len(fresh) > limit
    recovered = [index_message(r, ctx.self_username) for r in fresh[:limit]]
    recovered.sort(key=lambda m: (m["timestampUnix"], int(m["source"].get("sortSeq") or 0)))
    # 每个分库里会话的本地编号从 1 连续递增，断档处就是索引没收的非文字消息。按时间往后，编号掉到
    # 当前段第一条以下就是进了下一个分库（编号重新计数），各段分开数；段内顺序乱一点不影响计数。
    segments: List[List[Dict[str, Any]]] = []
    for message in recovered:
        if not segments or message["source"]["localId"] < segments[-1][0]["source"]["localId"]:
            segments.append([])
        segments[-1].append(message)
    hidden = 0
    for number, segment in enumerate(segments):
        # 只有第一段、且补读从会话在该分库的第一条开始时，才数第一条之前缺的编号；后面各段宁可少算。
        previous: Optional[int] = 0 if number == 0 and from_start and not truncated else None
        for message in sorted(segment, key=lambda m: m["source"]["localId"]):
            local_id = message["source"]["localId"]
            message["hiddenBefore"] = max(local_id - previous - 1, 0) if previous is not None else 0
            hidden += message["hiddenBefore"]
            previous = local_id
    last = recovered[-1]["timestampUnix"] if recovered else since
    info.update(status="recovered" if recovered else "empty", recoveredCount=len(recovered), hiddenCount=hidden,
                hiddenTail=session_ts > last, truncated=truncated)
    return recovered, info


def index_latest(ctx: Ctx, sessions: Dict[str, int]) -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    """每个会话在搜索索引里最后一条带文字的消息；只取不早于该会话最后活动时间的行。"""
    rows, reason = ctx.index_sql(index_latest_query(sorted(sessions), min(sessions.values())), len(sessions) + 1)
    if rows is None:
        ctx.errors.append({"stage": "search-index", "error": reason})
        return {}, reason
    found = {}
    for row in rows:
        username, ts = str(row.get("u") or ""), int(row.get("ts") or 0)
        if username in sessions and ts >= sessions[username]:
            found[username] = {"ts": ts, "sender": row.get("sender")}
    return found, None


def unread_start(items: Sequence[Dict[str, Any]], unread: int, hidden_tail: bool) -> Optional[int]:
    """从末尾往前数 unread 条（看不到的非文字消息也算），返回第一条看得到的未读的下标。"""
    remaining = unread - (1 if hidden_tail else 0)
    if not unread or not items or remaining <= 0:
        return None
    for index in range(len(items) - 1, -1, -1):
        remaining -= 1 + int(items[index].get("hiddenBefore") or 0)
        if remaining <= 0:
            return index
    return 0


# ---------------------------------------------------------------------------
# inbox
# ---------------------------------------------------------------------------

def latest_senders(ctx: Ctx, usernames: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    """每个私聊最后一条非系统消息的发送者与时间。SessionTable 对私聊不记录发送者。"""
    tables = {table_for(u): u for u in usernames}
    best: Dict[str, Dict[str, Any]] = {}
    if not tables:
        return best
    for database in ctx.message_dbs():
        names_query = "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (%s)" % ",".join(
            sql_quote(t) for t in tables
        )
        present = [str(r.get("name")) for r in ctx.sql(database, names_query, "inbox-tables")]
        for part in chunks(present, 200):
            union = " UNION ALL ".join(
                "SELECT %s AS t, ts, sender FROM (SELECT m.create_time AS ts, n.user_name AS sender FROM \"%s\" m "
                "LEFT JOIN Name2Id n ON n.rowid = m.real_sender_id WHERE m.local_type != 10000 "
                "ORDER BY m.create_time DESC LIMIT 1)" % (sql_quote(t), t)
                for t in part
            )
            for row in ctx.sql(database, union, "inbox-last-sender"):
                table = str(row.get("t"))
                ts = int(row.get("ts") or 0)
                if table in tables and ts > int(best.get(tables[table], {}).get("ts") or 0):
                    best[tables[table]] = {"ts": ts, "sender": row.get("sender")}
    return best


def cmd_inbox(args: argparse.Namespace) -> Dict[str, Any]:
    ctx = Ctx(args)
    # priority 排序要先在较大的候选池里判断状态再截取，否则私聊会被刷屏的群挤出前 N 个。
    pool = args.limit if args.sort == "recent" else max(args.limit * 6, 120)
    rows = ctx.sessions(limit=max(pool * 3, 80))
    since_ts = None
    if args.since:
        since_ts = int(dt.datetime.fromisoformat(args.since).timestamp())
    picked = []
    for row in rows:
        username = str(row.get("username") or "")
        kind = kind_of(username)
        if kind == "system" or (kind == "official" and not args.include_official):
            continue
        if args.kind != "any" and kind != args.kind and not (args.kind == "private" and kind == "work-contact"):
            continue
        unread = int(row.get("unread_count") or 0)
        if args.unread and unread <= 0:
            continue
        if since_ts and int(row.get("last_timestamp") or 0) < since_ts:
            continue
        picked.append(row)
        if len(picked) >= pool:
            break
    names = ctx.contacts([str(r.get("username")) for r in picked])
    private = [str(r.get("username")) for r in picked if kind_of(str(r.get("username"))) in ("private", "work-contact")]
    last = latest_senders(ctx, private) if private and not args.no_last_sender else {}
    # 最新一条落在读不到的分库时，再看搜索索引里有没有这一条；只有带文字的消息在索引里。
    session_ts = {str(r.get("username")): int(r.get("last_timestamp") or 0) for r in picked}
    pending = {u: session_ts[u] for u in private if session_ts[u] > 0 and (
        u not in last or session_ts[u] - int(last[u].get("ts") or 0) > GAP_SECONDS)}
    index_used = bool(pending and ctx.unreadable and not args.no_last_sender)
    from_index, index_error = index_latest(ctx, pending) if index_used else ({}, None)
    items = []
    for row in picked:
        username = str(row.get("username"))
        kind = kind_of(username)
        contact = names.get(username) or {}
        unread = int(row.get("unread_count") or 0)
        notify = contact.get("chat_room_notify")
        last_from_me: Optional[bool] = None
        latest_source: Optional[str] = None
        if kind in ("private", "work-contact"):
            info = last.get(username)
            # 最新消息落在读不到的分库时，查到的“最后一条”其实是旧的，不能据此判断谁最后说话。
            stale = bool(info) and session_ts[username] - int(info.get("ts") or 0) > GAP_SECONDS
            if username in from_index:
                info, stale, latest_source = from_index[username], False, INDEX_SOURCE
            elif info and not stale:
                latest_source = DB_SOURCE
            if info and info.get("sender") and ctx.self_username and not stale:
                last_from_me = info["sender"] == ctx.self_username
        elif row.get("last_msg_sender") and ctx.self_username:
            last_from_me = str(row.get("last_msg_sender")) == ctx.self_username
        if kind in ("private", "work-contact"):
            state = {True: "replied", False: "awaiting-me", None: "unknown"}[last_from_me]
        else:
            state = "unread" if unread else "read"
        items.append({
            "displayName": display_of(contact, username),
            "kind": kind,
            "username": username,
            "state": state,
            "unreadCount": unread,
            "lastActiveAt": iso_from_unix(row.get("last_timestamp")),
            "lastFromMe": last_from_me,
            "lastSenderName": (row.get("last_sender_display_name") or None) if kind == "group" else None,
            "preview": clip(row.get("summary"), 60) or None,
            "hasDraft": bool(str(row.get("draft") or "").strip()),
            "isMuted": None if notify is None else int(notify) == 0,
            "latestMessageReadable": None if kind not in ("private", "work-contact") or args.no_last_sender
            else latest_source is not None,
            "latestSource": latest_source,
        })
    if args.sort == "priority":
        rank = {"awaiting-me": 0, "unread": 2, "unknown": 3, "replied": 4, "read": 5}
        items.sort(key=lambda i: (
            rank.get(i["state"], 9) + (1 if i["state"] == "unread" and i["isMuted"] else 0),
            -(dt.datetime.fromisoformat(i["lastActiveAt"]).timestamp() if i["lastActiveAt"] else 0),
        ))
    scanned = len(items)
    items = items[: args.limit]
    return {
        "schemaVersion": SCHEMA,
        "command": "inbox",
        "status": "ok",
        "data": items,
        "meta": {
            "count": len(items),
            "scannedSessions": scanned,
            "awaitingMe": sum(1 for i in items if i["state"] == "awaiting-me"),
            "unreadGroups": sum(1 for i in items if i["state"] == "unread"),
            "staleCount": sum(1 for i in items if i["latestMessageReadable"] is False),
            "searchIndex": None if not index_used else {
                "checked": len(pending), "resolved": len(from_index), "error": index_error},
            "errors": ctx.errors,
            "note": "awaiting-me 只表示私聊最后一条非系统消息来自对方；群聊是否需要我回应要看 context 的 @我 与未读。"
                    "latestSource=search-index 表示最新一条在读不到的分库里、由搜索索引补上（是带文字的消息）；"
                    "latestMessageReadable=false 表示最新一条读不到，索引里也没有（多半是图片、语音等），state 记为 unknown。",
        },
    }


# ---------------------------------------------------------------------------
# context
# ---------------------------------------------------------------------------

def message_body(message: Dict[str, Any], label_for) -> Tuple[str, Dict[str, Any]]:
    kind = message.get("messageType") or "unknown"
    text = message.get("text") or ""
    raw = strip_group_prefix(message.get("rawContent") or "")
    extra: Dict[str, Any] = {}
    try:
        raw_type = int(message.get("rawType"))
    except (TypeError, ValueError):
        raw_type = -1
    app_type = message.get("appType")
    if kind == "text":
        return text, extra
    if kind == "quote":
        quoted = message.get("quoted") or {}
        if not quoted:
            return "↩ 回复（被引用的原话看不到）：%s" % text, extra
        content = quoted.get("content") or ""
        if content.lstrip().startswith("<"):
            content = xml_value(content, "title") or xml_value(content, "desc") or "[卡片]"
        who = label_for(quoted.get("senderUsername"), quoted.get("senderName"))
        extra["quotedText"] = content
        return "↩ 回复 %s「%s」：%s" % (who, clip(content, 60), text), extra
    if kind == "system":
        return "[系统] " + text, extra
    if kind == "pat":
        return "[拍一拍] " + text, extra
    if kind == "app" or (app_type is not None and kind not in ("quote", "pat")):
        try:
            number = int(app_type)
        except (TypeError, ValueError):
            number = -1
        title = xml_value(raw, "title") or text
        desc = xml_value(raw, "des")
        if number == 51:
            nickname = xml_value(raw, "nickname")
            feed_desc = xml_value(raw, "desc")
            extra["finder"] = {"nickname": nickname, "desc": feed_desc}
            return "[视频号] %s%s" % (nickname or "", ("：" + clip(feed_desc, 80)) if feed_desc else ""), extra
        # 40 是大聊天记录入库时的类型：下载完后微信把同一行原地改成 19，搜索索引里的类型却停在 40。
        # 消息库里没见过仍是 40 的行，载荷没核对过，不给它起名。
        if number == 40 and message.get("origin") == INDEX_SOURCE:
            number = 19
        if number == 19:
            # 说明是前几条的预览，一行一条：全文进 context.json，transcript 里只显示开头。
            extra["record"] = {"title": title, "desc": xml_value_raw(raw, "des")}
        label = APP_LABELS.get(number, "卡片·%s" % number if number >= 0 else "卡片")
        url = xml_value(raw, "url")
        if url and number in (4, 5):
            extra["link"] = {"title": title, "desc": desc, "url": url}
        # 74 是文件传完之前的占位：传完后微信把同一行原地改成 6，搜索索引里的类型却停在 74。
        # 所以索引来的 74 就是文件；消息库里还是 74 的行没传完，载荷里没有可下载的附件。
        unfinished = number == 74 and message.get("origin") != INDEX_SOURCE
        if number in (6, 74) and not unfinished:
            extra["file"] = {"name": title, "bytes": xml_value(raw, "totallen")}
        if number in APP_FULL_TITLE:
            # 接龙的名单就在标题里，统计报名必须看全文。
            full = (xml_value_raw(raw, "title") or title or "").strip()
            return "[%s] %s" % (label, full), extra
        head = title if title and title != "null" else ""
        if number in (2000, 2001):
            head = re.sub(r"[。.]?\s*如需收钱.*$", "", desc or "") or head
            desc = None
        body = "[%s] %s" % (label, clip(head or desc, 120))
        if desc and head and number in APP_WITH_DESC:
            body += "｜" + clip(desc, 80)
        return body.rstrip() + ("（上传未完成）" if unfinished else ""), extra
    if raw_type in LOCAL_TYPE_LABELS:
        label = LOCAL_TYPE_LABELS[raw_type]
        detail = ""
        if raw_type == 48:
            poi = attr_value(raw, "poiname")
            place = attr_value(raw, "label")
            detail = " ".join(v for v in (poi, place) if v)
        elif raw_type == 42:
            detail = attr_value(raw, "nickname") or ""
        elif raw_type == 34:
            length = attr_value(raw, "voicelength")
            detail = "%d″" % round(int(length) / 1000) if length and length.isdigit() else ""
        elif raw_type == 50:
            detail = xml_value(raw, "msg") or ""
        return "[%s]%s" % (label, (" " + detail) if detail else ""), extra
    return "[%s] %s" % (kind, clip(text, 120)) if text else "[%s]" % kind, extra


def own_samples(ctx: Ctx, username: str, count: int) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    if count <= 0 or not ctx.self_username:
        return [], None
    table = table_for(username)
    gathered: List[Dict[str, Any]] = []
    dbs = ctx.message_dbs(biz=username.startswith("gh_")) or ctx.message_dbs()
    for database in dbs:
        query = (
            "SELECT m.rowid AS r, m.create_time AS ts, m.local_type AS lt, hex(m.message_content) AS h "
            "FROM \"%s\" m JOIN Name2Id n ON n.rowid = m.real_sender_id WHERE n.user_name = %s "
            "AND m.local_type IN (1, %d) ORDER BY m.create_time DESC LIMIT %d"
            % (table, sql_quote(ctx.self_username), QUOTE_LOCAL_TYPE, count)
        )
        for row in ctx.sql(database, query, "own-samples", missing_ok=True):
            gathered.append(row)
    gathered.sort(key=lambda r: int(r.get("ts") or 0), reverse=True)
    samples = []
    for row in gathered:
        content = hex_text(row.get("h"))
        if not content:
            continue
        content = strip_group_prefix(content)
        if int(row.get("lt") or 0) == QUOTE_LOCAL_TYPE:
            content = xml_value(content, "title") or ""
        content = content.strip()
        if not content or content.startswith("<"):
            continue
        samples.append({"time": iso_from_unix(row.get("ts")), "text": content})
        if len(samples) >= count:
            break
    latest = samples[0]["time"] if samples else None
    return samples, latest


def style_stats(samples: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    texts = [s["text"] for s in samples if s.get("text")]
    if not texts:
        return {"sampleCount": 0}
    lengths = [len(t) for t in texts]
    endings: Dict[str, int] = {}
    for t in texts:
        last = t.rstrip()[-1:]
        key = last if last in "。！？!?~～…," else ("表情" if BRACKET_EMOJI_RE.search(t[-6:]) or EMOJI_RE.match(last or " ") else "无标点")
        endings[key] = endings.get(key, 0) + 1
    total = len(texts)
    return {
        "sampleCount": total,
        "medianChars": int(statistics.median(lengths)),
        "maxChars": max(lengths),
        "multiLineShare": round(sum(1 for t in texts if "\n" in t) / total, 2),
        "emojiShare": round(sum(1 for t in texts if EMOJI_RE.search(t) or BRACKET_EMOJI_RE.search(t)) / total, 2),
        "endings": dict(sorted(endings.items(), key=lambda kv: -kv[1])[:5]),
    }


def mention_lists(ctx: Ctx, messages: Sequence[Dict[str, Any]]) -> Tuple[Dict[int, List[str]], str]:
    if zstd_available() == "none":
        return {}, "text"
    groups: Dict[Tuple[str, str], Dict[int, int]] = {}
    for index, message in enumerate(messages):
        source = message.get("source") or {}
        if message.get("isOwn") or not source.get("databasePath") or source.get("rowid") is None:
            continue
        key = (str(source["databasePath"]), str(source["tableName"]))
        groups.setdefault(key, {})[int(source["rowid"])] = index
    found: Dict[int, List[str]] = {}
    for (database, table), rowids in groups.items():
        for part in chunks(sorted(rowids), 500):
            query = 'SELECT rowid AS r, hex(source) AS h FROM "%s" WHERE rowid IN (%s)' % (
                table, ",".join(str(r) for r in part))
            for row in ctx.sql(Path(database), query, "mentions"):
                content = hex_text(row.get("h")) or ""
                match = re.search(r"<atuserlist>([\s\S]*?)</atuserlist>", content)
                if not match:
                    continue
                value = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", match.group(1))
                users = [u.strip() for u in value.split(",") if u.strip()]
                if users:
                    found[rowids[int(row["r"])]] = users
    return found, "atuserlist"


def locate_file(ctx: Ctx, name: Optional[str], size: Optional[str], when: Optional[str]) -> Dict[str, Any]:
    """收到的文件存在 <账号目录>/msg/file/<YYYY-MM>/，重名时追加 (1)、(2)；按字节数确认是哪一个。

    同名且大小相同的是同一个文件存了多份。大小不同、消息又没有字节数（来自搜索索引）时不选，
    把候选放进 candidateFiles。
    """
    result: Dict[str, Any] = {"name": name, "bytes": int(size) if size and str(size).isdigit() else None,
                              "localPath": None, "sizeMatches": False, "candidates": 0, "candidateFiles": []}
    root = ctx.db_storage.parent / "msg" / "file"
    if not name or not root.is_dir():
        return result
    name = os.path.basename(name)
    stem, ext = os.path.splitext(name)
    pattern = re.compile(r"^%s(?:\(\d+\))?%s$" % (re.escape(stem), re.escape(ext)))
    stamp = parse_time(when)
    months: List[Path] = []
    if stamp:
        first = stamp.replace(day=1)
        following = (first + dt.timedelta(days=32)).replace(day=1)
        months = [root / first.strftime("%Y-%m"), root / following.strftime("%Y-%m")]
    folders = [m for m in months if m.is_dir()]
    matches = [p for folder in folders for p in folder.iterdir() if pattern.match(p.name)]
    if not matches:
        matches = [p for folder in sorted(root.iterdir()) if folder.is_dir()
                   for p in folder.iterdir() if pattern.match(p.name)]
    stats = {p: p.stat() for p in matches}
    matches.sort(key=lambda p: (len(p.name), str(p)))  # 不带 (1) 的原名排前面
    exact = [p for p in matches if stats[p].st_size == result["bytes"]]
    # 对不上字节数（或没有字节数）时，本机只有一种大小的同名文件就是它，存了几份都一样。
    copies = exact or (matches if len({s.st_size for s in stats.values()}) == 1 else [])
    chosen = copies[0] if copies else None
    result.update({"localPath": str(chosen) if chosen else None, "sizeMatches": bool(exact),
                   "candidates": len(matches)})
    if not chosen and result["bytes"] is None:
        result["candidateFiles"] = [{"path": str(p), "bytes": stats[p].st_size,
                                     "modifiedAt": iso_from_unix(stats[p].st_mtime)} for p in matches]
    return result


def build_context(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    ctx = Ctx(args)
    if args.pick:
        resolved = resolve_target(ctx, args.pick, "any")
        target = next((c for c in resolved["candidates"] if c["username"] == args.pick), None)
        if target is None:
            target = {"displayName": args.pick, "kind": kind_of(args.pick), "username": args.pick}
    else:
        resolved = resolve_target(ctx, args.target, args.kind)
        if resolved["status"] != "resolved":
            code = 3 if resolved["status"] == "ambiguous" else 4
            return {
                "schemaVersion": SCHEMA,
                "command": "context",
                "status": resolved["status"],
                "candidates": resolved["candidates"],
                "candidateCount": resolved["candidateCount"],
                "hint": "让用户从候选里选一个，再用 --pick USERNAME 重跑；不要合并同名联系人。"
                if code == 3 else "没有匹配的联系人或群：换备注、昵称、群名关键词，或用 inbox 列出最近会话。",
                "errors": ctx.errors,
            }, code
        target = resolved["target"]
    username = target["username"]
    kind = target.get("kind") or kind_of(username)
    table = table_for(username)

    chat_args = ["chats", "--contact", table, "--limit", str(args.limit), "--format", "json"]
    if args.date:
        chat_args += ["--date", args.date]
    start = args.start
    if args.days:
        start = (dt.datetime.now().astimezone() - dt.timedelta(days=args.days)).isoformat(timespec="seconds")
    if start:
        chat_args += ["--from", start]
    if args.end:
        chat_args += ["--to", args.end]
    if args.query:
        chat_args += ["--query", args.query]
    doc = ctx.wdb.run(chat_args)
    meta = doc.get("meta") or {}
    for error in meta.get("errors") or []:
        ctx.errors.append({"stage": "chats", **{k: v for k, v in error.items() if k != "databasePath"}})
    uncovered_known = ctx.mark_uncovered(meta)
    messages = [m for m in doc.get("data") or [] if (m.get("source") or {}).get("tableName") == table]
    readable_end = messages[-1].get("timestamp") if messages else None
    truncated = len(messages) >= args.limit
    session = next((r for r in ctx.sessions([username]) if str(r.get("username")) == username), {})

    # 覆盖缺口：只在“取最新消息”的模式下比较会话最后活动时间与读到的最后一条；
    # 会话最后活动早于起始时间时窗口本来就该是空的。
    latest_mode = not (args.date or args.end or args.query)
    session_ts = int(session.get("last_timestamp") or 0)
    start_stamp = parse_time(start) if start else None
    start_ts = int(start_stamp.timestamp()) if start_stamp else 0
    readable_ts = unix_of(messages[-1]) if messages else 0
    gap = latest_mode and session_ts - readable_ts > GAP_SECONDS and session_ts >= start_ts
    recovery: Optional[Dict[str, Any]] = None
    if gap:
        if not ctx.unreadable and not uncovered_known:
            ctx.probe_message_dbs()
        recovered, recovery = recover_from_index(
            ctx, username, messages, readable_ts if messages else start_ts, args.limit, session_ts,
            from_start=bool(messages) or not start_ts)
        messages = messages + recovered
        if len(messages) > args.limit:
            messages = messages[-args.limit:]
            truncated = True

    # 群信息与发言人姓名
    members: Dict[str, Optional[str]] = {}
    group: Dict[str, Any] = {}
    if kind == "group":
        rows = ctx.sql(ctx.contact_db, "SELECT owner, hex(ext_buffer) AS h FROM chat_room WHERE username = %s" % sql_quote(username), "group")
        if rows:
            members = room_members(rows[0].get("h"))
            group["owner"] = rows[0].get("owner")
        detail = ctx.sql(
            ctx.contact_db,
            "SELECT announcement_ AS a, announcement_editor_ AS e, announcement_publish_time_ AS t "
            "FROM chat_room_info_detail WHERE username_ = %s" % sql_quote(username),
            "group-announcement",
        )
        if detail and str(detail[0].get("a") or "").strip():
            group["announcement"] = str(detail[0]["a"]).strip()
            group["announcementAt"] = iso_from_unix(detail[0].get("t"))
        group["memberCount"] = len(members) or None
    quoted_names: Dict[str, str] = {}
    senders = set()
    for message in messages:
        if message.get("senderUsername"):
            senders.add(str(message["senderUsername"]))
        quoted = message.get("quoted") or {}
        if quoted.get("senderUsername"):
            senders.add(str(quoted["senderUsername"]))
            if quoted.get("senderName"):
                quoted_names.setdefault(str(quoted["senderUsername"]), str(quoted["senderName"]))
    lookup = set(senders) | {username}
    if ctx.self_username:
        lookup.add(ctx.self_username)
    rows = ctx.contacts(sorted(lookup))
    people: Dict[str, Dict[str, Any]] = {}
    for user in sorted(lookup):
        row = rows.get(user) or {}
        remark = str(row.get("remark") or "").strip() or None
        nick = str(row.get("nick_name") or "").strip() or None
        group_nick = members.get(user)
        label = remark or group_nick or nick or quoted_names.get(user) or str(row.get("alias") or "").strip() or user
        people[user] = {
            "label": label,
            "remark": remark,
            "nickname": nick,
            "groupNickname": group_nick,
            "atName": group_nick or nick or quoted_names.get(user) or label,
        }
    seen: Dict[str, str] = {}
    for user, info in sorted(people.items(), key=lambda kv: kv[0]):
        if user == ctx.self_username:
            continue
        other = seen.get(info["label"])
        if other and other != user:
            info["label"] = "%s（%s）" % (info["label"], user[-4:])
        else:
            seen[info["label"]] = user
    self_info = people.get(ctx.self_username or "", {})
    target_row = rows.get(username) or {}
    target_name = target.get("displayName") or display_of(target_row, username)

    def label_for(user: Optional[str], fallback: Optional[str] = None) -> str:
        if user and user == ctx.self_username:
            return "我"
        if user and user in people:
            return people[user]["label"]
        if fallback:
            return fallback
        if kind != "group":
            return target_name
        return user or "未知"

    # @ 提及：搜索索引没有消息的 source，补回的行只能按文字匹配。
    at_lists, mention_method = ({}, "none")
    if kind == "group" and messages:
        if any(m.get("origin") != INDEX_SOURCE for m in messages):
            at_lists, mention_method = mention_lists(ctx, messages)
        if any(m.get("origin") == INDEX_SOURCE for m in messages):
            mention_method = "atuserlist+text" if mention_method == "atuserlist" else "text"
    self_names = [n for n in {self_info.get("nickname"), self_info.get("groupNickname"), self_info.get("remark"), *(args.self_name or [])} if n]

    items: List[Dict[str, Any]] = []
    for index, message in enumerate(messages):
        body, extra = message_body(message, label_for)
        own = message.get("isOwn")
        is_system = message.get("messageType") == "system"
        sender = message.get("senderUsername")
        speaker = "系统" if is_system else ("我" if own else label_for(sender))
        if kind != "group" and not is_system and own is False:
            speaker = target_name
        at_users = at_lists.get(index, [])
        text = message.get("text") or ""
        mentions_me = bool(ctx.self_username and ctx.self_username in at_users) or (
            not own and any(("@" + name) in text for name in self_names)
        )
        at_all = "notify@all" in at_users or (not own and "@所有人" in text)
        quoted = message.get("quoted") or {}
        file_info = None
        if extra.get("file"):
            file_info = locate_file(ctx, extra["file"].get("name"), extra["file"].get("bytes"), message.get("timestamp"))
            if file_info["localPath"]:
                body += "（本机可读）"
            elif file_info["candidateFiles"]:
                body += "（本机有 %d 个同名文件，大小不同）" % len(file_info["candidateFiles"])
            else:
                body += "（未下载到本机）"
        items.append({
            "id": "m%d" % (index + 1),
            "time": message.get("timestamp"),
            "speaker": speaker,
            "senderId": None if is_system else (ctx.self_username if own else sender or (username if kind != "group" else None)),
            "isOwn": own,
            "type": message.get("messageType"),
            "appType": message.get("appType"),
            "text": text,
            "display": body,
            "quoted": None if not quoted else {
                "speaker": label_for(quoted.get("senderUsername"), quoted.get("senderName")),
                "text": extra.get("quotedText") or quoted.get("content"),
                "time": quoted.get("createTime"),
            },
            "link": extra.get("link"),
            "record": extra.get("record"),
            "file": file_info,
            "finder": extra.get("finder"),
            "mentionsMe": mentions_me,
            "atAll": at_all,
            "origin": message.get("origin") or DB_SOURCE,
            "hiddenBefore": int(message.get("hiddenBefore") or 0),
            "source": message.get("source"),
        })

    samples, latest_own = own_samples(ctx, username, args.style_samples)
    if args.style_samples > 0:
        # 新分库里我的发言只在搜索索引里，并进说话样本，样本才是最近的语气。
        fresh = [{"time": m["time"], "text": m["text"]} for m in items
                 if m["origin"] == INDEX_SOURCE and m["isOwn"] is True and m["type"] in ("text", "quote")
                 and m["text"].strip()]
        if fresh:
            samples = sorted(fresh + samples, key=lambda s: time_key(s["time"]), reverse=True)[: args.style_samples]
            latest_own = samples[0]["time"]
    own_indexes = [i for i, m in enumerate(items) if m["isOwn"] is True]
    last_own = own_indexes[-1] if own_indexes else None
    after_last_own = [m for m in (items[last_own + 1:] if last_own is not None else items) if m["isOwn"] is False]
    unread = int(session.get("unread_count") or 0)
    hidden_tail = bool(recovery and recovery.get("hiddenTail"))
    unread_index = unread_start(items, unread, hidden_tail)
    hidden_total = sum(m["hiddenBefore"] for m in items) + (1 if hidden_tail else 0)
    participants: Dict[str, int] = {}
    for m in items:
        if m["isOwn"] is False and m["speaker"] != "系统":
            participants[m["speaker"]] = participants.get(m["speaker"], 0) + 1
    by_label = {info["label"]: user for user, info in people.items()}
    participant_list = [
        {"name": name, "count": count, "atName": people.get(by_label.get(name, ""), {}).get("atName")}
        for name, count in sorted(participants.items(), key=lambda kv: -kv[1])[:20]
    ]
    window = {
        "start": items[0]["time"] if items else None,
        "end": items[-1]["time"] if items else None,
        "count": len(items),
        "limit": args.limit,
        "truncated": truncated,
        "from": start or args.date,
        "to": args.end,
        "query": args.query,
    }
    signals = {
        "unreadCount": unread,
        "unreadCoveredByWindow": None if not unread else unread <= len(items) + hidden_total,
        # 补回的最后一条之后还有看不到的消息时，数不出未读从哪条开始，最后一条也不知道是谁发的。
        "unreadStartId": items[unread_index]["id"] if unread_index is not None and not hidden_tail else None,
        "lastOwnId": items[last_own]["id"] if last_own is not None else None,
        "lastOwnAt": items[last_own]["time"] if last_own is not None else latest_own,
        "lastOwnInWindow": last_own is not None,
        "othersAfterLastOwn": len(after_last_own),
        "lastMessageFromMe": items[-1]["isOwn"] if items and not hidden_tail else None,
        "mentionsMe": [m["id"] for m in items if m["mentionsMe"]],
        "atAll": [m["id"] for m in items if m["atAll"]],
        "mentionMethod": mention_method if kind == "group" else None,
        "coverageGap": None,
    }
    if recovery is not None:
        index_ids = [m["id"] for m in items if m["origin"] == INDEX_SOURCE]
        recovery.update(
            firstId=index_ids[0] if index_ids else None,
            lastId=index_ids[-1] if index_ids else None,
            hiddenAfterLastOwn=sum(m["hiddenBefore"] for m in items[(last_own + 1 if last_own is not None else 0):]),
        )
        signals["coverageGap"] = {
            "sessionLastActiveAt": iso_from_unix(session_ts),
            "windowEnd": readable_end,
            "unreadableDatabases": sorted(Path(p).name for p in ctx.unreadable),
            "recovery": recovery,
        }
        if recovery["status"] == "unavailable":
            # 搜索索引也读不到：最新的消息完全看不到，“我最后发言之后”与“未读起点”都不可信。
            signals["othersAfterLastOwn"] = None
            signals["unreadStartId"] = None
            signals["lastMessageFromMe"] = None
    draft = str(session.get("draft") or "").strip()
    pack = {
        "schemaVersion": SCHEMA,
        "command": "context",
        "generatedAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "target": {
            "displayName": target_name,
            "kind": kind,
            "username": username,
            "remark": target.get("remark"),
            "nickname": target.get("nickname"),
            "isMuted": target.get("isMuted"),
            **group,
        },
        "self": {
            "label": "我",
            "nickname": self_info.get("nickname"),
            "groupNickname": self_info.get("groupNickname"),
            "mentionNames": self_names,
        },
        "window": window,
        "session": {"unreadCount": unread, "hasDraft": bool(draft), "draft": draft or None,
                    "lastActiveAt": iso_from_unix(session.get("last_timestamp")),
                    "lastPreview": str(session.get("summary") or "").strip() or None,
                    "lastPreviewSender": str(session.get("last_sender_display_name") or "").strip() or None},
        "signals": signals,
        "participants": participant_list,
        "ownStyle": dict(style_stats(samples), samples=samples),
        "messages": items,
        "errors": ctx.errors,
    }
    return pack, 0


def render_transcript(pack: Dict[str, Any]) -> str:
    target, window, signals = pack["target"], pack["window"], pack["signals"]
    style = pack["ownStyle"]
    kind_label = {"group": "群聊", "private": "私聊", "work-contact": "企业微信私聊", "official": "公众号"}.get(target["kind"], target["kind"])
    lines = ["# 微信会话：%s" % target["displayName"], ""]
    gap = signals.get("coverageGap")
    recovery = (gap or {}).get("recovery") or {}
    status = recovery.get("status")
    if gap:
        missing = ("读不到的库：%s。" % "、".join(gap["unreadableDatabases"])) if gap["unreadableDatabases"] else ""
        head = "> ⚠ 最新消息不在能解密的消息库里：会话最后活动 %s，%s。%s" % (
            short_time(gap["sessionLastActiveAt"]),
            ("消息库只读到 %s" % short_time(gap["windowEnd"])) if gap["windowEnd"] else "消息库里没读到这个会话的消息",
            missing)
        if status == "recovered":
            hidden = recovery.get("hiddenCount") or 0
            lines += [head, "> 已从搜索索引补回%s %d 条（%s–%s），只有文字：图片、视频、语音、表情、系统消息不在索引里，%s；"
                      "引用回复只有回复的字、没有被引用的原话，卡片只有标题和说明。" % (
                          "之后的" if gap["windowEnd"] else "", recovery["recoveredCount"],
                          recovery.get("firstId"), recovery.get("lastId"),
                          "按编号断档能确认 %d 条看不到" % hidden if hidden else "编号没有断档")]
            if recovery.get("truncated"):
                lines.append("> 搜索索引里这段时间的消息多于 --limit，只补了最新 %d 条，更早的没补。" % recovery["recoveredCount"])
            if recovery.get("hiddenTail"):
                lines.append("> 补回的最后一条之后，会话里还有更新的消息（非文字），看不到内容，也不知道是谁发的。")
        elif status == "empty":
            lines.append(head + "搜索索引里这之后也没有这个会话的文字消息：之后的多半是图片、语音、表情或系统消息等，"
                         "看不到内容，也不知道是谁发的。")
        else:
            lines.append(head + "下面的内容停在这个时间点，不能据此判断现在谁在等谁回复。%s" % (
                ("搜索索引也读不到（%s）。" % recovery["error"]) if recovery.get("error") else ""))
        preview = pack["session"].get("lastPreview")
        if preview and (status != "recovered" or recovery.get("hiddenTail")):
            who = pack["session"].get("lastPreviewSender")
            lines.append("> 会话列表里最新一条的预览（只有这一条，可能被截断）：%s「%s」" % (
                (who + "：") if who else "", clip(preview, 200)))
        lines.append("")
    detail = kind_label
    if target.get("memberCount"):
        detail += "，%d 人" % target["memberCount"]
    if target.get("isMuted") and target["kind"] == "group":
        detail += "，已免打扰"
    lines.append("- 类型：" + detail)
    own_count = sum(1 for m in pack["messages"] if m["isOwn"] is True)
    lines.append("- 我：本窗口发言 %d 条；最近一次发言 %s" % (own_count, short_time(signals.get("lastOwnAt")) or "未知"))
    from_index = sum(1 for m in pack["messages"] if m.get("origin") == INDEX_SOURCE)
    lines.append("- 窗口：%s → %s，共 %d 条%s%s" % (
        short_time(window["start"]) or "-", short_time(window["end"]) or "-", window["count"],
        "（其中 %d 条来自搜索索引，仅文字）" % from_index if from_index else "",
        "；更早的消息未取" if window["truncated"] else ""))
    if window.get("query"):
        lines.append("- 关键词过滤：%s（只含命中消息，不是完整上下文）" % window["query"])
    if signals["unreadCount"]:
        cover = "" if signals["unreadCoveredByWindow"] else "（超过窗口，只看得到最新 %d 条）" % window["count"]
        lines.append("- 未读：%d 条%s" % (signals["unreadCount"], cover))
    if signals["othersAfterLastOwn"] is None:
        lines.append("- 我最后发言之后，别人又发了：无法判断（最新消息没读到）")
    else:
        unseen = int(recovery.get("hiddenAfterLastOwn") or 0) + (1 if recovery.get("hiddenTail") else 0)
        lines.append("- 我最后发言之后，别人又发了：%d 条%s" % (
            signals["othersAfterLastOwn"],
            "（另有%s %d 条非文字消息看不到，不知道是谁发的）" % ("至少" if recovery.get("hiddenTail") else "", unseen)
            if unseen else ""))
    if target["kind"] == "group":
        lines.append("- @我：%s；@所有人：%s" % (", ".join(signals["mentionsMe"]) or "无", ", ".join(signals["atAll"]) or "无"))
    if pack["session"]["hasDraft"]:
        lines.append("- 输入框里有未发送的草稿：%s" % clip(pack["session"]["draft"], 120))
    if target.get("announcement"):
        lines.append("- 群公告（%s）：%s" % (short_time(target.get("announcementAt")) or "时间未知", clip(target["announcement"], 300)))
    lines += ["", "## 消息", ""]
    day = None
    index_started = False
    for index, message in enumerate(pack["messages"]):
        stamp = parse_time(message["time"])
        if stamp and stamp.date() != day:
            day = stamp.date()
            lines += ["", "### %s 周%s" % (day.isoformat(), WEEKDAYS[day.weekday()]), ""]
        if message.get("origin") == INDEX_SOURCE and not index_started:
            index_started = True
            lines.append("—— 以下来自搜索索引，仅文字 ——")
        if message.get("hiddenBefore"):
            lines.append("（这里有 %d 条非文字消息看不到）" % message["hiddenBefore"])
        if signals.get("unreadStartId") == message["id"]:
            lines.append("—— 以下为未读 ——")
        flags = ""
        if message["mentionsMe"]:
            flags += " ★@我"
        if message["atAll"]:
            flags += " ★@所有人"
        body = message["display"] or ""
        if len(body) > TEXT_LIMIT:
            body = body[:TEXT_LIMIT] + "…（全文见 context.json 的 %s）" % message["id"]
        body = "\n    ".join(line.rstrip() for line in body.splitlines() if line.strip())
        lines.append("%s %s %s%s：%s" % (message["id"], stamp.strftime("%H:%M") if stamp else "--:--",
                                         message["speaker"], flags, body))
        if signals.get("lastOwnId") == message["id"] and index < len(pack["messages"]) - 1:
            lines.append("—— 以上是我最后一次发言 ——")
    if status in ("recovered", "empty") and recovery.get("hiddenTail"):
        lines.append("（之后还有消息，非文字，看不到）")
    files = [m for m in pack["messages"] if m.get("file")]
    if files:
        lines += ["", "## 会话里的文件", ""]
        for m in files:
            info = m["file"]
            # 本机路径含账号目录名，只放在 context.json 与命令输出的 attachments 里。
            if info["localPath"]:
                where = "本机可读（路径见 attachments / context.json 的 %s.file.localPath）%s" % (
                    m["id"], "，字节数一致" if info.get("sizeMatches") else "")
            elif info["candidateFiles"]:
                where = ("本机有 %d 个同名文件，大小不同，这条消息没有字节数可核对，分不出是哪一个"
                         "（候选见 attachments / context.json 的 %s.file.candidateFiles）" % (
                             len(info["candidateFiles"]), m["id"]))
            else:
                where = "未下载到本机（请用户在微信里点开下载后重跑）"
            lines.append("- %s %s（%s 发送）：%s" % (m["id"], info.get("name"), m["speaker"], where))
    if pack["participants"]:
        lines += ["", "## 发言人（本窗口，不含我）", ""]
        for p in pack["participants"]:
            at = "，@ 时写 @%s" % p["atName"] if (
                target["kind"] == "group" and p.get("atName") and p["atName"] != p["name"]) else ""
            lines.append("- %s：%d 条%s" % (p["name"], p["count"], at))
    lines += ["", "## 我在这个会话里的说话样本（新→旧）", ""]
    if style.get("sampleCount"):
        lines.append("中位长度 %s 字；带表情 %s；结尾习惯 %s" % (
            style["medianChars"], percent(style["emojiShare"]),
            "、".join("%s %d" % kv for kv in style["endings"].items())))
        lines.append("")
        for sample in style["samples"]:
            lines.append("- [%s] %s" % (short_time(sample["time"]), sample["text"].replace("\n", " ⏎ ")))
    else:
        lines.append("没有取到我的文字发言；起草回复时按用户 Profile 的 reply_style，或先问用户想要的语气。")
    if pack["errors"]:
        lines += ["", "## 未覆盖的数据", ""]
        for error in pack["errors"][:10]:
            lines.append("- %s：%s" % (error.get("stage"), clip(json.dumps(error, ensure_ascii=False), 200)))
    return "\n".join(lines).rstrip() + "\n"


def parse_time(value: Optional[str]) -> Optional[dt.datetime]:
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value)
    except ValueError:
        return None


def short_time(value: Optional[str]) -> Optional[str]:
    stamp = parse_time(value)
    return stamp.strftime("%Y-%m-%d %H:%M") if stamp else None


def time_key(value: Optional[str]) -> float:
    stamp = parse_time(value)
    return stamp.timestamp() if stamp else 0.0


def percent(value: Any) -> str:
    try:
        return "%d%%" % round(float(value) * 100)
    except (TypeError, ValueError):
        return "-"


def prepare_out(path: Optional[str]) -> Path:
    if path:
        out = Path(path).expanduser()
        out.mkdir(parents=True, exist_ok=True)
    else:
        out = Path(tempfile.mkdtemp(prefix="lov-wdb-cowork-"))
    os.chmod(out, 0o700)
    (out / MARKER).write_text(SCHEMA + "\n", encoding="utf-8")
    return out


def write_private(path: Path, content: str) -> None:
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)


def cmd_context(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    if not args.target and not args.pick:
        raise CoworkError("args", "context 需要 --target 或 --pick")
    pack, code = build_context(args)
    if code:
        return pack, code
    out = prepare_out(args.out)
    transcript = out / "transcript.md"
    context_path = out / "context.json"
    write_private(transcript, render_transcript(pack))
    write_private(context_path, json.dumps(pack, ensure_ascii=False, indent=2) + "\n")
    hints = []
    signals, window = pack["signals"], pack["window"]
    gap = signals.get("coverageGap")
    recovery = (gap or {}).get("recovery") or {}
    from_index = sum(1 for m in pack["messages"] if m["origin"] == INDEX_SOURCE)
    if gap and recovery.get("status") == "recovered":
        hidden = recovery.get("hiddenCount") or 0
        hints.append("最新分库（%s）读不到，已从搜索索引补回 %d 条（%s–%s），只有文字%s。交付时写明这段只有文字，"
                     "涉及图片、语音内容的判断写“看不到”；文件按文件名在本机找到的可以读（attachments 的 localPath，"
                     "没核对字节数）。只有用户需要看不到的内容时，才建议用 lov-wdb-cli "
                     "重新抓密钥（要退出微信、重新扫码登录）。" % (
                         "、".join(gap["unreadableDatabases"]) or "新分库", recovery["recoveredCount"],
                         recovery.get("firstId"), recovery.get("lastId"),
                         "，另有 %d 条非文字消息看不到" % hidden if hidden else ""))
        if recovery.get("hiddenTail"):
            hints.append("补回的最后一条之后还有非文字消息，看不到内容也不知道是谁发的：lastMessageFromMe 与未读起点为 null，"
                         "不要断言现在谁在等谁。")
        if recovery.get("truncated"):
            hints.append("搜索索引里这段时间的消息多于 --limit，只补了最新 %d 条：需要更早的加大 --limit。" % recovery["recoveredCount"])
    elif gap and recovery.get("status") == "empty":
        hints.append("最新分库读不到，搜索索引里 %s 之后也没有这个会话的文字消息：之后多半是图片、语音、表情或系统消息等，"
                     "看不到内容和发送人。先告诉用户这一点，再基于读到的部分工作。" % (short_time(gap["windowEnd"]) or "窗口开始"))
    elif gap:
        hints.append("最新消息没读到（会话最后活动 %s，窗口止于 %s）：先告诉用户结果是旧的，"
                     "并建议用 lov-wdb-cli 重新准备密钥；不要据此起草“现在”的回复。%s" % (
                         short_time(gap["sessionLastActiveAt"]), short_time(gap["windowEnd"]) or "无",
                         ("搜索索引也读不到（%s）。" % recovery["error"]) if recovery.get("error") else ""))
    snapshots = [e for e in pack["errors"] if e.get("stage") == "snapshot"]
    if snapshots:
        full = any(e.get("errno") == 28 for e in snapshots)
        hints.append("有 %d 个库没能复制隔离副本%s，其中若有消息分库，它的消息就没读到（可能被搜索索引补成了只有文字）：%s" % (
            len(snapshots), "（磁盘空间不足）" if full else "",
            "清理出磁盘空间后重跑 context 结果才完整。" if full else "稍后重跑 context。"))
    if not window["count"]:
        hints.append("窗口内没有消息：放宽 --days / --from，或确认选对了会话。")
    if signals["unreadCount"] and not signals["unreadCoveredByWindow"]:
        hints.append("未读多于窗口：总结时说明只覆盖最新 %d 条，或加大 --limit / 指定 --from。" % window["count"])
    if not signals["lastOwnInWindow"]:
        hints.append("窗口内没有我的发言；最近一次发言：%s。" % (short_time(signals["lastOwnAt"]) or "未取到"))
    if pack["ownStyle"].get("sampleCount", 0) < 5:
        hints.append("我的说话样本少于 5 条：回复语气以 Profile 的 reply_style 或用户说明为准。")
    if pack["target"]["kind"] == "group" and from_index:
        hints.append("来自搜索索引的消息没有 @ 列表，@我 只按文字（@名字）匹配，可能漏掉改过群昵称的提及。")
    elif pack["target"]["kind"] == "group" and signals.get("mentionMethod") == "text":
        hints.append("没有 zstd 解码能力，@我 只按文字匹配，可能漏掉改过群昵称的提及。")
    return {
        "schemaVersion": SCHEMA,
        "command": "context",
        "status": "ok",
        "target": {k: pack["target"].get(k) for k in ("displayName", "kind", "memberCount", "isMuted")},
        "window": window,
        "signals": signals,
        "ownStyle": {k: v for k, v in pack["ownStyle"].items() if k != "samples"},
        "attachments": [{"id": m["id"], "name": m["file"]["name"], "localPath": m["file"]["localPath"],
                         "candidateFiles": m["file"]["candidateFiles"]}
                        for m in pack["messages"] if m.get("file")],
        "files": {"dir": str(out), "transcript": str(transcript), "context": str(context_path)},
        "hints": hints,
        "errors": pack["errors"],
    }, 0


# ---------------------------------------------------------------------------
# record：聊天记录卡片里的消息
# ---------------------------------------------------------------------------

def _keep_valid_ref(match: "re.Match[str]") -> str:
    code = int(match.group(1), 16) if match.group(1) else int(match.group(2))
    valid = code in (0x9, 0xA, 0xD) or 0x20 <= code <= 0xD7FF or 0xE000 <= code <= 0xFFFD or 0x10000 <= code <= 0x10FFFF
    return match.group(0) if valid else ""


def parse_record_xml(text: str, what: str) -> ET.Element:
    """解析微信的消息或收藏 XML。只动 CDATA 之外的标记，CDATA 里是别人写的原话。

    微信有时把 <?xml …?> 声明写在 <msg> 里面，个别正文带 XML 不允许的字符引用，原样解析都会报错。
    """
    parts = XML_CDATA_RE.split(text)
    for index in range(0, len(parts), 2):
        if re.search(r"<!(?:DOCTYPE|ENTITY)", parts[index]):
            raise CoworkError("record-parse", "%s里有 DTD 声明，拒绝解析。" % what)
        parts[index] = XML_CHAR_REF_RE.sub(_keep_valid_ref, XML_DECL_RE.sub("", parts[index]))
    try:
        return ET.fromstring("".join(parts).strip())
    except ET.ParseError as exc:
        raise CoworkError("record-parse", "%s的 XML 解析失败。" % what, detail=str(exc)) from exc


def first_text(node: ET.Element, *paths: str) -> Optional[str]:
    for path in paths:
        value = (node.findtext(path) or "").strip()
        if value:
            return value
    return None


def squash(text: Optional[str]) -> str:
    return re.sub(r"\s+", "", text or "")


def record_clean(value: Optional[str], tally: Dict[str, Any]) -> Optional[str]:
    """成品里的每个字符串都过这一道：发言人自己写的字里出现账号、头像或媒体地址、本机路径时换成占位。"""
    text = (value or "").strip()
    if not text:
        return None
    hits = 0

    def url(match: "re.Match[str]") -> str:
        nonlocal hits
        if not RECORD_FORBIDDEN_RE.search(match.group(0)):
            return match.group(0)
        hits += 1
        return "[地址已隐去]"

    text = RECORD_URL_RE.sub(url, text)
    for pattern, placeholder in RECORD_REDACTIONS:
        text, count = pattern.subn(placeholder, text)
        hits += count
    tally["redacted"] += hits
    return text


def record_url(value: Optional[str], tally: Dict[str, Any]) -> Optional[str]:
    """链接地址：只收 http(s)；去掉带登录态的参数；两次 URL 解码后仍有账号类内容的不输出。"""
    url = (value or "").strip()
    if not re.fullmatch(r"https?://[^\s<>\"']+", url, re.I):
        return None
    url, stripped = URL_SECRET_PARAM_RE.subn("", url)
    url = re.sub(r"[?&](?=#|$)", "", url)
    if RECORD_FORBIDDEN_RE.search(url) or RECORD_FORBIDDEN_RE.search(unquote(unquote(url))):
        tally["droppedUrls"] += 1
        return None
    tally["strippedParams"] += stripped
    return url


def record_link(node: ET.Element, title: Optional[str], desc: Optional[str], source: Optional[str],
                wechat_only: bool, tally: Dict[str, Any]) -> Dict[str, Any]:
    # 地址字段两边叫法不同，同一条里有几个时内容相同，取第一个。
    url = record_url(first_text(node, "weburlitem/clean_url", "link", "weburlitem/link", "stream_weburl",
                                "streamweburl", "weburlitem/url"), tally)
    shared: List[str] = []
    if url:
        try:
            keys = {key for key, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)}
        except ValueError:
            keys = set()
        shared = [name for name in URL_SHARE_PARAMS if name in keys]
        tally["links"] += 1
        tally["sharedLinks"] += bool(shared)
        tally["wechatOnlyLinks"] += wechat_only
    return {"title": record_clean(title, tally), "desc": record_clean(desc, tally),
            "source": record_clean(source, tally), "url": url, "wechatOnly": bool(url) and wechat_only,
            "shareParams": shared}


def record_number(node: ET.Element, *paths: str) -> Optional[int]:
    value = first_text(node, *paths)
    return int(value) if value and value.isdigit() else None


def record_quote(node: ET.Element, tally: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    refer = node.find("refermsgitem")
    if refer is None:
        return None
    content = strip_group_prefix((refer.findtext("content") or "").strip()).strip()
    if content.startswith("<"):
        # 被引用的是卡片、图片等：整段 XML 里带账号和媒体地址，只取标题。
        text = xml_value(content, "title") or QUOTE_NOT_TEXT
    elif content and (refer.findtext("type") or "1").strip() == "1":
        text = content
    else:
        text = QUOTE_NOT_TEXT
    return {"speaker": record_clean(refer.findtext("displayname"), tally), "text": record_clean(text, tally)}


def new_tally() -> Dict[str, Any]:
    return {"messages": 0, "records": 0, "levels": 0, "byType": {}, "unrecognized": {}, "emptyRecords": 0,
            "redacted": 0, "links": 0, "sharedLinks": 0, "wechatOnlyLinks": 0, "droppedUrls": 0, "strippedParams": 0,
            "media": [], "mediaResult": None}


def record_counts(tally: Dict[str, Any]) -> Dict[str, Any]:
    counts = {key: tally[key] for key in ("levels", "messages", "records", "byType", "unrecognized", "emptyRecords",
                                          "redacted")}
    counts["urls"] = {"links": tally["links"], "shared": tally["sharedLinks"], "wechatOnly": tally["wechatOnlyLinks"],
                      "dropped": tally["droppedUrls"], "strippedParams": tally["strippedParams"]}
    counts["media"] = tally["mediaResult"]
    return counts


def record_items(parent: ET.Element, level: int, prefix: str, tally: Dict[str, Any],
                 position: str = "") -> List[Dict[str, Any]]:
    """datalist 下的 dataitem → 只带白名单字段的条目；嵌套的聊天记录（datatype 17）递归展开。

    position 是这一层在图片目录里的文件名前缀：第 i 条（从 0 数，嵌套记录也占一个位置）的文件叫 i，
    它是嵌套记录时里面第 j 条叫 i_j。
    """
    if level > RECORD_DEPTH_LIMIT:
        raise CoworkError("record-parse", "聊天记录嵌套超过 %d 层，停止解析。" % RECORD_DEPTH_LIMIT)
    items: List[Dict[str, Any]] = []
    datalist = parent.find("datalist")
    for number, node in enumerate(datalist.findall("dataitem") if datalist is not None else [], 1):
        datatype = (node.get("datatype") or "").strip()
        kind = RECORD_TYPES.get(datatype, "unrecognized")
        item: Dict[str, Any] = {
            "id": "%s%d" % (prefix, number),
            "level": level,
            # 发言人与时间在消息库里是 sourcename / sourcetime，在收藏库里是 datasrcname / datasrctime。
            "speaker": record_clean(first_text(node, "sourcename", "datasrcname"), tally),
            "time": record_clean(first_text(node, "sourcetime", "datasrctime"), tally),
            "type": kind,
            "datatype": int(datatype) if datatype.isdigit() else None,
            "text": None, "quote": None, "file": None, "link": None, "finder": None, "record": None,
            "image": None, "thumb": None,
        }
        # 原图只有图片消息有；缩略图在图片、链接、视频号、分享卡片上都有。校验值两边叫法不同。
        name = "%s%d" % (position, number - 1)
        full = (node.findtext("fullmd5") or "").strip().lower() if kind == "image" else ""
        thumb = (node.findtext("thumbfullmd5") or "").strip().lower()
        if MD5_RE.fullmatch(full) or MD5_RE.fullmatch(thumb):
            tally["media"].append({
                "item": item, "name": name,
                "image": full if MD5_RE.fullmatch(full) else None,
                "imageBytes": record_number(node, "fullsize", "datasize"),
                "thumb": thumb if MD5_RE.fullmatch(thumb) else None,
                "thumbBytes": record_number(node, "thumbfullsize", "thumbsize"),
            })
        if kind == "text":
            item["text"] = record_clean(node.findtext("datadesc"), tally)
            item["quote"] = record_quote(node, tally)
        elif kind == "file":
            # 字节数在收藏库里叫 fullsize，在消息库里叫 datasize。
            item["file"] = {"name": record_clean(first_text(node, "datatitle"), tally),
                            "bytes": record_number(node, "fullsize", "datasize")}
        elif kind == "link":
            # 标题与说明在收藏库里叫 pagetitle / pagedesc，在消息库里叫 title / desc。带 liteappshareditem 的
            # 分享卡片（36）的地址在微信外只是一个跳转壳页面。
            item["link"] = record_link(
                node, first_text(node, "weburlitem/pagetitle", "weburlitem/title", "datatitle"),
                first_text(node, "weburlitem/pagedesc", "weburlitem/desc"),
                first_text(node, "weburlitem/appmsgshareitem/srcdisplayname", "sourcedisplayname"),
                datatype == "36", tally)
        elif kind == "miniprogram":
            item["link"] = {"title": record_clean(first_text(node, "datatitle"), tally), "desc": None,
                            "source": record_clean(first_text(node, "appbranditem/sourcedisplayname"), tally),
                            "url": None, "wechatOnly": False, "shareParams": []}
        elif kind in ("finder", "finder-live"):
            # 视频号没有在微信外能用的地址，不输出任何链接。
            feed = "finderFeed" if kind == "finder" else "finderLive"
            item["finder"] = {"author": record_clean(first_text(node, feed + "/nickname"), tally),
                              "desc": record_clean(first_text(node, feed + "/desc"), tally),
                              "durationSeconds": record_number(node, "finderFeed/mediaList/media/videoPlayDuration")
                              if kind == "finder" else None}
        elif kind == "record":
            inner = node.find("recordxml/recordinfo")
            item["record"] = {
                "title": record_clean(first_text(node, "datatitle"), tally),
                "desc": record_clean(node.findtext("datadesc"), tally),
                "items": record_items(inner, level + 1, item["id"] + ".", tally, name + "_")
                if inner is not None else [],
            }
            if not item["record"]["items"]:
                tally["emptyRecords"] += 1
        elif kind == "unrecognized":
            tally["unrecognized"][datatype or "?"] = tally["unrecognized"].get(datatype or "?", 0) + 1
        tally["levels"] = max(tally["levels"], level)
        tally["byType"][kind] = tally["byType"].get(kind, 0) + 1
        tally["records" if kind == "record" else "messages"] += 1
        items.append(item)
    return items


def record_heads(parent: ET.Element) -> List[Tuple[Optional[str], str, str]]:
    """第一层条目的（发言人, 类型, 文字），用来和卡片预览比对。"""
    datalist = parent.find("datalist")
    return [(first_text(node, "sourcename", "datasrcname"),
             RECORD_TYPES.get((node.get("datatype") or "").strip(), "unrecognized"),
             node.findtext("datadesc") or "")
            for node in (datalist.findall("dataitem") if datalist is not None else [])]


def preview_match(desc: Optional[str], heads: Sequence[Tuple[Optional[str], str, str]]) -> Optional[Dict[str, int]]:
    """卡片预览与第一层条目逐条比对，对不上返回 None。

    预览一行一条“发言人: 内容”，依次对应前几条；多行文字会占几行。文字要是原文的开头（太长时以 ... 截断），
    非文字条目在预览里是 [图片]、[聊天记录] 这类标签。
    """
    index = 0
    shown: List[List[Any]] = []
    lines = [line for line in (desc or "").splitlines() if line.strip()]
    for line in lines:
        speaker = heads[index][0] if index < len(heads) else None
        if speaker and line.startswith(speaker + ":"):
            shown.append([heads[index], line[len(speaker) + 1:]])
            index += 1
        elif shown and shown[-1][0][1] == "text":
            shown[-1][1] += line
        else:
            return None
    texts = 0
    for (_, kind, full), part in shown:
        part = squash(part)
        if kind != "text":
            if not part.startswith("["):
                return None
            continue
        head = part[:-3] if part.endswith("...") else part
        if not head or not squash(full).startswith(head):
            return None
        texts += 1
    return {"lines": len(lines), "items": index, "texts": texts} if shown else None


def record_sql(ctx: Ctx, database: Path, query: str, limit: int, what: str) -> List[Dict[str, Any]]:
    rows, errors = ctx.wdb.sql(database, query, limit)
    if errors:
        full = any(error.get("errno") == 28 for error in errors)
        raise CoworkError("record-source", "读不到%s：%s。" % (
            what, "磁盘空间不足，复制不了隔离副本" if full else index_failure(errors)))
    return rows


def load_record_target(path: str, message_id: str) -> Tuple[Dict[str, Any], Path]:
    """从 context 写出的 context.json 里取出要读的那张卡片。"""
    source = Path(path).expanduser()
    file = source / "context.json" if source.is_dir() else source
    try:
        pack = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CoworkError("args", "读不到 context.json：--context 传 context 输出的 files.dir 或 files.context。") from exc
    messages = pack.get("messages") if isinstance(pack, dict) else None
    message = next((m for m in messages or [] if isinstance(m, dict) and m.get("id") == message_id), None)
    if message is None:
        raise CoworkError("args", "context.json 里没有这个序号的消息：--id 传消息序号，例如 m12。")
    record = message.get("record")
    if not isinstance(record, dict):
        raise CoworkError("args", "这条消息不是聊天记录卡片（context.json 里它的 record 为空）。")
    return {
        "id": message_id,
        "time": message.get("time"),
        "speaker": message.get("speaker"),
        "origin": message.get("origin") or DB_SOURCE,
        "title": str(record.get("title") or "").strip() or None,
        "desc": str(record.get("desc") or ""),
        "source": message.get("source") if isinstance(message.get("source"), dict) else {},
        "session": str((pack.get("target") or {}).get("username") or ""),
    }, file.parent


def read_message_record(ctx: Ctx, target: Dict[str, Any]) -> Tuple[ET.Element, Optional[str]]:
    """分库读得到时，卡片的内容就在这条消息自己的 recorditem 里。"""
    source = target["source"]
    database = Path(str(source.get("databasePath") or ""))
    table, rowid = str(source.get("tableName") or ""), source.get("rowid")
    if (database.resolve().parent != (ctx.db_storage / "message").resolve()
            or not re.fullmatch(r"(?:biz_)?message_\d+\.db", database.name)
            or not re.fullmatch(r"Msg_[0-9a-f]{32}", table) or not isinstance(rowid, int)):
        raise CoworkError("args", "context.json 里这条消息的 source 不是本账号消息库里的一行。")
    rows = record_sql(ctx, database, 'SELECT hex(message_content) AS h FROM "%s" WHERE rowid = %d' % (table, rowid),
                      1, "消息库")
    if not rows:
        raise CoworkError("record-source", "消息库里找不到这一行，context.json 可能已经过期：重跑 context 后再读。")
    content = hex_text(rows[0].get("h"))
    if content is None:
        raise CoworkError("record-source", "这条消息的正文解不开：需要 zstandard 模块或 zstd 命令。")
    app = parse_record_xml(strip_group_prefix(content), "这条消息").find("appmsg")
    payload = (app.findtext("recorditem") or "").strip() if app is not None else ""
    if not payload:
        raise CoworkError("record-content", "这条消息里没有聊天记录的内容（可能还没下载完）：请用户在微信里右键收藏这张卡片，"
                                            "再加 --source favorite 重跑。")
    try:
        return parse_record_xml(payload, "聊天记录"), first_text(app, "title")
    except CoworkError as exc:
        exc.message += "可以请用户在微信里右键收藏这张卡片，再加 --source favorite 重跑。"
        raise


def read_favorites(ctx: Ctx, target: Dict[str, Any], local_id: Optional[int]) -> List[Dict[str, Any]]:
    """收藏库里的聊天记录（type 14），新→旧；每条带上与目标卡片的比对结果。"""
    database = ctx.db_storage / "favorite" / "favorite.db"
    if not database.is_file():
        raise CoworkError("record-source", "本机没有收藏库。")
    where = "type = %d" % FAVORITE_RECORD_TYPE
    if local_id is not None:
        where += " AND local_id = %d" % local_id
    rows = record_sql(ctx, database, "SELECT local_id, update_time, hex(content) AS h FROM fav_db_item WHERE %s "
                                     "ORDER BY update_time DESC LIMIT %d" % (where, FAVORITE_SCAN),
                      FAVORITE_SCAN, "收藏库")
    favorites = []
    for row in rows:
        try:
            root = parse_record_xml(hex_text(row.get("h")) or "", "收藏")
        except CoworkError as exc:
            ctx.errors.append({"stage": "favorite-parse", "error": exc.message})
            continue
        heads = record_heads(root)
        title = first_text(root, "title")
        favorites.append({
            "localId": int(row.get("local_id") or 0),
            "favoritedAt": int(row.get("update_time") or 0),
            "root": root,
            "title": title,
            "heads": heads,
            "preview": preview_match(target["desc"], heads),
            # 从卡片收藏的条目带着卡片的标题；多选消息收藏的没有标题，这时只能靠预览。
            "titleMatches": squash(title) == squash(target["title"]) if title and target["title"] else None,
        })
    return favorites


def favorite_summary(favorite: Dict[str, Any], tally: Dict[str, Any]) -> Dict[str, Any]:
    counted = new_tally()
    try:
        record_items(favorite["root"], 1, "r", counted)
    except CoworkError:
        counted = {"messages": None, "records": None}
    speakers: List[str] = []
    for speaker, _, _ in favorite["heads"]:
        name = record_clean(speaker, tally)
        if name and name not in speakers:
            speakers.append(name)
    return {
        "localId": favorite["localId"],
        "favoritedAt": iso_from_unix(favorite["favoritedAt"]),
        "title": record_clean(favorite["title"], tally),
        "messages": counted["messages"],
        "records": counted["records"],
        "firstSpeakers": speakers[:3],
        "previewMatches": favorite["preview"] is not None,
        "titleMatches": favorite["titleMatches"],
    }


def pick_favorite(favorites: Sequence[Dict[str, Any]], target: Dict[str, Any]) -> Tuple[
        Optional[Dict[str, Any]], str, List[Dict[str, Any]]]:
    """选出与目标卡片是同一份记录的收藏：返回（选中的, 状态, 候选）。宁可不选，也不拿别的收藏顶替。"""
    # 卡片要先收到才能收藏：早于这条消息的收藏不可能是它。
    received = int(time_key(target["time"]))
    later = [f for f in favorites if f["favoritedAt"] + GAP_SECONDS >= received]
    if not later:
        return None, "not_found", []
    matched = [f for f in later if f["preview"] and f["titleMatches"] is not False]
    strong = [f for f in matched if f["preview"]["texts"] or f["titleMatches"]]
    if not strong and matched and matched[0] is favorites[0]:
        # 预览里没有可比对的文字、收藏也没有标题：证据只有发言人和消息类型，只认最新的那条收藏。
        strong = matched[:1]
    if not strong:
        return None, "unmatched", list(later)
    if len({repr(f["heads"]) for f in strong}) > 1:
        return None, "ambiguous", strong
    return strong[0], "ok", strong


def fetch_media(ctx: Ctx, session: str, media: Sequence[Dict[str, Any]], folder: Path) -> Dict[str, Any]:
    """把卡片里的原图和缩略图解码到私有目录，逐个用记录里的 md5 校验，对不上的不要。

    图片不在数据库里：用户在微信里点开卡片之后才落在
    <账号目录>/msg/attach/<会话用户名的 md5>/<YYYY-MM>/Rec/<id>/Img/，是微信 4.x 的加密图片。
    """
    result: Dict[str, Any] = {"status": "none", "dir": None}
    for kind in ("images", "thumbs"):
        result[kind] = {"expected": sum(1 for m in media if m[kind[:-1]]), "verified": 0, "missing": 0,
                        "mismatch": 0, "failed": 0}
    wanted = [(m, kind, m["name"] + suffix) for m in media
              for kind, suffix in (("image", ""), ("thumb", "_t")) if m[kind]]
    if not wanted:
        return result
    decoder = ctx.wdb.cli.parent / MEDIA_DECODER
    if not decoder.is_file():
        raise CoworkError("record-media", "找不到 lov-wdb-cli 的 %s：升级 lov-wdb-cli 后再取图片。" % MEDIA_DECODER)
    # Rec/<id> 认不出是哪张卡片的，按内容找：加密文件比明文多 15 字节的头和 1–16 字节的填充。
    best, best_score = None, (0, 0.0)
    base = ctx.db_storage.parent / "msg" / "attach" / hashlib.md5(session.encode("utf-8")).hexdigest()
    for holder in base.glob("*/Rec/*/Img") if session and base.is_dir() else []:
        sizes = {entry.name: entry.stat().st_size for entry in holder.iterdir() if entry.is_file()}
        fits = sum(1 for m, kind, name in wanted
                   if m[kind + "Bytes"] is not None and 16 <= sizes.get(name, -1) - m[kind + "Bytes"] <= 31)
        score = (fits, holder.stat().st_mtime)
        if fits and score > best_score:
            best, best_score = holder, score
    if best is None:
        result["status"] = "not-found"
        for kind in ("images", "thumbs"):
            result[kind]["missing"] = result[kind]["expected"]
        return result
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(mode=0o700)
    result.update(status="ok", dir=folder.name)
    scratch, code = folder / ".decoding", None
    for m, kind, name in wanted:
        tally = result[kind + "s"]
        source = best / name
        if not source.is_file():
            tally["missing"] += 1
            continue
        argv = [sys.executable, str(decoder), str(source), "-o", str(scratch), "--format", "json"]
        proc = subprocess.run(argv + (["--code", str(code)] if code is not None else []), capture_output=True,
                              encoding="utf-8", errors="replace")
        try:
            report = json.loads(proc.stdout) if proc.returncode == 0 else None
        except json.JSONDecodeError:
            report = None
        if not isinstance(report, dict) or not scratch.is_file():
            tally["failed"] += 1
            continue
        code = report.get("code", code)
        data = scratch.read_bytes()
        scratch.unlink()
        if hashlib.md5(data).hexdigest() != m[kind]:
            tally["mismatch"] += 1
            continue
        extension = report.get("image") if report.get("image") in MEDIA_FORMATS else "bin"
        target = folder / ("%s%s.%s" % (m["item"]["id"], "_t" if kind == "thumb" else "", extension))
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        m["item"][kind] = {"file": "%s/%s" % (folder.name, target.name), "bytes": len(data), "format": extension}
        tally["verified"] += 1
    if scratch.exists():
        scratch.unlink()
    return result


def record_line(item: Dict[str, Any]) -> str:
    kind = item["type"]
    if kind == "text":
        quote = item.get("quote")
        if not quote:
            return item.get("text") or ""
        return "↩ 回复 %s「%s」：%s" % (quote.get("speaker") or "某人", clip(quote.get("text"), 60), item.get("text") or "")
    label = RECORD_LABELS[kind]
    if kind == "unrecognized":
        return "[%s·datatype %s]" % (label, item["datatype"] if item["datatype"] is not None else "未知")
    thumb = "\n缩略图：%s" % item["thumb"]["file"] if item.get("thumb") else ""
    if kind == "file":
        size = item["file"].get("bytes")
        return ("[%s] %s" % (label, item["file"].get("name") or "")).rstrip() + (
            "（%s）" % human_size(size) if size is not None else "")
    if kind in ("link", "miniprogram"):
        link = item["link"]
        body = ("[%s] %s" % (label, link.get("title") or "")).rstrip()
        if link.get("desc"):
            body += "｜" + clip(link["desc"], 120)
        body += "（来源：%s）" % link["source"] if link.get("source") else ""
        if link.get("url"):
            note = "（仅在微信中可打开）" if link["wechatOnly"] else "（带分享参数）" if link["shareParams"] else ""
            body += "\n地址%s：%s" % (note, link["url"])
        return body + thumb
    if kind in ("finder", "finder-live"):
        finder = item["finder"]
        seconds = finder.get("durationSeconds")
        return "[%s] %s%s%s" % (label, finder.get("author") or "",
                                ("：" + clip(finder["desc"], 120)) if finder.get("desc") else "",
                                "（时长 %d:%02d）" % divmod(seconds, 60) if seconds is not None else "") + thumb
    if kind == "record":
        return ("[%s] %s" % (label, item["record"].get("title") or "")).rstrip()
    if kind == "image" and item.get("image"):
        return "[%s] %s" % (label, item["image"]["file"])
    return "[%s]" % label + thumb


def human_size(count: int) -> str:
    value = float(count)
    for unit in ("B", "KB", "MB"):
        if value < 1024:
            return "%d B" % value if unit == "B" else "%.1f %s" % (value, unit)
        value /= 1024
    return "%.1f GB" % value


def record_lines(items: Sequence[Dict[str, Any]], lines: List[str]) -> None:
    for item in items:
        pad = "    " * (item["level"] - 1)
        body = [line.rstrip() for line in record_line(item).splitlines() if line.strip()] or [""]
        lines.append(("%s%s [%s] %s：%s" % (pad, item["id"], item["time"] or "时间未知", item["speaker"] or "未知",
                                           body[0])).rstrip())
        lines.extend(pad + "    " + extra for extra in body[1:])
        if item["record"]:
            record_lines(item["record"]["items"], lines)


def render_record(pack: Dict[str, Any]) -> str:
    counts, target, selection = pack["counts"], pack["target"], pack["selection"]
    lines = ["# 聊天记录：%s" % (pack["title"] or "（无标题）"), ""]
    where = "会话消息 %s（%s，%s 发送）" % (target["id"], short_time(target["time"]) or "时间未知", target["speaker"] or "未知")
    if pack["origin"] == FAVORITE_SOURCE:
        how = {"preview-match": "按卡片预览对上", "user-picked": "用户指认"}[selection["method"]]
        lines.append("- 来源：收藏库（收藏于 %s，%s），对应%s" % (short_time(selection["favoritedAt"]) or "时间未知", how, where))
    else:
        lines.append("- 来源：消息库，%s" % where)
    lines.append("- 规模：共 %d 层，%d 条消息，%d 份嵌套记录" % (counts["levels"], counts["messages"], counts["records"]))
    placeholders = ["%s %d" % (RECORD_LABELS[kind], counts["byType"][kind])
                    for kind in RECORD_PLACEHOLDERS if counts["byType"].get(kind)]
    lines.append("- 只有占位、看不到内容：%s；文件只有文件名与大小；视频号没有在微信外能用的地址" % (
        "、".join(placeholders) or "无"))
    urls, media = counts["urls"], counts["media"]
    if urls["links"]:
        lines.append("- 链接地址：%d 条；其中 %d 条带分享参数（不是账号，但能指向分享的人），%d 条是分享卡片的地址"
                     "（仅在微信中可打开）" % (urls["links"], urls["shared"], urls["wechatOnly"]))
    if media and media["status"] == "ok":
        lines.append("- 图片：原图 %d/%d 张、缩略图 %d/%d 张已解码并通过 md5 校验，在 %s/" % (
            media["images"]["verified"], media["images"]["expected"], media["thumbs"]["verified"],
            media["thumbs"]["expected"], media["dir"]))
    elif media and media["status"] == "not-found":
        lines.append("- 图片：本机没有找到这张卡片的图片（要先在微信里点开这张卡片）")
    if counts["unrecognized"]:
        lines.append("- 未识别的消息：%d 条（datatype %s），内容没有读出来" % (
            sum(counts["unrecognized"].values()), "、".join(sorted(counts["unrecognized"]))))
    if counts["emptyRecords"]:
        lines.append("- 有 %d 份嵌套记录只有标题，里面的消息没有读出来" % counts["emptyRecords"])
    if counts["redacted"]:
        lines.append("- 已隐去：%d 处账号、头像或媒体地址、本机路径" % counts["redacted"])
    lines += ["", "## 记录", ""]
    record_lines(pack["items"], lines)
    return "\n".join(lines).rstrip() + "\n"


def cmd_record(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    target, context_dir = load_record_target(args.context, args.id)
    use_favorite = args.favorite is not None or args.source == "favorite" or (
        args.source == "auto" and target["origin"] != DB_SOURCE)
    if not use_favorite and target["origin"] != DB_SOURCE:
        raise CoworkError("args", "这条消息来自搜索索引，所在的分库读不到：去掉 --source，改从收藏库读。")
    ctx = Ctx(args)
    tally = new_tally()
    hints: List[str] = []
    if use_favorite:
        favorites = read_favorites(ctx, target, args.favorite)
        if args.favorite is not None:
            if not favorites:
                raise CoworkError("record-source", "收藏库里没有这个编号的聊天记录收藏。", exit_code=4)
            chosen, status, candidates = favorites[0], "ok", list(favorites)
        else:
            chosen, status, candidates = pick_favorite(favorites, target)
        if chosen is None:
            hint = {
                "not_found": "收藏库里没有在这条消息之后收藏的聊天记录：请用户在微信里右键这张卡片选“收藏”，再重跑。",
                "unmatched": "这条消息之后收藏的聊天记录都与这张卡片对不上（预览或标题不同）：请用户重新收藏这张卡片；"
                             "或把候选的收藏时间、标题、条数告诉用户，由用户指认后用 --favorite <localId> 重跑。不要拿候选直接顶替。",
                "ambiguous": "有几条内容不同的收藏都与这张卡片的预览对得上：把候选的收藏时间、标题、条数告诉用户，"
                             "由用户指认后用 --favorite <localId> 重跑。",
            }[status]
            return {
                "schemaVersion": SCHEMA, "command": "record", "status": status,
                "target": {"id": target["id"], "title": record_clean(target["title"], tally)},
                "candidates": [favorite_summary(f, tally) for f in candidates[:FAVORITE_CANDIDATES]],
                "candidateCount": len(candidates),
                "hint": hint,
                "errors": ctx.errors,
            }, 4 if status == "not_found" else 3
        parent, title, origin = chosen["root"], chosen["title"] or target["title"], FAVORITE_SOURCE
        preview = chosen["preview"]
        evidence = ("text" if preview and preview["texts"] else "title" if chosen["titleMatches"]
                    else "placeholders" if preview else "none")
        selection = {
            "method": "user-picked" if args.favorite is not None else "preview-match",
            "localId": chosen["localId"],
            "favoritedAt": iso_from_unix(chosen["favoritedAt"]),
            "newest": args.favorite is None and chosen is favorites[0],
            "preview": preview,
            "titleMatches": chosen["titleMatches"],
            "evidence": evidence,
            "sameContentFavorites": len(candidates) if args.favorite is None else None,
        }
        if args.favorite is not None and (preview is None or chosen["titleMatches"] is False):
            hints.append("这条收藏是用户指认的，它的预览或标题与 %s 对不上：交付时写明内容来自用户指认的收藏。" % target["id"])
        elif evidence == "placeholders":
            hints.append("这张卡片的预览里没有可比对的文字（只有发言人和 [聊天记录]、[图片] 这类标签），收藏也没有标题："
                         "是按“这条消息之后最新的一条收藏、发言人与消息类型一致”选中的。交付前向用户确认是不是这一份"
                         "（收藏于 %s）。" % (short_time(selection["favoritedAt"]) or "时间未知"))
    else:
        parent, title = read_message_record(ctx, target)
        origin = DB_SOURCE
        preview = preview_match(target["desc"], record_heads(parent))
        if preview is None and target["title"] and squash(title) != squash(target["title"]):
            raise CoworkError("record-source", "消息库里这一行的标题和预览都与 context.json 里的卡片对不上，"
                                               "context.json 可能已经过期：重跑 context 后再读。")
        selection = {"method": "source-row", "preview": preview}
    items = record_items(parent, 1, "r", tally)
    if not items:
        raise CoworkError("record-content", "这份聊天记录里没有读到消息。")
    out = prepare_out(args.out or (str(context_dir) if (context_dir / MARKER).is_file() else None))
    if args.images:
        tally["mediaResult"] = fetch_media(ctx, target["session"], tally["media"], out / ("record-%s-media" % target["id"]))
    pack = {
        "schemaVersion": SCHEMA,
        "command": "record",
        "generatedAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "origin": origin,
        "target": {"id": target["id"], "time": target["time"], "speaker": record_clean(target["speaker"], tally)},
        "title": record_clean(title, tally),
        "selection": selection,
    }
    counts = pack["counts"] = record_counts(tally)
    pack["items"] = items
    document = json.dumps(pack, ensure_ascii=False, indent=2) + "\n"
    markdown = render_record(pack)
    leaked = len(RECORD_FORBIDDEN_RE.findall(document + markdown))
    if leaked:
        raise CoworkError("record-safety", "成品里还有不该出现的账号或地址，已放弃写出。", hits=leaked)
    record_path = out / ("record-%s.json" % target["id"])
    markdown_path = out / ("record-%s.md" % target["id"])
    write_private(record_path, document)
    write_private(markdown_path, markdown)
    urls, media = counts["urls"], counts["media"]
    files = {"dir": str(out), "record": str(record_path), "markdown": str(markdown_path)}
    if media and media["status"] == "ok":
        files["mediaDir"] = str(out / media["dir"])
        lost = {kind: sum(media[kind][key] for key in ("missing", "mismatch", "failed")) for kind in ("images", "thumbs")}
        hints.append("原图 %d/%d 张、缩略图 %d/%d 张已解码到 files.mediaDir，都与记录里的 md5 对上；每条消息的文件见它的 "
                     "image / thumb。" % (media["images"]["verified"], media["images"]["expected"],
                                          media["thumbs"]["verified"], media["thumbs"]["expected"]))
        if lost["images"]:
            hints.append("另有 %d 张原图没有取到（本机没有，或解码后与 md5 对不上、没有采用）：请用户在微信里点开这张卡片、"
                         "等图片加载完再跑一次；仍取不到的在交付里写成占位。" % lost["images"])
        if lost["thumbs"]:
            hints.append("%d 张缩略图没有取到（链接的配图等不一定会下载到本机）：成品里不放这几张即可。" % lost["thumbs"])
    elif media and media["status"] == "not-found":
        hints.append("本机没有找到这张卡片的图片：图片只有用户在微信里点开卡片之后才下载到本机。请用户点开这张卡片、等图片加载完，"
                     "再加 --images 重跑。")
    elif media:
        hints.append("这张卡片里没有带校验值的图片或缩略图，没有可取的文件。")
    placeholders = sum(counts["byType"].get(kind, 0) for kind in RECORD_PLACEHOLDERS)
    if placeholders:
        hints.append("%d 条消息只有占位（图片、视频、表情等）%s；文件只有文件名与大小，视频号不带任何链接。交付时写明。" % (
            placeholders, "" if media else "：要图片时请用户在微信里点开这张卡片，再加 --images 重跑"))
    if urls["shared"]:
        hints.append("%d 条链接的地址带分享参数（srcid、sharer_shareinfo 等，见每条的 link.shareParams）：不是账号，但能指向"
                     "分享的人。成品里保留地址时告诉用户，由用户决定去不去掉。" % urls["shared"])
    if urls["wechatOnly"]:
        hints.append("%d 条分享卡片的地址（link.wechatOnly）在微信外只是跳转壳页面：成品里要单独标注“仅在微信中可打开”；"
                     "地址参数里带搜索的问题文字。" % urls["wechatOnly"])
    if urls["strippedParams"]:
        hints.append("已从链接地址里去掉 %d 个带登录态的参数（key、uin、pass_ticket、exportkey）。" % urls["strippedParams"])
    if urls["dropped"]:
        hints.append("%d 条链接的地址里有账号类内容，没有输出，只留标题。" % urls["dropped"])
    if counts["unrecognized"]:
        hints.append("%d 条消息的类型没核对过（datatype %s），标成“未识别的消息”，内容没有读出来：告诉用户，不要猜。" % (
            sum(counts["unrecognized"].values()), "、".join(sorted(counts["unrecognized"]))))
    if counts["emptyRecords"]:
        hints.append("%d 份嵌套记录只有标题，里面的消息没有读出来。" % counts["emptyRecords"])
    if counts["redacted"]:
        hints.append("正文里有 %d 处账号、头像或媒体地址、本机路径已换成占位，不是原话。" % counts["redacted"])
    return {
        "schemaVersion": SCHEMA,
        "command": "record",
        "status": "ok",
        "origin": origin,
        "target": pack["target"],
        "title": pack["title"],
        "selection": selection,
        "counts": counts,
        "files": files,
        "hints": hints,
        "errors": ctx.errors,
    }, 0


def leak_scan(text: str) -> Tuple[List[Dict[str, Any]], int]:
    """按类别数出不该出现的内容在哪些行；只给类别与行号，不回显原文。"""
    stripped, removed = DATA_URI_RE.subn("", text)
    lines = stripped.splitlines()
    found = []
    for key, label, pattern in LEAK_CATEGORIES:
        regex = re.compile(pattern)
        hits = [(number, len(regex.findall(line))) for number, line in enumerate(lines, 1) if regex.search(line)]
        if hits:
            found.append({"category": key, "label": label, "count": sum(count for _, count in hits),
                          "lineCount": len(hits), "lines": [number for number, _ in hits[:LEAK_LINES]]})
    return found, removed


def cmd_leakcheck(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    reports = []
    for name in args.files:
        path = Path(name).expanduser()
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise CoworkError("args", "读不到要检查的文件。", file=path.name) from exc
        if raw.startswith((b"%PDF", b"PK\x03\x04")) or b"\x00" in raw[:8192]:
            raise CoworkError("args", "这个文件不是文本（PDF、docx、图片等），直接查查不到里面的字：先导出成文本或 HTML 再查。",
                              file=path.name)
        found, removed = leak_scan(raw.decode("utf-8", "replace"))
        reports.append({"file": str(path), "status": "leaks" if found else "clean",
                        "hits": sum(item["count"] for item in found), "dataUrisRemoved": removed, "categories": found})
    hits = sum(report["hits"] for report in reports)
    return {
        "schemaVersion": SCHEMA,
        "command": "leakcheck",
        "status": "leaks" if hits else "clean",
        "hits": hits,
        "files": reports,
        "hint": ("成品里有不该给第三方的内容：按 categories 的行号逐处去掉后再查，直到 clean。来源字段见 "
                 "references/chat-record-card.md 的“给第三方的成品不能带什么”。") if hits else None,
    }, 5 if hits else 0


# ---------------------------------------------------------------------------
# voice：会话里的语音在本机转成文字
# ---------------------------------------------------------------------------

def given_file(value: Optional[str], what: str) -> Optional[Path]:
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_file():
        state = "是断掉的软链接（指向的文件已不存在）" if path.is_symlink() else "不存在"
        raise CoworkError("voice-runtime", "指定的%s%s。" % (what, state), file=path.name)
    return path


def find_whisper_cli(explicit: Optional[str]) -> Optional[Path]:
    path = given_file(explicit or os.environ.get("WHISPER_CLI"), " whisper-cli")
    if path:
        return path
    for name in ("whisper-cli", "whisper-cpp"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def whisper_rank(model: Path) -> Tuple[int, str]:
    name = re.sub(r"-q\d.*$", "", model.stem[len("ggml-"):])
    return (WHISPER_PREFERENCE.index(name) if name in WHISPER_PREFERENCE else len(WHISPER_PREFERENCE), model.name)


def whisper_candidates(folders: Sequence[str], pattern: str, language: str) -> Tuple[List[Path], List[Path]]:
    """按 pattern 找 ggml 模型，返回（可用的，断掉的软链接）。断链 is_file() 为假，不单列就只剩一个 model: null。"""
    usable: List[Path] = []
    broken: List[Path] = []
    for folder in folders:
        base = Path(folder).expanduser()
        if not base.is_dir():
            continue
        for model in sorted(base.glob(pattern)):
            if "test" in model.name or (language != "en" and model.name.endswith(".en.bin")):
                continue
            if model.is_file():
                usable.append(model)
            elif model.is_symlink():
                broken.append(model)
    return usable, broken


def find_whisper_model(explicit: Optional[str], language: str) -> Optional[Path]:
    path = given_file(explicit or os.environ.get("WHISPER_MODEL"), " whisper 模型")
    if path:
        return path
    usable = whisper_candidates(WHISPER_MODEL_DIRS, "ggml-*.bin", language)[0]
    return min(usable, key=whisper_rank) if usable else None


def home_path(path: str) -> str:
    """路径以 ~ 开头，不带用户名。"""
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def model_hint(broken: Sequence[str], others: Sequence[str]) -> str:
    if broken:
        hint = "%s 是断掉的软链接（指向的文件已不存在），所以找不到模型：把软链接指回模型文件，或重新下载。" % "、".join(broken)
    else:
        hint = "常见目录里没有 ggml-*.bin 模型：用 --model 或 WHISPER_MODEL 指定，或下载一个（推荐 large-v3）。"
    if others:
        hint += "本机其他应用自带的模型可以先用 --model 指定（越靠前效果越好）：%s。" % "、".join(others)
    return hint


def find_pilk_python(explicit: Optional[str]) -> Optional[str]:
    for candidate in (explicit, os.environ.get("COWORK_PILK_PYTHON"), str(Path(PILK_VENV).expanduser()), sys.executable):
        if candidate and Path(candidate).expanduser().is_file():
            probe = subprocess.run([str(Path(candidate).expanduser()), "-c", "import pilk"], capture_output=True)
            if probe.returncode == 0:
                return str(Path(candidate).expanduser())
    return None


def voice_tools(args: argparse.Namespace) -> Dict[str, Any]:
    language = getattr(args, "language", None) or "zh"
    cli = find_whisper_cli(getattr(args, "whisper_cli", None))
    model = find_whisper_model(getattr(args, "model", None), language)
    ffmpeg = shutil.which("ffmpeg")
    tools = {"whisperCli": str(cli) if cli else None, "model": str(model) if model else None,
             "pilkPython": find_pilk_python(getattr(args, "pilk_python", None)), "ffmpeg": ffmpeg}
    if not model:
        tools["brokenModels"] = [str(p) for p in whisper_candidates(WHISPER_MODEL_DIRS, "ggml-*.bin", language)[1]]
        others = whisper_candidates(WHISPER_APP_MODEL_DIRS, WHISPER_APP_MODEL_PATTERN, language)[0]
        tools["otherModels"] = [str(p) for p in sorted(others, key=whisper_rank)]
    return tools


def voice_readiness(tools: Dict[str, Any]) -> Dict[str, Any]:
    """doctor 用：只报有没有、模型叫什么。找不到模型时另报断掉的软链接与其他应用自带的模型（~ 开头，不带用户名，
    也不报断链原来指向哪里）。"""
    report = {"whisperCli": bool(tools["whisperCli"]), "model": Path(tools["model"]).name if tools["model"] else None,
              "silk": bool(tools["pilkPython"]), "opus": bool(tools["ffmpeg"]),
              "ready": bool(tools["whisperCli"] and tools["model"] and (tools["pilkPython"] or tools["ffmpeg"]))}
    if not tools["model"]:
        broken = [home_path(p) for p in tools.get("brokenModels") or []]
        others = [home_path(p) for p in tools.get("otherModels") or []]
        report.update(brokenModels=broken, otherModels=others, hint=model_hint(broken, others))
    return report


def voice_format(blob: bytes) -> Optional[str]:
    if blob.startswith(SILK_MAGIC) or blob[1:].startswith(SILK_MAGIC):
        return "silk"
    if blob.startswith(OPUS_MAGIC):
        return "opus"
    return None


def opus_packets(blob: bytes) -> List[bytes]:
    if blob[len(OPUS_MAGIC):len(OPUS_MAGIC) + len(OPUS_HEADER)] != OPUS_HEADER:
        raise ValueError("unverified OPUS_RAW header")
    index, packets = len(OPUS_MAGIC) + len(OPUS_HEADER), []
    while index < len(blob):
        size = int.from_bytes(blob[index:index + 2], "little")
        index += 2
        if not size or index + size > len(blob):
            raise ValueError("frame length runs past the end")
        packets.append(blob[index:index + size])
        index += size
    if not packets:
        raise ValueError("no frames")
    return packets


def opus_samples(packet: bytes) -> int:
    """一个 Opus 包在 48 kHz 下的采样数（RFC 6716 第 3.1 节的 TOC 字节）。"""
    config = packet[0] >> 3
    if config < 12:
        size = (480, 960, 1920, 2880)[config % 4]
    elif config < 16:
        size = (480, 960)[config % 2]
    else:
        size = (120, 240, 480, 960)[config % 4]
    code = packet[0] & 3
    count = 1 if code == 0 else 2 if code in (1, 2) else (packet[1] & 0x3F if len(packet) > 1 else 0)
    return size * count


def ogg_crc(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ OGG_CRC_TABLE[((crc >> 24) & 0xFF) ^ byte]
    return crc


def ogg_page(sequence: int, granule: int, flags: int, packets: Sequence[bytes]) -> bytes:
    lacing = b"".join(b"\xff" * (len(packet) // 255) + bytes([len(packet) % 255]) for packet in packets)
    header = struct.pack("<4sBBqIII", b"OggS", 0, flags, granule, 1, sequence, 0) + bytes([len(lacing)]) + lacing
    body = b"".join(packets)
    return header[:22] + struct.pack("<I", ogg_crc(header + body)) + header[26:] + body


def opus_to_ogg(packets: Sequence[bytes]) -> bytes:
    """把裸 Opus 包封成 Ogg Opus（RFC 7845），ffmpeg 才认得。"""
    channels = 2 if packets[0][0] & 0x04 else 1
    head = b"OpusHead" + struct.pack("<BBHIhB", 1, channels, 0, VOICE_RATE, 0, 0)
    tags = b"OpusTags" + struct.pack("<I", 9) + b"lov-wdb-c" + struct.pack("<I", 0)
    pages, granule = [ogg_page(0, 0, 2, [head]), ogg_page(1, 0, 0, [tags])], 0
    for start in range(0, len(packets), OPUS_PAGE_PACKETS):
        group = packets[start:start + OPUS_PAGE_PACKETS]
        granule += sum(opus_samples(packet) for packet in group)
        last = start + OPUS_PAGE_PACKETS >= len(packets)
        pages.append(ogg_page(2 + start // OPUS_PAGE_PACKETS, granule, 4 if last else 0, group))
    return b"".join(pages)


def write_bytes_private(path: Path, data: bytes) -> None:
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def decode_voice(blob: bytes, kind: Optional[str], base: Path, tools: Dict[str, Any]
                 ) -> Tuple[Optional[Path], Optional[str], Optional[float]]:
    """解码成 16 kHz 单声道 WAV；返回 (wav, 失败原因, 秒数)。中间文件用完即删。"""
    wav = base.with_suffix(".wav")
    if kind == "silk":
        if not tools["pilkPython"]:
            return None, "decoder-missing", None
        silk, pcm = base.with_suffix(".silk"), base.with_suffix(".pcm")
        write_bytes_private(silk, blob)
        proc = subprocess.run([tools["pilkPython"], "-c", PILK_DECODE, str(silk), str(pcm), str(VOICE_RATE)],
                              capture_output=True)
        silk.unlink()
        if proc.returncode or not pcm.is_file():
            pcm.unlink(missing_ok=True)
            return None, "decode-failed", None
        frames = pcm.read_bytes()
        pcm.unlink()
        fd = os.open(str(wav), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle, wave.open(handle, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(VOICE_RATE)
            out.writeframes(frames)
        return wav, None, round(len(frames) / 2 / VOICE_RATE, 1)
    if kind != "opus":
        return None, "unknown-format", None
    try:
        packets = opus_packets(blob)
    except ValueError:
        return None, "unknown-format", None
    if not tools["ffmpeg"]:
        return None, "decoder-missing", None
    ogg = base.with_suffix(".ogg")
    write_bytes_private(ogg, opus_to_ogg(packets))
    proc = subprocess.run([tools["ffmpeg"], "-loglevel", "error", "-y", "-i", str(ogg), "-ar", str(VOICE_RATE),
                           "-ac", "1", "-c:a", "pcm_s16le", str(wav)], capture_output=True)
    ogg.unlink()
    if proc.returncode or not wav.is_file():
        wav.unlink(missing_ok=True)
        return None, "decode-failed", None
    os.chmod(wav, 0o600)
    return wav, None, round(sum(opus_samples(packet) for packet in packets) / 48000, 1)


def transcribe_voices(tools: Dict[str, Any], wavs: Sequence[Path], language: str, prompt: str
                      ) -> Dict[Path, Optional[str]]:
    """一次调用 whisper-cli 识别全部文件，模型只加载一次；每个文件的结果写在 <文件>.txt。"""
    argv = [tools["whisperCli"], "-m", tools["model"], "-l", language, "-np", "-nt", "-otxt"]
    if prompt:
        argv += ["--prompt", prompt]
    for wav in wavs:
        argv += ["-f", str(wav)]
    # whisper 会吐出没写完的多字节字符（实测：全角逗号 ef bc 8c 只写了 ef bc），stdout 与 <文件>.txt 都有；
    # 严格解码会让整条命令崩掉。这两三个字节解不出任何字，转写文本里直接丢掉，免得 voice.md 里夹着 �。
    proc = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace")
    texts: Dict[Path, Optional[str]] = {}
    for wav in wavs:
        result = Path(str(wav) + ".txt")
        texts[wav] = None
        if result.is_file():
            texts[wav] = " ".join(line.strip() for line in result.read_text("utf-8", "ignore").splitlines()
                                  if line.strip())
            result.unlink()
    if proc.returncode and not any(texts.values()):
        raise CoworkError("voice-asr", "whisper-cli 运行失败，一条也没有识别出来。", exitCode=proc.returncode,
                          stderr=scrub(proc.stderr.strip()[-400:]))
    return texts


def voice_anchor(messages: Sequence[Dict[str, Any]], stamp: int, hidden_tail: bool) -> Dict[str, Any]:
    """语音是哪条消息，或落在哪两条之间。消息库读得到的按时间对上 [语音] 那一条；读不到的落在断档里。"""
    timed = [(time_key(m.get("time")), m) for m in messages]
    same = [m for when, m in timed if m.get("type") == "voice" and abs(when - stamp) <= 1]
    if len(same) == 1:
        return {"placement": "message", "messageId": same[0]["id"], "after": None, "before": None}
    after = next((m for when, m in reversed(timed) if when <= stamp), None)
    before = next((m for when, m in timed if when > stamp), None)
    hidden = (before is not None and int(before.get("hiddenBefore") or 0) > 0) or (before is None and hidden_tail)
    return {"placement": "hidden-gap" if hidden else "unmatched", "messageId": None,
            "after": after["id"] if after else None, "before": before["id"] if before else None}


def load_voice_context(path: str) -> Tuple[Dict[str, Any], Path]:
    source = Path(path).expanduser()
    file = source / "context.json" if source.is_dir() else source
    try:
        pack = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CoworkError("args", "读不到 context.json：--context 传 context 输出的 files.dir 或 files.context。") from exc
    if not isinstance(pack, dict) or not (pack.get("target") or {}).get("username"):
        raise CoworkError("args", "context.json 里没有会话信息：重跑 context。")
    return pack, file.parent


def render_voice(pack: Dict[str, Any]) -> str:
    lines = ["# 语音转写：%s" % pack["target"]["displayName"], "",
             "> 本机机器识别（whisper.cpp，模型 %s）。人名、专有名词和数字可能听错，偶尔会凭空多出“某某：”这样的人名或重复的"
             "句子；引用关键内容前请用户回听 voice-media 里的原音。" % pack["engine"]["model"],
             "> 发言人：对上 transcript 里 [语音] 消息的，取那条消息的发言人；落在“看不到的消息”断档里的，看不到是谁发的。", ""]
    for item in pack["items"]:
        anchor = item["anchor"]
        if anchor["placement"] == "message":
            where = "%s %s" % (anchor["messageId"], item["speaker"] or "")
        else:
            span = "、".join(part for part in (
                "在 %s 之后" % anchor["after"] if anchor["after"] else "",
                "%s 之前" % anchor["before"] if anchor["before"] else "") if part) or "窗口外"
            where = "%s，%s" % (span, "断档里看不到的消息，发言人看不到" if anchor["placement"] == "hidden-gap"
                               else "对不上 transcript 里的消息（可能已撤回或删除）")
        seconds = "%s 秒" % item["seconds"] if item["seconds"] is not None else "时长未知"
        text = item["text"] if item["status"] == "ok" else "[%s]" % VOICE_STATUS_LABELS[item["status"]]
        lines.append("- %s %s（%s｜%s）：%s" % (item["id"], short_time(item["time"]) or "", seconds, where, text))
    return "\n".join(lines).rstrip() + "\n"


def cmd_voice(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    pack, context_dir = load_voice_context(args.context)
    messages = [m for m in pack.get("messages") or [] if isinstance(m, dict)]
    if not messages:
        raise CoworkError("args", "context.json 的窗口里没有消息：放宽 context 的时间窗再试。")
    wanted = set(args.id or [])
    unknown = wanted - {m["id"] for m in messages if m.get("type") == "voice"}
    if unknown:
        raise CoworkError("args", "--id 只接受 transcript 里的 [语音] 消息：%s 不是。" % "、".join(sorted(unknown)))
    language = args.language
    tools = voice_tools(args)
    if not tools["whisperCli"] or not tools["model"]:
        readiness = voice_readiness(tools)
        raise CoworkError("voice-runtime", "缺少本机语音识别：%s。%s装好后重跑；装依赖前先征得用户同意。" % ("、".join(
            what for what, ok in (("whisper-cli（brew install whisper-cpp）", tools["whisperCli"]),
                                  ("whisper 模型（ggml-*.bin，用 --model 或 WHISPER_MODEL 指定）", tools["model"]))
            if not ok), readiness.get("hint", "")), readiness=readiness)
    gap = (pack.get("signals") or {}).get("coverageGap") or {}
    hidden_tail = bool((gap.get("recovery") or {}).get("hiddenTail"))
    start = int(min(time_key(m.get("time")) for m in messages)) - 1
    end = int(max([time_key(m.get("time")) for m in messages] +
                  [time_key((pack.get("session") or {}).get("lastActiveAt"))])) + 1
    username = pack["target"]["username"]
    ctx = Ctx(args)
    folder = ctx.db_storage / "message"
    media_dbs = sorted(folder.glob("media_*.db")) if folder.is_dir() else []
    if not media_dbs:
        raise CoworkError("voice-source", "本机没有媒体库（message/media_N.db），语音读不到。")
    query = ("SELECT v.local_id AS lid, v.create_time AS ts, hex(v.voice_data) AS h FROM VoiceInfo v "
             "JOIN Name2Id n ON n.rowid = v.chat_name_id WHERE n.user_name = %s AND v.create_time BETWEEN %d AND %d "
             "ORDER BY v.create_time DESC LIMIT %d" % (sql_quote(username), start, end, args.max + 1))
    rows: List[Dict[str, Any]] = []
    readable = 0
    for database in media_dbs:
        found = ctx.sql(database, query, "voice", limit=args.max + 1, missing_ok=True)
        if str(database) not in ctx.unreadable:
            readable += 1
        rows += found
    if not readable:
        raise CoworkError("voice-source", "媒体库都读不到（多半是还没有密钥）：用 lov-wdb-cli 的 wdb_init.py 补齐密钥后再转写。",
                          databases=[d.name for d in media_dbs])
    rows.sort(key=lambda row: int(row.get("ts") or 0))
    truncated = len(rows) > args.max
    rows = rows[-args.max:]
    entries = []
    for row in rows:
        anchor = voice_anchor(messages, int(row.get("ts") or 0), hidden_tail)
        if wanted and anchor["messageId"] not in wanted:
            continue
        entries.append((row, anchor))
    if not entries:
        return {"schemaVersion": SCHEMA, "command": "voice", "status": "not_found",
                "hint": "这段窗口里没有语音（媒体库里没有这个会话这段时间的语音数据）。" if not wanted else
                "媒体库里找不到 --id 指定的语音：可能还没下载到本机，请用户在微信里点开播放一次再重跑。",
                "errors": ctx.errors}, 4
    out = prepare_out(args.out or (str(context_dir) if (context_dir / MARKER).is_file() else None))
    media = out / "voice-media"
    if media.exists():
        shutil.rmtree(media)
    media.mkdir(mode=0o700)
    by_id = {m["id"]: m for m in messages}
    items, decoded = [], []
    for number, (row, anchor) in enumerate(entries, 1):
        blob = bytes.fromhex(str(row.get("h") or ""))
        kind = voice_format(blob)
        wav, failure, seconds = decode_voice(blob, kind, media / ("v%d" % number), tools)
        message = by_id.get(anchor["messageId"] or "")
        item = {
            "id": "v%d" % number,
            "time": iso_from_unix(row.get("ts")),
            "seconds": seconds,
            "format": kind,
            "status": failure or "ok",
            "text": None,
            "audio": "voice-media/%s" % wav.name if wav else None,
            "anchor": anchor,
            "speaker": message.get("speaker") if message else None,
            "isOwn": message.get("isOwn") if message else None,
            "localId": int(row.get("lid") or 0),
        }
        items.append(item)
        if wav:
            decoded.append((item, wav))
    prompt = VOICE_PROMPT if language.startswith("zh") else ""
    if args.prompt:
        prompt = (prompt + args.prompt).strip()
    texts = transcribe_voices(tools, [wav for _, wav in decoded], language, prompt) if decoded else {}
    for item, wav in decoded:
        item["text"] = texts.get(wav)
        if not item["text"]:
            item["status"] = "asr-failed"
    voice_pack = {
        "schemaVersion": SCHEMA,
        "command": "voice",
        "generatedAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "target": {k: pack["target"].get(k) for k in ("displayName", "kind")},
        "engine": {"asr": "whisper.cpp", "model": Path(tools["model"]).name, "language": language},
        "items": items,
    }
    json_path, markdown_path = out / "voice.json", out / "voice.md"
    write_private(json_path, json.dumps(voice_pack, ensure_ascii=False, indent=2) + "\n")
    write_private(markdown_path, render_voice(voice_pack))
    counts = {status: sum(1 for item in items if item["status"] == status)
              for status in ("ok", *VOICE_STATUS_LABELS) if any(item["status"] == status for item in items)}
    placements = {kind: sum(1 for item in items if item["anchor"]["placement"] == kind)
                  for kind in ("message", "hidden-gap", "unmatched")}
    hints = ["%d 条语音已在本机转成文字（%s），写在 files.markdown；引用前提醒用户这是机器识别，关键的人名、数字请回听 "
             "files.mediaDir 里的原音。" % (counts.get("ok", 0), voice_pack["engine"]["model"])]
    if placements["hidden-gap"]:
        hints.append("%d 条语音在读不到的分库里（transcript 的“看不到的消息”断档），看不到是谁发的：按内容和前后文判断说话人，"
                     "判断不了的写“发言人看不到”，不要猜。" % placements["hidden-gap"])
    if placements["unmatched"]:
        hints.append("%d 条语音对不上 transcript 里的消息，可能已撤回或删除：引用前先向用户确认。" % placements["unmatched"])
    missing = [item for item in items if item["status"] == "decoder-missing"]
    if missing:
        need = sorted({"SILK 需要 Python 包 pilk（装在 %s，或用 --pilk-python 指定）" % PILK_VENV if item["format"] == "silk"
                       else "OPUS 需要 ffmpeg" for item in missing})
        hints.append("%d 条语音缺少解码器没有转写：%s。安装前先征得用户同意。" % (len(missing), "；".join(need)))
    if counts.get("unknown-format"):
        hints.append("%d 条语音的格式没核对过，没有转写：告诉用户，不要猜内容。" % counts["unknown-format"])
    if counts.get("decode-failed") or counts.get("asr-failed"):
        hints.append("%d 条解码或识别失败：告诉用户这几条没有内容。" % (
            counts.get("decode-failed", 0) + counts.get("asr-failed", 0)))
    if truncated:
        hints.append("这段窗口的语音多于 --max，只转写了最新 %d 条：需要更早的加大 --max。" % args.max)
    return {
        "schemaVersion": SCHEMA,
        "command": "voice",
        "status": "ok",
        "target": voice_pack["target"],
        "engine": voice_pack["engine"],
        "counts": {"voices": len(items), "status": counts, "placement": placements, "truncated": truncated},
        "files": {"dir": str(out), "voice": str(json_path), "markdown": str(markdown_path), "mediaDir": str(media)},
        "hints": hints,
        "errors": ctx.errors,
    }, 0


def cmd_resolve(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    ctx = Ctx(args)
    result = resolve_target(ctx, args.target, args.kind)
    code = {"resolved": 0, "ambiguous": 3, "not_found": 4}[result["status"]]
    return dict({"schemaVersion": SCHEMA, "command": "resolve"}, **result, errors=ctx.errors), code


def cmd_doctor(args: argparse.Namespace) -> Dict[str, Any]:
    report: Dict[str, Any] = {"schemaVersion": SCHEMA, "command": "doctor", "python": sys.version.split()[0],
                              "zstd": zstd_available()}
    cli = resolve_cli(args.wdb_cli)
    report["wdbCli"] = {"found": True, "init": bool(resolve_init(cli))}
    ctx = Ctx(args)
    report["account"] = {"id": ctx.account_id, "selfResolved": bool(ctx.self_username),
                         "contactDb": ctx.contact_db.is_file(), "sessionDb": ctx.session_db.is_file(),
                         **ctx.key_coverage}
    rows = ctx.sessions(limit=1)
    report["sessionReadable"] = bool(rows)
    report["messageDatabases"] = ctx.probe_message_dbs()
    media_dbs = sorted((ctx.db_storage / "message").glob("media_*.db")) if (ctx.db_storage / "message").is_dir() else []
    for database in media_dbs:
        ctx.sql(database, "SELECT count(*) AS n FROM sqlite_master", "probe")
    try:
        voice = voice_readiness(voice_tools(args))
    except CoworkError as exc:
        voice = {"ready": False, "error": exc.message}
    voice["mediaDatabases"] = {database.name: str(database) not in ctx.unreadable for database in media_dbs}
    report["voice"] = voice
    report["errors"] = ctx.errors
    unreadable = [name for name, ok in report["messageDatabases"].items() if not ok]
    if unreadable:
        found, reason = ctx.index_sql(INDEX_PROBE, 1)
        index_ok = bool(found) and int(found[0].get("n") or 0) >= INDEX_SHARDS + 1
        report["searchIndex"] = {"readable": index_ok, "error": None if index_ok else reason or "表结构与预期不同"}
    if not rows or not ctx.contact_db.is_file():
        report["status"] = "blocked"
    elif unreadable and report["searchIndex"]["readable"]:
        report["status"] = "degraded"
        report["hint"] = ("%s 无法解密：这些分库里的消息（通常是最新的）只能从搜索索引补回带文字的部分，context 与 inbox "
                          "会自动补并标明覆盖范围；用户需要图片、语音、文件等内容时，再用 lov-wdb-cli 的 wdb_init.py status → scan/capture "
                          "补齐密钥（要退出微信、重新扫码登录）。" % "、".join(unreadable))
    elif unreadable:
        report["status"] = "degraded"
        report["hint"] = ("%s 无法解密：这些分库里的消息（通常是最新的）读不到，搜索索引也读不到（%s）。用 lov-wdb-cli 的 "
                          "wdb_init.py status → scan/capture 补齐密钥后再用。" % (
                              "、".join(unreadable), report["searchIndex"]["error"]))
    else:
        report["status"] = "ready"
    return report


def cmd_clean(args: argparse.Namespace) -> Dict[str, Any]:
    out = Path(args.out).expanduser()
    if not (out / MARKER).is_file():
        raise CoworkError("clean", "目录不是本脚本创建的上下文目录，拒绝删除。", path=str(out))
    shutil.rmtree(out)
    return {"schemaVersion": SCHEMA, "command": "clean", "status": "ok", "removed": str(out)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="微信工作搭子：为一个微信会话准备回复与协作上下文（只读，经 lov-wdb-cli）")
    parser.add_argument("--wdb-cli", help="lov-wdb-cli 的 wdb_cli.py 路径；默认读取 WDB_CLI 或常见安装位置")
    parser.add_argument("--keys", help="传给 lov-wdb-cli 的密钥清单路径")
    parser.add_argument("--account", help="多账号时限定账号（账号目录名片段）")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="检查依赖、账号与数据库可读性")

    inbox = sub.add_parser("inbox", help="列出最近会话与待回复状态（不读消息正文）")
    inbox.add_argument("--limit", type=int, default=20)
    inbox.add_argument("--kind", choices=("any", "private", "group"), default="any")
    inbox.add_argument("--unread", action="store_true", help="只看有未读的会话")
    inbox.add_argument("--since", help="只看此时间之后有消息的会话，ISO 日期或时间")
    inbox.add_argument("--sort", choices=("priority", "recent"), default="priority")
    inbox.add_argument("--include-official", action="store_true", help="包含公众号会话")
    inbox.add_argument("--no-last-sender", action="store_true", help="不查私聊最后一条的发送者（更快，但无法判断是否在等我回）")

    resolve = sub.add_parser("resolve", help="把人名、备注、群名或账号解析为候选会话")
    resolve.add_argument("--target", required=True)
    resolve.add_argument("--kind", choices=("any", "private", "group"), default="any")

    context = sub.add_parser("context", help="为一个会话写出 transcript.md 与 context.json")
    context.add_argument("--target", help="人名、备注、群名、微信号或完整账号")
    context.add_argument("--pick", help="resolve 返回的精确 username；有同名候选时必须用它")
    context.add_argument("--kind", choices=("any", "private", "group"), default="any")
    context.add_argument("--limit", type=int, default=200, help="最多取最新多少条消息（默认 200）")
    when = context.add_mutually_exclusive_group()
    when.add_argument("--date", help="只看某个本地自然日 YYYY-MM-DD")
    when.add_argument("--from", dest="start", help="开始日期或 ISO 8601 时间")
    when.add_argument("--days", type=float, help="只看最近 N 天")
    context.add_argument("--to", dest="end", help="结束日期或 ISO 8601 时间")
    context.add_argument("--query", help="只取包含关键词的消息（结果不再是连续上下文）")
    context.add_argument("--style-samples", type=int, default=20, help="抽取我在该会话里最近多少条文字发言作为语气样本，0 关闭")
    context.add_argument("--self-name", action="append", help="别人 @我 时可能用的名字，可重复")
    context.add_argument("--out", help="输出目录；默认在系统临时目录新建私有目录")

    record = sub.add_parser("record", help="读出 context 里一张聊天记录卡片的每条消息")
    record.add_argument("--context", required=True, help="context 输出的目录（files.dir）或 context.json 的路径")
    record.add_argument("--id", required=True, help="卡片的消息序号，例如 m12")
    record.add_argument("--source", choices=("auto", "message-db", "favorite"), default="auto",
                        help="auto：分库读得到就读消息库，读不到读收藏库；favorite：强制读收藏库")
    record.add_argument("--favorite", type=int, metavar="LOCAL_ID", help="用户指认的那条收藏（候选里的 localId）")
    record.add_argument("--images", action="store_true",
                        help="把卡片里的原图和缩略图解码到 record-<序号>-media/（要先在微信里点开过这张卡片）")
    record.add_argument("--out", help="输出目录；默认写进 --context 所在的私有目录")

    voice = sub.add_parser("voice", help="把 context 窗口里的语音在本机转成文字，写出 voice.md 与 voice.json")
    voice.add_argument("--context", required=True, help="context 输出的目录（files.dir）或 context.json 的路径")
    voice.add_argument("--id", action="append", help="只转写这条 [语音] 消息（m<序号>），可重复；默认窗口里全部语音")
    voice.add_argument("--max", type=int, default=VOICE_MAX, help="最多转写最新多少条（默认 %d）" % VOICE_MAX)
    voice.add_argument("--language", default="zh", help="识别语言，默认 zh；auto 为自动判断")
    voice.add_argument("--prompt", help="追加给识别器的提示，例如会话里常出现的人名、术语，用逗号隔开")
    voice.add_argument("--model", help="whisper.cpp 模型文件（ggml-*.bin）；默认读取 WHISPER_MODEL 或常见目录")
    voice.add_argument("--whisper-cli", help="whisper-cli 路径；默认读取 WHISPER_CLI 或 PATH")
    voice.add_argument("--pilk-python", help="装了 pilk 的 Python（解 SILK 用）；默认读取 COWORK_PILK_PYTHON 或 %s" % PILK_VENV)
    voice.add_argument("--out", help="输出目录；默认写进 --context 所在的私有目录")

    leakcheck = sub.add_parser("leakcheck", help="检查给第三方的成品里有没有账号、头像或媒体地址、本机路径")
    leakcheck.add_argument("files", nargs="+", metavar="FILE", help="成品文件（文本、Markdown、HTML 等）")

    clean = sub.add_parser("clean", help="删除 context 写出的目录")
    clean.add_argument("--out", required=True)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "context":
            if args.limit < 1 or args.limit > 5000:
                raise CoworkError("args", "--limit 需在 1–5000 之间")
            result, code = cmd_context(args)
        elif args.command == "record":
            result, code = cmd_record(args)
        elif args.command == "voice":
            if args.max < 1 or args.max > 500:
                raise CoworkError("args", "--max 需在 1–500 之间")
            result, code = cmd_voice(args)
        elif args.command == "leakcheck":
            result, code = cmd_leakcheck(args)
        elif args.command == "resolve":
            result, code = cmd_resolve(args)
        elif args.command == "inbox":
            result, code = cmd_inbox(args), 0
        elif args.command == "doctor":
            result, code = cmd_doctor(args), 0
        else:
            result, code = cmd_clean(args), 0
    except CoworkError as exc:
        result = {"schemaVersion": SCHEMA, "command": args.command, "status": "error",
                  "error": {"stage": exc.stage, "message": exc.message, "debug": exc.debug}}
        code = exc.exit_code
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
