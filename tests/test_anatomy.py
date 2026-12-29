"""用合成 PDF 验证章节边界、按篇统计和跨文件聚合。"""

import json
import re
import sys
from datetime import datetime
from pathlib import Path

import httpx
import pymupdf as fitz
import pytest

# 直接运行 pytest 时也能从仓库根目录导入管线。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import anatomy
from pipeline.models import VENUE_CATALOG, PaperRecord


def _paper(paper_id: str, venue: str = "ndss") -> PaperRecord:
    return PaperRecord(
        paper_id=paper_id, venue=venue, venue_name=VENUE_CATALOG[venue]["name"],
        title=f"Paper {paper_id}", year=2025, paper_url=f"https://example.org/{paper_id}",
        pdf_url=f"https://example.org/{paper_id}.pdf",
    )


def _pdf(path: Path, *pages: list[str]) -> Path:
    """每个列表生成一页，井号开头的行使用加粗大字号。"""
    with fitz.open() as doc:
        for lines in pages:
            page = doc.new_page()
            for i, text in enumerate(lines):
                heading = text.startswith("#")
                page.insert_text(
                    (48, 65 + i * 28), text.removeprefix("#"),
                    fontsize=14 if heading else 10, fontname="hebo" if heading else "helv",
                )
        doc.save(path)
    return path


def _jsonl(path: Path, *papers: PaperRecord) -> Path:
    path.write_text("\n".join(p.model_dump_json() for p in papers) + "\n", encoding="utf-8-sig")
    return path


def test_standard_paper(tmp_path):
    path = _pdf(
        tmp_path / "paper.pdf",
        ["#Title", "Abstract and keywords", "#1. Introduction", "See Figure 99 for details.",
         "#2. Preliminaries", "Background material", "#2.1 Threat Model", "A subsection."],
        ["#3. Problem Statement", "Assumptions", "#4. Architecture", "Figure 1: Main system.",
         "#5 Implementation", "Table 1. Versions.", "Table 20 lists the options."],
        ["#6 Evaluation", "Fig. 2. Timing.", "Figure 1: Repeated caption.", "Figure 12 shows results.",
         "#7 Security Analysis", "Proof text", "#8 Limitations", "Further questions"],
        ["#9 Related Work", "Prior studies", "#10 Ethical Considerations", "Review notes",
         "#11 Dataset", "Data collection", "#12 Conclusions", "Last words."],
        ["#References", "[1] Example publication."],
        ["[2] Another publication."],
        ["#Appendix A: Details", "#13. Experiments", "TABLE II: Results.", "Figure A.1: Extra plot."],
    )
    result = anatomy.analyze_paper(_paper("sample"), path)
    assert result["paper_id"] == "sample"
    assert result["total_pages"] == 7
    assert (result["body_pages"], result["references_pages"], result["appendix_pages"]) == (4, 2, 1)
    assert (result["figure_count"], result["table_count"]) == (3, 2)
    sections = result["sections"]
    assert result["section_count"] == len(sections) == 12
    assert [s["key"] for s in sections] == [
        "introduction", "background", "threat_model", "design", "implementation", "evaluation",
        "security_analysis", "discussion", "related_work", "ethics", "other", "conclusion",
    ]
    assert sections[0]["char_count"] == len("SeeFigure99fordetails.")
    assert sections[-1]["end_page"] == 4
    assert sum(s["est_pages"] for s in sections) == pytest.approx(4, abs=0.003)
    assert sum(s["share_pct"] for s in sections) == pytest.approx(100, abs=0.003)


def test_character_share_and_page_span(tmp_path):
    path = _pdf(
        tmp_path / "span.pdf",
        ["#1 Introduction", "a" * 60],
        ["b" * 10, "#2 Design", "c" * 30],
        ["#Bibliography", "[1] Title"],
    )
    result = anatomy.analyze_pdf(path)
    intro, design = result["sections"]
    assert (intro["start_page"], intro["end_page"]) == (1, 2)
    assert (design["start_page"], design["end_page"]) == (2, 2)
    assert (intro["char_count"], design["char_count"]) == (70, 30)
    assert (intro["share_pct"], design["share_pct"]) == (70, 30)
    assert (intro["est_pages"], design["est_pages"]) == (1.25, 0.75)
    assert (result["references_pages"], result["appendix_pages"]) == (1, 0)


def test_mixed_page_and_letter_appendix(tmp_path):
    path = _pdf(
        tmp_path / "shared.pdf",
        ["#1. Conclusion", "x" * 20, "#References", "[1] Reference.", "#A Extra Results", "Fig. 3: Plot."],
    )
    result = anatomy.analyze_pdf(path)
    parts = [result[k] for k in ("body_pages", "references_pages", "appendix_pages")]
    assert all(0 < part < 1 for part in parts)
    assert sum(parts) == pytest.approx(1, abs=0.001)
    assert result["sections"][0]["char_count"] == 20
    assert result["sections"][0]["est_pages"] == result["body_pages"]
    assert result["figure_count"] == 1


def test_roman_small_caps_ignore_lists_and_inline_appendix(tmp_path):
    path = _pdf(
        tmp_path / "roman.pdf",
        ["I. INTRODUCTION", "The first part ends with a reference to", "Appendix A.",
         "A. Implementation", "II.THREAT MODEL", "1 if a condition holds", "2 RETURN X",
         "III. A CASE STUDY", "TABLE I", "Measurements follow.", "IV. CONCLUSION", "Last words."],
        ["REFERENCES", "[1] Text"],
        ["APPENDIX", "V. METHODOLOGY", "Fig. 4: In the appendix."],
    )
    result = anatomy.analyze_pdf(path)
    assert [s["key"] for s in result["sections"]] == [
        "introduction", "threat_model", "evaluation", "conclusion"
    ]
    assert (result["body_pages"], result["references_pages"], result["appendix_pages"]) == (1, 1, 1)
    assert result["table_count"] == result["figure_count"] == 1


def test_separate_numbers_wrapped_title_and_contents(tmp_path):
    path = tmp_path / "split.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 70), "1 Introduction", fontsize=10, fontname="hebo")
        page.insert_text((40, 90), "2 Threat Model", fontsize=10, fontname="hebo")
        page = doc.new_page()
        for y, number, title in [(70, "1", "Introduction"), (155, "2", "Threat")]:
            page.insert_text((40, y), number, fontsize=14, fontname="hebo")
            page.insert_text((70, y), title, fontsize=14, fontname="hebo")
        page.insert_text((70, 172), "Model", fontsize=14, fontname="hebo")
        page.insert_text((40, 189), "2.1", fontsize=14, fontname="hebo")
        page.insert_text((72, 189), "Design", fontsize=14, fontname="hebo")
        page.insert_text((40, 210), "These are the assumptions of the model.", fontsize=10)
        page.insert_text((40, 225), "57 lines of code are changed", fontsize=14)
        page.insert_text((40, 240), "1. List item", fontsize=10, fontname="hebo")
        page.insert_text((40, 260), "Threat Model", fontsize=7, fontname="hebo")
        doc.save(path)
    intro, threat = anatomy.analyze_pdf(path)["sections"]
    assert intro["start_page"] == 2
    assert threat["title"] == "Threat Model"
    assert threat["key"] == "threat_model"
    assert threat["char_count"] > 0


def test_same_font_roman_titles(tmp_path):
    path = _pdf(
        tmp_path / "plain.pdf",
        ["I. Introduction", "A short summary.", "II. Network Model", "Assumptions and notation.",
         "III. Testbed Results", "Detailed observations.", "IV describes other experiments."],
    )
    result = anatomy.analyze_pdf(path)
    assert [s["key"] for s in result["sections"]] == ["introduction", "other", "evaluation"]


def test_unnumbered_sections_and_local_paths(tmp_path):
    path = _pdf(
        tmp_path / "local.pdf",
        ["#Introduction", "A study.", "#Background and Motivation", "Preliminary notes.",
         "#System Design", "Components.", "#Our Dataset", "Some data."],
        ["#Appendix A", "Details."],
    )
    paper = _paper("local").model_copy(update={"pdf_url": path.as_uri(), "paper_url": path.as_uri()})
    result = anatomy.analyze_paper(paper, path)
    assert "file:" not in json.dumps(result)
    assert [s["key"] for s in result["sections"]] == ["introduction", "background", "design", "other"]
    assert (result["body_pages"], result["references_pages"], result["appendix_pages"]) == (1, 0, 1)


@pytest.mark.parametrize(("titles", "key"), [
    (["Motivation", "Background"], "background"),
    (["Threat Model", "Security Model"], "threat_model"),
    (["Methodology", "Approach", "Overview", "System Design"], "design"),
    (["Case Study", "Measurement", "Experiments"], "evaluation"),
    (["Formal Verification", "Proofs"], "security_analysis"),
    (["Discussion", "Countermeasures"], "discussion"),
    (["Ethics", "Responsible Disclosure", "Data Availability"], "ethics"),
])
def test_normalization(titles, key):
    assert all(anatomy.normalize_section(title) == key for title in titles)


def test_aggregate_venues_and_repeated_categories(tmp_path):
    long = _pdf(
        tmp_path / "long.pdf",
        ["#1 Introduction", "a" * 20],
        ["#2 Measurement", "b" * 10, "#3 Case Study", "c" * 10],
        ["#References", "[1] Paper"],
        ["#Appendix", "Figure 1: Plot", "Table 1: Results"],
    )
    short = _pdf(tmp_path / "short.pdf", ["#1 Introduction", "Short text"])
    papers = [
        anatomy.analyze_paper(_paper("a"), long),
        anatomy.analyze_paper(_paper("b"), short),
        anatomy.analyze_paper(_paper("c", "ieee_sp"), long),
    ]
    report = anatomy.aggregate_venues(papers)
    assert report["total_papers_analyzed"] == 3
    assert datetime.fromisoformat(report["generated_at"]).tzinfo
    assert len(report["section_catalog"]) == 12
    for item in report["section_catalog"].values():
        assert item["zh"] and item["en"] and re.fullmatch(r"#[\da-fA-F]{6}", item["color"])
    assert set(report["venues"]) == {"ndss", "ieee_sp"}
    venue = report["venues"]["ndss"]
    assert venue["paper_count"] == 2
    assert venue["avg_total_pages"] == venue["median_total_pages"] == 2.5
    assert venue["avg_body_pages"] == 1.5
    assert venue["avg_references_pages"] == venue["avg_appendix_pages"] == 0.5
    assert venue["avg_sections"] == 2
    assert venue["avg_figures"] == venue["avg_tables"] == 0.5
    assert venue["section_stats"]["evaluation"] == {
        "presence_pct": 50, "avg_est_pages": 0.5, "avg_share_pct": 25,
    }
    assert venue["section_stats"]["introduction"]["presence_pct"] == 100
    assert venue["section_stats"]["design"]["presence_pct"] == 0
    assert venue["common_outlines"][0]["outline"] == ["introduction", "evaluation"]
    assert {p["paper_id"] for p in venue["sample_papers"]} == {"a", "b"}
    assert report["venues"]["ieee_sp"]["section_stats"]["evaluation"]["presence_pct"] == 100


def test_top_outlines_and_sample_limit(tmp_path):
    papers = []
    for title, count in [("Design", 3), ("Implementation", 5), ("Proofs", 4), ("Results", 1)]:
        path = _pdf(tmp_path / f"{title}.pdf", ["#1 Introduction", "Intro", f"#2 {title}", "Content"])
        papers.extend(anatomy.analyze_paper(_paper(f"{title}-{i}"), path) for i in range(count))
    result = anatomy.aggregate_venues(papers)["venues"]["ndss"]
    assert result["paper_count"] == 13
    assert len(result["sample_papers"]) == 12
    assert [o["count"] for o in result["common_outlines"]] == [5, 4, 3]
    assert result["common_outlines"][0]["outline"] == ["introduction", "implementation"]


def test_cli_offline_deduplicates_and_skips_unreadable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(anatomy, "download_pdfs", lambda *a, **kw: pytest.fail("离线模式调用了下载器"))
    cache = tmp_path / "cache"
    cache.mkdir()
    _pdf(cache / "a.pdf", ["#1 Introduction", "Text"])
    _pdf(cache / "b.pdf", ["#1 Conclusion", "Content"])
    _pdf(cache / "empty.pdf", [])
    (cache / "bad.pdf").write_bytes(b"%PDF-broken")
    _jsonl(Path("first.jsonl"), _paper("a"), _paper("missing"), _paper("bad"))
    _jsonl(Path("second.jsonl"), _paper("a"), _paper("b", "acm_ccs"), _paper("empty"))
    assert anatomy.main(["--input", "first.jsonl, second.jsonl", "--cache-dir", "cache", "--no-download"]) == 0
    data = json.loads(Path("data/venue_anatomy.json").read_text(encoding="utf-8"))
    assert data["total_papers_analyzed"] == 2
    assert set(data["venues"]) == {"ndss", "acm_ccs"}
    assert not (cache / "missing.pdf").exists()


def test_cli_download_and_cache(tmp_path, monkeypatch):
    body = _pdf(tmp_path / "source.pdf", ["#1 Introduction", "Content"]).read_bytes()
    input_path = _jsonl(tmp_path / "papers.jsonl", _paper("download"))
    output = tmp_path / "result.json"
    cache = tmp_path / "pdfs"
    calls = []

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(200, content=body)

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    args = ["--input", str(input_path), "--output", str(output), "--cache-dir", str(cache)]
    assert anatomy.main(args) == 0
    assert anatomy.main(args) == 0
    assert calls == ["https://example.org/download.pdf"]
    assert (cache / "download.pdf").read_bytes() == body
    assert json.loads(output.read_text(encoding="utf-8"))["total_papers_analyzed"] == 1
