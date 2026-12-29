"""按大会获奖名单采集论文，用正式出版记录及公开全文补齐元数据。

运行示例
uv run python -m pipeline.sources.awards --years 2024,2025,2026,2027 --output data/awards_manifest.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pymupdf
from bs4 import BeautifulSoup

from pipeline.models import VENUE_CATALOG, PaperRecord, VenueId

from .base import BaseSource, RequestLimiter, clean_text, official_url, parse_authors
from .dblp_oa import DBLP_API, DBLPOASource, _arxiv_id, _normalize, _pdf_url
from .ndss import NDSSSource
from .usenix import USENIXSource

LOG = logging.getLogger(__name__)
OUTPUT = Path("data/awards_manifest.jsonl")
PAPER = "Distinguished Paper Award"
BEST = "Best Paper Award"
MENTION = "Honorable Mention"
ARTIFACT = "Distinguished Artifact Award"
# 已人工对过的下限，防止官网改版、附件缺失时静默覆盖完整名单。双奖按两项计算。
MIN_AWARDS = {
    "usenix_sec": {
        2024: {PAPER: 18, ARTIFACT: 5},
        2025: {PAPER: 8, MENTION: 25, ARTIFACT: 6},
        2026: {PAPER: 9, ARTIFACT: 5},
    },
    "ndss": {
        2024: {PAPER: 4, ARTIFACT: 2},
        2025: {PAPER: 12, ARTIFACT: 3},
        2026: {BEST: 10, ARTIFACT: 3},
    },
    "ieee_sp": {2024: {PAPER: 9}, 2025: {PAPER: 13}, 2026: {PAPER: 14, ARTIFACT: 4}},
    "acm_ccs": {
        2024: {PAPER: 27, ARTIFACT: 10},
        2025: {PAPER: 30, ARTIFACT: 5},
        2026: {PAPER: 23, ARTIFACT: 7},
    },
}


def award_urls(venue: VenueId, year: int) -> list[str]:
    """只从当届主会的名单或议程取奖项。CCS 2025 的获奖页由 JSON 渲染。"""
    if venue == "usenix_sec":
        return [USENIXSource.list_url(year)]
    if venue == "ndss":
        return [f"https://www.ndss-symposium.org/ndss{year}/"]
    if venue == "ieee_sp":
        pages = ["awards"] if year < 2026 else ["awards_papers", "awards_artifacts"]
        return [f"https://sp{year}.ieee-security.org/{page}.html" for page in pages]
    if venue == "acm_ccs":
        page = "assets/awards.json" if year == 2025 else "program/awards.html"
        return [f"https://www.sigsac.org/ccs/CCS{year}/{page}"]
    raise ValueError(f"不支持的会议 {venue}")


def normalize_award(label: str) -> str | None:
    """只认完整的主会奖名，排除候选、评审、海报、研讨会和历年经典论文。"""
    label = clean_text(label).lower().strip(" :.!🏆")
    label = re.sub(r"^(?:20\d\d |winner of (?:the )?|paper awards?: )", "", label)
    label = re.sub(r" winners?(?: and winner of the .* prize)?$", "", label)
    label = re.sub(r" awards?$", "", label)
    return {
        "distinguished paper": PAPER,
        "distinguished papers": PAPER,
        "best paper": BEST,
        "best papers": BEST,
        "honorable mention": MENTION,
        "honorable mentions": MENTION,
        "distinguished artifact": ARTIFACT,
        "distinguished artifacts": ARTIFACT,
        "artifact evaluation": ARTIFACT,
    }.get(label)


def title_key(title: str) -> str:
    """仅合并已核实的议程、出版版本和制品评审表中的异名。"""
    title = re.sub(r"<[^>]+>|\$[^$]*\\ddagger[^$]*\$", "", title)
    key = _normalize(title)
    for old, new in _ALIASES.items():
        key = key.replace(old, new)
    return key


_ALIASES = {
    "suilutrisablockchain": "lutrisablockchain",
    "contextintegrityviolationsinltecore": "contextintegrityviolationsincellularcore",
    "whyjohnnyshouldnotdelegateemailencryptiontogateways": "delegatingemailencryptiontogatewayswhyjohnnyshouldnot",
    "prefixconsensusforcensorshipresistant": "prefixconsensusforcensorshipresilient",
    "azkabanazeroknowledge": "azkabanzeroknowledge",
    "androidsonetimepermissionmodel": "androidsonetimepermissionmodal",
    "aprefilteringframeworktoagainst": "aprefilteringframeworkagainst",
    "byzantinefailuresandsleepyreplicas": "byzantinefaultsandsleepyreplicas",
    "onlinescamwebsites": "onlinescams",
    "trevexablackboxdetectionframeworkforgeneric": "trevexablackboxdetectionframeworkfordataflow",
    "μfuzzmicrocodeguidedpostsiliconx86cpufuzzer": "fuzziliconapostsiliconmicrocodeguidedx86cpufuzzer",
}


def _record(
    venue: VenueId, year: int, title: str, authors: list[str], award: str, url: str, slug: str = ""
) -> PaperRecord:
    if not slug:
        # 尚无出版索引的论文按标题生成稳定编号，避免依赖列表顺序。
        slug = "award-" + hashlib.sha256(title_key(title).encode()).hexdigest()[:16]
    return PaperRecord(
        paper_id=f"{venue}-{year}-{slug}",
        venue=venue,
        venue_name=VENUE_CATALOG[venue]["name"],
        year=year,
        title=clean_text(title),
        authors=authors,
        paper_url=url,
        awards=[award],
        oa_source="official" if venue in ("ndss", "usenix_sec") else "unknown",
    )


def merge_awards(rows: Iterable[PaperRecord]) -> list[PaperRecord]:
    """同届同题合并，保留所有奖名和第一次出现的顺序。"""
    seen = {}
    for row in rows:
        key = (row.venue, row.year, title_key(row.title))
        if key not in seen:
            seen[key] = row.model_copy(deep=True)
        else:
            old = seen[key]
            old.awards = list(dict.fromkeys(old.awards + row.awards))
            old.authors = old.authors or row.authors
    return list(seen.values())


def parse_mentions(pdf: bytes) -> list[str]:
    """USENIX 的荣誉提名附件用小号粗体排题名，作者为正体和斜体。"""
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        if "honorable mentions" not in clean_text(doc[0].get_text()).lower():
            return []
        titles = []
        current = []
        for page in doc:
            for block in page.get_text("dict", flags=0)["blocks"]:
                for line in block["lines"]:
                    spans = line["spans"]
                    if "Bold" in spans[0]["font"] and spans[0]["size"] < 13:
                        current.append("".join(s["text"] for s in spans))
                    elif current:
                        titles.append(clean_text(" ".join(current)))
                        current = []
        if current:
            titles.append(clean_text(" ".join(current)))
        return titles


def parse_usenix(
    html: str | BeautifulSoup, year: int, mentions: Iterable[str] = ()
) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml") if isinstance(html, str) else html
    prefix = urlsplit(USENIXSource.list_url(year)).path.replace(
        "technical-sessions", "presentation/"
    )
    pending = {title_key(t): t for t in mentions}
    rows = []
    for node in soup.select(".node-paper"):
        link = node.select_one('a[href*="/presentation/"]')
        if not link:
            continue
        url = official_url(link["href"], USENIXSource.list_url(year), "usenix.org")
        if not url or not urlsplit(url).path.startswith(prefix):
            continue
        title = clean_text(link.get_text(" "))
        slug = urlsplit(url).path.removeprefix(prefix).strip("/")
        if not title or not slug or "/" in slug:
            continue
        labels = [
            p.get_text(" ") for p in node.select(".field-name-field-paper-people-text p, .award")
        ]
        if pending.pop(title_key(title), None):
            labels.append(MENTION)
        for label in labels:
            if award := normalize_award(label):
                rows.append(_record("usenix_sec", year, title, [], award, url, slug))
    if pending:
        raise ValueError(f"未能将荣誉提名与当届议程对齐 {list(pending.values())}")
    return merge_awards(rows)


def parse_ndss(html: str, year: int) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for heading in soup.select("h3"):
        label = clean_text(heading.get_text(" "))
        if not label.startswith(f"{year} ") or not (award := normalize_award(label)):
            continue
        for p in heading.find_next_siblings():
            if p.name in ("h1", "h2", "h3"):
                break
            if p.name != "p":
                continue
            # 2026 年个别段落残留旧届空链接。
            for link in p.select('a[href*="/ndss-paper/"]'):
                url = official_url(link["href"], award_urls("ndss", year)[0], "ndss-symposium.org")
                title = clean_text(link.get_text(" "))
                if (
                    not url
                    or not title
                    or not re.fullmatch(r"/ndss-paper/[^/]+/?", urlsplit(url).path)
                ):
                    continue
                link.decompose()
                slug = urlsplit(url).path.strip("/").split("/")[-1]
                rows.append(
                    _record(
                        "ndss",
                        year,
                        title,
                        parse_authors(p),
                        award,
                        f"https://www.ndss-symposium.org/ndss-paper/{slug}/",
                        slug,
                    )
                )
                break
    return merge_awards(rows)


def parse_ieee(html: str, year: int, url: str = "") -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for h in soup.select("h1"):
        award = normalize_award(h.get_text(" "))
        group = h.find_next_sibling()
        if not award or not group or group.name != "div":
            continue
        for item in group.select(".list-group-item"):
            if not (b := item.find("b")):
                continue
            title = clean_text(b.get_text(" "))
            if title.casefold() in ("", "title", "tba", "tbd"):
                continue
            for sup in item.select("sup"):
                sup.decompose()
            lines = [clean_text(x) for x in re.split(r"<br\s*/?>", item.decode_contents())]
            byline = BeautifulSoup(lines[1], "lxml") if len(lines) > 1 else None
            rows.append(
                _record(
                    "ieee_sp",
                    year,
                    title,
                    parse_authors(byline),
                    award,
                    url or award_urls("ieee_sp", year)[0],
                )
            )
    return merge_awards(rows)


def parse_ccs(html: str, year: int) -> list[PaperRecord]:
    url = award_urls("acm_ccs", year)[0]
    rows = []
    if html.lstrip().startswith("{"):
        for group in json.loads(html)["paper"]:
            if award := normalize_award(group["title"]):
                for item in group["recipients"]:
                    authors = [
                        a.strip()
                        for a in re.split(r"[,;]|\band\b", item.get("authors", ""))
                        if a.strip()
                    ]
                    rows.append(
                        _record(
                            "acm_ccs",
                            year,
                            item["title"],
                            authors,
                            award,
                            f"https://www.sigsac.org/ccs/CCS{year}/awards/",
                        )
                    )
    else:
        soup = BeautifulSoup(html, "lxml")
        for h in soup.select("h2, h3"):
            if not (award := normalize_award(h.get_text(" "))):
                continue
            items = h.find_next(["ul", "h1", "h2", "h3"])
            if not items or items.name != "ul":
                continue
            for li in items.find_all("li", recursive=False):
                title = li.select_one(".award-title")
                name = title.get_text(" ") if title else str(li.contents[0])
                name = re.sub(r"\s*\(Paper \d+\)$", "", clean_text(name))
                authors = parse_authors(li.select_one(".award-authors, ul li"))
                if name:
                    rows.append(_record("acm_ccs", year, name, authors, award, url))
    return merge_awards(rows)


def parse_artifacts(html: str) -> dict[str, tuple[str | None, list[str]]]:
    """从大会制品评审表取审核过的链接，跳过自动抽取且未确认的最后一列。"""
    soup = BeautifulSoup(html, "lxml")
    results = {}
    for row in soup.select("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 5:
            continue
        title = title_key(re.split(r"🏆| -- Artifact", cells[0].get_text(" "))[0])
        text = " ".join(img["alt"] for img in row.select("img[alt]")).lower()
        badges = [b for b in ("Available", "Functional", "Reproduced") if b.lower() in text]
        link = next(
            (
                a["href"]
                for a in cells[4].select("a[href]")
                if a.get_text(strip=True).lower() in ("artifact", "1")
                and a["href"].startswith(("https://", "http://"))
            ),
            None,
        )
        results[title] = (link, badges)
    for item in soup.select(".list-group-item"):
        b, a = (
            item.find("b"),
            item.select_one('a[href^="https://doi.org/"], a[href^="https://zenodo.org/records/"]'),
        )
        if b and a:
            results[title_key(b.get_text(" "))] = (a["href"], [])
    return results


def check_pdf(paper: PaperRecord, content: bytes) -> bool:
    """验证正文可读且前两页包含论文题名，拒绝拦截页、幻灯片及误配版本。"""
    if b"%PDF-" not in content[:1024]:
        return False
    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            if len(doc) < 4:
                return False
            text = "\n".join(doc[i].get_text() for i in (0, 1))
    except (ValueError, RuntimeError, pymupdf.FileDataError):
        return False
    if title_key(paper.title) not in title_key(text):
        return False
    if paper.venue == "ndss" and (
        doi := re.search(r"10\.14722/ndss\.\d{4}\.\d+", text, re.IGNORECASE)
    ):
        paper.doi = doi[0]
    return True


def read_records(path: Path) -> list[PaperRecord]:
    if not path.exists():
        return []
    return [
        PaperRecord.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _key(p: PaperRecord) -> tuple[str, int, str]:
    return p.venue, p.year, title_key(p.title)


class AwardsCollector(BaseSource):
    """官网是获奖事实的唯一来源，出版索引和本地记录只负责完善元数据。"""

    def __init__(self, existing: Iterable[PaperRecord] = (), **kwargs):
        super().__init__(**kwargs)
        self.existing = {_key(p): p for p in existing}
        self.verified: dict[tuple[str, int, str], PaperRecord] = {}
        self.blocked = set()
        self.workers = asyncio.Semaphore(self.limiter.concurrency)
        shared = {"client": self.client, "limiter": self.limiter, "retries": self.retries}
        self.native = {"usenix_sec": USENIXSource(**shared), "ndss": NDSSSource(**shared)}
        self.index = {v: DBLPOASource(v, **shared) for v in ("ieee_sp", "acm_ccs")}

    async def winners(self, venue: VenueId, year: int) -> list[PaperRecord]:
        rows = []
        for url in award_urls(venue, year):
            response = await self._get(url, timeout=60)
            if response is None:
                continue
            if response.url.host != urlsplit(url).hostname or response.url.path.rstrip(
                "/"
            ) != urlsplit(url).path.rstrip("/"):
                LOG.warning("跳过跨届或非名单页重定向 %s → %s", url, response.url)
                continue
            html = response.text
            if venue == "usenix_sec":
                soup = BeautifulSoup(html, "lxml")
                mentions = []
                for a in soup.select('a[href*=".pdf"]'):
                    if normalize_award(a.get_text(" ")) != MENTION:
                        continue
                    pdf = official_url(a["href"], url, "usenix.org")
                    if pdf and (annex := await self._get(pdf)):
                        mentions.extend(parse_mentions(annex.content))
                rows.extend(parse_usenix(soup, year, mentions))
            elif venue == "ndss":
                rows.extend(parse_ndss(html, year))
            elif venue == "ieee_sp":
                rows.extend(parse_ieee(html, year, url))
            else:
                rows.extend(parse_ccs(html, year))
        rows = merge_awards(rows)
        counts = Counter(a for p in rows for a in p.awards)
        expected = Counter(MIN_AWARDS[venue].get(year, {}))
        if expected - counts:
            raise ValueError(f"{venue} {year} 名单或附件不完整，缺少 {dict(expected - counts)}")
        LOG.info("%s %d 共 %d 篇，%s", venue, year, len(rows), dict(counts))
        return rows

    async def _artifacts(self, venue: VenueId, year: int) -> dict:
        if venue in self.native:
            prefix = "ndss" if venue == "ndss" else "usenixsec"
            url = f"https://secartifacts.github.io/{prefix}{year}/results"
        elif venue == "ieee_sp" and year >= 2026:
            url = f"https://sp{year}.ieee-security.org/accepted-artifacts.html"
        else:
            return {}
        return parse_artifacts(await self.get_text(url, timeout=60) or "")

    async def _metadata(self, venue: VenueId, year: int, rows: list[PaperRecord]) -> None:
        source = self.index[venue]
        params = {
            "q": f"streamid:{source.stream}: year:{year}:",
            "format": "json",
            "h": 1000,
            "f": 0,
            "c": 0,
            "app": "SecFigAtlas_0.1",
        }
        data = await self.get_json(DBLP_API, params=params, timeout=60)
        records = {title_key(p.title): p for p in source.parse_dblp(data or {}, year)}
        for p in rows:
            if pub := records.get(title_key(p.title)):
                p.paper_id, p.authors = pub.paper_id, pub.authors or p.authors
                p.doi, p.paper_url = pub.doi, pub.paper_url
        if venue == "acm_ccs" and year == 2026 and any(not p.doi for p in rows):
            # 当届尚未进入 DBLP，限定 Crossref 论文集 DOI 和完整标题。
            data = await self.get_json(
                "https://api.crossref.org/works",
                params={
                    "filter": "container-title:Proceedings of the 2026 ACM SIGSAC Conference on Computer and Communications Security",
                    "rows": 1000,
                    "select": "title,DOI",
                },
                timeout=60,
            )
            dois = {
                title_key(i["title"][0]): i["DOI"]
                for i in (data or {}).get("message", {}).get("items", [])
                if i.get("title") and i["DOI"].startswith("10.1145/3830454.")
            }
            for p in rows:
                if not p.doi and (doi := dois.get(title_key(p.title))):
                    p.doi, p.paper_url = doi, f"https://doi.org/{doi}"
                    p.paper_id = f"{venue}-{year}-doi-{doi.split('/')[-1]}"

    async def _verify(self, p: PaperRecord, url: str) -> bool:
        try:
            async with asyncio.timeout(100):
                result = await self._get(url, timeout=55)
            if result is not None and check_pdf(p, result.content):
                return True
        except TimeoutError:
            pass
        LOG.warning("未通过全文核验 %s %s", p.paper_id, url)
        return False

    async def _native_paper(self, p: PaperRecord) -> PaperRecord:
        updated = await self.native[p.venue]._detail(p)
        if title_key(p.title) != title_key(updated.title):
            raise ValueError(f"详情页与获奖题名不符 {p.paper_url} {p.title} / {updated.title}")
        updated.awards = p.awards
        old = self.existing.get(_key(p))
        if old:
            updated.paper_id, updated.title = old.paper_id, old.title
            updated.pdf_url = updated.pdf_url or old.pdf_url
            updated.authors = updated.authors or old.authors
            updated.abstract = updated.abstract or old.abstract
        if not updated.pdf_url or not await self._verify(updated, updated.pdf_url):
            updated.pdf_url, updated.oa_source = None, "unknown"
        return updated

    async def collect_year(self, venue: VenueId, year: int) -> list[PaperRecord]:
        rows = await self.winners(venue, year)
        if not rows:
            return []
        artifacts = await self._artifacts(venue, year)
        if venue not in self.native:
            await self._metadata(venue, year, rows)

        async def complete(p: PaperRecord) -> PaperRecord:
            if cached := self.verified.get(_key(p)):
                return cached.model_copy(update={"awards": p.awards})
            async with self.workers:
                if venue in self.native:
                    return await self._native_paper(p)
                return await self._green_paper(p)

        rows = await asyncio.gather(*(complete(p) for p in rows))
        for p in rows:
            if item := artifacts.get(title_key(p.title)):
                link, badges = item
                p.artifact_url = link or p.artifact_url
                p.artifact_badges = list(dict.fromkeys(badges + p.artifact_badges))
            if archive := ARTIFACT_LINKS.get(p.doi or p.paper_id):
                p.artifact_url = archive
            if not p.pdf_url:
                LOG.warning("缺少已核验全文 %s %s", p.paper_id, p.title)
        return list(rows)

    async def _registered_acm_pdf(self, p: PaperRecord) -> bool:
        """出版方已登记的开放全文地址遇到 403 时保留，但不计为下载成功。"""
        if p.doi not in REGISTERED_ACM:
            return False
        url = f"https://dl.acm.org/doi/pdf/{p.doi}"
        try:
            async with self.limiter.semaphore:
                await self.limiter.wait("dl.acm.org")
                response = await self.client.get(
                    url, follow_redirects=True, timeout=40, headers={"User-Agent": self.user_agent}
                )
        except httpx.RequestError:
            return False
        if response.status_code == 403:
            self.blocked.add(p.paper_id)
            LOG.warning("仅有出版方登记链接，下载返回 403 %s %s", p.paper_id, url)
        elif not response.is_success or not check_pdf(p, response.content):
            return False
        p.pdf_url, p.oa_source = url, "official"
        return True

    async def _green_paper(self, p: PaperRecord) -> PaperRecord:
        # 作者主页没有独立枚举值，不将其误标为出版社或检索平台。
        key = p.doi if p.venue == "acm_ccs" else p.paper_id
        old = self.existing.get(_key(p))
        if old:
            p.paper_id, p.title = old.paper_id, old.title
            p.abstract, p.artifact_url = old.abstract, old.artifact_url
            p.artifact_badges = old.artifact_badges
            p.authors = p.authors or old.authors
            p.doi = p.doi or old.doi
            if p.doi:
                p.paper_url = f"https://doi.org/{p.doi}"
        tried = set()

        async def accept(url, source="unknown"):
            if not url or url in tried or not _pdf_url(url):
                return False
            tried.add(url)
            if not await self._verify(p, url):
                return False
            p.pdf_url, p.oa_source = url, source
            if aid := _arxiv_id(url):
                p.arxiv_id, p.oa_source = aid, "arxiv"
            elif urlsplit(url).hostname in ("eprint.iacr.org", "opencryptology.org"):
                p.oa_source = "eprint"
            return True

        if old and old.doi not in REGISTERED_ACM and await accept(old.pdf_url, old.oa_source):
            return p
        if await accept(PUBLIC_COPIES.get(key or p.doi)):
            return p
        if p.venue == "acm_ccs" and await self._registered_acm_pdf(p):
            return p
        # 复用按 DOI 或标题、作者核对的 OpenAlex、Semantic Scholar 和 arXiv 查询。
        source = self.index[p.venue]
        try:
            async with asyncio.timeout(80):
                result = await source.resolve(p.model_copy())
            p.abstract = p.abstract or result.abstract
            if await accept(result.pdf_url, result.oa_source):
                return p
            if result.arxiv_id and await accept(f"https://arxiv.org/pdf/{result.arxiv_id}"):
                return p
        except TimeoutError:
            LOG.warning("索引超时 %s", p.paper_id)
        if p.venue == "acm_ccs" and p.doi and p.doi.startswith("10.1145/"):
            await accept(f"https://dl.acm.org/doi/pdf/{p.doi}", "official")
        return p


# 由 Crossref 单篇记录 link 字段逐一核实的 ACM 开放全文，供无可下载作者版时使用。
# 仅接受这里登记的 DOI 在 403 时保留直链，其他猜测地址一律须通过正文核验。
REGISTERED_ACM = {
    "10.1145/3658644.3670341",
    "10.1145/3658644.3670269",
    "10.1145/3658644.3690340",
    "10.1145/3658644.3670375",
    "10.1145/3719027.3765123",
    "10.1145/3719027.3765154",
    "10.1145/3830454.3832699",
    "10.1145/3830454.3832689",
    "10.1145/3830454.3846811",
    "10.1145/3830454.3832620",
    "10.1145/3830454.3832630",
}

# 经论文原文或制品存档的标题、作者核实，不能据此推断评审徽章。
ARTIFACT_LINKS = {
    "usenix_sec-2025-shih": "https://zenodo.org/records/14728077",
    "usenix_sec-2026-zhang-zheng": "https://doi.org/10.5281/zenodo.20317245",
    "10.14722/ndss.2024.24060": "https://like-comment-get-scammed.github.io/",
    "10.14722/ndss.2024.23238": "https://github.com/meng-wenlong/LMSanitator",
    "10.14722/ndss.2025.241357": "https://github.com/Pr0pertyGPT/PropertyGPT",
    "10.14722/ndss.2025.241367": "https://github.com/brave-experiments/DiStefano",
    "10.14722/ndss.2026.240380": "https://github.com/mahaloz/dec-synergy-study",
    "10.14722/ndss.2026.241869": "https://github.com/dpliu/iobhunter-dataset",
    "10.1145/3658644.3690290": "https://zenodo.org/records/13694270",
    "10.1145/3658644.3670346": "https://zenodo.org/records/12088392",
    "10.1145/3658644.3670375": "https://zenodo.org/records/11122511",
    "10.1145/3658644.3670274": "https://zenodo.org/records/10992987",
    "10.1145/3658644.3670283": "https://github.com/FormalKEM/Symbolic_KEM_Models",
    "10.1145/3658644.3670284": "https://zenodo.org/records/11004783",
    "10.1145/3658644.3690203": "https://zenodo.org/records/12785767",
    "10.1145/3658644.3670329": "https://zenodo.org/records/12775210",
    "10.1145/3658644.3690209": "https://zenodo.org/records/13302736",
    "10.1145/3658644.3690206": "https://zenodo.org/records/12786172",
    "10.1145/3719027.3765079": "https://zenodo.org/records/17008443",
    "10.1145/3719027.3765104": "https://zenodo.org/records/16891070",
    "10.1145/3719027.3765037": "https://zenodo.org/records/16974645",
    "10.1145/3719027.3765061": "https://zenodo.org/records/17036109",
    "10.1145/3719027.3765120": "https://zenodo.org/records/17015692",
    "10.1145/3830454.3846620": "https://zenodo.org/records/23535198",
    "10.1145/3830454.3832569": "https://zenodo.org/records/20769810",
    "10.1145/3830454.3832626": "https://zenodo.org/records/21821112",
    "10.1145/3830454.3832581": "https://zenodo.org/records/21839984",
    "10.1145/3830454.3832620": "https://zenodo.org/records/21818747",
    "10.1145/3830454.3832630": "https://zenodo.org/records/21824205",
    "10.1145/3830454.3832751": "https://zenodo.org/records/21810758",
}

# 出版记录对应的作者、机构与公开预印本。这里只存候选直链，不作为获奖证据。
# 每次完整采集都要按当届获奖名单取交集，重新下载并核对题名。
PUBLIC_COPIES = {
    "10.1145/3830454.3832741": "https://www.youwei.site/papers/CCS2026.pdf",
    "10.1145/3830454.3846768": "https://shibo.ca/files/openbsd-ccs-2026.pdf",
    "ieee_sp-2024-AmiMPN24": "https://www.adwaitnadkarni.com/downloads/ami-oakland24.pdf",
    "ieee_sp-2024-DudduSA24": "https://arxiv.org/pdf/2312.04542",
    "ieee_sp-2024-KhodayariBP24": "https://scnps.co/papers/sp24_request_hijacking.pdf",
    "ieee_sp-2024-ParkLJKK24": "https://hwiwonl.ee/assets/pdf/sp24-benzene-official.pdf",
    "ieee_sp-2024-RoyTNN24": "https://par.nsf.gov/servlets/purl/10514634",
    "ieee_sp-2024-SchloegelBSBSCEBMH24": "https://arxiv.org/pdf/2405.10220",
    "ieee_sp-2024-SchluterSBS24": "https://ahoi-attacks.github.io/wesee/wesee_oakland24.pdf",
    "ieee_sp-2024-WunderKEGB24": "https://arxiv.org/pdf/2308.15259",
    "ieee_sp-2024-ZhangTLSEFLH24": "https://yanlong.site/files/oakland24.pdf",
    "ieee_sp-2025-0007GY25": "https://yuval.yarom.org/pdfs/KimGY25.pdf",
    "ieee_sp-2025-CalzavaraCLP25": "https://arxiv.org/pdf/2402.14988",
    "ieee_sp-2025-ChenWYCLJ25": "https://nesa.zju.edu.cn/download/sp2025c2-final59.pdf",
    "ieee_sp-2025-GanevC25": "https://arxiv.org/pdf/2312.05114",
    "ieee_sp-2025-JiangBW25": "https://opencryptology.org/2025/1849/versions/20260428T172000Z.pdf",
    "ieee_sp-2025-KangLLYFLC25": "https://songli.io/papers/FollowMyFlow.pdf",
    "ieee_sp-2025-Liu0CS0L0HL25": "https://lfysec.github.io/paper/mscan-oakland25.pdf",
    "ieee_sp-2025-LiuJ0SG25": "https://arxiv.org/pdf/2504.11358",
    "ieee_sp-2025-NiereLMS25": "https://censorbib-papers.t3.tigrisfiles.io/Niere2025a.pdf",
    "ieee_sp-2025-PrasadNR25": "https://bradreaves.net/publication/pnr25/pnr25.pdf",
    "ieee_sp-2025-WiknerR25": "https://comsec-files.ethz.ch/papers/ibpb_sp25.pdf",
    "ieee_sp-2025-YaoS25": "https://arxiv.org/pdf/2505.03555",
    "ieee_sp-2025-YuanLDCWZ025": "https://yuanyuan-yuan.github.io/files/sp25-Cipher-Steal.pdf",
    "ieee_sp-2026-AgarwalBDGMPRY26": "https://opencryptology.org/2025/2115/versions/20260428T172000Z.pdf",
    "ieee_sp-2026-ArunS26": "https://opencryptology.org/2024/1605/versions/20260920T104017Z.pdf",
    "ieee_sp-2026-ChenPHYR26": "https://arxiv.org/pdf/2509.11173.pdf",
    "ieee_sp-2026-ChourasiaBJX26": "https://arxiv.org/pdf/2605.21378",
    "ieee_sp-2026-ChunGP26": "https://www.cs.cmu.edu/~rpaccagn/papers/goldilocks-sp2026.pdf",
    "ieee_sp-2026-DigregorioGZLC26": "https://arxiv.org/pdf/2509.06703.pdf",
    "ieee_sp-2026-GiersfeldSS26": "https://www.shwetashinde.org/publications/breakfast_oakland26.pdf",
    "ieee_sp-2026-LiYYTX26": "https://xlstacklab.github.io/publication/26sp_2fia.pdf",
    "ieee_sp-2026-LinYDQZLS26": "https://arxiv.org/pdf/2605.03812",
    "ieee_sp-2026-MeyerJMQMR26": "https://comsec-files.ethz.ch/papers/phoenix_sp26.pdf",
    "ieee_sp-2026-OleksenkoSFHKV26": "https://www.microsoft.com/en-us/research/wp-content/uploads/2025/07/Enter-Exit-SP26.pdf",
    "ieee_sp-2026-RaoSSSVL26": "https://sumanthvrao.github.io/papers/rao-oakland-2026.pdf",
    "ieee_sp-2026-RauschCL26": "https://arxiv.org/pdf/2604.08019",
    "ieee_sp-2026-SinghTJCNPL26": "https://arxiv.org/pdf/2508.18947",
    "ieee_sp-2026-TayNRBBDSDBSW26": "https://sefcom.asu.edu/publications/responsible-disclosure-tay-ieee2026.pdf",
    "ieee_sp-2026-WeberTTZS26": "https://fabianthomas.de/pdfs/weber2026trevex.pdf",
    "ieee_sp-2026-ZhuCSZSCG26": "https://yananguo.com/files/sp26_1.pdf",
    "10.1145/3658644.3670274": "https://arxiv.org/pdf/2406.07948.pdf",
    "10.1145/3658644.3670278": "https://zhangmx1997.github.io/papers/ccs24_fuzzcache.pdf",
    "10.1145/3658644.3670283": "https://www.alexanderdax.org/assets/Kem/KEM.pdf",
    "10.1145/3658644.3670284": "https://arxiv.org/pdf/2408.12494.pdf",
    "10.1145/3658644.3670286": "https://arxiv.org/pdf/2310.18042.pdf",
    "10.1145/3658644.3670306": "https://arxiv.org/pdf/2402.03214.pdf",
    "10.1145/3658644.3670319": "https://arxiv.org/pdf/2402.00641.pdf",
    "10.1145/3658644.3670323": "https://arxiv.org/pdf/2406.00523.pdf",
    "10.1145/3658644.3670325": "https://www.cise.ufl.edu/~tucker/docs/2024-better-be-computer.pdf",
    "10.1145/3658644.3670329": "https://arxiv.org/pdf/2405.18385.pdf",
    "10.1145/3658644.3670340": "https://www.cs.purdue.edu/homes/lintan/publications/resym-ccs24.pdf",
    "10.1145/3658644.3670346": "https://opencryptology.org/2024/194/versions/20260428T172000Z.pdf",
    "10.1145/3658644.3670351": "https://arxiv.org/pdf/2401.16251.pdf",
    "10.1145/3658644.3670359": "https://opencryptology.org/2023/1234.pdf",
    "10.1145/3658644.3670387": "https://opencryptology.org/2024/1831.pdf",
    "10.1145/3658644.3670389": "https://arxiv.org/pdf/2406.03133.pdf",
    "10.1145/3658644.3690183": "https://boriskoepf.de/papers/marghera24.pdf",
    "10.1145/3658644.3690187": "https://arxiv.org/pdf/2407.08935.pdf",
    "10.1145/3658644.3690203": "https://people.csail.mit.edu/stellal/papers/isolation-CCS24.pdf",
    "10.1145/3658644.3690206": "https://arxiv.org/pdf/2409.05623.pdf",
    "10.1145/3658644.3690209": "https://arxiv.org/pdf/2409.01824.pdf",
    "10.1145/3658644.3690246": "https://dspace.mit.edu/server/api/core/bitstreams/da2fdb3c-73e0-4208-b3f0-d0862936cf35/content",
    "10.1145/3658644.3690248": "https://opencryptology.org/2024/418.pdf",
    "10.1145/3658644.3690256": "https://yinqian.org/papers/ccs24b.pdf",
    "10.1145/3658644.3690267": "https://tiisys.com/wp-content/uploads/2024/12/ERACAN.pdf",
    "10.1145/3658644.3690272": "https://arxiv.org/pdf/2409.01992.pdf",
    "10.1145/3658644.3690290": "https://arxiv.org/pdf/2409.02839.pdf",
    "10.1145/3658644.3690313": "https://opencryptology.org/2024/775/versions/20260428T172000Z.pdf",
    "10.1145/3658644.3690319": "https://arxiv.org/pdf/2409.03743.pdf",
    "10.1145/3658644.3690327": "https://arxiv.org/pdf/2408.07728.pdf",
    "10.1145/3658644.3690333": "https://faculty.cc.gatech.edu/~frankli/papers/PasswordMasking_CCS24.pdf",
    "10.1145/3658644.3690348": "https://arxiv.org/pdf/2409.01378.pdf",
    "10.1145/3719027.3744787": "https://arxiv.org/pdf/2308.10422.pdf",
    "10.1145/3719027.3744811": "https://www.cs.ucr.edu/~zhiyunq/pub/ccs25_syzspec.pdf",
    "10.1145/3719027.3744814": "https://homepage.iis.sinica.edu.tw/~bywang/papers/ccs25.pdf",
    "10.1145/3719027.3744824": "https://opencryptology.org/2025/1209.pdf",
    "10.1145/3719027.3744825": "https://yuanxzhang.github.io/paper/bacscan-ccs25.pdf",
    "10.1145/3719027.3744852": "https://opencryptology.org/2025/037.pdf",
    "10.1145/3719027.3744867": "https://arxiv.org/pdf/2501.06533.pdf",
    "10.1145/3719027.3744884": "https://web.eecs.umich.edu/~cpeikert/pubs/threshold-fhe.pdf",
    "10.1145/3719027.3765024": "https://arxiv.org/pdf/2509.03821.pdf",
    "10.1145/3719027.3765027": "https://arxiv.org/pdf/2509.07757.pdf",
    "10.1145/3719027.3765033": "https://eprints.cs.univie.ac.at/8479/1/Secrets_Distributed_in_Android_and_iOS_Apps-1_David%20Schmidt.pdf",
    "10.1145/3719027.3765037": "https://arxiv.org/pdf/2508.15987.pdf",
    "10.1145/3719027.3765042": "https://arxiv.org/pdf/2509.08720.pdf",
    "10.1145/3719027.3765044": "https://arxiv.org/pdf/2511.07123.pdf",
    "10.1145/3719027.3765060": "https://www.winlab.rutgers.edu/~yychen/papers/Harnessing%20Vital%20Sign%20Vibration%20Harmonics%20for%20Effortless%20and%20Inbuilt%20XR%20User%20Authentication.pdf",
    "10.1145/3719027.3765061": "https://misc0110.net/files/exfilstate_ccs25.pdf",
    "10.1145/3719027.3765063": "https://www.xiaojingliao.com/uploads/9/7/0/2/97024238/ccs2025_llmbot_compliance.pdf",
    "10.1145/3719027.3765072": "https://arxiv.org/pdf/2507.05415.pdf",
    "10.1145/3719027.3765076": "https://arxiv.org/pdf/2504.15942.pdf",
    "10.1145/3719027.3765079": "https://arxiv.org/pdf/2509.09331.pdf",
    "10.1145/3719027.3765085": "https://arxiv.org/pdf/2509.07457.pdf",
    "10.1145/3719027.3765104": "https://people.inf.ethz.ch/~basin/pubs/acm25_sdp.pdf",
    "10.1145/3719027.3765120": "https://arxiv.org/pdf/2505.17335.pdf",
    "10.1145/3719027.3765131": "https://www.research-collection.ethz.ch/server/api/core/bitstreams/62869c49-292b-420e-a4e5-aeb74a6b8ae4/content",
    "10.1145/3719027.3765140": "https://www.math.unipd.it/~ranzato/papers/ccs2025.pdf",
    "10.1145/3719027.3765191": "https://arxiv.org/pdf/2411.07441.pdf",
    "10.1145/3719027.3765198": "https://satcom.sysnet.ucsd.edu/docs/dontlookup_ccs25_fullpaper.pdf",
    "10.1145/3719027.3765204": "https://wiretap.fail/files/wiretap.pdf",
    "10.1145/3719027.3765220": "https://arxiv.org/pdf/2505.02761.pdf",
    "10.1145/3719027.3765224": "https://opencryptology.org/2026/439.pdf",
    "10.1145/3719027.3765225": "https://opencryptology.org/2025/1722.pdf",
    "10.1145/3719027.3765230": "https://syssec.khu.ac.kr/assets/pdf/25-ccs-citesting.pdf",
    "10.1145/3830454.3832569": "https://craft.cs.tsinghua.edu.cn/papers/iEnFlow_full.pdf",
    "10.1145/3830454.3832581": "https://arxiv.org/pdf/2607.20564.pdf",
    "10.1145/3830454.3832596": "https://docs.babylonlabs.io/papers/BABE_Research_Paper_Jan_2026.pdf",
    "10.1145/3830454.3832611": "https://tmeurs.github.io/papers/CCS26_Ransomware_bargaining.pdf",
    "10.1145/3830454.3832626": "https://www.research-collection.ethz.ch/server/api/core/bitstreams/7f0305aa-298e-4998-bef7-860ad9bcdf17/content",
    "10.1145/3830454.3832629": "https://arxiv.org/pdf/2601.10237.pdf",
    "10.1145/3830454.3832676": "https://hnemati.github.io/paper/cryptobap_sideChannelAnalysis_ccs.pdf",
    "10.1145/3830454.3832737": "https://arxiv.org/pdf/2608.09094.pdf",
    "10.1145/3830454.3832749": "https://arxiv.org/pdf/2602.02892",
    "10.1145/3830454.3832751": "https://leeswimming.com/papers/lee-ccs26.pdf",
    "10.1145/3830454.3832752": "https://opencryptology.org/2025/2268/versions/20261114T034610Z.pdf",
    "10.1145/3830454.3846596": "https://opencryptology.org/2026/1911.pdf",
    "10.1145/3830454.3846620": "https://arxiv.org/pdf/2609.16546.pdf",
    "10.1145/3830454.3846631": "https://api-depositonce.tu-berlin.de/server/api/core/bitstreams/47ccbc0d-5f73-4399-a580-5f0907d1e208/content",
    "10.1145/3830454.3846651": "https://arxiv.org/pdf/2603.12498.pdf",
    "10.1145/3830454.3846665": "https://opencryptology.org/2026/2546.pdf",
    "10.1145/3830454.3846686": "https://sites.cs.ucsb.edu/~chris/research/doc/ccs26_plugin.pdf",
    "10.1145/3830454.3846708": "https://www.robgjansen.com/publications/espresso-ccs2026.pdf",
    "10.1145/3830454.3846722": "https://hacking.kaist.ac.kr/pubs/2026/kim:mtescape.pdf",
    "10.1145/3830454.3846724": "https://opencryptology.org/2026/476.pdf",
    "10.1145/3830454.3846793": "https://haochen.org/publications/zhai2026metamancer.pdf",
    "10.1145/3830454.3846819": "https://opencryptology.org/2026/1967.pdf",
}


async def collect_awards(
    years: list[int], output: Path, *, resume: bool = False
) -> list[PaperRecord]:
    """按会场和年份稳定排序。所有已知名单通过数量检查后才更新输出。"""
    previous = read_records(output) if resume else []
    old = previous + read_records(Path("data/papers.jsonl"))
    jobs = [(v, y) for v in MIN_AWARDS for y in sorted(set(years))]
    async with AwardsCollector(old, limiter=RequestLimiter(8), retries=1) as source:
        if resume:
            source.verified = {
                _key(p): p
                for p in previous
                if p.pdf_url and urlsplit(p.pdf_url).hostname != "dl.acm.org"
            }
        groups = await asyncio.gather(*(source.collect_year(v, y) for v, y in jobs))
    records = []
    for (v, y), group in zip(jobs, groups):
        linked = sum(bool(p.pdf_url) for p in group)
        checked = linked - sum(p.paper_id in source.blocked for p in group)
        LOG.info(
            "%s %d 入表 %d 篇，OA 链接 %d 篇，全文核验 %d 篇", v, y, len(group), linked, checked
        )
        records.extend(PaperRecord.model_validate(p.model_dump()) for p in group)
    if len({p.paper_id for p in records}) != len(records):
        raise ValueError("存在重复论文编号，未写入结果")
    if not records and output.exists():
        LOG.warning("本次未检出奖项，保留已有文件")
        return []
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("".join(p.model_dump_json() + "\n" for p in records), encoding="utf-8")
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="采集安全四大官方获奖名单和公开论文")
    parser.add_argument("--years", default="2024,2025,2026,2027", help="逗号分隔的年份")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="获奖论文清单路径，默认为 %(default)s")
    parser.add_argument(
        "--resume", action="store_true", help="重新拉取名单，复用输出中已核验的全文"
    )
    args = parser.parse_args()
    try:
        years = [int(value) for value in args.years.split(",")]
    except ValueError:
        parser.error("年份须为逗号分隔的整数")
    if any(y not in range(2024, 2028) for y in years):
        parser.error("当前支持 2024 至 2027 年")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    LOG.setLevel(logging.INFO)
    asyncio.run(collect_awards(years, args.output, resume=args.resume))


if __name__ == "__main__":
    main()
