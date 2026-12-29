"""用离线网页片段、内存 PDF 和模拟请求验证主会名单。"""

import json
from pathlib import Path

import httpx
import pymupdf
import pytest

from pipeline.models import PaperRecord
from pipeline.sources.awards import (
    ARTIFACT,
    BEST,
    MENTION,
    OUTPUT,
    PAPER,
    AwardsCollector,
    award_urls,
    check_pdf,
    merge_awards,
    normalize_award,
    parse_artifacts,
    parse_ccs,
    parse_ieee,
    parse_mentions,
    parse_ndss,
    parse_usenix,
    read_records,
    title_key,
)
from pipeline.sources.base import RequestLimiter


def test_default_awards_manifest():
    assert OUTPUT == Path("data/awards_manifest.jsonl")
    records = read_records(Path(__file__).resolve().parents[1] / OUTPUT)
    assert records and all(record.awards for record in records)


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Distinguished Paper Awards", PAPER),
        ("2026 Best Paper Award Winners", BEST),
        ("Distinguished Paper Award Winner and Winner of the 2024 Internet Defense Prize", PAPER),
        ("Winner of the Distinguished Artifact Award", ARTIFACT),
        ("2025 Artifact Evaluation Award Winners", ARTIFACT),
        ("Paper Awards: Honorable Mentions", MENTION),
        ("Honorable Mention", MENTION),
        ("Paper Awards: Runners-Up", None),
        ("MADWeb 2025 Best Paper", None),
        ("Distinguished Artifact Reviewer Awards", None),
        ("Best Poster Award", None),
        ("Test of Time Award", None),
        ("Distinguished Paper Award Candidate", None),
    ],
)
def test_award_labels(label, expected):
    assert normalize_award(label) == expected


@pytest.fixture
def usenix():
    return """
    <article class="node-paper">
      <a href="/conference/usenixsecurity25/presentation/smith">First Paper</a>
      <div class="field-name-field-paper-people-text"><p>Alex Smith, <em>University</em></p>
        <p>Distinguished Paper Award Winner</p><p>Distinguished Artifact Award Winner</p>
      </div>
    </article>
    <article class="node-paper">
      <a href="/conference/usenixsecurity25/presentation/jones">A Longer Paper Title</a>
    </article>
    <article class="node-paper">
      <a href="/conference/usenixsecurity25/presentation/wu">Ordinary Paper</a>
      <div class="abstract"><p>Distinguished Paper Award Winner</p></div>
    </article>
    <article class="node-paper">
      <a href="/conference/usenixsecurity24/presentation/old">Previous Year</a>
      <p class="award">Distinguished Paper Award Winner</p>
    </article>"""


def _pdf(title, heading="Paper Awards: Honorable Mentions"):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((25, 40), heading, fontsize=16, fontname="hebo")
        page.insert_text((25, 70), title, fontsize=10, fontname="hebo")
        page.insert_text((25, 120), "A. Jones, Example University", fontsize=10)
        for _ in range(3):
            doc.new_page()
        return doc.tobytes()


def test_usenix_annex_and_dual_award(usenix):
    annex = _pdf("A Longer\nPaper Title")
    titles = parse_mentions(annex)
    assert titles == ["A Longer Paper Title"]
    assert parse_mentions(_pdf("Example", "Paper Awards: Runners-Up")) == []
    p, q = parse_usenix(usenix, 2025, titles)
    assert p.paper_id == "usenix_sec-2025-smith"
    assert p.awards == [PAPER, ARTIFACT]
    assert q.awards == [MENTION]
    assert check_pdf(q, annex)
    assert not check_pdf(p, annex)
    assert not check_pdf(p, b"<html>login</html>")
    assert not check_pdf(p, b"%PDF-corrupt")
    with pytest.raises(ValueError, match="对齐"):
        parse_usenix(usenix, 2025, ["Missing title"])


@pytest.fixture
def ndss():
    return """
    <h3>2026 Best Paper Award Winners</h3>
    <p><a href="https://www.ndss-symposium.org/ndss-paper/stale/"></a>
       <strong><a href="https://www.ndss-symposium.org/ndss-paper/main/">Best Study</a></strong>
       <br>Jane Li (Lab), A. Wise (University)</p>
    <h3>2026 Distinguished Artifact Award Winners</h3>
    <p><a href="https://www.ndss-symposium.org/ndss-paper/tool/"><b>Tool Study</b></a></p>
    <h3>2026 Test of Time Award</h3>
    <p><a href="https://www.ndss-symposium.org/ndss-paper/old/">Older Work</a></p>
    <h3>MADWeb 2026 Best Paper</h3>
    <p><a href="https://www.ndss-symposium.org/ndss-paper/mad/">Workshop</a></p>"""


def test_ndss_section_boundaries(ndss):
    p, q = parse_ndss(ndss, 2026)
    assert p.awards == [BEST] and p.paper_id == "ndss-2026-main"
    assert p.authors == ["Jane Li", "A. Wise"]
    assert q.awards == [ARTIFACT]
    assert parse_ndss(ndss, 2027) == []


@pytest.fixture
def ieee():
    return """
    <h1 id="distinguished-paper-awards">Distinguished Paper Awards</h1>
    <div class="panel-group">
      <div class="list-group-item"><b>Sample: A Study</b><br>
        A. Doe<sup>1</sup>, J. Wu<sup>2</sup><br>Research Lab</div>
      <div class="list-group-item"><b>TITLE</b><br>AUTHORS<br>AFFILIATIONS</div>
    </div>
    <h1>Distinguished Reviewers</h1>
    <div><div class="list-group-item"><b>Person</b></div></div>"""


def test_ieee_split_pages_and_placeholders(ieee):
    papers = parse_ieee(ieee, 2026)
    artifacts = parse_ieee(
        ieee.replace("Paper Awards", "Artifact Awards").replace(
            "Sample: A Study", "Sample - A study"
        ),
        2026,
    )
    (p,) = merge_awards(papers + artifacts + papers)
    assert p.awards == [PAPER, ARTIFACT]
    assert p.authors == ["A. Doe", "J. Wu"]
    assert papers[0].awards == [PAPER]
    assert len(award_urls("ieee_sp", 2026)) == 2
    assert award_urls("ieee_sp", 2024)[0].endswith("/awards.html")


@pytest.fixture
def ccs():
    return """
    <h2 id="distinguished-paper-awards">Distinguished Paper Awards</h2>
    <ul><li>First Work (Paper 1093)
        <ul><li><strong>Authors</strong>: A. Smith, B. Liu</li></ul></li></ul>
    <h2 id="distinguished-artifact-awards">Distinguished Artifact Awards</h2>
    <ul><li>First Work</li></ul>
    <h2>Distinguished Artifact Reviewer Awards</h2><ul><li>Reviewer</li></ul>"""


def test_ccs_2024_nested_lists(ccs):
    (p,) = parse_ccs(ccs, 2024)
    assert p.awards == [PAPER, ARTIFACT]
    assert (p.title, p.authors) == ("First Work", ["A. Smith", "B. Liu"])
    assert PaperRecord.model_validate_json(p.model_dump_json()) == p


def test_ccs_2025_json():
    data = {
        "paper": [
            {
                "title": "Distinguished Paper Award",
                "recipients": [{"title": "Example", "authors": "A. Smith, and B. Liu"}],
            },
            {"title": "Best Poster Award", "recipients": [{"title": "Poster"}]},
            {"title": "CCS Test of Time Award", "recipients": [{"title": "Old"}]},
        ]
    }
    (p,) = parse_ccs(json.dumps(data), 2025)
    assert p.authors == ["A. Smith", "B. Liu"] and p.title == "Example"
    assert award_urls("acm_ccs", 2025)[0].endswith("assets/awards.json")


def test_ccs_2026_sections():
    html = """
    <h3>CCS Test of Time Award</h3><ul><li>Old</li></ul>
    <h3>Distinguished Artifact Award</h3><ul><li>
    <p class="award-title">New Tool</p><p class="award-authors">Jane and Ava</p>
    </li></ul><h3>Best Poster Award</h3><ul><li>Poster</li></ul>"""
    (p,) = parse_ccs(html, 2026)
    assert (p.title, p.authors, p.awards) == ("New Tool", ["Jane", "Ava"], [ARTIFACT])


def test_evaluated_links_and_badges():
    html = """
    <table><tr><td>Sample 🏆 Distinguished Artifact Award</td>
      <td><img alt="Artifacts Available (v1.1)"></td>
      <td><img alt="Artifacts Evaluated - Functional"></td><td></td>
      <td><a href="https://doi.org/10.5281/zenodo.123">1</a>
          <a href="files/appendix.pdf">Appendix</a></td>
      <td><a href="https://example.com/">Link in paper</a></td>
    </tr></table>"""
    assert parse_artifacts(html)["sample"] == (
        "https://doi.org/10.5281/zenodo.123",
        ["Available", "Functional"],
    )


@pytest.mark.asyncio
async def test_reject_redirected_edition(ndss):
    def respond(request):
        if "/ndss2027/" in str(request.url):
            return httpx.Response(302, headers={"Location": "/ndss2026/"})
        return httpx.Response(200, text=ndss.replace("2026", "2027"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        src = AwardsCollector(client=client, limiter=RequestLimiter(interval=0))
        assert await src.winners("ndss", 2027) == []
        with pytest.raises(ValueError, match="不完整"):
            await src.winners("ndss", 2026)


@pytest.mark.asyncio
async def test_existing_id_and_pdf_match(ccs):
    (old,) = parse_ccs(ccs, 2024)
    old.paper_id = "acm_ccs-2024-example"
    old.title = "First Work."
    old.pdf_url = "https://example.org/study.pdf"
    old.awards = []

    def respond(request):
        assert str(request.url) == old.pdf_url
        return httpx.Response(200, content=_pdf(old.title))

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        source = AwardsCollector([old], client=client)
        (row,) = parse_ccs(ccs, 2024)
        result = await source._green_paper(row)
        assert result.paper_id == old.paper_id and result.title == old.title
        assert result.pdf_url == old.pdf_url and result.awards == [PAPER, ARTIFACT]
        assert title_key("Sui Lutris: A Blockchain") == title_key("Lutris: A Blockchain")


@pytest.mark.asyncio
@pytest.mark.parametrize("status, expected", [(403, True), (404, False), (200, False)])
async def test_publisher_links_require_registration(ccs, status, expected):
    (p,) = parse_ccs(ccs, 2024)
    p.doi = "10.1145/3658644.3670341"
    requests = []

    def respond(request):
        requests.append(str(request.url))
        return httpx.Response(status, text="<html>Access denied</html>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        source = AwardsCollector(client=client, limiter=RequestLimiter(interval=0))
        assert await source._registered_acm_pdf(p) is expected
        assert (p.paper_id in source.blocked) is expected
        assert bool(p.pdf_url) is expected
        assert requests == [f"https://dl.acm.org/doi/pdf/{p.doi}"]
        p.doi = "10.1145/0000000.1111111"
        assert not await source._registered_acm_pdf(p)
        assert len(requests) == 1


@pytest.mark.asyncio
async def test_ccs_crossref_title_and_volume_filter():
    (p,) = parse_ccs(
        """
        <h3>Distinguished Paper Award</h3>
        <ul><li><p class="award-title">Sample: A Study</p></li></ul>
    """,
        2026,
    )

    def respond(request):
        if request.url.host == "api.dblp.org":
            return httpx.Response(200, json={"result": {}})
        assert request.url.host == "api.crossref.org"
        return httpx.Response(
            200,
            json={
                "message": {
                    "items": [
                        {"DOI": "10.1145/3830454.111", "title": ["<i>Sample:</i> A Study"]},
                        {"DOI": "10.1145/3830454.222", "title": ["Similar Study"]},
                        {"DOI": "10.1145/0000000.333", "title": ["Sample: A Study"]},
                    ]
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        source = AwardsCollector(client=client, limiter=RequestLimiter(interval=0))
        await source._metadata("acm_ccs", 2026, [p])
        assert p.doi == "10.1145/3830454.111"
        assert p.paper_url == "https://doi.org/10.1145/3830454.111"


def test_ieee_artifact_is_not_a_paper_award():
    results = parse_artifacts("""
    <div class="list-group-item"><b>Example</b><br>
    <a href="https://zenodo.org/records/123">Zenodo</a></div>
    """)
    assert results == {"example": ("https://zenodo.org/records/123", [])}
