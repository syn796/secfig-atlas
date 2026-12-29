---
name: secfig-atlas
description: >-
  用 SecFig Atlas 本地图谱查找安全顶会获奖论文配图、对比章节篇幅、选择字体和配色。
  将实验表格绘成 Matplotlib 或 PGFPlots 数据图时，按同图型筛选参考图并逐项复刻样式。
  用 Draw.io 或 TikZ 绘制威胁模型和系统架构图。
---

# SecFig Atlas 安全科研绘图

图谱覆盖 **2023–2027** 年的安全顶会、顶刊和 IACR ePrint 预印本存档，涵盖目录中的全部 **12 个来源**。配图库收录 [**1,605 篇论文的 4,497 张图**](../../data/stats.json)，其中 1,998 张是实验数据与评估图表。章节篇幅统计独立分析了 [**1,776 篇论文**](../../data/venue_anatomy.json)。

在仓库根目录运行命令。查询只读 `data/` 下的本地索引，无需论文 PDF、模型密钥或网络服务。先确认目标会议、图要回答的问题和最终栏宽。只查篇幅或配色时，直接执行对应步骤。

本地尚未下载图包时，可用 `uv run python -m pipeline.validate --allow-remote-assets` 校验索引。若需要直接打开 `thumb_path` 或 `preview_path` 指向的图片，且本地缺少图包，先联网运行 `uv run python -m pipeline.assets pull --mirror`。下载完成后即可按索引中的相对路径离线读图。

## 四步工作流

1. **查结构规范 `anatomy`**。先看样本数 `paper_count`、平均正文页数和常见骨架 `common_outlines`。在 `section_stats` 里对照章节出现率 `presence_pct` 和平均估算页数 `avg_est_pages`。正文占比 `avg_share_pct` 按各篇的章节字数占比取平均，未识别出该章的论文也计入分母。可用目标正文页数乘以占比粗估篇幅。正式页数上限和版式以目标年份的投稿要求为准。
2. **按同图型选参考图 `figures`**。画实验数据图前，必须同时指定 `--pattern data_chart` 和 `--chart-subtype`。折线图用 `line`，分组柱状图用 `grouped_bar`，堆叠柱状图用 `stacked_bar`，累积分布图用 `cdf`，热力图用 `heatmap`，散点图用 `scatter`。优先查 `--tier best_paper`。候选不足可放宽论文分级或会议范围，必须保留图表子类型。**严禁跨图型只借色板，画折线图不得参考柱状图。** 架构图等非数据图按 `--pattern` 和 `--category` 筛选。
3. **打开原图，锁定样式**。用 `--limit 10 --json` 取候选图，单栏图选 `column_layout` 为 `single_column` 的记录。按 `thumb_path` 打开缩略图，结合 `caption`、`page_number` 和 `paper_url` 核对图意，记录论文、年份和图号。实验图必须读取 `chart_style`，逐项核对下方清单。其他图式可按会议和图式查 `typography` 和 `palette`。
4. **按实际栏宽验图，交付可编辑源码**。实验图用 Matplotlib `.py` 或 PGFPlots `.tex` 读取原表，保留数据列与图例的对应关系。缺测值留空，禁止借用参考论文的数值。渲染 PDF 后与参考图并排复核七项，逐项修正差异再交付。架构图交付含独立节点、标签和连接线的 `.drawio` 或 TikZ `.tex`。附运行或编译命令。

### 参考图视觉细节 7 项必核清单

**选定一张同图型参考图，1:1 复刻其形状和全部视觉细节。** 逐项比对 `chart_style` 和原图缩略图。看不清时，按 `figure_id` 在 `data/figures.json` 中查 `preview_path` 打开大图。图型不符就重选，其他样式以原图为准。柱高、点位和曲线走势由自己的数据决定。

| 必核项 | 查询字段 | 对照原图复刻 |
| --- | --- | --- |
| ① 图型与面板布局 | `chart_subtype`、`panel_layout` | 核对图型、面板数量、行列布局、宽高比和间距。 |
| ② 轴框形态 | `frame_style` | 区分四边深黑框、浅灰全框、左下 L 框和极简无框，匹配边线粗细。 |
| ③ 网格方向与线型 | `grid_mode`、`grid_style` | 确认无网格、仅横线或横纵双向，再核对实线、虚线或点划线，以及颜色和粗细。 |
| ④ 图例盒样式与位置 | `legend_style`、`legend_pos` | 区分细框图例盒、无框图例和无图例。核对位置（顶部、图内、右侧或底部）和列数。 |
| ⑤ 数据元素与数值标注 | `bar_edge`、`line_style_mix`、`marker_style`、`value_labels` | 柱状图核对柱宽、间距、细黑描边、扁平填充或斜线纹理。多条折线逐条匹配线宽、线型、点形和空心或实心。数值标签沿用原图的位置、方向和精度，原图没有就不加。 |
| ⑥ 刻度朝向与子图编号 | `tick_direction`、`subcaption_pos` | 核对刻度线朝内、朝外或隐藏，以及 `(a)`、`(b)` 等编号位于面板底部还是顶部。 |
| ⑦ 配色与字体 | `palette`、`primary_font`、`median_size_pt` | 区分背景色与各系列用色，匹配主字体、字号和字重。同一方法跨图用色一致。 |

## 命令速查

| 目的 | 在仓库根目录执行 |
| --- | --- |
| 查看入口和可用子命令 | `uv run python -m pipeline.query --help` |
| 查看来源、图式和方向的全部标识 | `uv run python -m pipeline.query figures --help` |
| 横向对比全部有样本的会议、期刊和归档 | `uv run python -m pipeline.query anatomy` |
| 查 NDSS 的篇幅和章节顺序 | `uv run python -m pipeline.query anatomy --venue ndss --json` |
| 按全部条件定位一张获奖论文的威胁模型图 | `uv run python -m pipeline.query figures --venue ndss --year 2025 --pattern framework --category threat_model --tier best_paper --venue-tier big4 --keyword "Blindfold Guardian" --limit 1 --json` |
| 查看 NDSS 系统架构图的栏型和布局 | `uv run python -m pipeline.query figures --venue ndss --category system_arch --pattern architecture --tier best_paper --limit 3` |
| 查安全四大的折线图，读取 `chart_style` 核对样式 | `uv run python -m pipeline.query figures --pattern data_chart --chart-subtype line --venue-tier big4 --limit 3 --json` |
| 查分组柱状图，核对柱体描边与数值标注 | `uv run python -m pipeline.query figures --pattern data_chart --chart-subtype grouped_bar --venue-tier big4 --limit 3 --json` |
| 查 NDSS 框架图的字体与字号 | `uv run python -m pipeline.query typography --venue ndss --pattern framework --json` |
| 查各来源实验图表的常用字体 | `uv run python -m pipeline.query typography --pattern data_chart` |
| 从获奖框架图中找五色配色方案 | `uv run python -m pipeline.query palette --pattern framework --venue ndss --tier best_paper --colorblind-only --limit 3 --json` |

### 读懂筛选和结果

- `--pattern` 选构图。用 `conceptual` 解释动机，`framework` 画参与方与信任域，`pipeline` 画处理流程，`architecture` 展开组件内部，`sequence` 画交互时序，`taxonomy` 做分类对比，`data_chart` 展示实验结果。
- `--chart-subtype` 按图表子类型筛选。`figures --json` 返回的 `chart_style` 对象包含清单前六项的字段。第七项的配色、主字体与中位字号在同一条记录的顶层。若查询返回 `[]`，先检查本地索引是否含 `chart_style`。找不到同图型参考图时，说明缺口，暂停绘图。
- `--category` 匹配主要和次要研究方向。`--keyword` 可跨题名、作者、图注、标签、来源及中英文分类名搜索。含多个词时用引号包住，所有词都须命中。
- `--tier` 筛选论文分级。`figures` 默认按 `best_paper`、`honorable_mention`、`artifact_certified`、`main_track` 排序，同级优先显示高分图。具体奖名看 `awards`，制品徽章看 `artifact_badges`。可对照[获奖论文清单](../../data/awards_manifest.jsonl)和[奖项覆盖审计记录](../../docs/audits/awards-coverage.md)核实。`--venue-tier` 独立区分 `big4`、`top_journal`、`top_specialized`、`preprint`。质量分和审稿要点由规则生成，不引用为审稿人原话。
- `figures` 与 `palette` 默认各返回至多 5 条，`--limit` 取正整数。前者保留实际提取的颜色，后者默认从四大和细分领域顶会按质量分选出五色齐全的原图，按色值集合去重。显式传入 `--venue` 可查其他来源。保留 `palette` 里的 Hex 颜色顺序及对应论文。
- `typography` 的矢量文字占比以成功分析的图为分母，字体排行按含矢量文字的图计数。单项筛选读取 `font_stats.json`，交叉筛选用 `figures.json` 逐图统计。先取各图的中位字号，再取组内中位数。区分样本中位字号 `median_size_pt` 与建议字号 `recommended_size_pt`。缺少完整字号时返回 `null`。
- `--json` 输出 UTF-8。配图、篇幅和色板返回数组，无匹配时为 `[]`。字体返回对象，无匹配时 `total_figures` 为 0。退出码 0 表示查询成功，1 表示数据错误，2 表示参数错误。失败时从标准错误流读取 `{"error":"…"}`。

## 安全顶会审稿人绘图红线与最佳实践

| 检查项 | 交付前核对 |
| --- | --- |
| **图内零说明文字** | **数据图内严禁解释性长句、结论总结、实验参数段落（如“3,600 个任务……”）、底部脚注和 PPT 或营销风批注箭头。** 即使参考图有批注也不得照搬。实验设定、分母解释和结论解读一律写在论文的 LaTeX `\caption{}` 与正文中。图内只留坐标轴、刻度、简洁图例、数据元素及与参考图一致的少量数值标签。 |
| 栏宽和字号 | 双栏论文先按单栏约 **3.35 in** 试排，以模板实测栏宽为准。成稿中最小标签应 ≥ 7.5 pt，优先用 **8 pt 及以上**。命令行工具将建议中位字号下限设为 8 pt。缩印后逐一检查刻度、下标和图例。 |
| 信任边界 | 用带标签的虚线框区分可信域和不可信域。写清攻击者能控制的输入。每条跨界箭头标注方向、传递内容和验证位置。控制流与数据流使用不同线型或箭头，图例解释其含义。 |
| 实验数据 | 比较离散方法用散点图或柱状图，连续自变量用折线图。坐标轴标明单位，样本数、比例分母和误差线定义写入图注或正文。缺测值留空，真实零值保留。拒绝三维透视柱形和装饰性阴影。 |
| PDF 字体嵌入 | Matplotlib 导出前设置 `plt.rcParams["pdf.fonttype"] = 42`（Type 42，嵌入 TrueType 字体）。检查最终论文 PDF 的字体嵌入状态，并确认图中文字可检索。 |
| 色盲友好配色 | `--colorblind-only` 只检查索引的红绿用色标记。五个代表色可能包含背景灰。优先选用点形、线型或纹理区分系列的参考图，再用灰度打印和色觉模拟检查能否辨认。 |
