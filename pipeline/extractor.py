"""并发缓存开放获取的论文，从前十四页选取核心示意图和实验数据图。"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import url2pathname

import httpx
import pymupdf as fitz
from PIL import Image

from .models import PaperRecord

_LOG = logging.getLogger(__name__)
DEFAULT_CACHE = Path(".cache/pdfs")
_MAX_PAGES = 14
_MAX_NUMBER = 12
_MAX_FIGURES = 4
_MAX_CHARTS = 2
_MIN_WIDTH = 72
_MIN_HEIGHT = 32
_FIGURE = re.compile(r"^\s*fig(?:ure)?\.?\s*(\d+)\s*(?:[:：–—-]|\.(?!\d)|$)", re.IGNORECASE)
_TABLE = re.compile(r"^\s*table\s*(?:\d+|[ivxlcdm]+)\b", re.IGNORECASE)
_PANEL = re.compile(r"^\(\s*([a-z])\s*\)", re.IGNORECASE)
_CORE = re.compile(
    r"\b(?:architectures?|(?:threat|adversary) models?|trust boundar(?:y|ies)|"
    r"(?:attack|data|control|process) flows?|workflows?|flow ?charts?|pipelines?|"
    r"(?:sequence|system|flow|block) diagrams?|protocols?|system design|"
    r"frameworks?|overviews?|schematics?)\b",
    re.IGNORECASE,
)
_CHART = re.compile(
    r"\b(?:[ec]?cdfs?|cumulative distribution functions?|heat ?maps?|histograms?|"
    r"(?:bar|box|scatter|violin|line|density|time series) ?(?:plots?|charts?|graphs?)|"
    r"(?:stacked|grouped) bars?|box and whiskers?|confusion matri(?:x|ces)|"
    r"roc|(?:precision recall|pr|learning) curves?|percentiles?)\b",
    re.IGNORECASE,
)
_METRIC = re.compile(
    r"\b(?:latenc(?:y|ies)|throughput|overheads?|performance|speedups?|run ?times?|"
    r"(?:execution|response|running|cpu|total) time|bandwidth|(?:cpu|memory|resource) (?:usage|cost)|"
    r"(?:energy|power) consumption|(?:computation|communication) costs?|distributions?|"
    r"scalability|accurac(?:y|ies)|precision|recall|f1|auc|rates?|ablation|(?:micro)?benchmarks?|"
    r"(?:experimental|evaluation) results)\b",
    re.IGNORECASE,
)
_COMPARISON = re.compile(r"\b(?:comparisons?|breakdowns?|results|evaluation|impact of|effect of)\b", re.I)
_HEADING = r"^(?:(?:\d+(?:\.\d+)*|[ivxlcdm]+)\.?\s+)?"
_EVALUATION = re.compile(
    _HEADING + r"(?:(?:experimental|empirical|performance|security|system) )?"
    r"(?:evaluation|experiments?|results|benchmarks?)(?: and (?:analysis|discussion))?$",
    re.IGNORECASE,
)
_END_EVALUATION = re.compile(
    _HEADING + r"(?:related work|conclusions?(?: and future work)?|references|"
    r"acknowledg(?:e)?ments?|appendix(?: [a-z])?)$",
    re.IGNORECASE,
)
_TICK = re.compile(r"^[−+-]?\d+(?:,\d{3})*(?:\.\d+)?(?:%|[kKmMGT]|ms|s|x|×)?$")


@dataclass
class ExtractedFigure:
    """裁切后的原图及其在论文中的位置，宽高占比均以整页为基准。"""

    figure_number: int
    page_number: int
    caption: str
    image: Image.Image
    page_fraction: tuple[float, float]


def _has_pdf_header(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return stream.read(5) == b"%PDF-"


async def _fetch_pdf(url: str, target: Path, client: httpx.AsyncClient, timeout: float) -> None:
    """只在完整写入且文件头正确后原子替换缓存，避免中断留下半份论文。"""
    parsed = urlsplit(url)
    with NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as temp:
        partial = Path(temp.name)
    try:
        if parsed.scheme == "file" and parsed.netloc in ("", "localhost"):
            await asyncio.to_thread(shutil.copyfile, url2pathname(parsed.path), partial)
        elif parsed.scheme in ("http", "https"):
            async with asyncio.timeout(timeout):
                async with client.stream("GET", url, follow_redirects=True, timeout=timeout) as response:
                    response.raise_for_status()
                    with await asyncio.to_thread(partial.open, "wb") as output:
                        async for chunk in response.aiter_bytes(chunk_size=256 * 1024):
                            if output.tell() == 0 and not chunk.startswith(b"%PDF-"):
                                raise ValueError("文件头不符合 PDF 格式")
                            await asyncio.to_thread(output.write, chunk)
        else:
            raise ValueError("仅支持 HTTP、HTTPS 和本地文件链接")
        if not _has_pdf_header(partial):
            raise ValueError("文件头不符合 PDF 格式")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


async def download_pdf(
    paper: PaperRecord,
    client: httpx.AsyncClient,
    *,
    cache_dir: Path = DEFAULT_CACHE,
    retries: int = 2,
    timeout: float = 30.0,
) -> Path | None:
    """先复用合法缓存。网络错误、临时服务错误和无效响应按退避间隔重试。"""
    if not paper.paper_id or re.search(r'[<>:"/\\|?*\x00-\x1f]', paper.paper_id):
        _LOG.warning("论文标识无法用作文件名，已跳过 %r", paper.paper_id)
        return None
    target = Path(cache_dir) / f"{paper.paper_id}.pdf"
    if _has_pdf_header(target):
        return target
    if not paper.pdf_url:
        _LOG.warning("%s 没有可用的 PDF 链接或缓存", paper.paper_id)
        return None

    target.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(retries + 1):
        try:
            await _fetch_pdf(paper.pdf_url, target, client, timeout)
            return target
        except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError) as exc:
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            permanent = status is not None and 400 <= status < 500 and status not in (408, 425, 429)
            if permanent or attempt == retries:
                # 下载链接可能含签名参数，日志中只记录错误类型或状态码。
                reason = f"HTTP {status}" if status else type(exc).__name__
                _LOG.warning("%s 获取 PDF 失败，原因是 %s", paper.paper_id, reason)
                return None
            await asyncio.sleep(0.5 * 2**attempt)
    return None


async def download_pdfs(
    papers: list[PaperRecord],
    *,
    cache_dir: Path = DEFAULT_CACHE,
    concurrency: int = 6,
    retries: int = 2,
    timeout: float = 30.0,
) -> list[Path | None]:
    """限制同时下载的论文数，按输入顺序返回，确保去重结果不受网速影响。"""
    if concurrency < 1 or timeout <= 0 or retries < 0:
        raise ValueError("并发数和超时须为正数，重试次数须非负")
    slots = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(headers={"User-Agent": "SecFig-Atlas/1.0"}) as client:

        async def fetch(paper: PaperRecord) -> Path | None:
            async with slots:
                return await download_pdf(
                    paper, client, cache_dir=cache_dir, retries=retries, timeout=timeout
                )

        return await asyncio.gather(*(fetch(paper) for paper in papers))


@dataclass
class _Line:
    text: str
    box: fitz.Rect
    block: int
    panel: bool = False


@dataclass
class _Caption:
    number: int
    text: str
    box: fitz.Rect


@dataclass
class _Candidate:
    page_index: int
    caption: _Caption
    box: fitz.Rect
    chart: bool
    rank: tuple[bool, bool, float]


def _text_lines(page: fitz.Page) -> list[_Line]:
    # 保留各行坐标，避免合并同一文本块中并排的两个图注。无需解码内嵌图像。
    flags = fitz.TEXTFLAGS_DICT & ~(fitz.TEXT_PRESERVE_IMAGES | fitz.TEXT_PRESERVE_LIGATURES)
    lines = []
    for block in page.get_text("dict", flags=flags)["blocks"]:
        panel = False
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                # 同一文本块中的多行子图标题也要保留，遇到独立图注或表题即停止。
                if _PANEL.match(text):
                    panel = True
                elif _FIGURE.match(text) or _TABLE.match(text):
                    panel = False
                lines.append(_Line(text, fitz.Rect(line["bbox"]), block["number"], panel))
    return lines


def _captions(lines: list[_Line]) -> list[_Caption]:
    captions = []
    for i, line in enumerate(lines):
        match = _FIGURE.match(line.text)
        if not match:
            continue
        box = fitz.Rect(line.box)
        parts = [line.text]
        for following in lines[i + 1 :]:
            if following.block != line.block:
                break
            other = following.box
            # 两栏图注可能按阅读行交错存储，跳过另一栏后继续寻找本栏续行。
            if other.x0 >= box.x1 or other.x1 <= box.x0:
                continue
            if _FIGURE.match(following.text) or _TABLE.match(following.text):
                break
            if not -0.4 * other.height < other.y0 - box.y1 < 0.5 * other.height:
                break
            parts.append(following.text)
            box |= other
        captions.append(_Caption(int(match[1]), " ".join(parts), box))
    return captions


def _graphics(page: fitz.Page) -> list[fitz.Rect]:
    """收集向量笔画与实际显示的位图，略去页面底色和页边装饰。"""
    rects = [fitz.Rect(info["bbox"]) for info in page.get_image_info()]
    for path in page.get_cdrawings():
        # 导出图表时的白色底板可能越过剪裁区，遮住正文边界或误触发跨栏。
        if path["type"] == "f" and path.get("fill") == (1.0, 1.0, 1.0):
            continue
        rect = fitz.Rect(path["rect"])
        # 水平、垂直连线的几何框面积为零，按笔宽扩展后才可参与相交判断。
        radius = max(0.5, (path.get("width") or 0) / 2)
        rects.append(rect + (-radius, -radius, radius, radius))

    bounds = page.rect
    result = []
    for box in rects:
        box &= bounds
        if box.is_empty or box.height > 0.92 * bounds.height:
            continue
        if box.y1 < bounds.height * 0.045 or box.y0 > bounds.height * 0.95:
            continue
        if (
            box.height <= 2
            and box.width > 0.7 * bounds.width
            and (box.y0 < 0.1 * bounds.height or box.y1 > 0.9 * bounds.height)
        ):
            continue
        result.append(box)
    return result


def _is_prose(line: _Line, width: float) -> bool:
    """用整行长度和占栏宽度识别正文、表题及章节标题。"""
    if line.panel:
        return False
    words = len(line.text.split())
    return bool(
        _TABLE.match(line.text)
        or _EVALUATION.match(line.text)
        or _END_EVALUATION.match(line.text)
        or len(line.text) >= 46
        or (line.box.width > 0.28 * width and words >= 6)
        or (words >= 4 and line.text.endswith((".", "?", "!")))
        or re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", line.text)
    )


def _prose_boxes(lines: list[_Line], graphics: list[fitz.Rect], page: fitz.Rect) -> list[fitz.Rect]:
    """图框内的长标注和步骤编号不应截断整幅图。"""
    frames = [g for g in graphics if g.width >= 25 and g.height >= 9]
    barriers = [
        line.box
        for line in lines
        if _TABLE.match(line.text)
        or (_is_prose(line, page.width) and not any(g.contains(line.box) for g in frames))
    ]
    # 表题通常排在上方。用与表顶线对齐的横线隔开紧随其后的图，避免连表一起截入。
    rules = sorted((g for g in graphics if g.width >= 80 and g.height <= 2), key=lambda g: g.y0)
    for line in lines:
        if not _TABLE.match(line.text):
            continue
        top = None
        for rule in rules:
            if rule.y0 < line.box.y1 or rule.x1 < line.box.x0 or rule.x0 > line.box.x1:
                continue
            if top is None:
                if rule.y0 - line.box.y1 > 45:
                    break
                top = rule
            elif abs(rule.x0 - top.x0) < 2 and abs(rule.x1 - top.x1) < 2:
                if rule.y0 - top.y1 > 110:
                    break
                barriers.append(rule)
                top = rule
    return barriers


def _column(
    caption: _Caption,
    others: list[_Caption],
    graphics: list[fitz.Rect],
    page: fitz.Rect,
    above: bool,
    panels: list[_Line],
) -> fitz.Rect:
    """并排图注优先分栏，跨中缝的图注或图元可将搜索范围扩展至通栏。"""
    box = caption.box
    mid = page.width / 2
    left = (box.x0 + box.x1) / 2 < mid
    lane = fitz.Rect(0 if left else mid, 0, mid if left else page.width, page.height)
    for other in others:
        if other is caption or abs(other.box.y0 - box.y0) > 24:
            continue
        if (other.box.x0 + other.box.x1 < 2 * mid) != left:
            return lane
    if box.x0 < mid - 5 and box.x1 > mid + 5:
        return page
    # 子图可能只有坐标轴和散点，没有等高外框。以同排、异号的子标题识别通栏。
    labels = []
    for line in panels:
        gap = box.y0 - line.box.y1 if above else line.box.y0 - box.y1
        if -2 <= gap <= 65 and (match := _PANEL.match(line.text)):
            labels.append((line.box, match[1].lower()))
    for first, a in labels:
        for second, b in labels:
            if a < b and first.x1 < mid < second.x0 and abs(first.y0 - second.y0) <= 16:
                return page
    # 短图注可能靠左对齐。以靠近图注的主图元为参照，查找跨栏连线或并列子图。
    anchors = []
    for graphic in graphics:
        gap = box.y0 - graphic.y1 if above else graphic.y0 - box.y1
        if not -2 <= gap <= 65:
            continue
        if graphic.x0 < mid - 8 and graphic.x1 > mid + 8:
            return page
        if lane.intersects(graphic) and graphic.width >= 30 and graphic.height >= 15:
            anchors.append(graphic)
    if anchors:
        anchor = max(anchors, key=lambda g: g.get_area())
        for graphic in graphics:
            if graphic.y1 < anchor.y0 or graphic.y0 > anchor.y1 or graphic.intersects(box):
                continue
            if graphic.x0 < mid - 8 and graphic.x1 > mid + 8:
                return page
            # 另一栏的单根柱子可能恰好与本栏整图等高，需同时比较宽度。
            if lane.intersects(graphic) or graphic.width < max(30, 0.5 * anchor.width):
                continue
            if abs(graphic.y0 - anchor.y0) <= 16 and abs(graphic.y1 - anchor.y1) <= 16:
                return page
    return lane


def _figure_box(
    caption: _Caption,
    captions: list[_Caption],
    lines: list[_Line],
    graphics: list[fitz.Rect],
    prose: list[fitz.Rect],
    page: fitz.Rect,
    *,
    above: bool,
) -> fitz.Rect | None:
    panels = [line for line in lines if line.panel]
    lane = fitz.Rect(_column(caption, captions, graphics, page, above, panels))
    # 图注到最近正文或另一图注之间才可能是本图，另一栏正文不构成障碍。
    if above:
        lane.y1 = caption.box.y0
    else:
        lane.y0 = caption.box.y1
    barriers = prose + [item.box for item in captions if item is not caption]
    for barrier in barriers:
        if not lane.intersects(barrier) or caption.box.intersects(barrier):
            continue
        if above:
            lane.y0 = max(lane.y0, barrier.y1)
        else:
            lane.y1 = min(lane.y1, barrier.y0)
    if lane.height < 20:
        return None

    # 子标题可连接上下两排相距较远的图元，但标题和表格横竖线本身不能构成图。
    nearby = [line.box for line in panels if lane.contains(line.box)]
    for graphic in graphics:
        clipped = graphic & lane
        if not clipped.is_empty and clipped.height >= graphic.height * 0.9:
            nearby.append(clipped)
    nearby.sort(key=lambda g: -g.y1 if above else g.y0)
    area = fitz.Rect()
    edge = lane.y1 if above else lane.y0
    for graphic in nearby:
        gap = edge - graphic.y1 if above else graphic.y0 - edge
        if gap > (65 if area.is_empty else 38):
            break
        area |= graphic
        edge = area.y0 if above else area.y1
    if area.width < _MIN_WIDTH or area.height < _MIN_HEIGHT:
        return None
    # 上方只有图标或空白时，不能把紧贴下一条图注的图回填给当前图注。
    if not above and lane.y1 - area.y1 <= 65 and any(c.box.y0 == lane.y1 for c in captions):
        return None

    # 以固定范围补足框外图例、倾斜刻度和轴标题，避免沿正文逐行扩张。
    envelope = (area + (-34, -25, 34, 25)) & lane
    for line in lines:
        if not envelope.intersects(line.box) or not lane.contains(line.box):
            continue
        if line.box.y1 < 0.07 * page.height or line.box.y0 > 0.94 * page.height:
            continue
        if not _FIGURE.match(line.text) and not _is_prose(line, page.width):
            area |= line.box
    return (area + (-2, -2, 2, 2)) & lane


def _candidate(
    index: int,
    caption: _Caption,
    box: fitz.Rect,
    lines: list[_Line],
    graphics: list[fitz.Rect],
    page: fitz.Rect,
    evaluation: bool,
) -> _Candidate | None:
    """先按图注、图内标注和图元筛选候选，排序后再渲染。"""
    # 表格的水平线、竖线和页面分隔线不计入有效图元。
    marks = sum(g.width > 2 and g.height > 2 and box.contains(g) for g in graphics)
    if not marks:
        return None
    labels = [line for line in lines if box.contains(line.box)]
    if sum(_is_prose(line, page.width) and line.box.width > 0.75 * box.width for line in labels) >= 3:
        return None
    panels = sum(bool(_PANEL.match(line.text)) for line in labels)
    # 同一坐标轴上应有多个不同的刻度，避免把架构图中的步骤号当成数据系列。
    axes: dict[tuple[str, int], set[str]] = {}
    for line in labels:
        if _TICK.match(line.text):
            for axis, position in (("x", line.box.y1), ("y", line.box.x1)):
                axes.setdefault((axis, round(position / 2)), set()).add(line.text)
    ticks = max(map(len, axes.values()), default=0)
    text = re.sub(r"[-‐‑–—\s]+", " ", _FIGURE.sub("", caption.text)).strip()
    if _TABLE.match(text):
        return None
    chart_type = bool(_CHART.search(text))
    title = text.split(". ", 1)[0]
    metric = bool(_METRIC.search(title))
    concept = bool(_CORE.search(title))
    comparison = bool(_COMPARISON.search(title))
    # 架构图提到性能时仍优先保留。缺少明确图表名称和指标时，至少需两种实验线索。
    if concept:
        chart = chart_type or (metric and (ticks >= 3 or comparison))
    else:
        chart = chart_type or metric or sum((evaluation, comparison, ticks >= 3)) >= 2
    core = caption.number <= 3 and concept and not chart
    # 保留原有范围内图注简短的概念图，扩展范围只收有明确依据的核心图或数据图。
    if not (core or chart or (index < 6 and caption.number <= 3)):
        return None

    # 各项封顶，避免高采样率曲线或单一大幅位图凭笔画数、面积独占名额。
    detail = min(1, marks / 32) + min(1, ticks / 6) + min(1, panels / 3)
    size = min(1, box.get_area() / (0.08 * page.get_area()))
    score = detail + size + (evaluation and chart) + chart_type
    return _Candidate(index, caption, box, chart, (core, chart, score))


def _render(page: fitz.Page, box: fitz.Rect, dpi: int) -> Image.Image | None:
    """按实际墨迹收紧四边，保留少量边距以免细线贴边。"""
    pixmap = page.get_pixmap(dpi=dpi, clip=box, colorspace=fitz.csRGB, alpha=False, annots=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    ink = image.convert("L").point(lambda v: 255 if v < 248 else 0).getbbox()
    if ink is None:
        return None
    margin = max(1, round(dpi / 50))
    x0, y0, x1, y1 = ink
    return image.crop(
        (
            max(0, x0 - margin),
            max(0, y0 - margin),
            min(image.width, x1 + margin),
            min(image.height, y1 + margin),
        )
    )


def extract_figures(pdf_path: Path, *, dpi: int = 220) -> list[ExtractedFigure]:
    """从前十四页的图 1 至 12 中选取至多四张，按图号返回，页码从一开始。"""
    if dpi <= 0:
        raise ValueError("渲染分辨率须为正数")
    candidates = []
    found = {}
    evaluation = False
    with fitz.open(pdf_path) as doc:
        for index in range(min(_MAX_PAGES, len(doc))):
            page = doc[index]
            if page.rotation:
                # 文本和绘图坐标基于未旋转页面，在内存中统一渲染坐标系。
                page.set_rotation(0)
            lines = _text_lines(page)
            # 章节标题可能在无图的前一页，浮动图也可能排在本页标题上方。
            for line in lines:
                if _EVALUATION.match(line.text):
                    evaluation = True
                elif _END_EVALUATION.match(line.text):
                    evaluation = False
            captions = _captions(lines)
            targets = [
                c for c in captions
                if 1 <= c.number <= _MAX_NUMBER and 0.045 <= c.box.y0 / page.rect.height <= 0.95
            ]
            if not targets:
                continue
            graphics = _graphics(page)
            prose = _prose_boxes(lines, graphics, page.rect)
            for caption in targets:
                for above in (True, False):
                    box = _figure_box(caption, captions, lines, graphics, prose, page.rect, above=above)
                    if box is None:
                        continue
                    candidate = _candidate(index, caption, box, lines, graphics, page.rect, evaluation)
                    if candidate:
                        candidates.append(candidate)
                        break

        charts = 0
        for candidate in sorted(candidates, key=lambda item: item.rank, reverse=True):
            caption = candidate.caption
            if caption.number in found or (candidate.chart and charts >= _MAX_CHARTS):
                continue
            page = doc[candidate.page_index]
            image = _render(page, candidate.box, dpi)
            if image is None:
                continue
            # 位图可能含宽白边，按去白边后的实际物理尺寸再次排除小图标。
            width, height = image.width * 72 / dpi, image.height * 72 / dpi
            if width < _MIN_WIDTH or height < _MIN_HEIGHT or not 0.25 <= width / height <= 5.5:
                continue
            fraction = (width / page.rect.width, height / page.rect.height)
            found[caption.number] = ExtractedFigure(
                caption.number, candidate.page_index + 1, caption.text, image, fraction
            )
            charts += int(candidate.chart)
            if len(found) == _MAX_FIGURES:
                break
    return [found[number] for number in sorted(found)]
