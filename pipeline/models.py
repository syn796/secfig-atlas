"""SecFig Atlas 共享数据模型与接口契约。

本模块定义论文元数据、提取图元、调色板以及前端静态索引 JSON 的统一结构，
确保采集器、PDF 提图清洗管线与前端画廊之间字段完全对齐。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Literal, Self, TypedDict

from pydantic import BaseModel, ConfigDict, Field, model_validator

# 支持的安全顶会与顶刊标识
VenueId = Literal[
    "usenix_sec",
    "ndss",
    "ieee_sp",
    "acm_ccs",
    "popets",
    "iacr_eprint",
    "ieee_tifs",
    "ieee_tdsc",
    "eurosp",
    "acsac",
    "raid",
    "asiaccs",
]

# 单篇论文的奖项与复现信息独立于发表来源。
PaperTier = Literal["best_paper", "honorable_mention", "artifact_certified", "main_track"]
VenueTier = Literal["big4", "top_journal", "top_specialized", "preprint"]


class _TierInfo(TypedDict):
    zh: str
    en: str
    badge: str
    desc: str


class _PaperTierInfo(_TierInfo):
    rank: int


PAPER_TIER_CATALOG: dict[PaperTier, _PaperTierInfo] = {
    "best_paper": {
        "zh": "最佳与杰出论文",
        "en": "Best & Distinguished Papers",
        "badge": "最佳论文",
        "desc": "获得最佳论文奖、杰出论文奖、最佳学生论文奖或时间考验奖。",
        "rank": 1,
    },
    "honorable_mention": {
        "zh": "荣誉提名与研究制品奖",
        "en": "Honorable Mentions & Artifact Awards",
        "badge": "荣誉提名",
        "desc": "获得荣誉提名、亚军或最佳、杰出研究制品奖。",
        "rank": 2,
    },
    "artifact_certified": {
        "zh": "研究制品评估认证",
        "en": "Artifact Certified",
        "badge": "制品认证",
        "desc": "论文带有研究制品评估徽章，具体认证范围以原始徽章为准。",
        "rank": 3,
    },
    "main_track": {
        "zh": "常规论文",
        "en": "Main Track",
        "badge": "常规论文",
        "desc": "现有元数据中未记录上述奖项或研究制品评估徽章。",
        "rank": 4,
    },
}

VENUE_TIER_CATALOG: dict[VenueTier, _TierInfo] = {
    "big4": {
        "zh": "安全四大 CCF-A",
        "en": "Big Four Security Conferences",
        "badge": "四大 · CCF-A",
        "desc": "USENIX Security、NDSS、IEEE S&P 和 ACM CCS。",
    },
    "top_journal": {
        "zh": "安全顶刊 CCF-A",
        "en": "Top Security Journals",
        "badge": "顶刊 · CCF-A",
        "desc": "IEEE TIFS 和 IEEE TDSC。",
    },
    "top_specialized": {
        "zh": "细分领域顶会",
        "en": "Top Specialized Conferences",
        "badge": "领域顶会",
        "desc": "涵盖隐私保护、系统安全和入侵检测等细分方向的会议。",
    },
    "preprint": {
        "zh": "密码学开放归档",
        "en": "Open Cryptology Archive",
        "badge": "预印本",
        "desc": "由 IACR ePrint 公开归档的密码学研究报告。",
    },
}


def infer_paper_tier(awards: list[str], artifact_badges: list[str]) -> PaperTier:
    """逐项识别奖名，提名或亚军限定词仅影响所在奖项。"""
    mentioned = False
    for award in awards:
        name = re.sub(r"[\W_]+", " ", award.casefold())
        if re.search(r"\b(?:honou?rable mention|runner ?up)\b", name):
            mentioned = True
        elif re.search(r"\b(?:best (?:student )?paper|distinguished paper|test of time)\b", name):
            return "best_paper"
        elif re.search(r"\b(?:distinguished|best) artifact\b", name):
            mentioned = True
    if mentioned:
        return "honorable_mention"
    return "artifact_certified" if artifact_badges else "main_track"


def infer_venue_tier(venue: str) -> VenueTier:
    """按来源标识分级，未单列的会议沿用细分领域分组。"""
    if venue in {"usenix_sec", "ndss", "ieee_sp", "acm_ccs"}:
        return "big4"
    if venue in {"ieee_tifs", "ieee_tdsc"}:
        return "top_journal"
    if venue == "iacr_eprint":
        return "preprint"
    return "top_specialized"


# 安全研究方向，保留已有分类标识
DiagramCategory = Literal[
    "threat_model",
    "attack_flow",
    "system_arch",
    "protocol_seq",
    "analysis_pipeline",
    "llm_ai_sec",
    "hardware_sidechannel",
    "empirical_measurement",
]

# 同一研究方向可以采用不同的视觉构图
VisualPattern = Literal[
    "conceptual", "framework", "pipeline", "architecture", "sequence", "taxonomy", "data_chart"
]

# 图表工坊的筛选值与索引字段共用同一份枚举。
ChartSubtype = Literal[
    "line", "grouped_bar", "stacked_bar", "cdf", "heatmap", "scatter", "box_violin", "mixed"
]

# 栏宽排版适配类型
ColumnLayout = Literal["single_column", "double_column", "full_page"]

# 开放获取来源类型
OASourceType = Literal["official", "arxiv", "openalex", "semantic_scholar", "eprint", "unknown"]

# 会议/期刊元数据映射表（用于统一展示名称与分级）
VENUE_CATALOG: dict[str, dict[str, str]] = {
    "usenix_sec": {"name": "USENIX Security", "short": "USENIX Sec", "tier": "Big 4", "oa": "native"},
    "ndss": {"name": "NDSS", "short": "NDSS", "tier": "Big 4", "oa": "native"},
    "ieee_sp": {"name": "IEEE S&P (Oakland)", "short": "IEEE S&P", "tier": "Big 4", "oa": "green_oa"},
    "acm_ccs": {"name": "ACM CCS", "short": "ACM CCS", "tier": "Big 4", "oa": "green_oa"},
    "popets": {"name": "PoPETs / PETS", "short": "PoPETs", "tier": "Privacy Top", "oa": "native"},
    "iacr_eprint": {"name": "IACR ePrint", "short": "IACR ePrint", "tier": "Crypto OA", "oa": "native"},
    "ieee_tifs": {"name": "IEEE TIFS", "short": "IEEE TIFS", "tier": "Top Journal", "oa": "green_oa"},
    "ieee_tdsc": {"name": "IEEE TDSC", "short": "IEEE TDSC", "tier": "Top Journal", "oa": "green_oa"},
    "eurosp": {"name": "IEEE EuroS&P", "short": "EuroS&P", "tier": "Top Conf", "oa": "green_oa"},
    "acsac": {"name": "ACSAC", "short": "ACSAC", "tier": "Top Conf", "oa": "green_oa"},
    "raid": {"name": "RAID", "short": "RAID", "tier": "Top Conf", "oa": "green_oa"},
    "asiaccs": {"name": "ACM AsiaCCS", "short": "AsiaCCS", "tier": "Top Conf", "oa": "green_oa"},
}

# 八个安全研究方向的中英文元信息
CATEGORY_CATALOG: dict[str, dict[str, str]] = {
    "threat_model": {
        "zh": "威胁模型与信任边界",
        "en": "Threat Model & Trust Boundary",
        "desc": "明确标注信任边界（TEE/内核/云端）与攻击者能力范围的架构图",
    },
    "attack_flow": {
        "zh": "攻击链与漏洞利用",
        "en": "Attack Flow & Exploit Chain",
        "desc": "分步骤展示初始入侵、权限提升、载荷投递或漏洞触发链路",
    },
    "system_arch": {
        "zh": "系统与防御架构",
        "en": "System & Defense Architecture",
        "desc": "展示安全系统总体组件、数据流/控制流与核心防御模块",
    },
    "protocol_seq": {
        "zh": "密码与协议时序",
        "en": "Protocol & Crypto Sequence",
        "desc": "多方通信、零知识证明、认证与密钥协商的交互时序图",
    },
    "analysis_pipeline": {
        "zh": "分析与模糊测试流水线",
        "en": "Analysis & Fuzzing Pipeline",
        "desc": "静态/动态分析、符号执行、Fuzzing 与自动化检测的多阶段流程",
    },
    "llm_ai_sec": {
        "zh": "LLM 与 AI 安全",
        "en": "LLM & AI Security",
        "desc": "大模型越狱、提示注入、投毒、后门、水印与 Agent 安全防御框架",
    },
    "hardware_sidechannel": {
        "zh": "硬件与侧信道",
        "en": "Hardware & Side-Channel",
        "desc": "微架构、缓存侧信道、物理层故障注入与可信硬件执行示意",
    },
    "empirical_measurement": {
        "zh": "实证测量与生态图谱",
        "en": "Empirical & Measurement",
        "desc": "大规模网络/软件供应链测量架构、生态全景与攻防对比视图",
    },
}


VISUAL_PATTERN_CATALOG: dict[str, dict[str, str]] = {
    "conceptual": {
        "zh": "概念与范式对比",
        "en": "Conceptual",
        "desc": "通过示例、场景或并排对照解释研究动机、基本原理和方案差异。",
    },
    "framework": {
        "zh": "系统框架与信任边界",
        "en": "Framework",
        "desc": "展示系统全貌、参与方、信任边界及各方之间的关系。",
    },
    "pipeline": {
        "zh": "流水线与攻击/分析流程",
        "en": "Pipeline",
        "desc": "按处理顺序连接各个阶段，标明输入、输出和分支条件。",
    },
    "architecture": {
        "zh": "内部组件与微架构",
        "en": "Architecture",
        "desc": "展开单个组件的内部结构，展示模块、接口、层次或存储布局。",
    },
    "sequence": {
        "zh": "协议交互与时序图",
        "en": "Sequence",
        "desc": "沿时间轴展示各方收发消息的顺序和状态变化。",
    },
    "taxonomy": {
        "zh": "分类全景与对比矩阵",
        "en": "Taxonomy",
        "desc": "用分类树、集合图或特征矩阵展示类别、归属和交集。",
    },
    "data_chart": {
        "zh": "实验数据与评估图表",
        "en": "Data Chart",
        "desc": "用折线、柱形、散点、箱线或热力图展示指标、分布和实验结果。",
    },
}


class PaperRecord(BaseModel):
    """单篇安全论文的标准化元数据记录。"""

    paper_id: str = Field(..., description="全局唯一论文标识，例如 usenix_sec-2025-slug")
    venue: VenueId = Field(..., description="会议或期刊标准标识")
    venue_name: str = Field(..., description="会议或期刊展示名称")
    year: int = Field(..., ge=2015, le=2030, description="发表年份")
    title: str = Field(..., description="论文标题")
    authors: list[str] = Field(default_factory=list, description="作者列表")
    abstract: str = Field(default="", description="论文摘要")
    paper_url: str = Field(..., description="官方论文落地页或 DOI 链接")
    pdf_url: str | None = Field(default=None, description="合法开放获取 PDF 下载链接")
    oa_source: OASourceType = Field(default="official", description="开放获取来源")
    artifact_url: str | None = Field(default=None, description="开源代码或 Artifact 仓库链接")
    awards: list[str] = Field(default_factory=list, description="论文奖项列表，如 Distinguished Paper")
    artifact_badges: list[str] = Field(
        default_factory=list, description="Artifact 评估徽章，如 Available, Functional, Reproduced"
    )
    paper_tier: PaperTier = "main_track"
    venue_tier: VenueTier = "top_specialized"
    doi: str | None = Field(default=None, description="论文 DOI")
    arxiv_id: str | None = Field(default=None, description="对应的 arXiv 编号")

    @model_validator(mode="after")
    def _refresh_tiers(self) -> Self:
        """采集记录合并后，按最新的奖项、徽章和来源重算分级。"""
        self.paper_tier = infer_paper_tier(self.awards, self.artifact_badges)
        self.venue_tier = infer_venue_tier(self.venue)
        return self

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> Self:
        """采集器用副本补充论文详情，普通复制不会触发模型校验。"""
        return super().model_copy(update=update, deep=deep)._refresh_tiers()


class PaletteColor(BaseModel):
    """从论文配图中提取的单个代表色。"""

    hex: str = Field(..., description="十六进制颜色值，例如 #1E40AF")
    ratio: float = Field(..., ge=0.0, le=1.0, description="该颜色在非背景区域中的占比")
    hue_group: str = Field(default="neutral", description="主色系分组：blue/teal/amber/red/purple/green/neutral")


class ChartStyle(BaseModel):
    """可用于筛选与复刻的完整图表样式，字段名与图表工坊一致。"""

    model_config = ConfigDict(extra="forbid")

    chart_subtype: ChartSubtype
    panel_layout: Literal["single", "multi_horizontal", "multi_grid"]
    frame_style: Literal["box_dark", "box_light", "l_frame", "minimal"]
    grid_mode: Literal["none", "y_only", "both"]
    grid_style: Literal["solid", "dashed", "dashdot", "none"]
    tick_direction: Literal["out", "in", "none"]
    legend_style: Literal["boxed", "frameless", "none"]
    legend_pos: Literal["top", "inside", "right", "bottom"]
    bar_edge: Literal["black_outline", "clean_flat", "hatched"]
    line_style_mix: Literal["mixed", "solid"]
    marker_style: Literal["filled", "hollow", "none"]
    value_labels: Literal["none", "inside_vertical", "top", "cell"]
    subcaption_pos: Literal["bottom", "top", "none"]

    @model_validator(mode="after")
    def _check_grid(self) -> Self:
        if (self.grid_mode == "none") != (self.grid_style == "none"):
            raise ValueError("grid_mode 和 grid_style 必须同时为 none 或同时有值")
        return self


class FigureItem(BaseModel):
    """最终输出到前端 data/figures.json 的单张配图条目。"""

    figure_id: str = Field(..., description="唯一配图 ID，例如 usenix_sec-2025-slug-fig1")
    paper_id: str = Field(..., description="所属论文 ID")
    venue: VenueId = Field(..., description="会议或期刊标识")
    venue_name: str = Field(..., description="会议或期刊展示名")
    year: int = Field(..., description="发表年份")
    title: str = Field(..., description="论文标题")
    authors: list[str] = Field(default_factory=list, description="作者列表")
    paper_url: str = Field(..., description="论文原文链接")
    pdf_url: str | None = Field(default=None, description="开放获取 PDF 链接")
    artifact_url: str | None = Field(default=None, description="Artifact 仓库链接")
    awards: list[str] = Field(default_factory=list, description="论文奖项")
    artifact_badges: list[str] = Field(default_factory=list, description="Artifact 徽章")
    paper_tier: PaperTier = "main_track"
    venue_tier: VenueTier = "top_specialized"

    figure_number: int = Field(..., ge=1, description="论文中的图号（Figure 1/2/3）")
    page_number: int = Field(..., ge=1, description="所在 PDF 页码（从 1 开始）")
    caption: str = Field(default="", description="论文原始图注文本")
    category: DiagramCategory = Field(..., description="主要安全研究方向")
    secondary_categories: list[DiagramCategory] = Field(default_factory=list, description="其他安全研究方向")
    visual_pattern: VisualPattern = Field(default="architecture", description="配图的视觉构图图式")
    tags: list[str] = Field(default_factory=list, description="细分技术与安全关键词标签")

    column_layout: ColumnLayout = Field(default="double_column", description="推荐排版栏宽类型")
    aspect_ratio: float = Field(..., gt=0, description="宽高比（width / height）")
    width: int = Field(..., gt=0, description="预览图宽度（像素）")
    height: int = Field(..., gt=0, description="预览图高度（像素）")
    thumb_path: str = Field(..., description="相对站点根目录的 WebP 缩略图路径")
    preview_path: str = Field(..., description="相对站点根目录的高清 WebP 预览图路径")

    palette: list[PaletteColor] = Field(default_factory=list, description="提取的学术配色板（最多 5 色）")
    dominant_hue: str = Field(default="blue", description="主色系标签")
    colorblind_safe: bool = Field(default=True, description="是否通过基础红绿区分度校验")
    font_info: dict | None = Field(default=None, description="从 PDF 矢量文本层提取的图内字体与字号信息")
    chart_style: ChartStyle | None = None
    quality_score: float = Field(..., ge=0.0, le=100.0, description="综合视觉清晰度与信息密度评分")
    dhash: str = Field(default="", description="感知哈希值，用于跨版本去重")

    reviewer_notes: list[str] = Field(default_factory=list, description="审稿人视角结构拆解要点")
    suggested_tools: list[str] = Field(default_factory=list, description="推荐复刻绘制工具")

    @model_validator(mode="after")
    def _fill_missing_tiers(self) -> Self:
        """补全旧索引，保留已写入的分级供离线校验核对。"""
        if "paper_tier" not in self.model_fields_set:
            self.paper_tier = infer_paper_tier(self.awards, self.artifact_badges)
        if "venue_tier" not in self.model_fields_set:
            self.venue_tier = infer_venue_tier(self.venue)
        return self

    @model_validator(mode="after")
    def _check_chart_style(self) -> Self:
        """仅实验图表可携带样式，兼容尚未回填的旧条目。"""
        if self.visual_pattern != "data_chart" and self.chart_style is not None:
            raise ValueError("非 data_chart 配图的 chart_style 须为空")
        return self


class FigureRecord(FigureItem):
    """新建索引时，每张实验图表都必须有完整的样式分析。"""

    @model_validator(mode="after")
    def _require_chart_style(self) -> Self:
        if self.visual_pattern == "data_chart" and self.chart_style is None:
            raise ValueError("data_chart 缺少 chart_style")
        return self


class GalleryIndex(BaseModel):
    """前端加载的顶层图谱索引文件结构（data/figures.json）。"""

    schema_version: str = Field(default="1.0.0", description="索引数据契约版本号")
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="索引生成 UTC 时间",
    )
    total_figures: int = Field(default=0, description="收录配图总数")
    total_papers: int = Field(default=0, description="覆盖论文总数")
    venues: dict[str, dict[str, str]] = Field(default_factory=lambda: VENUE_CATALOG)
    paper_tiers: dict[PaperTier, _PaperTierInfo] = Field(default=PAPER_TIER_CATALOG)
    venue_tiers: dict[VenueTier, _TierInfo] = Field(default=VENUE_TIER_CATALOG)
    categories: dict[str, dict[str, str]] = Field(default_factory=lambda: CATEGORY_CATALOG)
    visual_patterns: dict[str, dict[str, str]] = Field(default_factory=lambda: VISUAL_PATTERN_CATALOG)
    figures: list[FigureItem] = Field(default_factory=list, description="配图条目列表")
