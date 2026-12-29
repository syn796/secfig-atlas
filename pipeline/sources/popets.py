"""采集 PoPETs 各卷的开放论文及其复现材料。"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag

from pipeline.models import PaperRecord

from .base import HTMLSource, clean_text, find_artifact, official_url, parse_authors

_DOMAIN = "petsymposium.org"


def _soup(html: str) -> BeautifulSoup:
    """官网带有 XML 声明，但正文含 HTML 实体，应使用 HTML 解析器。"""
    return BeautifulSoup(re.sub(r"^\s*<\?xml[^>]*\?>", "", html), "lxml")


def _badges(node: Tag) -> list[str]:
    """仅识别论文自身制品链接标注的徽章。"""
    badges = []
    for label in ("Available", "Functional", "Reproduced"):
        if node.select_one(f".artifact-{label.lower()}"):
            badges.append(label)
    return badges


def _pdf(node: Tag, paper_url: str) -> str | None:
    """卷页及详情页均以相同文件编号标识论文，排除其他论文和附件。"""
    expected = urlsplit(paper_url).path.removesuffix(".php") + ".pdf"
    for link in node.select('meta[name="citation_pdf_url"][content], a[href]'):
        href = str(link.get("content") or link.get("href") or "")
        target = official_url(href, paper_url, _DOMAIN)
        if target and urlsplit(target).path.lower() == expected:
            return target
    return None


class PoPETsSource(HTMLSource):
    """按卷采集已发布的各期论文，允许卷页仅公布第一期。"""

    venue = "popets"

    @staticmethod
    def list_url(year: int) -> str:
        return f"https://{_DOMAIN}/popets/{year}/"

    def parse_list(self, html: str, year: int) -> list[PaperRecord]:
        soup = _soup(html)
        # 新卷尚未发布时，旧卷的相对链接不能按请求年份重新解释。
        heading = soup.select_one(".accepted-list h2") or soup.select_one("h1, h2")
        volume = re.fullmatch(r"Volume (\d{4})", clean_text(heading.get_text(" ")) if heading else "")
        if volume and int(volume[1]) != year:
            return []
        base = self.list_url(year)
        papers = {}
        for link in soup.select('li a[href*="popets-"][href*=".php"]'):
            url = official_url(str(link["href"]), base, _DOMAIN)
            title = clean_text(link.get_text(" "))
            if not url or not title:
                continue
            # 2026 年第 4 期的编辑序言也提供了详情页和全文。
            if re.fullmatch(r"Editors['’]? Introduction", title, re.IGNORECASE):
                continue
            match = re.fullmatch(rf"/popets/{year}/popets-(\d{{4}})-(\d+)\.php", urlsplit(url).path)
            if not match:
                continue
            # 早期卷中的文件名可能沿用上一年的编号，保留前缀以避免重号。
            slug = match[2] if match[1] == str(year) else f"{match[1]}-{match[2]}"
            if slug in papers:
                continue
            row = link.find_parent("li")
            papers[slug] = self.record(
                year,
                slug,
                title=title,
                paper_url=url,
                authors=parse_authors(row.select_one("i, .authors")),
                pdf_url=_pdf(row, url),
                artifact_url=find_artifact(row, url, allow_marked=True),
                artifact_badges=_badges(row),
            )
        return list(papers.values())

    def parse_detail(self, html: str, paper: PaperRecord) -> PaperRecord:
        soup = _soup(html)
        volume = soup.select_one('meta[name="citation_publication_volume"][content]')
        if volume and str(volume["content"]).strip() != str(paper.year):
            return paper
        node = soup.select_one(".content") or soup
        authors = [
            clean_text(str(meta["content"]))
            for meta in soup.select('meta[name="citation_author"][content]')
            if str(meta["content"]).strip()
        ]
        abstract = paper.abstract
        doi = paper.doi
        for paragraph in node.select("p"):
            text = clean_text(paragraph.get_text(" "))
            if match := re.match(r"Abstract\s*:\s*(.+)", text, re.IGNORECASE):
                abstract = match[1]
            elif "DOI:" in text:
                link = paragraph.select_one('a[href*="doi.org/10."]')
                if match := re.search(r"10\.\d{4,9}/[^\s]+", str(link["href"]) if link else text):
                    doi = match[0]
        return paper.model_copy(
            update={
                "authors": authors or paper.authors,
                "abstract": abstract,
                "doi": doi,
                "pdf_url": _pdf(soup, paper.paper_url) or paper.pdf_url,
                "artifact_url": find_artifact(node, paper.paper_url, allow_marked=True)
                or paper.artifact_url,
                "artifact_badges": list(dict.fromkeys([*paper.artifact_badges, *_badges(node)])),
            }
        )
