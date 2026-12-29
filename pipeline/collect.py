"""统一采集论文并按 paper_id 续写 JSONL。

示例命令为 uv run python -m pipeline.collect --venues usenix_sec,ndss,ieee_sp,acm_ccs,popets,iacr_eprint --years 2024,2025 --limit-per-venue 20 --output data/papers.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from pydantic import ValidationError

if __package__ in (None, ""):
    # 同时支持直接运行脚本和使用模块入口。
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline.models import VENUE_CATALOG, PaperRecord
from pipeline.sources.base import USER_AGENT, BaseSource, RequestLimiter
from pipeline.sources.dblp_oa import DBLPOASource
from pipeline.sources.iacr import IACRSource
from pipeline.sources.ndss import NDSSSource
from pipeline.sources.popets import PoPETsSource
from pipeline.sources.usenix import USENIXSource

logger = logging.getLogger(__name__)
NATIVE_SOURCES = {
    source.venue: source for source in (USENIXSource, NDSSSource, PoPETsSource, IACRSource)
}


def make_source(venue: str, **kwargs) -> BaseSource:
    if VENUE_CATALOG[venue]["oa"] == "green_oa":
        return DBLPOASource(venue, **kwargs)
    return NATIVE_SOURCES[venue](**kwargs)


def merge_records(old: PaperRecord, new: PaperRecord) -> PaperRecord:
    """合并重复行，保留作者顺序、奖项和徽章，PDF 与来源成对更新。"""
    if (old.paper_id, old.venue, old.year) != (new.paper_id, new.venue, new.year):
        raise ValueError(f"论文标识或会场年份冲突，无法合并 {old.paper_id} 和 {new.paper_id}")
    fields = old.model_dump()
    for key in ("title", "paper_url", "artifact_url", "doi", "arxiv_id"):
        fields[key] = fields[key] or getattr(new, key)
    for key in ("awards", "artifact_badges"):
        fields[key] = list(dict.fromkeys(fields[key] + getattr(new, key)))
    fields["authors"] = max(old.authors, new.authors, key=len)
    fields["abstract"] = max(old.abstract, new.abstract, key=len)
    if new.pdf_url and (not old.pdf_url or old.oa_source == "unknown"):
        fields.update(pdf_url=new.pdf_url, oa_source=new.oa_source)
    return PaperRecord.model_validate(fields)


def _replace_jsonl(output: Path, records: dict[str, PaperRecord]) -> None:
    """只有在原文件需要去重或修复时才整体重写，并在同一目录原子替换。"""
    temp = None
    try:
        with NamedTemporaryFile(dir=output.parent, delete=False) as stream:
            temp = Path(stream.name)
            for paper in records.values():
                stream.write(paper.model_dump_json().encode() + b"\n")
        temp.replace(output)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def load_records(output: Path) -> dict[str, PaperRecord]:
    """校验已有记录。仅修复未写完的末行，遇到其他坏行则保护原文件并报错。"""
    records = {}
    if not output.exists():
        return records
    repair = False
    with output.open("rb") as stream:
        for number, line in enumerate(stream, start=1):
            if number == 1 and line.startswith(b"\xef\xbb\xbf"):
                line = line[3:]
                repair = True
            if not line.strip():
                repair = True
                continue
            try:
                paper = PaperRecord.model_validate_json(line)
            except ValidationError as exc:
                error = exc.errors()[0]
                if (
                    not line.endswith(b"\n")
                    and error["type"] == "json_invalid"
                    and "EOF" in error["msg"]
                ):
                    logger.warning("忽略上次中断留下的不完整末行 %s 第 %d 行", output, number)
                    repair = True
                    break
                raise ValueError(f"{output} 第 {number} 行无效，保留原文件") from exc
            if paper.paper_id in records:
                paper = merge_records(records[paper.paper_id], paper)
                repair = True
            records[paper.paper_id] = paper
            if not line.endswith(b"\n"):
                repair = True
    if repair:
        _replace_jsonl(output, records)
    return records


async def collect(
    venues: list[str],
    years: list[int] | None,
    limit_per_venue: int | None,
    output: Path,
    *,
    client: httpx.AsyncClient,
    user_agent: str = USER_AGENT,
    limiter: RequestLimiter | None = None,
) -> int:
    """分年分配每个来源的总名额。已落盘的指定年份记录计入上限。"""
    output.parent.mkdir(parents=True, exist_ok=True)
    records = load_records(output)
    counts = Counter((p.venue, p.year) for p in records.values())
    seen = set(records)
    limiter = limiter or RequestLimiter()
    failures = 0
    with output.open("ab") as stream:
        for venue in venues:
            source = make_source(
                venue, client=client, limiter=limiter, skip_ids=seen, user_agent=user_agent
            )
            selected = years or ([None] if venue == "iacr_eprint" else [date.today().year])
            remaining = limit_per_venue
            if remaining is not None:
                remaining -= sum(counts[venue, year] for year in selected)
            for index, year in enumerate(selected):
                if remaining is not None and remaining <= 0:
                    break
                quota = remaining
                if remaining is not None:
                    # 某一年的列表请求失败时保留该年的名额，便于下次续采。
                    share, extra = divmod(limit_per_venue, len(selected))
                    quota = min(remaining, share + (index < extra) - counts[venue, year])
                    if quota <= 0:
                        continue
                added = 0
                try:
                    async for paper in source.collect(year, limit=quota):
                        if paper.paper_id in seen:
                            continue
                        stream.write(paper.model_dump_json().encode() + b"\n")
                        stream.flush()
                        seen.add(paper.paper_id)
                        added += 1
                        if remaining is not None:
                            remaining -= 1
                        if added == quota:
                            break
                except OSError:
                    raise
                except Exception:
                    logger.exception("%s %s 采集失败，继续其他来源", venue, year or "近期")
                    failures += 1
                    continue
                previous = counts[venue, year] if year else any(v == venue for v, _ in counts)
                if not added and not previous:
                    logger.warning("%s %s 没有采集到任何论文", venue, year or "近期")
                    failures += 1
                logger.info("%s %s 新增 %d 篇", venue, year or "近期", added)
    logger.info("共写入 %d 篇，文件为 %s", len(seen), output)
    return int(failures > 0)


def _csv(value: str) -> list[str]:
    values = list(dict.fromkeys(item.strip() for item in value.split(",")))
    if "" in values:
        raise argparse.ArgumentTypeError("逗号分隔的选项不能为空")
    return values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="采集论文元数据，按论文标识续传去重")
    parser.add_argument(
        "--venues",
        type=_csv,
        default="usenix_sec,ndss,ieee_sp,acm_ccs,popets,iacr_eprint",
        help="逗号分隔的来源，可选 " + ", ".join(VENUE_CATALOG),
    )
    parser.add_argument(
        "--years", type=_csv, help="逗号分隔的年份，省略时采集当年，ePrint 采集近期"
    )
    parser.add_argument("--limit-per-venue", type=int, help="单个来源跨年份的总篇数上限，默认不限")
    parser.add_argument("--output", type=Path, default=Path("data/papers.jsonl"), help="输出文件")
    parser.add_argument("--user-agent", default=USER_AGENT, help="采集器标识，可附联系方式")
    args = parser.parse_args(argv)
    unknown = set(args.venues) - VENUE_CATALOG.keys()
    if unknown:
        parser.error("未知来源 " + ", ".join(sorted(unknown)))
    if args.limit_per_venue is not None and args.limit_per_venue < 1:
        parser.error("--limit-per-venue 必须大于零")
    years = None
    if args.years:
        bounds = PaperRecord.model_json_schema()["properties"]["year"]
        if not all(
            y.isdecimal() and len(y) == 4 and bounds["minimum"] <= int(y) <= bounds["maximum"]
            for y in args.years
        ):
            parser.error(f"年份范围为 {bounds['minimum']} 至 {bounds['maximum']}")
        years = [int(y) for y in args.years]
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async def run() -> int:
        async with httpx.AsyncClient(timeout=30.0) as client:
            return await collect(
                args.venues,
                years,
                args.limit_per_venue,
                args.output,
                client=client,
                user_agent=args.user_agent,
            )

    try:
        return asyncio.run(run())
    except (OSError, ValueError) as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
