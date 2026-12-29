"""从 DBLP 按年取论文，用开放获取索引和 arXiv 补充全文地址。"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections import defaultdict
from collections.abc import AsyncIterator
from html import unescape
from itertools import batched, islice
from typing import Any
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from pipeline.models import OASourceType, PaperRecord, VenueId

from .base import BaseSource, clean_text, official_url

# 同一 DBLP 系列可能还收录附属研讨会，因此还需核对出版物简称。
STREAMS = {
    "ieee_sp": ("conf/sp", "SP"),
    "acm_ccs": ("conf/ccs", "CCS"),
    "ieee_tifs": ("journals/tifs", "IEEE Trans. Inf. Forensics Secur."),
    "ieee_tdsc": ("journals/tdsc", "IEEE Trans. Dependable Secur. Comput."),
    "eurosp": ("conf/eurosp", "EuroS&P"),
    "acsac": ("conf/acsac", "ACSAC"),
    "raid": ("conf/raid", "RAID"),
    "asiaccs": ("conf/asiaccs", "AsiaCCS"),
}
DBLP_API = "https://api.dblp.org/v1/search/publ/api"
OPENALEX_API = "https://api.openalex.org/works"
S2_API = "https://api.semanticscholar.org/graph/v1/paper"
ARXIV_API = "https://export.arxiv.org/api/query"

# 仅对尚在补录的年份启用主动检索。原生开放会议可单独调用本模块查找预印本。
EARLY_YEARS = (2026, 2027)
ARXIV_NAMES = {
    "ieee_sp": ("S&P", "IEEE SP", "Oakland", "IEEE Symposium on Security and Privacy"),
    "acm_ccs": (
        "CCS",
        "ACM Conference on Computer and Communications Security",
        "ACM SIGSAC Conference on Computer and Communications Security",
    ),
    "ieee_tifs": ("TIFS", "Transactions on Information Forensics and Security"),
    "ieee_tdsc": ("TDSC", "Transactions on Dependable and Secure Computing"),
    "eurosp": ("EuroS&P", "Euro S&P", "EuroSP", "European Symposium on Security and Privacy"),
    "acsac": ("ACSAC", "Annual Computer Security Applications Conference"),
    "usenix_sec": ("USENIX Security", "USENIX Sec", "USENIX"),
    "ndss": ("NDSS", "Network and Distributed System Security"),
}
_EXCLUDE = re.compile(
    r"\b(?:workshops?|posters?|demos?|tutorials?|companion|co[- ]?located|in conjunction|"
    r"submit(?:ted)?|submission|under review|under consideration|rejected|withdrawn|"
    r"not (?:yet )?(?:been )?accepted|conditionally accepted|if accepted|pending acceptance|"
    r"under revision|in submission|retracted|not published)\b",
    re.I,
)
_PUBLICATION = re.compile(
    r"\b(?:accepted|to (?:appear|be published)|published|presented|(?:will )?appears? (?:in|at)|"
    r"proceedings of|early access|paper award)\b",
    re.I,
)
_SELF_REPORT = re.compile(
    r"^(?:(?:this|our|the) (?:paper|work|article|manuscript|study) "
    r"(?:(?:has been|was|is|will be) )?)?(?:accepted|published|presented|to appear|"
    r"to be published|will appear|appears? (?:in|at))\b",
    re.I,
)


def _text(value: Any) -> str:
    return clean_text(unescape(value)) if isinstance(value, str) else ""


def _hits(payload: dict | None) -> dict:
    """接口返回错误对象或空值时保留已完成的页面。"""
    result = payload.get("result") if isinstance(payload, dict) else None
    hits = result.get("hits") if isinstance(result, dict) else None
    return hits if isinstance(hits, dict) and isinstance(hits.get("hit"), list) else {}


def _doi(value: Any) -> str | None:
    value = re.sub(
        r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", _text(value), flags=re.IGNORECASE
    )
    return value if re.fullmatch(r"10\.\d{4,9}/\S+", value) else None


def _normalize(value: str) -> str:
    """比较标题或姓名时忽略大小写、标点和空白。"""
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def _matches(paper: PaperRecord, doi: Any, title: Any, authors: list[str] | None = None) -> bool:
    """直接请求时核对 DOI，检索结果还要求同名论文中至少一名作者相同。"""
    if paper.doi and doi and paper.doi.casefold() != (_doi(doi) or "").casefold():
        return False
    same_title = bool(title and _normalize(_text(title)) == _normalize(paper.title))
    if authors is None:
        return bool(paper.doi and (doi or not title or same_title))
    known = {_normalize(name) for name in paper.authors}
    return same_title and any(_normalize(name) in known for name in authors)


def _arxiv_id(value: Any) -> str | None:
    """去掉预印本链接的版本号，统一指向最新公开版本。"""
    match = re.fullmatch(
        r"(?:https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/|arxiv:)?"
        r"(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?(?:[?#].*)?",
        _text(value),
        re.IGNORECASE,
    )
    return match[1] if match else None


def _pdf_url(value: Any) -> str | None:
    """仅使用索引明确给出的全文链接，排除 DOI 跳转和常见的摘要页。"""
    url = _text(value)
    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username is not None
        ):
            return None
        if parts.hostname in {"doi.org", "dx.doi.org"} or parts.port not in {None, 80, 443}:
            return None
    except ValueError:
        return None
    if re.search(r"[\s\\<>]", url) or parts.path.lower().endswith((".htm", ".html")):
        return None
    if arxiv_id := _arxiv_id(url):
        return f"https://arxiv.org/pdf/{arxiv_id}.pdf"
    if "/abs/" in parts.path or parts.hostname in {"arxiv.org", "www.arxiv.org"}:
        return None
    return url


def _enrich(
    paper: PaperRecord,
    source: OASourceType,
    pdf: Any = None,
    arxiv: Any = None,
    abstract: str = "",
) -> PaperRecord:
    """保留已确认的 PDF 及其来源，独立补齐摘要和预印本编号。"""
    arxiv_id = paper.arxiv_id or _arxiv_id(arxiv) or _arxiv_id(pdf)
    pdf_url, oa_source = paper.pdf_url, paper.oa_source
    if not pdf_url:
        if pdf_url := _pdf_url(pdf):
            oa_source = source
        elif arxiv_id:
            pdf_url, oa_source = f"https://arxiv.org/pdf/{arxiv_id}.pdf", "arxiv"
    return paper.model_copy(
        update={
            "pdf_url": pdf_url,
            "oa_source": oa_source,
            "arxiv_id": arxiv_id,
            "abstract": paper.abstract or abstract,
        }
    )


def parse_openalex(paper: PaperRecord, data: dict) -> PaperRecord:
    """读取按 DOI 查询的作品，按单词位置还原倒排摘要。"""
    if not isinstance(data, dict) or not _matches(paper, data.get("doi"), data.get("title")):
        return paper
    index = data.get("abstract_inverted_index")
    words = []
    if isinstance(index, dict):
        for word, positions in index.items():
            if isinstance(positions, list):
                words.extend((i, word) for i in positions if isinstance(i, int) and i >= 0)
    location = data.get("best_oa_location")
    access = data.get("open_access") or {}
    pdf = arxiv = None
    if (
        isinstance(access, dict)
        and access.get("is_oa", True) is True
        and isinstance(location, dict)
        and location.get("is_oa", True) is True
    ):
        pdf = location.get("pdf_url")
        arxiv = location.get("landing_page_url")
    return _enrich(paper, "openalex", pdf, arxiv, " ".join(word for _, word in sorted(words)))


def parse_semantic_scholar(paper: PaperRecord, data: dict) -> PaperRecord:
    """解析单篇记录或标题查询结果，跳过不匹配的候选。"""
    if not isinstance(data, dict):
        return paper
    candidates = data.get("data", [data])
    if not isinstance(candidates, list):
        return paper
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        ids = candidate.get("externalIds") or {}
        if not isinstance(ids, dict):
            continue
        authors = None
        if "data" in data or not paper.doi:
            byline = candidate.get("authors")
            if not isinstance(byline, list):
                continue
            authors = [_text(a.get("name")) for a in byline if isinstance(a, dict)]
        if not _matches(paper, ids.get("DOI"), candidate.get("title"), authors):
            continue
        location = candidate.get("openAccessPdf")
        pdf = None
        if (
            isinstance(location, dict)
            and candidate.get("isOpenAccess") is not False
            and _text(location.get("status")).upper() != "CLOSED"
        ):
            pdf = location.get("url")
        return _enrich(
            paper, "semantic_scholar", pdf, ids.get("ArXiv"), _text(candidate.get("abstract"))
        )
    return paper


def _feed(xml: str | None) -> ElementTree.Element:
    try:
        return ElementTree.fromstring(xml or "")
    except (ElementTree.ParseError, ValueError, TypeError):
        return ElementTree.Element("feed")


def _is_security(entry: ElementTree.Element) -> bool:
    return any(c.get("term") == "cs.CR" for c in entry.findall("{*}category"))


def _authors(entry: ElementTree.Element) -> list[str]:
    return [name for node in entry.findall("{*}author/{*}name") if (name := _text(node.text))]


def _match_preprint(paper: PaperRecord, entry: ElementTree.Element) -> PaperRecord:
    """出版记录已知时，必须核对完整标题、共同作者和可能存在的 DOI。"""
    arxiv_id = _arxiv_id(entry.findtext("{*}id"))
    if re.search(r"\b(?:withdrawn|retracted)\b", _text(entry.findtext("{*}comment")), re.I):
        return paper
    if arxiv_id and _matches(
        paper, entry.findtext("{*}doi"), entry.findtext("{*}title"), _authors(entry)
    ):
        return _enrich(paper, "arxiv", arxiv=arxiv_id, abstract=_text(entry.findtext("{*}summary")))
    return paper


def parse_arxiv(paper: PaperRecord, xml: str) -> PaperRecord:
    """只接受学科、标题和作者相符的 Atom 条目，避免同名论文误配。"""
    for entry in _feed(xml).findall("{*}entry"):
        if _is_security(entry) and (matched := _match_preprint(paper, entry)) is not paper:
            return matched
    return paper


def _publication_pattern(venue: VenueId, year: int) -> re.Pattern[str]:
    """把届次年份绑定到会名，兼容前置年份、缩写和两位年份。"""
    names = "|".join(map(re.escape, ARXIV_NAMES[venue]))
    name = rf"(?:(?:IEEE|ACM) )?(?:{names})(?: Symposium)?"
    if venue == "usenix_sec":
        name = r"USENIX(?: Sec(?:urity)?(?: Symposium)?|(?! [a-z]))"
    if venue in {"ieee_tifs", "ieee_tdsc"}:
        name += r"(?:\)?,? early access)?"
    edition = rf"(?:20)?{year % 100:02d}"
    separator = r"[\s,()'’‘-]*"
    month = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
    return re.compile(
        rf"(?<!\w)(?:{year} (?:IEEE )?(?:\d+(?:st|nd|rd|th) )?{name}(?!\w)|"
        rf"{name}{separator}(?:{month} )?{edition}(?!\w))",
        re.I,
    )


def _announced(
    entry: ElementTree.Element, venue: VenueId, year: int, pattern: re.Pattern[str]
) -> bool:
    """评论可仅列会名和年份，摘要须明确声明本论文录用或出版。"""
    comment = _text(entry.findtext("{*}comment"))
    reference = _text(entry.findtext("{*}journal_ref"))
    summary = _text(entry.findtext("{*}summary"))
    if _EXCLUDE.search(f"{comment} {reference}"):
        return False
    if re.search(r"\b20\d{2}\b", reference) and str(year) not in reference:
        return False
    for source, field in (("ref", reference), ("comment", comment), ("summary", summary)):
        field = re.sub(r"Security & Privacy", "Security and Privacy", field, flags=re.I)
        field = re.sub(r"S\s*\\?&\s*P\b", "S&P", field, flags=re.I)
        if venue == "ieee_sp" and re.search(r"\bEuro(?:pean| ?S&P|SP)\b", field, re.I):
            continue
        if venue == "acm_ccs" and re.search(r"\bAsia[ -]?(?:CCS|Conference)\b", field, re.I):
            continue
        # 期刊引文中的卷、期和页码常位于刊名与年份之间。
        if venue in {"ieee_tifs", "ieee_tdsc"} and source == "ref" and str(year) in field:
            if any(re.search(rf"\b{re.escape(n)}\b", field, re.I) for n in ARXIV_NAMES[venue]):
                return True
        for clause in re.split(r"[.!?;]\s+", field):
            if _EXCLUDE.search(clause) or (source == "summary" and not _SELF_REPORT.match(clause)):
                continue
            match = pattern.search(clause)
            if not match:
                continue
            prefix = clause[: match.start()]
            if re.search(r"\b(?:20\d{2}|compared (?:with|to)|builds? (?:on|upon))\b", prefix, re.I):
                continue
            if source == "ref" or _PUBLICATION.search(clause):
                return True
            if (
                source == "comment"
                and re.fullmatch(r"(?:\d+ (?:pages?|figures?|tables?)[, ]+)*", prefix, re.I)
                and not clause[match.end() :].strip(" .,()")
            ):
                return True
    return False


class DBLPOASource(BaseSource):
    """统一采集依赖绿色开放获取的会议和期刊。"""

    def __init__(self, venue: VenueId, **kwargs: Any) -> None:
        if venue not in STREAMS and venue not in {"usenix_sec", "ndss"}:
            raise ValueError(f"不支持的 DBLP 来源 {venue}")
        self.venue = venue
        self.stream, self.abbr = STREAMS.get(venue, ("", ""))
        self._arxiv_pages: dict[int, ElementTree.Element] = {}
        self._timed_out: set[str] = set()
        super().__init__(**kwargs)

    def parse_dblp(self, payload: dict, year: int) -> list[PaperRecord]:
        """校验分会场及年份，使用 DBLP 的持久标识构造论文编号。"""
        records = {}
        for hit in _hits(payload).get("hit", []):
            info = hit.get("info") if isinstance(hit, dict) else None
            if not isinstance(info, dict) or str(info.get("year")) != str(year):
                continue
            if info.get("type") not in (None, "Conference and Workshop Papers", "Journal Articles"):
                continue
            stream, _, slug = _text(info.get("key")).rpartition("/")
            venue = _text(info.get("venue"))
            if (
                not self.stream
                or stream != self.stream
                or not slug
                or (venue and venue != self.abbr)
            ):
                continue
            title = _text(info.get("title")).removesuffix(".")
            if not title:
                continue
            byline = info.get("authors") or {}
            authors = byline.get("author", []) if isinstance(byline, dict) else byline
            names = []
            for author in authors if isinstance(authors, list) else [authors]:
                name = _text(author.get("text") if isinstance(author, dict) else author)
                if name:
                    names.append(re.sub(r" \d{4}$", "", name))
            doi = _doi(info.get("doi")) or _doi(info.get("ee"))
            # EuroS&P 的附属研讨会与主会在 DBLP 中使用相同简称。
            if doi and re.match(r"10\.1109/(?:EURO)?SPW\d*\.", doi, re.I):
                continue
            url = f"https://doi.org/{doi}" if doi else f"https://dblp.org/rec/{stream}/{slug}"
            records[slug] = self.record(
                year, slug, title=title, authors=names, paper_url=url, doi=doi, oa_source="unknown"
            )
        return list(records.values())

    def _preprints(self, feed: ElementTree.Element, year: int) -> list[PaperRecord]:
        """只用明确标注会场和年份的安全预印本补缺，不以首次上传年推断录用年。"""
        pattern = _publication_pattern(self.venue, year)
        papers = []
        for entry in feed.findall("{*}entry"):
            aid = _arxiv_id(entry.findtext("{*}id"))
            if not aid or not _is_security(entry):
                continue
            if 2000 + int(aid[:2]) not in EARLY_YEARS or not 1 <= int(aid[2:4]) <= 12:
                continue
            title = _text(entry.findtext("{*}title"))
            authors = _authors(entry)
            if not title or not authors or re.match(r"^(poster|demo)\b", title, re.I):
                continue
            if not _announced(entry, self.venue, year, pattern):
                continue
            papers.append(
                self.record(
                    year,
                    f"arxiv-{aid}",
                    title=title,
                    authors=authors,
                    abstract=_text(entry.findtext("{*}summary")),
                    doi=_doi(entry.findtext("{*}doi")),
                    arxiv_id=aid,
                    oa_source="arxiv",
                    paper_url=f"https://arxiv.org/abs/{aid}",
                    pdf_url=f"https://arxiv.org/pdf/{aid}.pdf",
                )
            )
        return papers

    async def collect_arxiv(
        self, year: int, limit: int | None = None
    ) -> AsyncIterator[PaperRecord]:
        """检索评论、摘要和期刊引文；USENIX Security 与 NDSS 也可单独调用此入口。"""
        if self.venue not in ARXIV_NAMES or year not in EARLY_YEARS:
            return
        terms = " OR ".join(
            f'{field}:"{name}"' for name in ARXIV_NAMES[self.venue] for field in ("co", "abs", "jr")
        )
        dates = f"[{min(EARLY_YEARS)}01010000 TO {max(EARLY_YEARS)}12312359]"
        query = f"cat:cs.CR AND ({terms}) AND submittedDate:{dates}"
        offset = emitted = 0
        seen = set()
        while limit is None or emitted < limit:
            # 一个实例只处理一个来源，两年的定向检索共用相同的投稿时间窗。
            feed = self._arxiv_pages.get(offset)
            if feed is None:
                xml = await self.get_text(
                    ARXIV_API, params={"search_query": query, "start": offset, "max_results": 250}
                )
                feed = _feed(xml)
            entries = feed.findall("{*}entry")
            if not entries or feed.findtext("{*}startIndex", str(offset)) != str(offset):
                return
            self._arxiv_pages[offset] = feed
            for paper in self._preprints(feed, year):
                key = _normalize(paper.title)
                if paper.paper_id in self.skip_ids or paper.paper_id in seen or key in seen:
                    continue
                seen.update((key, paper.paper_id))
                yield paper
                emitted += 1
                if limit is not None and emitted >= limit:
                    return
            offset += len(entries)
            total = feed.findtext("{*}totalResults", "")
            if not total.isdecimal() or offset >= int(total):
                return

    async def _batch_arxiv(self, papers: list[PaperRecord]) -> AsyncIterator[PaperRecord]:
        """合并标题查询。已有 DBLP 出版记录的论文可匹配其他学科及更早的预印本。"""
        for batch in batched(papers, 40):
            phrases = [" ".join(re.findall(r"[A-Za-z0-9]+", p.title)[:7]) for p in batch]
            query = " OR ".join(f'ti:"{s}"' for s in phrases if s)
            if not query:
                continue
            xml = await self.get_text(ARXIV_API, params={"search_query": query, "max_results": 80})
            by_title = defaultdict(list)
            for entry in _feed(xml).findall("{*}entry"):
                by_title[_normalize(_text(entry.findtext("{*}title")))].append(entry)
            for paper in batch:
                for entry in by_title.get(_normalize(paper.title), []):
                    matched = _match_preprint(paper, entry)
                    if matched.arxiv_id:
                        yield matched
                        break

    async def _acsac_program(self, year: int) -> AsyncIterator[PaperRecord]:
        """部分 ACSAC 论文未在预印本中注明录用，按最终日程中的标题与作者核对。"""
        response = await self._get(f"https://www.acsac.org/{year}/program/")
        if response is None:
            return
        page = BeautifulSoup(response.text, "lxml")
        if not page.title or f"ACSAC{year}" not in page.title.get_text():
            return
        candidates = []
        for item in page.select(".oc_program_concurrentSessionPaper"):
            link = item.select_one(".oc_program_concurrentSessionPaperTitle a[href]")
            byline = item.select_one(".oc_program_concurrentSessionPaperAuthors")
            if not link or not byline:
                continue
            url = official_url(str(link["href"]), str(response.url), "openconf.org")
            if not url or not urlsplit(url).path.startswith(f"/acsac{year}/"):
                continue
            title = clean_text(link.get_text(" ")).removesuffix(" [REMOTE]")
            # 一个作者可以有多个以分号分开的单位，只有“姓名, 单位”才开始下一位作者。
            authors = [
                a.partition(",")[0].strip() for a in byline.get_text(" ").split(";") if "," in a
            ]
            candidates.append(
                self.record(
                    year, f"openconf-{len(candidates)}", title=title, authors=authors, paper_url=url
                )
            )
        async for paper in self._batch_arxiv(candidates):
            yield paper.model_copy(
                update={"paper_id": self.paper_id(year, f"arxiv-{paper.arxiv_id}")}
            )

    async def _oa_json(self, url: str, **kwargs: Any) -> dict | None:
        """可选索引有时要求冷却数小时，不阻塞后续来源，也不绕过共享限流。"""
        host = urlsplit(url).netloc
        if host in self._timed_out:
            return None
        try:
            async with asyncio.timeout(30):
                return await self.get_json(url, **kwargs)
        except TimeoutError:
            self._timed_out.add(host)
            self.logger.warning("开放获取索引等待超时，本次采集跳过 %s", host)
            return None

    async def resolve(self, paper: PaperRecord) -> PaperRecord:
        """先按 DOI 检索，缺少编号时才发起相应的标题检索。"""
        doi = quote(paper.doi or "", safe="/")
        if doi:
            data = await self._oa_json(
                f"{OPENALEX_API}/https://doi.org/{doi}",
                params={"select": "doi,title,open_access,best_oa_location,abstract_inverted_index"},
            )
            if data:
                paper = parse_openalex(paper, data)
        if not paper.arxiv_id:
            fields = "title,authors,externalIds,isOpenAccess,openAccessPdf,abstract"
            if doi:
                data = await self._oa_json(f"{S2_API}/DOI:{doi}", params={"fields": fields})
            else:
                data = await self._oa_json(
                    f"{S2_API}/search", params={"query": paper.title, "limit": 5, "fields": fields}
                )
            if data:
                paper = parse_semantic_scholar(paper, data)
        if not paper.arxiv_id and paper.authors:
            # 短语只用于缩小候选集合，最终核对完整标题。
            phrase = " ".join(re.findall(r"\w+", paper.title)[:10])
            xml = await self.get_text(
                ARXIV_API,
                params={"search_query": f'cat:cs.CR AND ti:"{phrase}"', "max_results": 10},
            )
            if xml:
                paper = parse_arxiv(paper, xml)
        return paper

    async def collect(self, year: int, limit: int | None = None) -> AsyncIterator[PaperRecord]:
        """按 DBLP 原始命中数翻页，过滤或跳过的记录不占采集名额。"""

        async def complete(paper: PaperRecord) -> PaperRecord:
            try:
                return await self.resolve(paper)
            except Exception:
                self.logger.exception("全文解析失败，保留 DBLP 信息 %s", paper.paper_id)
                return paper

        recent = year in EARLY_YEARS and self.venue in ARXIV_NAMES
        if limit is not None and limit <= 0:
            return

        offset = emitted = 0
        seen = set()
        has_volume = False
        unresolved = {}
        while self.stream:
            # 断点续传时页面前部可能全是旧记录，避免逐条查询。
            size = 200 if recent or limit is None else min(200, max(20, limit - emitted))
            data = await self.get_json(
                DBLP_API,
                params={
                    "q": f"streamid:{self.stream}: year:{year}:",
                    "format": "json",
                    "h": size,
                    "f": offset,
                    "c": 0,
                    "app": "SecFigAtlas_0.1",
                },
            )
            hits = _hits(data)
            raw = hits.get("hit")
            if not raw:
                break
            if str(hits.get("@first", offset)) != str(offset):
                self.logger.warning("DBLP 返回了非预期的分页起点，停止翻页 %s %d", self.venue, year)
                break
            pending = []
            for paper in self.parse_dblp(data, year):
                has_volume = True
                if paper.paper_id in seen or paper.paper_id in self.skip_ids:
                    continue
                seen.add(paper.paper_id)
                pending.append(paper)
                if not recent and limit is not None and len(pending) >= limit - emitted:
                    break
            if recent:
                # 限量采集时优先交付有公开全文的记录，再用逐篇解析填补剩余名额。
                unresolved.update((p.paper_id, p) for p in pending)
                results = self._batch_arxiv(pending)
            else:
                results = self.map_details(pending, complete)
            async for paper in results:
                unresolved.pop(paper.paper_id, None)
                if (
                    paper.arxiv_id
                    and self.paper_id(year, f"arxiv-{paper.arxiv_id}") in self.skip_ids
                ):
                    continue
                yield paper
                emitted += 1
                if limit is not None and emitted >= limit:
                    return
            offset += len(raw)
            total = str(hits.get("@total", ""))
            if not total.isdecimal() or offset >= int(total) or offset > 10000:
                break
        if recent and not has_volume:
            async for paper in self.collect_arxiv(year, limit):
                seen.add(paper.paper_id)
                yield paper
                emitted += 1
                if limit is not None and emitted >= limit:
                    return
            if self.venue == "acsac" and year == 2026:
                async for paper in self._acsac_program(year):
                    if paper.paper_id in seen or paper.paper_id in self.skip_ids:
                        continue
                    seen.add(paper.paper_id)
                    yield paper
                    emitted += 1
                    if limit is not None and emitted >= limit:
                        return
        if unresolved:
            remaining = None if limit is None else limit - emitted
            async for paper in self.map_details(islice(unresolved.values(), remaining), complete):
                yield paper
