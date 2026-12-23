"""Synthetic SQLite fixture, never a fallback for a failed local connection."""

from __future__ import annotations

import datetime as dt
import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

# Minutes ago, speaker, message. All identities and messages are fictional.
THREADS = [
    (
        "xiayu",
        "夏予",
        2,
        [
            (125, "夏予", "上次说的那家独立书店，我去问过了。"),
            (122, "我", "靠窗那排的位置够吗？想让大家围着一张桌子聊。"),
            (116, "夏予", "够的，长桌刚好能坐 8 个人。"),
            (74, "我", "那就定周六吧，我来做邀请卡。"),
            (16, "夏予", "我把场地照片也发你了。"),
            (5, "夏予", "店主说下午两点和四点都可以。"),
            (2, "夏予", "周六的读书会，你更想约几点？"),
        ],
    ),
    (
        "design@chatroom",
        "微光设计组",
        3,
        [
            (92, "顾言", "两版封面都放到共享文件夹了。"),
            (80, "我", "我更喜欢第二版，标题可以再松一点。"),
            (43, "苏青", "改好了，留白比刚才多了一些。"),
            (21, "顾言", "印厂今天六点截稿。"),
            (8, "苏青", "@我 最后再帮忙看下封面的字距？"),
        ],
    ),
    (
        "lin",
        "林澈",
        0,
        [
            (91, "我", "这周我们先把采访提纲过一遍？"),
            (68, "林澈", "好啊，想先聊聊你开始做播客的那段经历。"),
            (15, "林澈", "采访提纲我整理好了，方便时看一下。"),
        ],
    ),
    (
        "qiao",
        "乔安",
        1,
        [
            (86, "乔安", "展览的邀请函收到了，谢谢你。"),
            (78, "我", "到门口报名字就好。"),
            (26, "乔安", "我带一位朋友过来可以吗？"),
        ],
    ),
    (
        "walk@chatroom",
        "城市漫步小队",
        0,
        [
            (182, "路遥", "周日从白塔出发，沿河走到美术馆。"),
            (50, "许嘉", "我把路线图放在群公告里了。"),
        ],
    ),
    (
        "ye",
        "叶知秋",
        0,
        [
            (170, "叶知秋", "新一批样书到了，寄到之前的地址吗？"),
            (68, "我", "我确认一下，晚点回你。"),
        ],
    ),
    (
        "ji",
        "季然",
        0,
        [
            (148, "季然", "要不要一起去看看新展？"),
            (123, "季然", "下周二或周三我都在。"),
        ],
    ),
    (
        "ying",
        "沈映",
        0,
        [
            (1560, "沈映", "录音整理好啦，发你一份。"),
            (1510, "我", "收到了，谢谢！"),
        ],
    ),
]


def create(root: Path, *, pinned=False) -> Path:
    path = root / "demo.db"
    now = int(dt.datetime.now().timestamp())
    with closing(sqlite3.connect(str(path))) as db, db:
        db.execute(
            "CREATE TABLE SessionTable(username,summary,unread_count,last_timestamp,"
            "last_msg_sender,last_sender_display_name,is_hidden,last_msg_type)"
        )
        db.execute("CREATE TABLE WCContact(m_nsUsrName TEXT, nickname TEXT, chat_room_notify INTEGER)")
        db.execute("CREATE TABLE Name2Id(user_name TEXT)")
        names = {"我": 1}
        db.execute("INSERT INTO Name2Id(rowid, user_name) VALUES (1,'demo-self')")
        for user, title, unread, messages in THREADS:
            db.execute("INSERT INTO WCContact VALUES (?,?,?)", (user, title, int(user != "walk@chatroom")))
            table = "Msg_" + hashlib.md5(user.encode()).hexdigest()
            db.execute(f"CREATE TABLE {table}(create_time,local_type,message_content,mesdes,real_sender_id)")
            for index, (minutes, speaker, body) in enumerate(messages):
                own = speaker == "我"
                ident = "demo-self" if own else (user if speaker == title else "guest-" + str(len(names)))
                if speaker not in names:
                    names[speaker] = len(names) + 1
                    db.execute("INSERT INTO Name2Id(rowid,user_name) VALUES (?,?)", (names[speaker], ident))
                    if speaker != title:
                        db.execute("INSERT INTO WCContact VALUES (?,?,1)", (ident, speaker))
                timestamp = now - minutes * 60
                text, kind = body, 1
                if (user, index) == ("xiayu", 2):
                    text = (
                        "<msg><appmsg><type>57</type><title>" + body + "</title><refermsg>"
                        "<displayname>我</displayname><content>"
                        + messages[1][2]
                        + "</content></refermsg></appmsg></msg>"
                    )
                    kind = 49
                db.execute(
                    f"INSERT INTO {table} VALUES (?,?,?,?,?)",
                    (timestamp, kind, text, int(not own), names[speaker]),
                )
            db.execute(
                "INSERT INTO SessionTable VALUES (?,?,?,?,?,?,0,?)",
                (user, body, unread, timestamp, "demo-self" if own else ident, speaker, kind),
            )
        if pinned:
            db.execute("ALTER TABLE WCContact ADD COLUMN flag INTEGER DEFAULT 0")
            db.execute("UPDATE WCContact SET flag=2051 WHERE m_nsUsrName IN ('xiayu','design@chatroom','ye')")
    return path


def append(path, user, own=False):
    """Exercise real filesystem notifications on the private demo database only."""
    if user not in {r[0] for r in THREADS}:
        raise ValueError("fixture only")
    with closing(sqlite3.connect(str(path))) as db, db:
        current = db.execute("SELECT last_timestamp FROM SessionTable WHERE username=?", (user,)).fetchone()
        stamp = max(int(dt.datetime.now().timestamp()), current[0] + 1)
        table = "Msg_" + hashlib.md5(user.encode()).hexdigest()
        body = "收到，我来确认。" if own else "周六读书会可以改到四点吗？"
        sender = (
            1
            if own
            else db.execute(f"SELECT real_sender_id FROM {table} WHERE mesdes=1 LIMIT 1").fetchone()[0]
        )
        db.execute(f"INSERT INTO {table} VALUES (?,?,?,?,?)", (stamp, 1, body, int(not own), sender))
        db.execute(
            "UPDATE SessionTable SET summary=?,last_timestamp=?,last_msg_sender=?,last_msg_type=1 WHERE username=?",
            (body, stamp, "demo-self" if own else user, user),
        )
