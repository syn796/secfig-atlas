# 参与 SecFig Atlas

[中文首页](README.md) · [English](docs/README.en.md) · [技术架构](docs/ARCHITECTURE.md) · [图片政策](docs/IMAGES_POLICY.md)

推荐一张图只需提供可核验的出处和读图理由。改进采集器或模板时，请附上维护者能重复执行的检查步骤。版权方需要下架或更正时，请[直接提交申请](mailto:shaoyinan2023@bupt.edu.cn?subject=%5BSecFig%20Atlas%5D%20Takedown%20%2F%20Correction&body=Atlas%20URL%20or%20figure_id%3A%20%0D%0APaper%20or%20DOI%2C%20figure%20number%3A%20%0D%0AMy%20role%3A%20%0D%0ARequested%20action%20and%20reason%3A%20%0D%0AReply%20address%20(if%20different)%3A%20)。

## 推荐论文配图

先用 DOI、题名或作者检索已有条目，再[填写配图推荐 Issue](https://github.com/syn796/secfig-atlas/issues/new?title=%5BFigure%5D%20&body=Title%20%2F%20authors%3A%0AVenue%20%2F%20year%3A%0ADOI%20%2F%20paper%20URL%3A%0AOpen%20version%20and%20license%3A%0AFigure%20number%20%2F%20PDF%20page%3A%0ACategory%3A%0ADesign%20note%3A%0A)。若没有仓库访问权限，可将下面的信息发至 [项目作者邮箱](mailto:shaoyinan2023@bupt.edu.cn?subject=%5BSecFig%20Atlas%5D%20Figure%20suggestion)。

| 提供的信息 | 填写要点 |
| --- | --- |
| 原作 | 论文题名、按原顺序排列的作者、会议或期刊、年份、官方落地页、已分配的 DOI |
| 开放版本 | 实际阅读版本的稳定链接、版本号、图像许可或授权依据。无法确认时说明待核 |
| 图的位置 | Figure 编号、PDF 页码（从 1 起）、涉及的子图。若预印本与正式版图号不同，分别列出 |
| 推荐理由 | 选一个[主图式](README.md#八大安全图式)，写清图中解决了哪个表达问题。可补充栏宽、次图式和相关 Artifact 链接 |

例如，推荐威胁模型图时，可以写“图中把客户端和服务端分置于虚线两侧。三条跨界请求都经过同一个策略节点，缩到单栏仍能看清箭头方向”。这比只写“配色好看”更方便读者判断是否值得参考。

自动提图扫描前 14 页的 Figure 1–12，每篇最多选取 4 张候选图，其中图表候选最多 2 张。超出范围的推荐请注明位置，供维护者人工评估。**请只提交链接和说明，不要上传论文 PDF、整页截图或未经授权的裁图。** 权利不明时可推荐书目，等授权核实后再展示图片。

## 准备开发环境

在独立工作副本的仓库根目录执行。项目要求 Python 3.12 及以上，使用 [uv](https://docs.astral.sh/uv/getting-started/installation/) 管理解释器、依赖和命令。

```sh
uv python install 3.12
uv sync --locked --group dev
uv run pytest -q
uv run python -m pipeline.validate --allow-missing-data --allow-remote-assets
node --test tests/test_charts_studio.cjs tests/test_studio_and_stars.cjs
```

前端测试需要 Node.js 22.12+。默认读取 `tests/fixtures/tables/` 下的自制表格，测试 Matplotlib 导出时由 uv 准备 matplotlib 和 numpy。可以设置 `SECFIG_TABLES` 指向外部原表目录，对 tab2.tex 至 tab6.tex 运行相同检查。

首次采集前可以缺少 `data/figures.json`。若索引已经存在，`--allow-missing-data` 仍会检查它。需要新增依赖时请随改动说明用途，并同步提交 `pyproject.toml` 与 `uv.lock`。仅改文档或模板无需调整依赖。

## 新增会议或期刊采集器

### 选择采集路径

先在 [`pipeline/models.py`](pipeline/models.py) 检查 `VenueId` 与 `VENUE_CATALOG`。新增来源须同时登记稳定标识、`name`、`short`、`tier` 和 `oa`。同步更新 [`web/js/app.js`](web/js/app.js) 中缺少索引时使用的来源名称，以及中英文 README 的目录表。

| 来源情形 | 实现位置 | 接入方式 |
| --- | --- | --- |
| 官方列表和论文详情页 | [`pipeline/sources/usenix.py`](pipeline/sources/usenix.py) | 继承 `HTMLSource`，设置 `venue` 并实现 `list_url(year)`、`parse_list(html, year)`、`parse_detail(html, paper)` |
| 独立存档或自定义分页 | [`pipeline/sources/iacr.py`](pipeline/sources/iacr.py) | 继承 `BaseSource`，实现异步迭代器 `collect(year, limit=None)`，逐条产出 `PaperRecord` |
| DBLP 书目与开放版本检索 | [`pipeline/sources/dblp_oa.py`](pipeline/sources/dblp_oa.py) | 将 `oa` 设为 `green_oa`，在 `STREAMS` 添加系列标识和实际出版物简称，核查是否混入同系列研讨会 |

`native` 采集器还要在 [`pipeline/collect.py`](pipeline/collect.py) 中导入并加入 `NATIVE_SOURCES`。`make_source` 会把 `green_oa` 来源分派给 `DBLPOASource`。新增来源可以先通过 `--venues` 显式选用。若要改变默认范围，请在 PR 中说明对定期采集量和访问频率的影响。

### 实现与验证

1. 使用 [`self.record(year, slug, ...)`](pipeline/sources/base.py) 构造记录。选用跨次运行稳定、可作文件名的短标识。同一篇论文换页次后应保持 `paper_id` 不变。
2. 分清论文落地页 `paper_url` 与开放全文 `pdf_url`。核实原作者顺序、年份、DOI 及实际版本。无法确认合法开放版本时，让 `pdf_url` 留空，并按实际情况填写 `oa_source`。不要把幻灯片或附件当作正文。
3. 复用 `get_text`、`get_json` 和共享限流器。官方站点链接可用 `official_url` 核对域名。自定义分页须处理 `skip_ids` 和 `limit`，已跳过的条目不应占用本轮新增名额。
4. 参考 [采集测试](tests/test_sources.py)，使用最小化的自制 HTML、JSON 或 XML 和 `httpx.MockTransport`。覆盖正常记录、空作者、同名论文、无开放版本、错误域名、重复 ID、分页、限流和断点续采。提图回归测试可用 [临时合成 PDF](tests/test_pipeline.py)，勿提交真实论文。

```sh
uv run pytest -q tests/test_sources.py
uv run python -m pipeline.collect --help
```

确认站点允许自动访问后，可用小样本对照官方目录。将下例的 `usenix_sec` 换成新标识，输出文件与正式清单分开。重复运行同一命令，检查已有记录不会被重复追加。

```sh
uv run python -m pipeline.collect --venues usenix_sec --years 2025 --limit-per-venue 2 --output .cache/source-check.jsonl
```

## 贡献 Draw.io 或 TikZ 蓝图

[`web/templates/blueprints.json`](web/templates/blueprints.json) 按 `DiagramCategory` 存放模板，当前每个图式对应一个对象。可以先在 Issue 中提供原创的 `.drawio` 或 `.tex` 源文件、图式标识、目标栏宽和设计说明。若要为同一图式增加并列版本，先说明工坊应如何选择版本，避免在 JSON 中写入重复键。

以 `threat_model` 为例。先画出可信域、边界外的调用方及策略检查点，再沿每条跨界线核对方向。换掉示例系统名后，图仍应能准确表达这些关系。

| 字段 | 合并到工坊时的要求 |
| --- | --- |
| `zh`、`en`、`desc`、`notes` | 中英文名称、描述和具体读图建议。建议写明应核对的边界、消息方向或测量分母 |
| `system`、`components`、`boundary` | 系统名、非空组件列表、边界名。默认名称彼此可区分，并在各格式源码中保持一致 |
| `palette` | 非空的 `#RRGGBB` 数组。用线型、形状或标签补充颜色含义 |
| `drawio_xml` | 使用未压缩的 `mxfile`、`mxGraphModel` 和原生 `mxCell`。为节点和边设置唯一 ID，连线绑定起点与终点，文本能独立修改 |
| `tikz` | 提供可独立编译的完整 LaTeX 文档，声明用到的 TikZ 库与颜色。保留 `\usepackage{tikz}`，便于工坊在中文参数下加入 `ctex`。用 HTML 色值时去掉 `#` |
| `svg`、`mermaid` | 提供含 `viewBox` 的独立 SVG 和可解析的 Mermaid 源码。四种格式的角色、边界和连线语义应一致 |

[工坊](web/js/studio.js) 从原始源码中查找默认名称和颜色并一次替换。不要自行引入模板变量语法。若只修改某个格式，保留其余可用源码，并确认改名和换色仍对各格式生效。不得把论文原图作为背景嵌入、描摹后冒充原创，或依赖远程素材、脚本和外部命令。

### 验收模板

```sh
uv run python -m pipeline.validate --allow-missing-data --allow-remote-assets
uv run python -m http.server 8000 --bind 127.0.0.1
```

1. 打开[本地工坊所在页面](http://127.0.0.1:8000/)，选择目标图式，替换较长的中英文组件名，测试换色和恢复模板。查看 SVG 预览，确认缩小后没有文字遮挡或箭头丢失。
2. 下载 `.drawio`，在 Draw.io 中移动一个节点，确认连线跟随、文字仍可编辑。用本地 TeX 编辑器编译 `.tex`，报告所用引擎、库和字体。中文示例可用支持 `ctex` 的 XeLaTeX 环境。
3. 在相应渲染器中检查 Mermaid，并比较四种格式的节点和箭头。结构校验不能代替渲染检查。请注明实际验证过的格式及未验证项。

## 提交 Pull Request

- 说明改动解决的问题，附关联 Issue、来源依据或模板设计说明。涉及数据时分别列出采集论文数、保留论文数和保留图数。
- 写明执行过的命令与结果。运行全量测试。提交画廊数据时还要执行严格校验。

```sh
uv run pytest -q
node --test tests/test_charts_studio.cjs tests/test_studio_and_stars.cjs
uv run python -m pipeline.validate --allow-remote-assets
# 提交画廊数据时，另用本地完整图包执行严格校验
uv run python -m pipeline.validate
```

- 确认提交内容不含 PDF、缓存、密钥、授权邮件或未核准的图片。向公开仓库提交 JSONL 前，逐项核对其中的摘要、链接和其他字段能否公开。
- 说明自有代码的许可及第三方材料的来源。项目代码按 [MIT](LICENSE) 接收贡献。涉及图片的变更依照[图片版权与学术合规政策](docs/IMAGES_POLICY.md)逐图复核。
