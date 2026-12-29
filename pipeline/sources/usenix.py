"""从 USENIX Security 技术议程、提前录用列表与论文详情页采集公开元数据。"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from itertools import islice
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from pipeline.models import PaperRecord

from .base import HTMLSource, clean_text, find_artifact, official_url

_PEOPLE = ".field-name-field-paper-people-text"
_BADGES = ("Available", "Functional", "Reproduced")


def _authors(node: Tag) -> list[str]:
    """机构在斜体中，奖项在另一个段落中，均不属于姓名。"""
    people = node.select_one(_PEOPLE)
    if not people:
        return []
    paragraph = people.find("p") or people
    names = "".join(
        text if not text.find_parent(["em", "i"]) else ";"
        for text in paragraph.find_all(string=True)
    )
    return [s for part in re.split(r"[,;]|\band\b", names) if (s := clean_text(part))]


def _abstract(node: Tag) -> str:
    field = node.select_one(
        ".field-name-field-paper-description, .field-name-field-paper-description-long, .abstract"
    )
    if not field:
        return ""
    text = (field.select_one(".field-items") or field).get_text(" ", strip=True)
    return re.sub(r"^Abstract\s*:\s*", "", clean_text(text), flags=re.IGNORECASE)


def _awards(node: Tag) -> list[str]:
    # 个别论文同一段落还列出了其他奖项，另有同名的杰出制品奖需区分。
    for item in node.select("p, [class*='award'], strong, b, img[alt]"):
        label = item.get_text(" ", strip=True) or str(item.get("alt", ""))
        if re.match(
            r"(?:Winner of (?:the )?)?Distinguished Paper(?: Award)?(?: Winner)?(?: and\b|[!.]?$)",
            clean_text(label),
            re.IGNORECASE,
        ):
            return ["Distinguished Paper"]
    return []


def _badges(node: Tag) -> list[str]:
    """部分年份的徽章图片没有替代文本，只能从文件名识别。"""
    labels = [
        item.get_text(" ", strip=True)
        for item in node.select(".field-name-field-artifact-evaluated, [class*='badge']")
    ]
    for image in node.select("img"):
        label = " ".join(str(image.get(key, "")) for key in ("src", "alt", "title"))
        if re.search(r"artifact|badge|results?", label, re.IGNORECASE) or image.find_parent(
            class_="field-name-field-artifact-evaluated"
        ):
            labels.append(label)
    tokens = set(re.findall("[a-z]+", " ".join(labels).lower()))
    return [badge for badge in _BADGES if badge.lower() in tokens]


def _pdf(node: Tag, url: str, citation_url: str = "") -> str | None:
    """优先收录正式论文，仅在缺少正式版时保留预发表版本。"""
    final = [str(a["href"]) for a in node.select(".field-name-field-final-paper-pdf a[href]")]
    final.append(citation_url)
    preprint = None
    links = [
        str(a["href"])
        for a in node.select("a[href]")
        if not re.search(
            r"\b(?:slides?|appendix|poster|artifacts?)\b", a.get_text(" "), re.IGNORECASE
        )
    ]
    for href in final + links:
        pdf = official_url(href, url, "usenix.org")
        if not pdf:
            continue
        filename = urlsplit(pdf).path.rsplit("/", 1)[-1].lower()
        if not filename.endswith(".pdf"):
            continue
        # 仅对没有明确正文标记的候选文件排除附件，避免误伤作者名和目录名。
        if href not in final and re.search(
            r"(?:^|[_.-])(?:slides?|appendix|poster|artifacts?)[_.-]", filename
        ):
            continue
        if "prepub" in filename:
            preprint = pdf
        else:
            return pdf
    return preprint


class USENIXSource(HTMLSource):
    """用议程中的报告链接定位论文，按详情页的引用元数据校正作者。"""

    venue = "usenix_sec"

    @staticmethod
    def list_url(year: int) -> str:
        return (
            f"https://www.usenix.org/conference/usenixsecurity{year % 100:02d}/technical-sessions"
        )

    async def collect(self, year: int, limit: int | None = None) -> AsyncIterator[PaperRecord]:
        """优先用完整议程，议程尚未上线时尝试同届的提前录用页。"""
        if limit is not None and limit <= 0:
            return
        schedule = self.list_url(year)
        for page in (schedule, "cycle1-accepted-papers", "accepted-papers", "fall-accepted-papers"):
            html = await self.get_text(urljoin(schedule, page))
            if not html or not (papers := self.parse_list(html, year)):
                continue
            # 同一篇论文在议程和录用列表中使用相同的报告链接，只采集一份。
            pending = (paper for paper in papers if paper.paper_id not in self.skip_ids)
            async for paper in self.map_details(islice(pending, limit), self._detail):
                yield paper
            return
        self.logger.info("未找到 USENIX Security %d 的公开论文列表", year)

    def parse_list(self, html: str, year: int) -> list[PaperRecord]:
        soup = BeautifulSoup(html, "lxml")
        base = self.list_url(year)
        prefix = urlsplit(base).path.removesuffix("technical-sessions") + "presentation/"
        papers = {}
        for link in soup.select('a[href*="/presentation/"]'):
            title = clean_text(link.get_text(" ", strip=True))
            url = official_url(str(link["href"]), base, "usenix.org")
            if not title or not url or link.find_parent(["footer", "nav"]):
                continue
            path = urlsplit(url).path.rstrip("/")
            slug = path.removeprefix(prefix)
            if not path.startswith(prefix) or not slug or "/" in slug or slug in papers:
                continue
            node = (
                link.find_parent(class_="node-paper")
                or link.find_parent(["article", "li", "tr"])
                or link
            )
            # 特邀报告和圆桌也使用论文节点和相同路径，但只有演讲者或视频。
            talk = node.select_one(".field-name-field-presented-by")
            no_pdf = "view-mode-schedule" in node.get("class", []) and not node.select_one(
                ".usenix-schedule-media.pdf"
            )
            people = node.select_one(_PEOPLE)
            if not people and (talk or no_pdf):
                continue
            # 经典论文回顾也有署名栏，但其中写的是原发表年份，链接指向往届论文。
            if people and re.match(
                r"Originally presented at\b", people.get_text(" ", strip=True), re.IGNORECASE
            ):
                continue
            url = f"https://www.usenix.org{path}"
            papers[slug] = self.record(
                year,
                slug,
                title=title,
                paper_url=url,
                authors=_authors(node),
                abstract=_abstract(node),
                pdf_url=_pdf(node, url),
                artifact_url=find_artifact(node, url),
                awards=_awards(node),
                artifact_badges=_badges(node),
            )
        return list(papers.values())

    def parse_detail(self, html: str, paper: PaperRecord) -> PaperRecord:
        soup = BeautifulSoup(html, "lxml")
        node = soup.select_one("article.node-paper") or soup.select_one("main, #content") or soup
        for extra in node.select("footer, nav"):
            extra.decompose()
        heading = soup.select_one("h1#page-title")
        title = clean_text(heading.get_text(" ")) if heading else ""
        authors = [
            name
            for meta in soup.select('meta[name="citation_author"][content]')
            if (name := clean_text(str(meta["content"])))
        ]
        citation = soup.select_one('meta[name="citation_pdf_url"][content]')
        pdf = _pdf(node, paper.paper_url, str(citation["content"]) if citation else "")
        badges = _badges(node)
        return paper.model_copy(
            update={
                "title": title or paper.title,
                "authors": authors or _authors(node) or paper.authors,
                "abstract": _abstract(node) or paper.abstract,
                "pdf_url": pdf or paper.pdf_url,
                "artifact_url": find_artifact(node, paper.paper_url) or paper.artifact_url,
                "awards": _awards(node) or paper.awards,
                "artifact_badges": [
                    b for b in _BADGES if b in badges or b in paper.artifact_badges
                ],
            }
        )
