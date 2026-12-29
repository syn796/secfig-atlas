"""采集 IACR ePrint 全年归档或最近七天更新的论文元数据。"""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from collections.abc import AsyncIterator, Iterable
from typing import Any
from urllib.parse import urlsplit

import httpx
import pymupdf
from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from pipeline.models import PaperRecord

from .base import BaseSource, _retry_after, clean_text, find_artifact, official_url, parse_authors
from .dblp_oa import _normalize

_DOMAIN = "eprint.iacr.org"
_ROOT = f"https://{_DOMAIN}"
_ARCHIVE_DELAY = 3.0
_ARCHIVE_URL = re.compile(re.escape(_ROOT) + r"/(?:\d{4}/(?:\?offset=\d+)?|days/7)")
_CHALLENGE_TITLE = re.compile(
    rb"<title>\s*(?:just a moment|one moment,? please|attention required|captcha)\b",
    re.IGNORECASE,
)

# 只接受已核对过抓取规则的公开全文路径，禁止跟随重定向到其他来源。
_PDF_PATHS = {
    "arxiv.org": (15.0, r"/pdf/\d{4}\.\d{4,5}(?:\.pdf)?"),
    "www.usenix.org": (10.0, r"/system/files/[\w.-]+\.pdf"),
    "www.ndss-symposium.org": (3.0, r"/wp-content/uploads/[\w.-]+\.pdf"),
    "petsymposium.org": (3.0, r"/popets/\d{4}/popets-\d{4}-\d+\.pdf"),
    "drops.dagstuhl.de": (4.0, r"/storage/00lipics/[\w-]+/([\w.]+)/\1\.pdf"),
    "fc24.ifca.ai": (4.0, r"/preproceedings/\d+\.pdf"),
    "fc25.ifca.ai": (4.0, r"/preproceedings/\d+\.pdf"),
}


def _pdf_host(url: str | None) -> str | None:
    """校验完整链接，避免把论文页或任意外部地址交给下载器。"""
    if not url:
        return None
    try:
        host = urlsplit(url).netloc
    except ValueError:
        return None
    if host in _PDF_PATHS and re.fullmatch(re.escape(f"https://{host}") + _PDF_PATHS[host][1], url):
        return host
    return None


def match_open_copy(
    paper: PaperRecord, title: str, authors: Iterable[str], pdf_url: str | None
) -> PaperRecord | None:
    """以题名和至少一名共同作者确认开放版本，保留 ePrint 编号、年份及原摘要。"""
    host = _pdf_host(pdf_url)
    if not host or not pdf_url or _normalize(title) != _normalize(paper.title):
        return None
    known = {_normalize(a) for a in paper.authors} - {""}
    if not known.intersection(map(_normalize, authors)):
        return None
    arxiv_id = pdf_url.rsplit("/", 1)[-1].removesuffix(".pdf") if host == "arxiv.org" else None
    if paper.arxiv_id and arxiv_id and paper.arxiv_id != arxiv_id:
        return None
    return paper.model_copy(
        update={
            "pdf_url": pdf_url,
            "oa_source": "arxiv" if arxiv_id else "official",
            "arxiv_id": arxiv_id or paper.arxiv_id,
        }
    )


def valid_pdf(content: bytes) -> bool:
    """排除返回成功状态的错误页、加密文档及无法加载首页的损坏文件。"""
    if not content.startswith(b"%PDF-"):
        return False
    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            if not doc.is_pdf or doc.needs_pass or not len(doc):
                return False
            return doc.load_page(0) is not None
    except (RuntimeError, ValueError, pymupdf.FileDataError):
        return False


def _entry(row: Tag) -> tuple[int, str, bool] | None:
    """从同一条目的摘要、编号和下载链接核对年份与论文编号。"""
    key = None
    abstract = row.select_one(".paper-abstract[id]")
    if abstract and (match := re.fullmatch(r"abstract-(\d{4})-(\d+)", str(abstract["id"]))):
        key = int(match[1]), match[2]

    # 归档页把编号和正文分成相邻两块。撤稿后仍可看到摘要，但不再提供 PDF。
    header = row.find_previous_sibling()
    if header and header.select_one(".papertitle"):
        header = None
    for block in (header, row):
        if block is None:
            continue
        for link in block.select("a[href]"):
            url = official_url(str(link["href"]), _ROOT, _DOMAIN)
            if not url:
                continue
            match = re.fullmatch(r"/(\d{4})/(\d+)(\.pdf|/)?", urlsplit(url).path)
            if not match:
                continue
            linked_key = int(match[1]), match[2]
            if key is None:
                key = linked_key
            if key == linked_key and match[3] == ".pdf":
                return (*key, True)
    return (*key, False) if key else None


def _next_page(soup: BeautifulSoup, url: str) -> str | None:
    """仅跟进同一归档中向前翻页的偏移量，避免重访旧页。"""
    current = urlsplit(url)
    offset = int(current.query.removeprefix("offset=") or "0")
    for link in soup.select('.pagination a[href], a[rel~="next"][href]'):
        if "next" not in link.get("rel", []) and not link.get_text(strip=True).lower().startswith(
            "next"
        ):
            continue
        target = official_url(str(link["href"]), url, _DOMAIN)
        if not target:
            continue
        page = urlsplit(target)
        match = re.fullmatch(r"offset=(\d{1,9})", page.query)
        if page.path == current.path and match and int(match[1]) > offset:
            return f"{_ROOT}{current.path}?{page.query}"
    return None


class IACRSource(BaseSource):
    """归档只提供元数据。可传入开放出版物索引，为同一论文匹配合规的全文。"""

    venue = "iacr_eprint"

    def __init__(self, *, open_copies: Iterable[PaperRecord] = (), **kwargs: Any) -> None:
        kwargs.setdefault("backoff", _ARCHIVE_DELAY)
        super().__init__(**kwargs)
        self._copies: defaultdict[str, list[PaperRecord]] = defaultdict(list)
        for copy in open_copies:
            if _pdf_host(copy.pdf_url):
                self._copies[_normalize(copy.title)].append(copy)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._blocked: set[str] = set()

    async def _request(self, url: str, *, pdf: bool = False) -> httpx.Response | None:
        """按站串行，跨站共享并发额度。先检查拒绝和挑战标记，再决定是否重试。"""
        host = _pdf_host(url) if pdf else _DOMAIN
        if not host or (not pdf and not _ARCHIVE_URL.fullmatch(url)):
            return None
        interval = _PDF_PATHS[host][0] if pdf else _ARCHIVE_DELAY
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/pdf" if pdf else "text/html",
        }
        # 全文失败留给其他开放版本，只有归档页的临时故障才做有限重试。
        retries = 0 if pdf else self.retries
        async with self._locks[host]:
            if host in self._blocked:
                return None
            for attempt in range(retries + 1):
                await self.limiter.wait(host)
                delay = self.backoff * 2**attempt
                try:
                    async with self.limiter.semaphore:
                        self.limiter.defer(host, interval)
                        response = await self.client.get(
                            url, headers=headers, follow_redirects=False
                        )
                except httpx.RequestError as exc:
                    reason = type(exc).__name__
                else:
                    status = response.status_code
                    cooldown = _retry_after(response.headers.get("Retry-After", ""))
                    if cooldown or status == 429:
                        self.limiter.defer(host, max(cooldown, 60.0 if status == 429 else 0.0))
                    if (
                        status in (401, 403)
                        or response.headers.get("cf-mitigated", "").lower() == "challenge"
                        or _CHALLENGE_TITLE.search(response.content[:4096])
                    ):
                        self._blocked.add(host)
                        self.logger.warning("站点拒绝访问，本轮停止请求 %s，HTTP %d", host, status)
                        return None
                    if status == 200:
                        return response
                    reason = f"HTTP {status}"
                    if status not in (408, 425, 429) and status < 500:
                        break
                if attempt < retries:
                    self.limiter.defer(host, delay)
            self.logger.warning("请求失败 %s，%s", url, reason)
            return None

    async def fetch_pdf(self, paper: PaperRecord) -> bytes | None:
        """仅返回从允许的开放站点取得且能打开的全文。"""
        if not paper.pdf_url or paper.venue != self.venue:
            return None
        response = await self._request(paper.pdf_url, pdf=True)
        if response is None:
            return None
        if not valid_pdf(response.content):
            self.logger.warning("全文校验失败 %s", paper.paper_id)
            return None
        return response.content

    @staticmethod
    def list_url(year: int | None = None) -> str:
        return f"{_ROOT}/{year}/" if year is not None else f"{_ROOT}/days/7"

    def parse_list(self, html: str | BeautifulSoup, year: int | None = None) -> list[PaperRecord]:
        soup = BeautifulSoup(html, "lxml") if isinstance(html, str) else html
        papers = {}
        for row in soup.select(".paperList > div, .paper, li"):
            heading = row.select_one(".papertitle")
            if not heading or not (title := clean_text(heading.get_text(" "))):
                continue
            entry = _entry(row)
            if not entry:
                continue
            paper_year, number, has_pdf = entry
            key = paper_year, number
            if key in papers or (year is not None and year != paper_year):
                continue
            url = f"{_ROOT}/{paper_year}/{number}"
            abstract = row.select_one(".paper-abstract")
            try:
                # https://eprint.iacr.org/robots.txt 明确禁止爬虫下载 PDF。
                # 原站链接只用来识别未撤稿条目，不向通用下载器发布。
                paper = self.record(
                    paper_year,
                    number,
                    title=title,
                    paper_url=url,
                    oa_source="unknown",
                    authors=parse_authors(row.select_one(".summaryauthors")),
                    abstract=clean_text(abstract.get_text(" ")) if abstract else "",
                    artifact_url=find_artifact(row, url),
                )
                if has_pdf:
                    for copy in self._copies.get(_normalize(title), ()):
                        matched = match_open_copy(paper, copy.title, copy.authors, copy.pdf_url)
                        if matched:
                            paper = matched
                            break
                papers[key] = paper
            except ValidationError as exc:
                self.logger.warning("跳过不符合数据模型的预印本 %s，%s", url, exc)
        return list(papers.values())

    async def collect(
        self, year: int | None = None, limit: int | None = None
    ) -> AsyncIterator[PaperRecord]:
        url = self.list_url(year)
        seen = set()
        while url and (limit is None or len(seen) < limit):
            response = await self._request(url)
            if response is None or not response.text:
                return
            soup = BeautifulSoup(response.text, "lxml")
            papers = self.parse_list(soup, year)
            if not papers:
                # 未开年的归档仍返回 HTTP 200，正文明确标注结果为空。
                heading = soup.select_one("#eprintContent h5")
                if heading and clean_text(heading.get_text(" ")).casefold() == "no results":
                    self.logger.info("预印本归档暂无论文 %s", url)
                    return
                self.logger.warning("未识别到预印本列表 %s", url)
            for paper in papers:
                if paper.paper_id in self.skip_ids or paper.paper_id in seen:
                    continue
                seen.add(paper.paper_id)
                yield paper
                if limit is not None and len(seen) >= limit:
                    return
            url = _next_page(soup, url)
