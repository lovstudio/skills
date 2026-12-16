#!/usr/bin/env python3
"""微信头像时光机：从群头像里找回本人用过的旧头像。

微信只能看到上一张头像，但群头像会把成员当时的头像拼进去。很多老群后来没再更新，
旧头像就留在里面。成员名单里排第几，九宫格里就是第几格，把本人那一格切出来即可。

只经 lov-wdb-cli 的隔离副本读联系人库和头像缓存，不读聊天内容，不在微信目录里写东西；
唯一的联网动作是向微信的头像服务器下载群头像。

子命令：
  check    看看这个账号大概能找回多少（不下载）
  recover  下载群头像、切格、归组、核对、定日期，结果写进工作目录；中断后重跑会接着做
  wall     按工作目录里的 avatars.json 拼总览图、导出单张
  verify   核对产物
  clean    删除工作目录

每个命令向标准输出打印一份 JSON，进度走标准错误；退出码 0 成功，1 出错（看 error.stage），2 核对没过。
"""
import argparse
import bisect
import collections
import concurrent.futures
import datetime
import email.utils
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except ImportError:
    print(json.dumps({"ok": False, "error": {
        "stage": "dependency", "message": "缺少 Pillow 或 NumPy",
        "install": "python3 -m pip install --user pillow numpy"}}, ensure_ascii=False))
    sys.exit(1)

SCHEMA = "lov-wdb-avatar-history/v1"
MARKER = ".lov-wdb-avatar-history"
DAY = 86400
GRID_MEMBERS = 9          # 群头像最多拼 9 个人
MEMBER_BYTES = 4096       # 每个群的成员数据只读开头这么多，够放 9 个人
DOWNLOAD_WORKERS = 4
ICON_HOSTS = ("wx.qlogo.cn", "mmhead.c2c.wechat.com", "mmhead.hk.wechat.com")

SAME_PICTURE = 16.0       # 两个格子的平均色差小于它，算同一张头像；实际取值见 split_threshold
SAME_PERSON = 15.0        # 核对旁边的格子是不是某个成员
WELL_SEEN = 10            # 在这么多个群里都出现过，就不用再核对是不是本人

# 微信在这两段时间批量搬过旧群头像：图是更早拼的，服务器日期却是搬家那天，不能用来定日期。
KNOWN_MOVES = (("2023-07-11", "2023-08-13"), ("2024-03-06", "2024-03-27"))

# 两种尺寸的九宫格：139 像素版是方角，144 像素版是圆角。数字是格子的边长和起点。
GRID = {
    139: {"big": 62, "bigAt": (5, 72), "bigMid": 38, "small": 39, "smallAt": (6, 50, 94), "pairAt": (28, 72), "oneAt": 50, "radius": 0},
    144: {"big": 63, "bigAt": (6, 75), "bigMid": 40, "small": 42, "smallAt": (6, 51, 96), "pairAt": (28, 73), "oneAt": 51, "radius": 6},
}
GRID_BACKGROUND = (222, 222, 224)

# 产物里不允许出现的内容。
LEAKS = {"account": rb"wxid_[0-9a-z]{6,}", "group": rb"\d{6,}@chatroom", "home": re.escape(os.path.expanduser("~")).encode()}


class HistoryError(Exception):
    def __init__(self, stage, message, **detail):
        super().__init__(message)
        self.stage = stage
        self.detail = detail


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return code


def say(message):
    print(message, file=sys.stderr, flush=True)


def scrub(text):
    """报错里不带家目录和账号。"""
    text = str(text or "").replace(os.path.expanduser("~"), "~")
    return re.sub(r"wxid_[0-9a-z]+(_[0-9a-f]{4})?", "wxid_***", text)[-300:]


# ---------------------------------------------------------------- 取数：lov-wdb-cli

def find_wdb_cli(explicit=None):
    candidates = [explicit, os.environ.get("WDB_CLI")]
    for host in (".agents", ".claude", ".codex"):
        candidates.append(os.path.expanduser("~/%s/skills/lov-wdb-cli/skills/wdb-query/scripts/wdb_cli.py" % host))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return os.path.realpath(candidate)
    raise HistoryError("dependency", "找不到 lov-wdb-cli；请先安装它并准备好密钥，或用 --wdb-cli 指定 wdb_cli.py")


def run_json(command, stage):
    done = subprocess.run(command, capture_output=True, text=True)
    text = done.stdout.strip() or done.stderr.strip()
    try:
        payload = json.loads(text)
    except ValueError:
        raise HistoryError(stage, "命令没有返回 JSON", exitCode=done.returncode, tail=scrub(text))
    if payload.get("error") or done.returncode not in (0, 1):
        debug = payload.get("debug") or {}
        raise HistoryError(stage, scrub(payload.get("error") or "命令失败"), exitCode=done.returncode,
                           cause=debug.get("stage"), reason=scrub(debug.get("error")))
    return payload


def varint(data, at):
    shift = value = 0
    while at < len(data) and shift < 64:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, at
        shift += 7
    return None, at


def protobuf_fields(data):
    """逐个读出 protobuf 字段；数据被截断时停在最后一个完整的字段。"""
    at = 0
    while at < len(data):
        key, at = varint(data, at)
        if key is None:
            return
        kind = key & 7
        if kind == 0:
            value, at = varint(data, at)
            if value is None:
                return
            yield key >> 3, value
        elif kind == 2:
            size, at = varint(data, at)
            if size is None or at + size > len(data):
                return
            yield key >> 3, data[at:at + size]
            at += size
        elif kind == 5:
            at += 4
        elif kind == 1:
            at += 8
        else:
            return


def member_names(data):
    """群成员名单：字段 1 逐个是成员，其中的子字段 1 是账号。"""
    names = []
    for number, value in protobuf_fields(data):
        if number != 1 or not isinstance(value, bytes):
            continue
        for inner, name in protobuf_fields(value):
            if inner == 1 and isinstance(name, bytes):
                names.append(name.decode("utf-8", "replace"))
                break
    return names


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def is_picture(data):
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"


class WeChatSource:
    """本机微信数据的只读来源。"""

    def __init__(self, wdb_cli=None, account=None):
        self.cli = find_wdb_cli(wdb_cli)
        self.account = self._account(account)
        self.opener = urllib.request.build_opener(_NoRedirect)

    def _account(self, fragment):
        wdb_init = os.environ.get("WDB_INIT") or os.path.normpath(
            os.path.join(os.path.dirname(self.cli), "..", "..", "wdb-init", "scripts", "wdb_init.py"))
        status = run_json([sys.executable, wdb_init, "status"], "account")
        accounts = [a["account"] for a in status.get("accounts", []) if a.get("keyCount")]
        if fragment:
            accounts = [a for a in accounts if fragment.lower() in a.lower()]
        if len(accounts) != 1:
            raise HistoryError("account", "没有可读的微信账号，请先用 lov-wdb-cli 准备密钥" if not accounts
                               else "有多个可读的微信账号，请用 --account 指定一个", candidates=len(accounts))
        return accounts[0]

    def _sql(self, database, query, limit=1000000):
        return run_json([sys.executable, self.cli, "--account", self.account, "sql", "--database", database,
                         "--query", query, "--limit", str(limit), "--format", "json"], "read").get("data") or []

    def load(self):
        """返回 {"me": 本人账号, "groups": [...]}；群带成员名单前 9 位、头像地址、联系人编号和公告时间。"""
        columns = "r.username AS room, hex(substr(r.ext_buffer, 1, %d)) AS head, length(r.ext_buffer) AS size, c.id AS cid, c.small_head_url AS url" % MEMBER_BYTES
        tables = "chat_room r LEFT JOIN contact c ON c.username = r.username"
        try:
            rows = self._sql("contact.db", "SELECT %s, d.announcement_publish_time_ AS announced FROM %s "
                             "LEFT JOIN chat_room_info_detail d ON d.username_ = r.username" % (columns, tables))
        except HistoryError as error:
            if "no such" not in str(error.detail.get("reason")):
                raise
            rows = self._sql("contact.db", "SELECT %s FROM %s" % (columns, tables))   # 有的版本没有公告表
        groups = []
        for row in rows:
            names = member_names(bytes.fromhex(row.get("head") or ""))
            whole = (row.get("size") or 0) <= MEMBER_BYTES
            announced = int(row.get("announced") or 0)
            groups.append({"room": row["room"], "members": names[:GRID_MEMBERS], "count": len(names) if whole else None,
                           "cid": row.get("cid"), "url": row.get("url") or "", "announced": announced if announced > 1200000000 else None})
        return {"me": self._own_name(groups), "groups": groups}

    def _own_name(self, groups):
        name = re.sub(r"_[0-9a-f]{4}$", "", self.account)
        if any(name in g["members"] for g in groups):
            return name
        rows = self._sql("contact.db", "SELECT n.username AS name, COUNT(*) AS n FROM chatroom_member m JOIN name2id n ON n.rowid = m.member_id "
                         "GROUP BY n.username ORDER BY n DESC LIMIT 1")   # 本人在自己所有的群里，出现次数最多
        if not rows:
            raise HistoryError("account", "认不出这个账号在群里的身份")
        return rows[0]["name"]

    def cached(self, names):
        """本机缓存里的头像（群的或人的）。"""
        found, names = {}, sorted(set(names))
        for start in range(0, len(names), 4000):
            quoted = ",".join("'%s'" % n.replace("'", "''") for n in names[start:start + 4000])
            for row in self._sql("head_image.db", "SELECT username AS name, hex(image_buffer) AS picture FROM head_image WHERE username IN (%s)" % quoted):
                data = bytes.fromhex(row.get("picture") or "")
                if is_picture(data):
                    found[row["name"]] = data
        return found

    def own_avatar(self, me):
        """账号现在的头像：服务器上的大图，拿不到就用本机缓存。"""
        rows = self._sql("contact.db", "SELECT big_head_url AS url FROM contact WHERE username = '%s'" % me.replace("'", "''"), 1)
        if rows and rows[0].get("url"):
            data, _, _ = self.download(rows[0]["url"])
            if data:
                return data
        return self.cached([me]).get(me)

    def download(self, url):
        """返回（图片, 服务器上的生成时间, 状态）。"""
        parts = urllib.parse.urlsplit(url)
        if parts.hostname not in ICON_HOSTS:
            return None, None, "noAddress"
        request = urllib.request.Request(urllib.parse.urlunsplit(("https",) + tuple(parts)[1:]), headers={"User-Agent": "Mozilla/5.0"})
        for attempt in range(3):
            try:
                with self.opener.open(request, timeout=20) as reply:
                    if reply.headers.get("X-ErrNo"):   # 地址失效时服务器会返回一张默认图
                        return None, None, "expired"
                    data, stamp = reply.read(4 << 20), reply.headers.get("Last-Modified")
                if not is_picture(data):
                    return None, None, "notPicture"
                return data, int(email.utils.parsedate_to_datetime(stamp).timestamp()) if stamp else None, "ok"
            except urllib.error.HTTPError as error:
                return None, None, "http%d" % error.code
            except Exception:   # 断线、超时、半截数据：歇一下再试
                time.sleep(0.6 * (attempt + 1))
        return None, None, "network"


# ---------------------------------------------------------------- 群头像：排布与切格

def cell_boxes(size):
    g = GRID[size]
    ends, mid, full, pair, one = g["bigAt"], g["bigMid"], g["smallAt"], g["pairAt"], g["oneAt"]

    def big(x, y):
        return x, y, x + g["big"], y + g["big"]

    def small(x, y):
        return x, y, x + g["small"], y + g["small"]

    return {
        1: [big(mid, mid)],
        2: [big(x, mid) for x in ends],
        3: [big(mid, ends[0])] + [big(x, ends[1]) for x in ends],
        4: [big(x, y) for y in ends for x in ends],
        5: [small(x, pair[0]) for x in pair] + [small(x, pair[1]) for x in full],
        6: [small(x, y) for y in pair for x in full],
        7: [small(one, full[0])] + [small(x, y) for y in full[1:] for x in full],
        8: [small(x, full[0]) for x in pair] + [small(x, y) for y in full[1:] for x in full],
        9: [small(x, y) for y in full for x in full],
    }


BOXES = {size: cell_boxes(size) for size in GRID}


def _outside_masks():
    masks = {}
    for size, layouts in BOXES.items():
        for count, boxes in layouts.items():
            mask = np.ones((size, size), bool)
            for x0, y0, x1, y1 in boxes:
                mask[y0 - 1:y1 + 1, x0 - 1:x1 + 1] = False
            masks[size, count] = mask
    return masks


OUTSIDE = _outside_masks()


def cell_count(pixels):
    """看图判断拼了几格：格子外面应该全是底色，每一格里都应该有内容。不能按现在的群人数算，人数会变。"""
    size = pixels.shape[0]
    ink = np.abs(pixels - np.array(GRID_BACKGROUND)).max(axis=2) > 22
    best = None
    for count, boxes in BOXES[size].items():
        empty = sum(ink[y0:y1, x0:x1].mean() < 0.03 for x0, y0, x1, y1 in boxes)
        score = ink[OUTSIDE[size, count]].mean() * 3 + empty * 0.5
        if best is None or score < best[0]:
            best = (score, count)
    return best[1]


def split_icon(data):
    """把一张群头像切成格子；尺寸没见过或打不开时返回 None。"""
    try:
        image = Image.open(io.BytesIO(data))
        if image.size[0] != image.size[1] or image.size[0] not in GRID:
            return None
        image = image.convert("RGB")
    except Exception:
        return None
    boxes = BOXES[image.size[0]][cell_count(np.asarray(image).astype(np.int16))]
    return [image.crop(box) for box in boxes]


def fingerprint(image):
    """四边各裁 10%，缩到 16×16。"""
    width, height = image.size
    margin = max(2, int(width * 0.1))
    inner = image.crop((margin, margin, width - margin, height - margin)).resize((16, 16), Image.LANCZOS)
    return np.asarray(inner, np.float32).ravel()


def difference(a, b):
    return float(np.abs(a - b).mean())


# ---------------------------------------------------------------- 归组

def spanning_edges(prints):
    """最小生成树的边，从短到长：(色差, i, j)。"""
    total = len(prints)
    if total < 2:
        return []
    nearest, parent = np.full(total, np.inf), np.zeros(total, int)
    done, current, edges = np.zeros(total, bool), 0, []
    for _ in range(total - 1):
        done[current] = True
        distance = np.abs(prints - prints[current]).mean(axis=1)
        closer = ~done & (distance < nearest)
        nearest[closer], parent[closer] = distance[closer], current
        current = int(np.where(done, np.inf, nearest).argmin())
        edges.append((float(nearest[current]), int(parent[current]), current))
    return sorted(edges)


def split_threshold(edges, low=10.0, high=24.0):
    """“同一张”和“不同张”之间有一段空档，把界线放在空档正中；没有明显空档就用默认值。"""
    marks = [low] + [e[0] for e in edges if low < e[0] < high] + [high]
    gap, at = max((b - a, (a + b) / 2) for a, b in zip(marks, marks[1:]))
    return at if gap >= 1.5 else SAME_PICTURE


def group_pictures(prints, threshold=None):
    edges = spanning_edges(prints)
    if threshold is None:
        threshold = split_threshold(edges)
    root = list(range(len(prints)))

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for distance, i, j in edges:
        if distance < threshold:
            root[find(i)] = find(j)
    groups = collections.defaultdict(list)
    for i in range(len(prints)):
        groups[find(i)].append(i)
    return sorted(groups.values(), key=len, reverse=True), threshold


def fill_corners(pixels, radius):
    """圆角格子的四个角是底色，用紧挨着的像素补上。"""
    size = pixels.shape[0]
    for row in range(radius):
        inset = int(np.ceil(radius - np.sqrt(max(0.0, radius ** 2 - (radius - row - 0.5) ** 2)))) + 1
        for y in (row, size - 1 - row):
            pixels[y, :inset] = pixels[y, inset]
            pixels[y, size - inset:] = pixels[y, size - inset - 1]
    return pixels


def portrait(cells):
    """同一张头像的多个格子合成一张：取最大的尺寸，去掉偏差大的，再取平均，噪点会少很多。"""
    for width, radius in ((62, 0), (63, 6), (42, 4), (39, 0)):
        same = [c for c in cells if c.size[0] == width]
        if same:
            break
    stack = np.stack([np.asarray(c, np.float32) for c in same])
    off = np.abs(stack - np.median(stack, axis=0)).mean(axis=(1, 2, 3))
    mean = stack[off <= max(6.0, float(np.median(off)) * 1.8)].mean(axis=0)
    if radius:
        mean = fill_corners(mean, radius)
    return Image.fromarray(np.clip(mean + 0.5, 0, 255).astype(np.uint8))


# ---------------------------------------------------------------- 核对是不是本人

class Neighbours:
    """用旁边几格核对成员顺序有没有错位。别人的格子只在内存里比一比，不保存。"""

    def __init__(self, me, icons, faces):
        self.me, self.icons = me, icons
        self.known = collections.defaultdict(list)
        for room, icon in icons.items():
            for name, print_ in zip(icon["members"], icon["prints"]):
                if name != me:
                    self.known[name].append((room, print_))
        for name, print_ in faces.items():
            self.known[name].append((None, print_))

    def looks_like(self, name, room, print_):
        return any(other != room and difference(print_, seen) < SAME_PERSON for other, seen in self.known.get(name, ()))

    def judge(self, rooms):
        """返回 confirmed（确认）、unsure（待确认）或 rejected（是别人）。"""
        if len(rooms) >= WELL_SEEN or any(self.icons[r]["count"] == 1 for r in rooms):
            return "confirmed"
        in_place = shifted = borrowed = 0
        for room in rooms:
            icon = self.icons[room]
            others = [n for n in icon["members"] if n != self.me]
            for name, print_ in zip(icon["members"], icon["prints"]):
                if name == self.me:
                    borrowed += any(self.looks_like(n, room, print_) for n in others)
                elif self.looks_like(name, room, print_):
                    in_place += 1
                elif any(self.looks_like(n, room, print_) for n in others if n != name):
                    shifted += 1
        # 本人那一格多半像别人，或者旁边错位的比对上的多。只在个别群里像别人不算：可能是那个人的格子在别处错位，切到了本人
        if borrowed * 2 > len(rooms) or shifted > in_place:
            return "rejected"
        if in_place or len(rooms) >= 3:
            return "confirmed"
        return "unsure"


# ---------------------------------------------------------------- 定日期

def utc(day):
    return int(datetime.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc).timestamp())


def moved_spans(seen):
    """不能信服务器日期的时间段：已知的两段，加上一周内好几张头像来回交错的（像是又一次批量搬家）。"""
    spans = [(utc(a), utc(b)) for a, b in KNOWN_MOVES]
    plain = [(t, a) for t, a in sorted(seen) if not any(x <= t < y for x, y in spans)]
    for start in range(len(plain)):
        week = [a for t, a in plain[start:start + 400] if t < plain[start][0] + 7 * DAY]
        switches = sum(x != y for x, y in zip(week, week[1:]))
        if switches - (len(set(week)) - 1) >= 4:
            spans.append((plain[start][0], plain[start + len(week) - 1][0] + 1))
    return spans


def date_by_icons(seen):
    """seen 是 [(服务器日期, 头像编号)]。返回 {头像编号: (最早出现的时间, 精度)} 和可信日期的列表。"""
    spans = moved_spans(seen)
    trusted, moved = [], collections.Counter()
    for t, avatar in sorted(seen):
        if any(x <= t < y for x, y in spans):
            moved[avatar] += 1
        else:
            trusted.append((t, avatar))
    times = collections.defaultdict(list)
    for t, avatar in trusted:
        times[avatar].append(t)
    dated = {}
    for avatar, marks in times.items():
        if len(marks) == 1 and moved[avatar]:
            continue   # 大多是搬家时的旧图，只有一张例外，说明不了什么
        first = marks[0]
        before = [t for t, a in trusted if t < first and a != avatar]
        gap = (first - before[-1]) / DAY if before else None
        precision = "year" if gap is None or gap > 31 else "day" if gap <= 7 else "month"
        dated[avatar] = (first, precision)
    return dated, [t for t, _ in trusted], spans


def rank_correlation(pairs):
    ranks = [np.argsort(np.argsort([p[side] for p in pairs])).astype(float) for side in (0, 1)]
    return float(np.corrcoef(ranks[0], ranks[1])[0, 1])


def longest_rise(points):
    """从 (编号, 时间) 里挑出最长的一串只升不降的点，其余当作例外。"""
    tails, tail_at, previous = [], [], [None] * len(points)
    for i, (_, t) in enumerate(points):
        at = bisect.bisect_right(tails, t)
        if at == len(tails):
            tails.append(t)
            tail_at.append(i)
        else:
            tails[at], tail_at[at] = t, i
        previous[i] = tail_at[at - 1] if at else None
    chain, i = [], tail_at[-1] if tail_at else None
    while i is not None:
        chain.append(points[i])
        i = previous[i]
    return chain[::-1]


class SyncOrder:
    """更早的头像没有可信日期，靠联系人编号排先后。

    微信批量同步群的时候，编号大致按群最后一次变动的先后来。是不是真的这样，拿有日期的群头像检验：
    编号连成片、有日期的群不少于 30 个、两者先后一致，这一片才可用。年份由片内的群公告时间和有日期的群头像插出来。
    """

    def __init__(self, groups, dated_icons):
        numbered = sorted((g["cid"], g["room"], g["announced"]) for g in groups if g["cid"])
        self.cid = {room: cid for cid, room, _ in numbered}
        runs = []
        for item in numbered:
            if not runs or item[0] - runs[-1][-1][0] > 100:
                runs.append([])
            runs[-1].append(item)
        self.runs = []
        for run in runs:
            pairs = [(cid, dated_icons[room]) for cid, room, _ in run if room in dated_icons]
            if len(pairs) < 30 or not rank_correlation(pairs) >= 0.8:
                continue
            points = sorted(pairs + [(cid, announced) for cid, _, announced in run if announced])
            self.runs.append({"low": run[0][0], "high": run[-1][0], "chain": longest_rise(points)})

    def estimate(self, rooms):
        """返回（推算的时间, 编号），排不出来时返回 None。"""
        best = None
        for run in self.runs:
            ids = sorted(self.cid[r] for r in rooms if run["low"] <= self.cid.get(r, -1) <= run["high"])
            if ids and (best is None or len(ids) > len(best[0])):
                best = (ids, run["chain"])
        if best is None:
            return None
        ids, chain = best
        at = ids[(len(ids) - 1) // 4]   # 群之后还可能因为改名等原因再变动，取偏早的
        return int(np.interp(at, [c for c, _ in chain], [t for _, t in chain])), at


def fit_timeline(t, marks, reach=90 * DAY):
    """有日期的群头像连续覆盖的时间段里，用的是哪张都清楚。推算的时间落在段首附近就退到段前，落得太深说明推算不准，返回 None。"""
    at = bisect.bisect_right(marks, t)
    if at == 0 or (at < len(marks) and marks[at] - marks[at - 1] > reach):
        return t
    start = at - 1
    while start > 0 and marks[start] - marks[start - 1] <= reach:
        start -= 1
    return marks[start] - DAY if t - marks[start] <= reach else None


# ---------------------------------------------------------------- 工作目录

def open_work(path, create=False):
    path = os.path.abspath(os.path.expanduser(path))
    if re.search(r"xwechat_files|com\.tencent", path):
        raise HistoryError("work", "工作目录不能放在微信的数据目录里")
    marker = os.path.join(path, MARKER)
    if create and not os.path.exists(marker):
        if os.path.isdir(path) and os.listdir(path):
            raise HistoryError("work", "工作目录不是空的，也不是本工具建的，换一个")
        os.makedirs(path, exist_ok=True)
        os.chmod(path, 0o700)
        with open(marker, "w", encoding="utf-8") as handle:
            handle.write(SCHEMA + "\n")
    if not os.path.exists(marker):
        raise HistoryError("work", "这不是本工具的工作目录，先运行 recover")
    return path


def write_json(path, payload):
    with open(path + ".part", "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
    os.replace(path + ".part", path)


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_avatars(work):
    path = os.path.join(work, "avatars.json")
    if not os.path.exists(path):
        raise HistoryError("work", "还没有结果，先运行 recover")
    return [a for a in read_json(path)["avatars"] if a.get("status") in ("confirmed", "unsure")]


# ---------------------------------------------------------------- recover

def my_groups(account):
    return [g for g in account["groups"] if account["me"] in g["members"]]


def may_recover(state):
    """断网、限流、服务器出错：过一会儿可能就好。"""
    return state in ("network", "http429") or state.startswith("http5")


def collect_icons(source, groups, work):
    """下载群头像；没下载到的用本机缓存补。返回 {群: (图片, 日期)} 和计数。已下载的下次不再下载。"""
    folder = os.path.join(work, "icons")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    index_path = os.path.join(folder, "index.json")
    index = read_json(index_path) if os.path.exists(index_path) else {}

    def key(room):
        return hashlib.sha1(room.encode()).hexdigest()[:16]

    def save(room, data, when):
        with open(os.path.join(folder, key(room)), "wb") as handle:
            handle.write(data)
        index[key(room)] = when

    todo = [g for g in groups if key(g["room"]) not in index]
    failed, counts = {}, collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(DOWNLOAD_WORKERS) as pool:
        jobs = {pool.submit(source.download, g["url"]): g["room"] for g in todo}
        for done, job in enumerate(concurrent.futures.as_completed(jobs), 1):
            data, when, state = job.result()
            if data:
                save(jobs[job], data, when)
            else:
                failed[jobs[job]] = state
                counts[state] += 1
            if done % 200 == 0 or done == len(jobs):
                say("下载群头像 %d/%d" % (done, len(jobs)))
                write_json(index_path, index)
    icons = {}
    for room, data in (source.cached(failed) if failed else {}).items():
        if may_recover(failed[room]):
            icons[room] = (data, None)   # 缓存没有日期，先顶着用；不记进 index，下次重跑还会下载
        else:
            save(room, data, None)
    write_json(index_path, index)
    for g in groups:
        if key(g["room"]) in index:
            with open(os.path.join(folder, key(g["room"])), "rb") as handle:
                icons[g["room"]] = (handle.read(), index[key(g["room"])])
    return icons, counts


def is_same_avatar(a, b):
    return difference(fingerprint(a.convert("RGB")), fingerprint(b.convert("RGB"))) < SAME_PICTURE


def square(image):
    side = min(image.size)
    return image if image.size[0] == image.size[1] else ImageOps.fit(image, (side, side), Image.LANCZOS)


def recover(source, work, threshold=None):
    say("读取群名单")
    account = source.load()
    me, groups = account["me"], my_groups(account)
    if not groups:
        raise HistoryError("recover", "这个账号没有一个群把本人排在名单前 9 位，这个办法用不上", groups=len(account["groups"]))
    pictures, missing = collect_icons(source, groups, work)

    say("切出本人那一格")
    icons, skipped = {}, collections.Counter()
    for g in groups:
        if g["room"] not in pictures:
            skipped["noIcon"] += 1
            continue
        data, when = pictures[g["room"]]
        cells = split_icon(data)
        position = g["members"].index(me)
        if cells is None:
            skipped["unknownSize"] += 1
        elif position >= len(cells):
            skipped["notInIcon"] += 1   # 拼这张图的时候本人还排在后面
        else:
            icons[g["room"]] = {"members": g["members"], "count": g["count"], "when": when, "cell": cells[position],
                                "prints": [fingerprint(c) for c in cells], "mine": position}
    if not icons:
        raise HistoryError("recover", "一张能用的群头像都没拿到", skipped=dict(skipped), download=dict(missing))

    say("归组、核对")
    rooms = sorted(icons)
    clusters, limit = group_pictures(np.stack([icons[r]["prints"][icons[r]["mine"]] for r in rooms]), threshold)
    clusters = [[rooms[i] for i in c] for c in clusters]
    strangers = {n for c in clusters if len(c) < WELL_SEEN for r in c for n in icons[r]["members"] if n != me}
    faces = {}
    for name, data in (source.cached(strangers) if strangers else {}).items():
        try:
            faces[name] = fingerprint(Image.open(io.BytesIO(data)).convert("RGB"))
        except Exception:
            continue
    neighbours = Neighbours(me, icons, faces)
    avatars, rejected = [], 0
    for cluster in clusters:
        verdict = neighbours.judge(cluster)
        if verdict == "rejected":
            rejected += 1
        else:
            avatars.append({"rooms": cluster, "status": verdict, "picture": portrait([icons[r]["cell"] for r in cluster])})

    say("定日期")
    seen = [(icons[r]["when"], i) for i, a in enumerate(avatars) for r in a["rooms"] if icons[r]["when"]]
    dated, marks, spans = date_by_icons(seen)
    trusted = {r: icon["when"] for r, icon in icons.items() if icon["when"] and not any(x <= icon["when"] < y for x, y in spans)}
    order = SyncOrder(account["groups"], trusted)
    for i, avatar in enumerate(avatars):
        if i in dated:
            avatar["time"], avatar["precision"] = dated[i]
            avatar["key"] = (avatar["time"], 0)
            continue
        guess, when = order.estimate(avatar["rooms"]), None
        if guess:
            latest = min([icons[r]["when"] for r in avatar["rooms"] if icons[r]["when"]] or [guess[0]])
            when = fit_timeline(min(guess[0], latest), marks)
        if when is None:
            avatar["time"], avatar["precision"], avatar["key"] = None, "none", (0, 0)
        else:
            avatar["time"], avatar["precision"], avatar["key"] = when, "about", (when, guess[1])
    avatars.sort(key=lambda a: (a["status"] == "confirmed", a["time"] is not None, a["key"]), reverse=True)

    current_state = place_current(source.own_avatar(me), avatars, icons)
    return save_avatars(work, avatars, {
        "groups": len(account["groups"]), "inFirstNine": len(groups), "iconsUsed": len(icons), "iconsDated": sum(1 for x in icons.values() if x["when"]),
        "skipped": dict(skipped), "downloadProblems": dict(missing), "rejected": rejected, "threshold": round(limit, 1),
        "currentAvatar": current_state, "orderRuns": len(order.runs)})


def place_current(data, avatars, icons):
    """拿账号现在的头像核对。newest：群头像里最近出现的就是它；older：最近出现的是另一张；added：群头像里没有，已补上。"""
    try:
        current = square(Image.open(io.BytesIO(data)).convert("RGB"))
    except Exception:
        return None
    found = next((a for a in avatars if is_same_avatar(a["picture"], current)), None)
    if found is None:
        avatars.insert(0, {"rooms": [], "status": "confirmed", "picture": current, "time": int(time.time()), "precision": "year"})
        return "added"
    if current.size[0] > found["picture"].size[0]:
        found["picture"] = current
    last = {id(a): max([icons[r]["when"] or 0 for r in a["rooms"]]) for a in avatars}
    return "newest" if last[id(found)] + 3 * DAY >= max(last.values()) else "older"


def save_avatars(work, avatars, summary):
    folder = os.path.join(work, "crops")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    entries = []
    for n, avatar in enumerate(avatars, 1):
        name = "a%02d" % n
        avatar["picture"].save(os.path.join(folder, name + ".png"))
        entries.append({"id": name, "status": avatar["status"],
                        "date": datetime.date.fromtimestamp(avatar["time"]).isoformat() if avatar["time"] else None,
                        "precision": avatar["precision"], "icons": len(avatar["rooms"]), "image": "crops/%s.png" % name})
    count = collections.Counter(a["precision"] for a in entries if a["status"] == "confirmed")
    summary = dict(summary, avatars=len(entries), confirmed=sum(a["status"] == "confirmed" for a in entries),
                   unsure=sum(a["status"] == "unsure" for a in entries),
                   dated=count["day"] + count["month"] + count["year"], estimated=count["about"], undated=count["none"])
    write_json(os.path.join(work, "avatars.json"), {"schema": SCHEMA, "summary": summary, "avatars": entries})
    return summary


# ---------------------------------------------------------------- wall

WORDS = {
    "zh": {"title": "微信头像", "about": "前后", "earlier": "及更早", "none": "年份不明", "older": "更早", "unsure": "待确认", "month": "%d月"},
    "en": {"title": "WeChat avatars", "about": "or so", "earlier": "or earlier", "none": "Undated", "older": "Earlier", "unsure": "Unsure", "month": None},
}


def wall_sections(avatars, lang):
    """[(大字, 小字, [头像])]，从新到旧；拿不准的放最后。"""
    words = WORDS[lang]
    sure = [a for a in avatars if a["status"] == "confirmed"]
    years = collections.OrderedDict()
    for a in sure:
        if a["date"]:
            years.setdefault(a["date"][:4], []).append(a)
    sections = []
    for year in sorted(years, reverse=True):
        guessed = any(a["precision"] == "about" for a in years[year])   # 有一张是推算的就标；准的那些下面另有月日
        sections.append([year, words["about"] if guessed else "", years[year]])
    if sections:
        sections[-1][1] = words["earlier"]
    undated = [a for a in sure if not a["date"]]
    if undated:
        guessing = any(a["precision"] == "about" for a in sure)
        sections.append([words["none"] if guessing else words["older"], "", undated])
    unsure = [a for a in avatars if a["status"] == "unsure"]
    if unsure:
        sections.append([words["unsure"], "", unsure])
    return sections


def date_label(avatar, lang):
    if avatar["status"] != "confirmed" or not avatar["date"]:
        return ""
    if avatar["precision"] == "day":
        return avatar["date"][5:]
    if avatar["precision"] == "month":
        month = int(avatar["date"][5:7])
        return WORDS[lang]["month"] % month if WORDS[lang]["month"] else datetime.date(2000, month, 1).strftime("%b")
    return ""


def picture_of(avatar, work):
    """有清晰版就用清晰版。"""
    path = avatar.get("original") or avatar["image"]
    return square(Image.open(os.path.join(work, path)).convert("RGB"))


def find_fonts(explicit=None):
    candidates = [explicit] if explicit else (
        sorted(glob.glob("/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc"))
        + ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"]
        + sorted(glob.glob("/usr/share/fonts/**/NotoSansCJK-Regular.ttc", recursive=True)))
    for path in candidates:
        faces = []
        try:
            for index in range(40):
                faces.append((ImageFont.truetype(path, 12, index=index).getname(), index))
        except Exception:
            pass
        if faces:
            return path, faces
    raise HistoryError("font", "没有找到中文字体，用 --font 指定一个")


def font_maker(explicit=None):
    path, faces = find_fonts(explicit)
    chinese = [f for f in faces if f[0][0].endswith((" SC", " GB", " CJK SC"))] or faces

    def make(size, *styles):
        for style in styles:
            for (_, name), index in chinese:
                if name == style:
                    return ImageFont.truetype(path, size, index=index)
        return ImageFont.truetype(path, size, index=chinese[0][1])

    return make


def rounded_masks(size):
    big, radius = size * 3, int(size * 3 * 0.085)
    fill, line = Image.new("L", (big, big), 0), Image.new("L", (big, big), 0)
    ImageDraw.Draw(fill).rounded_rectangle((0, 0, big - 1, big - 1), radius=radius, fill=255)
    ImageDraw.Draw(line).rounded_rectangle((0, 0, big - 1, big - 1), radius=radius, outline=26, width=6)
    return fill.resize((size, size), Image.LANCZOS), line.resize((size, size), Image.LANCZOS)


def draw_wall(avatars, work, title=None, lang="zh", font=None, columns=None, show_ids=False):
    make = font_maker(font)
    k = 2
    tile, gap, label, between = 124 * k, 14 * k, 30 * k, 30 * k
    left, year_width, top, bottom, head = 52 * k, 118 * k, 52 * k, 56 * k, 96 * k
    paper, ink, grey = (250, 249, 246), (32, 30, 28), (140, 135, 128)
    sections = wall_sections(avatars, lang)
    columns = columns or max(4, min(9, max(len(s[2]) for s in sections)))
    big = make(34 * k, "Semibold", "W6", "Medium", "Bold")
    word = make(24 * k, "Medium", "W6", "W3", "Regular")
    heading = make(46 * k, "Semibold", "W6", "Medium", "Bold")
    note, small = make(21 * k, "Regular", "W3", "Light"), make(19 * k, "Regular", "W3", "Light")
    fill, line = rounded_masks(tile)

    def caption(avatar):
        return avatar["id"] if show_ids else date_label(avatar, lang)

    def rows(items):
        return [items[i:i + columns] for i in range(0, len(items), columns)]

    def height_of(row):
        return tile + (label if any(caption(a) for a in row) else 0)

    height = top + head + sum(height_of(r) + gap for s in sections for r in rows(s[2])) + len(sections) * (between - gap) - between + bottom
    width = left + year_width + columns * tile + (columns - 1) * gap + left
    image = Image.new("RGB", (width, height), paper)
    pen = ImageDraw.Draw(image)
    pen.text((left, top - 8 * k), title or WORDS[lang]["title"], font=heading, fill=ink)
    y = top + head
    for name, under, items in sections:
        is_year = name.isdigit()
        if under:
            pen.text((left, y + tile / 2 - 15 * k), name, font=big if is_year else word, fill=ink if is_year else grey, anchor="lm")
            pen.text((left + k, y + tile / 2 + 19 * k), under, font=note, fill=grey, anchor="lm")
        else:
            pen.text((left, y + tile / 2), name, font=big if is_year else word, fill=ink if is_year else grey, anchor="lm")
        for row in rows(items):
            for column, avatar in enumerate(row):
                x = left + year_width + column * (tile + gap)
                face = picture_of(avatar, work)
                image.paste(face.resize((tile, tile), Image.LANCZOS if face.size[0] >= tile else Image.BICUBIC), (x, y), fill)
                image.paste((0, 0, 0), (x, y), line)
                if caption(avatar):
                    pen.text((x + tile / 2, y + tile + 7 * k), caption(avatar), font=small, fill=grey, anchor="ma")
            y += height_of(row) + gap
        y += between - gap
    return image


def save_picture(image, path):
    """另存时不带任何元数据。"""
    clean = Image.new("RGB", image.size)
    clean.paste(image)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if path.lower().endswith((".jpg", ".jpeg")):
        clean.save(path, quality=93, subsampling=0)
    else:
        clean.save(path, optimize=True)


def file_name(number, avatar, lang):
    words = WORDS[lang]
    if avatar["status"] == "unsure":
        when = words["unsure"]
    elif not avatar["date"]:
        when = words["none"]
    elif avatar["precision"] == "about":
        when = avatar["date"][:4] + words["about"]
    else:
        when = avatar["date"][:{"day": 10, "month": 7}.get(avatar["precision"], 4)]
    return "%02d-%s" % (number, when.replace(" ", "-"))


def make_wall(work, out, files=None, title=None, lang="zh", font=None, columns=None, show_ids=False):
    avatars = load_avatars(work)
    if not avatars:
        raise HistoryError("wall", "没有可以拼的头像")
    if not show_ids:
        for path in filter(None, (out, files)):
            if os.path.realpath(path).startswith(os.path.realpath(work) + os.sep):
                raise HistoryError("wall", "交付的图不要放在工作目录里，clean 会一起删掉")
        if os.path.exists(out):
            raise HistoryError("wall", "总览图已经存在，换个文件名")
    if files and os.path.isdir(files) and any(not f.startswith(".") for f in os.listdir(files)):
        raise HistoryError("wall", "存单张的目录不是空的，换一个")
    image = draw_wall(avatars, work, title, lang, font, columns, show_ids)
    save_picture(image, out)
    result = {"avatars": len(avatars), "size": list(image.size), "bytes": os.path.getsize(out)}
    if files:
        ordered = [a for s in wall_sections(avatars, lang) for a in s[2]]
        for n, avatar in enumerate(ordered, 1):
            face = picture_of(avatar, work)
            face.thumbnail((2048, 2048), Image.LANCZOS)
            save_picture(face, os.path.join(files, file_name(n, avatar, lang) + (".jpg" if face.size[0] > 132 else ".png")))
        result["files"] = len(ordered)
    return result


# ---------------------------------------------------------------- verify

def verify(work, wall, files):
    avatars = load_avatars(work)
    summary = read_json(os.path.join(work, "avatars.json"))["summary"]
    names = sorted(f for f in os.listdir(files) if not f.startswith(".")) if os.path.isdir(files) else []
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "ok": ok, "detail": detail})

    state = summary.get("currentAvatar")
    check("现在的头像对得上", state and state in ("newest", "added"), {
        "newest": "群头像里最近出现的就是现在这张", "older": "群头像里最近出现的不是现在这张",
        "added": "群头像里还没有现在这张，已补在最前面；要是这张用了很久，说明这个办法在这个账号上不准"}.get(state, "没取到账号现在的头像，这一项没法核对"))
    check("张数对得上", len(names) == len(avatars), "总览图 %d 张，单张文件 %d 个" % (len(avatars), len(names)))
    broken = []
    for path in [wall] + [os.path.join(files, n) for n in names]:
        try:
            with Image.open(path) as image:
                image.load()
                if image.getexif() or image.info.get("comment") or image.info.get("XML:com.adobe.xmp"):
                    broken.append("带元数据：" + os.path.basename(path))
        except Exception:
            broken.append("打不开：" + os.path.basename(path))
    check("图片都能打开，不带元数据", not broken, broken[:5] or "共 %d 个文件" % (len(names) + 1))
    leaks = []
    for path in [wall] + [os.path.join(files, n) for n in names]:
        blob = os.path.basename(path).encode()
        if os.path.exists(path):
            with open(path, "rb") as handle:
                blob += b"\n" + handle.read()
        leaks += [kind for kind, pattern in LEAKS.items() if re.search(pattern, blob)]
    check("搜不到账号、群号和本机路径", not leaks, sorted(set(leaks)) or "没有")
    return checks


# ---------------------------------------------------------------- 命令行

def command_check(args):
    source = WeChatSource(args.wdb_cli, args.account)
    account = source.load()
    groups = my_groups(account)
    reachable = sum(urllib.parse.urlsplit(g["url"]).hostname in ICON_HOSTS for g in groups)
    outlook = "good" if len(groups) >= 100 else "few" if len(groups) >= 10 else "veryFew"
    return emit({"ok": True, "command": "check", "groups": len(account["groups"]), "inFirstNine": len(groups),
                 "withAddress": reachable, "outlook": outlook, "aboutMinutes": max(1, round(reachable / 900 + 0.5))})


def command_recover(args):
    work = open_work(args.work, create=True)
    started = time.time()
    summary = recover(WeChatSource(args.wdb_cli, args.account), work, args.threshold)
    return emit(dict({"ok": True, "command": "recover"}, **summary, seconds=round(time.time() - started)))


def command_wall(args):
    result = make_wall(open_work(args.work), args.out, args.files, args.title, args.lang, args.font, args.columns, args.ids)
    return emit(dict({"ok": True, "command": "wall"}, **result))


def command_verify(args):
    checks = verify(open_work(args.work), args.wall, args.files)
    passed = all(c["ok"] is not False for c in checks)   # None 是没法核对，不算没过
    return emit({"ok": passed, "command": "verify", "checks": checks}, 0 if passed else 2)


def command_clean(args):
    work = open_work(args.work)
    shutil.rmtree(work)
    return emit({"ok": True, "command": "clean"})


def build_parser():
    parser = argparse.ArgumentParser(description="从群头像里找回本人用过的微信旧头像")
    commands = parser.add_subparsers(dest="command", required=True)

    def reading(name, text):
        command = commands.add_parser(name, help=text)
        command.add_argument("--account", help="有多个微信账号时，用账号目录名的一段指定")
        command.add_argument("--wdb-cli", help="lov-wdb-cli 的 wdb_cli.py；默认自动查找")
        return command

    reading("check", "看看大概能找回多少").set_defaults(run=command_check)
    command = reading("recover", "找回头像")
    command.add_argument("--work", required=True, help="工作目录，新建或接着用")
    command.add_argument("--threshold", type=float, help="归组的界线；默认自动判断，同一张被分成几组就调大，不同张混在一起就调小")
    command.set_defaults(run=command_recover)
    command = commands.add_parser("wall", help="拼总览图、导出单张")
    command.add_argument("--work", required=True)
    command.add_argument("--out", required=True, help="总览图，.jpg 或 .png")
    command.add_argument("--files", help="存单张的目录，要空的")
    command.add_argument("--title", help="总览图标题")
    command.add_argument("--lang", choices=sorted(WORDS), default="zh")
    command.add_argument("--font", help="中文字体文件")
    command.add_argument("--columns", type=int, choices=range(3, 13), metavar="3-12")
    command.add_argument("--ids", action="store_true", help="在每张下面标编号，检查时用，不要交付")
    command.set_defaults(run=command_wall)
    command = commands.add_parser("verify", help="核对产物")
    command.add_argument("--work", required=True)
    command.add_argument("--wall", required=True)
    command.add_argument("--files", required=True)
    command.set_defaults(run=command_verify)
    command = commands.add_parser("clean", help="删除工作目录")
    command.add_argument("--work", required=True)
    command.set_defaults(run=command_clean)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except HistoryError as error:
        return emit({"ok": False, "command": args.command, "error": dict({"stage": error.stage, "message": str(error)}, **error.detail)}, 1)


if __name__ == "__main__":
    sys.exit(main())
