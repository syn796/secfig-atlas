"""用合成论文验证图框、可见文字、按字符加权的字体统计和索引回填。"""

import json
import sys
from pathlib import Path

import pymupdf as fitz
import pytest

# 直接运行 pytest 时也能从仓库根目录导入管线。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import font_analyzer as fonts


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    """第一页并排放混排图和纯位图，第二页旋转且图注在上方。"""
    path = tmp_path / "pdfs" / "paper.pdf"
    path.parent.mkdir()
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=700)
        page.insert_text((35, 70), "Text outside the figures must not affect the result.", fontsize=14)
        page.draw_rect((35, 110, 275, 235))
        page.insert_text((50, 140), "abcdefgh ijkl", fontname="helv", fontsize=8)
        page.insert_text((50, 165), "ABCD", fontname="helv", fontsize=10)
        page.insert_text((50, 190), "Test", fontname="tiro", fontsize=9)
        page.insert_text((35, 255), "Figure 1: Overview\nSecond caption line.", fontname="cour", fontsize=12)
        image = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 240, 125), False)
        image.clear_with(80)
        page.insert_image((325, 110, 565, 235), pixmap=image)
        page.insert_text((325, 255), "Fig. 2. A bitmap", fontname="cour", fontsize=12)
        page = doc.new_page(width=600, height=700)
        page.insert_text((45, 105), "Figure 3: System architecture", fontname="helv", fontsize=16)
        page.draw_rect((35, 120, 565, 270))
        page.insert_text((50, 160), "Times only", fontname="tiro", fontsize=9)
        page.set_rotation(90)
        doc.save(path)
    return path


def test_strip_subset_prefix():
    assert fonts.strip_subset_prefix("ABCDEF+TimesNewRomanPSMT") == "TimesNewRomanPSMT"
    assert fonts.strip_subset_prefix("/QWERTY+ABCDEF+Arial-BoldMT") == "Arial-BoldMT"
    assert fonts.strip_subset_prefix("CIDFont+F1") == "CIDFont+F1"


@pytest.mark.parametrize(("name", "family", "style"), [
    ("ACBCDE+Arial-BoldMT", "Helvetica / Arial", "sans-serif"),
    ("NimbusSanL-Regu", "Helvetica / Arial", "sans-serif"),
    ("TimesNewRomanPSMT", "Times / Nimbus Roman", "serif"),
    ("NimbusRomNo9L-Medi", "Times / Nimbus Roman", "serif"),
    ("TeXGyreTermesX-Regular", "Times / Nimbus Roman", "serif"),
    ("CMR10", "Computer Modern (LaTeX)", "serif"),
    ("mwa_cmr10", "Computer Modern (LaTeX)", "serif"),
    ("CMSS12", "Computer Modern (LaTeX)", "sans-serif"),
    ("LinLibertineT", "Linux Libertine / Biolinum", "serif"),
    ("Linux Biolinum O", "Linux Libertine / Biolinum", "sans-serif"),
    ("DejaVuSans-Bold", "DejaVu / Matplotlib Sans", "sans-serif"),
    ("DejaVuSerif", "Other", "serif"),
    ("Segoe UI", "Calibri / Segoe UI", "sans-serif"),
    ("Calibri-Italic", "Calibri / Segoe UI", "sans-serif"),
    ("LiberationSans", "Liberation / Noto Sans", "sans-serif"),
    ("NotoSansCJKsc-Regular", "Liberation / Noto Sans", "sans-serif"),
    ("CourierNewPSMT", "Monospace / Code", "monospace"),
    ("DejaVuSansMono", "Monospace / Code", "monospace"),
    ("CMMI12", "Math / Symbol", "math"),
    ("CambriaMath", "Math / Symbol", "math"),
    ("Symbol", "Math / Symbol", "math"),
    ("StandardSymL", "Math / Symbol", "math"),
])
def test_normalize_font(name, family, style):
    assert fonts.normalize_font(name) == (family, style)


def test_pdf_flags_are_fallback_only():
    assert fonts.normalize_font("Helvetica", fitz.TEXT_FONT_SERIFED) == ("Helvetica / Arial", "sans-serif")
    assert fonts.normalize_font("Unmapped", fitz.TEXT_FONT_SERIFED) == ("Other", "serif")
    assert fonts.normalize_font("Unmapped", fitz.TEXT_FONT_MONOSPACED) == ("Monospace / Code", "monospace")


def test_weighted_fonts_and_caption_exclusion(pdf):
    result = fonts.analyze_figure_fonts(pdf, 1, figure_number=1)
    # 手工框有意包住两行图注，右栏位图的图注也不能混入统计。
    assert fonts.analyze_figure_fonts(pdf, 1, bbox=(30, 100, 290, 285)) == result
    assert result["text_layer"] == "vector_text"
    assert result["primary_font"] == "Helvetica / Arial"
    assert result["font_style"] == "mixed"
    assert result["font_size_pt"] == {"min": 8, "median": 8, "max": 10}
    helv, times = result["fonts"]
    assert helv == {
        "family": "Helvetica / Arial", "raw_name": "Helvetica", "style": "sans-serif",
        "share_pct": 80, "avg_size_pt": 8.5, "font_size_pt": {"min": 8, "median": 8, "max": 10},
    }
    assert times == {
        "family": "Times / Nimbus Roman", "raw_name": "Times-Roman", "style": "serif",
        "share_pct": 20, "avg_size_pt": 9, "font_size_pt": {"min": 9, "median": 9, "max": 9},
    }


def test_bitmap_and_rotated_page(pdf):
    bitmap = fonts.analyze_figure_fonts(pdf, 1, figure_number=2)
    assert bitmap == fonts.analyze_figure_fonts(pdf, 1, fitz.Rect(320, 100, 570, 240))
    assert bitmap == {
        "text_layer": "raster_or_outlined", "primary_font": "Raster / Outlined",
        "font_style": "unknown", "fonts": [],
    }
    serif = fonts.analyze_figure_fonts(pdf, 2, figure_number=3)
    assert serif["primary_font"] == "Times / Nimbus Roman"
    assert serif["font_style"] == "serif"
    assert serif["font_size_pt"] == {"min": 9, "median": 9, "max": 9}
    with fitz.open(pdf) as doc:
        assert doc[1].rotation == 90


def test_auto_crop_excludes_running_header_but_keeps_legend(tmp_path):
    path = tmp_path / "header.pdf"
    with fitz.open() as doc:
        for legend in (False, True):
            page = doc.new_page(width=612, height=792)
            page.insert_text((54, 68), "Short title", fontsize=7, fontname="tiro")
            page.insert_text((412, 68), "Proceedings of an annual symposium", fontsize=8, fontname="tiro")
            if legend:
                page.insert_text((95, 83), "Legend", fontsize=8)
            page.draw_rect((54, 90, 288, 232))
            page.insert_text((54, 250), "Figure 1: Architecture", fontsize=10)
        doc.save(path)
    assert fonts.analyze_figure_fonts(path, 1, figure_number=1)["text_layer"] == "raster_or_outlined"
    result = fonts.analyze_figure_fonts(path, 2, figure_number=1)
    assert result["font_style"] == "sans-serif"
    assert result["font_size_pt"] == {"min": 8, "median": 8, "max": 8}


def test_visible_character_threshold_and_even_median(tmp_path):
    path = tmp_path / "threshold.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 65), "A B", fontsize=8)
        page.insert_text((40, 85), "Invisible layer", render_mode=3)
        page.insert_text((40, 105), "C", fontsize=10)
        page.insert_text((40, 125), "D", fontsize=10)
        doc.save(path)
    assert fonts.analyze_figure_fonts(path, 1, (0, 0, 200, 110))["text_layer"] == "raster_or_outlined"
    info = fonts.analyze_figure_fonts(path, 1, (0, 0, 200, 140))
    assert info["text_layer"] == "vector_text"
    assert info["font_style"] == "sans-serif"
    assert info["font_size_pt"] == {"min": 8, "median": 9, "max": 10}


def test_primary_family_and_top_four_use_all_characters(tmp_path):
    path = tmp_path / "variants.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        for i, (name, count) in enumerate([("tiro", 7), ("helv", 6), ("hebo", 4), ("cour", 2), ("symb", 1)]):
            page.insert_text((40, 60 + 30 * i), "a" * count, fontname=name, fontsize=7 + i)
        doc.save(path)
    info = fonts.analyze_figure_fonts(path, 1, (0, 0, 250, 220))
    assert info["primary_font"] == "Helvetica / Arial"
    assert [font["share_pct"] for font in info["fonts"]] == [35, 30, 20, 10]
    assert info["font_size_pt"] == {"min": 7, "median": 8, "max": 11}


@pytest.mark.parametrize(("page", "kwargs"), [
    (0, {"figure_number": 1}), (3, {"figure_number": 1}), (1, {"figure_number": 99}),
    (1, {}), (1, {"bbox": [5, 5, 4, 4]}), (1, {"bbox": [800, 800, 810, 810]}),
])
def test_invalid_location_is_not_a_bitmap(pdf, page, kwargs):
    with pytest.raises(ValueError):
        fonts.analyze_figure_fonts(pdf, page, **kwargs)


def test_cli_aggregation_and_safe_backfill(pdf, tmp_path):
    index = tmp_path / "figures.json"
    stats = tmp_path / "output" / "font_stats.json"
    first = {
        "paper_id": "paper", "page_number": 1, "figure_number": 1, "venue": "ndss",
        "visual_pattern": "framework", "extra": {"保留字段": [1, 2]},
    }
    third = dict(first, page_number=2, figure_number=3, venue="ieee_sp")
    data = {
        "schema_version": "1.0.0", "total_figures": 6, "custom": {"未声明字段": True},
        "figures": [
            first, dict(first, figure_number=2, visual_pattern="data_chart"), third,
            dict(first, paper_id="missing", font_info={"text_layer": "raster_or_outlined"}),
            dict(first, figure_number=99), dict(first, page_number=0),
        ],
    }
    original = json.dumps(data, ensure_ascii=False).encode("utf-8-sig")
    index.write_bytes(original)
    args = ["--figures", str(index), "--cache-dir", str(pdf.parent), "--out-stats", str(stats)]
    assert fonts.main(args) == 0
    assert index.read_bytes() == original
    report = json.loads(stats.read_bytes())
    assert report["total_figures"] == 6
    assert report["analyzed_figures"] == 3
    assert report["skipped_figures"] == 3
    assert report["vector_text_count"] == 2
    assert report["raster_or_outlined_count"] == 1
    assert report["vector_text_pct"] == 66.67
    assert report["median_size_distribution_pt"]["[8,10)"] == 2
    assert report["top_fonts"] == [
        {"family": "Helvetica / Arial", "count": 1, "share_pct": 50},
        {"family": "Times / Nimbus Roman", "count": 1, "share_pct": 50},
    ]
    ndss = report["by_venue"]["ndss"]
    assert ndss["vector_text_pct"] == 50
    assert ndss["skipped_figures"] == 3
    assert ndss["top_fonts"] == [{"family": "Helvetica / Arial", "count": 1, "share_pct": 100}]
    assert report["by_venue"]["ieee_sp"]["top_fonts"][0]["family"] == "Times / Nimbus Roman"
    assert report["by_visual_pattern"]["framework"]["vector_text_pct"] == 100
    chart = report["by_visual_pattern"]["data_chart"]
    assert chart["vector_text_pct"] == 0 and chart["top_fonts"] == []
    assert fonts.main([*args, "--in-place"]) == 0
    assert json.loads(stats.read_bytes()) == report
    updated = json.loads(index.read_bytes())
    for item in updated["figures"][:3]:
        assert item.pop("font_info") == fonts.analyze_figure_fonts(
            pdf, item["page_number"], figure_number=item["figure_number"],
        )
    assert updated == data


def test_size_bins_and_empty_denominator():
    figures = [
        {"font_info": {
            "text_layer": "vector_text", "primary_font": "Helvetica / Arial",
            "font_size_pt": {"median": size},
        }}
        for size in (5.99, 6, 7.99, 8, 10, 12)
    ]
    assert fonts.aggregate_font_stats(figures)["median_size_distribution_pt"] == {
        "<6": 1, "[6,8)": 2, "[8,10)": 1, "[10,12)": 1, ">=12": 1,
    }
    assert fonts.aggregate_font_stats([])["vector_text_pct"] is None


def test_refuse_overwrite_of_parallel_edits(pdf, tmp_path, monkeypatch):
    index = tmp_path / "figures.json"
    index.write_text('[{"paper_id":"paper","page_number":1,"bbox":[30,100,290,230]}]', encoding="utf-8")
    with pytest.raises(ValueError, match="不同路径"):
        fonts.build_font_stats(index, index, cache_dir=pdf.parent)
    aggregate = fonts.aggregate_font_stats

    def edit_during_analysis(figures):
        report = aggregate(figures)
        assert report["vector_text_count"] == 1
        index.write_text("[]", encoding="utf-8")
        return report

    monkeypatch.setattr(fonts, "aggregate_font_stats", edit_during_analysis)
    with pytest.raises(ValueError, match="已被修改"):
        fonts.build_font_stats(index, tmp_path / "stats.json", cache_dir=pdf.parent, in_place=True)
    assert index.read_bytes() == b"[]"
