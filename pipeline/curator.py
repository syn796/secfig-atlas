"""评估论文插图的可读性，提取配色并按安全研究图式分类。"""

from __future__ import annotations

import colorsys
import re
import unicodedata
from collections import Counter

import imagehash
import numpy as np
from PIL import Image

from .models import CATEGORY_CATALOG, ColumnLayout, DiagramCategory, PaletteColor, PaperRecord, VisualPattern


def _sample(image: Image.Image, limit: int, resample: Image.Resampling) -> Image.Image:
    """在副本上缩小图像，按白纸背景合成透明区域。"""
    scale = limit / max(image.size)
    if scale < 1:
        image = image.resize(tuple(max(1, round(n * scale)) for n in image.size), resample)
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        image = Image.new("RGB", image.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    return image if image.mode == "RGB" else image.convert("RGB")


def _bands(mask: np.ndarray) -> int:
    """统计连续区段数，粗线只计一次。"""
    return int(mask[0]) + int(np.count_nonzero(mask[1:] & ~mask[:-1]))


def trim_running_header(image: Image.Image, *, table_above: bool = False) -> Image.Image:
    """去掉偶尔被裁入的页眉、作者名或上一段尾行，保留居中的标题和彩色图例。"""
    gray = np.asarray(image.convert("L"))
    height, width = gray.shape
    top = gray[: height // 3] < 190
    blank = ~top.any(axis=1)
    gaps = np.flatnonzero(np.diff(np.r_[False, blank, False])).reshape(-1, 2)
    for start, end in gaps:
        if end == len(top):
            continue
        strip = top[:start]
        if table_above and start > 0 and end - start >= 0.055 * height and _bands(strip.mean(axis=1) > 0.75) >= 2:
            return image.crop((0, max(0, int(end) - 4), width, height))
        if not 0.015 * height < start < 0.14 * height or end - start < max(start, 0.065 * height):
            continue
        xs = np.flatnonzero(strip.any(axis=0))
        if not len(xs) or (xs[0] > 0.015 * width and xs[-1] < 0.985 * width):
            continue
        jumps = np.count_nonzero(strip[:, 1:] != strip[:, :-1], axis=1)
        if jumps.max() < 12:
            continue
        rgb = np.asarray(image.crop((0, 0, width, int(start))).convert("RGB"))
        if np.any(np.ptp(rgb, axis=2) > 40):
            continue
        return image.crop((0, max(0, int(end) - 4), width, height))
    return image


def _dense_text_or_table(gray: np.ndarray) -> bool:
    """识别整页或半栏的密排正文，保留含多组刻度和图例的实验图。"""
    ink = gray < 195 if np.median(gray) > 128 else gray > 60
    # 只把细而连续的深色直线当成表格边框，排除环形分类图和热力图的大色块。
    rules = gray < 110
    if (
        rules.mean() < 0.35
        and _bands(rules.mean(axis=1) > 0.80) >= 6
        and _bands(rules.mean(axis=0) > 0.80) >= 4
    ):
        return True
    # 正文的笔画跳变集中在连续、等行距的文字带内，图中的文字标注通常分布不规则。
    for region in (ink, *np.array_split(ink, 2, axis=1)):
        transitions = np.count_nonzero(region[:, 1:] != region[:, :-1], axis=1)
        busy = transitions >= max(24, 0.12 * region.shape[1])
        edges = np.flatnonzero(np.diff(np.r_[False, busy, False])).reshape(-1, 2)
        lines = edges[edges[:, 1] - edges[:, 0] >= 3]
        if len(lines) < 6:
            continue
        centers = lines.mean(axis=1)
        gaps = np.lib.stride_tricks.sliding_window_view(np.diff(centers), 5)
        heights = np.lib.stride_tricks.sliding_window_view(lines[:, 1] - lines[:, 0], 6)
        spacing = np.median(gaps, axis=1)
        regular = np.ptp(gaps, axis=1) <= np.maximum(2, spacing * 0.25)
        # 坐标轴和图例标签的行间留白通常远大于字高。
        dense = np.median(heights, axis=1) >= 0.34 * spacing
        same_font = np.ptp(heights, axis=1) <= np.maximum(4, spacing * 0.3)
        if np.any(regular & dense & same_font & (spacing <= 0.12 * len(ink)) & (spacing >= 6)):
            return True
    return False


def quality_score(image: Image.Image) -> float:
    """返回 0 至 100 的质量分。零分表示未通过尺寸、内容或文字密度筛选。"""
    width, height = image.size
    if width < 280 or height < 160 or not 0.25 <= width / height <= 5.5:
        return 0.0
    sample = _sample(image, 800, Image.Resampling.BOX)
    pixels = np.asarray(sample).reshape(-1, 3)
    coverage = (pixels.min(axis=1) < 240).mean()
    # 分通道计算对比度，保留明度相同、色相不同的组件。
    contrast = pixels.std(axis=0).max()
    if coverage < 0.003 or contrast < 7 or _dense_text_or_table(np.asarray(sample.convert("L"))):
        return 0.0

    # 独立噪点经 4×4 分块平均后，标准差约为原来的四分之一。连贯的线条和色块保留更多对比度。
    coarse = np.asarray(sample.reduce(4)).reshape(-1, 3)
    if coarse.std(axis=0).max() < 0.27 * contrast:
        return 0.0

    resolution = min(1, (width * height / 800_000) ** 0.5)
    score = 30 + 25 * resolution + 25 * min(1, contrast / 65) + 20 * min(1, coverage / 0.06)
    return round(float(score), 1)


class FigureDeduplicator:
    """按加入顺序保留首张插图，允许缩放、重新压缩带来的少量哈希变化。"""

    def __init__(self) -> None:
        self._seen: list[tuple[int, float]] = []

    def is_duplicate(self, dhash: str, aspect_ratio: float) -> bool:
        """仅当宽高比相近且感知哈希至多相差三位时判重。"""
        value = int(dhash, 16)
        for other, ratio in self._seen:
            if (
                abs(aspect_ratio - ratio) <= 0.08 * min(ratio, aspect_ratio)
                and (value ^ other).bit_count() <= 3
            ):
                return True
        self._seen.append((value, aspect_ratio))
        return False


def _hue_group(rgb: tuple[int, int, int]) -> str:
    hue, saturation, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    if saturation < 0.12:
        return "neutral"
    for end, group in (
        (18, "red"),
        (70, "amber"),
        (160, "green"),
        (195, "teal"),
        (255, "blue"),
        (345, "purple"),
    ):
        if hue * 360 < end:
            return group
    return "red"


def extract_palette(image: Image.Image) -> list[PaletteColor]:
    """排除纸白和深黑，用非背景像素作为占比分母，按面积降序返回至多五色。"""
    # 最近邻采样避免在文字边缘插入新的灰色。
    pixels = np.asarray(_sample(image, 512, Image.Resampling.NEAREST)).reshape(-1, 3)
    foreground = pixels[(pixels.min(axis=1) < 244) & (pixels.max(axis=1) > 20)]
    if not len(foreground):
        return []
    reduced = Image.fromarray(foreground[None, :, :]).quantize(colors=5, method=Image.Quantize.MEDIANCUT)
    colors = reduced.getpalette()
    palette = []
    for count, index in sorted(reduced.getcolors(), reverse=True):
        rgb = tuple(colors[3 * index : 3 * index + 3])
        palette.append(
            PaletteColor(
                hex=f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}",
                ratio=count / len(foreground),
                hue_group=_hue_group(rgb),
            )
        )
    return palette


# 每条规则依次给出强度、细分标签和匹配式。明确的图式短语强于领域词，通用引导语只给一分。
_CATEGORIES: dict[DiagramCategory, tuple[tuple[int, str, str], ...]] = {
    "threat_model": (
        (5, "Threat Model", r"(?:threat|trust|attacker|adversary|adversarial) model(?:s|l?ing)?"),
        (5, "Trust Boundary", r"trust(?:ed)? boundar(?:y|ies)|trust domains?|trusted computing base|tcb"),
        (5, "Adversary", r"(?:attacker|adversary)(?: s)? (?:view|capabilities|assumptions)"),
        (3, "Adversary", r"adversar(?:y|ies)|malicious (?:users?|clients?|servers?|customers?)"),
        (3, "TEE", r"tees?|sgx|enclaves?|trustzone|tdx|trusted execution environments?"),
        (3, "Attack Surface", r"attack surfaces?"),
        (2, "Threats", r"types of threats|threat scenarios?|untrusted (?:hosts?|servers?|os)"),
    ),
    "attack_flow": (
        (
            5,
            "Flowchart",
            r"attack (?:chains?|flows?|paths?|steps?|stages?|scenarios?|overview|workflows?|sequences?)|"
            r"overview of (?:the |our )?attack|exploit chains?",
        ),
        (5, "Kill Chain", r"kill chains?"),
        (4, "Exploit", r"exploit(?:s|ed|ing|ation)?"),
        (4, "Privilege Escalation", r"privilege escalation"),
        (4, "Hijacking", r"hijack(?:s|ed|ing)?"),
        (4, "Bypass", r"bypass(?:es|ed|ing)?"),
        (
            4,
            "Injection",
            r"(?<!prompt )(?<!fault )injections?|inject(?:s|ed|ing)? (?:code|payloads?|malicious)|sqli",
        ),
        (4, "", r"steps? ?(?:1|one)"),
        (3, "", r"attack (?:on|against)"),
    ),
    "system_arch": (
        (
            2,
            "Architecture",
            r"(?<!micro )architectur(?:es?|al)|frameworks?|system (?:design|overview|components?|model)|"
            r"defen[cs]e mechanisms?",
        ),
        (2, "Data Flow", r"data ?flows?"),
        (2, "Control Flow", r"control ?flows?"),
        (1, "", r"overviews?|designs?"),
    ),
    "protocol_seq": (
        (5, "Sequence Diagram", r"sequence diagrams?|message (?:sequence|exchange|flow)"),
        (4, "Key Exchange", r"key (?:agreement|exchange|negotiation)"),
        (4, "Handshake", r"handshakes?"),
        (4, "ZK", r"zero knowledge|zk(?: ?(?:ps?|snarks?|starks?))?"),
        (3, "MPC", r"multi ?party computation|mpc|2pc"),
        (
            3,
            "Protocol",
            r"protocols?|tls|provers?|verifiers?|alice|bob|handshakes?|key (?:agreement|exchange)",
        ),
        (3, "", r"(?<!attack )(?<!timestamp )sequences?|rounds?(?! trip)"),
        (1, "Authentication", r"authentication(?! bypass)"),
    ),
    "analysis_pipeline": (
        (5, "Pipeline", r"analysis (?:pipelines?|workflows?)|detection pipelines?"),
        (4, "Fuzzing", r"fuzz(?:ing|ers?|ed)?|seed mutation"),
        (4, "Taint Analysis", r"taint(?:s|ed|ing)?"),
        (4, "Symbolic Execution", r"symbolic(?: execution)?"),
        (4, "Static Analysis", r"static analysis"),
        (4, "Dynamic Analysis", r"dynamic analysis"),
        (3, "Pipeline", r"pipelines?|(?<!attack )work ?flows?|program analysis"),
        (3, "Detector", r"detectors?"),
    ),
    "llm_ai_sec": (
        (4, "LLM", r"llms?|(?:large )?language models?"),
        (4, "Prompt Injection", r"prompt injections?"),
        (4, "Jailbreak", r"jailbreak(?:s|ing)?|jailbroken"),
        (4, "Backdoor", r"backdoors?|backdoored"),
        (4, "Poisoning", r"poisoning|poisoned (?:data|samples?)"),
        (4, "RAG", r"rag|retrieval augmented generation"),
        (4, "Adversarial ML", r"adversarial examples?|(?:ai|machine learning) security"),
        (3, "Agent", r"(?<!estate )(?<!user )agents?|agentic"),
        (3, "Prompt", r"prompts?|prompting"),
        (3, "Alignment", r"alignment"),
        (3, "Watermarking", r"watermark(?:s|ing)?"),
    ),
    "hardware_sidechannel": (
        (4, "Side-Channel", r"side ?channels?|timing attacks?"),
        (4, "Microarchitecture", r"micro ?architectur(?:al|es?)|speculative(?: execution)?|spectre|meltdown"),
        (4, "Fault Injection", r"fault injections?"),
        (4, "Rowhammer", r"row ?hammer"),
        (4, "FPGA", r"fpgas?"),
        (4, "Power Trace", r"power traces?"),
        (3, "Cache", r"caches?|caching"),
        (3, "Hardware", r"hardware attacks?|logic locking"),
    ),
    "empirical_measurement": (
        (5, "CDF", r"e?cdfs?|cumulative distribution functions?"),
        (5, "Distribution", r"distributions? of|histograms?"),
        (
            5,
            "Matrix/Chart",
            r"breakdowns?|comparisons? (?:of|between)|heat ?maps?|scatter plots?|box plots?|"
            r"bar charts?|confusion matri(?:x|ces)",
        ),
        (4, "Distribution", r"distributions?(?! of)"),
        (
            4,
            "Comparison",
            r"comparisons?|comparing|(?:latenc(?:y|ies)|probability|throughput) (?:vs|against|versus)",
        ),
        (3, "Timeline", r"time ?lines?"),
        (3, "Measurement", r"measurements?|empirical stud(?:y|ies)|large scale scans?"),
        (2, "Ecosystem", r"ecosystems?|surveys?"),
        (1, "Supply Chain", r"supply chains?"),
    ),
}

_SHAPES = {
    "threat_model": "Trust Boundary",
    "attack_flow": "Flowchart",
    "system_arch": "Architecture",
    "protocol_seq": "Sequence Diagram",
    "analysis_pipeline": "Pipeline",
    "empirical_measurement": "Matrix/Chart",
}

_TAGS = {
    "Flowchart": r"flow ?charts?",
    "Blockchain": r"blockchains?|smart contracts?|ethereum|bitcoin",
    "OS Kernel": r"kernels?|operating systems?|ebpf",
    "Supply Chain": r"supply chains?",
    "SQL Injection": r"sql injections?|sqli",
    "Memory Safety": r"memory (?:safety|corruption)|use after free|buffer overflows?",
    "Differential Privacy": r"differential(?:ly)? priva(?:cy|te)",
}


def _matches(pattern: str, text: str) -> bool:
    return re.search(rf"\b(?:{pattern})\b", text) is not None


def _normalize(text: str) -> str:
    """统一连字符、换行及论文中的合字，保留词边界以免短缩写误命中。"""
    text = unicodedata.normalize("NFKC", text).lower().replace("\xad", "")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _evidence(text: str) -> tuple[dict[DiagramCategory, float], dict[DiagramCategory, list[str]]]:
    """每条规则只计一次，多个独立线索最多额外贡献半分。"""
    scores, tags = {}, {}
    for category in CATEGORY_CATALOG:
        hits = {}
        for weight, tag, pattern in _CATEGORIES[category]:
            if _matches(pattern, text):
                hits[tag] = max(weight, hits.get(tag, 0))
        if hits:
            scores[category] = max(hits.values()) + min(2, len(hits) - 1) * 0.25
            tags[category] = [tag for tag in hits if tag]
    return scores, tags


def _visual_hint(image: Image.Image) -> DiagramCategory | None:
    """利用细长线段的行列投影，对时序图和带坐标轴的图表给出弱提示。"""
    gray = np.asarray(_sample(image, 512, Image.Resampling.BOX).convert("L"))
    ink = gray < 195 if np.median(gray) > 128 else gray > 60
    height, width = gray.shape
    columns = ink.mean(axis=0) > 0.6
    row_density = ink.mean(axis=1)
    # 取最左和最下的长线，要求交点两侧的轴连续。多条长线并存时，轴外还应留有刻度或标注。
    axes = row_density > 0.6
    if columns.any() and axes.any():
        x = columns.argmax()
        y = height - 1 - axes[::-1].argmax()
        single_axes = _bands(columns) == _bands(axes) == 1 and max(columns.mean(), axes.mean()) < 0.1
        labels = x > 1 and ink[:, : x - 1].any() and ink[y + 2 :].any()
        if (
            (single_axes or labels)
            and x < 0.25 * width
            and y > 0.75 * height
            and ink[:y, x].mean() > 0.8
            and ink[y, x:].mean() > 0.8
        ):
            return "empirical_measurement"

    rows = row_density > 0.35
    if columns.mean() > 0.1 or rows.mean() > 0.15:
        return None
    # 仅在偏竖排且生命线不贴边时推断时序，排除带外框的并列子图。
    margin = max(1, width // 25)
    if (
        width <= 1.2 * height
        and not columns[:margin].any()
        and not columns[-margin:].any()
        and 2 <= _bands(columns) <= 8
        and 3 <= _bands(rows) <= 16
    ):
        return "protocol_seq"
    return None


def _classify(
    paper: PaperRecord, caption: str, aspect_ratio: float, visual_hint: DiagramCategory | None
) -> tuple[DiagramCategory, list[DiagramCategory], list[str]]:
    caption, title, abstract = map(_normalize, (caption, paper.title, paper.abstract))
    cap_scores, cap_tags = _evidence(caption)
    title_scores, title_tags = _evidence(title)
    abstract_scores, abstract_tags = _evidence(abstract)

    # 单字段最高 5.5 分。按七倍逐级加权，下一层的全部证据都无法抵消上一层一分的优势。
    scores = {}
    for category in CATEGORY_CATALOG:
        score = (
            49 * cap_scores.get(category, 0)
            + 7 * title_scores.get(category, 0)
            + abstract_scores.get(category, 0)
        )
        if category == visual_hint:
            score += 0.5
        if score:
            wide_flow = aspect_ratio >= 2 and category in ("attack_flow", "analysis_pipeline")
            tall_sequence = aspect_ratio <= 1.1 and category == "protocol_seq"
            scores[category] = score + 0.25 * (wide_flow or tall_sequence)

    ranked = sorted(scores, key=scores.__getitem__, reverse=True)
    primary = ranked[0] if ranked else "system_arch"
    # 只有最直接的文本来源可以引入次类，摘要、几何特征和泛泛的概述词均不占名额。
    direct = cap_scores or title_scores
    secondary = [category for category in ranked[1:] if direct.get(category, 0) >= 2][:2]
    # 次类仅提供实际命中的标签，例如握手延迟的分布图无需额外推断为时序图。
    tags = [_SHAPES[primary]] if ranked and primary in _SHAPES else []
    for category in [primary, *secondary]:
        for source in (cap_tags, title_tags, abstract_tags):
            if category in source:
                tags.extend(source[category])
                break
    # 各字段独立匹配，避免把图注的末词和标题的首词拼成新短语。
    for tag, pattern in _TAGS.items():
        if _matches(pattern, caption) or _matches(pattern, title):
            tags.append(tag)
    return primary, secondary, list(dict.fromkeys(tags))


def classify_figure(
    paper: PaperRecord, caption: str, aspect_ratio: float
) -> tuple[DiagramCategory, list[DiagramCategory], list[str]]:
    """按图注、标题、摘要依次加权，在没有图像时仅用宽高比辅助判别。"""
    return _classify(paper, caption, aspect_ratio, None)


# 明确的图表名称比研究主题更可靠，例如握手延迟的累积分布仍是数据图。
_CHART_FORM = (
    r"[ec]?cdfs?|cumulative distributions?|histograms?|heat ?maps?|"
    r"(?:bar|line|scatter|box|violin|pie|radar|density|time series) ?(?:plots?|charts?|graphs?)|"
    r"(?:grouped|stacked) bars?|box and whiskers?|scatter diagrams?|confusion matri(?:x|ces)|"
    r"(?:roc|precision recall|pr|learning|loss|performance) curves?|roc|t sne|"
    r"error bars?|(?:latency|time|overhead|cost) breakdown|(?:pca|umap) visualization|"
    r"time series|probability density|density (?:of|plot)|noise distribution|log log scale"
)
_METRICS = (
    r"latenc(?:y|ies)|throughput|overheads?|speedups?|bandwidth|run ?times?(?! separation)|"
    r"(?:execution|processing|response|running|training|inference|query|wall clock|cpu|total) times?|"
    r"(?:memory|cpu|resource|gpu) (?:usage|utilization|consumption|footprint)|"
    r"(?:energy|power) consumption|(?:computational?|communication|computation) costs?|"
    r"accurac(?:y|ies)|precision|recall|f1(?: scores?)?|auc|auroc|asr|tprs?|fprs?|frr|eer|bler|"
    r"(?:success|detection|failure|error|positive|negative|hit|miss|acceptance) rates?|"
    r"percentiles?|scalability|(?:micro)?benchmarks?|ablation(?: study| studies)?|collection rates?"
)
_RESULTS = (
    r"(?:experiments?|experimental|evaluation|empirical|simulation|measurement|benchmark|study|svd) results?|"
    r"(?:performance|evaluation|experimental|quantitative|accuracy|efficiency) comparisons?|"
    r"(?:performance|robustness|efficiency|accuracy) evaluation|"
    r"(?:performance|efficiency|utility|proportion|percentage|fraction|distribution|frequency|"
    r"prevalence|losses|number|nr) of|counts? (?:per|across)|breakdown by|"
    r"(?:comparisons? of|comparing) .*performance|(?:mean|median|average) (?:error|score|value)|"
    r"averaged (?:over|across)|as a function of|confidence intervals?|scale[sd]? linearly"
)
_COMPOSITION: dict[VisualPattern, str] = {
    "taxonomy": (
        r"taxonom(?:y|ies|ic)|classification (?:tree|scheme|hierarchy)|"
        r"(?:comparison|feature) (?:matrix|table)|venn diagrams?|landscape of|"
        r"(?:various|different|two|three|four) types of|categorization of|root causes of|types$"
    ),
    "sequence": (
        r"(?:sequence|timing|ladder) diagrams?|message (?:exchange|sequence|flow|passing)|"
        r"protocol (?:run|interaction|transcript|sequence|between)|messaging protocol|handshakes?|swim ?lanes?|"
        r"exchange of messages|(?:request|challenge) response|interaction between"
    ),
    "conceptual": (
        r"conceptual|paradigms?|motivating examples?|illustration of why|principle of|"
        r"causal (?:graph|relationships?)|before and after|side by side|study setup with|approaches for|"
        r"comparison of (?:system architectures|approaches|training time data)|screenshots?|sample (?:tweet|images?)|"
        r"graphical illustration|protocol scope"
    ),
    "pipeline": (
        r"pipelines?|work ?flows?|flow ?charts?|(?:attack|analysis|data|control|operation|process|execution) flows?|"
        r"(?:attack|exploit) (?:chains?|steps?|stages?)|step by step|process of|"
        r"processing steps|study methodology|methodology overview|(?:training|inference|scheduling) process|"
        r"(?:training|inference) procedure|flow diagram"
    ),
    "architecture": (
        r"micro ?architectures?|internal (?:structure|architecture|components?)|architectural components?|"
        r"block diagrams?|(?:packet|memory|cache|register|memory tag) (?:layout|formats?|partition)|"
        r"(?:model|layer|layered|network|encoder) architecture|structure overview|"
        r"(?:binary|merkle) trees?|tree for input|hardware modules?|run time separation|"
        r"breakdown of operations|modular (?:and \w+ )?architecture"
    ),
    "framework": (
        r"frameworks?|system (?:overview|design|model|architectures?)|(?:high level|overall|general) (?:architecture|design)|"
        r"trust boundar(?:y|ies)|(?:threat|attacker|adversary|adversarial) model|adversary s view|"
        r"testbed\d*|network topology|(?:system|experimental) setup|vantage points|transfer of data"
    ),
}


def classify_visual_pattern(
    caption: str,
    figure_number: int = 1,
    page_number: int = 1,
    image: Image.Image | None = None,
    *,
    category: DiagramCategory | None = None,
    visual_hint: DiagramCategory | None = None,
    has_ticks: bool = False,
) -> VisualPattern:
    """综合图注主句、坐标轴、生命线和论文位置判断构图，研究方向仅用于兜底。"""
    # 合并跨行断词，再去掉图号，避免将 Fig. 当成句末。
    text = re.sub(r"[-‐]\s+(?=[a-z])", "", caption)
    text = re.sub(r"^\s*fig(?:ure)?\.?\s*\d+\s*[:.：–—-]?\s*", "", text, flags=re.I)
    text = re.sub(r"\b(vs|nr)\.", r"\1", text, flags=re.I)
    title = _normalize(re.split(r"[.!?]\s+", text, maxsplit=1)[0])
    details = _normalize(text)
    if has_ticks:
        return "data_chart"
    if image is not None and visual_hint is None:
        visual_hint = _visual_hint(image)
    # 并列叙述模型结构和耗时的图注，原图有时只给出结构示意。
    if image is not None and not visual_hint and _matches(r"illustration of .*model and .*breakdown", title):
        return "architecture"
    if _matches(_CHART_FORM, title) or _matches(
        r"probability density|color intensity indicates|breakdown by|log log scale", details
    ):
        return "data_chart"
    if _matches(r"(?:code|pseudocode) for|generated images|image captioning results", details):
        return "conceptual"
    if _matches(r"constant overhead .*protocol", title):
        return "sequence"
    axes = visual_hint == "empirical_measurement"
    # 并排实验图的单根坐标轴往往不足整图宽度的一半。
    if not axes and image is not None and image.width >= 1.7 * image.height:
        middle = image.width // 2
        axes = any(
            _visual_hint(image.crop((left, 0, right, image.height))) == "empirical_measurement"
            for left, right in ((0, middle), (middle, image.width))
        )

    metric = _matches(_METRICS, title)
    results = _matches(_RESULTS, title)
    comparison = _matches(r"vs|versus|against|comparison|comparing|impact of|effect of|over time", title)
    form = next((kind for kind, pattern in _COMPOSITION.items() if _matches(pattern, title)), None)
    # 先看指标是否是被比较的对象，避免把评估流程、低延迟架构误认为实验图。
    measured = re.match(rf"(?:(?:the|average|mean|median|normalized|total) )?(?:{_METRICS}|{_RESULTS})\b", title)
    late = figure_number >= 4 or page_number >= 7
    if measured or (metric and (comparison or results) and form != "conceptual"):
        return "data_chart"
    if late and _matches(r"measurements?|dynamics across|comparison of .* vs|category distribution", title):
        return "data_chart"
    if form == "sequence" and re.search(rf"\b(?:{_METRICS})$", title):
        return "data_chart"
    if form is not None:
        return form
    if _matches(r"computing .*distribution|procedure for|steps to", title):
        return "pipeline"
    if axes or metric or results or _matches(
        r"by (?:website )?popularity|by (?:service|category|country|year)|transaction counts?|"
        r"hotspots across|over a time period|confidence that|frequencies|distributional overlap", title
    ):
        return "data_chart"
    if _matches(r"architectures?|layout|data structure|structure of|building blocks?", title):
        return "architecture"
    if image is not None and image.height > image.width and _matches(r"messages?|interactive", details):
        return "sequence"
    if _matches(r"overview|system diagram|infrastructure", title):
        return "framework"
    # 靠后的图号与页码只加强已有的量化线索，位置本身不能判定为实验图。
    if late and (comparison or _matches(
        r"results?|evaluation|performance|distributions?|breakdown|scores?|rates?|"
        r"average|median|ratio|probability|varying|different datasets|trends?|"
        r"similarity among|between experiments|between expts", details
    )):
        return "data_chart"
    if visual_hint == "protocol_seq" or _matches(r"timeline|alice and bob|sends? .* to|protocol flow", title):
        return "sequence"
    if comparison or _matches(r"examples?|illustration|scenario|concept|intuition|comparison between", title):
        return "conceptual"
    if _matches(r"protocols?", title):
        return "sequence"
    if category == "threat_model":
        return "framework"
    if category in ("attack_flow", "analysis_pipeline"):
        return "pipeline"
    if category == "llm_ai_sec" or (figure_number == 1 and page_number <= 2 and title):
        return "conceptual"
    return "architecture"


def _column_layout(ratio: float, page_fraction: tuple[float, float] | None) -> ColumnLayout:
    if page_fraction:
        width, height = page_fraction
        if height >= 0.65 and width > 0.5:
            return "full_page"
        return "double_column" if width > 0.5 else "single_column"
    if ratio < 0.7:
        return "full_page"
    return "double_column" if ratio >= 1.75 else "single_column"


_REVIEW = {
    "threat_model": (
        "沿信任边界逐个核对组件归属，确认攻击者能控制哪些输入。",
        "逐条检查跨界箭头，标明哪些数据需要验证，以及由哪一侧验证。",
        ("Draw.io", "Inkscape"),
    ),
    "attack_flow": (
        "按步骤编号核对前后依赖，检查每一步所需的权限是否在此前获得。",
        "把环境假设与已观测到的行为分开标注，便于定位证据缺口。",
        ("Draw.io", "Mermaid"),
    ),
    "system_arch": (
        "从外部输入追到最终输出，检查核心模块是否都接入主路径。",
        "区分数据流与控制流，标明哪一层执行安全策略。",
        ("Draw.io", "Inkscape"),
    ),
    "protocol_seq": (
        "每个参与方单列一条时间线，按轮次核对消息方向和字段。",
        "检查认证失败时在哪一步终止，避免把失败路径画成正常返回。",
        ("Mermaid", "TikZ"),
    ),
    "analysis_pipeline": (
        "逐阶段核对输入和输出，特别留意样本经过筛选后数量如何变化。",
        "沿反馈箭头核对下一轮使用的信号，标明循环停止条件。",
        ("Draw.io", "Mermaid"),
    ),
    "llm_ai_sec": (
        "区分训练与推理阶段，标明外部输入在哪一步进入模型上下文。",
        "沿模型输出核对后续动作，检查权限验证由哪个组件负责。",
        ("Draw.io", "Inkscape"),
    ),
    "hardware_sidechannel": (
        "分开标示内部状态与外部可观测信号，检查观测点是否清楚。",
        "核对时序图的时间单位和采样窗口，确认对比组使用同一尺度。",
        ("TikZ", "Inkscape"),
    ),
    "empirical_measurement": (
        "将采样范围、时间窗和筛选后的样本数与正文逐项核对。",
        "检查各组比例的分母与坐标轴单位，避免把覆盖差异误读成效果差异。",
        ("TikZ", "Inkscape"),
    ),
}


# 每类按从具体到一般的顺序选择一条提示，另一条保留该图式的通用检查项。
_REVIEW_FOCUS = {
    "threat_model": {
        "TEE": "沿 TEE 边界核对宿主系统和可信组件各自能读写的数据，尤其留意共享缓冲区。",
        "Adversary": "对照图中的攻击者位置，逐项区分其可观察、可修改和无法接触的数据。",
    },
    "attack_flow": {
        "Hijacking": "在控制权转移处标出前后两方，核对会话、路由或请求从哪一步开始改变归属。",
        "Privilege Escalation": "在权限变化的箭头两端标出主体和权限级别，核对每步所需的前提。",
        "Exploit": "核对图中是否分开标明漏洞触发点、受影响的组件和最终后果。",
        "Bypass": "对照正常路径和绕行路径，标明两者在哪个检查点分开。",
        "Injection": "区分外部输入和内部数据，核对图中是否标明输入被解释的位置。",
    },
    "system_arch": {
        "OS Kernel": "沿调用路径核对用户态和内核态的分界，标明跨越边界的接口和参数。",
        "Data Flow": "沿数据流逐段核对数据的来源、存储位置以及可以读取它的组件。",
    },
    "protocol_seq": {
        "ZK": "沿证明方和验证方的消息顺序，核对哪些输入公开、哪些见证应留在证明方。",
        "Key Exchange": "逐轮核对双方传输的公开参数和各自在本地派生的密钥，检查两端的密钥标记是否一致。",
        "Handshake": "沿握手消息检查双方身份确认的时点，区分首次连接和会话恢复。",
    },
    "analysis_pipeline": {
        "Fuzzing": "沿种子队列核对样本的选择和变异阶段，区分保留新样本和记录异常的条件。",
        "Taint Analysis": "从污点源沿传播路径追到汇点，核对净化操作是否改变了污点标记。",
        "Symbolic Execution": "在分支处对照路径条件，检查哪些状态被保留、合并或剪枝。",
        "Static Analysis": "核对源码、中间表示和告警之间的对应关系，确认告警能定位到原始代码。",
    },
    "llm_ai_sec": {
        "Prompt Injection": "把外部文档、用户指令和模型输出分开标注，核对哪些文本会进入工具调用参数。",
        "RAG": "区分检索库、召回片段和最终上下文，检查每段引用能否追溯到来源。",
        "Jailbreak": "对照模型回复与评判结果，确认图中标出了越狱成功的判定依据。",
        "Poisoning": "核对受影响样本在哪个阶段混入数据集，区分训练集和评测集的标记。",
        "Backdoor": "对照常规输入与触发样本的输出，检查两组是否使用相同的模型版本。",
    },
    "hardware_sidechannel": {
        "Cache": "沿访存路径标明共享的缓存层级，检查命中和未命中的图例能否区分。",
        "Power Trace": "对照功耗曲线和操作区间，核对各条轨迹采用的时间起点与对齐方式。",
        "Rowhammer": "检查图中是否区分被访问的存储行和发生变化的存储行，并标明物理邻接关系。",
    },
    "empirical_measurement": {
        "CDF": "先确认纵轴表示累计比例还是尾部比例，再按同一分位点比较各条曲线的横轴读数。",
        "Timeline": "核对时间线起止点和事件间隔，检查缺失的观测时段是否单独标明。",
        "Ecosystem": "对照采样范围核对节点和边的含义，确认重复出现的实体如何计数。",
    },
}


def curate_figure(
    paper: PaperRecord,
    caption: str,
    image: Image.Image,
    *,
    page_fraction: tuple[float, float] | None = None,
    figure_number: int = 1,
    page_number: int = 1,
    has_ticks: bool = False,
) -> dict | None:
    """为合格插图生成可直接传入 FigureItem 的清洗字段。"""
    score = quality_score(image)
    if not score:
        return None
    ratio = image.width / image.height
    hint = _visual_hint(image)
    category, secondary, tags = _classify(paper, caption, ratio, hint)
    pattern = classify_visual_pattern(
        caption, figure_number, page_number, image, category=category, visual_hint=hint, has_ticks=has_ticks
    )
    layout = _column_layout(ratio, page_fraction)
    palette = extract_palette(image)
    shares = Counter()
    for color in palette:
        shares[color.hue_group] += color.ratio
    # 只提示同时大量使用红绿两色的风险，不推断两色在图中的实际语义。
    safe = min(shares["red"], shares["green"]) < 0.03
    first, second, tools = _REVIEW[category]
    for tag, note in _REVIEW_FOCUS[category].items():
        if tag in tags:
            first = note
            break
    notes = [first, second]
    if ratio >= 2:
        notes.append(f"图宽约为图高的 {ratio:.1f} 倍，缩印后检查两端标签和长连线的箭头是否仍能辨认。")
    if not safe:
        notes.append("红色和绿色都占有明显面积，建议加上线型或纹理，让读者在灰度打印时也能区分。")
    return {
        "paper_tier": paper.paper_tier,
        "venue_tier": paper.venue_tier,
        "category": category,
        "visual_pattern": pattern,
        "secondary_categories": secondary,
        "tags": tags,
        "column_layout": layout,
        "palette": palette,
        "dominant_hue": shares.most_common(1)[0][0] if shares else "neutral",
        "colorblind_safe": safe,
        "quality_score": score,
        "dhash": str(imagehash.dhash(image)),
        "reviewer_notes": notes,
        "suggested_tools": list(tools),
    }
