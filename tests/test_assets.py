"""用临时画廊、模拟数据集和离线 HTTP 请求验证资产同步。"""

import hashlib
import io
import json
import os
import sys
import tarfile
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from huggingface_hub.errors import LocalTokenNotFoundError

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from pipeline import assets

CONFIG = "data/asset_config.json"
STAGING = ".cache/hf_staging"
BUNDLE = "bundles/secfig-atlas-thumbs.tar.gz"
HF = "huggingface.co"
MIRROR = "hf-mirror.com"
REPO = "team/atlas"
FILES = {
    "assets/thumbs/ndss/a.webp": b"thumb-a",
    "assets/thumbs/previews/ndss/a.webp": b"preview-a",
    "assets/thumbs/usenix/bäumer.webp": b"thumb-b",
    "assets/thumbs/previews/usenix/bäumer.webp": b"preview-b",
}
FIRST = min(FILES)


class Hub:
    """只让模拟远端返回已上传的字节，可按主机和路径模拟断线。"""

    def __init__(self):
        self.api = Mock()
        self.api.whoami.return_value = {"name": "alice"}
        self.api.repo_info.return_value.private = False
        self.api.create_commit.side_effect = self.commit
        self.repo_id = REPO
        self.files = {}
        self.requests = []
        self.offline = set()

    def commit(self, repo_id, operations, *, repo_type, **kwargs):
        assert repo_type == "dataset"
        self.repo_id = repo_id
        for op in operations:
            with op.as_file() as source:
                self.files[op.path_in_repo] = source.read()

    def resolve(self, request):
        prefix = f"/datasets/{self.repo_id}/resolve/main/"
        assert request.url.path.startswith(prefix)
        path = request.url.path.removeprefix(prefix)
        self.requests.append((request.url.host, path))
        if request.url.host == MIRROR:
            assert "Authorization" not in request.headers
        elif self.api.repo_info.return_value.private:
            assert request.headers.get("Authorization") == "Bearer test-token"
        if (request.url.host, path) in self.offline:
            raise httpx.ConnectError("模拟连接失败", request=request)
        if path not in self.files:
            return httpx.Response(404)
        return httpx.Response(200, content=self.files[path])


@pytest.fixture(autouse=True)
def hub(tmp_path, monkeypatch):
    remote = Hub()
    client = httpx.Client

    def offline_client(**kwargs):
        return client(transport=httpx.MockTransport(remote.resolve), **kwargs)

    monkeypatch.setattr(assets, "ROOT", tmp_path)
    monkeypatch.setattr(assets, "HfApi", Mock(return_value=remote.api))
    monkeypatch.setattr(assets, "get_token", lambda: "test-token")
    monkeypatch.setattr(assets.httpx, "Client", offline_client)

    (tmp_path / "data").mkdir()
    config = json.loads((PROJECT / CONFIG).read_bytes())
    config.update(hf_repo_id=REPO, total_files=0)
    (tmp_path / CONFIG).write_text(json.dumps(config), encoding="utf-8")
    for path, content in FILES.items():
        local = tmp_path / path
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(content)
    (tmp_path / "assets/thumbs/unused.webp").write_bytes(b"unused")
    a, b, c, d = FILES
    figures = [{"thumb_path": t, "preview_path": p} for t, p in [(c, d), (a, b), (a, b)]]
    (tmp_path / "data/figures.json").write_text(json.dumps({"figures": figures}), encoding="utf-8")
    return remote


@pytest.fixture
def packed(tmp_path, hub):
    assert assets.main(["pack"]) == 0
    for path in ("manifest.json", BUNDLE):
        hub.files[path] = (tmp_path / STAGING / path).read_bytes()
    return json.loads(hub.files["manifest.json"])


def test_pack_deterministic_and_complete(tmp_path, packed, hub):
    bundle = hub.files[BUNDLE]
    assert packed["generated_at"]
    assert packed["total_files"] == len(FILES)
    assert packed["total_bytes"] == sum(map(len, FILES.values()))
    assert packed["bundle_path"] == BUNDLE
    assert packed["bundle_size"] == len(bundle)
    assert packed["bundle_sha256"] == hashlib.sha256(bundle).hexdigest()
    assert packed["files"] == [
        {"path": p, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        for p, data in sorted(FILES.items())
    ]
    with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
        assert archive.getnames() == sorted(FILES)
        for entry in archive:
            assert archive.extractfile(entry).read() == FILES[entry.name]
    card = (tmp_path / STAGING / "README.md").read_text(encoding="utf-8")
    assert card.startswith("---\n") and "pull --mirror" in card and "/resolve/main/" in card
    assert "github.com/syn796/secfig-atlas" in card and "署名" in card
    os.utime(tmp_path / FIRST, (1_600_000_000, 1_600_000_000))
    other = tmp_path / "other"
    assert assets.main(["pack", "--staging-dir", str(other)]) == 0
    assert (other / BUNDLE).read_bytes() == bundle


def test_pack_missing_file(tmp_path):
    (tmp_path / FIRST).unlink()
    assert assets.main(["pack"]) != 0
    assert not (tmp_path / STAGING / "manifest.json").exists()


def test_status_uses_references_and_reports_login(tmp_path, capsys):
    (tmp_path / FIRST).unlink()
    assert assets.main(["status"]) == 0
    output = capsys.readouterr().out
    assert "3/4" in output and "alice" in output and REPO in output


def test_pull_without_repo_id_is_offline(tmp_path, hub):
    config = json.loads((tmp_path / CONFIG).read_bytes())
    config["hf_repo_id"] = ""
    (tmp_path / CONFIG).write_text(json.dumps(config), encoding="utf-8")
    assert assets.main(["pull"]) != 0
    assert not hub.requests


def test_pull_skips_matching_sizes_unless_forced(tmp_path, packed, hub, capsys):
    target = tmp_path / FIRST
    target.write_bytes(b"x" * len(FILES[FIRST]))
    assert assets.main(["pull"]) == 0
    assert "已是最新" in capsys.readouterr().out
    assert hub.requests == [(HF, "manifest.json")]
    assert assets.main(["pull", "--force"]) == 0
    assert target.read_bytes() == FILES[FIRST]


@pytest.mark.parametrize("failure", ["manifest.json", BUNDLE, None])
def test_pull_mirror_and_fallback(tmp_path, packed, hub, failure):
    for path in FILES:
        (tmp_path / path).unlink()
    args = ["pull"]
    if failure:
        hub.offline.add((HF, failure))
    else:
        hub.repo_id = "org/alternative"
        args.extend(["--mirror", "--repo-id", hub.repo_id])
    assert assets.main(args) == 0
    assert hub.requests[0] == (HF if failure else MIRROR, "manifest.json")
    assert (MIRROR, failure or BUNDLE) in hub.requests
    assert all((tmp_path / p).read_bytes() == data for p, data in FILES.items())


def test_pull_both_endpoints_offline(tmp_path, packed, hub):
    hub.offline.update({(HF, BUNDLE), (MIRROR, BUNDLE)})
    assert assets.main(["pull", "--force"]) != 0
    assert hub.requests == [(HF, "manifest.json"), (HF, BUNDLE), (MIRROR, BUNDLE)]
    assert not list(tmp_path.glob(".secfig-*"))


@pytest.mark.parametrize("name", [
    "assets/thumbs/../../escape.webp",
    "assets/thumbs/C:/escape.webp",
    "assets/thumbs/preview/../a.webp",
    "assets/thumbs/ndss/A.webp",
])
def test_pull_rejects_unsafe_or_duplicate_manifest_before_bundle(packed, hub, name):
    packed["files"][-1]["path"] = name
    hub.files["manifest.json"] = json.dumps(packed).encode()
    assert assets.main(["pull", "--force"]) != 0
    assert hub.requests == [(HF, "manifest.json")]


@pytest.mark.parametrize("scope", ["bundle", "file"])
def test_pull_refuses_bad_sha256(tmp_path, packed, hub, scope):
    if scope == "bundle":
        packed["bundle_sha256"] = "0" * 64
    else:
        packed["files"][-1]["sha256"] = "0" * 64
    hub.files["manifest.json"] = json.dumps(packed).encode()
    (tmp_path / FIRST).write_bytes(b"old")
    assert assets.main(["pull", "--force"]) != 0
    assert (tmp_path / FIRST).read_bytes() == b"old"


@pytest.mark.parametrize(("name", "kind"), [
    ("assets/thumbs/../../escape.webp", tarfile.REGTYPE),
    (None, tarfile.REGTYPE),
    (r"assets/thumbs/..\..\escape.webp", tarfile.REGTYPE),
    ("data/escape.webp", tarfile.REGTYPE),
    (max(FILES), tarfile.SYMTYPE),
    (max(FILES), tarfile.LNKTYPE),
])
def test_pull_rejects_unsafe_tar_before_install(tmp_path, packed, hub, name, kind):
    # 在前三个合法文件后插入危险条目，更新整包摘要以确保进入解压阶段。
    if name is None:
        name = (tmp_path / "escape.webp").as_posix()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for path, data in sorted(FILES.items()):
            item = tarfile.TarInfo(path)
            if path == max(FILES):
                item.name, item.type = name, kind
            if item.isreg():
                item.size = len(data)
            else:
                item.linkname = FIRST
            archive.addfile(item, io.BytesIO(data))
    bundle = buf.getvalue()
    packed.update(bundle_size=len(bundle), bundle_sha256=hashlib.sha256(bundle).hexdigest())
    hub.files.update({BUNDLE: bundle, "manifest.json": json.dumps(packed).encode()})
    (tmp_path / FIRST).write_bytes(b"old")
    assert assets.main(["pull", "--force"]) != 0
    assert (tmp_path / FIRST).read_bytes() == b"old"
    assert not list(tmp_path.rglob("escape.webp"))


def test_push_requires_login(hub, monkeypatch, capsys):
    monkeypatch.setattr(assets, "get_token", lambda: None)
    hub.api.whoami.side_effect = LocalTokenNotFoundError("缺少令牌")
    assert assets.main(["push"]) != 0
    assert "请先在终端运行 `hf auth login` 登录 Hugging Face" in capsys.readouterr().err
    hub.api.create_repo.assert_not_called()


def test_push_invalid_login(hub, capsys):
    request = httpx.Request("GET", "https://huggingface.co/api/whoami-v2")
    hub.api.whoami.side_effect = httpx.HTTPStatusError(
        "登录失效", request=request, response=httpx.Response(401, request=request)
    )
    assert assets.main(["push"]) != 0
    assert "hf auth login" in capsys.readouterr().err
    hub.api.create_repo.assert_not_called()


def test_private_push_refuses_existing_public_repo(hub):
    assert assets.main(["push", "--private"]) != 0
    hub.api.create_commit.assert_not_called()


@pytest.mark.parametrize(("args", "repo_id"), [
    ([], "alice/secfig-atlas-assets"),
    (["--repo-id", "custom"], "alice/custom"),
    (["--private", "--repo-id", "org/private"], "org/private"),
])
def test_push_uploads_and_verifies_before_config_write(tmp_path, hub, args, repo_id):
    private = "--private" in args
    hub.api.repo_info.return_value.private = private
    assert assets.main(["push", *args]) == 0
    hub.api.create_repo.assert_called_once_with(
        repo_id=repo_id, repo_type="dataset", private=private, exist_ok=True
    )
    assert hub.repo_id == repo_id
    assert hub.api.create_commit.call_count < len(FILES)
    assert set(hub.files) == set(FILES) | {"README.md", "manifest.json", BUNDLE}
    assert all(hub.files[p] == data for p, data in FILES.items())
    assert len(hub.requests) == 4 and (HF, "manifest.json") in hub.requests
    assert len({p for host, p in hub.requests if host == HF and p in FILES}) == 3
    config = json.loads((tmp_path / CONFIG).read_bytes())
    assert config["hf_repo_id"] == repo_id and config["total_files"] == len(FILES)


def test_push_failed_verification_preserves_config(tmp_path, hub):
    original = (tmp_path / CONFIG).read_bytes()
    hub.offline.add((HF, "manifest.json"))
    assert assets.main(["push"]) != 0
    assert (HF, "manifest.json") in hub.requests
    assert (tmp_path / CONFIG).read_bytes() == original
