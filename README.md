<p align="center"><img src="docs/banner.png" alt="SecFig Atlas Banner" width="100%"></p>

<p align="center"><strong>SecFig Atlas</strong> · 从安全论文中找配图参考，把自己的系统架构和实验数据画成可编辑的矢量图。</p>

<p align="center">
  <a href="https://syn796.github.io/secfig-atlas/"><img src="https://img.shields.io/badge/Live-Demo-087F73?logo=githubpages&amp;logoColor=white" alt="Live Demo"></a>
  <a href="https://huggingface.co/datasets/nysnys/secfig-atlas-assets"><img src="https://img.shields.io/badge/Hugging_Face-Dataset-FFD21E?logo=huggingface&amp;logoColor=FFD21E" alt="Hugging Face Dataset"></a>
  <a href="data/stats.json"><img src="https://img.shields.io/badge/Figures-4%2C497-315B8A" alt="Figures: 4,497"></a>
  <a href="data/stats.json"><img src="https://img.shields.io/badge/Venues-12_Top_Security_Venues-315B8A" alt="Venues: 12 Top Security Venues"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Code_License-MIT-546278" alt="Code License: MIT"></a>
  <a href="docs/IMAGES_POLICY.md"><img src="https://img.shields.io/badge/Figures-See_Image_Policy-087F73" alt="Figures: See Image Policy"></a>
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

[**4,497 张配图 · 1,605 篇论文 · 12 个来源 · 2023–2027**](data/stats.json)　[查看收录矩阵](#coverage)

- 按[**7 种视觉图式**](#patterns)找图，从威胁模型里的信任边界到实验评估中的误报率曲线。
- **会议、年份、研究方向、会议层级、论文荣誉、视觉图式、栏宽和主色系**均可多选。默认不勾选，显示全部配图。同组满足任一项即可，不同组需同时满足。点标签的 × 可移除单项，点「清空」或取消最后一项即可解除该组限制。
- 按 **论文奖 / 提名与研究制品 / 未记录奖项或认证** 筛选。第二组包括荣誉提名、亚军、研究制品奖和认证。分组只反映当前索引中的记录，详情保留具体奖项名称与徽章。
- 网格可自动排布或指定 **1–5 列**，窄屏会减少列数。浏览器记住列数偏好，地址栏保留筛选条件和页码。切换到列表可看题名，选两张[单栏威胁模型图](https://syn796.github.io/secfig-atlas/?category=threat_model&layout=single_column)即可并排对比。
- 画廊根据图片显示尺寸和屏幕像素密度自动选用缩略图或高清预览。单列按配图比例调整高度，方便直接阅读图中文字。高清预览不可用时自动加载缩略图。
- 在电脑上将鼠标停在缩略图上 0.4 秒即可放大预览。移开鼠标、滚动或按 Esc 收起。点工具栏的「悬停预览」可关闭此功能。图片已足够大时不会重复弹出。
- 点开配图后，点右上角的「分享」复制直达链接。链接只带图号。
- 启用点赞后，可在配图卡片或详情页点爱心，再点取消。导航栏的「热门排行」可切换[近 7 天](https://syn796.github.io/secfig-atlas/?sort=hot7)、[近 30 天](https://syn796.github.io/secfig-atlas/?sort=hot30)和[历史总榜](https://syn796.github.io/secfig-atlas/?sort=likes)。只有所选时段内至少有一颗心的配图才会上榜，可按会议、年份和方向筛选。点赞无需登录，同一匿名身份每张图计一次。清除站点数据会失去原来的匿名身份。[数据说明](docs/ARCHITECTURE.md#likes)
- 「我的参考」在收藏下方按日期列出最近浏览。可搜索论文、会议或图号，直接收藏、移除单条记录或清空记录。仅在本浏览器保留最近 30 张配图的编号和打开时间。悬停预览不计入记录。
- 在灯箱中全屏看图、缩放和拖动，查看图内字体、字号及色盲友好性检查结果（红绿区分）。点击「下载高清原图」即可保存 WebP。

### 蓝图工坊 BETA

- 从灯箱一键带入当前图，或在工坊内**检索全库、批量选图**。左侧放大高清参考图，右侧实时预览 SVG 草稿，一键套用参考色板。
- [8 套安全图式模板](web/templates/blueprints.json)覆盖威胁模型、协议时序等场景。修改组件、信任边界和配色，同步生成 **SVG / Draw.io / LaTeX TikZ / Mermaid** 源码。
- 离线模板无需密钥。启用 **AI 多图融合**后，浏览器将摘要、模板参数和最多 6 张参考图的元数据发给所选服务。模型结合参考图的布局、配色与字体，仅生成当前格式的源码。

### 会议结构解剖台

- 独立分析 [**1,776 篇论文**](data/venue_anatomy.json)，按会议和期刊比较总页数、正文页数、各章估算页数与正文占比。
- 查看图内字体排行、高频单色与常用配色组合，按图式比较线宽分布和虚线占比。[查看全库实测数据](#measurements)

### 实验数据图形化工坊 & AI Agent Skill

- 粘贴 CSV、TSV、Markdown 或 LaTeX `tabular` 表格。从 **1,998 张实验数据图**中选择同图型参考，沿用轴框、网格、图例、字体和配色。
- 用自己的数据实时预览并下载 **SVG**，导出 **Matplotlib / PGFPlots** 源码。试试 [SafeFetch 图 9 的分组柱状图](https://syn796.github.io/secfig-atlas/charts.html?ref=usenix_sec-2024-duta-fig9)。
- CDF 选择「已累计概率」后，带 `%` 的值按百分数换算。未标单位的值按列识别，表头明确标出百分比单位（如 `CDF (%)`），或该列有未标单位的值大于 1 时按 0–100 处理，否则按 0–1 处理。`Loss=1%` 这类实验条件不会改变整列单位。小于 1% 的百分数建议显式写成 `0.5%`。
- 让 AI 编程助手读取 [`skills/secfig-atlas/SKILL.md`](skills/secfig-atlas/SKILL.md)，从命令行检索参考图、篇幅、字体与色板。下例查找 3 张折线图。

```sh
uv run python -m pipeline.query figures --pattern data_chart --chart-subtype line --limit 3 --json
```

## 界面预览

<table>
  <tr>
    <td align="center" colspan="2">
      <a href="docs/screenshots/gallery-overview.png"><img src="docs/screenshots/gallery-overview.png" alt="画廊中的筛选栏与配图卡片" width="100%"></a><br>
      <strong>配图画廊 · 按图式找图</strong>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="docs/screenshots/lightbox-typography.png"><img src="docs/screenshots/lightbox-typography.png" alt="灯箱中 Fuzzilicon 图 2 的字体、字号与色板" width="100%"></a><br>
      <strong>高清灯箱 · 查看字体与配色</strong>
    </td>
    <td align="center" width="50%">
      <a href="docs/screenshots/blueprint-studio.png"><img src="docs/screenshots/blueprint-studio.png" alt="蓝图工坊的参考图池、论文原图与 SVG 草稿" width="100%"></a><br>
      <strong>蓝图工坊 · 参考图并排对照与批量选图</strong>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="docs/screenshots/venue-anatomy.png"><img src="docs/screenshots/venue-anatomy.png" alt="各会议论文章节篇幅的堆叠柱状图" width="100%"></a><br>
      <strong>会议结构解剖台 · 对比章节篇幅</strong>
    </td>
    <td align="center" width="50%">
      <a href="docs/screenshots/chart-studio.png"><img src="docs/screenshots/chart-studio.png" alt="图表工坊中的数据表、SVG 预览与源码选项卡" width="100%"></a><br>
      <strong>实验数据图形化工坊 · 从表格到源码</strong>
    </td>
  </tr>
</table>

## 快速开始

准备 Python 3.12+ 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。

```sh
git clone --depth 1 https://github.com/syn796/secfig-atlas.git
cd secfig-atlas
uv run python -m pipeline.serve
```

打开 <http://127.0.0.1:8000/> 预览本地画廊。默认的「自动」模式优先读取本地图片，缺图时从 Hugging Face 或镜像按需加载，无需克隆大图包。

| 操作 | 在仓库根目录执行 |
| --- | --- |
| 下载离线图包，可加 `--mirror` 优先走镜像 | `uv run python -m pipeline.assets pull` |
| 校验索引和已有图片，允许缺少本地图包 | `uv run python -m pipeline.validate --allow-remote-assets` |
| 严格校验索引和全部本地图片 | `uv run python -m pipeline.validate` |
| 运行 Python 测试 | `uv run pytest` |
| 运行前端与点赞测试（Node.js 24+） | `node --test tests/*.cjs` |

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

<a name="coverage"></a>

## 📊 安全顶会顶刊收录矩阵 · 12 个来源

| 会议 / 期刊 | 类别 | 年份跨度 | 论文数 | 配图数 | 获奖论文配图数 | 中位总页数 |
| :--- | :---: | :---: | ---: | ---: | ---: | ---: |
| [USENIX Security](https://syn796.github.io/secfig-atlas/?venue=usenix_sec) | 顶会 | 2023–2026 | 362 | 975 | 90 | 19 |
| [NDSS](https://syn796.github.io/secfig-atlas/?venue=ndss) | 顶会 | 2023–2026 | 217 | 643 | 71 | 18 |
| [ACM CCS](https://syn796.github.io/secfig-atlas/?venue=acm_ccs) | 顶会 | 2023–2026 | 222 | 630 | 170 | 18 |
| [IEEE S&P](https://syn796.github.io/secfig-atlas/?venue=ieee_sp) | 顶会 | 2023–2027 | 180 | 507 | 88 | 19 |
| [PoPETs / PETS](https://syn796.github.io/secfig-atlas/?venue=popets) | 顶会 | 2023–2026 | 175 | 459 | 0 | 19 |
| [IACR ePrint](https://syn796.github.io/secfig-atlas/?venue=iacr_eprint) | 预印本 | 2024–2026 | 107 | 230 | 0 | 21 |
| [IEEE TIFS](https://syn796.github.io/secfig-atlas/?venue=ieee_tifs) | 顶刊 | 2024–2026 | 68 | 218 | 0 | 14 |
| [IEEE TDSC](https://syn796.github.io/secfig-atlas/?venue=ieee_tdsc) | 顶刊 | 2024–2026 | 65 | 212 | 0 | 16 |
| [ACSAC](https://syn796.github.io/secfig-atlas/?venue=acsac) | 顶会 | 2024–2026 | 61 | 200 | 0 | 16 |
| [IEEE EuroS&P](https://syn796.github.io/secfig-atlas/?venue=eurosp) | 顶会 | 2024–2026 | 58 | 175 | 0 | 19 |
| [ACM AsiaCCS](https://syn796.github.io/secfig-atlas/?venue=asiaccs) | 顶会 | 2024–2026 | 43 | 130 | 0 | 16 |
| [RAID](https://syn796.github.io/secfig-atlas/?venue=raid) | 顶会 | 2024–2026 | 47 | 118 | 0 | 17 |
| **合计** | — | **2023–2027** | **1,605** | **4,497** | **419** | — |

[画廊论文](data/figures.json)按 `paper_id` 去重。[论文奖](https://syn796.github.io/secfig-atlas/?paper_tier=best_paper)列统计 `paper_tier == 'best_paper'` 的配图，包括最佳论文和杰出论文等。[篇幅统计](data/venue_anatomy.json)另取 1,776 篇论文，仅按来源给出中位总页数。

<a name="patterns"></a>

## 🧭 7 大视觉图式 × 安全论文场景速查

| 视觉图式 | 图数与占比 | 适用章节与表达场景 |
| :--- | ---: | :--- |
| [概念对比](https://syn796.github.io/secfig-atlas/?visual_pattern=conceptual) `conceptual` | 551 (12.25%) | **引言与动机** · 并排对比同一请求在不同信任假设下的授权结果 |
| [系统框架](https://syn796.github.io/secfig-atlas/?visual_pattern=framework) `framework` | 699 (15.54%) | **威胁模型** · 标明参与方、受保护的资产和跨越信任边界的数据流 |
| [流程图](https://syn796.github.io/secfig-atlas/?visual_pattern=pipeline) `pipeline` | 574 (12.76%) | **分析方法** · 从原始日志到告警，逐步标出过滤条件和中间产物 |
| [组件架构](https://syn796.github.io/secfig-atlas/?visual_pattern=architecture) `architecture` | 529 (11.76%) | **系统实现** · 画出策略引擎与执行器之间的调用关系和数据流 |
| [协议时序](https://syn796.github.io/secfig-atlas/?visual_pattern=sequence) `sequence` | 108 (2.40%) | **协议设计** · 沿时间轴标出请求方、签发方与验证方之间的消息 |
| [分类矩阵](https://syn796.github.io/secfig-atlas/?visual_pattern=taxonomy) `taxonomy` | 38 (0.85%) | **相关工作** · 按威胁假设和防护目标交叉排列，比较各方案的覆盖范围 |
| [数据图表](https://syn796.github.io/secfig-atlas/?visual_pattern=data_chart) `data_chart` | 1,998 (44.43%) | **实验评估** · 用 ROC 曲线展示检出率与误报率的权衡 |

<details><summary><strong>🏆 安全四大会议获奖论文配图精选（8 张）</strong></summary>

<table>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.usenix.org/system/files/usenixsecurity24-borkar.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/usenix_sec/2024/usenix_sec-2024-borkar-fig3.webp" alt="WhisperFuzz 按功能分区的处理器测试框架" width="100%"></a><br>
      <strong>USENIX Security 2024 · Fig. 3</strong> · <a href="https://www.usenix.org/system/files/usenixsecurity24-borkar.pdf">WhisperFuzz ↗</a>
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.usenix.org/system/files/usenixsecurity24-chen-yihao.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/usenix_sec/2024/usenix_sec-2024-chen-yihao-fig5.webp" alt="正常与异常路由的路径差异得分累积分布" width="100%"></a><br>
      <strong>USENIX Security 2024 · Fig. 5</strong> · <a href="https://www.usenix.org/system/files/usenixsecurity24-chen-yihao.pdf">路由异常检测 ↗</a>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://songli.io/papers/FollowMyFlow.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ieee_sp/2025/ieee_sp-2025-KangLLYFLC25-fig2.webp" alt="GALA 的系统框架" width="100%"></a><br>
      <strong>IEEE S&amp;P 2025 · Fig. 2</strong> · <a href="https://songli.io/papers/FollowMyFlow.pdf">GALA ↗</a>
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://opencryptology.org/2025/1849/versions/20260428T172000Z.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ieee_sp/2025/ieee_sp-2025-JiangBW25-fig1.webp" alt="COBBL 编译、证明与验证的加速比分组柱图" width="100%"></a><br>
      <strong>IEEE S&amp;P 2025 · Fig. 1</strong> · <a href="https://opencryptology.org/2025/1849/versions/20260428T172000Z.pdf">COBBL ↗</a>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.robgjansen.com/publications/espresso-ccs2026.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/acm_ccs/2026/acm_ccs-2026-doi-3830454.3846708-fig2.webp" alt="ESPRESSO 的特征提取与度量学习框架" width="100%"></a><br>
      <strong>ACM CCS 2026 · Fig. 2</strong> · <a href="https://www.robgjansen.com/publications/espresso-ccs2026.pdf">ESPRESSO ↗</a>
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://arxiv.org/pdf/2509.07457.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/acm_ccs/2025/acm_ccs-2025-YuldoshkhujaevJ25-fig5.webp" alt="APT 目标行业与初始攻击途径的年度堆叠柱图" width="100%"></a><br>
      <strong>ACM CCS 2025 · Fig. 5</strong> · <a href="https://arxiv.org/pdf/2509.07457.pdf">APT 趋势 ↗</a>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.ndss-symposium.org/wp-content/uploads/2026-s1486-paper.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ndss/2026/ndss-2026-fuzzilicon-a-post-silicon-microcode-guided-x86-cpu-fuzzer-fig2.webp" alt="Fuzzilicon 的控制器与执行器架构" width="100%"></a><br>
      <strong>NDSS 2026 · Fig. 2</strong> · <a href="https://www.ndss-symposium.org/wp-content/uploads/2026-s1486-paper.pdf">Fuzzilicon ↗</a>
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.ndss-symposium.org/wp-content/uploads/2025-1698-paper.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ndss/2025/ndss-2025-safesplit-a-novel-defense-against-client-side-backdoor-attacks-in-split-learning-fig2.webp" alt="SafeSplit 的端侧模型与云端模型分工" width="100%"></a><br>
      <strong>NDSS 2025 · Fig. 2</strong> · <a href="https://www.ndss-symposium.org/wp-content/uploads/2025-1698-paper.pdf">SafeSplit ↗</a>
    </td>
  </tr>
</table>

图片版权归原作者及出版方所有，点击跳转原论文

</details>

<a name="measurements"></a>

## 🔬 全库量化绘图规范速览

| 实测基准 | 分布与细节 |
| :--- | :--- |
| [**字体与字号**](data/font_stats.json) · **81.05%**（3,645 / 4,497）的图含 PDF 矢量文字。逐图取中位字号，P50 为 **6.25 pt**，P25–P75 为 **5.25–7.54 pt**。 | 含矢量文字的图中，主字体占比前三名<br>Times / Nimbus Roman **29.03%**<br>Helvetica / Arial **19.51%**<br>DejaVu / Matplotlib Sans **17.04%** |
| [**配色与色盲友好度**](data/style_stats.json) · **69.82%** 的图以中性色为主。全库 **91.75%**（4,126 / 4,497）通过红绿区分初筛。 | 最常见的主色组合及代表色<br>蓝灰 **19.06%**　`#D9E7FB` `#EAEAEA`<br>红灰 **15.52%**　`#F7CDCC` `#EFEFEF` |
| [**线宽与虚线**](data/style_stats.json) · 3,410 张图共含 **793,475** 条 PDF 矢量描边。线宽中位数为 **0.30 pt**，P25–P75 为 0.17–0.44 pt。 | **86.49%** 的描边细于 **0.6 pt**。在含矢量描边的图中，44.19% 用过虚线。按描边条数计，虚线占 **3.03%**。 |
| [**图注字数**](data/figures.json) · 4,497 条图注的英文词数中位数为 **16 词**，P25–P75 为 **7–33 词**，平均 24.85 词。 | [**论文篇幅**](data/venue_anatomy.json) · 1,776 篇论文平均正文约 **14.25 页**。按正文字符数计，实验评估平均占 **21.47%**，引言占 12.05%，系统设计与方法占 11.38%。 |

图注去掉图号后只计英文单词，含连字符或撇号的词按一词计。正文页数和章节占比按各来源的论文数加权估算。

## 致谢

感谢 [顶会论文主图灵感画廊](https://github.com/qwdwqfwq/topconf-paper-figure-gallery) 为本项目的论文配图检索与分类交互设计提供灵感。

SecFig Atlas 聚焦网络安全领域，代码独立实现，论文索引与配图数据独立采集和整理，并围绕论文结构分析、矢量绘图参数统计与可编辑制图开展了进一步探索。

## 许可与版权

项目代码及原创文档采用 [MIT 许可](LICENSE)。

收录的论文配图、图注及其他第三方素材归各自权利人所有，使用时须遵循原作品的许可条款。引用或改编前，请核对许可并注明出处。

[技术架构](docs/ARCHITECTURE.md) · [贡献指南](CONTRIBUTING.md) · [图片版权与使用政策](docs/IMAGES_POLICY.md) · [申请下架或更正](docs/IMAGES_POLICY.md#下架与更正流程)
