"""用合成调色板与双栏论文验证视觉风格统计的计数、分母和输出契约。"""

import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import pymupdf as fitz
import pytest

# 直接运行 pytest 时也能从仓库根目录导入管线。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import style_analyzer as style


def _palette(*pairs):
    return [{"hex": code, "ratio": ratio} for code, ratio in pairs]


@pytest.mark.parametrize(("code", "bucket"), [
    ("#FFFFFF", None), ("#F4F5F6", None), ("#000000", None),
    ("#EFEFEF", "light_gray"), ("#F0F0F0", None),
    ("#E6FAE6", "light_gray"), ("#E7FAE7", None),
    ("#313131", "charcoal"), ("#808080", "slate"), ("#DDDDDD", "light_gray"),
    ("#2B6CB0", "blue"), ("#008C8C", "teal"), ("#DD6B20", "orange"),
    ("#C53030", "red"), ("#2F855A", "green"), ("#805AD5", "purple"),
    ("#FFF1CC", "yellow"),
])
def test_color_buckets(code, bucket):
    assert style._color_bucket(code) == bucket


def test_palette_counts_and_combos():
    # 第一张蓝色面积相加后超过橙色，第二张顺序相反，仍应识别为同一方案。
    figures = [
        {"colorblind_safe": True, "palette": _palette(
            ("#2B6CB0", 0.21), ("#2C6DB1", 0.20), ("#DD6B20", 0.35), ("#999999", 0.24),
        )},
        {"colorblind_safe": False, "palette": _palette(
            ("#dd6b20", 0.56), ("#2b6cb0", 0.28), ("#BBBBBB", 0.16),
        )},
        {"colorblind_safe": True, "palette": _palette(
            ("#888888", 0.24), ("#777777", 0.13), ("#FF0000", 0.26), ("#00FF00", 0.18),
            ("#FAFAFA", 0.19),
        )},
    ]
    stats = style._color_stats(figures)
    assert stats["avg_colors_per_figure"] == 3.67
    assert stats["colorblind_safe_pct"] == 66.67
    colors = {item["name_en"]: item for item in stats["top_colors"]}
    assert colors["Academic Blue"] == {
        "hex": "#2B6CB0", "name_zh": "学术蓝", "name_en": "Academic Blue", "hue_group": "blue",
        "figure_count": 2, "figure_share_pct": 66.67, "avg_ratio": 0.345,
    }
    assert colors["Slate Gray"]["figure_count"] == 2
    assert colors["Slate Gray"]["avg_ratio"] == 0.305
    combos = {item["combo_id"]: item for item in stats["top_combos"]}
    assert set(combos) == {"blue+orange", "blue+orange+neutral", "red+neutral", "red+green+neutral"}
    assert combos["blue+orange"] == {
        "combo_id": "blue+orange", "label_zh": "学术蓝 + 琥珀橙",
        "label_en": "Academic Blue + Amber Orange", "hexes": ["#2B6CB0", "#DD6B20"],
        "count": 2, "share_pct": 66.67, "colorblind_safe_rate": 50,
    }
    assert combos["blue+orange+neutral"]["count"] == 2
    assert combos["red+neutral"]["colorblind_safe_rate"] == 100
    assert style._color_stats(figures[::-1]) == stats


def test_representative_is_an_observed_color_and_neutrals_share_a_hue():
    # 同频时选近色簇中的真实颜色，真实频数更高时以原色频数为准。
    counts = Counter(["#0011EE", "#2B6CB0", "#2C6DB1"])
    assert style._representative(counts) == "#2B6CB0"
    counts["#0011EE"] += 1
    assert style._representative(counts) == "#0011EE"
    stats = style._color_stats([{"colorblind_safe": False, "palette": _palette(
        ("#000000", 0.1), ("#FFFFFF", 0.1), ("#333333", 0.2), ("#777777", 0.3), ("#DDDDDD", 0.3),
    )}])
    assert stats["avg_colors_per_figure"] == 3
    assert len(stats["top_colors"]) == 3
    assert stats["top_combos"] == []
    assert stats["colorblind_safe_pct"] == 0


@pytest.fixture
def paper(tmp_path):
    """左图四条横竖线，右图一个实线矩形，次页为旋转后的纯填充图。"""
    path = tmp_path / "pdfs" / "paper.pdf"
    path.parent.mkdir()
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=700)
        page.draw_line((35, 55), (265, 55), width=8, dashes="[1 1] 0")
        page.draw_line((40, 120), (250, 120), width=0.5)
        page.draw_line((40, 120), (40, 220), width=1.0)
        page.draw_line((40, 220), (250, 220), width=1.8)
        page.draw_line((250, 120), (250, 220), width=2.2, dashes="[3 2] 0")
        page.draw_line((50, 170), (200, 170), width=0.01)
        page.draw_line((50, 180), (200, 180), width=12.1, dashes="[3 2] 0")
        page.draw_rect((60, 138, 130, 155), color=None, fill=(1, 0, 0))
        page.draw_rect((330, 120, 550, 220), width=2.0)
        page.insert_text((35, 241), "Figure 1: Left plot")
        page.insert_text((330, 241), "Fig. 2. Right plot")
        page = doc.new_page(width=600, height=700)
        page.insert_text((45, 100), "Figure 3: Filled region")
        page.draw_rect((35, 120, 565, 270), color=None, fill=(0, 0, 1))
        page.set_rotation(90)
        doc.save(path)
    return path


def test_drawings_and_interpolated_percentiles(paper):
    rows = style._paper_strokes((paper, {
        1: [(0, 1, None), (1, 2, None), (2, None, [35, 110, 270, 230])],
        2: [(3, 3, None)],
    }))
    assert rows[0] == rows[2] == style._Strokes(Counter([0.5, 1.0, 1.8, 2.2]), 1)
    assert rows[1] == style._Strokes(Counter([2.0]), 0)
    assert rows[3] == style._Strokes()
    left = style._stroke_stats([rows[0]])
    assert [left[key] for key in ("p25_pt", "median_pt", "p75_pt", "mean_pt")] == [0.88, 1.4, 1.9, 1.38]
    assert left["dashed_figure_pct"] == 100
    assert left["dashed_stroke_pct"] == 25
    assert [(b["key"], b["count"], b["share_pct"]) for b in left["width_buckets"]] == [
        ("hairline", 1, 25), ("standard", 1, 25), ("medium", 1, 25), ("heavy", 1, 25),
    ]
    combined = style._stroke_stats([rows[0], rows[1], rows[3]])
    assert combined["vector_stroke_figures"] == 2
    assert combined["vector_stroke_pct"] == 66.67
    assert combined["total_strokes_analyzed"] == 5
    assert combined["dashed_figure_pct"] == 50
    assert combined["dashed_stroke_pct"] == 20
    assert combined["median_pt"] == 1.8
    assert combined["mean_pt"] == 1.5


def test_actual_pdf_width_boundaries(tmp_path):
    path = tmp_path / "limits.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        for i, width in enumerate((0.049, 0.05, 0.599, 0.6, 1.199, 1.2, 2.0, 2.001, 12.0, 12.001)):
            page.draw_line((50, 60 + i * 15), (200, 60 + i * 15), width=width)
        doc.save(path)
    row = style._paper_strokes((path, {1: [(0, None, [25, 25, 225, 225])]}))[0]
    stats = style._stroke_stats([row])
    assert stats["total_strokes_analyzed"] == 8
    assert [b["count"] for b in stats["width_buckets"]] == [2, 2, 2, 2]
    assert stats["dashed_stroke_pct"] == 0


def test_offset_captions_do_not_duplicate_strokes(tmp_path):
    """左右图注错开 60 pt，右图的自动框会囊括左栏的虚线矩形。"""
    path = tmp_path / "columns.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=700)
        page.draw_rect((40, 120, 250, 200), width=0.5, dashes="[3 2] 0")
        page.draw_line((40, 200), (40, 255), width=1.0)
        page.draw_rect((330, 120, 550, 200), width=1.8)
        page.insert_text((40, 280), "Figure 1: Left plot")
        page.insert_text((330, 220), "Figure 2: Right plot")
        doc.save(path)
    # 反转索引顺序，验证依照图注位置确定左右栏。
    rows = style._paper_strokes((path, {1: [(0, 2, None), (1, 1, None)]}))
    assert rows[0] == style._Strokes(Counter([1.8]), 0)
    assert rows[1] == style._Strokes(Counter([0.5, 1.0]), 1)
    assert style._stroke_stats(list(rows.values()))["dashed_figure_pct"] == 50


def test_parallel_cli_contract_and_unchanged_index(paper, tmp_path):
    (paper.parent / "other.pdf").write_bytes(paper.read_bytes())
    index = tmp_path / "figures.json"
    output = tmp_path / "style_stats.json"
    figures = [
        {"paper_id": "paper", "page_number": 1, "figure_number": 1, "visual_pattern": "data_chart",
         "palette": _palette(("#2B6CB0", 0.6), ("#DD6B20", 0.4)), "colorblind_safe": True},
        {"paper_id": "paper", "page_number": 1, "figure_number": 2, "visual_pattern": "framework",
         "palette": [], "colorblind_safe": True},
        {"paper_id": "other", "page_number": 2, "figure_number": 3, "visual_pattern": "framework",
         "palette": _palette(("#BBBBBB", 1)), "colorblind_safe": False},
    ]
    original = json.dumps({"figures": figures, "total_figures": 3}).encode()
    index.write_bytes(original)
    assert style.main([
        "--figures", str(index), "--cache-dir", str(paper.parent), "--output", str(output), "--workers", "2",
    ]) == 0
    assert index.read_bytes() == original
    report = json.loads(output.read_bytes())
    assert set(report) == {"generated_at", "total_figures", "overall", "by_visual_pattern"}
    assert datetime.fromisoformat(report["generated_at"]).tzinfo is not None
    assert report["total_figures"] == report["overall"]["figure_count"] == 3
    groups = report["by_visual_pattern"]
    assert set(groups) == {"data_chart", "framework", "pipeline", "conceptual", "architecture", "sequence", "taxonomy"}
    assert all(group.keys() == report["overall"].keys() for group in groups.values())
    assert groups["framework"]["strokes"]["vector_stroke_pct"] == 50
    assert groups["framework"]["strokes"]["median_pt"] == 2
    assert groups["framework"]["colorblind_safe_pct"] == 50
    assert groups["data_chart"]["strokes"]["dashed_stroke_pct"] == 25
    assert groups["taxonomy"]["strokes"]["median_pt"] is None
    assert report["overall"]["strokes"]["dashed_figure_pct"] == 50
    serial = style.build_style_stats(index, output, cache_dir=paper.parent, workers=1)
    assert serial["overall"] == report["overall"]
    assert serial["by_visual_pattern"] == groups


def test_failure_preserves_index_and_last_report(paper, tmp_path):
    index, output = tmp_path / "index.json", tmp_path / "out.json"
    original = json.dumps([{
        "paper_id": "paper", "page_number": 1, "figure_number": 99, "visual_pattern": "pipeline",
        "palette": [], "colorblind_safe": True,
    }]).encode()
    index.write_bytes(original)
    output.write_bytes(b"{}")
    with pytest.raises(ValueError, match="不同路径"):
        style.build_style_stats(index, index, cache_dir=paper.parent)
    with pytest.raises(ValueError, match="无法定位图 99"):
        style.build_style_stats(index, output, cache_dir=paper.parent)
    with pytest.raises(ValueError, match="paper.pdf"):
        style.build_style_stats(index, output, cache_dir=tmp_path)
    assert index.read_bytes() == original
    assert output.read_bytes() == b"{}"
