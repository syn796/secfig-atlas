"""用临时图谱验证检索条件、统计口径和命令行输出。"""

import json
import sys
from pathlib import Path

import pytest

# 直接运行 pytest 时也能从仓库根目录导入管线。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import query
from pipeline.font_analyzer import aggregate_font_stats
from pipeline.models import VENUE_CATALOG, FigureItem, GalleryIndex

COLORS = ["#194975", "#478584", "#E8B052", "#A6487B", "#434343"]
BITMAP = {"text_layer": "raster_or_outlined", "primary_font": "Raster / Outlined"}


def _vector(family, size):
    return {"text_layer": "vector_text", "primary_font": family, "font_size_pt": {"median": size}}


def _figure(key, score, *, venue="ndss", colors=COLORS, **fields):
    return FigureItem(
        figure_id=f"{key}-fig1", paper_id=key, title=f"Study {key}", quality_score=score,
        venue=venue, venue_name=VENUE_CATALOG[venue]["name"], year=fields.pop("year", 2025),
        paper_url=f"https://example.org/{key}", figure_number=1, page_number=2,
        category=fields.pop("category", "system_arch"), visual_pattern=fields.pop("visual_pattern", "framework"),
        aspect_ratio=2, width=800, height=400, thumb_path=f"thumbs/{key}.webp", preview_path=f"{key}.webp",
        palette=[{"hex": color, "ratio": 1 / len(colors)} for color in colors], **fields,
    )


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    monkeypatch.setattr(query, "DATA_DIR", tmp_path)
    # 同一会议和图式的交集内包含两张矢量图、一张位图和一张未分析的图。
    figures = [
        _figure("chart", 99, year=2024, visual_pattern="data_chart", font_info=_vector("Times", 12),
                colors=["#111111", *COLORS[1:]]),
        _figure("audit", 94, awards=["Best Paper"], category="threat_model", column_layout="single_column",
                secondary_categories=["llm_ai_sec"], authors=["Yu Chen"], tags=["Enclave"],
                caption="Roles and permissions", reviewer_notes=["核对信任边界。"], font_info=_vector("Arial", 7)),
        _figure("risk", 96, awards=["Distinguished Paper"], colorblind_safe=False,
                colors=["#DD0000", "#00CC00", *COLORS[2:]], font_info=_vector("Arial", 8)),
        _figure("repeat", 87, awards=["Honorable Mention"], colors=COLORS[::-1], font_info=BITMAP),
        _figure("short", 100, colors=COLORS[:4]),
        _figure("artifact", 95, venue="usenix_sec", artifact_badges=["Available"],
                colors=["#222222", *COLORS[1:]], font_info=_vector("Times", 10)),
        _figure("privacy", 97, venue="popets", visual_pattern="taxonomy",
                colors=["#333333", *COLORS[1:]], font_info=BITMAP),
        _figure("journal", 100, venue="ieee_tifs", visual_pattern="architecture"),
        _figure("archive", 100, venue="iacr_eprint", visual_pattern="conceptual"),
    ]
    index = GalleryIndex(total_figures=len(figures), total_papers=len(figures), figures=figures)
    (tmp_path / "figures.json").write_text(index.model_dump_json(), encoding="utf-8")
    stats = aggregate_font_stats(index.model_dump()["figures"])
    (tmp_path / "font_stats.json").write_text(json.dumps(stats), encoding="utf-8")
    venue = {
        "name": "NDSS", "paper_count": 4, "avg_total_pages": 18, "avg_body_pages": 14,
        "avg_references_pages": 3, "avg_appendix_pages": 1,
        "section_stats": {"design": {"avg_share_pct": 25, "avg_est_pages": 3.5, "presence_pct": 75}},
        "common_outlines": [{"outline": ["design"], "count": 1, "share_pct": 25}], "sample_papers": [],
    }
    anatomy = {
        "section_catalog": {"design": {"zh": "系统设计与方法", "en": "Design & Methodology"}},
        "venues": {"ndss": venue, "acm_ccs": dict(venue, name="ACM CCS", common_outlines=[])},
    }
    (tmp_path / "venue_anatomy.json").write_text(json.dumps(anatomy), encoding="utf-8")
    return tmp_path


@pytest.fixture
def run_json(atlas, capsys):
    def run(*args):
        assert query.main([*args, "--json"]) == 0
        captured = capsys.readouterr()
        assert not captured.err
        return json.loads(captured.out)

    return run


def test_figures_combined_filters_and_details(run_json):
    [item] = run_json(
        "figures", "--venue", "ndss", "--year", "2025", "--pattern", "framework",
        "--category", "llm_ai_sec", "--tier", "best_paper", "--venue-tier", "big4",
        "--keyword", "AUDIT chen Permissions enclave 威胁模型 Framework", "--limit", "1",
    )
    assert item["title"] == "Study audit" and item["category"] == "threat_model"
    assert item["awards"] == ["Best Paper"] and item["visual_pattern"] == "framework"
    assert item["column_layout"] == "single_column"
    assert item["primary_font"] == "Arial" and item["median_size_pt"] == 7
    assert item["palette"] == COLORS and item["reviewer_notes"] == ["核对信任边界。"]
    assert item["thumb_path"] == "thumbs/audit.webp"


@pytest.mark.parametrize(("args", "expected"), [
    (["--limit", "4"], ["risk", "audit", "repeat", "artifact"]),
    (["--venue", "ndss", "--tier", "main_track"], ["short", "chart"]),
    (["--year", "2024"], ["chart"]),
    (["--pattern", "taxonomy"], ["privacy"]),
    (["--category", "llm_ai_sec"], ["audit"]),
    (["--venue-tier", "top_journal"], ["journal"]),
    (["--venue-tier", "preprint"], ["archive"]),
    (["--keyword", "audit missing"], []),
    (["--keyword", "ＡＵＤＩＴ  威胁模型"], ["audit"]),
    (["--venue", "ndss", "--venue-tier", "top_specialized"], []),
])
def test_figures_filter_and_rank(run_json, args, expected):
    assert [row["paper_id"] for row in run_json("figures", *args)] == expected


def test_figures_keep_partial_palette_without_inventing_sizes(run_json):
    [item] = run_json("figures", "--keyword", "short")
    assert item["palette"] == COLORS[:4]
    assert item["median_size_pt"] is None


def test_legacy_index_infers_tiers_from_badges_and_venue(atlas, run_json):
    path = atlas / "figures.json"
    index = json.loads(path.read_bytes())
    for item in index["figures"]:
        del item["paper_tier"], item["venue_tier"]
    path.write_text(json.dumps(index), encoding="utf-8")
    [row] = run_json("figures", "--tier", "artifact_certified", "--venue-tier", "big4")
    assert row["paper_id"] == "artifact" and row["artifact_badges"] == ["Available"]


def test_anatomy_compare_filter_and_no_samples(run_json):
    assert {row["venue"] for row in run_json("anatomy")} == {"ndss", "acm_ccs"}
    [row] = run_json("anatomy", "--venue", "ndss")
    assert row["name"] == "NDSS" and row["paper_count"] == 4
    assert (row["avg_total_pages"], row["avg_body_pages"], row["avg_references_pages"]) == (18, 14, 3)
    assert row["section_stats"]["design"]["avg_share_pct"] == 25
    assert row["common_outlines"][0]["outline"] == ["design"]
    assert "sample_papers" not in row
    assert run_json("anatomy", "--venue", "raid") == []


@pytest.mark.parametrize(("args", "total", "pct", "median"), [
    ([], 9, 66.67, 9),
    (["--venue", "ndss"], 5, 75, 8),
    (["--pattern", "data_chart"], 1, 100, 12),
    (["--venue", "popets", "--pattern", "taxonomy"], 1, 0, None),
    (["--venue", "ndss", "--pattern", "taxonomy"], 0, None, None),
])
def test_typography_scopes_and_empty_denominators(run_json, args, total, pct, median):
    stats = run_json("typography", *args)
    assert stats["total_figures"] == total and stats["vector_text_pct"] == pct
    assert stats["median_size_pt"] == median
    if median is None:
        assert stats["top_fonts"] == []


def test_typography_intersection_excludes_skipped_and_separates_advice(run_json):
    stats = run_json("typography", "--venue", "ndss", "--pattern", "framework")
    assert stats["total_figures"] == 4 and stats["analyzed_figures"] == 3
    assert stats["vector_text_count"] == 2 and stats["vector_text_pct"] == 66.67
    assert stats["top_fonts"] == [{"family": "Arial", "count": 2, "share_pct": 100}]
    assert stats["median_size_pt"] == 7.5 and stats["recommended_size_pt"] >= 8


def test_typography_partial_backfill_keeps_summary_without_guessing_median(atlas, run_json):
    # 字体汇总已完成，但逐图索引少回填了一张矢量文字图。
    path = atlas / "figures.json"
    index = json.loads(path.read_bytes())
    index["figures"][0]["font_info"] = None
    path.write_text(json.dumps(index), encoding="utf-8")
    stats = run_json("typography")
    assert stats["vector_text_count"] == 4 and stats["vector_text_pct"] == 66.67
    assert stats["median_size_pt"] is None


def test_typography_summary_without_figure_index(atlas, run_json, tmp_path, monkeypatch):
    # 只部署字体汇总时，仍可查单项统计，不能用字号区间反推精确中位数。
    summary = tmp_path / "summary"
    summary.mkdir()
    (summary / "font_stats.json").write_bytes((atlas / "font_stats.json").read_bytes())
    monkeypatch.setattr(query, "DATA_DIR", summary)
    stats = run_json("typography", "--venue", "ndss")
    assert stats["vector_text_pct"] == 75 and stats["top_fonts"][0]["family"] == "Arial"
    assert stats["median_size_pt"] is None and stats["recommended_size_pt"] is None


def test_palette_filters_before_limit_and_preserves_source(run_json):
    [row] = run_json(
        "palette", "--venue", "ndss", "--pattern", "framework", "--tier", "best_paper",
        "--colorblind-only", "--limit", "1",
    )
    assert row["colorblind_safe"] is True and row["palette"] == COLORS
    assert row["title"] == "Study audit" and row["figure_id"] == "audit-fig1"
    assert row["paper_url"] == "https://example.org/audit"


def test_palette_quality_order_deduplication_and_sources(run_json):
    rows = run_json("palette", "--limit", "20")
    assert [row["paper_id"] for row in rows] == ["chart", "privacy", "risk", "artifact", "audit"]
    assert [row["paper_id"] for row in run_json("palette", "--venue", "ndss", "--limit", "2")] == ["chart", "risk"]
    assert run_json("palette", "--venue", "ieee_tifs")[0]["paper_id"] == "journal"
    assert run_json("palette", "--tier", "honorable_mention")[0]["paper_id"] == "repeat"
    assert run_json("palette", "--pattern", "sequence") == []


@pytest.mark.parametrize("colors", [
    [*COLORS, COLORS[0]], [*COLORS[:4], COLORS[2].lower()], [*COLORS[:4], "#ZZZZZZ"],
])
def test_palette_requires_exactly_five_distinct_hex_colors(atlas, run_json, colors):
    item = _figure("invalid", 99, colors=colors)
    index = GalleryIndex(total_figures=1, total_papers=1, figures=[item])
    (atlas / "figures.json").write_text(index.model_dump_json(), encoding="utf-8")
    assert run_json("palette") == []


@pytest.mark.parametrize(("args", "expected"), [
    (["figures", "--keyword", "audit"], "thumbs/audit.webp"),
    (["figures", "--keyword", "audit"], "单栏"),
    (["anatomy"], "系统设计与方法"),
    (["typography", "--venue", "ndss"], "Arial"),
    (["palette", "--tier", "best_paper", "--colorblind-only"], COLORS[0]),
])
def test_text_output(atlas, capsys, args, expected):
    assert query.main(args) == 0
    assert expected in capsys.readouterr().out


@pytest.mark.parametrize("args", [
    ["figures", "--limit", "0"], ["palette", "--limit", "-1"], ["figures", "--year", "old"],
    ["figures", "--tier", "big4"], ["figures", "--venue-tier", "main_track"],
    ["figures", "--category", "framework"], ["typography", "--pattern", "unknown"],
    ["anatomy", "--venue", "unknown"],
])
def test_invalid_arguments(capsys, args):
    with pytest.raises(SystemExit) as exc:
        query.main([*args, "--json"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and json.loads(captured.err)["error"]


@pytest.mark.parametrize("content", [None, "{", "[]", '{"figures": [null]}'])
def test_missing_or_broken_index(tmp_path, monkeypatch, capsys, content):
    monkeypatch.setattr(query, "DATA_DIR", tmp_path)
    if content is not None:
        (tmp_path / "figures.json").write_text(content, encoding="utf-8")
    assert query.main(["figures", "--json"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and json.loads(captured.err)["error"]
