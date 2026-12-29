"""从论文元数据生成画廊索引、分类统计和两种尺寸的 WebP 图片。"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from itertools import batched, pairwise
from math import isclose
from pathlib import Path
from tempfile import NamedTemporaryFile

import pymupdf as fitz
from PIL import Image
from pydantic import ValidationError

from .chart_style import analyze_chart_style
from .curator import FigureDeduplicator, curate_figure, trim_running_header
from .extractor import DEFAULT_CACHE, ExtractedFigure, download_pdfs, extract_figures
from .models import PAPER_TIER_CATALOG, FigureRecord, GalleryIndex, PaperRecord

_LOG = logging.getLogger(__name__)


def _read_papers(path: Path, limit: int | None) -> list[PaperRecord]:
    """按首次出现的记录去重，有限额时按荣誉等级稳定排序，保留所有获奖论文。"""
    papers: dict[str, PaperRecord] = {}
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                paper = PaperRecord.model_validate_json(line)
            except ValidationError as exc:
                raise ValueError(f"{path} 第 {number} 行论文元数据无效，{exc}") from exc
            papers.setdefault(paper.paper_id, paper)
    if limit is None:
        return list(papers.values())

    # 文件末尾也可能有获奖论文，须在完整读取后、下载前确定入选名单。
    ranked = sorted(papers.values(), key=lambda paper: PAPER_TIER_CATALOG[paper.paper_tier]["rank"])
    awarded = sum(paper.paper_tier in {"best_paper", "honorable_mention"} for paper in ranked)
    return ranked[:max(limit, awarded)]


def _has_chart_scale(page: fitz.Page, area: fitz.Rect) -> bool:
    """查找带单位的频谱图和等距递变的轴刻度，排除流程步骤和代码行号。"""
    groups = defaultdict(list)
    percentages = defaultdict(list)
    words = page.get_text("words", clip=area)
    labels = {word[4].lower() for word in words}
    if "spectrogram" in labels and ("frequency" in labels or "time" in labels):
        return True
    for x0, y0, x1, y1, label, *_ in words:
        if not re.fullmatch(r"[−+-]?\d+(?:,\d{3})*(?:\.\d+)?%?", label):
            continue
        value = float(label.replace(",", "").replace("−", "-").rstrip("%"))
        groups["x", round(y1 / 2)].append(((x0 + x1) / 2, value))
        groups["y", round(x1 / 2)].append(((y0 + y1) / 2, value))
        if label.endswith("%"):
            percentages[round(y1 / 2)].append(((x0 + x1) / 2, value))
    # 百分比轴可能只标出几个关键点，刻度间隔可变，但单位长度应一致。
    for row in percentages.values():
        if len(row) < 3:
            continue
        row.sort()
        (x0, v0), (x1, v1), (x2, v2) = row[:3]
        if v0 < v1 < v2 and x0 < x1 < x2 and isclose(
            (x1 - x0) / (v1 - v0), (x2 - x1) / (v2 - v1), rel_tol=0.15
        ):
            return True
    for (axis, _), marks in groups.items():
        if len(marks) < 3:
            continue
        marks.sort()
        gap = marks[1][0] - marks[0][0]
        step = marks[1][1] - marks[0][1]
        if len(marks) == 3 and not (axis == "y" and -1 < step < 0):
            continue
        # 纵轴从上向下递减，横轴从零或负数递增。纯正整数递增也可能只是编号。
        if gap < 3 or (axis == "y" and step >= 0) or (axis == "x" and (step <= 0 or marks[0][1] > 0)):
            continue
        if all(
            isclose(v2 - v1, step, abs_tol=1e-8) and isclose(p2 - p1, gap, rel_tol=0.2, abs_tol=2)
            for (p1, v1), (p2, v2) in pairwise(marks)
        ):
            return True
    return False


def _refine_crop(page: fitz.Page, crop: ExtractedFigure, dpi: int) -> bool:
    """对照原页恢复分行图注、排除相邻栏的代码清单，并读取刻度证据。"""
    if page.rotation:
        page.set_rotation(0)
    flags = fitz.TEXTFLAGS_BLOCKS & ~fitz.TEXT_PRESERVE_LIGATURES
    blocks = page.get_text("blocks", flags=flags)
    marker = re.compile(rf"^fig(?:ure)?\.?\s*{crop.figure_number}\s*[:.：–—-](?!\d)", re.I)
    for x0, y0, x1, _, text, *_ in blocks:
        if not marker.match(text):
            continue
        # 有些排版将图号和首句放在同一基线的不同文本行，首句不在图号正下方。
        lines = text.strip().splitlines()
        if len(lines) > 1 and marker.fullmatch(lines[0].strip()):
            caption = " ".join(line.strip() for line in lines)
            tail = marker.sub("", crop.caption).strip()
            body = marker.sub("", caption)
            if caption.endswith(tail) and not re.search(r"\bfig(?:ure)?\.?\s*\d+[:.]", body, re.I):
                crop.caption = caption
        width, height = (value * 72 / dpi for value in crop.image.size)
        center = (x0 + x1) / 2
        area = fitz.Rect(center - width / 2, y0 - height - 8, center + width / 2, y0)
        table_above = False
        for left, top, right, bottom, label, *_ in blocks:
            if label.lower().startswith("table ") and left < center < right and abs(bottom - area.y0) < 30:
                table_above = True
            if not (label.lower().startswith("listing ") and abs(top - y0) < 32):
                continue
            # 清单行号可能伸入两份标题的中缝，保留左图直至右侧行号前的留白。
            if 0 <= left - x1 < 15 and abs(right - x0 - width) < 8:
                split = round((x1 - x0) * dpi / 72)
                crop.image = crop.image.crop((0, 0, split, crop.image.height))
                area.x0, area.x1 = x0, x1
        crop.image = trim_running_header(crop.image, table_above=table_above)
        crop.page_fraction = (
            crop.image.width * 72 / dpi / page.rect.width,
            crop.image.height * 72 / dpi / page.rect.height,
        )
        area.y0 = y0 - crop.image.height * 72 / dpi - 24
        return _has_chart_scale(page, area)
    return False


def _extract_paper(paper: PaperRecord, path: Path, dpi: int) -> list[tuple[ExtractedFigure, dict]]:
    """在同一个进程内完成单篇文档的解析、裁切和筛选。"""
    try:
        crops = extract_figures(path, dpi=dpi)
        if not crops:
            return []
        with fitz.open(path) as doc:
            ticks = [_refine_crop(doc[crop.page_number - 1], crop, dpi) for crop in crops]
    except (OSError, RuntimeError, ValueError) as exc:
        _LOG.warning("%s 无法解析，已跳过该论文，原因是 %s", paper.paper_id, exc)
        return []
    results = []
    for crop, has_ticks in zip(crops, ticks, strict=True):
        fields = curate_figure(
            paper, crop.caption, crop.image,
            page_fraction=crop.page_fraction,
            figure_number=crop.figure_number,
            page_number=crop.page_number,
            has_ticks=has_ticks,
        )
        if fields is not None:
            results.append((crop, fields))
    return results


def _extract_batch(
    papers: list[PaperRecord], paths: list[Path | None], dpi: int, concurrency: int
) -> Iterator[tuple[PaperRecord, list[tuple[ExtractedFigure, dict]]]]:
    """独立进程各自打开文档，按输入顺序返回结果，限制同时驻留内存的原图数量。"""
    jobs = [(p, path) for p, path in zip(papers, paths, strict=True) if path is not None]
    workers = min(4, concurrency, os.cpu_count() or 1)
    if len(jobs) < 12 or workers == 1:
        for paper, path in jobs:
            yield paper, _extract_paper(paper, path, dpi)
        return
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for batch in batched(jobs, 2 * workers):
            tasks = [(paper, pool.submit(_extract_paper, paper, path, dpi)) for paper, path in batch]
            for paper, task in tasks:
                yield paper, task.result()


def _write_webp(image: Image.Image, path: Path, max_width: int) -> tuple[int, int]:
    """按宽度等比缩小，保留小图原始分辨率，返回实际导出尺寸。"""
    if image.width > max_width:
        height = round(image.height * max_width / image.width)
        image = image.resize((max_width, height), Image.Resampling.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="WEBP", quality=84 if max_width <= 640 else 88, method=4)
    return image.size


def _write_json(path: Path, content: str) -> None:
    """在同一目录写完再替换，避免画廊读取不完整的 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        partial = Path(temp.name)
    try:
        partial.write_text(content + "\n", encoding="utf-8")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def _stats(index: GalleryIndex) -> dict:
    """只统计通过过滤和去重的插图，每张图只计入其主分类。"""
    return {
        "generated_at": index.generated_at,
        "total_figures": index.total_figures,
        "total_papers": index.total_papers,
        "by_paper_tier": Counter(item.paper_tier for item in index.figures),
        "by_venue_tier": Counter(item.venue_tier for item in index.figures),
        "by_venue": Counter(item.venue for item in index.figures),
        "by_year": Counter(str(item.year) for item in index.figures),
        "by_category": Counter(item.category for item in index.figures),
        "by_visual_pattern": Counter(item.visual_pattern for item in index.figures),
    }


def build_index(
    input_path: Path,
    output: Path,
    thumbs_dir: Path,
    *,
    max_papers: int | None = None,
    previews_dir: Path | None = None,
    cache_dir: Path = DEFAULT_CACHE,
    concurrency: int = 6,
    dpi: int = 220,
) -> GalleryIndex:
    """构建静态画廊，图片路径相对于索引和资源目录的共同根目录。"""
    if max_papers is not None and max_papers < 0:
        raise ValueError("论文数上限不能为负数")
    if dpi <= 0:
        raise ValueError("渲染分辨率须为正数")
    output = output.resolve()
    thumbs_dir = thumbs_dir.resolve()
    # 复用已有站点的嵌套预览目录，首次构建仍沿用原有的同级目录约定。
    if previews_dir is None:
        nested = thumbs_dir / "previews"
        previews_dir = nested if nested.is_dir() else thumbs_dir.with_name("previews")
    previews_dir = previews_dir.resolve()
    if thumbs_dir == previews_dir or output.name.lower() == "stats.json":
        raise ValueError("请为缩略图、预览图和两份索引指定不同的输出路径")
    root = Path(os.path.commonpath([output.parent, thumbs_dir, previews_dir]))
    papers = _read_papers(input_path, max_papers)
    paths = asyncio.run(download_pdfs(papers, cache_dir=cache_dir, concurrency=concurrency))
    figures = []
    seen = FigureDeduplicator()

    # 仅由主进程按输入顺序判重、写图片，保证并行和串行构建的选择一致。
    for paper, crops in _extract_batch(papers, paths, dpi, concurrency):
        # 分级已随清洗字段传入，避免重复展开同名参数。
        metadata = paper.model_dump(include=FigureRecord.model_fields.keys() - {"paper_tier", "venue_tier"})
        # 离线输入可以是本地文件，站点索引不应暴露本机路径。
        if paper.pdf_url and not paper.pdf_url.lower().startswith(("http://", "https://")):
            metadata["pdf_url"] = None
        for crop, fields in crops:
            image = crop.image
            if seen.is_duplicate(fields["dhash"], image.width / image.height):
                continue
            figure_id = f"{paper.paper_id}-fig{crop.figure_number}"
            relative = Path(paper.venue) / str(paper.year) / f"{figure_id}.webp"
            thumb = thumbs_dir / relative
            preview = previews_dir / relative
            _write_webp(image, thumb, 640)
            width, height = _write_webp(image, preview, 1600)
            # 使用实际导出的预览图，保证新建索引与离线回填的像素输入一致。
            chart_style = None
            if fields["visual_pattern"] == "data_chart":
                chart_style = analyze_chart_style(
                    caption=crop.caption, tags=fields.get("tags", []),
                    aspect_ratio=width / height, image=preview,
                )
            figures.append(
                FigureRecord(
                    **metadata,
                    **fields,
                    figure_id=figure_id,
                    figure_number=crop.figure_number,
                    page_number=crop.page_number,
                    caption=crop.caption,
                    chart_style=chart_style,
                    aspect_ratio=width / height,
                    width=width,
                    height=height,
                    thumb_path=thumb.relative_to(root).as_posix(),
                    preview_path=preview.relative_to(root).as_posix(),
                )
            )

    index = GalleryIndex(
        figures=figures,
        total_figures=len(figures),
        total_papers=len({item.paper_id for item in figures}),
    )
    _write_json(output, index.model_dump_json(indent=2))
    _write_json(output.with_name("stats.json"), json.dumps(_stats(index), ensure_ascii=False, indent=2))
    return index


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/papers.jsonl"), help="论文元数据文件")
    parser.add_argument("--output", type=Path, default=Path("data/figures.json"), help="画廊索引文件")
    parser.add_argument("--thumbs-dir", type=Path, default=Path("assets/thumbs"), help="缩略图目录")
    parser.add_argument("--previews-dir", type=Path, help="预览图目录，优先复用缩略图下已有的 previews，否则使用同级目录")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="论文缓存目录")
    parser.add_argument("--max-papers", type=int, help="按分级优先处理的论文数，获奖论文超出限额时全部保留，默认不限")
    parser.add_argument("--concurrency", type=int, default=6, help="最大并发下载数，解析进程另设上限 4")
    parser.add_argument("--dpi", type=int, default=220, help="原图渲染分辨率")
    args = parser.parse_args(argv)
    try:
        index = build_index(
            args.input,
            args.output,
            args.thumbs_dir,
            previews_dir=args.previews_dir,
            max_papers=args.max_papers,
            cache_dir=args.cache_dir,
            concurrency=args.concurrency,
            dpi=args.dpi,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"已收录 {index.total_papers} 篇论文的 {index.total_figures} 张配图，索引已写入 {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
