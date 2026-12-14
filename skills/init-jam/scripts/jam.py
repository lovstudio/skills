#!/usr/bin/env python3
"""Compile text-only Jam plans locally and verify visitor-visible results via GET."""
import argparse
import hashlib
import json
import os
import re
import sys
import hmac
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://workspace-endpoint.openagents.org/v1/guest-links/public/"
GUEST = re.compile(r"https://(?:jam\.openagents\.org/|workspace\.openagents\.org/jam/)([A-Za-z0-9_-]{6,96})/?")
PUBLIC = re.compile(r"https://jam\.openagents\.org/~[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/?")
PRIVATE = re.compile(
    r"(?i)(?:[?&](?:token|key|secret|access_token|signature)=|/own/|/setup/|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY|(?:api[_-]?key|password|authorization|access[_-]?token)\s*[:=]\s*\S+|"
    r"\b(?:gh[pousr]_|sk-|github_pat_)[\w-]{12,}|bearer\s+[\w.-]{10,}|"
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|(?<!\d)1[3-9]\d{9}(?!\d)|"
    r"file://|/(?:Users|home|private/var|var/folders)/|[a-z]:\\Users\\|~/|"
    r"https?://[^/\s]+:[^/\s]+@)"
)


class Problem(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Problem(message)


def clean(value, field, limit, single=False):
    require(isinstance(value, str) and value.strip(), field + " 缺失或为空")
    s = value.strip().replace("\r\n", "\n")
    require(len(s) <= limit, field + " 超出长度上限")
    require(not single or len(s.splitlines()) == 1, field + " 应为单行")
    require(not PRIVATE.search(s) and "\x00" not in s, field + " 可能含敏感信息，请在本地核对")
    return s


def compile_plan(plan):
    needed = {"title", "owner_name", "agent_name", "agent_type", "intro",
              "knowledge", "knowledge_summary", "topics"}
    require(isinstance(plan, dict) and set(plan) == needed,
            "请对照示例检查字段，原始文件、测试题、账号凭据和 Skill 源码不能随稿上传")
    out = {k: clean(plan[k], k, n, k != "knowledge") for k, n in
           [("title", 100), ("owner_name", 100), ("agent_name", 60),
            ("agent_type", 60), ("intro", 159), ("knowledge", 100000),
            ("knowledge_summary", 200)]}
    require(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", out["agent_name"]), "账号只用小写字母、数字及分隔短横线，不带 @")
    require(out["agent_name"] != "jam-guide" and "如何参与 Jam" not in out["title"], "请替换通用引导页身份")
    topics = plan["topics"]
    require(isinstance(topics, list) and 1 <= len(topics) <= 10, "首次创建需要 1 到 10 个话题")
    rows, names, questions = [], set(), set()
    for i, item in enumerate(topics, 1):
        key = "话题 %d " % i
        require(isinstance(item, dict) and set(item) == {"title", "summary", "question"}, key + "字段应为 title、summary、question")
        title = clean(item["title"], key + "标题", 40, True)
        body = clean(item["summary"], key + "正文", 7000)
        question = clean(item["question"], key + "示例", 500, True)
        require(not body.startswith("#") and not re.search(r"!\[.*?\]\(", body), key + "请移除开头标题或附件引用")
        require(title != "如何参与 Jam" and title.casefold() not in names and question.casefold() not in questions, key + "标题或示例重复，或包含默认引导")
        names.add(title.casefold())
        questions.add(question.casefold())
        body = body + "\n\n**可以这样问**\n\n" + question
        require(len(body) <= 7000, key + "含示例后超过 7000 字符")
        rows.append(dict(title=title, summary=body, files=[]))
    out.update(hosting="cloud", topics=rows, files=[], skills=[], skill_notes={}, skills_recommended=[])
    return out


def fingerprint(data):
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def read_plan(path):
    return compile_plan(json.loads(Path(path).read_text(encoding="utf-8")))


def serialize(draft):
    return json.dumps(draft, ensure_ascii=False, indent=2) + "\n"


def prepare(plan, target):
    draft = read_plan(plan)
    serialized = serialize(draft)
    if target:
        with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(serialized.encode("utf-8"))
    return {"state": "prepared" if target else "checked", "topics": len(draft["topics"]),
            "knowledge_sha256": fingerprint(draft["knowledge"]), "draft_sha256": fingerprint(serialized),
            "uploaded": False}


class StrictHTTP(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Problem("服务发生重定向，请从官方页面重新核实链接")


def create_review(plan, approved_sha256):
    """For a trusted host with a private handoff. No terminal output or auto-confirm."""
    data = serialize(read_plan(plan))
    require(hmac.compare_digest(fingerprint(data), approved_sha256), "审核后材料有变化，请重新核对")
    request = Request("https://workspace-endpoint.openagents.org/v1/jam/setup",
                      data=data.encode("utf-8"), method="POST",
                      headers={"Content-Type": "application/json", "User-Agent": "jam-setup/0.1"})
    try:
        with build_opener(StrictHTTP()).open(request, timeout=30) as resp:
            review = json.loads(resp.read(1024 * 1024))["data"]["setupUrl"]
    except HTTPError as exc:
        raise Problem("OpenAgents HTTP %d" % exc.code) from None
    except (OSError, KeyError, TypeError, ValueError):
        raise Problem("未确认私有草稿状态，请先检查已有草稿，不要重复提交") from None
    require(isinstance(review, str) and re.fullmatch(
        r"https://(?:jam|workspace)\.openagents\.org/[^\s\\]+", review),
        "无法确认审核页面的来源")
    return review


def fetch(url):
    req = Request(url, headers={"User-Agent": "jam-readback/0.1", "Cache-Control": "no-cache"})
    with build_opener(StrictHTTP()).open(req, timeout=20) as resp:
        raw = resp.read(8 * 1024 * 1024 + 1)
    require(len(raw) <= 8 * 1024 * 1024, "响应过大，请在访客页面手工核验")
    return raw.decode("utf-8")


class Preview(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("property") == "og:image":
            match = re.fullmatch(r"https://workspace\.openagents\.org/jam/og/([a-zA-Z0-9_-]{6,96})", a.get("content") or "")
            if match:
                self.ids.add(match[1])


def guest_id(url):
    match = GUEST.fullmatch(url)
    if match:
        return match[1]
    require(PUBLIC.fullmatch(url), "只接受无参数的 OpenAgents 访客或公开地址。管理链接请勿粘贴")
    parser = Preview()
    parser.feed(fetch(url))
    require(len(parser.ids) == 1, "无法核对公开地址，请用分享面板中的原访客链接复核")
    return next(iter(parser.ids))


def data_at(url):
    d = json.loads(fetch(url))
    require(isinstance(d, dict) and isinstance(d.get("data"), dict), "服务响应缺少 data")
    return d["data"]


def snapshot(url):
    key = guest_id(url)
    base = API + key
    info = data_at(base)
    require(guest_id(info.get("url") or "") == key, "返回的访客链接与输入不符")
    if PUBLIC.fullmatch(url):
        require((info.get("publicUrl") or "").rstrip("/") == url.rstrip("/"), "公开地址已变化，请核对目标")
    batch = data_at(base + "/messages?limit=100")
    require(batch.get("hasMore") is False, "消息有分页，无法证明话题完整，请按访客页面逐项核对")
    events = batch.get("messages")
    require(isinstance(events, list), "缺少访客消息")
    return info, events


def inspect(info, events, expected=None, need_public=False, need_fork=False, count=None, agent=None):
    issues = []
    topics, intros = [], []
    for entry in events:
        meta = entry.get("metadata") or {}
        kind = meta.get("share_seed_kind")
        body = (entry.get("payload") or {}).get("content")
        if kind in ("topic", "intro"):
            require(isinstance(body, str) and body.strip(), "话题或开场白内容缺失")
            (topics if kind == "topic" else intros).append(body.strip().replace("\r\n", "\n"))
    names = [t.split("\n")[0].removeprefix("## ").strip() for t in topics]
    require(isinstance(info.get("published"), bool), "无法判断是否发布")
    published = info["published"]
    link = info.get("publicUrl") or ""
    if published and not PUBLIC.fullmatch(link):
        issues.append("public_url")
    if (need_public or need_fork) and not published:
        issues.append("not_published")
    if need_fork and info.get("canFork") is not True:
        issues.append("fork_disabled")
    if not topics or len(names) != len(set(names)) or "如何参与 Jam" in names:
        issues.append("missing_duplicate_or_guide_topic")
    if len(intros) != 1:
        issues.append("intro_count")
    if count is not None and len(topics) != count:
        issues.append("topic_count")
    if expected:
        if (info.get("thread") or {}).get("title") != expected["title"]:
            issues.append("title")
        if (info.get("owner") or {}).get("name") != expected["owner_name"]:
            issues.append("owner")
        if intros != [expected["intro"]]:
            issues.append("intro")
        wanted = ["## " + t["title"] + "\n\n" + t["summary"] for t in expected["topics"]]
        if len(topics) != len(wanted):
            issues.append("expected_topic_count")
        for i, row in enumerate(wanted):
            if i >= len(topics) or topics[i] != row:
                issues.append("topic_%02d" % (i+1))
        if agent and agent != expected["agent_name"]:
            issues.append("conflicting_agent")
        agent = expected["agent_name"]
    primary = [a for a in info.get("agents", []) if not a.get("broughtBy")]
    agents = [a for a in primary if not agent or a.get("name") == agent]
    if len(agents) != 1 or not agents[0].get("name") or agents[0]["name"] == "jam-guide":
        issues.append("agent")
    ready = len(agents) == 1 and agents[0].get("cloud") is True and agents[0].get("online") is True and agents[0].get("copyStatus") == "ready"
    if len(agents) == 1 and not ready:
        issues.append("cloud_not_ready")
    return {"state": "published" if published else "link_only", "topics": len(topics),
            "samples": sum("**可以这样问**" in t for t in topics),
            "cloud_ready": ready if len(agents) == 1 else None,
            "fork": info.get("canFork") is True, "content_checked": expected is not None,
            "private_knowledge_checked": False, "answers_tested": False, "issues": issues}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare", help="Local validation only. Write a private draft with --out.")
    prep.add_argument("plan")
    prep.add_argument("--out")
    verify = sub.add_parser("verify", help="GET visitor data, never post or publish.")
    verify.add_argument("url")
    verify.add_argument("--plan")
    verify.add_argument("--count", type=int)
    verify.add_argument("--agent")
    verify.add_argument("--require-published", action="store_true")
    verify.add_argument("--require-fork", action="store_true")
    a = cli.parse_args()
    try:
        if a.command == "prepare":
            result = prepare(a.plan, a.out)
        else:
            expected = read_plan(a.plan) if a.plan else None
            info, events = snapshot(a.url)
            result = inspect(info, events, expected, a.require_published, a.require_fork, a.count, a.agent)
    except Problem as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except HTTPError as exc:
        print("OpenAgents HTTP %d" % exc.code, file=sys.stderr)
        return 2
    except FileExistsError:
        print("输出已存在，请指定新文件", file=sys.stderr)
        return 2
    except (URLError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print("核对输入、网络或服务格式。错误类型 " + type(exc).__name__, file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result.get("issues")))


if __name__ == "__main__":
    sys.exit(main())
