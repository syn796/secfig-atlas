"""验证图表工坊的样式契约、真实参考图和离线检索。"""

import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import chart_style, query
from pipeline.chart_style import analyze_chart_style, backfill
from pipeline.models import ChartStyle, FigureItem, FigureRecord
from scripts.validate_data import validate_data

SAFEFETCH = "usenix_sec-2024-duta-fig9"
EXPECTED = {
    SAFEFETCH: {
        "chart_subtype": "grouped_bar", "panel_layout": "multi_horizontal", "frame_style": "box_dark",
        "grid_mode": "none", "bar_edge": "black_outline", "legend_style": "frameless",
        "legend_pos": "top", "value_labels": "inside_vertical", "subcaption_pos": "bottom",
    },
    "usenix_sec-2024-wang-mingzhe-fig8": {
        "chart_subtype": "grouped_bar", "frame_style": "box_light", "grid_mode": "y_only",
        "grid_style": "solid", "bar_edge": "clean_flat", "legend_style": "boxed", "legend_pos": "top",
    },
    "acm_ccs-2026-arxiv-2608.03737-fig8": {
        "chart_subtype": "line", "panel_layout": "multi_horizontal", "frame_style": "box_dark",
        "grid_mode": "both", "grid_style": "solid", "legend_style": "boxed", "legend_pos": "top",
        "line_style_mix": "mixed", "subcaption_pos": "bottom",
    },
    "acm_ccs-2025-YuldoshkhujaevJ25-fig8": {
        "chart_subtype": "heatmap", "frame_style": "minimal", "value_labels": "cell",
    },
    "acm_ccs-2024-0001024-fig5": {
        "chart_subtype": "line", "panel_layout": "multi_grid", "frame_style": "box_dark", "grid_mode": "both",
    },
    "usenix_sec-2025-jiang-yuancheng-fig4": {
        "chart_subtype": "grouped_bar", "bar_edge": "hatched",
    },
}


@pytest.fixture(scope="module")
def references():
    rows = json.loads((ROOT / "data/figures.json").read_bytes())["figures"]
    return {row["figure_id"]: row for row in rows if row["figure_id"] in EXPECTED}


@pytest.mark.parametrize("figure_id", EXPECTED)
def test_reference_chart(references, figure_id):
    row = references[figure_id]
    expected = EXPECTED[figure_id]
    # 仅部署远程图片的环境也必须核验已发布的基准字段。
    style = FigureRecord.model_validate(row).chart_style
    assert style.model_dump(include=set(expected)) == expected
    preview = ROOT / row["preview_path"]
    if preview.is_file():
        measured = analyze_chart_style(
            caption=row["caption"], tags=row["tags"], aspect_ratio=row["aspect_ratio"], image=preview,
        )
        assert measured == style


def test_chart_style_contract(references):
    style = references[SAFEFETCH]["chart_style"].copy()
    for change in ({"chart_subtype": "bar"}, {"grid_style": "solid"}, {"grid_mode": "both"}, {"extra": 0}):
        with pytest.raises(ValidationError):
            ChartStyle.model_validate(style | change)
    del style["tick_direction"]
    with pytest.raises(ValidationError, match="tick_direction"):
        ChartStyle.model_validate(style)


def test_legacy_reader_and_strict_publication(references, tmp_path):
    row = references[SAFEFETCH].copy()
    with pytest.raises(ValidationError, match="chart_style"):
        FigureRecord.model_validate(row | {"visual_pattern": "framework"})
    del row["chart_style"]
    assert FigureItem.model_validate(row).chart_style is None
    assert FigureRecord.model_validate(row | {"visual_pattern": "framework"}).chart_style is None
    with pytest.raises(ValidationError, match="chart_style"):
        FigureRecord.model_validate(row)
    (tmp_path / "data").mkdir()
    index = {"figures": [row], "total_figures": 1, "total_papers": 1}
    (tmp_path / "data/figures.json").write_text(json.dumps(index), encoding="utf-8")
    errors = validate_data(tmp_path, allow_remote_assets=True)
    assert any("chart_style" in error and SAFEFETCH in error for error in errors)


def test_query_line_figures(references, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(query, "DATA_DIR", tmp_path)
    index = {"figures": list(references.values())}
    (tmp_path / "figures.json").write_text(json.dumps(index), encoding="utf-8")
    args = ["figures", "--chart-subtype", "line"]
    assert query.main([*args, "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {row["figure_id"] for row in rows} == {k for k, v in EXPECTED.items() if v["chart_subtype"] == "line"}
    assert all(row["chart_style"] == references[row["figure_id"]]["chart_style"] for row in rows)
    assert query.main(args) == 0
    output = capsys.readouterr().out
    assert output.count("chart_subtype=line") == 2
    assert "panel_layout=multi_grid" in output and "panel_layout=multi_horizontal" in output


def _canvas():
    image = Image.new("RGB", (400, 250), "white")
    draw = ImageDraw.Draw(image)
    draw.line([(40, 20), (40, 215), (380, 215)], fill="black", width=2)
    return image, draw


def _columns(stacked=False, edge=None):
    image, draw = _canvas()
    for x, y in [(65, 50), (130, 75), (200, 32), (280, 92)]:
        draw.rectangle((x, y, x + 28, 213), fill="#3c86ba", outline=edge, width=2)
        if stacked:
            draw.rectangle((x, y, x + 28, y + 42), fill="#db7925", outline=edge, width=2)
    return image


@pytest.mark.parametrize("stacked", [True, False])
@pytest.mark.parametrize("edge", [None, "black"])
def test_columns_without_caption(stacked, edge):
    style = analyze_chart_style("", [], 1.6, _columns(stacked, edge))
    assert style.chart_subtype == ("stacked_bar" if stacked else "grouped_bar")
    assert style.bar_edge == ("black_outline" if edge else "clean_flat")
    assert style.frame_style == "l_frame" and style.grid_mode == "none"


@pytest.mark.parametrize(("fill", "marker"), [(None, "none"), ("white", "hollow"), ("blue", "filled")])
def test_line_markers_and_grid(fill, marker):
    image, draw = _canvas()
    for y in (70, 120, 170):
        for x in range(42, 380, 10):
            draw.line((x, y, x + 5, y), fill="#c7c7c7")
    points = [(70, 180), (135, 145), (195, 130), (260, 65), (330, 42)]
    draw.line(points, fill="blue", width=2)
    if fill:
        for x, y in points:
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=fill, outline="blue", width=2)
    style = analyze_chart_style("", ["Flowchart"], 1.6, image)
    assert style.chart_subtype == "line" and style.marker_style == marker
    assert style.grid_mode == "y_only" and style.grid_style == "dashed"
    assert style.tick_direction == style.legend_style == "none"


@pytest.mark.parametrize(("caption", "tags", "expected"), [
    ("", ["CDF"], "cdf"), ("Confusion matrix", [], "heatmap"), ("Violin plots", [], "box_violin"),
    ("Scatter plot", [], "scatter"), ("ROC curve with histogram", [], "mixed"),
])
def test_subtype_text(caption, tags, expected):
    assert analyze_chart_style(caption, tags, 1.6, _canvas()[0]).chart_subtype == expected


@pytest.fixture
def local_index(tmp_path):
    path = tmp_path / "data/figures.json"
    path.parent.mkdir()
    thumb = tmp_path / "assets/thumbs/chart.png"
    preview = thumb.parent / "previews/chart.png"
    preview.parent.mkdir(parents=True)
    _columns().save(thumb)
    _columns(stacked=True).save(preview)
    # 保留未知元数据、转义、非标准缩进和数字的原始写法。
    path.write_bytes(
        b'\xef\xbb\xbf{\r\n "unknown":1.250e+01, "figures":[{"visual_pattern":"framework"},\r\n'
        b' {"visual_pattern":"data_chart","figure_id":"demo","aspect_ratio":1.6,'
        b'"thumb_path":"assets/thumbs/chart.png","note":"\\u4e2d"}]}\r\n'
    )
    return path, preview, thumb


def test_backfill_preserves_other_bytes_and_is_idempotent(local_index, capsys):
    path, preview, _ = local_index
    original = path.read_bytes()
    assert backfill(path) == {"stacked_bar": 1}
    once = path.read_bytes()
    style = json.loads(once)["figures"][1]["chart_style"]
    assert once.replace(b',"chart_style": ' + json.dumps(style).encode(), b"") == original
    assert "预览图 1 张" in capsys.readouterr().out
    assert backfill(path) == {"stacked_bar": 1}
    assert path.read_bytes() == once and "更新 0 张" in capsys.readouterr().out

    # 占位预览图须回退至缩略图，再次写入时只能替换原字段。
    Image.new("RGB", (1, 1)).save(preview)
    assert backfill(path) == {"grouped_bar": 1}
    assert "缩略图 1 张" in capsys.readouterr().out
    assert path.read_bytes().count(b'"chart_style"') == 1


def test_backfill_missing_assets_preserves_index(local_index):
    path, preview, thumb = local_index
    original = path.read_bytes()
    preview.write_bytes(b"")
    thumb.unlink()
    with pytest.raises(ValueError, match="demo"):
        backfill(path)
    assert path.read_bytes() == original


def test_backfill_does_not_overwrite_concurrent_changes(local_index, monkeypatch):
    path, _, _ = local_index
    changed = path.read_bytes() + b"\r\n"

    def concurrent_write(*args):
        path.write_bytes(changed)
        return analyze_chart_style(*args)

    monkeypatch.setattr(chart_style, "analyze_chart_style", concurrent_write)
    with pytest.raises(ValueError, match="已被修改"):
        backfill(path)
    assert path.read_bytes() == changed
