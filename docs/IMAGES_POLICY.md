# 图片版权与学术合规政策

[中文首页](../README.md) · [English](README.en.md) · [投稿指南](../CONTRIBUTING.md)

**[一键申请下架或更正图片 · Request a takedown](mailto:shaoyinan2023@bupt.edu.cn?subject=%5BSecFig%20Atlas%5D%20Takedown%20%2F%20Correction&body=Atlas%20URL%20or%20figure_id%3A%20%0D%0APaper%20or%20DOI%2C%20figure%20number%3A%20%0D%0AMy%20role%3A%20%0D%0ARequested%20action%20and%20reason%3A%20%0D%0AReply%20address%20(if%20different)%3A%20)**

链接会打开预填邮件。填写画廊链接或图号、你与作品的关系以及需要处理的内容，确认后发送即可。无需 GitHub 账号。也可直接致信 `shaoyinan2023@bupt.edu.cn`，主题注明 `[SecFig Atlas] Takedown`。

**For rights holders** · [Open a prefilled email](mailto:shaoyinan2023@bupt.edu.cn?subject=%5BSecFig%20Atlas%5D%20Takedown%20%2F%20Correction&body=Atlas%20URL%20or%20figure_id%3A%20%0D%0APaper%20or%20DOI%2C%20figure%20number%3A%20%0D%0AMy%20role%3A%20%0D%0ARequested%20action%20and%20reason%3A%20%0D%0AReply%20address%20(if%20different)%3A%20). Identify the figure by URL or paper and figure number, explain your role and tell us what to remove or correct. Send the message to request a manual review. Please keep private documents out of public issues.

## 权利范围

SecFig Atlas 仅采集合法开放获取的论文版本。**仓库和站点均不托管原始 PDF。** 论文、插图、图注、照片及图内第三方素材的权利归各自权利人。裁切、缩放或转成 WebP 后，预览图仍须遵守原作品的许可条件。

[MIT License](../LICENSE) 适用于项目贡献者有权许可的代码和随附文档。它不授予第三方论文配图的再使用权。依赖项适用各自的许可证。例如，打包或部署含 PyMuPDF 的提图服务前，应核对 [PyMuPDF 的 AGPL 和商业许可选项](https://pymupdf.readthedocs.io/en/latest/about.html)。

## 采集与发布分别审核

| 环节 | 必须核对 | 无法确认时 |
| --- | --- | --- |
| 记录书目 | 原作者、题名、出版来源、年份、DOI 或稳定落地页 | 标记待核，避免把同名预印本当作正式版 |
| 获取全文 | 文件来自有权公开该版本的出版方、作者或存档服务，站点允许相应获取方式 | 只保留可用的书目链接，不下载、不使用旧缓存 |
| 提取配图 | 核对具体版本的图号、页码、图注、版权行、引用来源及处理权限 | 停止处理有疑问的内容 |
| 公开展示 | 许可或书面授权覆盖该图、图注、所做变更及公开分发，署名在发布页面可见 | 不提交图片或图注，暂不加入公开图集 |

### 如何核实来源

- **官方出版页**。从会议或期刊页面定位论文正文，检查版权页与图注。区分论文、海报、幻灯片和补充材料。同一会议的不同年份、同一论文中的不同图片都可能有不同条款。
- **作者公开版与预印本**。核对版本号、作者顺序、题名和发布日期。记录实际裁图版本的链接。正式版有 DOI 时一并保留。按该版本的许可判断能否复用。举例说，[arXiv 允许作者选择多种许可](https://info.arxiv.org/help/license/index.html)，其中授予平台分发权的许可并未普遍授权读者转载。
- **书目与发现服务**。DBLP 用于定位出版记录。OpenAlex、Semantic Scholar 提供的开放链接还需回到原站核验。目录中的 `native`、`green_oa` 只用于选择采集路径，`oa_source` 记录线索来源。`unknown` 不足以支持下载。
- **获取方式**。遵守来源站点的使用条款、自动访问规则、速率限制和禁运期。遇到登录、付费、验证码或访问拒绝时停止该路径。不得使用机构订阅下载件、未经授权的镜像、私有共享链接或包含凭据的地址充当开放版。

### 如何判断能否展示

公开可读的 PDF 只解决获取问题。项目要求逐图确认展示依据。教学、非营利、低分辨率或已标出处都不能单独作为放行理由。

| 看到的说明 | 项目处理方式 |
| --- | --- |
| 明确适用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 按要求保留创作者和指定署名、版权与许可声明、作品链接、许可链接及修改说明，保留原有修改记录。不得暗示作者为项目背书 |
| 有相同方式共享、非商业或禁止演绎等条件 | 分别核对发布渠道、允许的改动和适用许可。无法确认裁切、改绘或传播是否符合时，先取得明确授权 |
| 图注含有 “Reproduced from” 或另列权利人 | 追溯被引用的作品，单独核对图中素材。可参考 [Creative Commons 对第三方权利的说明](https://wiki.creativecommons.org/Considerations_for_licensors_and_licensees/Licensees) |
| 权利人单独授权 | 私下保存授权范围、适用版本、期限和署名要求。若仅允许站内展示，不将文件放进公开可复制的仓库 |
| 没有复用条款或不同版本声明冲突 | 保留原文入口，暂缓发布。作者投稿也需确认其有权授权该图 |

## 署名和学术引用

每张对外展示的图都要能从详情页查回原作。**必须保留原作者及顺序、论文题名、会议或期刊全名、年份、原图号、PDF 页码、论文链接和已分配的 DOI**。预印本注明存档服务、标识和实际使用的版本。确无 DOI 时写明未分配并给出稳定链接，不得以检索失败代替“无 DOI”。另列图作者、权利人或指定引文时，照原声明保留。

可按以下格式在图旁或直接可达的署名页标注。尖括号内为待核实内容。

> 图源　〈完整作者列表〉，《〈论文题名〉》，〈会议、期刊或存档服务〉，〈年份〉，Figure 〈图号〉，PDF 第〈页码〉页。
>
> 原文　〈论文链接〉 · DOI 〈https://doi.org/…〉 · 所用版本 〈版本及链接〉
>
> 权利　〈版权行及指定署名〉 · 〈许可名称和链接或授权范围〉 · 处理 〈裁去页边、缩放、转为 WebP 等〉

若正式版 Figure 2 在预印本中对应 Figure 3，引用时写清两者的对应关系。不能沿用正式版页码给预印本裁图定位。裁切须保留图例、单位、子图编号、边界说明和权利标识。不得通过删减图例、改色或移动箭头改变论文学术含义。

[数据模型](../pipeline/models.py) 中 `PaperRecord` 可保存 `doi`，`FigureItem` 没有独立的 DOI 和许可字段。默认详情页中的会议简称和“论文原文”链接可能不足以满足署名要求。发布者应按 `paper_id` 回查书目，为有 DOI 的记录保留可解析的 DOI 链接，并在对外页面逐条检查署名及必需声明。页面无法承载所需信息时，暂缓发布。

在组会、论文或课程中使用配图时，请针对自己的用途核对许可并直接引用原作。使用工坊的 AI 生成功能前，还应确认摘要、图注和参考信息可向指定服务商披露。顶栏进入工坊时可能带入全部收藏。涉及未公开研究或保密评审材料时，请使用本地模板并遵守相应保密要求。

## 文件与发布检查

1. 将审核依据与 `paper_id`、`figure_id`、来源版本、许可链接、核验日期和处理结论关联保存。授权邮件、私人联系方式等只在必要范围内留存，不上传到仓库。
2. 原始 PDF 仅在获准的本地处理期间缓存，默认路径为 `.cache/pdfs/`。使用完毕后按授权期限清理。禁止提交 PDF、整页扫描件、可还原全文的分片、缓存压缩包或带有私密路径的索引。
3. 逐条检查 `figures.json` 中的作者、链接、图注及两种 WebP。确保外链为可公开访问的来源，移除本地路径和临时签名参数。自动筛图、图式标签、奖项和 Artifact 徽章都不提供版权证明。
4. 仅发布审核通过的静态文件。Git 忽略规则不负责过滤站点构建目录、Release 或 CI 附件。检查实际发布包，排除旧预览图、原始 JSONL、PDF 与缓存。

**自动发布的审核责任。** [更新工作流](../.github/workflows/update-gallery.yml) 在默认分支配置 `SECFIG_HF_TOKEN` 后会将图包发布到指定的 Hugging Face 数据集，验证后向 Git 提交书目、索引、统计和图源配置并触发部署。其他重建结果仅将候选索引、统计和图片校验清单作为 `gallery-review` 附件保存 7 天。附件中仍有作者、链接和图注，启用前须核对分发范围。[Pages 打包流程](../.github/workflows/pages.yml) 会排除 JSONL，但仓库读者仍可访问提交过的内容。现有工作流不核验许可。维护者应在启用前安排获取与公开展示的审核，无法保证审核时暂停自动更新。不得把授权邮件或其他非公开记录放在 `docs/` 等发布目录。

## 下架与更正流程

**权利人或代理人**可[一键发起邮件申请](mailto:shaoyinan2023@bupt.edu.cn?subject=%5BSecFig%20Atlas%5D%20Takedown%20%2F%20Correction&body=Atlas%20URL%20or%20figure_id%3A%20%0D%0APaper%20or%20DOI%2C%20figure%20number%3A%20%0D%0AMy%20role%3A%20%0D%0ARequested%20action%20and%20reason%3A%20%0D%0AReply%20address%20(if%20different)%3A%20)。有仓库访问权限且适合公开说明时，也可[填写预置 GitHub Issue](https://github.com/syn796/secfig-atlas/issues/new?title=%5BTakedown%5D%20Figure%20removal%20or%20correction&body=Atlas%20URL%20or%20figure_id%3A%20%0APaper%20or%20DOI%2C%20figure%20number%3A%20%0AMy%20role%3A%20%0ARequested%20action%20and%20reason%3A%20%0A%0APlease%20omit%20private%20information%20and%20attachments.)。链接打开申请草稿，由提交人确认发送，维护者人工处理。

- 给出画廊 URL、`figure_id` 或论文 DOI 与图号。整篇涉及多张图时，说明范围即可。
- 简述你是作者、出版方、图中素材权利人还是授权代理人，说明希望下架、修正署名、替换版本或移除外链的原因。可附公开权属说明链接。
- 请使用可接收回复的邮箱。无需上传原始 PDF、身份证件或合同。请勿在 Issue 中公开私人联系方式、证明材料或争议图片。

**维护者处理顺序**

1. 确认收到请求，按论文、图号与文件路径定位所有相关版本。可定位且存在权利争议时，先暂停展示相关图片，必要时私下补充核验。
2. 暂停可能引回争议图片的更新任务。自动更新遇到旧图 ID 消失会停止提交，因此下架需单独处理。排除相关输入，核对同图异名和重复版本，清理对应缓存、缩略图与预览图，重建索引及统计并单独审核变更。仅删除 `pdf_url` 仍可能命中本地 PDF 缓存。
3. 重新部署，检查详情页、索引和两种图片的直链。检查维护者可控制的发布附件、旧构建与缓存，必要时联系托管方处理历史副本。独立分叉及第三方缓存可能仍需分别处理。
4. 告知申请人处理结果与范围。保留防止再次收录所必需的标识和处理记录，后续构建前复核。仅在争议解决且满足发布条件后恢复。对结果有异议可在原邮件中补充材料。

项目处理渠道独立于平台的正式投诉程序。涉及 GitHub 托管内容时，权利人也可直接查阅 [GitHub DMCA 下架政策与提交通道](https://docs.github.com/en/site-policy/content-removal-policies/dmca-takedown-policy)。
