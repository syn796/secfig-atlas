"""离线检索 SecFig Atlas 的论文配图、章节篇幅、字体和色板。"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import median
from typing import get_args

from .models import (
    CATEGORY_CATALOG,
    PAPER_TIER_CATALOG,
    VENUE_CATALOG,
    VENUE_TIER_CATALOG,
    VISUAL_PATTERN_CATALOG,
    ChartSubtype,
    infer_paper_tier,
    infer_venue_tier,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_LIMIT = 5
MIN_RECOMMENDED_PT = 8.0
LAYOUT_NAMES = {"single_column": "单栏", "double_column": "双栏通栏", "full_page": "整页"}


def _read(filename: str) -> dict:
    """只读本次查询所需的索引，不导入 PDF 提取器。"""
    try:
        data = json.loads((DATA_DIR / filename).read_bytes())
    except ValueError as exc:
        raise ValueError(f"{filename} 解析失败，{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{filename} 顶层须为 JSON 对象")
    return data


def _figures(args: argparse.Namespace) -> list[dict]:
    figures = _read("figures.json")["figures"]
    if not isinstance(figures, list) or not all(isinstance(f, dict) for f in figures):
        raise ValueError("figures.json 的 figures 须为配图对象数组")
    return [
        f for f in figures
        if (not args.venue or f["venue"] == args.venue)
        and (not args.pattern or f["visual_pattern"] == args.pattern)
    ]


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _search_text(f: dict) -> str:
    """和画廊一样，关键词可跨字段命中，包括主次方向的中英文名。"""
    fields = [
        f["title"], *f.get("authors", []), f.get("caption", ""), *f.get("tags", []),
        f["venue"], f["venue_name"], VENUE_CATALOG[f["venue"]]["short"], str(f["year"]),
    ]
    for key in (f["visual_pattern"], f["category"], *f.get("secondary_categories", [])):
        label = VISUAL_PATTERN_CATALOG.get(key) or CATEGORY_CATALOG[key]
        fields.extend((key, label["zh"], label["en"]))
    return _normalize(" ".join(fields))


def _colors(f: dict) -> list[str]:
    return [
        color["hex"].upper() for color in f.get("palette", [])
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", color.get("hex", ""))
    ]


def _rank(f: dict, palette: bool) -> tuple:
    tier = PAPER_TIER_CATALOG[f["paper_tier"]]["rank"]
    score = -f["quality_score"]
    if palette:
        # 配色推荐先看原图质量，同分时优先保留覆盖更多色系的样例。
        hues = {c.get("hue_group") for c in f["palette"]}
        return score, -len(hues), tier, f["figure_id"]
    return tier, score, f["figure_id"]


def _reference_row(f: dict, colors: list[str], palette: bool) -> dict:
    """两种检索共用同一组出处字段，完整配图另带图注和审稿要点。"""
    row = {k: f[k] for k in (
        "figure_id", "paper_id", "venue", "venue_name", "year", "title", "paper_url",
        "paper_tier", "venue_tier", "figure_number", "quality_score", "visual_pattern", "thumb_path",
    )}
    row.update(
        palette=colors, colorblind_safe=f.get("colorblind_safe"),
        awards=f.get("awards", []), artifact_badges=f.get("artifact_badges", []),
    )
    if not palette:
        info = f.get("font_info") or {}
        row.update(
            category=f["category"], secondary_categories=f.get("secondary_categories", []),
            authors=f.get("authors", []), tags=f.get("tags", []), caption=f.get("caption", ""),
            page_number=f.get("page_number"), column_layout=f.get("column_layout"),
            reviewer_notes=f.get("reviewer_notes", []), primary_font=info.get("primary_font"),
            median_size_pt=info.get("font_size_pt", {}).get("median"),
            chart_style=f.get("chart_style"),
        )
    return row


def _references(args: argparse.Namespace) -> list[dict]:
    """先筛选和排序，再按色值集合去重、截断，保留每套色板的最佳出处。"""
    palette = args.command == "palette"
    terms = [] if palette else _normalize(args.keyword).split()
    matches = []
    for f in _figures(args):
        # 旧版索引缺分级时才推断，保留已发布的分级。
        if "paper_tier" not in f:
            f["paper_tier"] = infer_paper_tier(f.get("awards", []), f.get("artifact_badges", []))
        if "venue_tier" not in f:
            f["venue_tier"] = infer_venue_tier(f["venue"])
        if args.tier and f["paper_tier"] != args.tier:
            continue
        if palette:
            if not args.venue and f["venue_tier"] not in ("big4", "top_specialized"):
                continue
            if args.colorblind_only and f.get("colorblind_safe") is not True:
                continue
            if f["quality_score"] <= 0 or len(f.get("palette", [])) != 5:
                continue
        else:
            if args.chart_subtype and (
                f["visual_pattern"] != "data_chart"
                or (f.get("chart_style") or {}).get("chart_subtype") != args.chart_subtype
            ):
                continue
            if args.year is not None and f["year"] != args.year:
                continue
            if args.venue_tier and f["venue_tier"] != args.venue_tier:
                continue
            if args.category and args.category not in (f["category"], *f.get("secondary_categories", [])):
                continue
            if terms:
                text = _search_text(f)
                if not all(term in text for term in terms):
                    continue
        matches.append(f)

    rows = []
    seen = set()
    for f in sorted(matches, key=lambda item: _rank(item, palette)):
        colors = _colors(f)
        if palette:
            key = frozenset(colors)
            if len(key) != 5 or key in seen:
                continue
            seen.add(key)
        rows.append(_reference_row(f, colors, palette))
        if len(rows) == args.limit:
            break
    return rows


def _anatomy(args: argparse.Namespace) -> list[dict]:
    data = _read("venue_anatomy.json")
    labels = data["section_catalog"]
    rows = []
    for venue, stats in data["venues"].items():
        if args.venue and args.venue != venue:
            continue
        row = {k: v for k, v in stats.items() if k != "sample_papers"}
        row["venue"] = venue
        row["section_stats"] = {
            key: {**values, "zh": labels.get(key, {}).get("zh", key)}
            for key, values in stats["section_stats"].items()
        }
        rows.append(row)
    return rows


def _font_group(figures: list[dict]) -> dict:
    """按 font_analyzer 的口径计算交叉分组，跳过未分析的图，每图计一次。"""
    families = Counter()
    raster = 0
    for f in figures:
        info = f.get("font_info") or {}
        if info.get("text_layer") == "vector_text":
            families[info["primary_font"]] += 1
        elif info.get("text_layer") == "raster_or_outlined":
            raster += 1
    vector = families.total()
    analyzed = vector + raster
    return {
        "total_figures": len(figures), "analyzed_figures": analyzed, "vector_text_count": vector,
        "vector_text_pct": round(100 * vector / analyzed, 2) if analyzed else None,
        "top_fonts": [
            {"family": family, "count": n, "share_pct": round(100 * n / vector, 2)}
            for family, n in families.most_common(5)
        ],
    }


def _typography(args: argparse.Namespace) -> dict:
    # 汇总表没有会议与图式的交叉项，也不能由分桶反推精确中位数。
    if args.venue and args.pattern:
        figures = _figures(args)
        group = _font_group(figures)
    else:
        stats = _read("font_stats.json")
        if args.venue:
            group = stats["by_venue"].get(args.venue)
        elif args.pattern:
            group = stats["by_visual_pattern"].get(args.pattern)
        else:
            group = stats
        if group is None:
            group = _font_group([])
        figures = []
        if group["vector_text_count"] and (DATA_DIR / "figures.json").exists():
            figures = _figures(args)

    sizes = []
    for f in figures:
        info = f.get("font_info") or {}
        size = info.get("font_size_pt", {}).get("median")
        if info.get("text_layer") == "vector_text" and size is not None:
            sizes.append(size)
    # 两份索引覆盖数不一致时，不把部分样本的字号当作整组的中位数。
    observed = None
    if sizes and len(sizes) == group["vector_text_count"] and len(figures) == group["total_figures"]:
        observed = round(median(sizes), 3)
    return {
        "venue": args.venue, "visual_pattern": args.pattern,
        "total_figures": group["total_figures"], "analyzed_figures": group["analyzed_figures"],
        "vector_text_count": group["vector_text_count"], "vector_text_pct": group["vector_text_pct"],
        "top_fonts": group["top_fonts"][:5],
        "median_size_pt": observed,
        "recommended_size_pt": max(MIN_RECOMMENDED_PT, observed) if observed is not None else None,
    }


def _show_references(rows: list[dict], palette: bool) -> None:
    for i, row in enumerate(rows, 1):
        print(f"{i}. {row['title']} · {row['venue_name']} {row['year']} · 图 {row['figure_number']}")
        tier = PAPER_TIER_CATALOG[row["paper_tier"]]["zh"]
        pattern = VISUAL_PATTERN_CATALOG[row["visual_pattern"]]["zh"]
        print(f"   {tier} · {pattern} · 质量分 {row['quality_score']:g}")
        if palette:
            check = {True: "通过", False: "有风险", None: "未检查"}[row["colorblind_safe"]]
            print(f"   {' '.join(row['palette'])} · 红绿初筛 {check}")
            print(f"   原文 {row['paper_url']}")
            continue
        awards = "、".join(row["awards"]) or "未记录"
        badges = "、".join(row["artifact_badges"]) or "未记录"
        categories = [row["category"], *row["secondary_categories"]]
        directions = "、".join(CATEGORY_CATALOG[key]["zh"] for key in categories)
        print(f"   {LAYOUT_NAMES.get(row['column_layout'], '栏型未知')} · {directions}")
        print(f"   奖项 {awards} · 制品徽章 {badges}")
        size = row["median_size_pt"]
        size_text = f"{size:g} pt" if size is not None else "无可测字号"
        print(f"   主字体 {row['primary_font'] or '未知'} · 图内中位字号 {size_text}")
        if style := row["chart_style"]:
            print("   图表样式（chart_style）")
            fields = [f"{key}={value}" for key, value in style.items()]
            for start in range(0, len(fields), 4):
                print("     " + " · ".join(fields[start:start + 4]))
        print(f"   色板 {' '.join(row['palette']) or '无记录'}")
        for note in row["reviewer_notes"]:
            print(f"   审稿要点 {note}")
        print(f"   缩略图 {row['thumb_path']}")


def _show_anatomy(rows: list[dict]) -> None:
    print("来源          样本数    平均总页数    正文页数    参考文献页数")
    for r in rows:
        print(
            f"{r['venue']:<12}{r['paper_count']:>8}{r['avg_total_pages']:>14.2f}"
            f"{r['avg_body_pages']:>12.2f}{r['avg_references_pages']:>16.2f}"
        )
    for r in rows:
        sections = r["section_stats"]
        print(f"\n{r['name']} · 正文篇幅参考（各章字数占比的样本均值）")
        print("、".join(f"{s['zh']} {s['avg_share_pct']:g}%" for s in sections.values()))
        for item in r["common_outlines"]:
            outline = " → ".join(sections[key]["zh"] for key in item["outline"])
            print(f"   常见骨架（{item['count']} 篇，{item['share_pct']:g}%）{outline}")


def _show_typography(row: dict) -> None:
    venue = VENUE_CATALOG[row["venue"]]["short"] if row["venue"] else "全部来源"
    pattern = VISUAL_PATTERN_CATALOG[row["visual_pattern"]]["zh"] if row["visual_pattern"] else "全部图式"
    print(f"{venue} · {pattern} · 共 {row['total_figures']} 张图")
    pct = row["vector_text_pct"]
    ratio = f"{pct:g}%" if pct is not None else "无已分析样本"
    print(f"含矢量文字的图占比 {ratio}（{row['vector_text_count']}/{row['analyzed_figures']} 张已分析）")
    if row["top_fonts"]:
        print("常用主字体（占含矢量文字配图的比例）")
    for item in row["top_fonts"]:
        print(f"   {item['family']} · {item['count']} 张 · {item['share_pct']:g}%")
    if row["median_size_pt"] is None:
        print("缺少完整的逐图字号，无法计算中位数。")
    else:
        print(f"逐图字号的中位数 {row['median_size_pt']:g} pt · 建议排版中位字号 {row['recommended_size_pt']:g} pt")


def _positive(value: str) -> int:
    if not value.isdecimal() or int(value) < 1:
        raise argparse.ArgumentTypeError("须为正整数")
    return int(value)


def _parse(argv: list[str]) -> argparse.Namespace:
    class Parser(argparse.ArgumentParser):
        def error(self, message: str) -> None:
            if "--json" in argv:
                self.exit(2, json.dumps({"error": message}, ensure_ascii=False) + "\n")
            super().error(message)

    parser = Parser(prog="uv run python -m pipeline.query", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("figures", "检索配图，优先显示获奖论文，同级按质量分降序"),
        ("anatomy", "对比各来源的平均页数、章节占比与常见骨架"),
        ("typography", "查询主字体前五名、矢量文字占比和字号建议"),
        ("palette", "推荐可追溯的五色色板，默认从四大和细分领域顶会按质量分选取"),
    ):
        sub = commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        sub.add_argument("--venue", type=str.lower, choices=VENUE_CATALOG, metavar="ID",
                         help="会议、期刊或归档标识，可选 %(choices)s")
        sub.add_argument("--json", action="store_true", help="输出 JSON，错误写入标准错误流")
        if name != "anatomy":
            sub.add_argument("--pattern", choices=VISUAL_PATTERN_CATALOG, metavar="ID", help="视觉图式，可选 %(choices)s")
        if name in ("figures", "palette"):
            sub.add_argument("--tier", choices=PAPER_TIER_CATALOG, metavar="ID", help="论文分级，可选 %(choices)s")
            sub.add_argument("--limit", type=_positive, default=DEFAULT_LIMIT, help="最多返回的条数（默认 %(default)s）")
        if name == "figures":
            sub.add_argument("--year", type=_positive, help="发表年份")
            sub.add_argument("--chart-subtype", choices=get_args(ChartSubtype), metavar="ID",
                             help="图表子类型，可选 %(choices)s")
            sub.add_argument("--category", choices=CATEGORY_CATALOG, metavar="ID", help="主次研究方向，可选 %(choices)s")
            sub.add_argument("--venue-tier", choices=VENUE_TIER_CATALOG, metavar="ID", help="来源分级，可选 %(choices)s")
            sub.add_argument("--keyword", default="", help="题名、作者、图注、标签等，空格分词并同时匹配")
        if name == "palette":
            sub.add_argument("--colorblind-only", action="store_true", help="只选通过红绿用色初筛的图")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "anatomy":
            result = _anatomy(args)
        elif args.command == "typography":
            result = _typography(args)
        else:
            result = _references(args)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        elif not result or (args.command == "typography" and not result["total_figures"]):
            print("未找到匹配的样本。")
        elif args.command == "anatomy":
            _show_anatomy(result)
        elif args.command == "typography":
            _show_typography(result)
        else:
            _show_references(result, args.command == "palette")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        message = f"无法读取图谱数据，{exc}"
        print(json.dumps({"error": message}, ensure_ascii=False) if args.json else message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # Windows 重定向到管道时也要能输出完整的中文、论文题名和数学符号。
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
