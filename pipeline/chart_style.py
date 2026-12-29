"""离线测量论文图表样式，支持原地回填画廊索引。"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image

from .models import ChartStyle, ChartSubtype


def _runs(bits: np.ndarray, gap: int = 0) -> list[tuple[int, int]]:
    """返回一维掩码的半开区间，合并压缩噪声造成的短断点。"""
    if gap:
        points = np.flatnonzero(bits)
        if not len(points):
            return []
        cuts = np.flatnonzero(np.diff(points) > gap + 1)
        starts = points[np.r_[0, cuts + 1]]
        ends = points[np.r_[cuts, len(points) - 1]] + 1
    else:
        edges = np.flatnonzero(np.diff(bits, prepend=False, append=False))
        starts, ends = edges[::2], edges[1::2]
    return list(zip(starts.tolist(), ends.tolist()))


@dataclass(frozen=True)
class _Panel:
    """用边线中心的像素坐标表示绘图区，四边均在区间内。"""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def area(self) -> int:
        return (self.right - self.left) * (self.bottom - self.top)

    def inside(self, pixels: np.ndarray, pad: int = 3) -> np.ndarray:
        return pixels[self.top + pad:self.bottom - pad, self.left + pad:self.right - pad]


def _strokes(mask: np.ndarray) -> list[tuple[int, int, int]]:
    """按行找连续直线，忽略厚重的填充区，保留低对比度的灰色轴线。"""
    minimum = max(16, mask.shape[1] // 10)
    result = []
    for a, b in _runs(mask.sum(axis=1) >= minimum):
        if b - a > 12:
            continue
        for y in range(a, b):
            for x, end in _runs(mask[y], gap=2):
                if end - x >= minimum and mask[y, x:end].mean() >= .87:
                    result.append((y, x, end - 1))
    return result


def _panels(neutral: np.ndarray) -> list[_Panel]:
    """按边线端点相交定位坐标系，避免把穿过整幅的网格算成子图。"""
    h, w = neutral.shape
    horizontal = _strokes(neutral)
    vertical = _strokes(neutral.T)
    candidates, opposite = [], []
    margin = max(6, min(h, w) // 50)
    for y, start, right in horizontal:
        for x, top, end in vertical:
            if abs(x - start) <= margin and abs(y - end) <= margin and y - top >= .15 * h:
                candidates.append(_Panel(x, top, right, y))
            # 曲线标记和浅色柱可能盖住左、下轴，另一对端点可恢复整框。
            if abs(x - right) <= 3 and abs(y - top) <= 3 and end - y >= .15 * h:
                opposite.append(_Panel(start, y, x, end))
    panels = []
    left_corners = set(candidates)
    # 左下角定位不易受到刻度外伸的影响，面积接近时优先选用。
    for p in sorted(candidates + opposite, key=lambda r: -r.area * (1.1 if r in left_corners else 1)):
        if p.area < .025 * h * w or min(p.right - p.left, p.bottom - p.top) < 20:
            continue
        if not any(q.left <= (p.left + p.right) / 2 <= q.right
                   and q.top <= (p.top + p.bottom) / 2 <= q.bottom for q in panels):
            panels.append(p)
    return [p for p in panels if p.area >= .54 * panels[0].area]


def _bands(ink: np.ndarray) -> int:
    """整带空白分割后，统计足以容纳绘图区的连续内容块。"""
    length = ink.shape[0]
    return sum(b - a >= .14 * length for a, b in _runs(ink.any(axis=1), max(4, length // 55)))


def _layout(ink: np.ndarray, panels: list[_Panel], ratio: float, letters: int) -> str:
    if len(panels) >= 2:
        first = panels[0]
        if any(abs(p.top - first.top) > (first.bottom - first.top) / 2 for p in panels):
            return "multi_grid"
        return "multi_horizontal"
    rows, cols = _bands(ink), _bands(ink.T)
    if (rows >= 2 and (not panels or panels[0].area < .35 * ink.size)) or (letters >= 4 and ratio < 2):
        return "multi_grid"
    if letters >= 2:
        return "multi_horizontal" if ratio >= 1.15 else "multi_grid"
    if cols >= 2 and ratio > 1.45 and (not panels or panels[0].area < .3 * ink.size):
        return "multi_horizontal"
    return "single"


def _frame(gray: np.ndarray, panel: _Panel) -> str:
    """分别取四边最连续的线，抗锯齿分散到相邻像素时取较深的一行。"""
    def edge(m, y, left, right):
        strip = m[max(0, y - 3):y + 4, left + 2:right - 2]
        good = strip[(strip < 239).mean(axis=1) >= .76]
        return np.median(good, axis=1).min() if len(good) else 255

    x, y, r, b = panel.left, panel.top, panel.right, panel.bottom
    sides = [edge(gray, row, x, r) for row in (y, b)]
    sides.extend(edge(gray.T, col, y, b) for col in (x, r))
    if max(sides) < 239:
        return "box_dark" if np.median(sides) < 163 else "box_light"
    return "l_frame" if sides[1] < 239 and sides[2] < 239 else "minimal"


def _grid_lines(gray: np.ndarray, chroma: np.ndarray) -> list[str]:
    """仅在背景可见处测量线段占空比，柱子遮住的网格不计作虚线断点。"""
    white = gray >= 244
    visible = white[:-6] & white[6:]
    line = gray[3:-3]
    stroke = visible & (chroma[3:-3] < 19) & (line >= 105) & (line < 244)
    # 深色柱边相邻的抗锯齿灰像素不属于网格。
    stroke &= (gray[2:-4] > 100) & (gray[4:-2] > 100)
    lengths = stroke.sum(axis=1)
    rows = (lengths > .075 * gray.shape[1]) & (lengths > .28 * visible.sum(axis=1))
    styles = []
    for a, b in _runs(rows, 1):
        if b - a > 5:
            continue
        y = a + lengths[a:b].argmax()
        hits = stroke[y, visible[y]]
        runs = [end - start for start, end in _runs(hits)]
        # 压缩的彩边可能在长实线上留下少量短缺口，不要据此认作周期虚线。
        if hits.mean() >= .86 or sum(n for n in runs if n >= 14) > .8 * lengths[y]:
            styles.append("solid")
        elif len(runs) >= 4:
            small = sum(n <= 2 for n in runs) / len(runs)
            styles.append("dashdot" if .24 < small < .76 and max(runs) >= 5 else "dashed")
    return styles


def _grid(gray: np.ndarray, chroma: np.ndarray) -> tuple[str, str]:
    rows = _grid_lines(gray, chroma)
    cols = _grid_lines(gray.T, chroma.T)
    # 单条基准线不代表重复的刻度网格。
    if len(rows) < 2 and len(cols) < 2:
        return "none", "none"
    mode = "both" if len(cols) >= 2 else "y_only"
    return mode, Counter(rows + cols).most_common(1)[0][0]


def _ticks(gray: np.ndarray, p: _Panel) -> str:
    """统计左轴和下轴内外侧短而窄的垂直笔画。"""
    def count(strip):
        if len(strip) < 2:
            return 0
        # 略去两端的直角，避免把外框本身当成内刻度。
        return sum(b - a <= 4 for a, b in _runs((strip[:, 5:-5] < 161).all(axis=0)))

    x, y, r, b = p.left, p.top, p.right, p.bottom
    outside = count(gray[b + 2:b + 5, x:r]) + count(gray.T[max(0, x - 4):max(0, x - 1), y:b])
    inside = count(gray[b - 4:b - 1, x:r]) + count(gray.T[x + 2:x + 5, y:b])
    return "out" if outside >= 2 else "in" if inside >= 2 else "none"


def _color_scale(rgb: np.ndarray) -> bool:
    """找狭长的连续色阶，要求纵向缓变、横向同色，排除离散的图例色块。"""
    sample = rgb[::max(1, len(rgb) // 180), ::2].astype(np.int16)
    k = max(2, len(sample) // 28)
    delta = np.abs(sample[k:] - sample[:-k]).max(axis=2)
    gradual = (delta >= 3) & (delta < 50)
    ramp = np.abs(sample[6*k:] - sample[:-6*k]).max(axis=2) > 45
    for t in range(6):
        ramp &= gradual[t*k:t*k + len(ramp)]
    level = np.abs(np.diff(sample[3*k:-3*k], axis=1)).max(axis=2) < 13
    return (ramp[:, :-1] & ramp[:, 1:] & level).sum(axis=0).max(initial=0) > .24 * len(sample)


def _flat(gray: np.ndarray, chroma: np.ndarray) -> np.ndarray:
    """找跨越多个像素的同色内部，去掉细线、网格、文字和白底。"""
    fill = (chroma > 21) | (gray < 212)
    for m in (gray, chroma):
        for d, axis in ((2, 1), (3, 0)):
            same = np.abs(m - np.roll(m, d, axis=axis)) < 17
            fill &= same & np.roll(same, -d, axis=axis)
    fill[:3] = fill[-3:] = False
    fill[:, :2] = fill[:, -2:] = False
    return fill


@dataclass
class _Bars:
    count: int = 0
    outlined: bool = False
    stacked: bool = False
    vertical_text: bool = False
    top_text: bool = False


def _bars(gray: np.ndarray, rgb: np.ndarray, fill: np.ndarray) -> _Bars:
    """找共用基线但高度可变的矩形，沿每个矩形的侧边和中轴测量。"""
    h, w = gray.shape
    # 色块下端最密集的行给出候选基线。先排除长度过短的字符、数据点。
    depth = max(4, h // 32)
    ends = fill[depth:-1] & ~fill[depth + 1:] & fill[:-depth - 1]
    if not ends.size:
        return _Bars()
    base = int(ends.sum(axis=1).argmax()) + depth
    spans = _runs(ends[max(0, base-depth-2):base-depth+3].any(axis=0))
    spans = [(a, b) for a, b in spans if 2 <= b - a <= .4 * w]
    if len(spans) < 2:
        return _Bars()

    outlines = labels = tops = 0
    for a, b in spans:
        # 对柱内文本和网格造成的间断容许小范围缺口。
        heights = _runs(fill[:base + 1, a:b].mean(axis=1) > .3, max(10, h // 12))
        if not heights:
            continue
        top = heights[-1][0]
        region = gray[top:base + 1]
        # 同一像素列须有连续深色描边，避免误把横穿柱体的误差棒计入。
        left = region[:, max(0, a - 6):a]
        right = region[:, b:b + 6]
        if all((side < 70).mean(axis=0).max(initial=0) > .55 for side in (left, right)):
            outlines += 1
        center = region[:, a:b]
        ink = center < min(85, np.median(center) * .65)
        if len(center) >= 2 * (b - a) and (ink.mean(axis=1) > .08).sum() >= max(7, (b - a) * .8):
            labels += 1
        above = gray[max(0, top - h // 12):max(0, top - 4), a:b]
        if len(above) and ((above < 105).mean(axis=1) > .15).sum() >= 3:
            tops += 1
    # 堆叠段的下沿不一定齐平，检查整列。色差须横跨多列，排除单像素描边。
    step = max(9, min(28, h // 9))
    rows, cols = np.nonzero(fill[step:] & fill[:-step])
    delta = np.abs(rgb[rows + step, cols].astype(np.int16) - rgb[rows, cols])
    stacked = np.zeros(w, dtype=bool)
    stacked[cols[delta.max(axis=1) > 48]] = True
    stacked_width = sum(b - a for a, b in _runs(stacked) if b - a >= 4)
    n = len(spans)
    return _Bars(n, outlines >= .35*n, stacked_width > .08*w, labels >= .32*n, tops >= .35*n)


def _hatching(gray: np.ndarray) -> bool:
    """在成对的细竖边之间查找重复斜纹；比较两个对角方向与水平平移的重合率。"""
    h, w = gray.shape
    edges = _runs((gray < 94).sum(axis=0) > max(12, .13*h), 1)
    if len(edges) < 4:
        return False
    matches = 0
    for (_, a), (b, _) in zip(edges, edges[1:]):
        if not 8 <= b-a <= w * .2:
            continue
        spans = _runs((gray[:, a-1] < 120) & (gray[:, b] < 120), 2)
        for i, j in spans:
            if j - i < max(15, .055*h):
                continue
            ink = gray[i + 4:j - 2, a + 2:b - 2] < 210
            if not .04 < ink.mean() < .55:
                continue
            overlap = max((ink[2:, 2:] & ink[:-2, :-2]).sum(), (ink[:-2, 2:] & ink[2:, :-2]).sum())
            if overlap > .4 * ink.sum() and overlap > 1.55 * (ink[:, 2:] & ink[:, :-2]).sum():
                matches += 1
                if matches >= 2:
                    return True
    return False


def _subtype(
    text: str, gray: np.ndarray, chroma: np.ndarray, rgb: np.ndarray, fill: np.ndarray,
    bars: _Bars, scale: bool, hatched: bool, axes: bool,
) -> ChartSubtype:
    """优先使用明确图名，弱关键词要与矩形、色阶、连线等视觉证据一起判断。"""
    def has(pattern: str) -> bool:
        return bool(re.search(r"\b(?:" + pattern + r")\b", text))

    explicit_bars = has(r"(?<!error )bars?|bar(?:plots?|charts?)|histograms?")
    if explicit_bars and has(r"(?:red|blue|black|green|orange|dashed|solid) lines?|"
                             r"line (?:charts?|plots?|graphs?)|roc curves?|box ?plots?"):
        return "mixed"
    if has(r"heat ?maps?|(?:confusion|correlation|similarity) matri(?:x|ces)|spectrograms?"):
        return "heatmap"
    if has(r"(?:e|c)?cdfs?|cumulative (?:distribution|probabilit|fraction|densit)\w*"):
        return "cdf"
    if has(r"box ?(?:plots?|charts?|and whisker\w*|violin)|boxenplots?|violins?(?:plots?)?|whiskers?"):
        if has(r"box ?plot summary") and bars.count and fill.mean() > .1:
            return "mixed"
        return "box_violin"
    if has(r"scatter(?:ed|plots?)?|t ?sne|umap"):
        return "scatter"
    if has(r"pie (?:charts?|graphs?)|radar (?:plots?|charts?)|venn diagrams?|sankey|flow ?charts?|"
           r"roadmap|visualization of (?:our|the) (?:approach|system)|working process|nodes? and edges?|"
           r"information exchange|illustration of|sequence diagram|example of|diagram of"):
        return "mixed"
    if has(r"stacked (?:bar\w*|columns?|histograms?)") or (has("stacked") and "line" not in text):
        return "stacked_bar"
    if has(r"cumulative") and not explicit_bars and not bars.count:
        return "cdf"

    colored = chroma > 30
    coverage = fill.mean()
    # 热力图通常同时占满横纵方向。连续色标可识别大量接近白色的低值单元格。
    if scale and (coverage > .018 or colored.mean() > .17 or has(r"matri(?:x|ces)|pairwise")):
        return "heatmap"
    if not explicit_bars and not scale and coverage > .015:
        # 照片、三维曲面也有连续色块，但量化后仍有大量颜色，缺少重复的纯色填充。
        r, g, b = (rgb[::3, ::3].astype(np.int16) // 16).transpose(2, 0, 1)
        hist = np.bincount((r * 256 + g * 16 + b).ravel(), minlength=4096)
        if np.partition(hist, -12)[-12:].sum() < .56 * hist.sum() or (not axes and (hist > 0).sum() > 800):
            return "mixed"
    if coverage > .49 and (fill.mean(axis=1) > .34).mean() > .78 and not (explicit_bars or bars.stacked):
        return "heatmap"
    if not axes and has(r"overview|architecture of|original images?|diagrams?|data struc\s*ture|"
                        r"demonstration of|geographical distribution|challenge \d+"):
        return "mixed"
    # 连续置信带覆盖大部分横轴，通常没有对齐的窄柱列。
    if axes and not explicit_bars and bars.count <= 2 and (fill.mean(axis=0) > .08).mean() > .82:
        return "line"
    if hatched or explicit_bars or (bars.count >= 2 and coverage >= .018):
        return "stacked_bar" if bars.stacked else "grouped_bar"
    if has(r"line ?(?:plots?|charts?|graphs?)|curves?|over time|epochs?|iterations?|budgets?|"
           r"vs|versus|roc|time series|over the course|varying|as a function of"):
        return "line"
    if has(r"speed ?ups?|overheads?") and coverage > .008:
        return "grouped_bar"
    if has(r"overview|architecture of|work ?flow"):
        return "mixed"
    # 离散点云在同列出现互不相连的短笔画。多条曲线也会产生多段，但沿横轴连续。
    mask = colored if colored.mean() > .003 else gray < 110
    columns = mask.any(axis=0).mean()
    starts = (mask[1:] & ~mask[:-1]).sum(axis=0)
    fragments = _runs(mask.any(axis=0), 1)
    scattered = len(fragments) >= 5 and max(b-a for a, b in fragments) < .25 * mask.shape[1]
    if coverage < .02 and scattered and .06 < columns < .75 and (
        (starts > 1).mean() > .08 or len(fragments) >= 10 and colored.mean() > .005
    ):
        return "scatter"
    if coverage < .07 and (columns > .6 or axes or has(r"trend|line|duration|varying")):
        return "line"
    if has(r"speed ?ups?|overheads?"):
        return "grouped_bar"
    return "mixed"


def _line_details(rgb: np.ndarray, gray: np.ndarray, chroma: np.ndarray) -> tuple[bool, str]:
    """按主色检查短线间断，并在折线上寻找实心结点或被同色笔画包围的白心。"""
    color = chroma > 54
    dashed = False
    if color.any():
        channel = rgb.argmax(axis=2)
        for i in range(3):
            spans = _runs((color & (channel == i)).any(axis=0))
            if sum(2 <= b - a <= 20 for a, b in spans) >= 5:
                dashed = True
    else:
        color = gray < 95
    # 标记的直径一般在 5 到 15 像素之间。要求多个独立中心，排除曲线交点。
    white = (gray >= 245) & (chroma < 15)
    center = white & np.roll(white, 1, 0) & np.roll(white, -1, 0)
    center &= np.roll(white, 1, 1) & np.roll(white, -1, 1)
    minimum = max(3, color.sum() / 750)
    for d in (3, 4, 5, 6):
        t = round(d * .7)
        h, w = color.shape
        ring = (
            color[:-2*d, d:-d] & color[2*d:, d:-d] & color[d:-d, :-2*d] & color[d:-d, 2*d:]
            & color[d-t:h-d-t, d-t:w-d-t] & color[d+t:h-d+t, d+t:w-d+t]
            & color[d-t:h-d-t, d+t:w-d+t] & color[d+t:h-d+t, d-t:w-d-t]
        )
        if len(_runs((ring & center[d:-d, d:-d]).any(axis=0), 3)) >= minimum:
            return dashed, "hollow"
    thick = (color[:-4, 2:-2] & color[4:, 2:-2] & color[2:-2, :-4] & color[2:-2, 4:]
             & color[2:-2, 2:-2])
    peaks = _runs(thick.any(axis=0))
    return dashed, "filled" if sum(3 <= b - a <= 16 for a, b in peaks) >= 3 else "none"


def _legend(gray: np.ndarray, chroma: np.ndarray, panels: list[_Panel]) -> tuple[str, str]:
    """先找绘图区外的成排色样，再在轴内找包围色样、文本的小框。"""
    h, w = gray.shape
    if panels:
        top = min(p.top for p in panels)
        bottom = max(p.bottom for p in panels)
        right = max(p.right for p in panels)
    else:
        top, bottom, right = h // 6, 5*h // 6, 5*w // 6

    def swatches(g, c):
        if not g.size or ((g < 139) & (c < 25)).sum() < 10:
            return False
        active = (c > 38).sum(axis=0)
        widths = [b - a for a, b in _runs(active > 0, 3)]
        return 1 <= len(widths) <= 24 and 6 <= max(widths) <= max(60, w * .13) and active.max() < .10*h

    for pos, region in (("top", np.s_[:max(0, top - 2), :]),
                        ("bottom", np.s_[bottom + 3:, :]), ("right", np.s_[:, right + 3:])):
        g, c = gray[region], chroma[region]
        if swatches(g, c):
            lines = _strokes((g < 241) & (c < 23))
            # 很窄的浅灰装饰边在缩略视图中不可见，以相对于图高的对比度归类。
            boxed = any(g[y, a:b].mean() < 180 or len(g) > .075*h for y, a, b in lines)
            return ("boxed" if boxed else "frameless"), pos
    if panels:
        g, c = panels[0].inside(gray), panels[0].inside(chroma)
        lines = _strokes((g < 237) & (c < 24))
        for y, a, b in lines:
            if b - a > .87 * g.shape[1]:
                continue
            for end, x, r in lines:
                if end - y >= 12 and abs(a - x) <= 5 and abs(b - r) <= 5:
                    if swatches(g[y:end, a:b], c[y:end, a:b]):
                        return "boxed", "inside"
        # 无边框图例通常在坐标系一角，短彩线或矩形右侧紧跟一组文字。
        for y in (slice(None, len(g)//3), slice(2*len(g)//3, None)):
            for x in (slice(None, g.shape[1]//3), slice(2*g.shape[1]//3, None)):
                if swatches(g[y, x], c[y, x]):
                    return "frameless", "inside"
    return "none", "inside"


def _subcaption(gray: np.ndarray, panels: list[_Panel], letters: int) -> str:
    """根据坐标轴、刻度文字之外的独立文本行确定子图题位置。"""
    if panels:
        end = max(p.bottom for p in panels)
        top = min(p.top for p in panels)
        rows = _runs((gray[end + 3:] < 147).sum(axis=1) >= 3, 3)
        if len(rows) >= 2 and rows[-1][0] - rows[-2][1] >= max(8, len(gray) * .027):
            return "bottom"
        band = gray[max(0, top - 32):max(0, top - 3)]
        if (band < 140).sum() >= 40:
            return "top"
    return "bottom" if letters >= 2 else "none"


def analyze_chart_style(
    caption: str,
    tags: Sequence[str],
    aspect_ratio: float,
    image: Image.Image | str | Path,
) -> ChartStyle:
    """分析单张本地图像。路径和已打开的 Pillow 图像共用同一套规则。"""
    if not isinstance(image, Image.Image):
        with Image.open(image) as source:
            return analyze_chart_style(caption, tags, aspect_ratio, source)
    if min(image.size) < 32:
        raise OSError("图片短边不足 32 像素，无法测量图表样式")
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        image = Image.new("RGB", image.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    image = image.convert("RGB")
    rgb = np.asarray(image)
    gray = np.asarray(image.convert("L"), dtype=np.int16)
    red, green, blue = rgb.transpose(2, 0, 1)
    chroma = (np.maximum(np.maximum(red, green), blue)
              - np.minimum(np.minimum(red, green), blue)).astype(np.int16)
    # 通用研究标签可能描述论文的方法，只有明确图型的标签才参与推断。
    specific = [t for t in tags if re.fullmatch(
        r"(?:e|c)?cdf|heat[ _-]?map|confusion matrix|scatter(?: plot)?|box[ _-]?(?:plot|violin)|"
        r"violin|(?:stacked|grouped)[ _-]bar|bar chart|line(?: chart)?|histogram", t, re.I
    )]
    text = re.sub(r"[-_‐–]+\s*", " ", " ".join([caption, *specific]).casefold())
    letters = len(set(re.findall(r"\(([a-z])\)", caption.casefold())))
    panels = _panels((gray < 239) & ((chroma < 42) | (gray < 76)))
    layout = _layout(gray < 228, panels, aspect_ratio, letters)
    main = panels[0] if panels else _Panel(0, 0, image.width - 1, image.height - 1)
    g, c, pixels = main.inside(gray), main.inside(chroma), main.inside(rgb)
    fill = _flat(g, c)
    bars = _bars(g, pixels, fill)
    if not bars.count and fill.mean() > .025:
        horizontal = _bars(g.T, pixels.transpose(1, 0, 2), fill.T)
        if horizontal.count > bars.count:
            bars = horizontal
    hatched = _hatching(g) or (fill.mean() < .025 and _hatching(np.minimum(g, 255 - 2*c)))
    scale = _color_scale(rgb)
    subtype = _subtype(text, g, c, pixels, fill, bars, scale, hatched, bool(panels))
    # 一侧为曲线，另一侧为有描边的柱列或直方图时应同时保留两种形状的含义。
    if subtype == "line" and not bars.count:
        for p in panels[1:4]:
            other = _flat(p.inside(gray), p.inside(chroma))
            if other.mean() > .015 and _bars(p.inside(gray), p.inside(rgb), other).outlined:
                subtype = "mixed"
                break
    if subtype == "heatmap" and not panels and letters < 2 and layout == "multi_horizontal":
        # 单矩阵右边的独立色阶不能多算一个面板。
        if _bands(gray.T < 228) == 2 and scale:
            layout = "single"

    frame = _frame(gray, main) if panels else "minimal"
    grid, pattern = _grid(g, c)
    ticks = _ticks(gray, main) if panels else "none"
    legend, position = _legend(gray, chroma, panels)
    subcaption = _subcaption(gray, panels, letters) if layout != "single" else "none"
    labels, edge, marker, mix = "none", "clean_flat", "none", "solid"
    if subtype in ("grouped_bar", "stacked_bar"):
        edge = "hatched" if hatched else "black_outline" if bars.outlined else "clean_flat"
        labels = "inside_vertical" if bars.vertical_text else "top" if bars.top_text else "none"
        # 工坊中，深色闭合柱框占主导的 L 轴图按深框模板复刻。
        if frame == "l_frame" and bars.outlined and fill.mean() > .2:
            frame = "box_dark"
    elif subtype == "heatmap":
        # 矩阵外围的色块边线不计作坐标轴，数字来自单元格内部的中性文字笔画。
        frame, grid, pattern, ticks = "minimal", "none", "none", "none"
        legend, position = ("frameless", "right") if scale else ("none", "inside")
        dark = (g < 105) & (c < 30)
        light = (g > 240) & (c < 20)
        if ((dark[1:] & ~dark[:-1]).mean() > .003 or
                (light[1:] & ~light[:-1]).mean() > .009 or "each cell" in text):
            labels = "cell"
    elif subtype in ("line", "cdf", "scatter"):
        details = [_line_details(p.inside(rgb), p.inside(gray), p.inside(chroma))
                   for p in (panels[:3] or [main])]
        if subtype != "scatter" and (any(d for d, _ in details) or re.search(r"\b(dashed|dotted)\b", text)):
            mix = "mixed"
        marks = {m for _, m in details}
        if "hollow" in marks or "hollow" in text:
            marker = "hollow"
        elif "filled" in marks or subtype == "scatter":
            marker = "filled"

    return ChartStyle(
        chart_subtype=subtype, panel_layout=layout, frame_style=frame, grid_mode=grid,
        grid_style=pattern, tick_direction=ticks, legend_style=legend, legend_pos=position,
        bar_edge=edge, line_style_mix=mix, marker_style=marker, value_labels=labels,
        subcaption_pos=subcaption,
    )


def _measure_record(job: tuple[Path, dict]) -> tuple[dict, str]:
    """只读本地图包。预览损坏时尝试缩略图，两者均不可用则中止整次写入。"""
    root, row = job
    thumb = Path(row["thumb_path"])
    preview = Path(row.get("preview_path") or thumb)
    paths = [preview, thumb]
    if thumb.is_relative_to("assets/thumbs"):
        paths.insert(0, Path("assets/thumbs/previews") / thumb.relative_to("assets/thumbs"))
    for relative in dict.fromkeys(paths):
        if relative.anchor or ".." in relative.parts or ":" in str(relative):
            raise ValueError(f"{row['figure_id']} 的图片路径须在站点内，{relative}")
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"{row['figure_id']} 的图片路径超出站点，{relative}")
        try:
            style = analyze_chart_style(row.get("caption", ""), row.get("tags", []), row["aspect_ratio"], path)
        except OSError:
            continue
        return style.model_dump(), "缩略图" if relative == thumb else "预览图"
    raise ValueError(f"{row['figure_id']} 没有可读取的本地预览图或缩略图，索引未写入")


def _members(source: str, start: int):
    """遍历已通过 JSON 解析的对象，记录值在原文中的区间以保留其他字段的字面写法。"""
    decoder = json.JSONDecoder()
    skip = re.compile(r"[\s,:]*").match
    cursor = skip(source, start + 1).end()
    while source[cursor] != "}":
        key, end = decoder.raw_decode(source, cursor)
        pos = skip(source, end).end()
        _, end = decoder.raw_decode(source, pos)
        yield key, pos, end
        cursor = skip(source, end).end()


def _patch_styles(source: str, figures: list[dict], changes: dict[int, dict]) -> str:
    """仅拼接需新增或替换的字段，跳过非图表、未知字段和完全相同的样式。"""
    start = len(source) - len(source.lstrip())
    array = next(pos for key, pos, _ in _members(source, start) if key == "figures")
    cursor, previous = array + 1, 0
    parts = []
    newline = "\r\n" if "\r\n" in source else "\n"
    decoder = json.JSONDecoder()
    skip = re.compile(r"[\s,]*").match
    for i, row in enumerate(figures):
        start = skip(source, cursor).end()
        _, cursor = decoder.raw_decode(source, start)
        if i not in changes:
            continue
        fields = {key: (a, b) for key, a, b in _members(source, start)}
        indent = re.match(r"\{\s*\n([ \t]*)", source[start:cursor])
        prefix = newline + indent[1] if indent else ""
        value = json.dumps(changes[i], indent=2 if indent else None).replace("\n", prefix)
        if "chart_style" in fields:
            a, b = fields["chart_style"]
        else:
            a = b = max(end for _, end in fields.values())
            value = "," + prefix + '"chart_style": ' + value
        parts.extend((source[previous:a], value))
        previous = b
        row["chart_style"] = changes[i]
    parts.append(source[previous:])
    return "".join(parts)


def backfill(path: Path, *, workers: int = 1) -> Counter:
    """先完成所有分析和回读比对，再原子替换。检测到其他程序改写时保留其版本。"""
    path = path.resolve()
    original = path.read_bytes()
    source = original.decode("utf-8-sig")
    data = json.loads(source)
    figures = data["figures"]
    indices = [i for i, row in enumerate(figures) if row.get("visual_pattern") == "data_chart"]
    jobs = [(path.parent.parent, figures[i]) for i in indices]
    if workers > 1 and len(jobs) >= workers:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_measure_record, jobs, chunksize=8))
    else:
        results = list(map(_measure_record, jobs))

    counts = Counter(style["chart_subtype"] for style, _ in results)
    sources = Counter(kind for _, kind in results)
    changes = {i: style for i, (style, _) in zip(indices, results, strict=True)
               if figures[i].get("chart_style") != style}
    if changes:
        content = _patch_styles(source, figures, changes)
        encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            partial = Path(stream.name)
        try:
            partial.write_bytes(content.encode(encoding))
            if json.loads(partial.read_bytes()) != data:
                raise ValueError("回填校验失败，保留原索引")
            if path.read_bytes() != original:
                raise ValueError("分析期间原索引已被修改，放弃覆盖，请重新回填")
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
    print(f"图表共 {len(indices)} 张，预览图 {sources['预览图']} 张，缩略图 {sources['缩略图']} 张，"
          f"更新 {len(changes)} 张，其他配图 {len(figures) - len(indices)} 张保持原样。")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backfill", action="store_true", required=True, help="原地回填图表样式")
    parser.add_argument("--index", type=Path, default=Path("data/figures.json"), help="站点 data 目录中的索引")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1), help="并行分析进程数")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("进程数必须为正数")
    try:
        counts = backfill(args.index, workers=args.workers)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print("图型分布 " + "，".join(f"{key} {count}" for key, count in counts.most_common()))
    return 0


if __name__ == "__main__":
    # 让 Windows 管道中的离线回填日志也使用 UTF-8。
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())

