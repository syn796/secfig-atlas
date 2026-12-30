# SecFig Atlas 技术架构

[中文首页](../README.md) · [English](README.en.md) · [图片政策](IMAGES_POLICY.md) · [贡献指南](../CONTRIBUTING.md)

Python 管线以论文为输入，以单张配图为检索单位。画廊从静态文件加载索引、WebP 和蓝图模板。在线版另由 Cloudflare Workers 和 D1 提供点赞与热门排行。论文的裁切结果保留为位图参考，工坊从独立的矢量模板生成可编辑源码。两者通过图式、色板和参考图关联。

## 从论文到蓝图

```mermaid
flowchart TB
    A["USENIX Security、NDSS、PoPETs、IACR ePrint"] --> C["多源开放获取采集"]
    B["DBLP 书目与 OpenAlex、Semantic Scholar、arXiv 线索"] --> C
    C --> D["PaperRecord · papers.jsonl"]
    D --> E{"核实版本与获取权限"}
    E -->|待核| F["仅保留书目与原文入口"]
    E -->|通过| G["本地 PDF 缓存"]
    G --> H["PyMuPDF · 前 14 页定位 Figure 1–12，每篇至多选 4 张"]
    H --> I["质量过滤 · 色板提取 · 图式与栏宽标注"]
    I --> J["感知哈希去重 · FigureItem"]
    J --> K["GalleryIndex 与统计 JSON"]
    J --> L["WebP 缩略图与预览图"]
    K --> M{"逐图复核授权、署名和裁切"}
    L --> M
    M -->|待核| N["暂缓发布并排除对应资源"]
    M -->|通过| O["静态蓝图画廊"]
    O -->|参考图与配色| P["Blueprint Studio · 矢量工坊"]
    Q["独立图式模板"] --> P
    P --> R["SVG · Draw.io · TikZ · Mermaid"]
    classDef review fill:#FFF4DE,stroke:#96661B,color:#51360E
    classDef build fill:#EAF2FC,stroke:#315B8A,color:#17395E
    classDef studio fill:#E7F6F3,stroke:#08796C,color:#094F47
    class E,M review
    class C,H,I,J build
    class O,P,R studio
```

图中的两次权限核验由维护者负责。采集器返回的开放链接和脚本生成的 WebP 都是候选材料。发布前按[图片政策](IMAGES_POLICY.md)核对实际版本。每篇最多选取 4 张候选图，其中图表候选最多 2 张。质量筛选和去重后实际入库的配图可能更少。

## 1. 来源路由与断点续采

[`pipeline/collect.py`](../pipeline/collect.py) 从 [`VENUE_CATALOG`](../pipeline/models.py) 读取 `oa`，由 `make_source` 分派请求。`tier` 标识项目中的来源分组，和获取路径分别维护。

| 路径 | 实现 | 输入与输出 |
| --- | --- | --- |
| `native` | [USENIX](../pipeline/sources/usenix.py)、[NDSS](../pipeline/sources/ndss.py)、[PoPETs](../pipeline/sources/popets.py)、[IACR ePrint](../pipeline/sources/iacr.py) | 在官方议程、出版列表或预印本目录中定位论文，按来源补充作者、正文链接和可用的奖项或 Artifact 信息 |
| `green_oa` | [`DBLPOASource`](../pipeline/sources/dblp_oa.py) | 以 `STREAMS` 约束 DBLP 系列与出版物简称，按年份取书目，再查询开放版本。IEEE S&P、ACM CCS、TIFS、TDSC、EuroS&P、ACSAC、RAID 和 AsiaCCS 共用此路径 |

对有 DOI 的记录，解析器可以按 DOI 查询 OpenAlex。还缺 arXiv 标识时，会尝试 Semantic Scholar，再结合作者信息检索 arXiv。标题检索需要比对规范化题名和作者。找到的开放版可能与正式出版版编排不同，须针对实际文件核对图号。

[`BaseSource`](../pipeline/sources/base.py) 复用异步 HTTP 客户端和 `RequestLimiter`，按主机安排请求间隔，对限流和部分临时错误退避重试。`HTMLSource` 将列表解析和详情补全分开。详情抓取失败时，列表中可用的书目仍可写入。没有全文地址的记录也可能计入采集数量。

- 每行一个 UTF-8 `PaperRecord`。`paper_id` 由来源、年份和稳定短标识组成，续采跳过已见 ID。每写入一条就刷新输出。
- 指定 `--years` 时，`--limit-per-venue` 是一个来源跨所选年份的总额，已保存的相应记录占用名额。多年份间分配额度，实际数量受可取得的记录限制。
- 续采会检查已有文件，合并重复记录，处理写入中断造成的不完整末行。其他无效记录会报错。修改了解析规则后，若要重新核对旧记录，可写到另一份 JSONL 比较差异。
- 构建器单独读取 JSONL 时，对同一 `paper_id` 采用首次出现的记录。`--max-papers` 在下载前限制不同论文数，遇到下载失败或零张合格图时不会自动补额。

## 2. 缓存、定位与渲染

[`pipeline/extractor.py`](../pipeline/extractor.py) 在默认目录 `.cache/pdfs/` 按 `<paper_id>.pdf` 查找缓存。命中带 `%PDF-` 文件头的缓存便直接复用，否则才访问 `pdf_url`。下载先写临时文件，检查文件头后替换目标。文件头检查无法验证版本、授权或全文完整性。

`--concurrency` 默认值为 6，限制同时下载的 PDF 数量。下载结果按输入顺序返回，后续逐篇打开文档。单篇下载或解析失败会记录警告并跳过。换用新版本时，应先核对同名缓存或通过 `--cache-dir` 隔离该批次。

| 步骤 | 规则与边界 |
| --- | --- |
| 找图注 | 读取前 14 页的文本行及坐标，识别行首的 `Fig.` 或 `Figure` 编号，合并同一文本块的相邻续行。只考察图号 1 至 12，按候选评分选取，每个图号最多保留一次，PDF 页码从 1 起算 |
| 判断栏位 | 同高度并排图注优先分栏，跨中线的图注或附近图元可以扩大到通栏。以正文、表题和其他图注限定范围 |
| 组装边界 | 先看图注上方，再看下方。合并相邻位图和矢量笔画，补入邻近短标签、坐标轴与图例 |
| 渲染 | 通过 PyMuPDF 按区域渲染 RGB 图像，默认 `--dpi 220`。收紧留白，保存图注与图像占页面宽高的比例 |

没有文本层的扫描稿不会自动 OCR。跨页图、特殊编号、密集子图和离主体较远的图例容易漏检。排查漏图时，先看实际版本的图注位置与文本层，再检查裁片尺寸。提高 DPI 无法补回没有识别到的图注。

## 3. 筛选、标注与去重

[`pipeline/curator.py`](../pipeline/curator.py) 在导出 WebP 前对原始裁片计算以下字段。

| 输出 | 当前计算方式 | 解读 |
| --- | --- | --- |
| `quality_score` | 宽不足 280 px、高不足 160 px、宽高比超出 0.25–5.5、覆盖率低于 0.3%、通道对比度不足或疑似密集正文与表格时给零分并剔除。其余按像素量、对比度、覆盖率打分 | 估计预览可读性，不能据此评价论文质量 |
| `category`、`secondary_categories`、`tags` | 图注关键词权重最高，其次为题名和摘要。宽高比辅助区分横向流程与纵向时序。取一个主类、至多两个次类，无命中时回落到 `system_arch` | 标签来自文本规则。默认类可能包含未识别的其他图式 |
| `column_layout` | 有页面比例时，宽度不超过半页判为单栏。超过半页且高度达到 65% 判为整页，其余为双栏。缺少页面比例时按宽高比估计 | 用于查找近似版式，最终尺寸以投稿模板为准 |
| `palette`、`dominant_hue` | 排除接近纸白和纯黑的像素，用中位切分法量化为最多五色。`ratio` 的分母是保留的前景采样像素数，主色系按同组占比求和 | 最常见的色系可能包含多个相近色值 |
| `colorblind_safe` | 红色与绿色占比都至少为 3% 时为 `false` | 仅提示红绿共用风险，仍需检查文字对比度、线型和灰度打印 |
| `reviewer_notes`、`suggested_tools` | 按主图式选择检查建议和绘图工具，另按宽高比和配色追加提示 | 项目生成的读图提示，与论文同行评审记录无关 |

`FigureDeduplicator` 在单次构建中比较 dHash 和宽高比。两个哈希相差至多 3 位，且宽高比之差不超过两者较小值的 8% 时，保留先出现的图。因此输入顺序会影响重复版本的选择。准备复现实验时应保留输入顺序、论文版本、缓存来源和渲染参数。

## 4. 数据契约与静态产物

[`pipeline/models.py`](../pipeline/models.py) 定义共享模型，[`pipeline/build_index.py`](../pipeline/build_index.py) 负责序列化。以下均为默认路径。

| 路径 | 内容 | 用途 |
| --- | --- | --- |
| `data/papers.jsonl` | `PaperRecord`，含 `paper_url`、可空的 `pdf_url`、`doi`、`oa_source`、摘要及可选学术信息 | 本地输入和来源核验 |
| [`data/awards_manifest.jsonl`](../data/awards_manifest.jsonl) | [奖项采集器](../pipeline/sources/awards.py)生成的获奖论文清单 | 核对奖项及[覆盖范围](audits/awards-coverage.md) |
| `.cache/pdfs/` | 以 `paper_id` 命名的临时 PDF | 仅限本地，禁止托管 |
| `data/figures.json` | `GalleryIndex`，包含版本、UTC 时间、两项目录、总数与 `FigureItem` 列表 | 画廊入口 |
| `data/stats.json` | 按来源、年份、图式、论文分级和来源分级统计的配图数 | 汇总检查 |
| `assets/thumbs/<venue>/<year>/<figure_id>.webp` | 宽度最多 640 px | 小尺寸卡片与高清加载失败时的回退 |
| `assets/thumbs/previews/<venue>/<year>/<figure_id>.webp` | 宽度最多 1600 px，原图较小时不放大 | 详情、对比及需要更高分辨率的卡片 |

`figure_id` 采用 `<paper_id>-fig<图号>`。`FigureItem` 继承与论文记录同名的字段，并加入页码、图号、图注、分类、色板和资源路径。`width`、`height` 是预览图的实际像素尺寸。`doi`、`oa_source` 不会自动作为独立字段进入条目。发布前须用 `paper_id` 回查并确认对外署名完整。

`total_papers` 只计至少有一张保留图的不同论文，`total_figures` 等于 `figures` 的长度。按主类统计时每张图只计一次。按图式检索会匹配次类，因此筛选结果数可以高于同一主类的统计值。

月更显式指定 `--previews-dir assets/thumbs/previews`，两种图片均在图包允许的目录下。独立构建在嵌套目录不存在时默认使用同级 `assets/previews/`，如需打包到 Hugging Face，请同样显式传入上述参数。

两份 JSON 各自通过临时文件替换。一次构建会重写索引，目录中未再引用的旧图片可能仍然存在。自定义输出时，图片路径相对于索引目录、缩略图目录与预览图目录的共同根目录。完整发布前应从干净的站点目录检查索引与实际文件，尤其要检查撤下图片的旧直链。

## 5. 画廊与矢量工坊

[`index.html`](../web/index.html)、[`venues.html`](../web/venues.html) 和 [`charts.html`](../web/charts.html) 的源码都在 `web/` 下。本地预览和 GitHub Pages 都从站点根目录提供这三个页面。首页加载 [`./web/js/app.js`](../web/js/app.js)，浏览器预加载 `./data/figures.json` 并在模块请求时复用。Pages 打包时去除 JSON 的格式化空白，保留所有字段。浏览器按相对路径访问资源，适用于 GitHub Pages 的项目子目录。

- [`references.css`](../web/styles/references.css) 定义「我的参考」页的目录、收藏和最近浏览区域的布局。
- [`search.js`](../web/js/search.js) 规范化中英文文本，按空白拆词并要求全部词命中。多选条件组内取并集、组间取交集，空组不限制结果。研究方向匹配主次分类，每张图只计一次。获奖和 Artifact 徽章是两个独立条件，均勾选时需要同时满足。图式和论文荣誉的计数各自忽略本组限制。排序可选质量、荣誉、年份或图号。
- 多选链接为每个值重复同名参数，如 `?venue=ndss&venue=usenix_sec&year=2025&page=3`。单值链接和旧别名仍然有效。浏览器在索引就绪后恢复并校正页码，更改筛选时回到第一页。`secfig.columns` 记录网格列数偏好，窄屏和列表视图保留原选择。
- [`gallery.js`](../web/js/gallery.js) 渲染卡片、详情和双图对比。收藏以 `figure_id` 保存到浏览器本地，每次增删时读取最新集合，通过 `storage` 事件同步其他标签页。重新载入索引后，只恢复仍然存在的条目。
- 单图分享保留站点子路径，只传 `?fig=<figure_id>`。索引加载完毕后按图号打开详情，关闭时移除该参数。
- 「我的参考」在收藏下方直接显示最近浏览，页内定位地址为 `?saved=1#recent`。[`recent.js`](../web/js/recent.js) 在打开或切换详情时，将最多 30 个去重的图号和时间戳写入本机 `secfig.recent`。旧版图号数组可继续读取，无时间的条目归入「以往记录」。浏览器禁止存储时，仅在当前页保留记录。
- [`hover_preview.js`](../web/js/hover_preview.js) 在鼠标停留 120 毫秒且有放大空间时预加载当前图，节省流量模式下等到 400 毫秒才请求。满 400 毫秒后重新计算位置并展示预览。高清图还未就绪时先展示已加载的缩略图，随后原位替换。移开鼠标会取消待显示的预览。悬停不会写入最近浏览。关闭预览的偏好保存在 `secfig.hover`。
- [`repo_meta.js`](../web/js/repo_meta.js) 优先读取 GitHub 的 `stargazers_count`。会话缓存有效期为一分钟。官方请求失败时，优先使用十分钟内的官方结果，否则查询 Shields 并标注缓存来源。
- 画廊通过 `ResizeObserver` 获取卡片内图片的显示区域，按等比缩放后的实际宽度乘以屏幕像素密度，并为细线和文字预留 25% 的采样余量。需求超过 640 px 且预览图更宽时才选择高清文件。两种尺寸都使用浏览器原生懒加载。单列按索引中的尺寸限制放大并收紧横图留白。
- 顶栏通过 `window.SecFigApp.openStudio` 传入收藏集合，详情页传入当前图。页面按需加载 [`studio.js`](../web/js/studio.js)。模板与配图索引分开加载，因此无论文数据时也可使用已安装的离线模板。
- [模板文件](../web/templates/blueprints.json) 以图式为键。工坊将系统名称、组件、信任边界和颜色替换到各格式源码中。页面按模板和格式在内存中保留手改草稿，换参考图或关闭工坊后仍可继续，刷新或离开页面前请导出。恢复模板后再同步参数。仅 SVG 支持浏览器内实时预览。参考图片不会自动转换成可编辑矢量节点。

<a id="likes"></a>

### 匿名点赞与热门排行

- [浏览器端](../web/js/likes.js)首次点赞时生成随机 UUID，保存为 `secfig.voter`。刷新时通过请求头查询自己已赞的图号。公开统计不携带该凭据，收藏、浏览记录和搜索条件均不传给点赞服务。清除站点数据或更换浏览器后，原有点赞仍计入总数，但不能用新身份撤销。
- [Worker](../worker/likes.mjs) 从 Pages 发布包的 `data/figure-ids.json` 校验图号。D1 只存图号、匿名标识的 SHA-256 摘要和服务器时间。唯一键防止重复计数，重发相同请求不会改变点赞时间。取消时移除对应记录。仅在限流时使用来源 IP，不写入点赞表。匿名限流无法保证每个真人只有一票。
- 心形按钮显示累计赞数。「热门排行」的近 7 天和近 30 天分别统计最近 168 和 720 小时内仍有效的赞，历史总榜统计全部有效赞。先排除所选时段内零赞的图，再统计筛选项并在筛选范围内按赞数降序排名。同票按质量分排序。普通画廊保留零赞图。公开汇总在边缘缓存 5 分钟，写入后清除当前节点的缓存。不同地区的显示可能有延迟。
- GitHub Pages 只发布前端和图号清单。点赞请求失败时回滚按钮，统计不可用时热门排行提供重试入口，画廊仍可浏览。普通本地预览和 fork 默认关闭点赞和排行榜入口。[本地联调与部署](../worker/README.md)

### 可选模型调用

“AI 生成”模式支持 OpenAI、Anthropic、Gemini 和自定义 OpenAI 兼容服务。点击生成时，浏览器直接向所选端点发送摘要、模板参数、提示以及传入工坊的参考图元数据。参考信息包含图注、分类、标签、栏宽、宽高比、色板和读图建议。顶栏入口可能带入全部收藏，详情入口只带入当前图。请求中不附带论文 PDF 或预览图文件。

结果只更新当前格式。使用者应核对可外发范围，在指定渲染器中检查源码和图中陈述。选择记住密钥时，工坊按服务商和端点将密钥明文保存在 `localStorage`，同源脚本可读取。离线模板不调用模型服务。

## 6. 验证与发布

在仓库根目录运行。第一次采集前可省略对缺失索引的检查。

```sh
uv sync --locked --group dev
uv run pytest -q
node --test tests/*.cjs
uv run python -m pipeline.validate --allow-missing-data --allow-remote-assets
```

生成索引后执行严格校验，再从本地 HTTP 服务检查前端。

```sh
uv run python -m pipeline.validate
uv run python -m pipeline.serve
```

[预览服务](../pipeline/serve.py)默认监听 [http://127.0.0.1:8000/](http://127.0.0.1:8000/)，可用 `--bind` 和 `--port` 调整地址和端口。

[校验模块](../pipeline/validate.py)在源码中检查 `web/` 下的三个页面，发布时通过 `--root _site` 检查发布包根目录下的三个页面。两种目录都检查索引结构、配图总数、重复 ID、缩略图和预览图的路径及文件大小。`--allow-remote-assets` 允许本地缺少图包，仍会检查路径和已有文件。

存在 `stats.json` 时，模块按索引中的配图核对论文分级和来源分级的数量。存在蓝图文件时，还会检查图式覆盖和模板字段。空画廊也可能通过。校验不会逐张解码图片或重算 `total_papers`。发布前还要打开图片检查裁切和署名，核对权利依据与统计口径。

| 工作流 | 触发与行为 | 维护注意事项 |
| --- | --- | --- |
| [CI](../.github/workflows/ci.yml) | 推送或提交 PR 时运行 Python、Node.js 测试及 `uv run python -m pipeline.validate --allow-remote-assets` | 必须提供索引，允许缺少本地图片，不检查远程图源是否可用 |
| [Update gallery](../.github/workflows/update-gallery.yml) | 支持手动运行与月度调度。年份留空时使用上一完整年度。书目无变化且已有索引时允许使用远程图包。有新增时重建索引、字体和风格统计，严格校验本地资产并检查旧图是否缺失 | 只有默认分支在配置专用密钥且图包发布验证成功后才提交书目、索引、统计和配置并触发 Pages |
| [GitHub Pages](../.github/workflows/pages.yml) | 从默认分支的目标版本打包，将三个页面复制到 `_site/` 根目录，将 `js/`、`styles/`、`templates/` 复制到 `_site/web/`。`data/`、`assets/`、`docs/` 保留原路径，校验后部署 | 排除 PDF、JSONL、`.cache` 和符号链接。标准缩略图与预览图目录只打包索引引用的文件。仓库中已提交的 JSONL 仍对仓库读者可见 |

默认分支可配置 Actions 密钥 `SECFIG_HF_TOKEN`，仅授予目标数据集写入权限。发布目标由 `data/asset_config.json` 的 `hf_repo_id` 指定。没有密钥或在其他分支手动运行时，工作流将候选索引、统计和图片校验清单保存为 `gallery-review` 附件，保留 7 天。附件排除原始书目、PDF 和图片，站点与 Git 分支不变。推送或校验失败会中止任务。

在获取和展示范围获得确认前，暂停会自动提交或发布相关内容的更新任务。下架时通过单独审核的变更同步移除输入、条目和图片，按[下架流程](IMAGES_POLICY.md#下架与更正流程)检查旧直链，避免后续采集重新引入。
