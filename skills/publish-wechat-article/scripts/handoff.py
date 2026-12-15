"""Read-only checks shared by preflight, creation and updates."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


def add_options(parser):
    parser.add_argument("--media-package", type=Path, help="经过审稿与微信转换的媒体目录。")
    parser.add_argument("--share-cover-logo", action=argparse.BooleanOptionalAction, default=None,
                        help="仅按本次明确要求覆盖分享封面 Logo 策略。")


def editorial_mode(source: Path, text: str, title: str, digest: str | None) -> str:
    manifest = source.parent / "article-manifest.json"
    if not manifest.exists():
        return "auto"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise TypeError
        if "editorial_review" not in data:
            return "auto"
        review = data["editorial_review"]
        if not isinstance(review, dict) or review.get("mode") not in ("auto", "benchmark", "case-study"):
            raise TypeError
        for key in ("verbatim_count", "question_count"):
            if type(review.get(key)) is not int or review[key] < 0:
                raise TypeError
        excerpt = data.get("excerpt", "")
        payload = json.dumps([text, title, excerpt], ensure_ascii=False).encode()
        if (title == data.get("title", "") and (digest is None or digest == excerpt)
                and hashlib.sha256(payload).hexdigest() == review.get("input_sha256")):
            return review["mode"]
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError("文章审稿清单损坏，请重新导出。") from exc
    raise ValueError("审稿记录与正文、标题或摘要不一致，请从确认稿重新生成。")


def benchmark(text: str, title: str, mode: str) -> bool:
    if mode == "benchmark" or re.search(r"综合排名|总排名|加权评分|评分权重", text):
        return True
    if re.search(r"排行榜|雷达图|榜单", text) and re.search(r"权重|分数|得分|评分|第一名|总分|排名", text):
        return True
    methods = re.findall(r"^##[ \t]+(测试方法|测试结果|评分方法|评分示例|评价指标)\s*$", text, re.M)
    if {"评价指标", "评分方法", "评分示例"}.intersection(methods) or {"测试方法", "测试结果"} <= set(methods):
        return True
    # A ranking of possible answers from the same run is not a model ranking.
    claims = []
    for line in text.splitlines():
        if re.search(r"候选(?:答案|项|结果|记录|片段|路线|句|词)", line):
            if not re.search(r"总分|权重|评分|(?:工具|模型|方案|产品)的?排名", line):
                continue
        claims.append(line)
    body = "\n".join(claims)
    ranking = re.search(r"排名|第一名|总分", body)
    score = re.search(r"评分|得分|分数|权重", body)
    if ranking and score:
        return True
    return bool(mode != "case-study" and re.search(r"评测|调研|benchmark", title, re.I) and (ranking or score or "测试结果" in methods))


def media_evidence(source: Path, text: str, artifact: Path | None, package: Path | None):
    from bs4 import BeautifulSoup
    source = source.resolve()
    root = package.resolve() if package else source.parent
    needed = (package is not None or (root / "check/transfer.json").exists()
              or (root / "media.json").exists() and (root / "manuscript.md").exists())
    if re.search(r"::media\[|<(audio|video|iframe|mp-common-mpaudio|details)\b|data:(?:video|audio)/", text, re.I):
        raise ValueError("正文仍含审稿媒体或折叠组件，请先转换为微信图文。")
    if artifact and artifact.is_file():
        html = artifact.read_text(encoding="utf-8")
        page = BeautifulSoup(html, "html.parser")
        if ("::media[" in html or any(not n.find_parent("mp-common-videosnap") for n in
                page.select("video,audio,details,iframe,mp-common-mpaudio,embed,object,script"))
                or re.search(r"data:(?:audio|video)/", html, re.I)):
            raise ValueError("微信 HTML 含未转换音视频、交互或脚本，请重新导出。")
    if not needed:
        return {}
    if not artifact or source != root / "article.md" or artifact.resolve() != root / "article.lovpen.wechat.html":
        raise ValueError("请使用同一媒体包导出的 article.md 和 article.lovpen.wechat.html。")
    from article_media import verify_transfer
    transfer = verify_transfer(root)
    if hashlib.sha256(text.encode()).hexdigest() != transfer["articleSha256"]:
        raise ValueError("预检正文与媒体包不一致。")
    count = sum(len(item["editorAttachments"]) for item in transfer["media"])
    return {"mediaTransferVerified": True, "mediaTransferSha256": transfer_hash(root),
            "nativePlayersRequired": count,
            "channelsRequired": sum(row["route"] == "channels" for row in transfer["media"]),
            "nativePlayersPending": count > 0}


def transfer_hash(root):
    return hashlib.sha256((root / "check/transfer.json").read_bytes()).hexdigest()
