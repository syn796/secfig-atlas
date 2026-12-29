"""用临时 PDF 和模拟网络响应验证提图、清洗与静态索引。"""

import asyncio
import io
import json
import re
import sys
from pathlib import Path
from typing import get_args

import httpx
import imagehash
import numpy as np
import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw

# 项目只安装了 src 下的包，直接运行 pytest 时须显式包含仓库根目录。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline.build_index import _has_chart_scale, _read_papers, main
from pipeline.curator import (
    classify_figure,
    classify_visual_pattern,
    curate_figure,
    extract_palette,
    quality_score,
    trim_running_header,
)
from pipeline.extractor import download_pdf, download_pdfs, extract_figures
from pipeline.models import (
    CATEGORY_CATALOG,
    PAPER_TIER_CATALOG,
    VENUE_CATALOG,
    VENUE_TIER_CATALOG,
    VISUAL_PATTERN_CATALOG,
    GalleryIndex,
    PaperRecord,
    PaperTier,
    VenueTier,
    infer_paper_tier,
    infer_venue_tier,
)

CAPTION = "Figure 1: Overview of our TEE threat model and defense architecture."


@pytest.fixture(autouse=True)
def offline_only(monkeypatch: pytest.MonkeyPatch):
    """禁用真实网络传输，缓存未命中也不会访问站外资源。"""

    async def reject(*args, **kwargs):
        pytest.fail("离线测试意外发起了网络请求")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reject)


def _paper(url: str) -> PaperRecord:
    return PaperRecord(
        paper_id="usenix_sec-2025-enclave",
        venue="usenix_sec",
        venue_name=VENUE_CATALOG["usenix_sec"]["name"],
        year=2025,
        title="Isolation in a Trusted Execution Environment",
        authors=["A. Lee", "Y. Chen"],
        abstract="We study a TEE with an explicit trust boundary.",
        paper_url="https://example.org/enclave",
        pdf_url=url,
        awards=["Distinguished Paper"],
        artifact_badges=["Available"],
    )


def test_tier_catalogs():
    assert set(PAPER_TIER_CATALOG) == set(get_args(PaperTier))
    assert set(VENUE_TIER_CATALOG) == set(get_args(VenueTier))
    assert {tier: info["rank"] for tier, info in PAPER_TIER_CATALOG.items()} == {
        "best_paper": 1, "honorable_mention": 2, "artifact_certified": 3, "main_track": 4,
    }
    for info in (*PAPER_TIER_CATALOG.values(), *VENUE_TIER_CATALOG.values()):
        assert all(info[key].strip() for key in ("zh", "en", "badge", "desc"))


@pytest.mark.parametrize(("awards", "badges", "expected"), [
    (["Best Paper Award"], [], "best_paper"),
    (["Distinguished Paper"], ["Available"], "best_paper"),
    (["BEST  STUDENT PAPER"], [], "best_paper"),
    (["Test-of-Time Award"], [], "best_paper"),
    (["Best Paper (Honorable Mention)"], ["Reproduced"], "honorable_mention"),
    (["Distinguished Paper Runner-Up"], [], "honorable_mention"),
    (["Best Student Paper Runner–Up"], [], "honorable_mention"),
    (["Distinguished Artifact Award"], ["Available"], "honorable_mention"),
    (["Best Artifact"], [], "honorable_mention"),
    (["Honorable Mention", "Best Paper"], [], "best_paper"),
    (["Best Paper", "Runner-Up"], [], "best_paper"),
    (["Poster Award"], ["Functional"], "artifact_certified"),
    ([], ["Reproduced"], "artifact_certified"),
    (["Best", "Paper"], [], "main_track"),
    ([], [], "main_track"),
])
def test_paper_tier_rules(awards, badges, expected):
    assert infer_paper_tier(awards, badges) == expected


def test_venue_tier_mapping():
    groups = {
        "big4": {"usenix_sec", "ndss", "ieee_sp", "acm_ccs"},
        "top_journal": {"ieee_tifs", "ieee_tdsc"},
        "top_specialized": {"popets", "eurosp", "acsac", "raid", "asiaccs"},
        "preprint": {"iacr_eprint"},
    }
    assert {venue: infer_venue_tier(venue) for venue in VENUE_CATALOG} == {
        venue: tier for tier, venues in groups.items() for venue in venues
    }


def test_legacy_paper_and_updated_metadata():
    raw = _paper("https://example.org/paper.pdf").model_dump_json(exclude={"paper_tier", "venue_tier"})
    paper = PaperRecord.model_validate_json(raw, strict=True)
    assert (paper.paper_tier, paper.venue_tier) == ("best_paper", "big4")
    updated = paper.model_copy(update={"awards": [], "venue": "ieee_tifs"})
    assert (updated.paper_tier, updated.venue_tier) == ("artifact_certified", "top_journal")
    merged = PaperRecord.model_validate(updated.model_dump() | {"awards": ["Best Artifact"]})
    assert (merged.paper_tier, merged.venue_tier) == ("honorable_mention", "top_journal")


def test_award_priority_and_limits(tmp_path: Path):
    """先去重再截断，同级保留原顺序，只有获奖论文可以超出限额。"""
    path = tmp_path / "papers.jsonl"
    base = _paper("https://example.org/paper.pdf").model_dump(exclude={"paper_tier", "venue_tier"})
    records = [
        ("ordinary", [], []),
        ("certified", [], ["Available"]),
        ("mention", ["Best Paper Runner-Up"], []),
        ("winner-b", ["Distinguished Paper"], []),
        ("winner-a", ["Best Student Paper"], []),
        ("winner-b", ["Distinguished Paper"], []),
    ]
    path.write_text("\n".join(
        json.dumps(base | {"paper_id": key, "awards": awards, "artifact_badges": badges})
        for key, awards, badges in records
    ), encoding="utf-8")

    def selected(limit):
        return [paper.paper_id for paper in _read_papers(path, limit)]

    assert selected(None) == ["ordinary", "certified", "mention", "winner-b", "winner-a"]
    assert selected(0) == selected(1) == selected(3) == ["winner-b", "winner-a", "mention"]
    assert selected(4) == ["winner-b", "winner-a", "mention", "certified"]


@pytest.fixture
def diagram_pdf(tmp_path: Path) -> Path:
    """生成跨栏框图，图前后均有正文，页眉和页脚带横线。"""
    path = tmp_path / "architecture.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=640, height=800)
        page.insert_text((40, 23), "Proceedings of the annual security symposium")
        page.draw_line((40, 30), (600, 30))
        page.insert_text(
            (40, 112), "Figure 2 shows how the clients communicate with the service. " * 2, fontsize=9
        )
        page.insert_text(
            (40, 125), "In this section we describe our system assumptions and the attacker model."
        )
        page.draw_rect((40, 154, 600, 356), width=1.5)
        page.insert_text((60, 181), "Trust boundary", fontsize=14)
        for x, label, color in [
            (60, "Client", (0.17, 0.36, 0.78)),
            (250, "TEE", (0.04, 0.58, 0.60)),
            (440, "Storage", (0.88, 0.57, 0.08)),
        ]:
            page.draw_rect((x, 208, x + 140, 319), fill=color)
            page.insert_text((x + 40, 270), label, fontsize=16, color=(1, 1, 1))
        for x in (200, 390):
            page.draw_line((x, 263), (x + 50, 263), width=2)
            page.draw_polyline([(x + 41, 257), (x + 50, 263), (x + 41, 269)], width=2)
        page.insert_text((157, 383), CAPTION)
        page.insert_text((40, 420), "Our analysis considers remote clients and a protected service.")
        page.draw_line((40, 760), (600, 760))
        page.insert_text((318, 779), "1")
        doc.save(path)
    return path


def test_offline_gallery(diagram_pdf: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(diagram_pdf.parent)
    paper = _paper(diagram_pdf.as_uri())
    # 同图来自两篇获奖论文，超限时两篇均须下载，去重时优先保留最佳论文。
    duplicate = paper.model_copy(update={"paper_id": "usenix_sec-2025-copy", "awards": ["Best Artifact"]})
    Path("data").mkdir()
    Path("data/papers.jsonl").write_text(
        "".join(record.model_dump_json() + "\n" for record in (duplicate, paper)), encoding="utf-8"
    )
    args = [
        "--input",
        "data/papers.jsonl",
        "--output",
        "data/figures.json",
        "--thumbs-dir",
        "assets/thumbs",
        "--max-papers",
        "1",
    ]
    assert main(args) == 0
    index = GalleryIndex.model_validate_json(Path("data/figures.json").read_bytes())
    for record in (paper, duplicate):
        assert (Path(".cache/pdfs") / f"{record.paper_id}.pdf").read_bytes() == diagram_pdf.read_bytes()
    assert index.venues == VENUE_CATALOG and index.categories == CATEGORY_CATALOG
    assert index.visual_patterns == VISUAL_PATTERN_CATALOG
    assert set(index.visual_patterns) == {
        "conceptual", "framework", "pipeline", "architecture", "sequence", "taxonomy", "data_chart"
    }
    assert all(entry["zh"] and entry["en"] and entry["desc"] for entry in index.visual_patterns.values())
    assert index.total_figures == index.total_papers == 1
    (figure,) = index.figures
    assert (figure.figure_number, figure.page_number, figure.caption) == (1, 1, CAPTION)
    assert figure.pdf_url is None and figure.paper_url == paper.paper_url
    assert figure.authors == paper.authors and figure.awards == paper.awards
    assert figure.artifact_badges == paper.artifact_badges
    assert figure.category == "threat_model" and "TEE" in figure.tags
    assert figure.visual_pattern == "framework"
    raw = json.loads(Path("data/figures.json").read_bytes())
    assert raw.pop("paper_tiers") == PAPER_TIER_CATALOG
    assert raw.pop("venue_tiers") == VENUE_TIER_CATALOG
    assert raw["figures"][0].pop("paper_tier") == "best_paper"
    assert raw["figures"][0].pop("venue_tier") == "big4"
    assert raw.pop("visual_patterns") == VISUAL_PATTERN_CATALOG
    assert raw["figures"][0].pop("visual_pattern") == "framework"
    legacy = GalleryIndex.model_validate(raw, strict=True)
    assert legacy.paper_tiers == PAPER_TIER_CATALOG and legacy.venue_tiers == VENUE_TIER_CATALOG
    assert (legacy.figures[0].paper_tier, legacy.figures[0].venue_tier) == ("best_paper", "big4")
    assert legacy.visual_patterns == VISUAL_PATTERN_CATALOG
    assert legacy.figures[0].visual_pattern == "architecture"
    assert legacy.figures[0].category == figure.category
    assert "system_arch" in figure.secondary_categories and "Trust Boundary" in figure.tags
    assert figure.column_layout == "double_column"
    assert 0 < figure.quality_score <= 100
    assert 2 <= len(figure.reviewer_notes) <= 4 and figure.suggested_tools
    assert all(re.search(r"[一-龥]", note) for note in figure.reviewer_notes)
    assert 3 <= len(figure.palette) <= 5
    assert "blue" in {color.hue_group for color in figure.palette}
    assert figure.dominant_hue in {color.hue_group for color in figure.palette}
    assert figure.colorblind_safe

    (crop,) = extract_figures(diagram_pdf)
    assert crop.image.width == pytest.approx(560 * 220 / 72, abs=40)
    assert crop.image.height == pytest.approx(202 * 220 / 72, abs=40)
    assert figure.dhash == str(imagehash.dhash(crop.image))
    for kind, path, width in (("thumbs", figure.thumb_path, 640), ("previews", figure.preview_path, 1600)):
        assert path.startswith(f"assets/{kind}/usenix_sec/2025/") and "\\" not in path
        assert path.endswith(".webp")
        with Image.open(path) as image:
            image.load()
            assert image.format == "WEBP" and image.width == width
            assert image.width / image.height == pytest.approx(figure.aspect_ratio, rel=0.01)
            if kind == "previews":
                assert image.size == (figure.width, figure.height)
    assert len(list(Path("assets").rglob("*.webp"))) == 2
    stats = json.loads(Path("data/stats.json").read_bytes())
    assert stats["total_figures"] == stats["total_papers"] == 1
    assert stats["by_venue"]["usenix_sec"] == 1
    assert stats["by_year"]["2025"] == 1
    assert stats["by_category"]["threat_model"] == 1
    assert stats["by_visual_pattern"] == {"framework": 1}
    assert stats["by_paper_tier"] == {"best_paper": 1}
    assert stats["by_venue_tier"] == {"big4": 1}


def test_cached_paper_with_two_figures(diagram_pdf: Path, monkeypatch: pytest.MonkeyPatch):
    """单篇论文可以贡献多张图，论文计数、图式计数和读取上限须独立。"""
    monkeypatch.chdir(diagram_pdf.parent)
    paper = _paper("https://example.org/enclave.pdf")
    cache = Path(".cache/pdfs")
    cache.mkdir(parents=True)
    with fitz.open(diagram_pdf) as doc:
        page = doc.new_page(width=620, height=800)
        page.draw_rect((40, 80, 230, 210), fill=(0.4, 0.6, 0.9))
        page.draw_line((40, 80), (230, 210), width=2)
        page.insert_text((40, 235), "Figure 2: Protocol sequence.")
        doc.save(cache / f"{paper.paper_id}.pdf")
    other = _paper(diagram_pdf.as_uri()).model_copy(
        update={"paper_id": "outside-limit", "awards": [], "artifact_badges": []}
    )
    Path("assets/thumbs/previews").mkdir(parents=True)
    Path("papers.jsonl").write_text(
        other.model_dump_json() + "\n" + paper.model_dump_json(), encoding="utf-8"
    )
    assert main(["--input", "papers.jsonl", "--max-papers", "1"]) == 0
    assert not (cache / "outside-limit.pdf").exists()
    index = GalleryIndex.model_validate_json(Path("data/figures.json").read_bytes())
    assert (index.total_papers, index.total_figures) == (1, 2)
    second = index.figures[1]
    assert second.pdf_url == paper.pdf_url and second.page_number == 2
    assert second.preview_path.startswith("assets/thumbs/previews/")
    assert second.column_layout == "single_column" and second.width < 640
    with Image.open(second.thumb_path) as thumb:
        assert thumb.size == (second.width, second.height)
    stats = json.loads(Path("data/stats.json").read_bytes())
    assert stats["by_venue"] == {"usenix_sec": 2} and stats["by_year"] == {"2025": 2}
    assert stats["by_category"] == {"threat_model": 1, "protocol_seq": 1}
    assert stats["by_visual_pattern"] == {"framework": 1, "sequence": 1}
    assert stats["by_paper_tier"] == {"best_paper": 2}
    assert stats["by_venue_tier"] == {"big4": 2}


def test_two_columns_and_scan_limits(tmp_path: Path):
    """同一行左图为带白边的位图，右图为矢量图。第七页另有一张图。"""
    path = tmp_path / "columns.pdf"
    png = io.BytesIO()
    raster = Image.new("RGB", (260, 140), "white")
    ImageDraw.Draw(raster).rectangle((15, 15, 244, 124), fill="blue")
    raster.save(png, format="PNG")
    with fitz.open() as doc:
        page = doc.new_page(width=620, height=800)
        page.insert_image((40, 80, 300, 220), stream=png.getvalue())
        page.insert_text((40, 240), "Fig. 2: Client view of the protocol for")
        page.draw_rect((320, 80, 580, 220), fill=(1, 0, 0))
        page.insert_text((320, 240), "Figure 3. Server view of the protocol for")
        page.insert_text((40, 253), "mobile applications.")
        page.insert_text((320, 253), "supported platforms.")
        page.draw_rect((40, 300, 300, 430), fill=(0, 1, 0))
        page.insert_text((40, 450), "Figure 4: Extra diagram.")
        for _ in range(6):
            page = doc.new_page()
        page.draw_rect((40, 90, 300, 230), fill=(0, 1, 0))
        page.insert_text((40, 250), "Figure 1: Outside the page limit.")
        doc.save(path)
    figures = sorted(extract_figures(path), key=lambda f: f.figure_number)
    assert [(f.figure_number, f.page_number) for f in figures] == [(2, 1), (3, 1)]
    assert [f.caption for f in figures] == [
        "Fig. 2: Client view of the protocol for mobile applications.",
        "Figure 3. Server view of the protocol for supported platforms.",
    ]
    for figure, channel, width in zip(figures, (2, 0), (230, 260), strict=True):
        assert figure.image.width == pytest.approx(width * 220 / 72, abs=40)
        pixel = figure.image.getpixel((figure.image.width // 2, figure.image.height // 2))
        assert pixel[channel] > 240 and pixel[2 - channel] < 10


def test_panels_and_numbered_labels(tmp_path: Path):
    """左对齐的短图注对应两张并列子图，图内长标注和步骤号都应保留。"""
    path = tmp_path / "panels.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=620, height=800)
        page.insert_text((40, 71), "end of the previous paragraph.")
        page.draw_rect((40, 80, 295, 220), fill=(0.6, 0.7, 0.9))
        page.draw_rect((325, 80, 580, 220), fill=(0.7, 0.9, 0.8))
        page.insert_text((60, 145), "Verify the integrity of each incoming request", fontsize=10)
        page.insert_text((350, 145), "2. Response")
        page.insert_text((133, 237), "(a) Before")
        page.insert_text((418, 237), "(b) After")
        page.insert_text((40, 260), "Fig. 1: TEE architecture before and after.")
        doc.save(path)
    (figure,) = extract_figures(path)
    assert figure.image.width == pytest.approx(540 * 220 / 72, abs=20)
    assert figure.image.height == pytest.approx(160 * 220 / 72, abs=18)
    assert figure.page_fraction[0] > 0.85


@pytest.mark.asyncio
async def test_retry_and_cache(tmp_path: Path, diagram_pdf: Path):
    paper = _paper("https://example.org/paper.pdf")
    data = diagram_pdf.read_bytes()
    cache = tmp_path / "pdfs"
    cache.mkdir()
    target = cache / f"{paper.paper_id}.pdf"
    target.write_bytes(b"invalid cache")
    attempts = 0

    def respond(request: httpx.Request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("模拟超时", request=request)
        if attempts == 2:
            return httpx.Response(200, content=b"<html>not a PDF</html>")
        return httpx.Response(200, content=data)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await download_pdf(paper, client, cache_dir=cache, retries=2) == target
        assert target.read_bytes() == data
        assert await download_pdf(paper, client, cache_dir=cache) == target
    assert attempts == 3


@pytest.mark.asyncio
async def test_download_concurrency_and_failures(tmp_path: Path, diagram_pdf: Path, monkeypatch):
    """失败任务不产生半份缓存，也不影响同批论文的位置和内容。"""
    papers = [
        _paper(f"https://example.org/{name}").model_copy(update={"paper_id": name})
        for name in ("first", "missing", "invalid", "last")
    ]
    data = diagram_pdf.read_bytes()
    active = peak = 0

    async def respond(request: httpx.Request):
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        if request.url.path == "/missing":
            return httpx.Response(404)
        if request.url.path == "/invalid":
            return httpx.Response(200, content=b"<html>Access denied</html>")
        return httpx.Response(200, content=data)

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    cache = tmp_path / "pdfs"
    results = await download_pdfs(papers, cache_dir=cache, concurrency=2, retries=0)
    assert peak == 2
    assert results == [cache / "first.pdf", None, None, cache / "last.pdf"]
    assert {file.name for file in cache.iterdir()} == {"first.pdf", "last.pdf"}


def test_reject_blank_small_extreme_and_text_table():
    assert quality_score(Image.new("RGB", (600, 400), "white")) == 0
    for size in ((279, 180), (400, 159), (1101, 200), (300, 1201)):
        image = Image.new("RGB", size, "white")
        ImageDraw.Draw(image).rectangle((10, 10, image.width // 2, image.height // 2), fill="blue")
        assert quality_score(image) == 0
    table = Image.new("RGB", (750, 480), "white")
    draw = ImageDraw.Draw(table)
    for y in range(4, 470, 16):
        for x in range(4, 750, 150):
            draw.text((x, y), f"Sample {x}   {y}   43.27%", fill="black")
    assert quality_score(table) == 0


def test_reject_noise_but_keep_scatter_plot():
    """随机噪点缺少空间结构，带坐标轴和成组标记的散点图应保留。"""
    rng = np.random.default_rng(42)
    noise = Image.fromarray(rng.integers(0, 256, (400, 600, 3), dtype=np.uint8))
    specks = Image.fromarray(np.where(rng.random((400, 600)) < 0.01, 0, 255).astype(np.uint8))
    for image in (noise, specks):
        assert quality_score(image) == 0
        assert curate_figure(_paper("https://example.org/paper.pdf"), CAPTION, image) is None

    plot = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(plot)
    draw.line([(40, 20), (40, 360), (580, 360)], fill="black", width=2)
    for x, y in rng.integers((50, 30), (570, 350), size=(1200, 2)):
        draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill="blue")
    assert quality_score(plot) > 0


def test_palette_ignores_background():
    image = Image.new("RGB", (500, 200), "white")
    for x, color in enumerate(("#000000", "#FAFAFA", "#1840C0", "#1840C0", "#CE2424")):
        image.paste(color, (x * 100, 0, (x + 1) * 100, 200))
    palette = extract_palette(image)
    assert {c.hue_group for c in palette} == {"blue", "red"}
    assert all(re.fullmatch(r"#[0-9A-Fa-f]{6}", c.hex) for c in palette)
    assert sum(c.ratio for c in palette if c.hue_group == "blue") == pytest.approx(2 / 3, abs=0.02)
    assert sum(c.ratio for c in palette) == pytest.approx(1.0, abs=0.01)


def test_red_green_risk():
    image = Image.new("RGB", (600, 300), "white")
    image.paste("#CA2424", (50, 50, 250, 250))
    image.paste("#16843A", (350, 50, 550, 250))
    result = curate_figure(_paper("https://example.org/paper.pdf"), CAPTION, image)
    assert result is not None and result["colorblind_safe"] is False


@pytest.mark.parametrize(
    ("caption", "expected"),
    [
        ("Attack flow and exploit chain", "attack_flow"),
        ("System architecture", "system_arch"),
        ("Authentication protocol sequence", "protocol_seq"),
        ("Coverage-guided fuzzing pipeline", "analysis_pipeline"),
        ("LLM prompt injection", "llm_ai_sec"),
        ("Cache side-channel", "hardware_sidechannel"),
        ("Large-scale empirical measurement", "empirical_measurement"),
    ],
)
def test_diagram_categories(caption, expected):
    paper = _paper("https://example.org/paper.pdf").model_copy(update={"title": "Overview", "abstract": ""})
    category, _, _ = classify_figure(paper, caption, 1.6)
    assert category == expected


@pytest.mark.parametrize(
    ("caption", "expected", "tags", "note"),
    [
        (
            "Trust boundaries between the adversary and the SGX enclave.",
            "threat_model",
            {"Trust Boundary", "TEE"},
            "宿主",
        ),
        (
            "Attack flow: step 1 bypasses the check, step 2 hijacks the session.",
            "attack_flow",
            {"Flowchart", "Hijacking"},
            "会话",
        ),
        (
            "Overall design and control flow of the kernel defense framework.",
            "system_arch",
            {"Architecture", "OS Kernel"},
            "内核",
        ),
        (
            "Sequence diagram of the key exchange between Alice and Bob.",
            "protocol_seq",
            {"Sequence Diagram", "Key Exchange"},
            "密钥",
        ),
        (
            "Workflow of the static taint analysis detector.",
            "analysis_pipeline",
            {"Pipeline", "Taint Analysis"},
            "污点",
        ),
        (
            "Indirect prompt injection against a RAG-based LLM agent.",
            "llm_ai_sec",
            {"Prompt Injection", "RAG", "LLM", "Agent"},
            "外部文档",
        ),
        (
            "Cache side-channel on a speculative microarchitecture.",
            "hardware_sidechannel",
            {"Cache", "Side-Channel"},
            "缓存",
        ),
        (
            "ECDFs of response sizes across the ecosystem.",
            "empirical_measurement",
            {"Matrix/Chart", "CDF"},
            "分位",
        ),
    ],
)
def test_security_figure_details(caption, expected, tags, note):
    """八类图注都要产生可检索的标签和对应的中文审稿提示。"""
    paper = _paper("https://example.org/paper.pdf").model_copy(
        update={"title": "A Measurement Study of System Architectures"}
    )
    image = Image.new("RGB", (600, 280), "white")
    image.paste("blue", (50, 50, 220, 220))
    result = curate_figure(paper, f"Figure 2: {caption}", image)
    assert result is not None
    assert result["paper_tier"] == "best_paper" and result["venue_tier"] == "big4"
    assert result["category"] == expected
    assert tags <= set(result["tags"])
    assert any(note in line for line in result["reviewer_notes"])


@pytest.mark.parametrize(
    ("caption", "expected", "secondary"),
    [
        ("Adversary’s view inside the TEE architecture.", "threat_model", ["system_arch"]),
        ("Threat model of an LLM agent framework.", "threat_model", ["llm_ai_sec", "system_arch"]),
        ("Trusted execution environment and untrusted host.", "threat_model", []),
        ("The adversary hijacks the session.", "attack_flow", ["threat_model"]),
        ("Timeline and overview of the kill chain.", "attack_flow", ["empirical_measurement"]),
        ("Overview of the attack workflow against an enclave.", "attack_flow", ["threat_model"]),
        ("Attack flow of a prompt-injection attack.", "attack_flow", ["llm_ai_sec"]),
        ("Exploit chain and privilege escalation in a protocol.", "attack_flow", ["protocol_seq"]),
        ("Step 1: SQL injection and authentication bypass.", "attack_flow", []),
        ("FPGA fault injection and power traces.", "hardware_sidechannel", []),
        ("LLM jailbreak and alignment after poisoning.", "llm_ai_sec", []),
        ("Overview of the RAG pipeline for AI agents.", "llm_ai_sec", ["analysis_pipeline"]),
        ("CDF of TLS handshake latency.", "empirical_measurement", ["protocol_seq"]),
        ("Distribution of TLS handshake times.", "empirical_measurement", ["protocol_seq"]),
        ("Round 2: the prover sends a message to the verifier.", "protocol_seq", []),
        ("Alice and Bob in round 3.", "protocol_seq", []),
        ("Overview of symbolic execution and fuzzing.", "analysis_pipeline", []),
        ("Workflow of the detector.", "analysis_pipeline", []),
        ("System design and component overview.", "system_arch", []),
    ],
)
def test_caption_priority_and_secondary_categories(caption, expected, secondary):
    """只有图注支持的其他图式才应成为次类，通用引导语和背景主题不占名额。"""
    paper = _paper("https://example.org/paper.pdf").model_copy(
        update={
            "title": "A Measurement Framework for Large-Scale Surveys",
            "abstract": "A timeline, breakdown and comparison of ecosystem distributions. " * 10,
        }
    )
    category, others, tags = classify_figure(paper, caption, 2.6)
    assert (category, others) == (expected, secondary)
    assert len(tags) == len(set(tags))
    if expected == "empirical_measurement":
        assert "Sequence Diagram" not in tags
    else:
        assert "Matrix/Chart" not in tags
    if "enclave" in caption:
        assert "Trust Boundary" not in tags


def test_aspect_ratio_breaks_ties_and_secondary_categories_are_bounded():
    paper = _paper("https://example.org/paper.pdf").model_copy(update={"title": "", "abstract": ""})
    caption = "Protocol and workflow"
    assert classify_figure(paper, caption, 0.8)[:2] == ("protocol_seq", ["analysis_pipeline"])
    assert classify_figure(paper, caption, 2.4)[:2] == ("analysis_pipeline", ["protocol_seq"])
    paper = paper.model_copy(update={"title": "Protocol"})
    assert classify_figure(paper, caption, 2.4)[0] == "protocol_seq"
    caption = "Threat model and trust boundary for an LLM agent architecture with an analysis workflow."
    primary, secondary, _ = classify_figure(paper, caption, 1.5)
    assert primary == "threat_model"
    assert secondary == ["analysis_pipeline", "llm_ai_sec"]


def test_metadata_fallback_and_word_boundaries():
    paper = _paper("https://example.org/paper.pdf").model_copy(
        update={"title": "Rowhammer", "abstract": "A protocol handshake between Alice and Bob."}
    )
    assert classify_figure(paper, "Figure 1: Example", 0.8)[:2] == ("hardware_sidechannel", [])
    paper = paper.model_copy(update={"title": ""})
    assert classify_figure(paper, "", 0.8)[:2] == ("protocol_seq", [])
    paper = paper.model_copy(update={"abstract": ""})
    category, others, tags = classify_figure(paper, "Storage and background fragmentation", 2.5)
    assert (category, others) == ("system_arch", [])
    assert {"RAG", "TEE", "Sequence Diagram"}.isdisjoint(tags)
    paper = paper.model_copy(update={"title": "Blockchain kernel security"})
    assert set(classify_figure(paper, "Motivating example", 1.5)[2]) == {"Blockchain", "OS Kernel"}


def test_visual_sequence_hint_is_weaker_than_caption():
    """三条竖向生命线和多条横向消息线可以补足缺失的图注。"""
    paper = _paper("https://example.org/paper.pdf").model_copy(update={"title": "", "abstract": ""})
    image = Image.new("RGB", (420, 540), "white")
    draw = ImageDraw.Draw(image)
    for x in (40, 210, 380):
        draw.line((x, 20, x, 520), fill="black", width=2)
    for y in (80, 160, 240, 320, 400):
        draw.line((40, y, 380, y), fill="black", width=2)
    result = curate_figure(paper, "", image)
    assert result["category"] == "protocol_seq" and "Sequence Diagram" in result["tags"]
    assert curate_figure(paper, "Attack flow", image)["category"] == "attack_flow"


def test_chart_axes_and_bordered_panels():
    """坐标轴可以辅助识别无图注的图表，带外框的并列面板不能据此推断时序。"""
    paper = _paper("https://example.org/paper.pdf").model_copy(update={"title": "", "abstract": ""})
    chart = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(chart)
    draw.line([(40, 20), (40, 360), (580, 360)], fill="black", width=3)
    draw.line([(40, 340), (200, 250), (340, 290), (560, 40)], fill="blue", width=3)
    assert curate_figure(paper, "", chart)["category"] == "empirical_measurement"
    draw.line((250, 20, 250, 360), fill="black", width=2)
    draw.text((10, 100), "0.8", fill="black")
    draw.text((250, 370), "10", fill="black")
    assert curate_figure(paper, "", chart)["category"] == "empirical_measurement"
    panels = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(panels)
    for x in (5, 305):
        draw.rectangle((x, 10, x + 290, 390), outline="black", width=3)
        draw.line((x, 200, x + 290, 200), fill="blue", width=3)
    assert curate_figure(paper, "", panels)["category"] == "system_arch"
    block = Image.new("RGB", (600, 400), "white")
    block.paste("blue", (30, 10, 580, 390))
    assert curate_figure(paper, "", block)["category"] == "system_arch"


@pytest.mark.parametrize(
    ("caption", "expected"),
    [
        ("Conceptual comparison of two paradigms", "conceptual"),
        ("Comparison between ERASER and naive strategies", "conceptual"),
        ("System architecture for low-latency inference", "framework"),
        ("Overview of the threat model and trust boundaries", "framework"),
        ("Internal components of the memory controller", "architecture"),
        ("Block diagram of the accelerator", "architecture"),
        ("Computing kNN Distance Distribution", "pipeline"),
        ("Workflow of the performance evaluation", "pipeline"),
        ("Evaluation pipeline. We measure accuracy and throughput.", "pipeline"),
        ("Message exchange during the TLS handshake", "sequence"),
        ("Timing diagram of a low-latency protocol", "sequence"),
        ("A taxonomy of privacy risks", "taxonomy"),
        ("Feature comparison matrix of the frameworks", "taxonomy"),
        ("Venn diagram of response headers", "taxonomy"),
        ("Fig. 1. ECDFs of TLS handshake times", "data_chart"),
        ("CCDF of response times", "data_chart"),
        ("Bar chart of the results", "data_chart"),
        ("Heat-map of importance scores", "data_chart"),
        ("Box plots of model outputs", "data_chart"),
        ("t-SNE representations of sensor readings", "data_chart"),
        ("Latency breakdown of the protocol", "data_chart"),
        ("Distribution of TLS handshake times", "data_chart"),
        ("TLS handshake latency", "data_chart"),
        ("Throughput of the evaluation pipeline", "data_chart"),
        ("Runtime overhead", "data_chart"),
        ("Classification accu- racy", "data_chart"),
        ("Evaluation comparison of different frameworks", "data_chart"),
        ("Accuracy of the analysis pipeline", "data_chart"),
        ("Experimental results of the protocol workflow", "data_chart"),
    ],
)
def test_visual_patterns(caption, expected):
    assert classify_visual_pattern(caption, figure_number=1, page_number=1) == expected


def test_visual_pattern_context_and_geometry():
    """后段位置只增强量化线索，明确的构图说明优先。"""
    assert classify_visual_pattern("Comparison of two methods", 1, 2) == "conceptual"
    assert classify_visual_pattern("Comparison of two methods", 5, 8) == "data_chart"
    assert classify_visual_pattern("Study workflow", 10, 13) == "pipeline"
    assert classify_visual_pattern("", 10, 13) == "architecture"
    image = Image.new("RGB", (800, 360), "white")
    draw = ImageDraw.Draw(image)
    for offset in (0, 400):
        draw.line([(offset + 40, 20), (offset + 40, 320), (offset + 380, 320)], fill="black", width=3)
        draw.line([(offset + 40, 275), (offset + 180, 250), (offset + 375, 40)], fill="blue", width=2)
        for y in range(40, 311, 30):
            draw.text((offset + 5, y), str(y / 100), fill="black")
    assert quality_score(image) > 0
    assert classify_visual_pattern("", image=image) == "data_chart"
    sequence = Image.new("RGB", (420, 540), "white")
    draw = ImageDraw.Draw(sequence)
    for x in (40, 210, 380):
        draw.line((x, 20, x, 520), fill="black", width=2)
    for y in (80, 160, 240, 320, 400):
        draw.line((40, y, 380, y), fill="black", width=2)
    assert classify_visual_pattern("", image=sequence) == "sequence"


def test_visual_pattern_preserves_research_category():
    paper = _paper("https://example.org/example.pdf")
    image = Image.new("RGB", (600, 300), "white")
    image.paste("blue", (50, 50, 250, 250))
    result = curate_figure(paper, "TLS handshake latency", image)
    assert result["visual_pattern"] == "data_chart"
    assert result["category"] == "protocol_seq"


def test_chart_in_index_with_split_caption(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """图号和说明分属同一基线的两个文本行，图注没有出现任何图表关键词。"""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "groups.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_text((40, 70), "Evaluation")
        page.draw_rect((85, 130, 258, 230))
        for j in range(5):
            page.insert_text((64, 234 - j * 25), str(j * 10), fontsize=9)
            page.draw_rect((94 + j * 30, 215 - j * 14, 114 + j * 30, 230), fill=(0.1, 0.6, 0.9))
        page.insert_text((40, 262), "Fig. 5.", fontsize=10)
        page.insert_text((91, 262), "Quality in each group.", fontsize=10)
        doc.save(path)
    Path("papers.jsonl").write_text(_paper(path.as_uri()).model_dump_json(), encoding="utf-8")
    assert main(["--input", "papers.jsonl"]) == 0
    (figure,) = GalleryIndex.model_validate_json(Path("data/figures.json").read_bytes()).figures
    assert figure.caption == "Fig. 5. Quality in each group."
    assert figure.visual_pattern == "data_chart"
    assert figure.figure_number == 5 and figure.page_number == 1
    stats = json.loads(Path("data/stats.json").read_bytes())
    assert stats["by_visual_pattern"] == {"data_chart": 1}
    assert stats["by_category"] == {figure.category: 1}


def test_trim_header_but_keep_legend():
    """页边孤立的短文字应移除，相同位置的彩色图例应保留。"""
    image = Image.new("RGB", (600, 300), "white")
    draw = ImageDraw.Draw(image)
    draw.text((3, 2), "Example et al.", fill="black")
    draw.rectangle((10, 55, 590, 295), outline="black", width=2)
    assert trim_running_header(image).size == (600, 249)
    draw.rectangle((95, 4, 105, 10), fill="blue")
    assert trim_running_header(image).size == image.size


def test_percentage_scale_and_numbered_steps():
    """百分比刻度可不等距，标号递增的流程步骤不能算作坐标轴。"""
    with fitz.open() as doc:
        page = doc.new_page()
        for i in range(1, 6):
            page.insert_text((40 + 40 * i, 80), str(i))
            page.insert_text((60, 100 + 24 * i), str(i))
        assert not _has_chart_scale(page, page.rect)
        for value in (1, 5, 10):
            page.insert_text((40 + 16 * value, 300), f"{value}%")
        assert _has_chart_scale(page, page.rect)
