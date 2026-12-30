"""按 GitHub Pages 的站点路径预览本地画廊。"""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGE_NAMES = ("index.html", "venues.html", "charts.html")
STATIC_PREFIXES = ("web/js/", "web/styles/", "web/templates/", "data/", "assets/", "docs/")


class PreviewHandler(SimpleHTTPRequestHandler):
    """仅提供页面入口和公开资源，沿用标准库的文件传输和缓存处理。"""

    # 显式指定常用类型，避免系统注册表把模块脚本当成纯文本。
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".html": "text/html; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".webp": "image/webp",
        ".json": "application/json",
        ".svg": "image/svg+xml",
    }

    def translate_path(self, path: str) -> str:
        """将请求映射到普通文件。空路径会让标准库返回 404，避免列出目录。"""
        try:
            url = urlsplit(path)
            if url.scheme or url.netloc or not url.path.startswith("/"):
                return ""
            relative = unquote(url.path[1:], errors="strict") or "index.html"
            if relative in PAGE_NAMES:
                relative = "web/" + relative
            elif not relative.startswith(STATIC_PREFIXES):
                return ""

            # 先解码再分段检查，同时拒绝 Windows 盘符、反斜杠和备用数据流。
            if any(char in relative for char in ("\\", ":", "\0")):
                return ""
            parts = relative.split("/")
            if any(part in {"", ".", "..", ".cache"} or part.endswith((" ", ".")) for part in parts):
                return ""

            file = Path(self.directory).joinpath(*parts)
            if file.suffix.lower() in {".jsonl", ".pdf"}:
                return ""
            # 根目录已规范化，解析后路径发生变化说明经过了符号链接或目录联接。
            if file.resolve(strict=True) != file or not file.is_file():
                return ""
            return str(file)
        except (OSError, RuntimeError, ValueError):
            return ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000, help="监听端口，默认 8000")
    parser.add_argument("--bind", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    args = parser.parse_args()

    handler = partial(PreviewHandler, directory=ROOT)
    with ThreadingHTTPServer((args.bind, args.port), handler) as server:
        print(f"请访问 http://{args.bind}:{server.server_port}/ 预览站点，按 Ctrl+C 停止服务。", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
