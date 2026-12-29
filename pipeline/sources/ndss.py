"""解析 NDSS 已录用论文列表和单篇论文页面。"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from itertools import islice
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag

from pipeline.models import PaperRecord

from .base import HTMLSource, clean_text, find_artifact, official_url, parse_authors

_DOMAIN = "ndss-symposium.org"


def _matches_year(soup: BeautifulSoup, year: int) -> bool:
    """录用页未发布时，官网有时会把请求重定向到其他年份的列表。"""
    canonical = soup.select_one('link[rel="canonical"][href]')
    if canonical and (match := re.search(r"/ndss(\d{4})/", str(canonical["href"]))):
        if int(match[1]) != year:
            return False
    for heading in soup.select("title, h1"):
        text = clean_text(heading.get_text(" "))
        if "NDSS" in text.upper() and (match := re.search(r"\b(20\d{2})\b", text)):
            if int(match[1]) != year:
                return False
    return True


def _is_list_path(path: str, year: int) -> bool:
    cycle = r"(?:summer|fall)(?:-cycle)?"
    return bool(
        re.fullmatch(
            rf"/ndss{year}/(?:{cycle}[-/])?accepted-papers(?:[-/]{cycle})?/?", path
        )
    )


def _cycle_urls(soup: BeautifulSoup, base: str, year: int) -> list[str]:
    """只跟进当届页面实际链接的分季录用列表，排除旧届、海报和研讨会。"""
    urls = {}
    for link in soup.select('a[href*="accepted-papers"]'):
        url = official_url(str(link["href"]), base, _DOMAIN)
        if not url:
            continue
        path = urlsplit(url).path.rstrip("/")
        if _is_list_path(path, year) and path != f"/ndss{year}/accepted-papers":
            urls[f"https://www.{_DOMAIN}{path}/"] = None
    return list(urls)


def _byline(node: Tag, authors: list[str]) -> Tag | None:
    """只把作者字段或首段识别为署名，避免把摘要中的强调文字当成人名。"""
    if explicit := node.select_one(".authors, .paper-authors"):
        return explicit
    data = node.select_one(".paper-data") or node
    first = data.find(["p", "strong"], recursive=False)
    if not first:
        return None
    text = clean_text(first.get_text(" "))
    if re.match(r"^Authors?\s*:", text, re.IGNORECASE) or (
        authors and parse_authors(first) == authors
    ):
        return first
    strong = first if first.name == "strong" else first.find("strong")
    if (
        strong
        and clean_text(strong.get_text(" ")) == text
        and not re.match(r"^Abstract\b", text, re.IGNORECASE)
    ):
        return first
    return None


def _abstract(node: Tag, byline: Tag | None) -> str:
    field = node.select_one(".abstract, .paper-abstract")
    if field:
        text = field.get_text(" ", strip=True)
    else:
        # 官网的作者段可能嵌套了两个 p，按顶层段落排除整个作者段。
        data = node.select_one(".paper-data") or node
        text = " ".join(
            p.get_text(" ", strip=True)
            for p in data.find_all("p", recursive=False)
            if not byline or (p is not byline and p not in byline.parents)
        )
    return re.sub(r"^Abstract\b\s*:?\s*", "", clean_text(text), flags=re.IGNORECASE)


def _pdf(node: Tag, url: str) -> str | None:
    fallback = None
    for link in node.select("a[href]"):
        pdf = official_url(str(link["href"]), url, _DOMAIN)
        if not pdf:
            continue
        filename = urlsplit(pdf).path.rsplit("/", 1)[-1].lower()
        if not filename.endswith(".pdf"):
            continue
        label = link.get_text(" ", strip=True)
        if "button-slides" in link.get("class", []) or re.search(
            r"\b(?:slides?|appendix|poster|artifacts?)\b", label, re.IGNORECASE
        ):
            continue
        if "pdf-button" in link.get("class", []) or re.search(r"\bpaper\b", label, re.IGNORECASE):
            return pdf
        if re.search(r"(?:^|[_.-])(?:slides?|appendix|poster|artifacts?)[_.-]", filename):
            continue
        fallback = fallback or pdf
    return fallback


class NDSSSource(HTMLSource):
    """从指定年份的录用论文入口采集，避免混入详情页推荐的其他论文。"""

    venue = "ndss"

    @staticmethod
    def list_url(year: int) -> str:
        return f"https://www.ndss-symposium.org/ndss{year}/accepted-papers/"

    def parse_list(self, html: str | BeautifulSoup, year: int) -> list[PaperRecord]:
        soup = BeautifulSoup(html, "lxml") if isinstance(html, str) else html
        if not _matches_year(soup, year):
            return []
        papers = {}
        for link in soup.select('a[href*="/ndss-paper/"]'):
            url = official_url(str(link["href"]), self.list_url(year), _DOMAIN)
            title = clean_text(link.get_text(" ", strip=True))
            if not url or not title or link.find_parent(["footer", "nav"]):
                continue
            match = re.fullmatch(r"/ndss-paper/([^/]+)/?", urlsplit(url).path)
            if not match or (slug := match[1]) in papers:
                continue
            url = f"https://www.ndss-symposium.org/ndss-paper/{slug}/"
            # 裸链接的父节点可能容纳整张列表，不能向其他论文借用署名或链接。
            node = (
                link.find_parent(class_="pt-cv-content-item")
                or link.find_parent(["article", "li", "tr"])
                or link
            )
            byline = node.select_one(".pt-cv-ctf-display_authors, .authors, .paper-authors")
            papers[slug] = self.record(
                year,
                slug,
                title=title,
                paper_url=url,
                authors=parse_authors(byline),
                pdf_url=_pdf(node, url),
                artifact_url=find_artifact(node, url, allow_marked=True),
            )
        return list(papers.values())

    async def _list_page(self, url: str, year: int) -> BeautifulSoup | None:
        response = await self._get(url)
        if response is None or not official_url(str(response.url), url, _DOMAIN):
            return None
        if not _is_list_path(response.url.path, year):
            self.logger.info("跳过与 NDSS %s 录用列表不符的重定向 %s", year, response.url.path)
            return None
        return BeautifulSoup(response.text, "lxml")

    async def collect(self, year: int, limit: int | None = None) -> AsyncIterator[PaperRecord]:
        """优先使用全年列表，未发布时从大会主页查找当届分季列表。"""
        base = self.list_url(year)
        soup = await self._list_page(base, year)
        papers = {}
        cycles = []
        if soup:
            papers = {p.paper_id: p for p in self.parse_list(soup, year)}
            cycles = _cycle_urls(soup, base, year)
        if not papers and not cycles:
            home = base.removesuffix("accepted-papers/")
            if html := await self.get_text(home):
                cycles = _cycle_urls(BeautifulSoup(html, "lxml"), home, year)
        for url in cycles:
            if soup := await self._list_page(url, year):
                for paper in self.parse_list(soup, year):
                    papers.setdefault(paper.paper_id, paper)
        if not papers:
            self.logger.info("尚未找到 NDSS %s 的当届录用论文列表", year)
        pending = (p for key, p in papers.items() if key not in self.skip_ids)
        async for paper in self.map_details(islice(pending, limit), self._detail):
            yield paper

    def parse_detail(self, html: str, paper: PaperRecord) -> PaperRecord:
        soup = BeautifulSoup(html, "lxml")
        article = soup.select_one("article.ndss-paper") or soup
        node = article.select_one(".entry-content") or article
        for extra in node.select("footer, nav, .rel-paper-wrap"):
            extra.decompose()
        heading = soup.select_one("h1.entry-title")
        title = clean_text(heading.get_text(" ")) if heading else ""
        byline = _byline(node, paper.authors)
        artifact = find_artifact(node, paper.paper_url, allow_marked=True)
        return paper.model_copy(
            update={
                "title": title or paper.title,
                "authors": parse_authors(byline) or paper.authors,
                "abstract": _abstract(node, byline) or paper.abstract,
                "pdf_url": _pdf(node, paper.paper_url) or paper.pdf_url,
                "artifact_url": artifact or paper.artifact_url,
            }
        )
