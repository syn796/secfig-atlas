"""用独立临时站点离线验证页面入口、画廊数据和命令行退出状态。"""

import json
from pathlib import Path

import pytest

from pipeline.models import CATEGORY_CATALOG, FigureItem, GalleryIndex
from pipeline.validate import main


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "site"
    web = root / "web"
    web.mkdir(parents=True)
    for name in ("index.html", "venues.html", "charts.html"):
        (web / name).write_text("<!doctype html>", encoding="utf-8")
    monkeypatch.setattr("pipeline.validate.ROOT", root)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def gallery(site: Path) -> dict:
    figure = FigureItem(
        figure_id="ndss-2025-demo-fig1",
        paper_id="ndss-2025-demo",
        venue="ndss",
        venue_name="NDSS",
        year=2025,
        title="示例论文",
        paper_url="https://example.org/demo",
        figure_number=1,
        page_number=2,
        category="system_arch",
        aspect_ratio=1.5,
        width=960,
        height=640,
        thumb_path="assets/thumbs/demo.webp",
        preview_path="assets/thumbs/previews/demo.webp",
        quality_score=90,
    )
    for relative in (figure.thumb_path, figure.preview_path):
        image = site / relative
        image.parent.mkdir(parents=True)
        image.write_bytes(b"RIFF\x04\x00\x00\x00WEBP")
    return GalleryIndex(total_figures=1, total_papers=1, figures=[figure]).model_dump()


def _write_json(filename: str, data: dict) -> None:
    path = Path("data") / filename
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _write_index(data: dict) -> None:
    _write_json("figures.json", data)


def test_valid_gallery(gallery):
    _write_index(gallery)
    assert main([]) == 0
    assert main(["--allow-remote-assets"]) == 0


def test_published_site_root(site, gallery, monkeypatch, capsys):
    _write_index(gallery)
    monkeypatch.chdir(site.parent)
    assert main([]) == 0
    assert main(["--root", "_site", "--allow-remote-assets"]) == 1
    assert "data/figures.json" in capsys.readouterr().err
    for page in (site / "web").glob("*.html"):
        page.rename(site / page.name)
    site.rename("_site")
    assert main(["--root", "_site", "--allow-remote-assets"]) == 0
    Path("_site/venues.html").unlink()
    assert main(["--root", "_site", "--allow-remote-assets"]) == 1
    assert "venues.html" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["index.html", "venues.html", "charts.html"])
def test_missing_page_even_before_data_collection(site, name, capsys):
    (site / "web" / name).unlink()
    assert main(["--allow-missing-data"]) == 1
    assert name in capsys.readouterr().err


@pytest.mark.parametrize("duplicate", [True, False])
def test_pages_must_share_one_location(site, gallery, duplicate, capsys):
    _write_index(gallery)
    page = site / "web/charts.html"
    if duplicate:
        (site / page.name).write_bytes(page.read_bytes())
    else:
        page.rename(site / page.name)
    assert main([]) == 1
    assert "混放或重复" in capsys.readouterr().err


def test_legacy_preview_path_is_local_only(site, gallery, capsys):
    figure = gallery["figures"][0]
    figure["preview_path"] = "assets/previews/demo.webp"
    preview = site / figure["preview_path"]
    preview.parent.mkdir()
    preview.write_bytes(b"WEBP")
    _write_index(gallery)
    assert main([]) == 0
    assert main(["--allow-remote-assets"]) == 1
    assert "preview_path" in capsys.readouterr().err


def test_legacy_gallery_without_tiers(gallery):
    del gallery["paper_tiers"], gallery["venue_tiers"]
    figure = gallery["figures"][0]
    del figure["paper_tier"], figure["venue_tier"]
    figure["awards"] = ["Best Paper Runner-Up"]
    figure["artifact_badges"] = ["Available"]
    _write_index(gallery)
    _write_json("stats.json", {"total_figures": 1, "total_papers": 1})
    assert main([]) == 0
    index = GalleryIndex.model_validate(gallery, strict=True, extra="forbid")
    assert index.figures[0].paper_tier == "honorable_mention"
    assert index.figures[0].venue_tier == "big4"


@pytest.mark.parametrize(("field", "tier"), [("paper_tiers", "main_track"), ("venue_tiers", "preprint")])
def test_incomplete_tier_catalog(gallery, field, tier, capsys):
    del gallery[field][tier]
    _write_index(gallery)
    assert main([]) == 1
    assert field in capsys.readouterr().err


def test_invalid_paper_tier_rank(gallery, capsys):
    gallery["paper_tiers"]["best_paper"]["rank"] = 4
    _write_index(gallery)
    assert main([]) == 1
    assert "paper_tiers" in capsys.readouterr().err


def test_optional_font_info_round_trip(gallery):
    figure = gallery["figures"][0]
    del figure["font_info"]
    assert GalleryIndex.model_validate(gallery, strict=True, extra="forbid").figures[0].font_info is None

    info = {
        "text_layer": "vector_text",
        "primary_font": "Helvetica / Arial",
        "fonts": [{"family": "Helvetica / Arial", "share_pct": 100.0}],
        "font_size_pt": {"min": 6.0, "median": 8.0, "max": 10.0},
    }
    figure["font_info"] = info
    index = GalleryIndex.model_validate(gallery, strict=True, extra="forbid")
    assert index.model_dump()["figures"][0]["font_info"] == info
    _write_index(gallery)
    assert main([]) == 0


def test_explicitly_empty_gallery(site):
    _write_index({"figures": [], "total_figures": 0})
    assert main([]) == 0


def test_missing_index_is_opt_in(site, capsys):
    assert main([]) == 1
    assert "data/figures.json" in capsys.readouterr().err
    assert main(["--allow-remote-assets"]) == 1
    assert "data/figures.json" in capsys.readouterr().err
    assert main(["--allow-missing-data"]) == 0
    assert "跳过" in capsys.readouterr().out


@pytest.mark.parametrize("content", ["", "{", "null", "{}", '{"figures":[]}', '{"total_figures":0}'])
def test_missing_flag_never_ignores_a_broken_index(site, content, capsys):
    (site / "data").mkdir()
    (site / "data/figures.json").write_text(content, encoding="utf-8")
    assert main(["--allow-missing-data"]) == 1
    assert "data/figures.json" in capsys.readouterr().err


@pytest.mark.parametrize(("field", "value"), [("total_figures", "1"), ("total_figures", 2), ("extra", 1)])
def test_strict_index_contract(gallery, field, value, capsys):
    _write_index(gallery | {field: value})
    assert main([]) == 1
    assert field in capsys.readouterr().err


def test_non_finite_number_is_not_json(gallery, capsys):
    gallery["figures"][0]["aspect_ratio"] = float("inf")
    _write_index(gallery)
    assert main([]) == 1
    assert "Infinity" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("year", "2025"),
        ("category", "unknown"),
        ("paper_tier", "unknown"),
        ("venue_tier", "unknown"),
        ("paper_tier", "best_paper"),
        ("venue_tier", "top_journal"),
        ("quality_score", 101),
        ("width", 0),
        ("palette", [{"hex": "#ffffff", "ratio": -1}]),
        ("font_info", []),
        ("unknown_field", True),
    ],
)
def test_strict_figure_contract(gallery, field, value, capsys):
    gallery["figures"][0][field] = value
    _write_index(gallery)
    assert main([]) == 1
    assert field in capsys.readouterr().err


@pytest.mark.parametrize("total", [1, 2])
def test_duplicate_id_with_or_without_count_mismatch(gallery, total, capsys):
    gallery["figures"].append(gallery["figures"][0].copy())
    gallery["total_figures"] = total
    _write_index(gallery)
    assert main([]) == 1
    errors = capsys.readouterr().err
    assert ("total_figures" in errors) == (total != 2)
    assert "figure_id" in errors and "ndss-2025-demo-fig1" in errors


@pytest.mark.parametrize("field", ["thumb_path", "preview_path"])
@pytest.mark.parametrize("state", ["missing", "empty", "directory", "absolute", "outside"])
def test_invalid_image(site, gallery, field, state, capsys):
    figure = gallery["figures"][0]
    path = site / figure[field]
    if state == "empty":
        path.write_bytes(b"")
    elif state == "absolute":
        figure[field] = path.as_posix()
    elif state == "outside":
        (site.parent / "outside.webp").write_bytes(b"WEBP")
        figure[field] = "../outside.webp"
    else:
        path.unlink()
        if state == "directory":
            path.mkdir()
    _write_index(gallery)
    assert main(["--allow-missing-data"]) == 1
    errors = capsys.readouterr().err
    assert field in errors and figure["figure_id"] in errors
    if state != "missing":
        assert main(["--allow-remote-assets"]) == 1
        assert field in capsys.readouterr().err


@pytest.mark.parametrize("field", ["thumb_path", "preview_path"])
@pytest.mark.parametrize("repo_id", [None, "", "example/secfig-atlas"])
def test_missing_image_requires_remote_flag(site, gallery, field, repo_id, capsys):
    _write_index(gallery)
    if repo_id is not None:
        _write_json("asset_config.json", {"hf_repo_id": repo_id})
    (site / gallery["figures"][0][field]).unlink()

    assert main([]) == 1
    assert field in capsys.readouterr().err
    assert main(["--allow-remote-assets"]) == 0
    result = capsys.readouterr()
    assert not result.err
    assert "本地缺少 1 个 WebP 文件" in result.out
    assert (repo_id or "--allow-remote-assets") in result.out


def test_remote_assets_count_distinct_missing_files(site, gallery, capsys):
    figure = gallery["figures"][0]
    gallery["figures"].append(figure | {"figure_id": "ndss-2025-demo-fig2", "figure_number": 2})
    gallery["total_figures"] = 2
    _write_index(gallery)
    for field in ("thumb_path", "preview_path"):
        (site / figure[field]).unlink()
    assert main(["--allow-remote-assets"]) == 0
    assert "本地缺少 2 个 WebP 文件" in capsys.readouterr().out


@pytest.mark.parametrize("field", ["thumb_path", "preview_path"])
@pytest.mark.parametrize("relative", [
    "",
    "https://example.org/assets/thumbs/demo.webp",
    "assets/previews/demo.webp",
    "assets/thumbs/../demo.webp",
    "assets/thumbs/%2e%2e/demo.webp",
    "assets/thumbs//demo.webp",
    r"assets/thumbs/sub\demo.webp",
    "assets/thumbs/demo.png",
    "assets/thumbs/demo.webp?name=x.webp",
])
def test_remote_assets_reject_invalid_paths(gallery, field, relative, capsys):
    gallery["figures"][0][field] = relative
    _write_index(gallery)
    assert main(["--allow-remote-assets"]) == 1
    assert field in capsys.readouterr().err


def test_tier_stats_count_figures_per_paper(gallery):
    figure = gallery["figures"][0]
    figure.update(artifact_badges=["Functional"], paper_tier="artifact_certified")
    gallery["figures"].append(figure | {"figure_id": "ndss-2025-demo-fig2", "figure_number": 2})
    gallery["total_figures"] = 2
    _write_index(gallery)
    _write_json("stats.json", {
        "total_figures": 2,
        "total_papers": 1,
        "by_paper_tier": {"artifact_certified": 2},
        "by_venue_tier": {"big4": 2},
    })
    assert main([]) == 0


@pytest.mark.parametrize(("field", "counts"), [
    ("by_paper_tier", {"best_paper": 1}),
    ("by_venue_tier", {"top_specialized": 1}),
    ("by_paper_tier", {"main_track": 1, "unknown": 0}),
    ("by_venue_tier", {"big4": True}),
    ("by_paper_tier", {"main_track": 1.0}),
    ("by_venue_tier", None),
    ("by_paper_tier", None),
])
def test_invalid_tier_stats(gallery, field, counts, capsys):
    _write_index(gallery)
    stats = {
        "total_figures": 1,
        "total_papers": 1,
        "by_paper_tier": {"main_track": 1},
        "by_venue_tier": {"big4": 1},
    }
    if counts is None:
        del stats[field]
    else:
        stats[field] = counts
    _write_json("stats.json", stats)
    assert main([]) == 1
    errors = capsys.readouterr().err
    assert "stats.json" in errors and field in errors


@pytest.fixture
def anatomy() -> dict:
    return {
        "total_papers_analyzed": 2,
        "section_catalog": {"introduction": {"zh": "引言"}},
        "venues": {
            "ndss": {
                "name": "NDSS",
                "paper_count": 2,
                "avg_total_pages": 10,
                "median_total_pages": 10.0,
                "avg_body_pages": 9.5,
                "avg_references_pages": 0.5,
                "avg_appendix_pages": 0,
                "avg_sections": 0,
                "avg_figures": 1,
                "avg_tables": 0,
                "section_stats": {
                    "introduction": {"presence_pct": 0, "avg_est_pages": 0, "avg_share_pct": 0},
                },
                "common_outlines": [],
                "sample_papers": [{"paper_id": "ndss-2025-demo", "sections": []}],
            },
        },
    }


def test_valid_optional_stats_with_different_paper_counts(gallery, anatomy):
    _write_index(gallery)
    _write_json("venue_anatomy.json", anatomy)
    _write_json("font_stats.json", {
        "total_figures": 1,
        "top_fonts": [{"family": "Helvetica / Arial", "count": 1, "share_pct": 100.0}],
    })
    assert main([]) == 0


@pytest.mark.parametrize("total", [0, -1, "2", True, 3])
def test_invalid_anatomy_total(gallery, anatomy, total, capsys):
    _write_index(gallery)
    _write_json("venue_anatomy.json", anatomy | {"total_papers_analyzed": total})
    assert main([]) == 1
    errors = capsys.readouterr().err
    assert "venue_anatomy.json" in errors and "total_papers_analyzed" in errors


@pytest.mark.parametrize("field", [
    "name", "paper_count", "avg_total_pages", "median_total_pages", "avg_body_pages",
    "avg_references_pages", "avg_appendix_pages", "avg_sections", "avg_figures",
    "avg_tables", "section_stats", "common_outlines", "sample_papers",
])
def test_missing_field_in_second_venue(gallery, anatomy, field, capsys):
    _write_index(gallery)
    anatomy["total_papers_analyzed"] = 4
    venue = anatomy["venues"]["ndss"].copy()
    del venue[field]
    anatomy["venues"]["ieee_sp"] = venue
    _write_json("venue_anatomy.json", anatomy)
    assert main([]) == 1
    assert f"venues.ieee_sp.{field}" in capsys.readouterr().err


def test_incomplete_section_stats(gallery, anatomy, capsys):
    _write_index(gallery)
    anatomy["section_catalog"]["design"] = {"zh": "设计"}
    _write_json("venue_anatomy.json", anatomy)
    assert main([]) == 1
    errors = capsys.readouterr().err
    assert "venues.ndss.section_stats" in errors and "design" in errors


@pytest.mark.parametrize(("field", "value"), [
    ("total_figures", 2),
    ("total_figures", "1"),
    ("total_figures", True),
    ("top_fonts", []),
    ("top_fonts", None),
    ("top_fonts", "Helvetica"),
])
def test_invalid_font_stats(gallery, field, value, capsys):
    _write_index(gallery)
    stats = {"total_figures": 1, "top_fonts": [{"family": "Helvetica / Arial", "count": 1}]}
    stats[field] = value
    _write_json("font_stats.json", stats)
    assert main([]) == 1
    errors = capsys.readouterr().err
    assert "font_stats.json" in errors and field in errors


def test_missing_index_flag_still_checks_both_stats(site, capsys):
    _write_json("venue_anatomy.json", {"total_papers_analyzed": 1, "venues": {}})
    _write_json("font_stats.json", {"total_figures": 1})
    assert main(["--allow-missing-data"]) == 1
    errors = capsys.readouterr().err
    assert "venue_anatomy.json" in errors and "venues" in errors
    assert "font_stats.json" in errors and "top_fonts" in errors


@pytest.fixture
def blueprints(site: Path) -> Path:
    path = site / "web/templates/blueprints.json"
    path.parent.mkdir(parents=True)
    template = {
        "system": "示例系统",
        "boundary": "可信域",
        "components": ["客户端", "服务端"],
        "palette": ["#305DA5"],
        "svg": "<svg/>",
        "drawio_xml": "<mxfile/>",
        "tikz": "示例代码",
        "mermaid": "graph LR",
    }
    data = {key: info | template for key, info in CATEGORY_CATALOG.items()}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_all_blueprints(gallery, blueprints):
    _write_index(gallery)
    assert main([]) == 0


def test_missing_blueprint_without_gallery(blueprints, capsys):
    data = json.loads(blueprints.read_text(encoding="utf-8"))
    del data["analysis_pipeline"]
    blueprints.write_text(json.dumps(data), encoding="utf-8")
    assert main(["--allow-missing-data"]) == 1
    errors = capsys.readouterr().err
    assert "blueprints.json" in errors and "analysis_pipeline" in errors


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "null",
        json.dumps(list(CATEGORY_CATALOG)),
    ],
)
def test_invalid_blueprints(blueprints, content, capsys):
    blueprints.write_text(content, encoding="utf-8")
    assert main(["--allow-missing-data"]) == 1
    assert "blueprints.json" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("palette", ["blue"]),
        ("components", []),
        ("svg", "  "),
        ("drawio_xml", None),
    ],
)
def test_invalid_blueprint_fields(blueprints, field, value, capsys):
    data = json.loads(blueprints.read_text(encoding="utf-8"))
    data["system_arch"][field] = value
    blueprints.write_text(json.dumps(data), encoding="utf-8")
    assert main(["--allow-missing-data"]) == 1
    assert f"system_arch.{field}" in capsys.readouterr().err
