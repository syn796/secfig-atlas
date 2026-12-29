# SecFig Atlas 获奖论文合并与提图核验

本记录保留 2026-12-29 合并获奖论文时的统计和文件校验值。此后图库已扩充，最新规模见[图库统计](../../data/stats.json)。

旧库 378 篇与获奖清单 247 篇重合 11 篇，合并后 614 篇。图库收录 521 篇，共 1,445 张图，其中实验数据图 631 张。

获奖论文有 237 篇取得全文，208 篇至少入库 1 张图，覆盖率 **84.21%**。共收录 552 张获奖论文配图，其中实验数据图 227 张。

[获奖论文清单](../../data/awards_manifest.jsonl) · [当前论文清单](../../data/papers.jsonl) · [未入库原因](#未入库论文)

## 四大会议 2024–2026 年获奖论文

分母取自获奖存档。每篇论文在对应会议和年份计一次，多奖不重复计数。覆盖率按至少有一张入库配图的论文数除以清单篇数计算。数据图取自 visual_pattern 为 data_chart 的记录。

| 会议与年份 | 清单篇数 | 有全文 | 入库篇数 | 覆盖率 | 配图 | 其中数据图 | 其他图 |
|---|---:|---:|---:|---:|---:|---:|---:|
| USENIX Security 2024 | 22 | 22 | 22 | 100.00% | 64 | 26 | 38 |
| USENIX Security 2025 | 39 | 39 | 33 | 84.62% | 90 | 45 | 45 |
| USENIX Security 2026 | 14 | 14 | 12 | 85.71% | 28 | 8 | 20 |
| NDSS 2024 | 6 | 6 | 6 | 100.00% | 19 | 6 | 13 |
| NDSS 2025 | 15 | 15 | 14 | 93.33% | 37 | 13 | 24 |
| NDSS 2026 | 13 | 13 | 12 | 92.31% | 32 | 16 | 16 |
| IEEE S&P 2024 | 9 | 9 | 8 | 88.89% | 16 | 6 | 10 |
| IEEE S&P 2025 | 13 | 13 | 13 | 100.00% | 38 | 14 | 24 |
| IEEE S&P 2026 | 17 | 17 | 13 | 76.47% | 39 | 15 | 24 |
| ACM CCS 2024 | 36 | 32 | 26 | 72.22% | 66 | 32 | 34 |
| ACM CCS 2025 | 34 | 32 | 28 | 82.35% | 76 | 30 | 46 |
| ACM CCS 2026 | 29 | 25 | 21 | 72.41% | 47 | 16 | 31 |
| 合计 | 247 | 237 | 208 | 84.21% | 552 | 227 | 325 |

| 年份 | 清单篇数 | 有全文 | 入库篇数 | 覆盖率 | 配图 | 其中数据图 | 其他图 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2024 | 73 | 69 | 62 | 84.93% | 165 | 70 | 95 |
| 2025 | 101 | 99 | 88 | 87.13% | 241 | 102 | 139 |
| 2026 | 73 | 69 | 58 | 79.45% | 146 | 55 | 91 |

## 全库分级

统计文件中的 by_paper_tier 和 by_venue_tier 按图计数。两张表分别统计同一批论文和配图。

| by_paper_tier | 清单篇数 | 有全文 | 入库篇数 | 覆盖率 | 配图 | 其中数据图 | 其他图 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 金标 `best_paper` | 177 | 169 | 150 | 84.75% | 398 | 162 | 236 |
| 银标 `honorable_mention` | 70 | 68 | 58 | 82.86% | 154 | 65 | 89 |
| 青标 `artifact_certified` | 55 | 55 | 53 | 96.36% | 144 | 68 | 76 |
| 常规 `main_track` | 312 | 296 | 260 | 83.33% | 749 | 336 | 413 |
| 合计 | 614 | 588 | 521 | 84.85% | 1445 | 631 | 814 |

| by_venue_tier | 清单篇数 | 有全文 | 入库篇数 | 覆盖率 | 配图 | 其中数据图 | 其他图 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 安全四大 `big4` | 418 | 408 | 364 | 87.08% | 1003 | 429 | 574 |
| 安全顶刊 `top_journal` | 50 | 50 | 47 | 94.00% | 143 | 65 | 78 |
| 领域会议 `top_specialized` | 98 | 98 | 87 | 88.78% | 253 | 111 | 142 |
| 预印本 `preprint` | 48 | 32 | 23 | 47.92% | 46 | 26 | 20 |
| 合计 | 614 | 588 | 521 | 84.85% | 1445 | 631 | 814 |

## 未入库论文

| 原因 | 获奖论文 | 其余论文 | 合计 |
|---|---:|---:|---:|
| 未取得全文 | 10 | 16 | 26 |
| 未选出候选图 | 25 | 35 | 60 |
| 未通过质量筛选 | 4 | 3 | 7 |

10 篇获奖论文的 ACM 全文链接和 16 篇旧库 IACR 预印本的全文链接返回 HTTP 403，本轮未取得可核验的替代版本。下表列出缺少全文的获奖论文。

| 年份 | 论文 | DOI |
|---|---|---|
| 2024 | Rules Refine the Riddle: Global Explanation for Deep Learning-Based Anomaly Detection in Security Applications | [10.1145/3658644.3670375](https://doi.org/10.1145/3658644.3670375) |
| 2024 | Isolate and Detect the Untrusted Driver with a Virtual Box | [10.1145/3658644.3670269](https://doi.org/10.1145/3658644.3670269) |
| 2024 | uMMU: Securing Data Confidentiality with Unobservable Memory Subsystem | [10.1145/3658644.3690340](https://doi.org/10.1145/3658644.3690340) |
| 2024 | RefleXnoop: Passwords Snooping on NLoS Laptops Leveraging Screen-Induced Sound Reflection | [10.1145/3658644.3670341](https://doi.org/10.1145/3658644.3670341) |
| 2025 | BadAML: Exploiting Legacy Firmware Interfaces to Compromise Confidential Virtual Machines | [10.1145/3719027.3765123](https://doi.org/10.1145/3719027.3765123) |
| 2025 | Sliced PIR: Offloading Heavyweight Work with NTT | [10.1145/3719027.3765154](https://doi.org/10.1145/3719027.3765154) |
| 2026 | An Ounce of Prevention Is Worth a Pound of Cure: A Pre-filtering Framework Against Asymmetric DoS in Group Authentication at the IoT Edge | [10.1145/3830454.3832630](https://doi.org/10.1145/3830454.3832630) |
| 2026 | Blue Bubbles, Red Flags: Investigating Privacy Leakage in Apple iMessage | [10.1145/3830454.3832689](https://doi.org/10.1145/3830454.3832689) |
| 2026 | Good Cache, BAD Cache: Exploiting DNSSEC Validation Failures for DNS Cache Poisoning Attacks | [10.1145/3830454.3832699](https://doi.org/10.1145/3830454.3832699) |
| 2026 | “Only This Time” Illusion: Exposing and Mitigating Stealth Location Tracking in Android’s One-Time Permission Modal | [10.1145/3830454.3846811](https://doi.org/10.1145/3830454.3846811) |

按项目默认规则，提图器检查前 14 页内的图 1 至图 12，每篇最多选 4 个候选，其中数据图候选最多 2 个。清洗阶段还会重新分类、过滤尺寸和内容并对全库去重。对有 PDF 但未入库的论文逐篇复跑后，60 篇未选出候选图，7 篇未通过质量筛选。未选出候选图不代表原文没有插图。

## 产物核对

- 字体回填覆盖 1,445 张，跳过 0 张。其中 1,183 张含矢量文字，占已分析图片的 81.87%，另有 262 张为位图或文字已转曲。
- 会议结构分析覆盖 588 篇、10 个来源，含有可解析全文但未选出配图的论文。
- assets/thumbs 递归共 2,908 个文件，92.65 MiB，含 previews。索引引用 2,890 个 WebP，合计 91.94 MiB，其中缩略图 33.34 MiB、预览图 58.60 MiB。另有 18 个旧文件未被引用，保留在原处。所有引用的图片均经解码和尺寸核验。
- 原有 314 篇、907 张图全部保留了图像内容，两种尺寸的 WebP 均逐文件比对一致。净增 207 篇和 538 张图。新增的 236 篇获奖论文中有 198 篇入库，共贡献 523 张图。其余 29 张获奖论文配图来自两份清单中重合的论文。
- 全库按分级排序后，重复图由带制品徽章的 PoPETs 版本优先入库。原 `iacr_eprint-2025-2316-fig1` 对应现 `popets-2026-0023-fig1`，作者、题名、图注及图片一致。旧 ID 未出现在新索引中，按旧 ID 保存的收藏可能需要更新，自动发布流程的旧 ID 检查会识别出这项变化。
- `usenix_sec-2024-b%C3%A4umer` 的两组图片路径原先会被 HTTP 服务解码为含 ä 的文件名。将生成的 4 个文件名与索引路径同步为 Unicode 后，本机站点逐个返回 200，响应内容与文件一致。论文和图片 ID 均保持原值，重新运行原始构建命令时需复核这组路径。
- 核验时数据校验通过，`uv run pytest -q` 通过 308 项。两条命令的退出码均为 0。当时 pytest-asyncio 提示未显式配置 `asyncio_default_fixture_loop_scope`。当前可用 `uv run python -m pipeline.validate` 复核本地数据。

## 数据来源与复核方法

保留原库顺序和论文 ID，用 paper_id 与会议、年份、title_key 归一化题名两种键分别核对。两种键命中相同的 11 对，无冲突。合并奖项和徽章后逐条核对并集及非空字段，用 infer_paper_tier 和 infer_venue_tier 重算两维分级。获奖清单原文未变。

使用指定的 1000 篇上限读取 614 篇，核对全部 ID 均已入选。主缓存已有 352 篇，项目其他缓存复用 8 篇，按原地址取得 214 篇，另从公开来源核对题名和作者后补齐 14 篇。论文清单的 `pdf_url` 保留原值。补充下载地址仅记录在当时的核验明细中。公开来源包括 [中科大作者页面](https://faculty.ustc.edu.cn/kpxue/zh_CN/zdylm/986298/list/index.htm)链接的 [CCS 2026 全文](https://faculty.ustc.edu.cn/_resources/group1/M00/00/97/wKhJFWsawO-AMrsNABZahDg2u-w786.pdf)和 OpenCryptology 的 13 份预印本。

首轮入库 1441 张图。另有 3 份全文在首轮下载结束后取得。用同一构建器按相同排序对全部 588 份可用全文独立重建，首轮所有配图的元数据和两种尺寸图片均一致，新增 4 张图。588 份 PDF 的 SHA-256 互不相同。获奖论文全文的题名均匹配。旧库 eurosp-2026-HuFGMMS26 的题名有 Cell 与 Cells 的单复数差异，6 位作者姓氏均吻合。

本次核验覆盖清单、分级、下载状态、图像文件、字体、结构统计和项目测试。未逐图人工审定裁切效果或发布许可，未提交或发布站点。

| 文件 | SHA-256 |
|---|---|
| awards_manifest.jsonl | `d7b908d04bcfe836642ca05e0620c12507034a5da225aa77e66342d3fec8a6fd` |
| papers.jsonl | `863e451a48cf0eadf32b84fc58d99d95d4773c7ec5bfc5caa04047da7e277e16` |
| figures.json | `15dbc0d1d53df3c72907bf7b076752500c2458c9863d42414376e3237d9c38c7` |
| stats.json | `61db41e06a2798b401061b3717e105fe02806eec9df0f6f38e834bef937b0b4e` |
| font_stats.json | `0644b86a3a0b1a96ab66808e384dc94f71f919e772533250732404e4e1c3bfb2` |
| venue_anatomy.json | `d8ddeb744ee99d715e857451b9f1b1269a313ceb4c6bc6bfb3294f89f0bb5cab` |
