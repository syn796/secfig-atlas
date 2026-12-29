"""用构造的官网页面、索引响应和模拟传输验证采集、去重与续传。"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx
import pymupdf
import pytest
import pytest_asyncio
from bs4 import BeautifulSoup

# 项目只安装了 src 下的包，直接执行 pytest 时需引入仓库根目录。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import collect
from pipeline.models import VENUE_CATALOG, PaperRecord
from pipeline.sources.base import (
    BaseSource,
    RequestLimiter,
    find_artifact,
    official_url,
)
from pipeline.sources.dblp_oa import (
    DBLPOASource,
    parse_arxiv,
    parse_openalex,
    parse_semantic_scholar,
)
from pipeline.sources.iacr import IACRSource, match_open_copy, valid_pdf
from pipeline.sources.ndss import NDSSSource
from pipeline.sources.popets import PoPETsSource
from pipeline.sources.usenix import USENIXSource


@pytest_asyncio.fixture
async def offline(monkeypatch):
    """所有未声明的请求都在本地失败，禁止访问实际站点。"""
    # 分页用例不做真实等待。站点限速另用模拟时钟验证。
    monkeypatch.setattr("pipeline.sources.iacr._ARCHIVE_DELAY", 0.0)
    routes = {}
    requests = []

    def handle(request):
        requests.append(request)
        route = routes[str(request.url).split("?")[0]]
        result = route(request) if callable(route) else route
        if isinstance(result, dict):
            return httpx.Response(200, json=result)
        if isinstance(result, str):
            return httpx.Response(200, text=result)
        return httpx.Response(result)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        options = {"client": client, "limiter": RequestLimiter(interval=0), "retries": 0}
        yield options, routes, requests


@pytest.mark.asyncio
async def test_backoff_user_agent_and_non_retryable_errors(monkeypatch, caplog):
    responses = [httpx.ReadTimeout("超时"), 503, 200, 404, 200, 200]
    calls = []
    sleeps = []

    def handle(request):
        calls.append(request)
        status = responses.pop(0)
        if isinstance(status, Exception):
            raise status
        return httpx.Response(status, text="不是 JSON")

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        async with BaseSource(
            client=client,
            user_agent="AtlasTest/1.0",
            limiter=RequestLimiter(interval=0),
            retries=2,
            backoff=0.25,
        ) as source:
            url = "https://example.org/papers?api_key=secret-value"
            assert await source.get_text(url) == "不是 JSON"
            assert await source.get_text(url) is None
            assert await source.get_json(url) is None
        assert not client.is_closed
    assert sleeps == [0.25, 0.5]
    assert len(calls) == 5 and all(r.headers["user-agent"] == "AtlasTest/1.0" for r in calls)
    assert "404" in caplog.text and "secret-value" not in caplog.text


@pytest.mark.asyncio
async def test_retry_after_and_exhaustion(monkeypatch):
    clock = [10.0]
    starts = []

    def handle(request):
        starts.append(clock[0])
        return httpx.Response(429, headers={"Retry-After": "4"})

    async def sleep(seconds):
        clock[0] += seconds

    monkeypatch.setattr("pipeline.sources.base.time.monotonic", lambda: clock[0])
    monkeypatch.setattr(asyncio, "sleep", sleep)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        source = BaseSource(client=client, retries=1)
        assert await source.get_text("https://example.org/1") is None
        assert await source.get_text("https://example.org/2") is None
    assert starts == [10.0, 14.0, 18.0, 22.0]


@pytest.mark.asyncio
async def test_concurrency_and_order():
    active = peak = 0

    async def handle(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0)
        active -= 1
        return httpx.Response(200, text=request.url.path)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        source = BaseSource(client=client, limiter=RequestLimiter(concurrency=2, interval=0))
        await asyncio.gather(*(source.get_text(f"https://example.org/{i}") for i in range(5)))
        assert peak == 2

        async def detail(i):
            if i == 1:
                raise ValueError("损坏的详情页")
            return None if i == 3 else i

        assert [v async for v in source.map_details(range(6), detail)] == [0, 2, 4, 5]


@pytest.mark.parametrize(
    "href",
    [
        "https://usenix.org.example.org/paper.pdf",
        "//user@usenix.org/paper.pdf",
        "file:///tmp/paper.pdf",
        "https://[abc",
        "https://usenix.org:bad/file",
    ],
)
def test_official_domain(href):
    assert official_url(href, "https://www.usenix.org", "usenix.org") is None
    assert official_url("//files.usenix.org/a.pdf", "https://www.usenix.org", "usenix.org") == (
        "https://files.usenix.org/a.pdf"
    )


def test_artifact_links():
    html = """<a href="#jump">Code</a><a href="https://github.com/profile">Alice</a>
      <a href="https://github.com/example/dependency">Comparison</a>
      <a href="https://doi.org/10.5281/zenodo.100">Artifact</a>"""
    assert find_artifact(
        BeautifulSoup(html, "lxml"), "https://example.org/", allow_marked=True
    ) == ("https://doi.org/10.5281/zenodo.100")
    text = BeautifulSoup("<p>See (https://zenodo.org/records/42).</p>", "lxml")
    assert find_artifact(text, "https://example.org/") == "https://zenodo.org/records/42"
    title = BeautifulSoup('<a href="/paper">How Code Works</a>', "lxml")
    assert find_artifact(title, "https://example.org/paper/", allow_marked=True) is None


def usenix_list(year):
    base = f"/conference/usenixsecurity{year % 100:02d}/presentation"
    extra = " and Winner of another prize" if year == 2024 else ""
    return f"""
        <article class="node node-paper"><h2><a href="{base}/lee">Atlas &amp; Maps</a></h2>
        <div class="field-name-field-paper-people-text"><p>Ada Lee and Bob Wu, <em>Example U;</em>
        Chloe Lin, <em>Another U</em></p><p>Distinguished Paper Award Winner{extra}</p></div>
        <div class="field-name-field-paper-description-long">Short abstract.</div>
        <img src="/usenix_artifact_evaluation_available_125_update.png"></article>
        <a href="{base}/lee?repeat=1">Duplicate</a>
        <article class="node-paper"><h2><a href="{base}/liu">Another Paper</a></h2>
        <p>Distinguished Artifact Award Winner</p></article>
        <article class="node-paper"><a href="{base}/panel">Panel</a>
        <div class="field-name-field-presented-by">Speaker</div></article>
        <a href="https://example.org{base}/wrong">Wrong host</a>
        <a href="/conference/usenixsecurity19/presentation/other">Wrong year</a>"""


USENIX_DETAIL = """
<head><meta name="citation_author" content="Ada F. Lee">
<meta name="citation_author" content="Bob Wu"><meta name="citation_author" content="Chloe Lin">
<meta name="citation_pdf_url" content="/prepub-lee.pdf"></head>
<h1 id="page-title">Atlas &amp; Maps</h1><article class="node-paper">
<div class="field-name-field-paper-description"><div class="field-items">
<p>First paragraph.</p><p>Second paragraph.</p></div></div>
<a href="/slides-lee.pdf">Slides</a>
<div class="field-name-field-final-paper-pdf"><a href="//files.usenix.org/final-lee.pdf">PDF</a></div>
<img src="/usenix_artifact_evaluation_functional_125.png">
<img alt="Results Reproduced"><a href="https://github.com/example/atlas">Artifact</a>
</article>"""


@pytest.mark.asyncio
@pytest.mark.parametrize("year", [2024, 2025])
async def test_usenix_lists_details_and_fallback(offline, year):
    options, routes, requests = offline
    source = USENIXSource(**options)
    html = usenix_list(year)
    first, second = source.parse_list(html, year)
    assert first.paper_id == f"usenix_sec-{year}-lee"
    assert first.title == "Atlas & Maps"
    assert first.authors == ["Ada Lee", "Bob Wu", "Chloe Lin"]
    assert first.abstract == "Short abstract."
    assert first.awards == ["Distinguished Paper"] and first.artifact_badges == ["Available"]
    assert not second.awards and not second.artifact_badges
    routes[f"https://www.usenix.org/conference/usenixsecurity{year % 100}/technical-sessions"] = (
        html
    )
    routes[first.paper_url] = USENIX_DETAIL
    routes[second.paper_url] = 404
    paper, fallback = [p async for p in source.collect(year)]
    assert fallback == second and len(requests) == 3
    assert paper.authors[0] == "Ada F. Lee"
    assert paper.pdf_url == "https://files.usenix.org/final-lee.pdf"
    assert paper.abstract == "First paragraph. Second paragraph."
    assert paper.artifact_url == "https://github.com/example/atlas"
    assert paper.awards == first.awards
    assert paper.artifact_badges == ["Available", "Functional", "Reproduced"]
    assert paper.venue_name == VENUE_CATALOG["usenix_sec"]["name"]


NDSS_LIST = """
<div class="pt-cv-content-item"><h2 class="pt-cv-title">
<a href="/ndss-paper/atlas/">Atlas</a></h2>
<div class="pt-cv-ctf-display_authors"><p>Ada Lee (Example, Dept (CS)), Bob Wu (U)</p></div></div>
<a href="/ndss-paper/atlas/#again">Repeated</a>
<a href="/ndss-paper/else/">A second paper</a>"""

NDSS_DETAIL = """
<h1 class="entry-title">Atlas Extended</h1>
<article class="ndss-paper"><div class="entry-content">
<div class="paper-data"><p><strong><p>Ada Lee (Example, Dept), Bob Wu (U)</p></strong></p>
<p></p><p>First part.</p><p>More details.</p></div>
<div class="paper-buttons"><a class="button-slides" href="/talk-slides.pdf">Slides</a>
<a class="pdf-button" href="/wp-content/uploads/2025-133-paper.pdf">Paper</a>
<a href="https://zenodo.org/records/123">Artifacts</a></div></div></article>
<footer><a href="https://github.com/unrelated/site">Code</a></footer>"""


@pytest.mark.asyncio
async def test_ndss_paper_and_skip(offline):
    options, routes, requests = offline
    source = NDSSSource(**options)
    routes["https://www.ndss-symposium.org/ndss2025/accepted-papers/"] = NDSS_LIST
    first, second = source.parse_list(NDSS_LIST, 2025)
    assert first.authors == ["Ada Lee", "Bob Wu"]
    assert not second.authors
    routes[first.paper_url] = NDSS_DETAIL
    (paper,) = [p async for p in source.collect(2025, limit=1)]
    assert paper.paper_id == "ndss-2025-atlas"
    assert paper.title == "Atlas Extended" and paper.authors == first.authors
    assert paper.abstract == "First part. More details."
    assert paper.pdf_url == "https://www.ndss-symposium.org/wp-content/uploads/2025-133-paper.pdf"
    assert paper.artifact_url == "https://zenodo.org/records/123"
    source.skip_ids.add(first.paper_id)
    routes[second.paper_url] = '<a href="https://lab.example.org/research">Source code</a>'
    (other,) = [p async for p in source.collect(2025, limit=1)]
    assert other.artifact_url == "https://lab.example.org/research"
    assert [r.url.path for r in requests[1::2]] == ["/ndss-paper/atlas/", "/ndss-paper/else/"]


@pytest.mark.asyncio
@pytest.mark.parametrize("year", [2024, 2025])
async def test_popets_volume_and_detail(offline, year):
    options, routes, requests = offline
    source = PoPETsSource(**options)
    url = f"https://petsymposium.org/popets/{year}/"
    stem = f"popets-{year}-0002"
    routes[url] = f"""<?xml version="1.0"?><div class="content accepted-list"><ul>
    <li><a href="intro.pdf">Editors' Introduction</a></li>
    <li><b><a href="../{year}/{stem}.php">Privacy &amp; Data</a></b>
    [<a href="{stem}.pdf">PDF</a>]
    <a class="artifact-available artifact-functional artifact-reproduced"
       href="https://github.com/lab/privacy">Artifact: Available, Functional, Reproduced</a>
    <br><i>Ada (U, Dept), Bob (X)</i></li></ul></div>"""
    routes[url + stem + ".php"] = f"""
    <meta name="citation_author" content="Ada Lee"><meta name="citation_author" content="Bob Wu">
    <meta name="citation_pdf_url" content="{stem}.pdf"><div class="content">
    <p><b>DOI:</b> <a href="https://doi.org/10.56553/{stem}">Link</a></p>
    <p><b>Abstract:</b> A study of privacy.</p></div>"""
    (first,) = source.parse_list(routes[url], year)
    assert first.authors == ["Ada", "Bob"] and first.title == "Privacy & Data"
    assert first.pdf_url == url + stem + ".pdf"
    (paper,) = [p async for p in source.collect(year)]
    assert len(requests) == 2
    assert paper.paper_id == stem and paper.doi == "10.56553/" + stem
    assert paper.authors == ["Ada Lee", "Bob Wu"]
    assert paper.abstract == "A study of privacy."
    assert paper.artifact_url == "https://github.com/lab/privacy"
    assert paper.artifact_badges == ["Available", "Functional", "Reproduced"]


def eprint_row(year, number):
    return f"""<div class="d-flex mb-1"><div><a href="/{year}/{number}">{year}/{number}</a>
    <a href="/{year}/{number}.pdf">(PDF)</a></div></div><div class="ms-3 ms-md-5 mb-3">
    <div><div class="papertitle">Paper {number}</div></div>
    <div class="summaryauthors">Ada Lee, Bob Wu, and Zoe Li</div>
    <div><div class="paper-abstract" id="abstract-{year}-{number}">An abstract.</div></div></div>"""


def eprint_page(year, *numbers):
    return '<div class="paperList">' + "".join(eprint_row(year, n) for n in numbers) + "</div>"


@pytest.mark.asyncio
async def test_eprint_year_pagination_skip_and_recent(offline):
    options, routes, requests = offline
    source = IACRSource(**options, skip_ids={"iacr_eprint-2025-1"})
    next_link = """<ul class="pagination"><li>
    <a class="page-link" href="/2025/?offset=100">Next »</a></li></ul>"""
    routes["https://eprint.iacr.org/2025/"] = lambda r: (
        (eprint_page(2025, 2, 3) if "offset" in r.url.params else eprint_page(2025, 1, 2, 2))
        + next_link
    )
    papers = [p async for p in source.collect(2025)]
    assert [p.paper_id for p in papers] == ["iacr_eprint-2025-2", "iacr_eprint-2025-3"]
    assert papers[0].authors == ["Ada Lee", "Bob Wu", "Zoe Li"]
    assert papers[0].abstract == "An abstract."
    assert papers[0].paper_url == "https://eprint.iacr.org/2025/2"
    assert all(p.pdf_url is None and p.oa_source == "unknown" for p in papers)
    assert len(requests) == 2
    routes["https://eprint.iacr.org/days/7"] = eprint_page(2025, 5) + eprint_page(2024, 990)
    assert [p.year async for p in source.collect()] == [2025, 2024]
    assert len(source.parse_list(routes["https://eprint.iacr.org/days/7"], 2024)) == 1


@pytest.mark.asyncio
async def test_eprint_open_copy_identity_and_withdrawal(offline):
    options, routes, requests = offline
    html = eprint_page(2025, 1)
    (original,) = IACRSource(**options).parse_list(html)
    url = "https://arxiv.org/pdf/2501.01234"
    copy = original.model_copy(update={"title": "Paper 1.", "pdf_url": url, "year": 2026})
    source = IACRSource(**options, open_copies=[copy])
    routes[source.list_url(2025)] = html
    (paper,) = [p async for p in source.collect(2025)]
    assert paper.paper_id == original.paper_id and paper.year == 2025
    assert paper.paper_url == original.paper_url and paper.pdf_url == url
    assert paper.oa_source == "arxiv" and paper.arxiv_id == "2501.01234"
    assert match_open_copy(original, "Paper 2", paper.authors, url) is None
    assert match_open_copy(original, paper.title, ["Other Author"], url) is None
    assert match_open_copy(paper, paper.title, paper.authors, url[:-1] + "5") is None
    withdrawn = html.replace('<a href="/2025/1.pdf">(PDF)</a>', "")
    assert source.parse_list(withdrawn) == [original]
    for blocked in (paper.paper_url + ".pdf", url.replace(".org", ".org.example"), url + "?x"):
        assert match_open_copy(original, paper.title, paper.authors, blocked) is None
        assert await source.fetch_pdf(original.model_copy(update={"pdf_url": blocked})) is None
    assert len(requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,headers,body",
    [
        (403, {"Retry-After": "75"}, ""),
        (503, {"cf-mitigated": "challenge"}, ""),
        (200, {"cf-mitigated": "challenge"}, eprint_page(2025, 1)),
        (200, {}, "<title>One moment, please...</title>"),
    ],
)
async def test_eprint_stop_on_denial_or_challenge(status, headers, body):
    calls = []

    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(status, headers=headers, text=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        source = IACRSource(client=client, retries=1)
        for year in (2025, 2026):
            assert not [p async for p in source.collect(year)]
    assert calls == ["/2025/"]


@pytest.mark.asyncio
async def test_eprint_archive_cooldown_and_no_redirect(monkeypatch):
    now = [0.0]
    starts = []

    async def sleep(seconds):
        now[0] += seconds

    def handle(request):
        starts.append((request.url.path, now[0]))
        if request.url.path == "/2024/":
            return httpx.Response(302, headers={"Location": "/2024/1.pdf"})
        if len(starts) == 2:
            return httpx.Response(503, headers={"Retry-After": "7"})
        return httpx.Response(200, text=eprint_page(2025, 1))

    monkeypatch.setattr("pipeline.sources.base.time.monotonic", lambda: now[0])
    monkeypatch.setattr(asyncio, "sleep", sleep)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        source = IACRSource(client=client)
        assert not [p async for p in source.collect(2024)]
        assert [p.year async for p in source.collect(2025)] == [2025]
    assert starts == [("/2024/", 0), ("/2025/", 3), ("/2025/", 10)]


@pytest.mark.asyncio
async def test_eprint_prefetch_limit_validation_and_refusal(monkeypatch):
    now = [0.0]
    starts = []
    with pymupdf.open() as doc:
        doc.new_page()
        content = doc.tobytes()
    assert valid_pdf(content)
    assert not valid_pdf(b"%PDF-1.7\nbroken")
    assert not valid_pdf(b"<html>error</html>")

    async def sleep(seconds):
        now[0] += seconds

    def handle(request):
        starts.append((request.url.host, now[0]))
        assert request.headers["user-agent"] == "AtlasTest/1.0"
        if len(starts) == 1:
            return httpx.Response(429, headers={"Retry-After": "90"})
        if len(starts) == 2:
            return httpx.Response(302, headers={"Location": "https://eprint.iacr.org/2025/1.pdf"})
        if len(starts) == 3:
            return httpx.Response(403)
        return httpx.Response(200, content=content)

    monkeypatch.setattr("pipeline.sources.base.time.monotonic", lambda: now[0])
    monkeypatch.setattr(asyncio, "sleep", sleep)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        source = IACRSource(client=client, user_agent="AtlasTest/1.0")
        (paper,) = source.parse_list(eprint_page(2025, 1))
        arxiv = paper.model_copy(update={"pdf_url": "https://arxiv.org/pdf/2501.01234.pdf"})
        assert await asyncio.gather(*(source.fetch_pdf(arxiv) for _ in range(4))) == [None] * 4
        url = "https://petsymposium.org/popets/2025/popets-2025-0001.pdf"
        official = match_open_copy(paper, paper.title, paper.authors, url)
        assert official and official.oa_source == "official"
        assert await source.fetch_pdf(official) == content
    assert starts == [
        ("arxiv.org", 0),
        ("arxiv.org", 90),
        ("arxiv.org", 105),
        ("petsymposium.org", 105),
    ]


DOI = "10.1109/SP.123"
OPEN_PDF = "https://example.edu/preprints/123.pdf"


def dblp_info(**fields):
    return {
        "key": "conf/sp/Lee25",
        "venue": "SP",
        "year": "2025",
        "title": "A Study.",
        "authors": {"author": [{"text": "Ada Lee 0001"}, "Bob Wu"]},
        "doi": DOI,
        **fields,
    }


def dblp_page(*entries, offset=0, total=None):
    return {
        "result": {
            "hits": {
                "@first": str(offset),
                "@total": str(total or len(entries)),
                "hit": [{"info": info} for info in entries],
            }
        }
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "venue,stream,abbr",
    [
        ("ieee_sp", "conf/sp", "SP"),
        ("acm_ccs", "conf/ccs", "CCS"),
        ("ieee_tifs", "journals/tifs", "IEEE Trans. Inf. Forensics Secur."),
        ("ieee_tdsc", "journals/tdsc", "IEEE Trans. Dependable Secur. Comput."),
        ("eurosp", "conf/eurosp", "EuroS&amp;P"),
        ("acsac", "conf/acsac", "ACSAC"),
        ("raid", "conf/raid", "RAID"),
        ("asiaccs", "conf/asiaccs", "AsiaCCS"),
    ],
)
async def test_dblp_stream_and_year_filters(offline, venue, stream, abbr):
    options, _, _ = offline
    source = collect.make_source(venue, **options)
    assert isinstance(source, DBLPOASource)
    entry = dblp_info(key=f"{stream}/Lee25", venue=abbr)
    payload = dblp_page(
        entry,
        entry,
        {**entry, "year": "2024", "key": f"{stream}/WrongYear"},
        {**entry, "key": "conf/other/Lee25"},
        {**entry, "type": "Editorship"},
        {**entry, "key": f"{stream}/Workshop", "venue": abbr + " Workshops"},
        None,
    )
    (paper,) = source.parse_dblp(payload, 2025)
    assert paper.paper_id == f"{venue}-2025-Lee25" and paper.title == "A Study"
    assert paper.venue_name == VENUE_CATALOG[venue]["name"]
    assert paper.authors == ["Ada Lee", "Bob Wu"]
    assert paper.doi == DOI and paper.paper_url == f"https://doi.org/{DOI}"
    assert paper.pdf_url is None and paper.oa_source == "unknown"
    assert source.parse_dblp({"result": {"hits": None}}, 2025) == []


@pytest.fixture
def paper():
    return PaperRecord(
        paper_id="ieee_sp-2025-Lee25",
        venue="ieee_sp",
        year=2025,
        venue_name=VENUE_CATALOG["ieee_sp"]["name"],
        title="A Study",
        authors=["Ada Lee"],
        paper_url=f"https://doi.org/{DOI}",
        doi=DOI,
        oa_source="unknown",
    )


def test_openalex_semantic_scholar_merge(paper):
    work = {
        "doi": "https://doi.org/" + DOI.lower(),
        "best_oa_location": {"is_oa": True, "pdf_url": OPEN_PDF},
        "abstract_inverted_index": {"test": [1, 3], "A": [0], "and": [2]},
    }
    s2 = {
        "externalIds": {"DOI": DOI, "ArXiv": "2501.01234v2"},
        "openAccessPdf": {"url": "https://example.edu/fallback.pdf"},
        "abstract": "Other.",
    }
    alex = parse_openalex(paper, work)
    enriched = parse_semantic_scholar(alex, s2)
    assert enriched.abstract == "A test and test"
    assert enriched.pdf_url == OPEN_PDF and enriched.oa_source == "openalex"
    assert enriched.arxiv_id == "2501.01234" and paper.arxiv_id is None
    alternate = parse_semantic_scholar(paper, s2)
    assert alternate.oa_source == "semantic_scholar"
    assert alternate.pdf_url == "https://example.edu/fallback.pdf"
    preprint = parse_semantic_scholar(paper, {"externalIds": {"ArXiv": "2501.01234"}})
    assert (
        preprint.oa_source == "arxiv" and preprint.pdf_url == "https://arxiv.org/pdf/2501.01234.pdf"
    )


def test_reject_mismatched_or_closed_locations(paper):
    for fields in [
        {"doi": "10.1234/other"},
        {"open_access": {"is_oa": False}},
        {"best_oa_location": {"pdf_url": OPEN_PDF, "is_oa": False}},
        {"best_oa_location": {"pdf_url": "https://doi.org/10.1234/x"}},
        {"best_oa_location": {"pdf_url": "file:///private/paper.pdf"}},
        {"best_oa_location": {"landing_page_url": "https://example.org/article"}},
        {"best_oa_location": False},
    ]:
        assert parse_openalex(paper, {"best_oa_location": {"pdf_url": OPEN_PDF}, **fields}) == paper
    for fields in [
        {"externalIds": {"DOI": "10.1234/other", "ArXiv": "2501.01234"}},
        {"isOpenAccess": False},
        {"openAccessPdf": {"status": "CLOSED", "url": OPEN_PDF}},
        {"openAccessPdf": {"url": "https://example.org/a.html"}},
        {"data": None},
    ]:
        assert (
            parse_semantic_scholar(paper, {"openAccessPdf": {"url": OPEN_PDF}, **fields}) == paper
        )


def test_title_search_needs_author_overlap(paper):
    no_doi = paper.model_copy(update={"doi": None})
    candidate = {
        "title": "A Study.",
        "authors": [{"name": "Other Author"}],
        "openAccessPdf": {"url": OPEN_PDF},
    }
    assert parse_semantic_scholar(no_doi, {"data": [candidate]}) == no_doi
    correct = {**candidate, "authors": [{"name": "Ada Lee"}]}
    assert parse_semantic_scholar(no_doi, {"data": [candidate, correct]}).pdf_url == OPEN_PDF


ATOM = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/2501.01234v2</id><category term="cs.CR"/>
<title>A   study.</title><author><name>Ada Lee</name></author>
<summary>Open version.</summary><arxiv:doi>10.1109/SP.123</arxiv:doi></entry></feed>"""


def test_arxiv_identity_and_category(paper):
    result = parse_arxiv(paper, ATOM)
    assert result.arxiv_id == "2501.01234"
    assert result.pdf_url == "https://arxiv.org/pdf/2501.01234.pdf"
    assert result.oa_source == "arxiv" and result.abstract == "Open version."
    for xml in (
        "<feed>",
        ATOM.replace("cs.CR", "cs.CV"),
        ATOM.replace("Ada Lee", "Bob Wu"),
        ATOM.replace("study", "survey"),
        ATOM.replace(DOI, "10.1234/other"),
    ):
        assert parse_arxiv(paper, xml) == paper


@pytest.mark.asyncio
async def test_dblp_pagination_and_oa_fallback(offline):
    options, routes, requests = offline
    source = DBLPOASource("ieee_sp", skip_ids={"ieee_sp-2025-Old"}, **options)
    routes["https://api.dblp.org/v1/search/publ/api"] = lambda r: (
        dblp_page(dblp_info(key="conf/sp/Old"), dblp_info(year=2024), total=3)
        if r.url.params["f"] == "0"
        else dblp_page(dblp_info(), offset=2, total=3)
    )
    routes[f"https://api.openalex.org/works/https://doi.org/{DOI}"] = 404
    routes[f"https://api.semanticscholar.org/graph/v1/paper/DOI:{DOI}"] = {"openAccessPdf": None}
    routes["https://export.arxiv.org/api/query"] = ATOM
    (paper,) = [p async for p in source.collect(2025, limit=1)]
    assert paper.oa_source == "arxiv" and paper.arxiv_id == "2501.01234"
    assert requests[0].url.params["q"] == "streamid:conf/sp: year:2025:"
    assert requests[1].url.params["f"] == "2"
    assert "cat:cs.CR" in requests[-1].url.params["search_query"]
    assert len(requests) == 5


@pytest.mark.asyncio
async def test_keep_metadata_when_no_open_copy_matches(offline):
    options, routes, requests = offline
    source = DBLPOASource("ieee_sp", **options)
    routes["https://api.dblp.org/v1/search/publ/api"] = dblp_page(dblp_info())
    routes[f"https://api.openalex.org/works/https://doi.org/{DOI}"] = {
        "open_access": {"is_oa": False},
        "best_oa_location": None,
        "abstract_inverted_index": {"Study": [0]},
    }
    routes[f"https://api.semanticscholar.org/graph/v1/paper/DOI:{DOI}"] = {
        "isOpenAccess": False,
        "openAccessPdf": {"status": "CLOSED", "url": ""},
    }
    routes["https://export.arxiv.org/api/query"] = "<feed/>"
    (record,) = [p async for p in source.collect(2025)]
    assert record.abstract == "Study" and record.doi == DOI
    assert record.pdf_url is None and record.arxiv_id is None and record.oa_source == "unknown"
    assert len(requests) == 4


def test_merge_and_recover_last_line(tmp_path, paper):
    output = tmp_path / "papers.jsonl"
    first = paper.model_copy(update={"awards": ["A"], "artifact_badges": ["Available"]})
    second = paper.model_copy(
        update={
            "authors": ["Ada Lee", "Bob Wu"],
            "abstract": "摘要",
            "awards": ["A", "B"],
            "artifact_badges": ["Available", "Functional"],
            "pdf_url": OPEN_PDF,
            "oa_source": "openalex",
            "arxiv_id": "2501.01234",
        }
    )
    output.write_text(
        first.model_dump_json() + "\n" + second.model_dump_json() + '\n{"paper_id":',
        encoding="utf-8",
    )
    merged = collect.load_records(output)[paper.paper_id]
    assert merged == second
    assert output.read_bytes() == second.model_dump_json().encode() + b"\n"
    with pytest.raises(ValueError):
        collect.merge_records(first, second.model_copy(update={"year": 2024}))


def test_protect_corrupt_file(tmp_path, paper):
    output = tmp_path / "papers.jsonl"
    original = b'{"broken":\n' + paper.model_dump_json().encode() + b"\n"
    output.write_bytes(original)
    with pytest.raises(ValueError, match="第 1 行"):
        collect.load_records(output)
    assert output.read_bytes() == original


@pytest.mark.asyncio
async def test_venue_limit_resume_and_preserve_other_venues(offline, tmp_path, paper):
    options, routes, requests = offline
    output = tmp_path / "papers.jsonl"
    output.write_text(paper.model_dump_json(), encoding="utf-8")
    for year in (2024, 2025):
        routes[f"https://eprint.iacr.org/{year}/"] = eprint_page(year, 1, 2, 3, 4)
    args = {
        "venues": ["iacr_eprint"],
        "years": [2024, 2025],
        "output": output,
        "client": options["client"],
        "limiter": options["limiter"],
    }
    assert await collect.collect(limit_per_venue=3, **args) == 0
    original = output.read_bytes()
    rows = [PaperRecord.model_validate_json(row) for row in original.splitlines()]
    assert rows[0] == paper
    assert [p.year for p in rows[1:]] == [2024, 2024, 2025]
    assert await collect.collect(limit_per_venue=3, **args) == 0
    assert output.read_bytes() == original and len(requests) == 2
    assert await collect.collect(limit_per_venue=4, **args) == 0
    assert len(collect.load_records(output)) == 5 and len(requests) == 3
    assert requests[-1].url.path == "/2025/"


@pytest.mark.asyncio
async def test_failed_year_recovers_without_repeating_other_year(offline, tmp_path):
    options, routes, requests = offline
    output = tmp_path / "papers.jsonl"
    routes["https://eprint.iacr.org/2024/"] = 404
    routes["https://eprint.iacr.org/2025/"] = eprint_page(2025, 1, 2)
    args = {
        "venues": ["iacr_eprint"],
        "years": [2024, 2025],
        "output": output,
        "client": options["client"],
        "limiter": options["limiter"],
        "limit_per_venue": 2,
    }
    assert await collect.collect(**args) == 1
    assert list(collect.load_records(output)) == ["iacr_eprint-2025-1"]
    routes["https://eprint.iacr.org/2024/"] = eprint_page(2024, 1, 2)
    assert await collect.collect(**args) == 0
    assert set(collect.load_records(output)) == {"iacr_eprint-2024-1", "iacr_eprint-2025-1"}
    assert [r.url.path for r in requests] == ["/2024/", "/2025/", "/2024/"]


def test_cli_collect_six_venues_offline(monkeypatch, tmp_path):
    output = tmp_path / "data" / "papers.jsonl"
    calls = []

    def handle(request):
        calls.append(request)
        host, path = request.url.host, request.url.path
        if host == "www.usenix.org":
            html = usenix_list(2025) if path.endswith("technical-sessions") else USENIX_DETAIL
        elif host == "www.ndss-symposium.org":
            html = NDSS_LIST if path.endswith("accepted-papers/") else NDSS_DETAIL
        elif host == "petsymposium.org":
            html = (
                '<li><a href="popets-2025-0001.php">Privacy</a>'
                '<a href="popets-2025-0001.pdf">PDF</a></li>'
            )
        elif host == "eprint.iacr.org":
            html = eprint_page(2025, 12, 23)
        elif host == "api.dblp.org":
            info = dblp_info()
            if "conf/ccs" in request.url.params["q"]:
                info = dblp_info(key="conf/ccs/Other25", venue="CCS", doi="10.1145/1000")
            return httpx.Response(200, json=dblp_page(info))
        elif host == "api.openalex.org":
            return httpx.Response(200, json={"best_oa_location": {"pdf_url": OPEN_PDF}})
        elif host == "api.semanticscholar.org":
            return httpx.Response(200, json={"externalIds": {"ArXiv": "2501.01234"}})
        else:
            pytest.fail(f"意外请求 {request.url}")
        return httpx.Response(200, text=html)

    factory = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: factory(transport=httpx.MockTransport(handle))
    )
    monkeypatch.setattr(collect, "RequestLimiter", lambda: RequestLimiter(interval=0))
    venues = "usenix_sec,ndss,ieee_sp,acm_ccs,popets,iacr_eprint"
    args = [
        "--venues",
        venues,
        "--years",
        "2025",
        "--limit-per-venue",
        "1",
        "--output",
        str(output),
    ]
    assert collect.main(args) == 0
    rows = [PaperRecord.model_validate_json(row) for row in output.read_bytes().splitlines()]
    assert [p.venue for p in rows] == venues.split(",")
    assert all(p.venue_name == VENUE_CATALOG[p.venue]["name"] for p in rows)
    assert all(p.pdf_url for p in rows if p.venue != "iacr_eprint")
    assert rows[-1].pdf_url is None and rows[-1].oa_source == "unknown"
    calls.clear()
    assert collect.main(args) == 0 and not calls


@pytest.mark.parametrize(
    "args",
    [
        ["--venues", "unknown"],
        ["--years", "2014"],
        ["--years", "2031"],
        ["--limit-per-venue", "0"],
        ["--years", "2024,,2025"],
    ],
)
def test_cli_invalid_inputs(args):
    with pytest.raises(SystemExit) as exc:
        collect.main(args)
    assert exc.value.code == 2
