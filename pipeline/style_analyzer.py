"""只读配图索引和缓存论文，分图式统计前景配色与矢量描边。"""

from __future__ import annotations

import argparse
import colorsys
import json
import logging
import math
import os
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import accumulate, combinations
from pathlib import Path
from typing import get_args

import pymupdf as fitz

from .build_index import _write_json
from .curator import _hue_group
from .extractor import DEFAULT_CACHE
from .font_analyzer import _FigurePage, _PDF_ERRORS
from .models import VisualPattern

_LOG = logging.getLogger(__name__)
_WORKERS = min(4, os.cpu_count() or 1)
_HUES = {
    "blue": ("学术蓝", "Academic Blue"),
    "teal": ("钢青", "Steel Teal"),
    "orange": ("琥珀橙", "Amber Orange"),
    "red": ("警示红", "Crimson Red"),
    "green": ("学术绿", "Forest Green"),
    "purple": ("学术紫", "Violet Purple"),
    "yellow": ("暖黄", "Gold Yellow"),
    "neutral": ("中性灰", "Neutral Gray"),
}
_ORDER = {hue: i for i, hue in enumerate(_HUES)}
_GRAYS = {
    "charcoal": ("炭灰", "Charcoal Gray"),
    "slate": ("中性灰", "Slate Gray"),
    "light_gray": ("浅灰", "Light Gray"),
}
_WIDTH_BUCKETS = (
    ("hairline", "细线 (<0.6pt)", "Hairline (<0.6pt)"),
    ("standard", "标准线 (0.6-1.2pt)", "Standard (0.6-1.2pt)"),
    ("medium", "加粗线 (1.2-2.0pt)", "Medium (1.2-2.0pt)"),
    ("heavy", "粗线 (>2.0pt)", "Heavy (>2.0pt)"),
)


def _pct(count: int, total: int) -> float:
    return round(100 * count / total, 2) if total else 0.0


def _color_bucket(code: str) -> str | None:
    """沿用索引的色相边界，橙黄分开，中性色按感知亮度分三档。"""
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", code):
        raise ValueError(f"无效的调色板颜色 {code!r}")
    r, g, b = bytes.fromhex(code[1:])
    peak = max(r, g, b)
    # 近白要求明度至少 240/255 且饱和度严格小于 8%，用整数比较保留边界色。
    if peak == 0 or (peak >= 240 and 100 * (peak - min(r, g, b)) < 8 * peak):
        return None
    group = _hue_group((r, g, b))
    if group == "neutral":
        lightness = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
        if lightness < 0.35:
            return "charcoal"
        return "slate" if lightness < 0.70 else "light_gray"
    if group == "amber":
        hue = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)[0]
        return "orange" if hue * 360 < 43 else "yellow"
    return group


def _representative(frequencies: Counter[str]) -> str:
    """优先选出现图数最多的原色。同频时选每通道量化为 16 级后近色支持最多的原色。"""
    clusters = Counter()
    for code, count in frequencies.items():
        # 取红绿蓝三通道各自十六进制的高位，避免构造原图中不存在的新色值。
        clusters[code[1::2]] += count
    return min(frequencies, key=lambda c: (-frequencies[c], -clusters[c[1::2]], c))


def _color_stats(figures: list[dict]) -> dict:
    """单色按图去重，面积沿用索引的前景占比。每幅图至多贡献一个双色和一个三色方案。"""
    color_count = safe_count = 0
    hits, ratios = Counter(), Counter()
    samples = defaultdict(Counter)
    combos, safe_combos = Counter(), Counter()
    combo_samples = defaultdict(Counter)
    for figure in figures:
        safe = figure["colorblind_safe"]
        if type(safe) is not bool:
            raise ValueError("色盲初筛结果须为布尔值")
        safe_count += safe
        palette = Counter()
        for color in figure["palette"]:
            ratio = color["ratio"]
            if not 0 <= ratio <= 1:
                raise ValueError(f"调色板占比超出范围 {ratio!r}")
            if ratio:
                palette[color["hex"].upper()] += ratio

        buckets, shares = Counter(), Counter()
        hue_codes = defaultdict(list)
        for code, ratio in palette.items():
            bucket = _color_bucket(code)
            if bucket is None:
                continue
            color_count += 1
            samples[bucket][code] += 1
            buckets[bucket] += ratio
            hue = "neutral" if bucket in _GRAYS else bucket
            shares[hue] += ratio
            hue_codes[hue].append(code)
        hits.update(buckets.keys())
        ratios.update(buckets)

        # 先合并同色系的面积，再选主色。固定组合顺序，使蓝橙与橙蓝只计作一种。
        ranked = sorted(shares, key=lambda h: (-shares[h], _ORDER[h]))
        for size in (2, 3):
            if len(ranked) < size:
                break
            combo = tuple(sorted(ranked[:size], key=_ORDER.get))
            combos[combo] += 1
            safe_combos[combo] += safe
            for hue in combo:
                combo_samples[combo, hue].update(hue_codes[hue])

    n = len(figures)
    top_colors = []
    for bucket in sorted(hits, key=lambda b: (-hits[b], b))[:10]:
        zh, en = _GRAYS[bucket] if bucket in _GRAYS else _HUES[bucket]
        top_colors.append({
            "hex": _representative(samples[bucket]), "name_zh": zh, "name_en": en,
            "hue_group": "neutral" if bucket in _GRAYS else bucket,
            "figure_count": hits[bucket], "figure_share_pct": _pct(hits[bucket], n),
            "avg_ratio": round(ratios[bucket] / hits[bucket], 4),
        })
    top_combos = []
    for combo in sorted(combos, key=lambda c: (-combos[c], c))[:8]:
        # 代表色仅从命中该组合的配图中选取，初筛结果也是这些图的原始标注。
        top_combos.append({
            "combo_id": "+".join(combo),
            "label_zh": " + ".join(_HUES[h][0] for h in combo),
            "label_en": " + ".join(_HUES[h][1] for h in combo),
            "hexes": [_representative(combo_samples[combo, h]) for h in combo],
            "count": combos[combo], "share_pct": _pct(combos[combo], n),
            "colorblind_safe_rate": _pct(safe_combos[combo], combos[combo]),
        })
    return {
        "avg_colors_per_figure": round(color_count / n, 2) if n else 0.0,
        "colorblind_safe_pct": _pct(safe_count, n),
        "top_colors": top_colors, "top_combos": top_combos,
    }


@dataclass
class _Strokes:
    """一幅图的原始线宽频数和虚线条数，零条描边也保留。"""

    widths: Counter[float] = field(default_factory=Counter)
    dashed: int = 0


def _box(page: _FigurePage, number: int | None, bbox: list | None) -> fitz.Rect:
    """优先使用显式的未旋转坐标，否则复用字体分析器的图注定位与页眉排除逻辑。"""
    if bbox is None:
        return page.locate(number)
    if not isinstance(bbox, (fitz.Rect, tuple, list)) or len(bbox) != 4 or not all(
        isinstance(x, (int, float)) and math.isfinite(x) for x in bbox
    ):
        raise ValueError("配图区域需要四个有限坐标")
    box = fitz.Rect(bbox) & page.page.rect
    if box.is_empty:
        raise ValueError("配图区域为空或在页面之外")
    return box


def _page_boxes(page: _FigurePage, targets: list[tuple]) -> dict[int, fitz.Rect]:
    """左右图注高度错开时，提图器可能把较矮的一幅误判为通栏，导致同一路径归入两图。"""
    boxes = {i: _box(page, number, bbox) for i, number, bbox in targets}
    if len(boxes) < 2:
        return boxes
    captions = {caption.number: caption.box for caption in page.captions}
    automatic = [(i, captions[number]) for i, number, bbox in targets if bbox is None]
    mid = page.page.rect.width / 2
    # 仅在两个自动框相交且图注明确分属左右栏时裁回各栏，保留手工框及真正的通栏图。
    for (i, left), (j, right) in combinations(sorted(automatic, key=lambda item: item[1].x0), 2):
        if left.x1 <= mid <= right.x0 and boxes[i].intersects(boxes[j]):
            boxes[i].x1 = min(boxes[i].x1, mid)
            boxes[j].x0 = max(boxes[j].x0, mid)
    return boxes


def _page_strokes(page: _FigurePage, targets: list[tuple]) -> dict[int, _Strokes]:
    """每页只读一次绘图路径，按几何框中心归图，保留零面积的水平线和垂直线。"""
    boxes = _page_boxes(page, targets)
    results = {i: _Strokes() for i in boxes}
    for path in page.page.get_drawings():
        width = path.get("width")
        if path.get("color") is None or width is None or not 0.05 <= width <= 12.0:
            continue
        # 消除单精度回读的边界误差，例如 1.2 pt 可能读成 1.20000004768。
        width = round(width, 6)
        rect = path["rect"]
        x, y = (rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2
        dashes = (path.get("dashes") or "").strip()
        dashed = bool(dashes and not re.match(r"\[\s*\]", dashes))
        for i, box in boxes.items():
            if box.x0 <= x <= box.x1 and box.y0 <= y <= box.y1:
                results[i].widths[width] += 1
                results[i].dashed += dashed
    return results


def _paper_strokes(job: tuple[Path, dict]) -> dict[int, _Strokes]:
    """子进程按论文打开缓存，定位或读取失败时中止，避免把失败的图误记为无描边。"""
    path, pages = job
    results = {}
    location = str(path)
    try:
        with fitz.open(path) as doc:
            for number, targets in pages.items():
                location = f"{path} 第 {number} 页"
                results.update(_page_strokes(_FigurePage(doc, number), targets))
    except _PDF_ERRORS as exc:
        raise ValueError(f"{location} 分析失败，原因是 {exc}") from exc
    return results


def _analyze_cached(figures: list[dict], cache_dir: Path, workers: int) -> dict[int, _Strokes]:
    """只传递定位所需的字段，避免跨进程复制论文元数据和调色板。"""
    papers = defaultdict(lambda: defaultdict(list))
    for i, figure in enumerate(figures):
        paper = figure["paper_id"]
        if not isinstance(paper, str) or not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+', paper):
            raise ValueError(f"论文标识无效 {paper!r}")
        papers[paper][figure["page_number"]].append((i, figure.get("figure_number"), figure.get("bbox")))
    jobs = [(cache_dir / f"{paper}.pdf", dict(pages)) for paper, pages in papers.items()]
    results = {}
    if workers == 1 or len(jobs) <= 1:
        for job in jobs:
            results.update(_paper_strokes(job))
    else:
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
            for i, result in enumerate(pool.map(_paper_strokes, jobs), 1):
                results.update(result)
                if i % 200 == 0 or i == len(jobs):
                    _LOG.info("已分析 %d/%d 篇论文，%d 张配图", i, len(jobs), len(results))
    return results


def _stroke_stats(figures: list[_Strokes]) -> dict:
    """以路径数加权计算线宽；含虚线的图只在有有效矢量描边的图中计算占比。"""
    widths = Counter()
    vector = dashed_figures = dashed_strokes = 0
    for figure in figures:
        widths.update(figure.widths)
        vector += bool(figure.widths)
        dashed_figures += bool(figure.dashed)
        dashed_strokes += figure.dashed

    total = widths.total()
    values = sorted(widths)
    cumulative = list(accumulate(widths[v] for v in values))

    def percentile(q: float) -> float | None:
        # 在频数表中查找相邻顺序统计量，等价于对所有原始线宽做线性插值。
        if not total:
            return None
        pos = (total - 1) * q
        lo = values[bisect_right(cumulative, math.floor(pos))]
        hi = values[bisect_right(cumulative, math.ceil(pos))]
        return round(lo + (hi - lo) * (pos - math.floor(pos)), 2)

    counts = [0] * len(_WIDTH_BUCKETS)
    for width, count in widths.items():
        # 0.6 归标准线，1.2 和 2.0 均归加粗线。
        index = bisect_right((0.6, 1.2), width) if width <= 2.0 else 3
        counts[index] += count
    return {
        "vector_stroke_figures": vector, "vector_stroke_pct": _pct(vector, len(figures)),
        "total_strokes_analyzed": total,
        "p25_pt": percentile(0.25), "median_pt": percentile(0.5), "p75_pt": percentile(0.75),
        "mean_pt": round(math.fsum(w * n for w, n in widths.items()) / total, 2) if total else None,
        "dashed_figure_pct": _pct(dashed_figures, vector),
        "dashed_stroke_pct": _pct(dashed_strokes, total),
        "width_buckets": [
            {"key": key, "label_zh": zh, "label_en": en, "count": count, "share_pct": _pct(count, total)}
            for (key, zh, en), count in zip(_WIDTH_BUCKETS, counts, strict=True)
        ],
    }


def build_style_stats(
    figures_path: Path, output: Path, *, cache_dir: Path = DEFAULT_CACHE, workers: int = _WORKERS,
) -> dict:
    """按相同口径汇总全库和各图式，全部定位成功才原子替换统计文件。"""
    if figures_path.resolve() == output.resolve():
        raise ValueError("统计输出和配图索引须使用不同路径")
    if workers < 1:
        raise ValueError("进程数须为正整数")
    data = json.loads(figures_path.read_bytes())
    figures = data.get("figures") if isinstance(data, dict) else data
    if not isinstance(figures, list) or not all(isinstance(f, dict) for f in figures):
        raise ValueError("配图索引须为数组或包含 figures 数组的对象")
    if isinstance(data, dict) and data.get("total_figures", len(figures)) != len(figures):
        raise ValueError("配图总数与索引记录数不符")
    groups = {pattern: [] for pattern in get_args(VisualPattern)}
    for i, figure in enumerate(figures):
        pattern = figure["visual_pattern"]
        if pattern not in groups:
            raise ValueError(f"未知的视觉图式 {pattern!r}")
        groups[pattern].append(i)
    strokes = _analyze_cached(figures, cache_dir, workers)

    def summarize(indices: list[int] | range) -> dict:
        return {
            "figure_count": len(indices),
            **_color_stats([figures[i] for i in indices]),
            "strokes": _stroke_stats([strokes[i] for i in indices]),
        }

    stats = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_figures": len(figures),
        "overall": summarize(range(len(figures))),
        "by_visual_pattern": {name: summarize(indices) for name, indices in groups.items()},
    }
    _write_json(output, json.dumps(stats, ensure_ascii=False, indent=2, allow_nan=False))
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figures", type=Path, default=Path("data/figures.json"), help="配图索引")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="论文缓存目录")
    parser.add_argument("--output", type=Path, default=Path("data/style_stats.json"), help="统计输出路径")
    parser.add_argument("--workers", type=int, default=_WORKERS, help="并行解析论文的进程数")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        stats = build_style_stats(args.figures, args.output, cache_dir=args.cache_dir, workers=args.workers)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    strokes = stats["overall"]["strokes"]
    print(
        f"共 {stats['total_figures']} 张图，含矢量描边 {strokes['vector_stroke_figures']} 张，"
        f"有效路径 {strokes['total_strokes_analyzed']} 条，统计已写入 {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
