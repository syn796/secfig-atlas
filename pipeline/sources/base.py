"""公开论文元数据的异步请求、限流和通用字段处理。"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import nullcontext
from email.utils import parsedate_to_datetime
from itertools import batched, islice
from typing import Any, ClassVar, Self
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import Tag

from pipeline.models import VENUE_CATALOG, PaperRecord, VenueId

USER_AGENT = "SecFigAtlas/0.1 (public research metadata)"


def clean_text(value: str) -> str:
    """去掉首尾空白，并把连续空白合为一个空格。"""
    return " ".join(value.split())


def official_url(href: str, base_url: str, domain: str) -> str | None:
    """只接受官方网站及其子域的网页或文件链接。"""
    if not href.strip() or "\\" in href:
        return None
    try:
        url = urljoin(base_url, href.strip())
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.port not in (None, 80, 443):
            return None
    except ValueError:
        return None
    if parts.scheme not in {"https", "http"} or parts.username is not None:
        return None
    if host == domain or host.endswith("." + domain):
        return url
    return None


def parse_authors(byline: Tag | None) -> list[str]:
    """先剔除嵌套的括号内机构，再按逗号、分号和连词分隔姓名。"""
    if not byline:
        return []
    text = clean_text(byline.get_text(" ", strip=True))
    text = re.sub(r"^Authors?\s*:\s*", "", text, flags=re.IGNORECASE)
    while re.search(r"\([^()]*\)", text):
        text = re.sub(r"\([^()]*\)", "", text)
    return [s for part in re.split(r"[,;]|\band\b", text) if (s := clean_text(part))]


def find_artifact(node: Tag, base_url: str, *, allow_marked: bool = False) -> str | None:
    """在单篇论文的范围内查找仓库或存档，优先选择明确标注的链接。"""
    links = []
    base = urlsplit(base_url)
    for link in node.select("a[href]"):
        label = link.get_text(" ", strip=True) + " " + str(link.get("title", ""))
        marked = re.search(r"\b(?:artifacts?|code|repository|dataset)\b", label, re.IGNORECASE)
        links.append((bool(marked), str(link["href"])))
    links.sort(key=lambda pair: pair[0], reverse=True)
    links.extend(
        (False, url)
        for url in re.findall(r"""https?://[^\s<>"']+""", node.get_text(" "), re.IGNORECASE)
    )
    for marked, href in links:
        href = href.strip()
        if not href or href.startswith(("#", "?")) or "\\" in href:
            continue
        try:
            url = urljoin(base_url, href.rstrip(".,;:)]}"))
            parts = urlsplit(url)
            host = (parts.hostname or "").removeprefix("www.")
            if parts.port not in (None, 80, 443):
                continue
        except ValueError:
            continue
        if not host or parts.scheme not in ("https", "http") or parts.username is not None:
            continue
        if host in {"github.com", "gitlab.com"} and re.match(r"^/[^/]+/[^/]+", parts.path):
            return url
        if host == "zenodo.org" and re.match(r"^/records?/\d+/?$", parts.path):
            return url
        if host in {"doi.org", "dx.doi.org"} and re.fullmatch(
            r"/10\.5281/zenodo\.\d+/?", parts.path, re.IGNORECASE
        ):
            return url
        same_page = host == (base.hostname or "").removeprefix("www.") and (
            parts.path.rstrip("/") == base.path.rstrip("/")
        )
        if allow_marked and marked and not same_page and not parts.path.lower().endswith(".pdf"):
            return url
    return None


class RequestLimiter:
    """同一次采集共享并发数、各站点的请求间隔及服务器要求的冷却时间。"""

    _intervals: ClassVar[dict[str, float]] = {
        "export.arxiv.org": 3.0,
        "api.semanticscholar.org": 1.0,
        "api.dblp.org": 1.0,
        "dblp.org": 1.0,
    }

    def __init__(self, concurrency: int = 4, interval: float | None = None) -> None:
        if concurrency < 1 or (interval is not None and interval < 0):
            raise ValueError("并发数须为正，间隔须非负")
        self.concurrency = concurrency
        self.interval = interval
        self.semaphore = asyncio.Semaphore(concurrency)
        self.arxiv_lock = asyncio.Lock()
        self._locks = defaultdict(asyncio.Lock)
        self._next = defaultdict(float)

    async def wait(self, host: str) -> None:
        """按开始时间排队，等待时若收到新的限速要求则继续等待。"""
        interval = self.interval if self.interval is not None else self._intervals.get(host, 0.5)
        async with self._locks[host]:
            while (delay := self._next[host] - time.monotonic()) > 0:
                await asyncio.sleep(delay)
            self._next[host] = time.monotonic() + interval

    def defer(self, host: str, delay: float) -> None:
        self._next[host] = max(self._next[host], time.monotonic() + delay)


def _retry_after(value: str) -> float:
    """兼容秒数和 HTTP 日期格式的 Retry-After。"""
    try:
        if value.isdecimal():
            return float(int(value))
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError, OSError):
        return 0.0


class BaseSource:
    """负责请求与错误隔离。外部注入的客户端由调用者关闭。"""

    venue: VenueId

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        user_agent: str = USER_AGENT,
        limiter: RequestLimiter | None = None,
        concurrency: int = 4,
        retries: int = 3,
        backoff: float = 1.0,
        skip_ids: set[str] | None = None,
    ) -> None:
        if retries < 0 or backoff < 0:
            raise ValueError("重试次数与退避时间须非负")
        self.client = client if client is not None else httpx.AsyncClient(timeout=30.0)
        self._owns_client = client is None
        self.user_agent = user_agent
        self.limiter = limiter or RequestLimiter(concurrency)
        self.retries = retries
        self.backoff = backoff
        self.skip_ids = skip_ids if skip_ids is not None else set()
        self.logger = logging.getLogger(type(self).__module__)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owns_client:
            await self.client.aclose()

    def collect(self, year: int, limit: int | None = None) -> AsyncIterator[PaperRecord]:
        """按年份返回尚未采集的论文，由具体来源实现。"""
        raise NotImplementedError

    def paper_id(self, year: int, slug: str) -> str:
        return f"{self.venue}-{year}-{slug}"

    def record(self, year: int, slug: str, **fields: Any) -> PaperRecord:
        """从统一目录填充会场字段，交给共享模型校验。"""
        return PaperRecord(
            paper_id=self.paper_id(year, slug),
            venue=self.venue,
            venue_name=VENUE_CATALOG[self.venue]["name"],
            year=year,
            **fields,
        )

    async def _get(self, url: str, **kwargs: Any) -> httpx.Response | None:
        headers = httpx.Headers(kwargs.pop("headers", None))
        headers.setdefault("User-Agent", self.user_agent)
        kwargs.setdefault("follow_redirects", True)
        try:
            host = httpx.URL(url).host
        except httpx.InvalidURL:
            self.logger.warning("跳过无效网址")
            return None
        # 参数和请求头可能带有访问密钥，不写入日志。
        target = url.partition("?")[0]
        for attempt in range(self.retries + 1):
            delay = self.backoff * 2**attempt
            try:
                single = self.limiter.arxiv_lock if host == "export.arxiv.org" else nullcontext()
                async with single, self.limiter.semaphore:
                    await self.limiter.wait(host)
                    response = await self.client.get(url, headers=headers, **kwargs)
                if response.is_success:
                    return response
                status = response.status_code
                if status not in {408, 425, 429} and status < 500:
                    self.logger.warning("请求失败 %s，状态码 %d", target, status)
                    return None
                reason = f"HTTP {status}"
                cooldown = _retry_after(response.headers.get("Retry-After", ""))
                if cooldown or status == 429:
                    delay = max(delay, cooldown)
                    self.limiter.defer(host, delay)
            except httpx.RequestError as exc:
                reason = type(exc).__name__
            except httpx.InvalidURL:
                self.logger.warning("请求或重定向网址无效，来源为 %s", host)
                return None
            if attempt == self.retries:
                self.logger.warning("放弃请求 %s，%s", target, reason)
                return None
            self.logger.warning("请求 %s 出现 %s，%.1f 秒后重试", target, reason, delay)
            await asyncio.sleep(delay)
        return None

    async def get_text(self, url: str, **kwargs: Any) -> str | None:
        response = await self._get(url, **kwargs)
        return response.text if response is not None else None

    async def get_json(self, url: str, **kwargs: Any) -> dict | None:
        response = await self._get(url, **kwargs)
        if response is None:
            return None
        try:
            data = response.json()
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
        self.logger.warning("响应不是有效的 JSON 对象，来源为 %s", response.url.host)
        return None

    async def map_details[T, R](
        self, items: Iterable[T], func: Callable[[T], Awaitable[R | None]]
    ) -> AsyncIterator[R]:
        """按列表顺序返回详情，每批最多创建与并发数相同的任务。"""

        async def resolve(item: T) -> R | None:
            try:
                return await func(item)
            except Exception:
                self.logger.exception("单篇详情解析失败，跳过该条")
                return None

        for batch in batched(items, self.limiter.concurrency):
            for result in await asyncio.gather(*(resolve(item) for item in batch)):
                if result is not None:
                    yield result


class HTMLSource(BaseSource):
    """先读论文列表，再补全详情。详情页缺失时保留列表中的已知信息。"""

    def list_url(self, year: int) -> str:
        raise NotImplementedError

    def parse_list(self, html: str, year: int) -> list[PaperRecord]:
        raise NotImplementedError

    def parse_detail(self, html: str, paper: PaperRecord) -> PaperRecord:
        raise NotImplementedError

    async def _detail(self, paper: PaperRecord) -> PaperRecord:
        html = await self.get_text(paper.paper_url)
        if html:
            try:
                return self.parse_detail(html, paper)
            except Exception:
                self.logger.exception("详情解析失败，保留列表信息 %s", paper.paper_id)
        return paper

    async def collect(self, year: int, limit: int | None = None) -> AsyncIterator[PaperRecord]:
        url = self.list_url(year)
        html = await self.get_text(url)
        if not html:
            return
        papers = self.parse_list(html, year)
        if not papers:
            self.logger.warning("未识别到论文列表 %s", url)
        pending = {}
        for paper in papers:
            if paper.paper_id not in self.skip_ids:
                pending.setdefault(paper.paper_id, paper)
        async for paper in self.map_details(islice(pending.values(), limit), self._detail):
            yield paper
