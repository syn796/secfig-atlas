"""在临时站点上检查本地预览的公开路径、文件内容和响应类型。"""

import sys
from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest

from pipeline.serve import PreviewHandler


@pytest.fixture(scope="module")
def preview(tmp_path_factory):
    root = tmp_path_factory.mktemp("preview").resolve()
    for name in (
        "web/index.html", "web/venues.html", "web/charts.html",
        "web/js/app.js", "web/styles/main.css", "web/templates/blueprints.json",
        "data/stats.json", "assets/thumbs/demo.webp", "docs/示例.svg",
        "data/papers.jsonl", "docs/paper.pdf", "docs/.cache/info", "private.txt",
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())

    handler = partial(PreviewHandler, directory=root)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield root, server.server_port
        finally:
            server.shutdown()
            thread.join()


def _get(preview, path):
    _, port = preview
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        return response.status, response.headers.get_content_type(), response.read()
    finally:
        conn.close()


@pytest.mark.parametrize(("url", "file", "mime"), [
    ("/", "web/index.html", "text/html"),
    ("/index.html?saved=1", "web/index.html", "text/html"),
    ("/venues.html", "web/venues.html", "text/html"),
    ("/charts.html?ref=demo", "web/charts.html", "text/html"),
    ("/web/js/app.js?v=1", "web/js/app.js", "text/javascript"),
    ("/web/styles/main.css", "web/styles/main.css", "text/css"),
    ("/web/templates/blueprints.json", "web/templates/blueprints.json", "application/json"),
    ("/data/stats.json", "data/stats.json", "application/json"),
    ("/assets/thumbs/demo.webp", "assets/thumbs/demo.webp", "image/webp"),
    ("/docs/%E7%A4%BA%E4%BE%8B.svg", "docs/示例.svg", "image/svg+xml"),
])
def test_public_files(preview, url, file, mime):
    assert _get(preview, url) == (200, mime, file.encode())


@pytest.mark.parametrize("url", [
    "/web/", "/web/index.html", "/web/venues.html", "/web/charts.html",
    "/data/", "/data/papers.jsonl", "/docs/paper.pdf", "/docs/.cache/info",
    "/private.txt", "/data/../private.txt", "/data/%2e%2e%2fprivate.txt",
    "/data/..%5cprivate.txt", "/data/stats.json%00", "/data/stats.json%3Astream",
])
def test_non_public_paths(preview, url):
    assert _get(preview, url)[0] == 404


def test_link_to_external_directory_is_not_served(preview, tmp_path):
    root, _ = preview
    (tmp_path / "outside.txt").write_bytes(b"outside")
    link = root / "docs/link"
    if sys.platform == "win32":
        # Windows 上的目录联接不需要创建符号链接的特权。
        import _winapi

        _winapi.CreateJunction(str(tmp_path), str(link))
    else:
        link.symlink_to(tmp_path, target_is_directory=True)
    try:
        assert _get(preview, "/docs/link/outside.txt")[0] == 404
    finally:
        if link.is_junction():
            link.rmdir()
        else:
            link.unlink()
