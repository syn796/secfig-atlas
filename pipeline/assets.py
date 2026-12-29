"""打包、发布、拉取并检查 SecFig Atlas 的缩略图和预览图。"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import random
import re
import shutil
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from itertools import batched
from pathlib import Path, PureWindowsPath
from typing import Annotated, BinaryIO
from urllib.parse import quote

import httpx
from huggingface_hub import CommitOperationAdd, HfApi, get_token
from huggingface_hub.errors import HTTPError as HubHTTPError
from huggingface_hub.errors import LocalTokenNotFoundError
from huggingface_hub.utils import validate_repo_id
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path("data/asset_config.json")
STAGING = Path(".cache/hf_staging")
PROJECT = "https://github.com/syn796/secfig-atlas"
HF = "https://huggingface.co"
LOGIN_HINT = "请先在终端运行 `hf auth login` 登录 Hugging Face"
SHA256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Asset(BaseModel):
    """清单中的单张 WebP 图片。"""

    path: str
    size: int = Field(gt=0)
    sha256: SHA256


class Manifest(BaseModel):
    """同一次打包产生的文件清单与整包摘要。"""

    generated_at: str
    total_files: int = Field(gt=0)
    total_bytes: int = Field(gt=0)
    bundle_path: str
    bundle_size: int = Field(gt=0)
    bundle_sha256: SHA256
    files: list[Asset]


def _local_path(root: Path, name: str) -> Path:
    """仅接受规范相对路径，逐层排除符号链接和 Windows 目录联接。"""
    path = root
    for part in name.split("/"):
        if (
            not re.fullmatch(r"[\w.-]+", part)
            or part.endswith(".")
            or PureWindowsPath(part).is_reserved()
        ):
            raise ValueError(f"不安全的相对路径 {name!r}")
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"路径包含链接 {name!r}")
    return path


def _targets(names: list[str]) -> dict[str, Path]:
    """本地索引和远端清单共用相同的目录约束。"""
    if not names or len({name.casefold() for name in names}) != len(names):
        raise ValueError("资产列表为空或含重复路径")
    paths = {}
    for name in names:
        if not name.startswith("assets/thumbs/") or not name.endswith(".webp"):
            raise ValueError(f"仅允许 assets/thumbs/ 下的 WebP 文件，收到 {name!r}")
        paths[name] = _local_path(ROOT, name)
    return paths


def _references() -> dict[str, Path]:
    figures = json.loads((ROOT / "data/figures.json").read_bytes())["figures"]
    names = {row[key] for row in figures for key in ("thumb_path", "preview_path")}
    if not all(isinstance(name, str) for name in names):
        raise ValueError("索引中的 thumb_path 和 preview_path 必须是字符串")
    return _targets(sorted(names))


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _url(endpoint: str, repo_id: str, revision: str, name: str) -> str:
    return f"{endpoint.rstrip('/')}/datasets/{repo_id}/resolve/{quote(revision, safe='')}/{quote(name)}"


def _card(repo_id: str, config: dict, manifest: Manifest) -> str:
    """发布时将示例中的用户名替换为实际仓库所有者。"""
    repo_id = repo_id or "<username>/secfig-atlas-assets"
    example = _url(HF, repo_id, config["revision"], manifest.files[0].path)
    return f"""---
pretty_name: SecFig Atlas
license: other
license_name: per-figure-terms
license_link: {PROJECT}/blob/main/docs/IMAGES_POLICY.md
tags:
- academic-figures
- computer-security
- webp
---

# SecFig Atlas · 安全论文配图

[主仓库 / Project]({PROJECT}) · [配图索引 / Figure index]({PROJECT}/blob/main/data/figures.json)

这里有 {manifest.total_files:,} 个 WebP 缩略图和预览图，取自开放获取的安全研究论文。
在索引中找到 `thumb_path` 或 `preview_path`，即可按原路径读取单图。

This dataset contains {manifest.total_files:,} WebP thumbnails and previews from open-access
security papers. Use either path in the figure index to load one image.

## 单图直链 / CDN example

```text
{example}
```

## 整包下载 / Local download

在主仓库根目录运行第一条命令即可下载并校验整包。第二条命令优先使用镜像。
Run the first command from the project root. The second tries the mirror first.

```sh
uv run python -m pipeline.assets pull --repo-id {repo_id}
uv run python -m pipeline.assets pull --mirror --repo-id {repo_id}
```

`{config["manifest_path"]}` 记录了 `{manifest.bundle_path}` 和每个文件的大小与 SHA-256。
The manifest lists byte counts and SHA-256 hashes for the archive and each image.

## 版权与署名 / Rights and attribution

原图版权归各自权利人所有。复用前请核对原图许可，保留指定署名和版权声明。
可用图片路径在索引中查到论文。引用时请列出作者、题名、出版来源、年份、原图号、
页码和论文链接，有 DOI 时一并列出，并注明裁切、缩放和格式转换等改动。

The original rights holders retain copyright. Check each figure’s terms before reuse
and keep the required credits and notices. Look up the image path in the index and cite
the authors, title, venue, year, figure number, page, paper URL and DOI where available.
Describe any cropping, resizing or format changes.

[图片政策与下架申请 / Image policy and takedown requests]({PROJECT}/blob/main/docs/IMAGES_POLICY.md)
"""


def pack(staging: Path, config: dict, repo_id: str = "") -> Manifest:
    """只打包索引引用的图片，固定顺序、文件元数据和压缩头。"""
    paths = _references()
    missing = [name for name, path in paths.items() if not path.is_file() or not path.stat().st_size]
    if missing:
        raise ValueError(f"缺失或空文件共 {len(missing)} 个，首个为 {missing[0]}")
    if staging.resolve() == ROOT:
        raise ValueError("请指定独立的暂存目录，以免覆盖项目 README.md")
    bundle = _local_path(staging, config["bundle_path"])
    index = _local_path(staging, config["manifest_path"])
    card = _local_path(staging, "README.md")
    bundle.parent.mkdir(parents=True, exist_ok=True)
    index.parent.mkdir(parents=True, exist_ok=True)
    files = []
    with (
        bundle.open("wb") as output,
        gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0, compresslevel=6) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as archive,
    ):
        for name, path in paths.items():
            data = path.read_bytes()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
            files.append(Asset(path=name, size=len(data), sha256=hashlib.sha256(data).hexdigest()))
    manifest = Manifest(
        generated_at=datetime.now(timezone.utc).isoformat(),
        total_files=len(files),
        total_bytes=sum(item.size for item in files),
        bundle_path=config["bundle_path"],
        bundle_size=bundle.stat().st_size,
        bundle_sha256=_digest(bundle),
        files=files,
    )
    index.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    card.write_text(_card(repo_id or config["hf_repo_id"], config, manifest), encoding="utf-8")
    print(f"已打包 {len(files)} 个文件至 {bundle}，SHA-256 {manifest.bundle_sha256}")
    return manifest


def _username(api: HfApi) -> str:
    try:
        return api.whoami()["name"]
    except LocalTokenNotFoundError as exc:
        raise ValueError(LOGIN_HINT) from exc
    except (HubHTTPError, httpx.HTTPError, OSError) as exc:
        # 认证失败和临时网络故障应给出不同提示。
        if getattr(getattr(exc, "response", None), "status_code", None) == 401:
            raise ValueError(LOGIN_HINT) from exc
        raise RuntimeError(f"无法核实 Hugging Face 登录状态，{exc}") from exc


def _headers(endpoint: str) -> dict[str, str]:
    """仅向官方站点发送登录令牌。"""
    if endpoint.rstrip("/") == HF and (token := get_token()):
        return {"Authorization": f"Bearer {token}"}
    return {}


def _verify_upload(repo_id: str, config: dict, manifest: Manifest, private: bool) -> None:
    """公开数据集匿名抽查，以验证浏览器能直接读取图片。"""
    headers = _headers(HF) if private else {}
    with httpx.Client(follow_redirects=True, timeout=30, headers=headers) as client:
        for item in random.sample(manifest.files, min(3, manifest.total_files)):
            response = client.get(_url(HF, repo_id, config["revision"], item.path))
            if response.status_code != 200 or hashlib.sha256(response.content).hexdigest() != item.sha256:
                raise ValueError(f"单图抽查失败，HTTP {response.status_code}，{item.path}")
        response = client.get(_url(HF, repo_id, config["revision"], config["manifest_path"]))
        if response.status_code != 200 or response.json() != manifest.model_dump():
            raise ValueError(f"远程清单抽查失败，HTTP {response.status_code}")


def push(config: dict, repo_id: str | None, private: bool) -> None:
    # 明确向官方站点认证和发布，避免把登录凭据发给环境变量指定的镜像。
    api = HfApi(endpoint=HF)
    username = _username(api)
    repo_id = repo_id or "secfig-atlas-assets"
    if "/" not in repo_id:
        repo_id = f"{username}/{repo_id}"
    validate_repo_id(repo_id)
    staging = ROOT / STAGING
    manifest = pack(staging, config, repo_id)
    api.create_repo(repo_id=repo_id, repo_type="dataset", private=private, exist_ok=True)
    if private and not api.repo_info(repo_id=repo_id, repo_type="dataset").private:
        raise ValueError("目标仓库已存在且公开，已停止私有上传")

    def commit(operations: list[CommitOperationAdd], message: str) -> None:
        api.create_commit(
            repo_id=repo_id, repo_type="dataset", revision=config["revision"],
            operations=operations, commit_message=message,
        )

    # 逐批提交单图，最后在同一次提交中更新清单与整包。
    for batch in batched(manifest.files, 100):
        operations = []
        for item in batch:
            op = CommitOperationAdd(item.path, ROOT / item.path)
            if op.upload_info.sha256.hex() != item.sha256:
                raise ValueError(f"打包后文件已变化，请重新发布，{item.path}")
            operations.append(op)
        commit(operations, f"同步 {len(batch)} 个缩略图和预览图")
    names = ["README.md", config["manifest_path"], manifest.bundle_path]
    commit([CommitOperationAdd(name, staging / name) for name in names], "发布资产包和校验清单")
    _verify_upload(repo_id, config, manifest, private)

    config.update(hf_repo_id=repo_id, total_files=manifest.total_files)
    target = ROOT / CONFIG
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        updated = Path(work) / target.name
        updated.write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        updated.replace(target)
    print(f"上传和抽查通过，已将 {repo_id} 写入 {CONFIG.as_posix()}")


def _download(
    client: httpx.Client, endpoints: list[str], repo_id: str, revision: str,
    name: str, output: BinaryIO, size: int | None = None,
) -> str:
    """网络失败时从头重试，后续文件优先使用成功的站点。"""
    for attempt, endpoint in enumerate(endpoints):
        url = _url(endpoint, repo_id, revision, name)
        try:
            with client.stream("GET", url, headers=_headers(endpoint)) as response:
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError(f"下载 {name} 失败，HTTP {response.status_code}")
                digest = hashlib.sha256()
                for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                    if size is not None and output.tell() + len(chunk) > size:
                        raise ValueError("下载的归档超过清单声明的大小")
                    output.write(chunk)
                    digest.update(chunk)
                if size is not None and output.tell() != size:
                    raise ValueError("归档大小与清单不一致")
                if attempt:
                    endpoints.reverse()
                return digest.hexdigest()
        except httpx.HTTPError as exc:
            # 官方站点明确拒绝访问时，不向镜像发送私有仓库名。
            if (isinstance(exc, httpx.HTTPStatusError) and endpoint.rstrip("/") == HF
                    and exc.response.status_code in (401, 403)):
                raise ValueError(f"无权读取 {repo_id}，请检查登录状态和仓库权限") from exc
            if attempt:
                break
            output.seek(0)
            output.truncate()
            print(f"{endpoint} 请求失败，切换至 {endpoints[1]}", file=sys.stderr)
    raise RuntimeError(f"主站和镜像均无法下载 {name}")


def _complete(paths: dict[str, Path], manifest: Manifest) -> bool:
    return all(
        paths[item.path].is_file() and paths[item.path].stat().st_size == item.size
        for item in manifest.files
    )


def _install(bundle: Path, manifest: Manifest, paths: dict[str, Path]) -> None:
    """在临时目录按序号写入，全部验证成功后再替换本地文件。"""
    remaining = {item.path: item for item in manifest.files}
    verified = {}
    with tarfile.open(bundle, "r|gz") as archive:
        for number, member in enumerate(archive):
            # 清单已排除路径穿越；只接受其中的普通文件，且每个文件只能出现一次。
            item = remaining.pop(member.name, None)
            if (
                item is None
                or member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                or member.issparse()
                or member.size != item.size
            ):
                raise ValueError(f"归档条目不安全、重复或与清单不符，{member.name!r}")
            tmp = bundle.parent / str(number)
            with archive.extractfile(member) as source, tmp.open("xb") as output:
                shutil.copyfileobj(source, output)
            if _digest(tmp) != item.sha256:
                raise ValueError(f"单图 SHA-256 校验失败，{item.path}")
            verified[item.path] = tmp
    if remaining:
        raise ValueError(f"归档比清单少 {len(remaining)} 个文件")
    for name, tmp in verified.items():
        target = paths[name]
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(target)
    if not _complete(paths, manifest):
        raise ValueError("解压后文件不完整")


def pull(config: dict, repo_id: str | None, mirror: bool, force: bool) -> None:
    repo_id = repo_id or config["hf_repo_id"]
    if not repo_id:
        raise ValueError("尚未配置 hf_repo_id，请使用 --repo-id <用户名>/<数据集名>")
    validate_repo_id(repo_id)
    endpoints = [config["endpoints"][key] for key in ("hf", "mirror")]
    if mirror:
        endpoints.reverse()
    revision = config["revision"]
    with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(60, connect=10)) as client:
        buffer = io.BytesIO()
        _download(client, endpoints, repo_id, revision, config["manifest_path"], buffer)
        manifest = Manifest.model_validate_json(buffer.getvalue(), strict=True)
        if (
            manifest.bundle_path != config["bundle_path"]
            or manifest.total_files != len(manifest.files)
            or manifest.total_bytes != sum(item.size for item in manifest.files)
        ):
            raise ValueError("远程清单的归档路径、文件数或总大小不符")
        paths = _targets([item.path for item in manifest.files])
        if not force and _complete(paths, manifest):
            print(f"本地资产已是最新，共 {len(paths)} 个文件")
            return
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".secfig-") as work:
            bundle = Path(work) / "bundle.tar.gz"
            with bundle.open("wb") as output:
                digest = _download(
                    client, endpoints, repo_id, revision, manifest.bundle_path, output, manifest.bundle_size
                )
            if digest != manifest.bundle_sha256:
                raise ValueError("归档 SHA-256 校验失败，已停止解压")
            _install(bundle, manifest, paths)
    print(f"已下载并校验 {len(paths)} 个文件")


def status(config: dict) -> None:
    paths = _references()
    present = sum(path.is_file() and path.stat().st_size > 0 for path in paths.values())
    print(f"本地 assets/thumbs/ 完整度 {present}/{len(paths)}")
    print(f"{CONFIG.as_posix()}  hf_repo_id={config['hf_repo_id'] or '未配置'}  "
          f"revision={config['revision']}  default_mode={config['default_mode']}  "
          f"total_files={config['total_files']}")
    try:
        login = f"已登录，{_username(HfApi(endpoint=HF))}"
    except ValueError:
        login = f"未登录，{LOGIN_HINT}"
    except RuntimeError as exc:
        login = str(exc)
    print(f"Hugging Face  {login}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack_cmd = commands.add_parser("pack", help="生成归档、清单和数据集说明")
    pack_cmd.add_argument("--staging-dir", type=Path, default=STAGING, help="暂存目录，默认 .cache/hf_staging")
    push_cmd = commands.add_parser("push", help="打包并上传到 Hugging Face 数据集")
    push_cmd.add_argument("--repo-id", help="默认使用当前用户名/secfig-atlas-assets")
    push_cmd.add_argument("--private", action="store_true", help="创建私有数据集")
    pull_cmd = commands.add_parser("pull", help="下载、校验并安装资产包")
    pull_cmd.add_argument("--repo-id", help="覆盖配置中的 hf_repo_id")
    pull_cmd.add_argument("--mirror", action="store_true", help="优先从镜像下载")
    pull_cmd.add_argument("--force", action="store_true", help="即使本地文件大小一致也重新下载")
    commands.add_parser("status", help="查看本地完整度、资产配置和登录状态")
    args = parser.parse_args(argv)
    try:
        config = json.loads((ROOT / CONFIG).read_bytes())
        if args.command == "pack":
            pack(ROOT / args.staging_dir, config)
        elif args.command == "push":
            push(config, args.repo_id, args.private)
        elif args.command == "pull":
            pull(config, args.repo_id, args.mirror, args.force)
        else:
            status(config)
    except (
        OSError, ValueError, KeyError, TypeError, RuntimeError,
        HubHTTPError, httpx.HTTPError, tarfile.TarError, EOFError,
    ) as exc:
        print(f"资产同步失败，{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
