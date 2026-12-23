"""Read-only adapter between WDB CLI's snapshot API and WDB Page.

The HTTP client can only select opaque ids from the session list. It never
supplies a path, account, database name, table, username or query.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

LIMIT = 160
MAX_MESSAGES = 300
PIN_MASK = 0x800  # macOS WeChat 4.x, contact.flag bit 11 (shared by chats and groups).
BACKGROUND = {
    "filehelper",
    "fmessage",
    "medianote",
    "newsapp",
    "weixin",
    "notifymessage",
    "notification_messages",
    "brandsessionholder",
    "officialaccounts",
    "folded_chats",
    "qqmail",
    "tmessage",
    "floatbottle",
    "weixinreminder",
    "message_fold",
}
PLACEHOLDERS = {
    "image": "[图片]",
    "voice": "[语音]",
    "emoji": "[表情]",
    "video": "[视频]",
    "pat": "[拍一拍]",
    "app": "[分享]",
    "xml": "[卡片]",
    "unknown": "[消息]",
}
ACCOUNT = re.compile(r"(?:wxid_[a-z0-9_-]+|gh_[a-z0-9_-]+|[\w-]+@(?:chatroom|openim|finder))", re.I)


def clean(value, limit=16000):
    """Do not let raw XML, media URLs or internal identifiers become previews."""
    text = str(value or "").replace("\x00", "").strip()
    if text.startswith(("<?xml", "<msg", "<appmsg", "<sysmsg")):
        return ""
    return ACCOUNT.sub("…", text[:limit])


def display(value, fallback):
    label = clean(value, 100)
    return fallback if not label or label == "…" else label


def tag(secret, *parts):
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()[:24]


class PageError(Exception):
    """Only fixed, safe messages may cross the HTTP boundary."""


@dataclass(frozen=True)
class Chat:
    key: str
    username: str
    tables: tuple
    name: str
    group: bool
    time: int
    preview: str
    unread: int
    muted: bool
    own: Optional[bool]
    last_id: str = ""
    pinned: bool = False

    @property
    def special(self):
        if self.username == "filehelper":
            return "文件传输助手"
        return "公众号" if self.username.startswith("gh_") else ""

    @property
    def stamp(self):
        return (self.time, self.preview, self.last_id)

    def view(self):
        return dict(
            id=self.key,
            name=self.name,
            group=self.group,
            time=self.time,
            preview=self.preview,
            unread=self.unread,
            muted=self.muted,
            own=self.own,
            pinned=self.pinned,
            special=self.special,
        )


def col(api, columns, options, default="NULL"):
    match = api.first_column(columns, options)
    return api.quote_identifier(match) if match else default


def session_rows(api, ctx, db, pins):
    table = next((t for t in ctx.tables(db) if t.lower() == "sessiontable"), None)
    if not table:
        return None
    columns = ctx.columns(db, table)
    fields = {
        "user": ["username", "user_name", "usrname"],
        "stamp": ["last_timestamp", "sort_timestamp"],
        "preview": ["summary", "last_message"],
        "unread": ["unread_count", "unread"],
        "sender": ["last_msg_sender"],
        "speaker": ["last_sender_display_name"],
        "kind": ["last_msg_type"],
        "mid": ["last_msg_local_id", "last_msg_locald_id", "last_msg_server_id", "last_msg_id"],
    }
    select = ", ".join(
        col(api, columns, keys) + " AS " + api.quote_identifier(key) for key, keys in fields.items()
    )
    hidden = col(api, columns, ["is_hidden"], "0")
    # Pin membership must be resolved BEFORE the SQL limit. A chat may have
    # been silent for years. sort_timestamp orders rows but is not a message
    # timestamp (e.g. it can change with a draft).
    user = col(api, columns, fields["user"])
    sort = col(api, columns, ["sort_timestamp"])
    priority = ""
    if pins:
        ids = ",".join(api.sql_text(uid) for uid in sorted(pins))
        priority = f"({user} IN ({ids})) DESC, "
    return db.query(
        f"SELECT {select}, {sort} AS sort_time FROM {api.quote_identifier(table)} "
        f"WHERE coalesce({hidden},0)=0 ORDER BY {priority}"
        f"coalesce(nullif(sort_time,0),stamp,0) DESC, stamp DESC, {user} "
        f"LIMIT {LIMIT * 3 + len(pins)}"
    )


def contacts(api, ctx, databases, users):
    """Only load labels for relevant rows. Avoid profile blobs and avatar URLs."""
    names, muted = {}, set()
    if not users:
        return names, muted
    ids = ",".join(api.sql_text(u) for u in sorted(users))
    for db in api.one_snapshot_at_a_time(databases):
        table = api.find_contact_table(ctx, db)
        if not table:
            continue
        cols = ctx.columns(db, table)
        user = col(api, cols, api.CONTACT_USERNAME_COLUMNS)
        fields = [api.CONTACT_REMARK_COLUMNS, api.CONTACT_NICKNAME_COLUMNS, api.CONTACT_ALIAS_COLUMNS]
        labels = ", ".join(f"{col(api, cols, candidates)} AS n{i}" for i, candidates in enumerate(fields))
        notify = col(api, cols, ["chat_room_notify", "chatroomnotify"])
        for row in db.query(
            f"SELECT {user} AS uid, {labels}, {notify} AS notify "
            f"FROM {api.quote_identifier(table)} WHERE {user} IN ({ids})"
        ):
            uid = row["uid"]
            label = next((row.get(f"n{i}") for i in range(3) if row.get(f"n{i}")), None)
            if label and uid not in names:
                names[uid] = label
            if str(row.get("notify")) == "0":
                muted.add(uid)
    return names, muted


def table_heads(api, ctx, db, wanted=None):
    """Newest speaker per known table. No message content leaves the snapshot."""
    tables = ctx.tables(db)
    source = next((t for t in tables if t.lower() == "name2id"), None)
    sender_col = col(api, ctx.columns(db, source), ["user_name", "username", "name"]) if source else "NULL"
    queries = []
    for table in tables:
        if not api.is_chat_table(table) or table.lower().endswith("_dels"):
            continue
        if wanted is not None and table.lower() not in wanted:
            continue
        cols = ctx.columns(db, table)
        if not api.valid_chat_columns(cols):
            continue
        stamp = col(api, cols, api.CHAT_TIME_COLUMNS)
        kind = col(api, cols, api.CHAT_TYPE_COLUMNS)
        direction = col(api, cols, api.CHAT_DIRECTION_COLUMNS)
        sender = col(api, cols, ["real_sender_id"])
        if sender != "NULL" and source and sender_col != "NULL":
            sender = f"(SELECT n.{sender_col} FROM {api.quote_identifier(source)} n WHERE n.rowid=m.{sender})"
        else:
            sender = "NULL"
        queries.append(
            f"SELECT * FROM (SELECT {api.sql_text(table.lower())} AS tbl, {stamp} AS ts, "
            f"{sender} AS sender, {direction} AS direction FROM {api.quote_identifier(table)} m "
            f"WHERE coalesce({kind},0)!=10000 ORDER BY ts DESC, m.rowid DESC LIMIT 1)"
        )
    for i in range(0, len(queries), 100):
        yield from db.query(" UNION ALL ".join(queries[i : i + 100]))


class Source:
    def __init__(self, api, args, secret):
        self.api, self.args, self.secret = api, args, secret
        self.identity = None
        self.watch_paths = []
        self.directory = {}
        self.pin_index = {}
        self.followed = frozenset()

    @contextlib.contextmanager
    def scope(self):
        api = self.api
        with api.Context(self.args) as ctx:
            roots = {api.storage_root(s.path) for s in ctx.specs}
            roots.discard(None)
            if len(roots) > 1:
                raise PageError("检测到多个账号，请用 --account 指定一个账号后再启动。")
            owners = {api.account_username(s.path) for s in ctx.specs}
            owners.discard(None)
            if len(owners) > 1:
                raise PageError("请为每个微信账号单独打开页面。")
            identity = tuple(sorted(str(p) for p in roots)) or tuple(sorted(str(s.path) for s in ctx.specs))
            if self.identity is not None and self.identity != identity:
                raise PageError("本机数据源已变更，请重新启动页面。")
            self.identity = identity

            # On 4.x avoid copying unrelated multi-GB media, search and Moments databases.
            def dbs(pattern):
                return [db for db in ctx.databases if re.fullmatch(pattern, db.spec.path.name, re.I)]

            sessions = dbs(r"session\.db")
            labels = dbs(r"contact\.db")
            messages = dbs(r"message_\d+\.db")
            direct = ctx.databases if self.args.database or not roots else []
            sessions = sessions or direct
            labels = labels or direct
            messages = messages or direct
            gap = any(re.fullmatch(r"message_\d+\.db", s.path.name, re.I) for s in ctx.uncovered or [])
            yield ctx, sessions, labels, messages, next(iter(owners), None), gap

    @staticmethod
    def fingerprint(path):
        sig = []
        for f in (path, Path(str(path) + "-wal")):
            try:
                s = f.stat()
                sig.append((s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns))
            except FileNotFoundError:
                sig.append(None)
            except OSError:
                return None
        return tuple(sig) if sig[0] else None

    def signature(self):
        return [self.fingerprint(path) for path in self.watch_paths]

    def pinned_users(self, ctx, databases):
        """Only exact contact ids. Cache no chat bodies and invalidate on WAL changes."""
        api, result = self.api, set()
        for db in api.one_snapshot_at_a_time(databases):
            path = db.spec.path
            before = self.fingerprint(path)
            cached = self.pin_index.get(path)
            if before and cached and cached[0] == before:
                result.update(cached[1])
                continue
            table = api.find_contact_table(ctx, db)
            if not table:
                continue
            columns = ctx.columns(db, table)
            user = col(api, columns, api.CONTACT_USERNAME_COLUMNS)
            flag = col(api, columns, ["flag"])
            if user == "NULL" or flag == "NULL":
                continue
            rows = db.query(
                f"SELECT {user} AS uid FROM {api.quote_identifier(table)} WHERE ({flag} & {PIN_MASK}) != 0"
            )
            pins = {str(row["uid"]) for row in rows if row.get("uid")}
            if before and before == self.fingerprint(path):
                self.pin_index[path] = before, pins
            result.update(pins)
        return result

    def remember(self, ctx, db, before):
        """Only exclude shards known to lack a table, never cache an open snapshot."""
        tables = ctx.cached_tables(db)
        if tables is not None and before and before == self.fingerprint(db.spec.path):
            self.directory[db.spec.path] = before, {t.lower() for t in tables}

    def possible(self, db, names, before):
        previous = self.directory.get(db.spec.path)
        return not previous or previous[0] != before or not previous[1].isdisjoint(names)

    def _fallback(self, ctx, messages, labels, owner):
        # Authorized standalone SQLite exports may have no SessionTable.
        api = self.api
        ids, heads = {}, {}
        for db in api.one_snapshot_at_a_time(labels):
            table = api.find_contact_table(ctx, db)
            if table:
                user = col(api, ctx.columns(db, table), api.CONTACT_USERNAME_COLUMNS)
                for row in db.query(f"SELECT {user} AS uid FROM {api.quote_identifier(table)} LIMIT 25000"):
                    if row.get("uid"):
                        for t in api.table_variants(str(row["uid"]))[:2]:
                            ids[t.lower()] = row["uid"]
        for db in api.one_snapshot_at_a_time(messages):
            for row in table_heads(api, ctx, db):
                table = row["tbl"]
                name = ids.get(table) or table
                stamp = api.normalize_timestamp(row["ts"]) or 0
                if stamp >= heads.get(name, {}).get("stamp", 0):
                    heads[name] = dict(
                        user=name,
                        stamp=stamp,
                        sender=row["sender"],
                        direction=row["direction"],
                        tables=tuple(api.table_variants(name)[:2]) if table in ids else (table,),
                    )
        return sorted(heads.values(), key=lambda r: -r["stamp"])

    def inbox(self):
        api = self.api
        with self.scope() as (ctx, sessions, labels, messages, owner, gap):
            pins = self.pinned_users(ctx, labels)
            followed = self.followed
            rows = None
            for db in api.one_snapshot_at_a_time(sessions):
                rows = session_rows(api, ctx, db, pins | followed)
                if rows is not None:
                    break
            if rows is None:
                if not messages:
                    raise PageError("没有可用的会话库或消息库，请检查 WDB CLI 数据源。")
                rows = self._fallback(ctx, messages, labels, owner)
            self.watch_paths = list(dict.fromkeys(db.spec.path for db in [*(sessions or messages), *labels]))
            pinned, recent, extra = {}, {}, {}
            for row in rows:
                user = str(row.get("user") or "")
                if not user or user.startswith(("@", "brandse")):
                    continue
                # Preserve the ordinary inbox scope. Explicitly pinned official
                # accounts and File Transfer Assistant are not pending DMs.
                if user == "filehelper" or user.startswith("gh_"):
                    if user not in pins:
                        continue
                elif user.lower() in BACKGROUND:
                    continue
                if user in pins:
                    pinned.setdefault(user, row)
                elif user in followed:
                    extra.setdefault(user, row)
                elif len(recent) < LIMIT:
                    recent.setdefault(user, row)
            picked = {
                **pinned,
                **dict(
                    sorted(
                        {**extra, **recent}.items(),
                        key=lambda kv: -(kv[1].get("sort_time") or kv[1].get("stamp") or 0),
                    )
                ),
            }
            names, muted = contacts(api, ctx, labels, set(picked))
            chats = []
            for user, row in picked.items():
                key = tag(self.secret, user)
                group = user.endswith("@chatroom")
                fallback = (
                    "文件传输助手"
                    if user == "filehelper"
                    else ("群聊" if group else "会话") + " " + key[:4].upper()
                )
                title = display(names.get(user), fallback)
                own = self._side(row, owner, user)
                preview = clean(row.get("preview"), 160)
                summary = display(row.get("speaker"), "") if group else ""
                if summary and preview and not preview.startswith(summary):
                    preview = summary + " · " + preview
                chats.append(
                    Chat(
                        key,
                        user,
                        row.get("tables") or tuple(api.table_variants(user)[:2]),
                        title,
                        group,
                        api.normalize_timestamp(row.get("stamp")) or 0,
                        preview,
                        max(0, int(row.get("unread") or 0)),
                        user in muted,
                        own,
                        str(row.get("mid") or ""),
                        pinned=user in pinned,
                    )
                )
            warning = "有消息分库未覆盖，最新记录可能不完整。" if gap or not messages else ""
            return chats, warning

    @staticmethod
    def _side(row, owner, user):
        if str(row.get("kind")) == "10000":
            return None
        if str(row.get("direction")) in {"0", "1"}:
            return str(row["direction"]) == "0"
        sender = row.get("sender")
        if sender and owner:
            if sender == owner:
                return True
            if sender == user or user.endswith("@chatroom"):
                return False
        return None

    def directions(self, chats, cancelled):
        """Verify only unresolved private chats, newest shard first."""
        pending = {t.lower(): c for c in chats for t in c.tables}
        api = self.api
        with self.scope() as (ctx, _, _, messages, owner, gap):

            def shard(db):
                match = re.fullmatch(r"message_(\d+)\.db", db.spec.path.name, re.I)
                return int(match[1]) if match else -1

            found = {}
            for db in api.one_snapshot_at_a_time(sorted(messages, key=shard, reverse=True)):
                if not pending or cancelled():
                    break
                before = self.fingerprint(db.spec.path)
                if not self.possible(db, pending.keys(), before):
                    continue
                for hit in table_heads(api, ctx, db, pending):
                    chat = pending.get(hit["tbl"])
                    if not chat or not chat.time or api.normalize_timestamp(hit["ts"]) != chat.time:
                        continue
                    own = self._side(hit, owner, chat.username)
                    if own is not None:
                        found[chat.key] = own
                        for t in chat.tables:
                            pending.pop(t.lower(), None)
                self.remember(ctx, db, before)
            return found

    def history(self, chat, limit, *, watch=False):
        api = self.api
        with self.scope() as (ctx, _, labels, messages, owner, gap):
            if not messages:
                raise PageError("没有可读的消息库。")
            before = {db: self.fingerprint(db.spec.path) for db in messages}
            names = {t.lower() for t in chat.tables}
            ctx.databases = [db for db in messages if self.possible(db, names, before[db])]
            hits, errors, scan = api.message_rows(
                ctx, None, None, None, None, limit, False, exact_tables=chat.tables
            )
            for db in ctx.databases:
                self.remember(ctx, db, before[db])
            senders = {str(m["senderUsername"]) for m in hits if m.get("senderUsername")}
            senders.update(
                str(m["quoted"]["senderUsername"])
                for m in hits
                if (m.get("quoted") or {}).get("senderUsername")
            )
            names, _ = contacts(api, ctx, labels, senders) if chat.group else ({}, set())

            def label(sender, own, fallback=None):
                if own is True or (sender and sender == owner):
                    return "我"
                if not chat.group and own is False:
                    return chat.name
                return display(
                    names.get(sender) or fallback,
                    "群成员 " + tag(self.secret, sender)[:4].upper() if sender else "未知",
                )

            result = []
            for m in hits:
                kind, own = m["messageType"], m["isOwn"]
                sender = m.get("senderUsername")
                if own is None and kind != "system" and sender:
                    own = self._side({"sender": sender}, owner, chat.username)
                quote = m.get("quoted")
                ref = None
                if quote:
                    qsender = quote.get("senderUsername")
                    qown = (qsender == owner) if owner and qsender else None
                    ref = dict(
                        speaker=label(qsender, qown, quote.get("senderName")),
                        text=clean(quote.get("content"), 600) or "[引用消息]",
                    )
                text = clean(m.get("text"))
                if kind in {"image", "video", "voice", "emoji", "pat"}:
                    text = PLACEHOLDERS[kind]
                elif not text or text in {"[app]", "[xml]", "[unknown]"}:
                    text = PLACEHOLDERS.get(kind, "[消息]")
                if kind == "system" and text == "[系统消息]":
                    text = "系统消息"
                identity = tag(self.secret, chat.username, m["source"], m["timestampUnix"])
                result.append(
                    dict(
                        id=identity,
                        time=m["timestampUnix"] or 0,
                        own=own,
                        speaker="系统" if kind == "system" else label(sender, own),
                        type=kind,
                        text=text,
                        quote=ref,
                    )
                )
            warning = ""
            if errors or gap:
                warning = "部分记录未能读取，请在微信核对最新消息。"
            behind = chat.time and (not result or result[-1]["time"] < chat.time)
            if behind:
                warning = "最新消息未读到，请在微信核对后再回复。"
            history = dict(
                messages=result, more=bool(scan.get("truncated") and len(hits) == limit), warning=warning
            )
            # Private watch metadata never enters the visible chat or the HTTP response.
            if watch and behind:
                history["lagging"] = {db.spec.path: sig for db, sig in before.items()}
            return history
