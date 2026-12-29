# SecFig Atlas · 安全论文配图集

[![2023–2027](https://img.shields.io/badge/years-2023%E2%80%932027-315B8A)](data/stats.json)
[![12 个来源](https://img.shields.io/badge/sources-12-315B8A)](#数据来源与分级)
[![1,605 篇论文](https://img.shields.io/badge/papers-1%2C605-08796C)](data/stats.json)
[![4,497 张配图](https://img.shields.io/badge/figures-4%2C497-08796C)](data/stats.json)
[![Hugging Face 数据集](https://img.shields.io/badge/Hugging_Face-Dataset-FFD21E?logo=huggingface)](https://huggingface.co/datasets/nysnys/secfig-atlas-assets)

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-315B8A)](pyproject.toml)
[![uv](https://img.shields.io/badge/uv-locked-635595)](uv.lock)
[![7 visual patterns](https://img.shields.io/badge/visual_patterns-7-08796C)](pipeline/models.py)
[![Code license MIT](https://img.shields.io/badge/code-MIT-49566A)](LICENSE)

**简体中文** · [English](docs/README.en.md)　｜　[快速开始](#快速开始) · [论文分级](#双维度论文分级) · [图式与方向](#视觉图式与安全研究方向) · [图表工坊](#实验数据表格一键图形化工坊) · [AI Agent Skill](#ai-agent-skill) · [蓝图工坊](#blueprint-studio) · [采集指南](#采集与构建) · [版权与下架](docs/IMAGES_POLICY.md)

SecFig Atlas 收录了 **2023–2027** 年 [**1,605 篇论文的 4,497 张高质量配图**](data/stats.json)。画廊覆盖目录中的[全部 12 个来源](#数据来源与分级)，包括安全顶会、顶刊和 IACR ePrint 预印本存档。

安全四大获奖论文贡献了 **577 张配图**，其中 419 张归入 Best / Distinguished Paper 档，158 张归入 [Honorable Mention 档](#双维度论文分级)（含 Distinguished Artifact）。另有 **618 张**归入 Artifact 认证档。全库共有 **1,998 张实验数据与评估图表**，其中 236 张来自上述获奖论文。

| [配图画廊](#快速开始) | NDSS 2026 Best Paper · [LOKI](https://www.ndss-symposium.org/ndss-paper/loki-proactively-discovering-online-scams-by-mining-toxic-search-queries/) 图 2 |
| :---: | :---: |
| [![配图画廊首页，按视觉图式、论文荣誉和发表来源筛选配图](docs/screenshots/gallery-overview.png)](docs/screenshots/gallery-overview.png) | [![LOKI 高清预览、图内字体与字号、审稿要点和五色色板](docs/screenshots/lightbox-typography.png)](docs/screenshots/lightbox-typography.png) |
| 按 7 种视觉图式、论文荣誉和发表来源筛选配图，选两张并排对比。 | [PDF 字体与字号分析](data/font_stats.json)已覆盖全部 4,497 张图（100%）。其中 **3,645 张**（**81.05%**）可从矢量文字中提取准确的字体和字号（pt）。 |
| **[会议结构与篇幅解剖台](#会议结构与篇幅解剖台)** | **[数据图形化工坊](#实验数据表格一键图形化工坊)** |
| [![按来源比较论文章节篇幅的堆叠图](docs/screenshots/venue-anatomy.png)](docs/screenshots/venue-anatomy.png) | [![工坊中的 CSV 表格、参考图五色色板、SVG 折线图和 Matplotlib 与 PGFPlots 源码选项卡](docs/screenshots/chart-studio.png)](docs/screenshots/chart-studio.png) |
| 解剖台独立分析了全部 12 个来源的 [**1,776 篇论文，共 34,705 页**](data/venue_anatomy.json)，可比较各章节的页数和正文占比。 | 旧版截图中选中的 [SafeFetch](https://www.usenix.org/conference/usenixsecurity24/presentation/duta) 图 9 适用于分组柱状图。绘制覆盖率曲线时，请选折线图作参考。 |

准备画威胁模型时，可以先找两张单栏图并排看，沿着跨越信任边界的箭头找出权限检查点。打开配图详情，核对原始图注、字号和红绿用色提示，再到蓝图工坊画出自己系统的边界。

## 快速开始

使用 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Python 3.12 或更高版本。浏览画廊和使用离线模板都无需采集论文或配置模型密钥。

<a name="轻量预览免下载约-92-mib-的图包"></a>

### 轻量预览，按需加载配图

```sh
git clone --depth 1 https://github.com/syn796/secfig-atlas.git
cd secfig-atlas
uv run python -m http.server 8000 --bind 127.0.0.1
```

打开[本地画廊](http://127.0.0.1:8000/)。图源默认为**自动**，没有本地图包时，网页会从 [Hugging Face 数据集](https://huggingface.co/datasets/nysnys/secfig-atlas-assets)或国内镜像 `hf-mirror.com` 按需加载配图。搜索 [LOKI](http://127.0.0.1:8000/?q=LOKI&paper_tier=best_paper) 并点击图 2，向下滚动右侧详情即可查看字体、字号和色板。按 `Ctrl+C` 停止服务。

远程预览和下方的下载命令共用 `data/asset_config.json` 中的 `hf_repo_id`。该字段留空时，网页只读取本地图片。

### 下载完整离线图包，适合频繁查图和 AI Agent 读图

当前索引为每张配图提供一张缩略图和一张预览图，全部 **8,994 个 WebP 文件（约 285.5 MiB）** 与离线整包归档均已全量同步至 [Hugging Face 数据集清单](https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/manifest.json)，支持官方 CDN 与国内镜像直连。

在仓库根目录运行一次。若预览服务已启动，可另开一个终端。

```sh
uv run python -m pipeline.assets pull --mirror
```

`--mirror` 优先从 `hf-mirror.com` 下载。命令校验图包的 SHA-256，再解压到 `assets/thumbs/`。刷新画廊后，**自动**模式优先读取本地文件，查看[单栏威胁模型图](http://127.0.0.1:8000/?category=threat_model&layout=single_column)时无需等待远程请求。只用 `pipeline.query` 查索引可以跳过下载。

### 维护者同步与 GitHub Pages

维护者备齐本地图包、[核对图片许可](docs/IMAGES_POLICY.md)并登录 Hugging Face 后，先严格校验本地文件，再同步到公开数据集。

```sh
uv run python scripts/validate_data.py
uv run python -m pipeline.assets push
```

同步成功后，将更新的 `data/asset_config.json` 与索引一并提交到 Git，图包留在数据集。

没有本地图包时，用 `uv run python scripts/validate_data.py --allow-remote-assets` 复现 CI 校验。它检查路径和已有文件，报告缺失数量，不联网验证图源。首次采集前若缺少 `data/figures.json`，可用 `--allow-missing-data` 跳过索引校验并试用**蓝图工坊**。

[GitHub Pages 打包流程](.github/workflows/pages.yml) 发布 `index.html`、`venues.html`、`charts.html` 和 `web/`、`data/`、`docs/` 中的公开文件。没有 `assets/` 时，画廊按同一份图源配置加载图片。有本地图片时，只发布索引引用的缩略图和预览图。站点排除原始 PDF、缓存和 JSONL 采集清单。请把私密材料放在发布目录之外。

## 双维度论文分级

**发表来源**（`venue_tier`）分为安全四大、顶刊、细分顶会和开放预印本。**论文荣誉**（`paper_tier`）按奖项与 Artifact 评估记录分级。两项可组合筛选，例如查看[安全四大金标论文中的实验数据图](http://127.0.0.1:8000/?venue_tier=big4&paper_tier=best_paper&visual_pattern=data_chart)。

| 画廊标记 | 本批论文的分级依据 | 配图数 |
| --- | --- | ---: |
| 金标 | Best Paper / Distinguished Paper | 419 |
| 银标（`honorable_mention`） | Honorable Mention（52 张）或 Distinguished Artifact（106 张） | 158 |
| 青标 | 有 Artifact 认证徽章，未列入金标或银标 | 618 |
| 常规 | 未记录上述奖项或认证 | 3,302 |

每张图只计入一档。获奖论文仍保留 Artifact 徽章，可在详情中区分已公开、功能可用和结果已复现。

## 实验数据表格一键图形化工坊

在[本地图表工坊](http://127.0.0.1:8000/charts.html)（`charts.html`）粘贴带表头的 CSV、TSV 或 Markdown 表格，首列放标签或横轴值，其余列放数值。

也可直接粘贴论文中的 LaTeX 表格。含多段 `tabular*` 时，在“LaTeX 子表”中选择要绘制的一段。工坊能识别 `\shortstack` 多行表头和复合数值，例如 `6/12 (50.00%)` 会按括号内的百分比绘制。

选好折线图、分组柱状图、堆叠柱状图、CDF、热力图或散点图后，点击“顶会参考图”。工坊默认勾选“匹配当前图型”，按图表子类型筛选参考图。选中一张即可**一键复刻**其轴框、网格、图例样式与位置、柱体描边或折线线型、数值标注、配色和主字体。更换参考图会保留已粘贴的数据。

也可在画廊打开同图型的实验图，点击“用此图风格绘数据图”。试用 [SafeFetch 图 9 的分组柱状图样式](http://127.0.0.1:8000/charts.html?ref=usenix_sec-2024-duta-fig9)时，对照原图核对左下 L 框、顶部细框图例和柱内竖排数值。按单栏或双栏宽度预览后，可下载 SVG 或导出 Matplotlib、PGFPlots 源码。

## AI Agent Skill

让 Agent 读取 [`skills/secfig-atlas/SKILL.md`](skills/secfig-atlas/SKILL.md)，用 `uv run python -m pipeline.query` 离线检索配图、章节篇幅、字体和色板。下例先查找 LOKI 的两张配图，再查看 NDSS 流程图的字体统计。

```sh
uv run python -m pipeline.query figures --venue ndss --tier best_paper --keyword LOKI --json
uv run python -m pipeline.query typography --venue ndss --pattern pipeline
```

<a name="八大安全图式"></a>

## 视觉图式与安全研究方向

画廊将**视觉图式**（`visual_pattern`）和**安全研究方向**（`category`）分开标注。前者描述图怎么画，后者说明论文研究什么。两个条件可以单独使用，也可以组合筛选，例如查看 [LLM 与 AI 安全论文中的实验图表](http://127.0.0.1:8000/?category=llm_ai_sec&visual_pattern=data_chart)。

每张图对应以下 **7 大视觉构图图式**中的一种。标识与[共享数据模型](pipeline/models.py)一致。

| 视觉图式 | 标识 | 图中呈现的内容 |
| --- | --- | --- |
| 概念与范式对比 | `conceptual` | 并排对照不同方案的假设或原理 |
| 系统框架与信任边界 | `framework` | 系统全貌、参与方及其信任关系 |
| 流水线与攻击/分析流程 | `pipeline` | 各阶段的输入、输出和分支条件 |
| 内部组件与微架构 | `architecture` | 组件内部的模块、接口和层次 |
| 协议交互与时序图 | `sequence` | 各方收发消息的顺序和状态变化 |
| 分类全景与对比矩阵 | `taxonomy` | 类别之间的归属、交集和特征差异 |
| 实验数据与评估图表 | `data_chart` | 用折线、柱形、散点或热力图展示趋势、分布和评估结果 |

安全研究方向独立分为 8 类。每张图有一个主要方向，最多再标两个次要方向（`secondary_categories`）。筛选匹配主次方向，按方向统计时只计主要方向。

| 安全研究方向 | 标识 | 读图时重点看什么 |
| --- | --- | --- |
| 威胁模型与信任边界 | `threat_model` | 谁能控制输入？哪些组件处在可信域内？ |
| 攻击链与漏洞利用 | `attack_flow` | 各阶段的前提和结果如何区分？图中哪里标出了防御干预点？ |
| 系统与防御架构 | `system_arch` | 数据流和控制流是否分得清？哪个模块执行策略？ |
| 密码与协议时序 | `protocol_seq` | 消息由谁发给谁？本地计算和跨方通信如何区分？ |
| 分析与模糊测试流水线 | `analysis_pipeline` | 每个阶段接收和产出什么？反馈箭头指向哪一步？ |
| LLM 与 AI 安全 | `llm_ai_sec` | 外部内容在哪里进入上下文？谁批准模型提出的动作？ |
| 硬件与侧信道 | `hardware_sidechannel` | 图中哪些是内部状态，哪些是可观测信号？时间尺度是否一致？ |
| 实证测量与生态图谱 | `empirical_measurement` | 样本从何而来？筛选之后，各组比例的分母是否一致？ |

画廊支持按题名、作者、图注、标签以及图式和研究方向的中英文名称检索。用空格分开多个词时，结果须包含全部词。选中两张图可并排对比。“我的参考”在当前浏览器中保存配图 ID。质量分和审稿要点由规则生成，仅供检查构图和可读性。

## 会议结构与篇幅解剖台

从画廊顶栏点击**会议结构解剖**，或直接打开[本地解剖台](http://127.0.0.1:8000/venues.html)（`venues.html`）。这个独立页面按会议对比论文总页数、正文页数和各章节篇幅。可在估算页数与正文占比之间切换，点选会议查看常见章节顺序、章节出现率和样本论文。

完成[书目采集](#采集与构建)后，在仓库根目录运行以下命令生成或更新统计。

```sh
uv run python -m pipeline.anatomy
```

命令读取 `data/papers.jsonl`，按论文 ID 去重，复用缓存并按需下载 PDF。只用本地缓存时加上 `--no-download`。统计仅包含成功解析的论文，样本数可能与画廊不同。生成 `data/venue_anatomy.json` 后刷新页面即可。发布到 GitHub Pages 时，请一并提交这份 JSON。

## 数据来源与分级

下表按[实收配图数](data/stats.json)排列，合计 4,497 张。各来源在 **2023–2027** 年间的收录年份可能不同。

| 来源 | 配图数 | 目录分组 | `--venues` 标识 | 采集路径 |
| --- | ---: | --- | --- | --- |
| USENIX Security | 975 | 安全四大 | `usenix_sec` | `native` |
| NDSS | 643 | 安全四大 | `ndss` | `native` |
| ACM CCS | 630 | 安全四大 | `acm_ccs` | `green_oa` |
| IEEE S&P（Oakland） | 507 | 安全四大 | `ieee_sp` | `green_oa` |
| PoPETs / PETS | 459 | 隐私 | `popets` | `native` |
| IACR ePrint | 230 | 密码学预印本存档 | `iacr_eprint` | `native` |
| IEEE TIFS | 218 | 顶刊 | `ieee_tifs` | `green_oa` |
| IEEE TDSC | 212 | 顶刊 | `ieee_tdsc` | `green_oa` |
| ACSAC | 200 | 细分顶会 | `acsac` | `green_oa` |
| IEEE EuroS&P | 175 | 细分顶会 | `eurosp` | `green_oa` |
| ACM AsiaCCS | 130 | 细分顶会 | `asiaccs` | `green_oa` |
| RAID | 118 | 细分顶会 | `raid` | `green_oa` |

- **官方入口**（`native`）从会议、期刊或存档页面读取书目和正文链接。
- **开放版本检索**（`green_oa`）从 DBLP 确定出版记录，通过 OpenAlex、Semantic Scholar 或 arXiv 查找候选全文。没有可核实的开放版本时只保留书目。

分组与采集路径都不代表单张图片的转载许可。只获取合法开放的版本，逐图核对展示权限，保留作者、题名、会议或期刊、年份、图号、原文链接及已分配的 DOI。仓库和站点均不托管原始 PDF。

## 采集与构建

**1. 先采集小批书目。** 若已有正式画廊，请在独立工作副本试跑。采集可能更新已有的 JSONL，构建会重写索引。下例从两个来源各取至多三篇，可以在另一个终端运行。

```sh
uv run python -m pipeline.collect --venues usenix_sec,ndss --years 2025 --limit-per-venue 3 --output data/papers.jsonl
```

**2. 核实开放版本后提图。** 检查 `data/papers.jsonl` 中的题名、作者、`paper_url`、`pdf_url` 与 `oa_source`。仅将确认可处理的记录用于构建。下例按文件顺序读取前六个不同的论文 ID。

```sh
uv run python -m pipeline.build_index --input data/papers.jsonl --max-papers 6 --concurrency 2 --dpi 220
uv run python scripts/validate_data.py
```

提图程序用 PyMuPDF 在每篇 PDF 的前 14 页查找图 1–12，每篇最多选取 4 张。过滤和去重后，缩略图与预览图写入 `assets/`，索引与统计写入 `data/`。`total_papers` 只计至少留下一张图的论文。自动校验通过后，发布前仍须[复核署名和图片许可](docs/IMAGES_POLICY.md)。

**3. 扩大采集范围。** 下例覆盖安全四大。`--limit-per-venue 10` 表示每个来源在所选五年合计最多十篇，已有记录计入上限。重复运行按 `paper_id` 续采。省略年份时默认采集当年，IACR ePrint 读取近期列表。

```sh
uv run python -m pipeline.collect --venues usenix_sec,ndss,ieee_sp,acm_ccs --years 2023,2024,2025,2026,2027 --limit-per-venue 10 --output data/papers.jsonl
uv run python -m pipeline.collect --help
uv run python -m pipeline.build_index --help
```

复核新增记录后，重跑构建命令，去掉 `--max-papers 6` 即可处理完整输入。`--concurrency` 控制 PDF 下载并发，`--dpi` 控制裁切分辨率。更多参数与失败排查见[技术架构](docs/ARCHITECTURE.md)。

> **启用自动更新前，请安排逐图授权审核。** [更新工作流](.github/workflows/update-gallery.yml) 能提交书目和配图，并在默认分支触发部署。现有检查不核验许可和署名。

## Blueprint Studio

1. **选参考。** 从配图详情点击“以此图为参考打开蓝图工坊”，或从顶栏进入工坊，翻看“我的参考”。没有参考图也能直接选模板。
2. **画自己的系统。** 在“离线模板”中选“威胁模型”，将系统名改为“数据访问服务”，再改组件名和信任边界名称。可通过“应用配色”取用参考色板。需要移动节点时，导出到 Draw.io 继续编辑。
3. **检查并导出。** SVG 支持实时预览。可复制源码或下载 `.svg`、`.drawio`、`.tex`、`.mmd`。手动编辑后，当前格式会成为独立草稿。先保存修改，再点“恢复模板”重新同步参数。

**可选的 AI 生成**。选择目标图式、服务商和模型，填写 API Key 与可分享的摘要，切换到所需格式后点击生成。浏览器会将摘要、图式参数和参考图元数据直接发送到所选服务，仅更新当前格式。顶栏入口可能带入全部收藏。若只需一张参考图，请从该图的详情页进入。

离线模板无需调用模型。勾选“在本机记住密钥”会将密钥明文保存在 `localStorage`，共用设备上请勿勾选。

## 贡献与版权

欢迎[推荐论文配图、接入新的来源或改进蓝图模板](CONTRIBUTING.md)。项目代码采用 [MIT License](LICENSE)，第三方插图与图注按各自权利声明处理。引用时请直接指向原作。

[图片版权与学术合规政策](docs/IMAGES_POLICY.md) · [一键申请下架或更正](mailto:shaoyinan2023@bupt.edu.cn?subject=%5BSecFig%20Atlas%5D%20Takedown%20%2F%20Correction&body=Atlas%20URL%20or%20figure_id%3A%20%0D%0APaper%20or%20DOI%2C%20figure%20number%3A%20%0D%0AMy%20role%3A%20%0D%0ARequested%20action%20and%20reason%3A%20%0D%0AReply%20address%20(if%20different)%3A%20)
