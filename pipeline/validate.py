"""离线校验页面入口、画廊索引、站点图片及可选的会议分析、字体统计和图式模板。"""

from __future__ import annotations

import argparse
import json
import stat
import sys
from collections import Counter
from functools import partial
from pathlib import Path, PureWindowsPath
from typing import Annotated, NoReturn

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    TypeAdapter,
)

from pipeline.models import (
    CATEGORY_CATALOG,
    PAPER_TIER_CATALOG,
    VENUE_TIER_CATALOG,
    DiagramCategory,
    GalleryIndex,
    PaperTier,
    VenueId,
    VenueTier,
    infer_paper_tier,
    infer_venue_tier,
)
from pipeline.serve import PAGE_NAMES

ROOT = Path(__file__).resolve().parents[1]


class _TierStats(BaseModel):
    by_paper_tier: dict[PaperTier, NonNegativeInt]
    by_venue_tier: dict[VenueTier, NonNegativeInt]


class _SectionStats(BaseModel):
    presence_pct: float = Field(ge=0, le=100)
    avg_est_pages: NonNegativeFloat
    avg_share_pct: float = Field(ge=0, le=100)


class _VenueStats(BaseModel):
    """每个会议或期刊的论文、篇幅、图表和章节统计。"""

    model_config = ConfigDict(str_strip_whitespace=True, str_min_length=1)

    name: str
    paper_count: PositiveInt
    avg_total_pages: PositiveFloat
    median_total_pages: PositiveFloat
    avg_body_pages: NonNegativeFloat
    avg_references_pages: NonNegativeFloat
    avg_appendix_pages: NonNegativeFloat
    avg_sections: NonNegativeFloat
    avg_figures: NonNegativeFloat
    avg_tables: NonNegativeFloat
    section_stats: dict[str, _SectionStats] = Field(min_length=1)
    common_outlines: list[dict]
    sample_papers: list[dict] = Field(min_length=1)


class _VenueAnatomy(BaseModel):
    total_papers_analyzed: PositiveInt
    venues: dict[VenueId, _VenueStats] = Field(min_length=1)
    section_catalog: dict[str, dict] = Field(default_factory=dict)


class _FontStats(BaseModel):
    total_figures: NonNegativeInt
    top_fonts: list[dict] = Field(min_length=1)


class _Blueprint(BaseModel):
    """蓝图工坊读取的标签、可编辑参数和四种导出源码。"""

    model_config = ConfigDict(str_strip_whitespace=True, str_min_length=1)

    zh: str
    en: str
    desc: str
    system: str
    boundary: str
    components: list[str] = Field(min_length=1)
    palette: list[Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]] = Field(min_length=1)
    notes: list[str] = Field(default_factory=list)
    svg: str
    drawio_xml: str
    tikz: str
    mermaid: str


def _reject_constant(value: str) -> NoReturn:
    raise ValueError(f"JSON 不允许非有限数值 {value}")


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=_reject_constant)


def _check_image(root: Path, relative: str, *, missing_assets: set[str] | None = None) -> str | None:
    """提供缺失文件集合时，允许远程图包中合法的 WebP 路径在本地缺失。"""
    if not relative or PureWindowsPath(relative).anchor or "\\" in relative:
        return "应为相对站点根目录的路径"
    if missing_assets is not None and (
        not relative.startswith("assets/thumbs/")
        or Path(relative).suffix != ".webp"
        or any(part in {"", ".", ".."} for part in relative.split("/"))
        or any(char in relative for char in ":?#%\x00")
    ):
        return "应为 assets/thumbs/ 下的 .webp 相对路径"
    image = root / relative
    try:
        path = image.resolve()
        if not path.is_relative_to(root):
            return "路径超出站点根目录"
        info = path.stat()
    except FileNotFoundError:
        if missing_assets is not None and not image.is_symlink():
            missing_assets.add(relative)
            return None
        return "文件不存在"
    except (OSError, RuntimeError, ValueError) as exc:
        return f"无法检查文件，{exc}"
    if not stat.S_ISREG(info.st_mode):
        return "不是普通文件"
    if info.st_size == 0:
        return "文件为空"
    return None


def _report_missing_assets(root: Path, count: int) -> None:
    """显式启用远程模式即可跳过缺失文件，配置只用于说明图源。"""
    try:
        config = _read_json(root / "data/asset_config.json")
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError) as exc:
        print(f"无法读取 data/asset_config.json，{exc}")
        config = {}
    repo_id = config.get("hf_repo_id") if isinstance(config, dict) else None
    if isinstance(repo_id, str) and repo_id.strip():
        source = f"远程图源为 {repo_id.strip()}"
    else:
        source = "未配置 hf_repo_id，已显式指定 --allow-remote-assets"
    print(f"本地缺少 {count} 个 WebP 文件，{source}。")


def _check_index(
    root: Path, path: Path, *, missing_assets: set[str] | None = None
) -> tuple[GalleryIndex, list[str]]:
    index = GalleryIndex.model_validate(_read_json(path), strict=True, extra="forbid")
    errors = []
    # 这两个字段在模型中有默认值，缺失时不能把残缺的索引当成空画廊。
    for field in sorted({"figures", "total_figures"} - index.model_fields_set):
        errors.append(f"缺少字段 {field}")
    if index.total_figures != len(index.figures):
        errors.append(f"total_figures 为 {index.total_figures}，实际有 {len(index.figures)} 张配图")

    for field, catalog in (("paper_tiers", PAPER_TIER_CATALOG), ("venue_tiers", VENUE_TIER_CATALOG)):
        entries = getattr(index, field)
        missing = catalog.keys() - entries.keys()
        if missing:
            errors.append(f"{field} 缺少分级 {', '.join(sorted(missing))}")
        for tier, info in entries.items():
            for key in ("zh", "en", "badge", "desc"):
                if not info[key].strip():
                    errors.append(f"{field}.{tier}.{key} 不能为空")
    for tier, info in index.paper_tiers.items():
        expected = PAPER_TIER_CATALOG[tier]["rank"]
        if info["rank"] != expected:
            errors.append(f"paper_tiers.{tier}.rank 应为 {expected}")

    seen = set()
    tiers_by_paper = {}
    for i, figure in enumerate(index.figures):
        if figure.figure_id in seen:
            errors.append(f"figures[{i}] 的 figure_id 重复，{figure.figure_id}")
        seen.add(figure.figure_id)
        if figure.visual_pattern == "data_chart" and figure.chart_style is None:
            errors.append(f"figures[{i}] ({figure.figure_id}) 的 data_chart 缺少 chart_style")
        paper_tier = infer_paper_tier(figure.awards, figure.artifact_badges)
        venue_tier = infer_venue_tier(figure.venue)
        if figure.paper_tier != paper_tier:
            errors.append(f"figures[{i}] ({figure.figure_id}) 的 paper_tier 与奖项或徽章不符，应为 {paper_tier}")
        if figure.venue_tier != venue_tier:
            errors.append(f"figures[{i}] ({figure.figure_id}) 的 venue_tier 与来源不符，应为 {venue_tier}")
        tiers = (figure.paper_tier, figure.venue_tier)
        if tiers_by_paper.setdefault(figure.paper_id, tiers) != tiers:
            errors.append(f"论文 {figure.paper_id} 的配图之间 paper_tier 或 venue_tier 不一致")
        for field in ("thumb_path", "preview_path"):
            relative = getattr(figure, field)
            problem = _check_image(root, relative, missing_assets=missing_assets)
            if problem:
                errors.append(f"figures[{i}] ({figure.figure_id}) {field}={relative!r}，{problem}")
    return index, errors


def _check_tier_stats(path: Path, *, index: GalleryIndex | None) -> list[str]:
    """兼容未引入分级的旧统计，按每张收录配图核对两个维度的分布。"""
    raw = _read_json(path)
    if isinstance(raw, dict) and _TierStats.model_fields.keys().isdisjoint(raw):
        if index is None or {"paper_tiers", "venue_tiers"}.isdisjoint(index.model_fields_set):
            return []
    stats = _TierStats.model_validate(raw, strict=True)
    errors = []
    if index is not None:
        for field in ("paper_tier", "venue_tier"):
            expected = Counter(getattr(figure, field) for figure in index.figures)
            counts = getattr(stats, f"by_{field}")
            if Counter(counts) != expected:
                errors.append(f"by_{field} 为 {counts}，按配图统计应为 {dict(expected)}")
    return errors


def _check_venue_anatomy(path: Path) -> list[str]:
    """论文分析和画廊的样本范围不同，按各来源的论文数核对分析总数。"""
    data = _VenueAnatomy.model_validate(_read_json(path), strict=True)
    errors = []
    total = sum(venue.paper_count for venue in data.venues.values())
    if data.total_papers_analyzed != total:
        errors.append(f"total_papers_analyzed 为 {data.total_papers_analyzed}，各来源 paper_count 合计为 {total}")
    for key, venue in data.venues.items():
        missing = data.section_catalog.keys() - venue.section_stats.keys()
        if missing:
            errors.append(f"venues.{key}.section_stats 缺少章节 {', '.join(sorted(missing))}")
    return errors


def _check_font_stats(path: Path, *, expected_total: int | None) -> list[str]:
    data = _FontStats.model_validate(_read_json(path), strict=True)
    if expected_total is not None and data.total_figures != expected_total:
        return [f"total_figures 为 {data.total_figures}，data/figures.json 实际有 {expected_total} 张配图"]
    return []


def _check_blueprints(path: Path) -> list[str]:
    """校验图式标识与模板对象，分类以共享模型为准。"""
    schema = TypeAdapter(dict[DiagramCategory, _Blueprint])
    data = schema.validate_python(_read_json(path), strict=True)
    missing = CATEGORY_CATALOG.keys() - data.keys()
    return [f"缺少图式 {', '.join(sorted(missing))}"] if missing else []


def validate_data(
    root: Path, *, allow_missing_data: bool = False, allow_remote_assets: bool = False
) -> list[str]:
    """汇总索引、图片、统计和模板错误。缺少索引与缺少本地图包分别控制。"""
    root = root.resolve()
    index_path = root / "data/figures.json"
    index = None
    errors = []
    if allow_missing_data and not index_path.exists():
        print("尚无 data/figures.json，跳过索引和图片校验。")
    else:
        try:
            missing_assets = set() if allow_remote_assets else None
            index, index_errors = _check_index(root, index_path, missing_assets=missing_assets)
            errors.extend(f"data/figures.json  {error}" for error in index_errors)
            if missing_assets:
                _report_missing_assets(root, len(missing_assets))
        except (OSError, ValueError) as exc:
            errors.append(f"data/figures.json  {exc}")

    figure_count = len(index.figures) if index is not None else None
    for relative, check in (
        ("data/stats.json", partial(_check_tier_stats, index=index)),
        ("data/venue_anatomy.json", _check_venue_anatomy),
        ("data/font_stats.json", partial(_check_font_stats, expected_total=figure_count)),
        ("web/templates/blueprints.json", _check_blueprints),
    ):
        path = root / relative
        if not path.exists():
            continue
        try:
            errors.extend(f"{relative}  {error}" for error in check(path))
        except (OSError, ValueError) as exc:
            errors.append(f"{relative}  {exc}")
    return errors


def _check_pages(root: Path) -> list[str]:
    """源码入口统一放在 web/，发布包入口统一放在站点根目录。"""
    source = {name for name in PAGE_NAMES if (root / "web" / name).is_file()}
    published = {name for name in PAGE_NAMES if (root / name).is_file()}
    missing = set(PAGE_NAMES) - source - published
    errors = [f"{name}  缺少页面入口" for name in sorted(missing)]
    if source and published:
        errors.append("页面入口应统一放在 web/ 或站点根目录，不能混放或重复。")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="待校验的站点根目录，默认为仓库根目录")
    parser.add_argument("--allow-missing-data", action="store_true", help="首次采集前允许缺少索引文件")
    parser.add_argument(
        "--allow-remote-assets", action="store_true", help="允许本地缺少 assets/thumbs/ 下的 WebP，仍检查路径和已有文件"
    )
    args = parser.parse_args(argv)
    errors = validate_data(
        args.root, allow_missing_data=args.allow_missing_data, allow_remote_assets=args.allow_remote_assets
    )
    errors.extend(_check_pages(args.root))
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("页面入口和数据校验通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
