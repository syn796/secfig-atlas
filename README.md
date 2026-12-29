<p align="center"><img src="docs/banner.png" alt="SecFig Atlas Banner" width="100%"></p>

<p align="center"><strong>SecFig Atlas</strong> · 从安全论文中找配图参考，把自己的系统架构和实验数据画成可编辑的矢量图。</p>

<p align="center">
  <a href="https://syn796.github.io/secfig-atlas/"><img src="https://img.shields.io/badge/Live-Demo-087F73?logo=githubpages&amp;logoColor=white" alt="Live Demo"></a>
  <a href="https://huggingface.co/datasets/nysnys/secfig-atlas-assets"><img src="https://img.shields.io/badge/Hugging_Face-Dataset-FFD21E?logo=huggingface&amp;logoColor=FFD21E" alt="Hugging Face Dataset"></a>
  <a href="data/stats.json"><img src="https://img.shields.io/badge/Figures-4%2C497-315B8A" alt="Figures: 4,497"></a>
  <a href="data/stats.json"><img src="https://img.shields.io/badge/Venues-12_Top_Security_Venues-315B8A" alt="Venues: 12 Top Security Venues"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-546278" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="https://syn796.github.io/secfig-atlas/"><strong>配图画廊</strong></a> &nbsp;·&nbsp;
  <a href="https://syn796.github.io/secfig-atlas/venues.html"><strong>会议结构解剖台</strong></a> &nbsp;·&nbsp;
  <a href="https://syn796.github.io/secfig-atlas/charts.html"><strong>实验数据图形化工坊</strong></a> &nbsp;·&nbsp;
  <a href="https://huggingface.co/datasets/nysnys/secfig-atlas-assets"><strong>Hugging Face 图库</strong></a> &nbsp;·&nbsp;
  <a href="docs/README.en.md">English</a> / <strong>中文</strong>
</p>

## 核心功能

<a name="八大安全图式"></a>

### 安全顶会顶刊配图画廊

[**4,497 张配图 · 1,605 篇论文 · 12 个来源 · 2023–2027**](data/stats.json)　涵盖安全会议、期刊和 IACR ePrint 预印本库。

- 卡片直接标注 **7 种视觉图式**，包括概念对比、系统框架、流程图、组件架构、协议时序、分类矩阵和数据图表。
- 按 **Best Paper / Spotlight / Poster** 筛选。画廊将荣誉提名、杰出 Artifact 和 Artifact 认证归入 Spotlight，常规论文归入 Poster。
- 分页浏览时，网格模式隐藏长标题，列表模式显示题名。选两张[单栏威胁模型图](https://syn796.github.io/secfig-atlas/?category=threat_model&layout=single_column)即可并排对比。
- 在灯箱中全屏看图、缩放和拖动，查看图内字体、字号及色盲友好性检查结果（红绿区分）。点击「下载高清原图」即可保存 WebP。

### 蓝图工坊 BETA

- 从灯箱一键带入当前图，或在工坊内**检索全库、批量选图**。左侧放大高清参考图，右侧实时预览 SVG 草稿，一键套用参考色板。
- [8 套安全图式模板](web/templates/blueprints.json)覆盖威胁模型、协议时序等场景。修改组件、信任边界和配色，同步生成 **SVG / Draw.io / LaTeX TikZ / Mermaid** 源码。
- 离线模板无需密钥。启用 **AI 多图融合**后，浏览器将摘要、模板参数和最多 6 张参考图的元数据发给所选服务。模型结合参考图的布局、配色与字体，仅生成当前格式的源码。

### 会议结构解剖台

- 独立分析 [**1,776 篇论文**](data/venue_anatomy.json)，共 **34,705 页**。按会议和期刊比较总页数、正文页数、各章估算页数与正文占比。
- 查看图内字体排行、高频单色与常用配色组合。画廊中有 [3,645 张图（81.05%）](data/font_stats.json)含 PDF 矢量文字，可提取字体和字号。
- 按图式比较 [793,475 条 PDF 矢量描边](data/style_stats.json)的线宽分布和虚线占比。

### 实验数据图形化工坊 & AI Agent Skill

- 粘贴 CSV、TSV、Markdown 或 LaTeX `tabular` 表格。从 **1,998 张实验数据图**中选择同图型参考，沿用轴框、网格、图例、字体和配色。
- 用自己的数据实时预览并下载 **SVG**，导出 **Matplotlib / PGFPlots** 源码。试试 [SafeFetch 图 9 的分组柱状图](https://syn796.github.io/secfig-atlas/charts.html?ref=usenix_sec-2024-duta-fig9)。
- 让 AI 编程助手读取 [`skills/secfig-atlas/SKILL.md`](skills/secfig-atlas/SKILL.md)，从命令行检索参考图、篇幅、字体与色板。下例查找 3 张折线图。

```sh
uv run python -m pipeline.query figures --pattern data_chart --chart-subtype line --limit 3 --json
```

## 界面预览

| [![画廊中的筛选栏与配图卡片](docs/screenshots/gallery-overview.png)](docs/screenshots/gallery-overview.png)<br>**配图画廊 · 按图式找图** | [![灯箱中 LOKI 图 2 的字体、字号与色板](docs/screenshots/lightbox-typography.png)](docs/screenshots/lightbox-typography.png)<br>**高清灯箱 · 查看字体与配色** |
| :---: | :---: |
| [![各会议论文章节篇幅的堆叠柱状图](docs/screenshots/venue-anatomy.png)](docs/screenshots/venue-anatomy.png)<br>**会议结构解剖台 · 对比章节篇幅** | [![图表工坊中的数据表、SVG 预览和源码选项卡](docs/screenshots/chart-studio.png)](docs/screenshots/chart-studio.png)<br>**实验数据图形化工坊 · 从表格到源码** |

## 快速开始

准备 Python 3.12+ 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。

```sh
git clone --depth 1 https://github.com/syn796/secfig-atlas.git
cd secfig-atlas
uv run python -m http.server 8000 --bind 127.0.0.1
```

打开[本地画廊](http://127.0.0.1:8000/)。默认的「自动」模式优先读取本地图片，缺图时从 Hugging Face 或镜像按需加载，无需克隆大图包。

| 操作 | 在仓库根目录执行 |
| --- | --- |
| 下载离线图包，可加 `--mirror` 优先走镜像 | `uv run python -m pipeline.assets pull` |
| 校验索引和已有图片，允许缺少本地图包 | `uv run python -m pipeline.validate --allow-remote-assets` |
| 严格校验索引和全部本地图片 | `uv run python -m pipeline.validate` |
| 运行单元测试 | `uv run pytest` |

<details>
<summary><strong>采集论文与构建示例索引</strong></summary>

以下示例最多采集 3 篇 NDSS 2025 论文。提图前请核对原文链接和[图片许可](docs/IMAGES_POLICY.md)。示例索引和篇幅统计写入 `.cache/demo/`，不会覆盖画廊索引。

```sh
uv run python -m pipeline.collect --venues ndss --years 2025 --limit-per-venue 3 --output .cache/demo/papers.jsonl
uv run python -m pipeline.build_index --input .cache/demo/papers.jsonl --output .cache/demo/data/figures.json --thumbs-dir .cache/demo/assets/thumbs
uv run python -m pipeline.anatomy --input .cache/demo/papers.jsonl --output .cache/demo/data/venue_anatomy.json
uv run python -m pipeline.validate --root .cache/demo
```

</details>

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| [`index.html`](index.html) · [`venues.html`](venues.html) · [`charts.html`](charts.html) | 画廊与蓝图工坊、会议结构解剖台、实验数据图形化工坊 |
| [`web/`](web/) | 前端脚本、样式和蓝图模板 |
| [`pipeline/`](pipeline/) · [`pipeline/validate.py`](pipeline/validate.py) | 采集、提图、分析、检索、资产管理与校验 |
| [`data/`](data/) · [`data/awards_manifest.jsonl`](data/awards_manifest.jsonl) | 书目、配图索引、统计、图源配置与获奖论文清单 |
| [`docs/audits/awards-coverage.md`](docs/audits/awards-coverage.md) | 奖项覆盖核验记录 |
| [`skills/secfig-atlas/`](skills/secfig-atlas/) | AI 编程助手的检索与绘图指南 |
| [`tests/`](tests/) | Python 单元测试 |

[技术架构](docs/ARCHITECTURE.md) · [贡献指南](CONTRIBUTING.md) · [图片使用政策](docs/IMAGES_POLICY.md) · [下架与更正](docs/IMAGES_POLICY.md#下架与更正流程)

项目代码采用 [MIT 许可](LICENSE)。第三方配图与图注遵循各自的授权条款，引用时请注明原论文。
