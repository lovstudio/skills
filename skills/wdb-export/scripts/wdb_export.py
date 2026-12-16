#!/usr/bin/env python3
"""微信聊天记录导出：把一张“聊天记录”卡片（含嵌套记录）导出成自包含 HTML。

数据只经 lov-wdb-cli 的隔离副本读取；本脚本不打开任何微信数据库，也不在微信目录里写东西。

子命令：
  sources    列出收藏库里的聊天记录，供选择导出对象
  export     生成 HTML（内嵌本机已下载的图片、可点击链接、侧边栏目录），并自动回读核对
  verify     把一份已导出的 HTML 与源数据重新核对
  publish    发布到 lovstudio.ai/share/wdb/session/<id>（需要官网仓库与其服务端密钥）
  unpublish  下线一个已发布的分享

所有命令向标准输出打印一份 JSON；退出码 0 成功，1 出错（看 error.stage），2 核对不一致。
"""
import argparse
import base64
import collections
import datetime
import glob
import hashlib
import html
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

SCHEMA = "lov-wdb-export/v1"
SHARE_MAX_BYTES = 4 * 1024 * 1024
SHARE_ID_PATTERN = re.compile(r"^[a-z0-9]{20,64}$")
SHARE_ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
SHARE_ID_LENGTH = 24
# 到存储服务的连接在某些网络上会被间歇性重置（ECONNRESET），单次失败只要几秒，值得多试几次。
PUBLISH_ATTEMPTS = 5
RETRY_PAUSE_SECONDS = 3
# 发布脚本回读线上页面时可能在慢网络上长时间挂住；超过这个时间就停下，不再重试（上传可能已经完成）。
PUBLISH_TIMEOUT_SECONDS = 300
XML_DECL = re.compile(r"<\?xml[^>]*\?>")
BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
URL_RE = re.compile(r"https?://[^\s<>\"'\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]+")
DATA_URI = re.compile(r"data:[a-z/+.-]+;base64,[A-Za-z0-9+/=]+")
PLACEHOLDER = {"3": "语音", "4": "视频", "8": "文件"}
LINK_ATTRS = 'target="_blank" rel="noopener noreferrer"'

# 成品里不允许出现的标识：账号、群号、公众号原始 ID、视频号账号、头像地址、媒体下载地址。
LEAK_PATTERNS = {
    "wxid": r"wxid_[a-z0-9]+",
    "chatroomId": r"\d+@chatroom",
    "officialId": r"gh_[0-9a-f]{8,}",
    "finderId": r"@finder",
    "headUrl": r"wx\.qlogo\.cn|mmhead",
    "mediaUrl": r"encfilekey|stodownload|wxapp\.tc\.qq\.com",
}

# 超出体积上限时逐级压缩原图：（JPEG 质量，最长边）。第 0 级是默认策略，见 Media._encode。
SHRINK_TIERS = [None, (82, 1600), (78, 1280), (72, 1024), (68, 800)]


class ExportError(Exception):
    def __init__(self, stage, message, **debug):
        super().__init__(message)
        self.stage = stage
        self.debug = debug


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return code


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def read_text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


# ---------------------------------------------------------------- lov-wdb-cli

def find_wdb_cli(explicit=None):
    candidates = [explicit, os.environ.get("WDB_CLI")]
    for host in (".agents", ".claude", ".codex"):
        candidates.append(os.path.expanduser("~/%s/skills/lov-wdb-cli/skills/wdb-query/scripts/wdb_cli.py" % host))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return os.path.realpath(candidate)
    raise ExportError("dependency", "找不到 lov-wdb-cli 的 wdb_cli.py；请先安装 lov-wdb-cli，或用 --wdb-cli 指定")


def sibling_tools(wdb_cli):
    query_scripts = os.path.dirname(wdb_cli)
    decoder = os.path.join(query_scripts, "decode_wechat_v4_dat.py")
    wdb_init = os.environ.get("WDB_INIT") or os.path.normpath(
        os.path.join(query_scripts, "..", "..", "wdb-init", "scripts", "wdb_init.py")
    )
    return decoder, wdb_init


def run_json(command, stage):
    done = subprocess.run(command, capture_output=True, text=True)
    text = done.stdout.strip() or done.stderr.strip()
    try:
        payload = json.loads(text)
    except ValueError:
        raise ExportError(stage, "命令没有返回 JSON", exitCode=done.returncode, tail=text[-300:])
    if done.returncode != 0 or (isinstance(payload, dict) and payload.get("error")):
        message = payload.get("error") if isinstance(payload, dict) else None
        raise ExportError(stage, str(message or "命令失败"), exitCode=done.returncode)
    return payload


def resolve_account(wdb_init, fragment=None):
    status = run_json([sys.executable, wdb_init, "status"], "account")
    accounts = [a for a in status.get("accounts", []) if a.get("keyCount")]
    if fragment:
        accounts = [a for a in accounts if fragment.lower() in a["account"].lower()]
    if len(accounts) != 1:
        raise ExportError(
            "account",
            "没有可用账号" if not accounts else "匹配到多个微信账号，请用 --account 指定其中一个",
            candidates=len(accounts),
        )
    account = accounts[0]
    return {"account": account["account"], "accountDir": os.path.dirname(account["dbDir"])}


def wdb_sql(wdb_cli, account, database, query, limit=50):
    payload = run_json(
        [sys.executable, wdb_cli, "--account", account, "sql", "--database", database,
         "--query", query, "--limit", str(limit), "--format", "json"],
        "read",
    )
    return payload.get("data") or []


# ---------------------------------------------------------------- 源数据

def parse_xml(text):
    return ET.fromstring(BAD_CHARS.sub("", XML_DECL.sub("", text)).strip())


def text_of(node, *tags):
    """按顺序取第一个非空子节点文本；node 可以为 None。"""
    if node is None:
        return ""
    for tag in tags:
        found = node.find(tag)
        if found is not None and found.text and found.text.strip():
            return found.text.strip()
    return ""


def source_from_favorite(content):
    root = parse_xml(content)
    if root.tag != "favitem" or root.find("datalist") is None:
        raise ExportError("source", "这条收藏不是聊天记录")
    return {"kind": "favorite", "title": text_of(root, "title"), "info": root}


def source_from_message(decoded):
    root = parse_xml(decoded[decoded.find("<"):])
    appmsg = root if root.tag == "appmsg" else root.find("appmsg")
    if appmsg is None:
        raise ExportError("source", "这条消息不是卡片消息")
    holder = appmsg.find("recorditem")
    if holder is None:
        raise ExportError("source", "这张卡片里没有聊天记录正文")
    if len(holder):
        info = holder[0]
    elif (holder.text or "").strip():
        info = parse_xml(holder.text)
    else:
        raise ExportError("source", "聊天记录正文为空，可能还没下载；请先在微信里点开这张卡片")
    return {"kind": "message", "title": text_of(appmsg, "title"), "info": info}


def source_from_json(path):
    """接受 wdb_cli.py 的两种输出：record（消息库的一行）或 sql（收藏库 fav_db_item 的一行）。"""
    payload = json.loads(read_text(path))
    data = payload.get("data")
    row = data[0] if isinstance(data, list) and data else data
    if not row:
        raise ExportError("source", "源文件里没有数据行")
    if "record" in row:
        return source_from_message(row["record"]["message_content"]["decoded"])
    if "content" in row:
        return source_from_favorite(row["content"])
    raise ExportError("source", "认不出源文件的结构；需要 wdb_cli.py record 或 sql 的输出")


def nested_info(item):
    holder = item.find("recordxml")
    if holder is None:
        return None
    info = holder.find("recordinfo")
    if info is not None:
        return info
    if (holder.text or "").strip():
        try:
            return parse_xml(holder.text)
        except ET.ParseError:
            return None
    return None


def item_who(item):
    return text_of(item, "sourcename", "datasrcname")


def item_time(item):
    shown = text_of(item, "sourcetime", "datasrctime")
    if shown:
        return shown
    stamp = text_of(item, "srcMsgCreateTime", "srcmsgcreatetime")
    if stamp.isdigit() and int(stamp) > 0:
        return datetime.datetime.fromtimestamp(int(stamp)).strftime("%Y-%m-%d %H:%M")
    return ""


def media_key(parent_key, position):
    """微信记录文件夹里的文件名：外层第 i 项是 "i"，第 i 份记录里的第 j 项是 "i_j"，更深的层没有文件。"""
    if parent_key is None:
        return None
    return str(position) if parent_key == "" else "%s_%d" % (parent_key, position)


def walk_leaves(info, depth=0, parent_key=""):
    """深度优先列出所有消息（不含嵌套记录本身）。"""
    out = []
    datalist = info.find("datalist")
    for position, item in enumerate(list(datalist) if datalist is not None else []):
        key = media_key(parent_key, position)
        if item.get("datatype") == "17":
            sub = nested_info(item)
            if sub is not None:
                out.extend(walk_leaves(sub, depth + 1, key if depth == 0 else None))
            continue
        out.append({"item": item, "key": key, "datatype": item.get("datatype") or ""})
    return out


def expected_media(info):
    """{文件名: md5}，只列消息里登记了 md5 的原图与缩略图。"""
    expected = {}
    for leaf in walk_leaves(info):
        if leaf["key"] is None:
            continue
        full = text_of(leaf["item"], "fullmd5").lower()
        thumb = text_of(leaf["item"], "thumbfullmd5").lower()
        if full:
            expected[leaf["key"]] = full
        if thumb:
            expected[leaf["key"] + "_t"] = thumb
    return expected


# ---------------------------------------------------------------- 本机媒体

def find_image_dirs(account_dir, days):
    pattern = os.path.join(account_dir, "msg", "attach", "*", "*", "Rec", "*", "Img")
    cutoff = datetime.datetime.now().timestamp() - days * 86400
    found = [(os.path.getmtime(p), p) for p in glob.glob(pattern) if os.path.isdir(p)]
    return [p for mtime, p in sorted(found, reverse=True) if mtime >= cutoff]


def pick_image_dir(dirs, expected):
    best, best_score = None, 0
    for directory in dirs:
        try:
            names = set(os.listdir(directory))
        except OSError:
            continue
        score = sum(1 for name in expected if name in names)
        if score > best_score:
            best, best_score = directory, score
    return best, best_score


def collect_media(expected, image_dir, decoder, decoded_dir, work_dir):
    """返回 ({文件名: 路径}, 报告)。只收 md5 与消息登记一致的文件，对不上的不用。"""
    report = {"expected": len(expected), "matched": 0, "missing": 0, "mismatched": 0, "decodeFailed": 0}
    files = {}
    for name, want in sorted(expected.items()):
        if decoded_dir:
            path = os.path.join(decoded_dir, name)
            if not os.path.isfile(path):
                report["missing"] += 1
                continue
        else:
            source = os.path.join(image_dir, name) if image_dir else None
            if not source or not os.path.isfile(source):
                report["missing"] += 1
                continue
            path = os.path.join(work_dir, name)
            done = subprocess.run(
                [sys.executable, decoder, source, "-o", path, "--format", "json"], capture_output=True, text=True
            )
            try:
                info = json.loads(done.stdout)
            except ValueError:
                info = {}
            path = info.get("output") or path
            if info.get("status") != "decoded" or not os.path.isfile(path):
                report["decodeFailed"] += 1
                continue
        if hashlib.md5(read_bytes(path)).hexdigest() != want:
            report["mismatched"] += 1
            continue
        files[name] = path
        report["matched"] += 1
    return files, report


def sniff_mime(raw):
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


class Media:
    """把核对过的本机图片编码成 data URI。Pillow 可选：没有它就原样内嵌，不压缩、不写宽高。

    默认档（tier 为 None）尽量保留原图；压缩档位下原图与缩略图都重新编码，JPEG 与 WebP 取较小者。
    """

    def __init__(self, files, tier=None, allow_webp=True):
        self.files = files
        self.tier = tier
        self.embedded_bytes = 0
        self.formats = collections.Counter()
        try:
            from PIL import Image, features  # noqa: F401
            self.pillow = True
            self.webp = bool(allow_webp and features.check("webp"))
        except Exception:
            self.pillow = False
            self.webp = False

    def _encode(self, raw, is_thumb):
        mime = sniff_mime(raw)
        if mime is None:
            return None
        if not self.pillow:
            return mime, raw, None
        from PIL import Image

        picture = Image.open(io.BytesIO(raw))
        size = picture.size
        default_png = self.tier is None and not is_thumb and mime == "image/png" and len(raw) > 250_000
        if self.tier is None and not default_png:
            return mime, raw, size
        quality, edge = self.tier if self.tier else (88, None)
        flat = picture.convert("RGBA")
        base = Image.new("RGB", flat.size, (255, 255, 255))
        base.paste(flat, mask=flat.split()[3])
        if edge and max(base.size) > edge:
            base.thumbnail((edge, edge))
        buffer = io.BytesIO()
        base.save(buffer, "JPEG", quality=quality, optimize=True, progressive=True)
        candidates = [("image/jpeg", buffer.getvalue())]
        if self.tier is not None and self.webp:
            # 同样的质量数字下，截图类图片的 WebP 通常只有 JPEG 的六成左右
            buffer = io.BytesIO()
            base.save(buffer, "WEBP", quality=quality, method=6)
            candidates.append(("image/webp", buffer.getvalue()))
        best_mime, encoded = min(candidates, key=lambda candidate: len(candidate[1]))
        # 默认策略只在能省三成以上时才转码；压缩档位只在确实变小时采用
        limit = len(raw) * (0.7 if self.tier is None else 1.0)
        if len(encoded) < limit:
            return best_mime, encoded, base.size
        return mime, raw, size

    def image(self, key, thumb=False):
        """返回 (data_uri, 宽, 高, 用的是不是缩略图) 或 None。原图缺失时退回缩略图。"""
        if key is None:
            return None
        used_thumb = thumb
        path = self.files.get(key + "_t" if thumb else key)
        if not path and not thumb:
            path, used_thumb = self.files.get(key + "_t"), True
        if not path:
            return None
        encoded = self._encode(read_bytes(path), used_thumb)
        if encoded is None:
            return None
        mime, raw, size = encoded
        self.embedded_bytes += len(raw)
        self.formats[mime] += 1
        uri = "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii"))
        return uri, (size[0] if size else None), (size[1] if size else None), used_thumb and not thumb


# ---------------------------------------------------------------- 渲染

def tag(label):
    return '<span class="k">[%s]</span>' % html.escape(label)


def lines(*parts):
    return "<br>".join(p for p in parts if p)


def anchor(url, label, cls):
    return '<a class="%s" href="%s" %s>%s</a>' % (cls, html.escape(url, quote=True), LINK_ATTRS, html.escape(label))


def linkify(text, stats):
    out, pos = [], 0
    for match in URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;:!?)]}")
        out.append(html.escape(text[pos:match.start()]))
        out.append(anchor(url, url, "tu"))
        stats.links["文字里的网址"] += 1
        pos = match.start() + len(url)
    out.append(html.escape(text[pos:]))
    return "".join(out)


def clock(seconds):
    seconds = int(seconds)
    return "%d:%02d" % (seconds // 60, seconds % 60)


def img_tag(found, cls, alt):
    uri, width, height, _ = found
    dims = (' width="%d" height="%d"' % (width, height)) if width and height else ""
    return '<img class="%s" src="%s"%s alt="%s">' % (cls, uri, dims, alt)


class Stats:
    def __init__(self):
        self.records = 0
        self.messages = 0
        self.kinds = collections.Counter()
        self.links = collections.Counter()
        self.empty_nested = 0
        self.max_depth = 0
        self.images_embedded = 0
        self.images_from_thumb = 0
        self.images_missing = 0
        self.covers_embedded = 0


def render_body(item, datatype, key, media, stats):
    """返回 (html, kind)。只给核对过内容特征的类型起名字，其余用卡片自带的来源名或“其他内容”。"""
    desc = text_of(item, "datadesc")
    title = text_of(item, "datatitle")
    web = item.find("weburlitem")
    if datatype == "1":
        return '<div class="t">%s</div>' % linkify(desc, stats), "文字"
    if datatype == "2":
        found = media.image(key)
        if found is None:
            stats.images_missing += 1
            return '<div class="t">%s（本机没有这张图）</div>' % tag("图片"), "图片"
        stats.images_embedded += 1
        note = ""
        if found[3]:
            stats.images_from_thumb += 1
            note = "（缩略图）"
        return '<div class="t">%s%s</div>%s' % (tag("图片"), note, img_tag(found, "ph", "图片")), "图片"
    if datatype in PLACEHOLDER:
        label = PLACEHOLDER[datatype]
        extra = title if datatype == "8" else ""
        return '<div class="t">%s %s</div>' % (tag(label), html.escape(extra)), label
    if datatype == "5":
        page_title = text_of(web, "pagetitle", "title") or title
        page_desc = text_of(web, "pagedesc", "desc") or desc
        url = text_of(web, "clean_url", "link") or text_of(item, "link", "stream_weburl", "streamweburl")
        origin = text_of(item, "sourcedisplayname")
        linked = url.startswith("http")
        if linked:
            stats.links["链接"] += 1
        head = "%s %s" % (tag("链接"), anchor(url, page_title or url, "ln") if linked else html.escape(page_title))
        foot = "　".join(p for p in (("来源：" + origin) if origin else "", url if linked else "") if p)
        body = lines(
            head,
            html.escape(page_desc) if page_desc and page_desc != page_title else "",
            ('<span class="u">%s</span>' % html.escape(foot)) if foot else "",
        )
        return '<div class="t">%s</div>' % body, "链接"
    if datatype == "6":
        loc = item.find("locitem")
        where = " ".join(p for p in (text_of(loc, "poiname"), text_of(loc, "label")) if p) or title or desc
        return '<div class="t">%s %s</div>' % (tag("位置"), html.escape(where)), "位置"
    feed = item.find("finderFeed")
    if feed is not None:
        duration = text_of(feed.find("mediaList/media"), "videoPlayDuration")
        head = "%s %s" % (tag("视频号"), html.escape(text_of(feed, "nickname")))
        if duration.isdigit() and int(duration) > 0:
            head += '<span class="u">　时长 %s</span>' % clock(duration)
        block = '<div class="t">%s</div>' % lines(head, html.escape(text_of(feed, "desc")))
        cover = media.image(key, thumb=True)
        if cover is not None:
            stats.covers_embedded += 1
            block += img_tag(cover, "ph cv", "视频号封面")
        return block, "视频号"
    if web is not None:
        label = text_of(item, "sourcedisplayname") or "卡片"
        page_title = text_of(web, "pagetitle", "title") or title
        page_desc = text_of(web, "pagedesc", "desc") or desc
        url = text_of(item, "link", "stream_weburl") or text_of(web, "clean_url", "link")
        entry = ""
        if url.startswith("http"):
            stats.links[label] += 1
            entry = '<span class="u">%s</span>' % anchor(url, "在微信中打开完整内容", "ai")
        body = lines(
            "%s %s" % (tag(label), html.escape(page_title)),
            html.escape(page_desc) if page_desc and page_desc != page_title else "",
            entry,
        )
        return '<div class="t">%s</div>' % body, label
    rest = "｜".join(dict.fromkeys(p for p in (title, desc) if p))
    return '<div class="t">%s %s</div>' % (tag("其他内容"), html.escape(rest)), "其他内容"


def render_record(info, stats, media, depth, path, toc, parent_key):
    stats.max_depth = max(stats.max_depth, depth)
    datalist = info.find("datalist")
    out = ['<ol class="msgs">']
    index = 0
    for position, item in enumerate(list(datalist) if datalist is not None else []):
        datatype = item.get("datatype") or ""
        who, when = item_who(item), item_time(item)
        key = media_key(parent_key, position)
        if datatype == "17":
            index += 1
            sub = nested_info(item)
            sub_path = path + [index]
            anchor_id = "r" + "-".join(map(str, sub_path))
            number = ".".join(map(str, sub_path))
            title = text_of(item, "datatitle") or "聊天记录"
            stats.records += 1
            level = min(depth + 2, 6)
            span, count = "", 0
            if sub is None:
                stats.empty_nested += 1
                body = '<p class="warn">这份记录的正文没有随消息保存，无法导出。</p>'
            else:
                before = stats.messages
                body = render_record(sub, stats, media, depth + 1, sub_path, toc, key if depth == 0 else None)
                count = stats.messages - before
                sub_list = sub.find("datalist")
                times = sorted(t for t in (item_time(i) for i in (sub_list if sub_list is not None else [])) if t)
                if times:
                    span = times[0] if times[0] == times[-1] else "%s 至 %s" % (times[0], times[-1])
            toc.append({"depth": depth, "id": anchor_id, "number": number, "title": title, "count": count, "span": span})
            meta = "　".join(
                p for p in (
                    "转发人：" + (who or "（未知）"),
                    ("转发时间：" + when) if when else "",
                    ("消息时间：" + span) if span else "",
                    "共 %d 条" % count,
                ) if p
            )
            out.append(
                '<li class="rec"><section id="%s"><h%d>%s　%s</h%d><p class="meta">%s</p>%s</section></li>'
                % (anchor_id, level, number, html.escape(title), level, html.escape(meta), body)
            )
            continue
        body, kind = render_body(item, datatype, key, media, stats)
        stats.messages += 1
        stats.kinds[kind] += 1
        out.append(
            '<li class="msg"><div class="h"><span class="who">%s</span><time>%s</time></div>%s</li>'
            % (html.escape(who or "（未知发送人）"), html.escape(when), body)
        )
    out.append("</ol>")
    return "\n".join(out)


SPAN = re.compile(r"\d{4}-(\d\d-\d\d) (\d\d:\d\d)(?: 至 \d{4}-(\d\d-\d\d) (\d\d:\d\d))?")


def short_span(text):
    """"2026-11-16 00:08 至 2026-11-16 00:35" -> "11-16 00:08–00:35"。"""
    match = SPAN.search(text or "")
    if not match:
        return ""
    day1, time1, day2, time2 = match.groups()
    if not day2:
        return "%s %s" % (day1, time1)
    if day1 == day2:
        return "%s %s–%s" % (day1, time1, time2)
    return "%s %s–%s %s" % (day1, time1, day2, time2)


CSS = """
:root{--bg:#fbfaf7;--fg:#1f1e1c;--mut:#77736b;--line:#e4e0d8;--card:#fff;--tag:#8a5a2b;--link:#2f5d8a;--side:#f4f2ec;--hover:rgba(31,30,28,.06);--sidew:264px}
@media (prefers-color-scheme:dark){:root{--bg:#1b1a18;--fg:#e9e6df;--mut:#9a958b;--line:#35322d;--card:#22201d;--tag:#d0a271;--link:#8fb8de;--side:#161513;--hover:rgba(255,255,255,.07)}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.7 -apple-system,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif}
.page{padding-left:var(--sidew);transition:padding-left .18s ease}
main{max-width:820px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:26px;margin:0 0 6px}
h2{font-size:20px;margin:0 0 4px}
h3,h4,h5,h6{font-size:17px;margin:0 0 4px}
.meta{color:var(--mut);font-size:14px;margin:0 0 12px}
section{scroll-margin-top:16px}
#side{position:fixed;z-index:20;top:0;left:0;bottom:0;width:var(--sidew);overflow-y:auto;background:var(--side);border-right:1px solid var(--line);padding:0 8px 24px;transition:transform .18s ease}
#side .st{position:sticky;top:0;background:var(--side);padding:14px 8px 10px 44px;margin:0 -8px 4px;font-size:14px;font-weight:600;line-height:1.4}
#side .st a{color:inherit;text-decoration:none;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#side .sl{font-size:12px;color:var(--mut);padding:6px 8px 4px;letter-spacing:.04em}
#side ol{list-style:none;margin:0;padding:0}
#side li{margin:1px 0}
#side li a{display:block;padding:5px 8px;border-radius:6px;color:var(--mut);text-decoration:none;font-size:14px;line-height:1.45}
#side li a:hover{background:var(--hover);color:var(--fg)}
#side li a[aria-current]{background:var(--hover);color:var(--fg);font-weight:600}
#side li.l1 a{padding-left:26px}
#side li.l2 a{padding-left:44px}
#side .tn{display:inline-block;min-width:1.6em;font-variant-numeric:tabular-nums}
#side .ts{display:block;font-size:12px;font-weight:400;color:var(--mut);padding-left:1.6em}
#tocBtn{position:fixed;z-index:30;top:10px;left:10px;width:30px;height:30px;padding:0;border:0;border-radius:6px;background:transparent;color:var(--mut);cursor:pointer;display:flex;align-items:center;justify-content:center}
#tocBtn:hover{background:var(--hover);color:var(--fg)}
#tocBtn svg{width:18px;height:18px;display:block}
#scrim{display:none;position:fixed;z-index:15;inset:0;background:rgba(0,0,0,.32)}
body.side-closed #side{transform:translateX(-100%)}
body.side-closed .page{padding-left:0}
body.side-closed #tocBtn{background:var(--bg);box-shadow:0 0 0 1px var(--line)}
body.no-toc #side,body.no-toc #tocBtn{display:none}
body.no-toc .page{padding-left:0}
nav.inline-toc{display:none;border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:20px 0 28px;background:var(--card)}
nav.inline-toc ol{list-style:none;margin:0;padding:0}
nav.inline-toc li{margin:2px 0}
nav.inline-toc a{color:inherit;text-decoration:none;border-bottom:1px dotted var(--mut)}
nav.inline-toc .n{color:var(--mut);font-size:13px;margin-left:8px}
@media (max-width:959px){
  .page{padding-left:0}
  #side{transform:translateX(-100%);width:min(var(--sidew),82vw)}
  body.side-open #side{transform:none;box-shadow:0 0 24px rgba(0,0,0,.18)}
  body.side-open #scrim{display:block}
  body:not(.side-open) #tocBtn{background:var(--bg);box-shadow:0 0 0 1px var(--line)}
  main{padding-top:52px}
  nav.inline-toc{display:block}
}
@media print{
  #side,#tocBtn,#scrim{display:none!important}
  .page{padding-left:0!important}
  nav.inline-toc{display:block!important}
}
ol.msgs{list-style:none;margin:0;padding:0}
li.msg{padding:8px 0;border-bottom:1px solid var(--line)}
li.rec{margin:20px 0}
li.rec>section{border:1px solid var(--line);border-radius:8px;padding:16px;background:var(--card)}
.h{font-size:13px;color:var(--mut)}
.who{color:var(--fg);font-weight:600;margin-right:10px}
.t{white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere}
.t a{color:var(--link);text-decoration:underline;text-underline-offset:2px}
.k{color:var(--tag)}
.u{color:var(--mut);font-size:13px}
.warn{color:var(--tag)}
img.ph{display:block;margin:6px 0 2px;width:auto;height:auto;max-width:min(100%,460px);max-height:460px;border:1px solid var(--line);border-radius:6px;cursor:zoom-in}
img.ph.cv{max-width:min(100%,300px);max-height:300px}
img.ph.big{max-width:100%;max-height:none;cursor:zoom-out}
"""

# 高亮只挂在 requestAnimationFrame 上时，后台标签页不会更新，所以加定时兜底。
# 不用平滑滚动：长文档里落点会被途中的布局变化带偏。
SCRIPT = """
(function(){
  var body=document.body,btn=document.getElementById("tocBtn"),side=document.getElementById("side"),scrim=document.getElementById("scrim");
  var wide=window.matchMedia("(min-width: 960px)");
  function isOpen(){return body.classList.contains("side-open")||(!body.classList.contains("side-closed")&&wide.matches)}
  function setOpen(v){body.classList.toggle("side-open",v);body.classList.toggle("side-closed",!v);btn.setAttribute("aria-expanded",v?"true":"false")}
  btn.addEventListener("click",function(){setOpen(!isOpen())});
  scrim.addEventListener("click",function(){setOpen(false)});
  btn.setAttribute("aria-expanded",isOpen()?"true":"false");
  side.addEventListener("click",function(e){var a=e.target.closest?e.target.closest("a"):null;if(a&&!wide.matches)setOpen(false)});
  document.addEventListener("keydown",function(e){if(e.key==="Escape"&&!wide.matches&&isOpen())setOpen(false)});
  var links=[].slice.call(side.querySelectorAll('li a[href^="#r"]'));
  var secs=links.map(function(a){return document.getElementById(a.getAttribute("href").slice(1))});
  var cur=-1,tick=false,timer=0;
  function spy(){
    tick=false;clearTimeout(timer);
    var line=96,hit=-1;
    for(var i=0;i<secs.length;i++){var r=secs[i].getBoundingClientRect();if(r.top<=line&&r.bottom>line)hit=i}
    if(hit===cur)return;
    if(cur>=0)links[cur].removeAttribute("aria-current");
    cur=hit;
    if(cur<0)return;
    links[cur].setAttribute("aria-current","true");
    var sr=side.getBoundingClientRect(),lr=links[cur].getBoundingClientRect();
    if(lr.top<sr.top+56)side.scrollTop+=lr.top-sr.top-56;
    else if(lr.bottom>sr.bottom-16)side.scrollTop+=lr.bottom-sr.bottom+16;
  }
  function onScroll(){if(!tick){tick=true;requestAnimationFrame(spy);timer=setTimeout(spy,150)}}
  window.addEventListener("scroll",onScroll,{passive:true});
  window.addEventListener("resize",onScroll);
  spy();
  document.addEventListener("click",function(e){var t=e.target;if(t&&t.classList&&t.classList.contains("ph"))t.classList.toggle("big")});
})();
"""

MENU_ICON = (
    '<svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
    'aria-hidden="true"><path d="M3 5h12M3 9h12M3 13h12"/></svg>'
)


def build_html(source, files, tier, exported_on, title_override=None, allow_webp=True):
    stats = Stats()
    media = Media(files, tier, allow_webp)
    toc = []
    body = render_record(source["info"], stats, media, 0, [], toc, "")
    title = title_override or source["title"] or text_of(source["info"], "title") or "聊天记录"
    kinds = "、".join("%s %d" % (k, v) for k, v in stats.kinds.most_common())
    summary = "共 %d 条消息" % stats.messages
    if stats.records:
        summary = "含 %d 份聊天记录，%s" % (stats.records, summary)
    notes = []
    if stats.images_embedded:
        notes.append("图片已内嵌，点击可放大")
    if stats.images_from_thumb:
        notes.append("%d 张图片只有缩略图" % stats.images_from_thumb)
    if stats.images_missing:
        notes.append("%d 张图片本机没有文件，只留占位" % stats.images_missing)
    if stats.links.get("链接") or stats.links.get("文字里的网址"):
        notes.append("链接可直接点开")
    card_labels = [k for k in stats.links if k not in ("链接", "文字里的网址")]
    if card_labels:
        notes.append("%s卡片的完整内容要在微信里打开，浏览器里只会看到跳转页" % "、".join(card_labels))
    if stats.kinds.get("视频号"):
        notes.append("视频号只有封面、作者、描述和时长，卡片里没有可在浏览器打开的地址")
    held = [k for k in ("视频", "语音", "文件") if stats.kinds.get(k)]
    if held:
        notes.append("%s只保留占位标记" % "、".join(held))
    if stats.empty_nested:
        notes.append("%d 份嵌套记录的正文没有随消息保存" % stats.empty_nested)

    toc.sort(key=lambda entry: [int(x) for x in entry["number"].split(".")])
    inline_rows, side_rows = [], []
    for entry in toc:
        note = "　".join(p for p in (entry["span"], "%d 条" % entry["count"]) if p)
        inline_rows.append(
            '<li style="padding-left:%.1fem"><a href="#%s">%s　%s</a><span class="n">%s</span></li>'
            % (entry["depth"] * 1.2, entry["id"], entry["number"], html.escape(entry["title"]), html.escape(note))
        )
        sub = " · ".join(p for p in (short_span(entry["span"]), "%d 条" % entry["count"]) if p)
        side_rows.append(
            '<li class="l%d"><a href="#%s"><span class="tn">%s</span>%s<span class="ts">%s</span></a></li>'
            % (min(entry["depth"], 2), entry["id"], entry["number"], html.escape(entry["title"]), html.escape(sub))
        )
    inline_nav = (
        '<nav class="inline-toc" aria-label="目录（正文内）"><ol>%s</ol></nav>' % "".join(inline_rows) if toc else ""
    )
    doc = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer">
<title>%s</title>
<style>%s</style>
</head>
<body%s>
<button id="tocBtn" type="button" aria-label="展开或收起目录" aria-controls="side" aria-expanded="true">%s</button>
<aside id="side" aria-label="目录">
<div class="st"><a href="#top">%s</a></div>
<div class="sl">目录</div>
<ol>
%s
</ol>
</aside>
<div id="scrim"></div>
<div class="page" id="top">
<main>
<header>
<h1>%s</h1>
<p class="meta">%s（%s）。导出日期 %s，来源：微信聊天记录。</p>
<p class="meta">%s</p>
</header>
%s
%s
</main>
</div>
<script>%s</script>
</body>
</html>
""" % (
        html.escape(title),
        CSS,
        "" if toc else ' class="no-toc"',
        MENU_ICON,
        html.escape(title),
        "\n".join(side_rows),
        html.escape(title),
        summary,
        kinds,
        exported_on,
        ("；".join(notes) + "。") if notes else "",
        inline_nav,
        body,
        SCRIPT,
    )
    report = {
        "title": title,
        "records": stats.records,
        "messages": stats.messages,
        "kinds": dict(stats.kinds),
        "links": dict(stats.links),
        "imagesEmbedded": stats.images_embedded,
        "imagesFromThumbnail": stats.images_from_thumb,
        "imagesMissing": stats.images_missing,
        "coversEmbedded": stats.covers_embedded,
        "embeddedImageBytes": media.embedded_bytes,
        "imageFormats": dict(media.formats),
        "htmlBytes": len(doc.encode("utf-8")),
        "imageOptimizer": "pillow" if media.pillow else "unavailable",
    }
    return doc, report


def scan_leaks(doc):
    scan = DATA_URI.sub("", doc)
    return {name: len(re.findall(pattern, scan)) for name, pattern in LEAK_PATTERNS.items()}


# ---------------------------------------------------------------- 回读核对

class _Reader(HTMLParser):
    VOID = ("meta", "br", "img", "path")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.msgs, self.cur, self.stack, self.bad = [], None, [], 0
        self.sections, self.side_links, self.external = [], [], 0

    def handle_starttag(self, name, attrs):
        attrs = dict(attrs)
        for attr in ("src", "href"):
            value = attrs.get(attr) or ""
            if value.startswith("http") and name != "a":
                self.external += 1
        if name == "section" and attrs.get("id"):
            self.sections.append(attrs["id"])
        if name in self.VOID:
            if self.cur is not None:
                if name == "br" and self._in_text():
                    self.cur["t"] += "\n"
                if name == "img":
                    self.cur["imgs"].append(attrs)
            return
        in_side = any(tag == "aside" for tag, _ in self.stack)
        self.stack.append((name, attrs.get("class", "")))
        if name == "a" and in_side and (attrs.get("href") or "").startswith("#r"):
            self.side_links.append(attrs["href"][1:])
        if name == "li" and attrs.get("class") == "msg":
            self.cur = {"who": "", "time": "", "t": "", "imgs": [], "as": []}
        elif self.cur is not None and name == "a":
            self.cur["as"].append({"href": attrs.get("href"), "cls": attrs.get("class"), "target": attrs.get("target"),
                                   "rel": attrs.get("rel"), "text": ""})

    def _in_text(self):
        return any(cls == "t" for _, cls in self.stack)

    def handle_endtag(self, name):
        if name in self.VOID:
            return
        if not self.stack or self.stack[-1][0] != name:
            self.bad += 1
            return
        self.stack.pop()
        if name == "li" and self.cur is not None and not any(t == "li" and c == "msg" for t, c in self.stack):
            self.msgs.append(self.cur)
            self.cur = None

    def handle_data(self, data):
        if self.cur is None or not self.stack:
            return
        top = self.stack[-1]
        if top[1] == "who":
            self.cur["who"] += data
        elif top[0] == "time":
            self.cur["time"] += data
        elif self._in_text():
            self.cur["t"] += data
            if top[0] == "a" and self.cur["as"]:
                self.cur["as"][-1]["text"] += data


def verify_html(source, doc):
    """把导出的 HTML 解析回来，与源数据逐条比对。返回 (是否一致, 报告)。"""
    leaves = walk_leaves(source["info"])
    reader = _Reader()
    reader.feed(doc)
    msgs = reader.msgs
    report = {
        "sourceMessages": len(leaves),
        "htmlMessages": len(msgs),
        "unclosedTags": len(reader.stack),
        "mismatchedTags": reader.bad,
        "speakerMismatches": 0,
        "timeMismatches": 0,
        "textMismatches": 0,
        "linkMismatches": 0,
        "cardTextMissing": 0,
        "imagesUndecodable": 0,
        "unsafeAnchors": 0,
        "externalResources": reader.external,
        "tocBroken": sum(1 for target in reader.side_links if target not in reader.sections),
        "tocEntries": len(reader.side_links),
        "sections": len(reader.sections),
    }
    for leaf, msg in zip(leaves, msgs):
        item, datatype = leaf["item"], leaf["datatype"]
        if item_who(item) != msg["who"] and not (not item_who(item) and msg["who"] == "（未知发送人）"):
            report["speakerMismatches"] += 1
        if item_time(item) != msg["time"]:
            report["timeMismatches"] += 1
        web = item.find("weburlitem")
        if datatype == "1":
            if text_of(item, "datadesc") != msg["t"]:
                report["textMismatches"] += 1
            for link in msg["as"]:
                if link["cls"] != "tu" or link["href"] != link["text"] or link["href"] not in text_of(item, "datadesc"):
                    report["linkMismatches"] += 1
        elif datatype == "5":
            want = text_of(web, "clean_url", "link") or text_of(item, "link", "stream_weburl", "streamweburl")
            got = [link for link in msg["as"] if link["cls"] == "ln"]
            if want.startswith("http") and not (len(got) == 1 and got[0]["href"] == want):
                report["linkMismatches"] += 1
            title = text_of(web, "pagetitle", "title") or text_of(item, "datatitle")
            if title and title not in msg["t"]:
                report["cardTextMissing"] += 1
        elif item.find("finderFeed") is not None:
            feed = item.find("finderFeed")
            if any(part and part not in msg["t"] for part in (text_of(feed, "nickname"), text_of(feed, "desc"))):
                report["cardTextMissing"] += 1
        elif web is not None and datatype not in ("2", "3", "4", "6", "8"):
            want = text_of(item, "link", "stream_weburl") or text_of(web, "clean_url", "link")
            got = [link for link in msg["as"] if link["cls"] == "ai"]
            if want.startswith("http") and not (len(got) == 1 and got[0]["href"] == want):
                report["linkMismatches"] += 1
            for part in (text_of(web, "pagetitle", "title"), text_of(web, "pagedesc", "desc")):
                if part and part not in msg["t"]:
                    report["cardTextMissing"] += 1
        for link in msg["as"]:
            if link["target"] != "_blank" or "noopener" not in (link["rel"] or "") or not (link["href"] or "").startswith("http"):
                report["unsafeAnchors"] += 1
        for image in msg["imgs"]:
            match = re.match(r"data:(image/[a-z]+);base64,(.+)$", image.get("src") or "", re.S)
            try:
                raw = base64.b64decode(match.group(2), validate=True) if match else b""
            except Exception:
                raw = b""
            if not match or sniff_mime(raw) != match.group(1):
                report["imagesUndecodable"] += 1
    report["leaks"] = scan_leaks(doc)
    checks = (
        report["sourceMessages"] == report["htmlMessages"],
        not report["unclosedTags"], not report["mismatchedTags"],
        not report["speakerMismatches"], not report["timeMismatches"], not report["textMismatches"],
        not report["linkMismatches"], not report["cardTextMissing"], not report["imagesUndecodable"],
        not report["unsafeAnchors"], not report["externalResources"], not report["tocBroken"],
        report["tocEntries"] == report["sections"],
        not any(report["leaks"].values()),
    )
    return all(checks), report


# ---------------------------------------------------------------- 命令

def summarize_favorite(row):
    try:
        source = source_from_favorite(row["content"])
    except (ExportError, ET.ParseError):
        return None
    leaves = walk_leaves(source["info"])
    times = sorted(t for t in (item_time(leaf["item"]) for leaf in leaves) if t)
    return {
        "favoriteId": row["local_id"],
        "savedAt": datetime.datetime.fromtimestamp(row["update_time"]).strftime("%Y-%m-%d %H:%M"),
        "title": source["title"] or "聊天记录",
        "messages": len(leaves),
        "images": sum(1 for leaf in leaves if leaf["datatype"] == "2"),
        "nestedRecords": sum(1 for _ in source["info"].iter("recordxml")),
        "firstMessageAt": times[0] if times else None,
        "lastMessageAt": times[-1] if times else None,
    }


def load_favorite(wdb_cli, account, which):
    where = "type = 14" if which == "latest" else "local_id = %d" % int(which)
    rows = wdb_sql(
        wdb_cli, account, "favorite.db",
        "SELECT local_id, update_time, content FROM fav_db_item WHERE %s ORDER BY update_time DESC LIMIT 1" % where, 1,
    )
    if not rows:
        raise ExportError("source", "收藏库里没有找到这条聊天记录；请先在微信里把卡片“收藏”")
    return rows[0]


def cmd_sources(args):
    wdb_cli = find_wdb_cli(args.wdb_cli)
    _, wdb_init = sibling_tools(wdb_cli)
    account = resolve_account(wdb_init, args.account)
    rows = wdb_sql(
        wdb_cli, account["account"], "favorite.db",
        "SELECT local_id, update_time, content FROM fav_db_item WHERE type = 14 ORDER BY update_time DESC LIMIT %d"
        % args.limit, args.limit,
    )
    items = [s for s in (summarize_favorite(row) for row in rows) if s]
    return emit({"schemaVersion": SCHEMA, "command": "sources", "status": "ok", "favorites": items})


def resolve_source(args):
    """返回 (source, 账号信息或 None, 工具路径)。"""
    if args.source_json:
        tools = (None, None, None)
        try:
            wdb_cli = find_wdb_cli(args.wdb_cli)
            tools = (wdb_cli,) + sibling_tools(wdb_cli)
        except ExportError:
            pass
        return source_from_json(args.source_json), None, tools
    wdb_cli = find_wdb_cli(args.wdb_cli)
    decoder, wdb_init = sibling_tools(wdb_cli)
    account = resolve_account(wdb_init, args.account)
    row = load_favorite(wdb_cli, account["account"], args.favorite)
    return source_from_favorite(row["content"]), account, (wdb_cli, decoder, wdb_init)


def cmd_export(args):
    source, account, (wdb_cli, decoder, wdb_init) = resolve_source(args)
    expected = expected_media(source["info"])
    work_dir = tempfile.mkdtemp(prefix="lov-wdb-export-")
    os.chmod(work_dir, 0o700)
    try:
        files, media_report, image_dir = {}, {"expected": len(expected), "matched": 0}, None
        if args.no_images:
            media_report["skipped"] = True
        elif args.decoded_dir:
            files, media_report = collect_media(expected, None, None, args.decoded_dir, work_dir)
        elif expected:
            if args.media_dir:
                image_dir = args.media_dir
            else:
                if account is None and wdb_init:
                    account = resolve_account(wdb_init, args.account)
                if account:
                    image_dir, _ = pick_image_dir(find_image_dirs(account["accountDir"], args.media_days), expected)
            if image_dir and decoder and os.path.isfile(decoder):
                files, media_report = collect_media(expected, image_dir, decoder, None, work_dir)
            media_report["folderFound"] = bool(image_dir)

        exported_on = args.exported_on or datetime.date.today().isoformat()
        doc, report, used_tier = None, None, 0
        for index, tier in enumerate(SHRINK_TIERS):
            doc, report = build_html(source, files, tier, exported_on, args.title, not args.no_webp)
            used_tier = index
            if not args.max_bytes or report["htmlBytes"] <= args.max_bytes:
                break
            if report["imageOptimizer"] != "pillow" or not report["imagesEmbedded"]:
                break
        if args.max_bytes and report["htmlBytes"] > args.max_bytes:
            raise ExportError(
                "size",
                "导出文件超过体积上限，压缩到最低档仍放不下",
                htmlBytes=report["htmlBytes"], maxBytes=args.max_bytes, imageOptimizer=report["imageOptimizer"],
            )
        ok, verification = verify_html(source, doc)
        out_path = os.path.abspath(args.out)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(doc)
        payload = {
            "schemaVersion": SCHEMA,
            "command": "export",
            "status": "ok" if ok else "mismatch",
            "out": out_path,
            "source": source["kind"],
            "export": report,
            "shrinkTier": used_tier,
            "media": media_report,
            "verification": verification,
            "fitsShareLimit": report["htmlBytes"] <= SHARE_MAX_BYTES,
        }
        return emit(payload, 0 if ok else 2)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def cmd_verify(args):
    source, _, _ = resolve_source(args)
    doc = read_text(args.html)
    ok, verification = verify_html(source, doc)
    return emit(
        {"schemaVersion": SCHEMA, "command": "verify", "status": "ok" if ok else "mismatch",
         "html": os.path.abspath(args.html), "htmlBytes": len(doc.encode("utf-8")), "verification": verification},
        0 if ok else 2,
    )


def publisher(args):
    web_dir = args.web_dir or os.environ.get("LOVSTUDIO_WEB_DIR")
    if not web_dir:
        raise ExportError("publish", "不知道官网仓库在哪里；用 --web-dir 指定，或设置 LOVSTUDIO_WEB_DIR")
    script = os.path.join(web_dir, "scripts", "publish-wdb-session.mjs")
    if not os.path.isfile(script):
        raise ExportError("publish", "这个官网检出里没有 scripts/publish-wdb-session.mjs；请更新检出或换一个")
    env_file = args.env_file or os.path.join(web_dir, ".env.local")
    if not os.path.isfile(env_file):
        raise ExportError("publish", "找不到带服务端密钥的环境文件；用 --env-file 指定")
    node = shutil.which("node")
    if not node:
        raise ExportError("publish", "需要 Node.js 22.6 或更新版本")
    command = [node, "--env-file=" + env_file, "--experimental-strip-types", script]
    return command, web_dir


def new_share_id():
    return "".join(secrets.choice(SHARE_ID_ALPHABET) for _ in range(SHARE_ID_LENGTH))


def publisher_env():
    env = dict(os.environ)
    # Node 自带的 fetch 默认不看代理环境变量；shell 已经配了代理时，让发布脚本走同一条路。
    if any(env.get(name) for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")):
        env.setdefault("NODE_USE_ENV_PROXY", "1")
    return env


def run_publisher(command, cwd, share_id, attempts=None):
    """运行官网的发布脚本。脚本没有给出 JSON 就退出（多为网络中断）时用同一个 ID 重试，不会留下孤儿文件。"""
    attempts = attempts or PUBLISH_ATTEMPTS
    message, code = "发布脚本失败", 1
    for attempt in range(1, attempts + 1):
        if attempt > 1:
            time.sleep(RETRY_PAUSE_SECONDS)
        try:
            done = subprocess.run(
                command, capture_output=True, text=True, cwd=cwd, env=publisher_env(), timeout=PUBLISH_TIMEOUT_SECONDS
            )
        except subprocess.TimeoutExpired:
            raise ExportError(
                "publish",
                "发布脚本超时：上传可能已经完成，但线上内容没有确认。稍后带着同一个 --id 重跑这条命令来确认",
                id=share_id, timedOut=True, attempts=attempt,
            )
        last = (done.stdout.strip().splitlines() or [""])[-1]
        try:
            return json.loads(last), done.returncode, attempt
        except ValueError:
            message = (done.stderr.strip().splitlines() or ["发布脚本失败"])[-1]
            code = done.returncode
    raise ExportError("publish", message, exitCode=code, id=share_id, attempts=attempts)


def cmd_publish(args):
    path = os.path.abspath(args.html)
    doc = read_text(path)
    size = len(doc.encode("utf-8"))
    if size > SHARE_MAX_BYTES:
        raise ExportError("publish", "文件超过分享页的体积上限", htmlBytes=size, maxBytes=SHARE_MAX_BYTES)
    leaks = scan_leaks(doc)
    if any(leaks.values()):
        raise ExportError("publish", "文件里有不该公开的账号或地址标识，已拒绝发布", leaks=leaks)
    if args.id and not SHARE_ID_PATTERN.match(args.id):
        raise ExportError("publish", "分享 ID 必须是 20 到 64 位小写字母和数字")
    command, web_dir = publisher(args)
    # ID 由这里生成并传给发布脚本：失败时知道尝试的是哪个 ID，重试也落在同一个对象上。
    share_id = args.id or new_share_id()
    command += [path, "--id", share_id]
    if args.site_url:
        command += ["--site-url", args.site_url]
    if args.dry_run:
        command.append("--dry-run")
    result, code, attempt = run_publisher(command, web_dir, share_id)
    live = bool(result.get("contentMatches"))
    status = "dry-run" if result.get("dryRun") else ("live" if live else "uploaded-not-verified")
    return emit(
        {"schemaVersion": SCHEMA, "command": "publish", "status": status, "url": result.get("url"),
         "id": result.get("id") or share_id, "newShare": not args.id, "bytes": result.get("bytes"),
         "sha256": result.get("sha256"), "liveStatus": result.get("liveStatus"),
         "contentMatches": result.get("contentMatches"), "attempts": attempt, "note": result.get("note")},
        0 if (live or result.get("dryRun")) else 1,
    )


def cmd_unpublish(args):
    if not SHARE_ID_PATTERN.match(args.id):
        raise ExportError("publish", "分享 ID 必须是 20 到 64 位小写字母和数字")
    command, web_dir = publisher(args)
    command += ["--unpublish", "--id", args.id]
    if args.site_url:
        command += ["--site-url", args.site_url]
    if args.dry_run:
        command.append("--dry-run")
    result, code, attempt = run_publisher(command, web_dir, args.id)
    offline = bool(result.get("offline"))
    status = "dry-run" if result.get("dryRun") else ("offline" if offline else "deleted-not-verified")
    return emit(
        {"schemaVersion": SCHEMA, "command": "unpublish", "status": status, "url": result.get("url"),
         "id": result.get("id"), "deleted": bool(result.get("deleted")), "liveStatus": result.get("liveStatus"),
         "note": result.get("note")},
        0 if (offline or result.get("dryRun")) else 1,
    )


def add_source_options(parser):
    parser.add_argument("--favorite", default="latest", help="收藏条目编号（sources 列出的 favoriteId），默认取最新一条聊天记录收藏")
    parser.add_argument("--source-json", help="改用 wdb_cli.py record 或 sql 的 JSON 输出作为源")
    parser.add_argument("--account", help="多账号时的账号片段")
    parser.add_argument("--wdb-cli", help="lov-wdb-cli 的 wdb_cli.py 路径")


def add_publish_options(parser):
    parser.add_argument("--web-dir", help="官网仓库检出（含 scripts/publish-wdb-session.mjs）")
    parser.add_argument("--env-file", help="带服务端密钥的环境文件，默认 <web-dir>/.env.local")
    parser.add_argument("--site-url", help="站点地址，默认 https://lovstudio.ai")
    parser.add_argument("--dry-run", action="store_true", help="只演练，不上传也不删除")


def build_parser():
    parser = argparse.ArgumentParser(description="把微信聊天记录卡片导出成自包含 HTML，可选发布成分享链接")
    sub = parser.add_subparsers(dest="command", required=True)

    sources = sub.add_parser("sources", help="列出收藏库里的聊天记录")
    sources.add_argument("--limit", type=int, default=10)
    sources.add_argument("--account")
    sources.add_argument("--wdb-cli")
    sources.set_defaults(func=cmd_sources)

    export = sub.add_parser("export", help="生成 HTML 并自动回读核对")
    add_source_options(export)
    export.add_argument("--out", required=True, help="输出的 HTML 路径")
    export.add_argument("--title", help="页面标题，默认用记录自带的标题")
    export.add_argument("--no-images", action="store_true", help="不内嵌图片，只留占位")
    export.add_argument("--media-dir", help="微信记录文件夹里的 Img 目录；默认按文件名自动匹配")
    export.add_argument("--decoded-dir", help="已解码图片的目录（文件名同微信记录文件夹），跳过解码")
    export.add_argument("--media-days", type=int, default=60, help="自动匹配时只看最近多少天内变动的记录文件夹")
    export.add_argument("--max-bytes", type=int, default=SHARE_MAX_BYTES, help="体积上限，超出时逐级压缩图片；0 表示不限")
    export.add_argument("--no-webp", action="store_true", help="压缩图片时只用 JPEG；读者的查看器不支持 WebP 时使用")
    export.add_argument("--exported-on", help="写进页面的导出日期，默认今天")
    export.set_defaults(func=cmd_export)

    verify = sub.add_parser("verify", help="把已导出的 HTML 与源数据重新核对")
    add_source_options(verify)
    verify.add_argument("--html", required=True)
    verify.set_defaults(func=cmd_verify)

    publish = sub.add_parser("publish", help="发布到 /share/wdb/session/<id>")
    publish.add_argument("--html", required=True)
    publish.add_argument("--id", help="只在更新已有分享时传；新分享自动生成 24 位随机 ID")
    add_publish_options(publish)
    publish.set_defaults(func=cmd_publish)

    unpublish = sub.add_parser("unpublish", help="下线一个分享")
    unpublish.add_argument("--id", required=True)
    add_publish_options(unpublish)
    unpublish.set_defaults(func=cmd_unpublish)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ExportError as error:
        return emit(
            {"schemaVersion": SCHEMA, "command": args.command, "status": "error",
             "error": {"stage": error.stage, "message": str(error), "debug": error.debug}},
            1,
        )
    except ET.ParseError as error:
        return emit(
            {"schemaVersion": SCHEMA, "command": args.command, "status": "error",
             "error": {"stage": "source", "message": "源数据不是合法的 XML", "debug": {"detail": str(error)}}},
            1,
        )


if __name__ == "__main__":
    sys.exit(main())
