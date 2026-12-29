"""解析论文的一级章节、页数和图表数量，按会议或期刊汇总。"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from statistics import mean, median

import pymupdf as fitz

from .build_index import _read_papers, _write_json
from .extractor import DEFAULT_CACHE, download_pdfs
from .models import VENUE_CATALOG, PaperRecord

_LOG = logging.getLogger(__name__)

SECTION_CATALOG = {
    "introduction": {"zh": "引言", "en": "Introduction", "color": "#2563EB"},
    "background": {"zh": "背景与动机", "en": "Background & Motivation", "color": "#0891B2"},
    "threat_model": {"zh": "威胁模型与问题定义", "en": "Threat Model", "color": "#DC2626"},
    "design": {"zh": "系统设计与方法", "en": "Design & Methodology", "color": "#7C3AED"},
    "implementation": {"zh": "系统实现", "en": "Implementation", "color": "#4F46E5"},
    "evaluation": {"zh": "实验评估", "en": "Evaluation", "color": "#059669"},
    "security_analysis": {"zh": "安全性分析", "en": "Security Analysis", "color": "#DB2777"},
    "discussion": {"zh": "讨论与局限", "en": "Discussion & Limitations", "color": "#D97706"},
    "related_work": {"zh": "相关工作", "en": "Related Work", "color": "#0D9488"},
    "ethics": {"zh": "伦理与披露", "en": "Ethics & Disclosure", "color": "#9333EA"},
    "conclusion": {"zh": "结论", "en": "Conclusion", "color": "#475569"},
    "other": {"zh": "其他正文小节", "en": "Other", "color": "#94A3B8"},
}

# 复合标题以最先出现的主题归类，如“设计与实现”只归入设计。
_TOPIC = re.compile(
    r"\b(?:"
    r"(?P<introduction>introduction)|"
    r"(?P<background>background|motivations?|preliminaries|primer)|"
    r"(?P<threat_model>threat models?|problem (?:statement|definition|formulation|setting|description)|"
    r"security models?|adversary models?|attacker models?)|"
    r"(?P<design>design|architecture|methodology|methods?|approach(?:es)?|overview)|"
    r"(?P<implementation>implementation(?:s)?|prototype)|"
    r"(?P<evaluation>evaluations?|experiments?|experimental results|measurements?|"
    r"(?:case|user) stud(?:y|ies)|results|benchmark(?:s|ing)?)|"
    r"(?P<security_analysis>security analysis|formal (?:verification|analysis)|proofs?)|"
    r"(?P<discussion>discussions?|limitations?|countermeasures?|future work)|"
    r"(?P<related_work>related works?|prior work)|"
    r"(?P<ethics>ethics?|ethical considerations?|responsible disclosure|availability|open science)|"
    r"(?P<conclusion>conclusions?|concluding remarks)"
    r")\b", re.IGNORECASE
)
_NUMBER = r"(?:[1-9]\d?|[IVX]{1,6})"
_HEADING = re.compile(rf"^({_NUMBER})(?:\.(?!\d)\s*|\s+)([^\W_].*)$")
_ROMAN_TITLE = re.compile(r"^[IVX]{1,6}\.\s*[A-Z]")
_INTRO = re.compile(r"^(?:(?:1|I)(?:\.\s*|\s+)introduction\b|introduction$)", re.IGNORECASE)
_PREFIX = re.compile(rf"(?:{_NUMBER}|[A-Z]|\d+(?:\.\d+)+|[A-Z]\.\d+)\.?")
_REFERENCES = re.compile(r"(?:references|bibliography|works cited)[.:]?", re.IGNORECASE)
_APPENDIX = re.compile(
    r"^(?:[A-Z]\.?\s+)?(?:(?:artifact )?appendi(?:x|ces)|supplement(?:ary|al) materials?)(?:\.?$|[ :])",
    re.IGNORECASE,
)
_CAPTION = re.compile(
    r"^(fig(?:ure)?\.?|table)\s*([a-z]?\.?\d+(?:\.\d+)?|[ivxlcdm]+)"
    r"\s*(?:[:：–—-]|\.(?!\d)|$)", re.IGNORECASE
)


def normalize_section(title: str) -> str:
    """把章节名映射到唯一的标准键。"""
    match = _TOPIC.search(title.replace("-", " "))
    return match.lastgroup if match else "other"


@dataclass
class _Line:
    text: str
    size: float
    bold: bool
    x: float
    y: float
    right: float


def _continues_heading(prev: _Line, line: _Line) -> bool:
    """跨行标题可能有悬挂缩进，但字号、字重和行距应一致。"""
    if not (0.8 * line.size < line.y - prev.y < 1.45 * line.size):
        return False
    if abs(line.x - prev.x) >= 9 * line.size or abs(prev.size - line.size) >= 0.3 or prev.bold != line.bold:
        return False
    match = _HEADING.match(prev.text)
    if not match or _APPENDIX.match(match[2]):
        return False
    text = line.text
    if _HEADING.match(text) or _PREFIX.fullmatch(text) or re.match(r"^\d+\.\d+\b", text):
        return False
    if _REFERENCES.fullmatch(text) or _APPENDIX.match(text):
        return False
    if line.bold or (prev.text.isupper() and text.isupper()):
        return True
    return bool(_ROMAN_TITLE.match(prev.text) and text[0].isupper() and not text.endswith("."))


def _page_lines(page: fitz.Page, sizes: Counter) -> list[_Line]:
    """保留论文原有的分栏阅读顺序，不解码图片。"""
    flags = fitz.TEXTFLAGS_DICT & ~(fitz.TEXT_PRESERVE_IMAGES | fitz.TEXT_PRESERVE_LIGATURES)
    lines = []
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for raw in block.get("lines", []):
            spans = raw["spans"]
            text = unicodedata.normalize("NFKC", "".join(s["text"] for s in spans))
            text = " ".join(text.split())
            if not text:
                continue
            x, y = spans[0]["origin"]
            if text.isdigit() and (y < 0.06 * page.rect.height or y > 0.94 * page.rect.height):
                continue
            for span in spans:
                sizes[round(span["size"], 1)] += len(span["text"])
            # 公式中的放大符号可能使整行算法被误判为一级标题。
            size = spans[0]["size"]
            if len(spans) > 1:
                size = max((s["size"] for s in spans if any(c.isalnum() for c in s["text"])), default=size)
            bold = sum(len(s["text"]) for s in spans if s["flags"] & fitz.TEXT_FONT_BOLD) >= len(text) / 2
            # 部分排版把编号与标题拆成同一基线的两行，二级编号也须合回去。
            if lines and _PREFIX.fullmatch(lines[-1].text):
                prev = lines[-1]
                # 算法左侧的小号行号不参与标题拼接。
                if abs(y - prev.y) < 2 and -1 <= x - prev.right < 3 * size and prev.size >= 0.8 * size:
                    prev.text += " " + text
                    prev.size = max(prev.size, size)
                    prev.bold |= bold
                    prev.right = raw["bbox"][2]
                    continue
            line = _Line(text, size, bold, x, y, raw["bbox"][2])
            if lines and _continues_heading(lines[-1], line):
                prev = lines[-1]
                prev.text = prev.text[:-1] + text if prev.text.endswith("-") else prev.text + " " + text
                prev.y = y
            else:
                lines.append(line)
    return lines


def _title(text: str) -> str:
    match = _HEADING.match(text)
    return match[2] if match else text


def _classify_line(
    line: _Line, body_size: float, bookmarks: dict[str, str], part: str, intro: _Line | None
) -> tuple[str, str] | None:
    """先判定文后边界，再用字号、字重、小型大写和一级书签判定标题。"""
    if len(line.text) > 140:
        return None
    numbered = _HEADING.match(line.text)
    title = numbered[2] if numbered else line.text
    if title.isupper() and not _TOPIC.search(title):
        # 只在能还原已知标题时拼接小型大写字母，避免误改英文冠词。
        joined = re.sub(r"\b([A-Z]) (?=[A-Z]{2,}\b)", r"\1", title)
        if _TOPIC.search(joined) or _REFERENCES.fullmatch(joined) or _APPENDIX.match(joined):
            title = joined
    prominent = line.size > body_size * 1.06 or (line.bold and line.size >= body_size * 0.95)
    capitals = title.isupper() and line.size >= body_size * 0.9
    marked = bookmarks.get(title.casefold())
    # 单数 Reference 常用作表头，仅采信有一级书签的标题。
    if marked and title.casefold() == "reference":
        return "references", title
    # 排除表内小字号列名和正文换行后孤立的 references。
    if _REFERENCES.fullmatch(title):
        if marked or prominent or (title[0].isupper() and line.size >= body_size * 0.9):
            return "references", title
        return None
    # 表格密集时常用字号可能偏小，普通字重的附录标题还需参照引言字号。
    if _APPENDIX.match(title) and (
        (line.size > body_size * 1.06 and (not intro or line.size >= intro.size * 0.94))
        or capitals or marked
        or (part == "references" and line.size >= body_size * 0.9 and not title.endswith((".", ":")))
        or (line.bold and not title.endswith("."))
    ):
        return "appendix", title
    # 参考文献后，附录可从 A 开始，也可用加粗大标题重新从 1 编号。
    if part == "references":
        if re.match(r"^A\.?\s+\w", line.text) and (prominent or marked):
            return "appendix", title
        if line.bold and line.size > body_size * 1.06 and re.match(r"^1\.\s+[A-Z]", line.text):
            return "appendix", title
    if part != "body" or title.endswith((".", ",", ";")):
        return None
    # 引言为正文的版式参照，过滤更小的编号列表、图中文字及不同编号体系的算法行。
    known = _TOPIC.fullmatch(title)
    numbered_intro = intro and _HEADING.match(intro.text)
    if intro:
        if line.size < intro.size * 0.94 and not (known and line.bold and line.size > body_size * 1.06):
            return None
        if numbered and not (known or marked):
            if numbered_intro and numbered[1].isdigit() != numbered_intro[1].isdigit():
                return None
            if intro.bold and not line.bold and line.size <= intro.size * 1.06:
                return None
    if marked:
        return "section", marked
    if numbered:
        # 部分 IEEE 版式的罗马数字一级标题与正文同字号、同字重。
        if prominent or capitals or known or (_ROMAN_TITLE.match(line.text) and line.size >= body_size * 0.95):
            return "section", title
    elif (prominent or capitals) and known:
        return "section", title
    elif intro and not numbered_intro and prominent and abs(line.size - intro.size) < 0.4:
        if line.bold == intro.bold and not re.match(r"^(?:\d|[A-Z]\.)", title):
            return "section", title
    return None


def analyze_pdf(pdf_path: Path) -> dict:
    """返回单篇统计，页码从一开始，正文长度只计一级标题下的非空白字符。"""
    sizes = Counter()
    bookmarks = defaultdict(dict)
    with fitz.open(pdf_path) as doc:
        if not doc.is_pdf or doc.needs_pass:
            raise ValueError("不是可读取的 PDF")
        for level, text, page in doc.get_toc():
            if level == 1:
                title = _title(" ".join(text.split()))
                if title.casefold() not in {"abstract", "acknowledgments", "acknowledgements"}:
                    bookmarks[page][title.casefold()] = title
        pages = [_page_lines(page, sizes) for page in doc]
    if not sizes:
        raise ValueError("PDF 没有可提取的文字")

    body_size = sizes.most_common(1)[0][0]
    # 目录和附录问卷也可能含有引言标题，优先使用一级书签所在页。
    _, intro = max(
        ((i, line) for i, lines in enumerate(pages, 1) for line in lines if _INTRO.match(line.text)),
        key=lambda item: (_title(item[1].text).casefold() in bookmarks[item[0]], item[1].size, item[1].bold),
        default=(0, None),
    )
    started = intro is None
    sections = []
    captions = {"figure": set(), "table": set()}
    page_counts = Counter()
    part = "body"
    for page_no, lines in enumerate(pages, start=1):
        part_chars = Counter()
        section_chars = Counter()
        for line in lines:
            if caption := _CAPTION.match(line.text):
                kind = "table" if caption[1].lower() == "table" else "figure"
                captions[kind].add(caption[2].upper())
            if line is intro:
                started = True
            heading = _classify_line(line, body_size, bookmarks[page_no], part, intro) if started else None
            if heading:
                kind, title = heading
                if kind == "section":
                    sections.append({
                        "key": normalize_section(title), "title": title,
                        "start_page": page_no, "end_page": page_no,
                        "char_count": 0, "est_pages": 0.0,
                    })
                else:
                    part = kind
            chars = len("".join(line.text.split()))
            part_chars[part] += chars
            if part == "body" and sections and not heading:
                section_chars[len(sections) - 1] += chars

        # 混排页按各部分在该页的字符数拆分，纯图或空白页沿用当前部分。
        if not part_chars:
            part_chars[part] = 1
        for kind, count in part_chars.items():
            page_counts[kind] += count / part_chars.total()
        # 每一页只在实际跨过该页的章节间分配，避免长段落的估算超过页跨度。
        body_fraction = part_chars["body"] / part_chars.total()
        for index, count in section_chars.items():
            section = sections[index]
            section["end_page"] = page_no
            section["char_count"] += count
            section["est_pages"] += body_fraction * count / section_chars.total()

    total_chars = sum(s["char_count"] for s in sections)
    for section in sections:
        section["est_pages"] = round(section["est_pages"], 3)
        section["share_pct"] = round(100 * section["char_count"] / total_chars, 3) if total_chars else 0
    # 对累计值取整再相减，避免三类页数分别取整后出现千分之一页的差额。
    body_pages = round(page_counts["body"], 3)
    non_appendix = round(page_counts["body"] + page_counts["references"], 3)
    return {
        "total_pages": len(pages),
        "body_pages": body_pages,
        "references_pages": round(non_appendix - body_pages, 3),
        "appendix_pages": round(len(pages) - non_appendix, 3),
        "figure_count": len(captions["figure"]),
        "table_count": len(captions["table"]),
        "section_count": len(sections),
        "sections": sections,
    }


def analyze_paper(paper: PaperRecord, pdf_path: Path) -> dict:
    """为代表论文保留来源信息，避免写入本地文件路径。"""
    metadata = paper.model_dump(include={"paper_id", "venue", "year", "title"})
    for field in ("paper_url", "pdf_url"):
        url = getattr(paper, field)
        if url and url.lower().startswith(("http://", "https://")):
            metadata[field] = url
    return {**metadata, **analyze_pdf(pdf_path)}


def _venue_stats(papers: list[dict]) -> dict:
    """同一标准键在一篇中只计一次出现，篇幅相加，均值分母为该来源全部样本。"""
    n = len(papers)
    counts, pages, shares = Counter(), Counter(), Counter()
    outlines = Counter()
    for paper in papers:
        keys = [s["key"] for s in paper["sections"]]
        counts.update(set(keys))
        if keys:
            outlines[tuple(key for key, _ in groupby(keys))] += 1
        for section in paper["sections"]:
            pages[section["key"]] += section["est_pages"]
            shares[section["key"]] += section["share_pct"]

    def avg(field: str) -> float:
        return round(mean(p[field] for p in papers), 2)

    middle = median(p["total_pages"] for p in papers)
    samples = sorted(papers, key=lambda p: (
        not p["sections"], abs(p["total_pages"] - middle), p["paper_id"]
    ))
    return {
        "name": VENUE_CATALOG[papers[0]["venue"]]["name"],
        "paper_count": n,
        "avg_total_pages": avg("total_pages"),
        "median_total_pages": middle,
        "avg_body_pages": avg("body_pages"),
        "avg_references_pages": avg("references_pages"),
        "avg_appendix_pages": avg("appendix_pages"),
        "avg_sections": avg("section_count"),
        "avg_figures": avg("figure_count"),
        "avg_tables": avg("table_count"),
        "section_stats": {
            key: {
                "presence_pct": round(100 * counts[key] / n, 2),
                "avg_est_pages": round(pages[key] / n, 2),
                "avg_share_pct": round(shares[key] / n, 2),
            }
            for key in SECTION_CATALOG
        },
        "common_outlines": [
            {"outline": list(outline), "count": count, "share_pct": round(100 * count / n, 2)}
            for outline, count in outlines.most_common(3)
        ],
        "sample_papers": samples[:12],
    }


def aggregate_venues(papers: list[dict]) -> dict:
    """按会议标准标识聚合成功解析的论文。"""
    groups = defaultdict(list)
    for paper in papers:
        groups[paper["venue"]].append(paper)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_papers_analyzed": len(papers),
        "section_catalog": SECTION_CATALOG,
        "venues": {key: _venue_stats(groups[key]) for key in VENUE_CATALOG if key in groups},
    }


def _analyze_cached(item: tuple[PaperRecord, Path | None]) -> dict | None:
    """每个进程独立打开 PDF，单篇损坏时保留其他论文的结果。"""
    paper, path = item
    if path is None or not path.is_file():
        return None
    try:
        return analyze_paper(paper, path)
    except (OSError, RuntimeError, ValueError) as exc:
        _LOG.warning("%s 无法解析，已跳过，原因是 %s", paper.paper_id, exc)
        return None


def build_anatomy(
    inputs: list[Path], output: Path, *, cache_dir: Path = DEFAULT_CACHE, no_download: bool = False,
    workers: int = 1,
) -> dict:
    """跨文件按论文标识去重，缓存缺失或文档损坏时继续处理其他论文。"""
    records = {}
    for path in inputs:
        for paper in _read_papers(path, None):
            records.setdefault(paper.paper_id, paper)
    papers = list(records.values())
    if no_download:
        paths = [
            cache_dir / f"{p.paper_id}.pdf" if re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+', p.paper_id) else None
            for p in papers
        ]
    else:
        paths = asyncio.run(download_pdfs(papers, cache_dir=cache_dir))
    jobs = zip(papers, paths, strict=True)
    # 小批次免去启动开销，大批次按输入顺序收集，保证并列大纲排序稳定。
    if workers > 1 and len(papers) >= 100:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            analyzed = [p for p in pool.map(_analyze_cached, jobs, chunksize=4) if p is not None]
    else:
        analyzed = [p for p in map(_analyze_cached, jobs) if p is not None]
    if len(analyzed) < len(papers):
        _LOG.warning("去重后共 %d 篇，其中 %d 篇缺少可解析的 PDF，已跳过", len(papers), len(papers) - len(analyzed))
    report = aggregate_venues(analyzed)
    _write_json(output, json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/papers.jsonl", help="论文元数据文件，多个路径用逗号分隔")
    parser.add_argument("--output", type=Path, default=Path("data/venue_anatomy.json"), help="统计输出路径")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="论文缓存目录")
    parser.add_argument("--no-download", action="store_true", help="仅使用已缓存的 PDF")
    args = parser.parse_args(argv)
    inputs = [Path(path.strip()) for path in args.input.split(",") if path.strip()]
    if not inputs:
        parser.error("至少需要一个元数据文件")
    try:
        report = build_anatomy(inputs, args.output, cache_dir=args.cache_dir, no_download=args.no_download, workers=3)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"已分析 {report['total_papers_analyzed']} 篇论文，覆盖 {len(report['venues'])} 个来源，写入 {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
