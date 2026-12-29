"""从缓存论文的配图区域提取字体和字号，按会议和视觉图式汇总。"""

from __future__ import annotations

import argparse
import json
import logging
import math
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import cached_property
from pathlib import Path

import pymupdf as fitz

from . import extractor
from .build_index import _write_json

_LOG = logging.getLogger(__name__)
_TEXT_FLAGS = fitz.TEXTFLAGS_DICT & ~(fitz.TEXT_PRESERVE_IMAGES | fitz.TEXT_PRESERVE_LIGATURES)
_SIZE_BINS = ("<6", "[6,8)", "[8,10)", "[10,12)", ">=12")
_PDF_ERRORS = (OSError, RuntimeError, ValueError, fitz.mupdf.FzErrorBase)


def strip_subset_prefix(name: str) -> str:
    """只去掉 PDF 子集的六位大写字母前缀，保留字重和斜体后缀。"""
    return re.sub(r"^(?:[A-Z]{6}\+)+", "", name.strip().lstrip("/"))


def normalize_font(name: str, flags: int = 0) -> tuple[str, str]:
    """已知字体名优先于嵌入字体的属性位，同一家族中的不同风格分别识别。"""
    key = re.sub(r"[^a-z0-9]", "", strip_subset_prefix(name).casefold().removeprefix("mwa_"))
    if "math" in key or key.startswith((
        "symbol", "cmsy", "cmmi", "cmex", "cmbsy", "cmmib", "msam", "msbm",
        "txmi", "txsy", "txex", "stix", "wingdings", "zapfdingbats", "dingbats",
        "standardsyml", "fontawesome",
    )):
        return "Math / Symbol", "math"
    if "mono" in key or key.startswith((
        "courier", "consolas", "menlo", "inconsolata", "sourcecode", "firacode",
        "cmtt", "lmtt", "nimbusmon", "lucidaconsole",
    )):
        return "Monospace / Code", "monospace"
    if key.startswith(("helvetica", "arial", "nimbussan", "texgyreheros")):
        return "Helvetica / Arial", "sans-serif"
    if key.startswith(("times", "nimbusrom", "texgyretermes", "newtxtext")):
        return "Times / Nimbus Roman", "serif"
    if key.startswith(("cmss", "lmss", "lmsans", "sfss", "computermodernsans", "latinmodernsans")):
        return "Computer Modern (LaTeX)", "sans-serif"
    if key.startswith((
        "cmr", "cmb", "cmi", "cmti", "cmsl", "cmcsc", "lmr", "sfrm", "computermodern", "latinmodern",
    )):
        return "Computer Modern (LaTeX)", "serif"
    if key.startswith(("linuxlibertine", "linlibertine", "libertinusserif")):
        return "Linux Libertine / Biolinum", "serif"
    if key.startswith(("linuxbiolinum", "linbiolinum", "libertinussans")):
        return "Linux Libertine / Biolinum", "sans-serif"
    if key.startswith(("dejavusans", "matplotlibsans", "bitstreamverasans")):
        return "DejaVu / Matplotlib Sans", "sans-serif"
    if key.startswith(("calibri", "segoeui", "aptos")):
        return "Calibri / Segoe UI", "sans-serif"
    if key.startswith(("liberationsans", "notosans")):
        return "Liberation / Noto Sans", "sans-serif"
    if flags & fitz.TEXT_FONT_MONOSPACED:
        return "Monospace / Code", "monospace"
    if "sans" in key or key.startswith(("dengxian", "mspgothic", "microsoftyahei", "verdana", "tahoma")):
        return "Other", "sans-serif"
    if "serif" in key or key.startswith(("georgia", "cambria", "garamond", "simsun", "stsongti")):
        return "Other", "serif"
    return "Other", "serif" if flags & fitz.TEXT_FONT_SERIFED else "sans-serif"


def _size_stats(sizes: Counter[float]) -> dict:
    """在字符频数表上找中间两个位置，偶数个字符时取两者的均值。"""
    count = sizes.total()
    positions = ((count - 1) // 2, count // 2)
    seen = 0
    middle = 0.0
    for size, weight in sorted(sizes.items()):
        middle += size * sum(seen <= pos < seen + weight for pos in positions)
        seen += weight
        if seen > positions[1]:
            break
    return {"min": round(min(sizes), 2), "median": round(middle / 2, 2), "max": round(max(sizes), 2)}


def _summarize(spans: Iterable[dict]) -> dict:
    """以可见非空白字符加权，主字体按家族合并字重，明细按原名字体保留前四种。"""
    sizes = Counter()
    by_name = defaultdict(Counter)
    names = {}
    families = Counter()
    for span in spans:
        # 忽略透明文字和既不填充也不描边的隐藏文字层。
        if not span.get("alpha", 255) or not span.get("char_flags", 16) & (16 | 32):
            continue
        count = sum(c.isprintable() and not c.isspace() and c != "\ufffd" for c in span["text"])
        size = span["size"]
        if not count or not math.isfinite(size) or size <= 0:
            continue
        name = strip_subset_prefix(span["font"])
        if name not in names:
            names[name] = normalize_font(name, span["flags"])
        families[names[name][0]] += count
        by_name[name][size] += count
        sizes[size] += count

    total = sizes.total()
    if total < 4:
        return {
            "text_layer": "raster_or_outlined", "primary_font": "Raster / Outlined",
            "font_style": "unknown", "fonts": [],
        }

    fonts = []
    for name in sorted(by_name, key=lambda n: -by_name[n].total())[:4]:
        family, style = names[name]
        weights = by_name[name]
        count = weights.total()
        fonts.append({
            "family": family, "raw_name": name, "style": style,
            "share_pct": round(100 * count / total, 2),
            "avg_size_pt": round(sum(s * n for s, n in weights.items()) / count, 2),
            "font_size_pt": _size_stats(weights),
        })
    styles = {style for _, style in names.values()}
    style = styles.pop() if len(styles) == 1 else "mixed"
    return {
        "text_layer": "vector_text", "primary_font": families.most_common(1)[0][0],
        "font_style": "unknown" if style == "math" else style,
        "fonts": fonts, "font_size_pt": _size_stats(sizes),
    }


class _FigurePage:
    """同页的多幅图共用图注、图元和正文边界，坐标与提图器一致。"""

    def __init__(self, doc: fitz.Document, page_number: int):
        if type(page_number) is not int or not 1 <= page_number <= len(doc):
            raise ValueError(f"页码 {page_number} 超出范围 1 至 {len(doc)}")
        self.page = doc[page_number - 1]
        if self.page.rotation:
            self.page.set_rotation(0)
        self.lines = extractor._text_lines(self.page)
        self.captions = extractor._captions(self.lines)

    @cached_property
    def graphics(self) -> list[fitz.Rect]:
        return extractor._graphics(self.page)

    @cached_property
    def prose(self) -> list[fitz.Rect]:
        return extractor._prose_boxes(self.lines, self.graphics, self.page.rect)

    def _exclude_header(self, box: fitz.Rect) -> fitz.Rect:
        """自动框有时会收入页眉的一半。仅当页顶两端同排且与图元分离时排除该行。"""
        width, height = self.page.rect.width, self.page.rect.height
        if box.y0 >= 0.1 * height:
            return box
        top = min((g.y0 for g in self.graphics if g.intersects(box)), default=box.y0)
        header = [line.box for line in self.lines if box.y0 <= line.box.y1 < min(top - 3, 0.1 * height)]
        for left in header:
            if left.x0 > 0.15 * width or left.x1 > width / 2:
                continue
            for right in header:
                if right.x1 < 0.85 * width or right.x0 < width / 2:
                    continue
                if abs(left.y1 - right.y1) < 2 and right.x0 - left.x1 > 0.2 * width:
                    box.y0 = max(left.y1, right.y1)
                    return box
        return box

    def locate(self, figure_number: int | None) -> fitz.Rect:
        if type(figure_number) is not int or figure_number < 1:
            raise ValueError("未指定配图区域时须提供正整数图号")
        for caption in self.captions:
            if caption.number != figure_number:
                continue
            # 已知目标图号，无需再次执行提图器对题材、名额和排名的筛选。
            for above in (True, False):
                box = extractor._figure_box(
                    caption, self.captions, self.lines, self.graphics, self.prose,
                    self.page.rect, above=above,
                )
                if box is not None:
                    return self._exclude_header(box)
        raise ValueError(f"无法定位图 {figure_number}")

    def analyze(self, bbox: fitz.Rect | tuple | list | None, figure_number: int | None) -> dict:
        if bbox is None:
            box = self.locate(figure_number)
        else:
            if not isinstance(bbox, (fitz.Rect, tuple, list)) or len(bbox) != 4 or not all(
                isinstance(x, (int, float)) and math.isfinite(x) for x in bbox
            ):
                raise ValueError("配图区域需要四个有限的坐标值")
            box = fitz.Rect(bbox) & self.page.rect
            if box.is_empty:
                raise ValueError("配图区域为空或在页面之外")
        blocks = self.page.get_text("dict", clip=box, flags=_TEXT_FLAGS)["blocks"]

        # 手工框可能包含图注，裁剪边缘也可能带入相邻行的一部分。
        def inside(span: dict) -> bool:
            rect = fitz.Rect(span["bbox"])
            center = (rect.tl + rect.br) / 2
            return center in box and not any(center in c.box for c in self.captions)

        return _summarize(
            span for block in blocks for line in block.get("lines", [])
            for span in line["spans"] if inside(span)
        )


def analyze_figure_fonts(
    pdf_path: str | Path, page_number: int, bbox: fitz.Rect | tuple | list | None = None,
    *, figure_number: int | None = None,
) -> dict:
    """分析从 1 开始的指定页。区域用未旋转页面的点坐标，省略时按图号定位。"""
    with fitz.open(pdf_path) as doc:
        return _FigurePage(doc, page_number).analyze(bbox, figure_number)


def _group_stats(figures: list[dict]) -> dict:
    """矢量文字占比以成功分析的图为分母，字体排行和字号区间每幅矢量文字图计一次。"""
    families = Counter()
    sizes = dict.fromkeys(_SIZE_BINS, 0)
    raster = 0
    for figure in figures:
        info = figure.get("font_info")
        if not info:
            continue
        if info["text_layer"] == "vector_text":
            families[info["primary_font"]] += 1
            index = bisect_right((6, 8, 10, 12), info["font_size_pt"]["median"])
            sizes[_SIZE_BINS[index]] += 1
        elif info["text_layer"] == "raster_or_outlined":
            raster += 1
    vector = families.total()
    analyzed = vector + raster
    return {
        "total_figures": len(figures),
        "analyzed_figures": analyzed,
        "skipped_figures": len(figures) - analyzed,
        "vector_text_count": vector,
        "raster_or_outlined_count": raster,
        "vector_text_pct": round(100 * vector / analyzed, 2) if analyzed else None,
        "top_fonts": [
            {"family": family, "count": count, "share_pct": round(100 * count / vector, 2)}
            for family, count in families.most_common()
        ],
        "median_size_distribution_pt": sizes,
    }


def aggregate_font_stats(figures: list[dict]) -> dict:
    """按索引中的会议标识和视觉图式分组，无分析结果的记录只计入总数和跳过数。"""
    stats = _group_stats(figures)
    for field in ("venue", "visual_pattern"):
        groups = defaultdict(list)
        for figure in figures:
            groups[figure.get(field) or "unknown"].append(figure)
        stats[f"by_{field}"] = {key: _group_stats(group) for key, group in groups.items()}
    return stats


def _analyze_cached(figures: list[dict], cache_dir: Path) -> None:
    """每篇论文只打开一次。缺失缓存、页码错误或定位失败均不推断文字层。"""
    papers = defaultdict(lambda: defaultdict(list))
    for figure in figures:
        paper_id = figure.get("paper_id")
        number = figure.get("page_number")
        if not isinstance(paper_id, str) or not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+', paper_id):
            _LOG.warning("论文标识无效，已跳过 %r", paper_id)
            continue
        if type(number) is not int:
            _LOG.warning("%s 页码无效，已跳过 %r", paper_id, number)
            continue
        papers[paper_id][number].append(figure)

    for paper_id, pages in papers.items():
        try:
            with fitz.open(cache_dir / f"{paper_id}.pdf") as doc:
                for number, group in pages.items():
                    try:
                        page = _FigurePage(doc, number)
                    except _PDF_ERRORS as exc:
                        _LOG.warning("%s 第 %d 页无法解析，已跳过，原因是 %s", paper_id, number, exc)
                        continue
                    for figure in group:
                        target = figure.get("figure_number")
                        try:
                            figure["font_info"] = page.analyze(figure.get("bbox"), target)
                        except _PDF_ERRORS as exc:
                            _LOG.warning("%s 第 %d 页图 %s 已跳过，原因是 %s", paper_id, number, target, exc)
        except _PDF_ERRORS as exc:
            _LOG.warning("%s 无法读取缓存，已跳过，原因是 %s", paper_id, exc)


def build_font_stats(
    figures_path: Path, out_stats: Path, *, cache_dir: Path = extractor.DEFAULT_CACHE,
    in_place: bool = False,
) -> dict:
    """仅回填本次成功的记录，保留索引元数据、扩展字段及失败记录的历史结果。"""
    if figures_path.resolve() == out_stats.resolve():
        raise ValueError("统计输出和配图索引须使用不同路径")
    original = figures_path.read_bytes()
    data = json.loads(original)
    figures = data.get("figures") if isinstance(data, dict) else data
    if not isinstance(figures, list) or not all(isinstance(f, dict) for f in figures):
        raise ValueError("配图索引须为数组或包含 figures 数组的对象")

    # 分开保存本轮结果，避免把缓存缺失时的旧值计入本轮统计。
    current = [dict(figure, font_info=None) for figure in figures]
    _analyze_cached(current, cache_dir)
    stats = aggregate_font_stats(current)
    if in_place and stats["analyzed_figures"]:
        for figure, result in zip(figures, current, strict=True):
            if result["font_info"] is not None:
                figure["font_info"] = result["font_info"]
        content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
        if figures_path.read_bytes() != original:
            raise ValueError("分析期间配图索引已被修改，已取消回填")
        _write_json(figures_path, content)
    _write_json(out_stats, json.dumps(stats, ensure_ascii=False, indent=2))
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figures", type=Path, default=Path("data/figures.json"), help="配图索引")
    parser.add_argument("--cache-dir", type=Path, default=extractor.DEFAULT_CACHE, help="论文缓存目录")
    parser.add_argument("--out-stats", type=Path, default=Path("data/font_stats.json"), help="统计输出路径")
    parser.add_argument("--in-place", action="store_true", help="将字体信息原子回填到配图索引")
    args = parser.parse_args(argv)
    try:
        stats = build_font_stats(
            args.figures, args.out_stats, cache_dir=args.cache_dir, in_place=args.in_place,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        f"共 {stats['total_figures']} 张图，含矢量文字 {stats['vector_text_count']} 张，"
        f"位图或转曲 {stats['raster_or_outlined_count']} 张，跳过 {stats['skipped_figures']} 张，"
        f"统计已写入 {args.out_stats}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
