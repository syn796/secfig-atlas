# SecFig Atlas · Security research figures

[![2023–2027](https://img.shields.io/badge/years-2023%E2%80%932027-315B8A)](../data/stats.json)
[![12 sources](https://img.shields.io/badge/sources-12-315B8A)](#sources-and-coverage)
[![1,605 papers](https://img.shields.io/badge/papers-1%2C605-08796C)](../data/stats.json)
[![4,497 figures](https://img.shields.io/badge/figures-4%2C497-08796C)](../data/stats.json)
[![Hugging Face dataset](https://img.shields.io/badge/Hugging_Face-Dataset-FFD21E?logo=huggingface)](https://huggingface.co/datasets/nysnys/secfig-atlas-assets)

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-315B8A)](../pyproject.toml)
[![uv](https://img.shields.io/badge/uv-locked-635595)](../uv.lock)
[![7 visual patterns](https://img.shields.io/badge/visual_patterns-7-08796C)](../pipeline/models.py)
[![Code license MIT](https://img.shields.io/badge/code-MIT-49566A)](../LICENSE)

[简体中文](../README.md) · **English**　|　[Quick start](#quick-start) · [Tiers](#venue-and-paper-tiers) · [Patterns](#visual-patterns-and-security-research-areas) · [Charts](#experimental-data-studio) · [AI Agent Skill](#ai-agent-skill) · [Blueprint Studio](#blueprint-studio) · [Collection](#collect-and-build) · [Image rights](IMAGES_POLICY.md)

SecFig Atlas catalogs [**4,497 high-quality figures from 1,605 papers**](../data/stats.json) spanning **2023–2027**. The gallery covers [all 12 sources](#sources-and-coverage), including leading security conferences, journals and the IACR ePrint preprint archive.

Award-winning papers at the Big 4 security conferences account for **577 figures**, with 419 in the Best / Distinguished Paper tier and 158 in the [Honorable Mention tier](#venue-and-paper-tiers) (including Distinguished Artifact awards). Another **618 figures** fall in the artifact-certified tier. The gallery includes **1,998 experimental and evaluation charts**, of which 236 come from those award-winning papers.

| [Figure gallery](#quick-start) | NDSS 2026 Best Paper · [LOKI](https://www.ndss-symposium.org/ndss-paper/loki-proactively-discovering-online-scams-by-mining-toxic-search-queries/), Fig. 2 |
| :---: | :---: |
| [![Gallery with filters for visual patterns, paper honors and venue tiers](screenshots/gallery-overview.png)](screenshots/gallery-overview.png) | [![LOKI preview with font sizes, reviewer notes and a five-color palette](screenshots/lightbox-typography.png)](screenshots/lightbox-typography.png) |
| Filter by seven visual patterns, paper honors and venue tiers. Select two figures to compare them side by side. | [PDF typography analysis](../data/font_stats.json) covered all 4,497 figures (100%). Atlas extracted exact typefaces and font sizes in points (pt) from vector text in **3,645 figures (81.05%)**. |
| **[Venue Anatomy](#venue-anatomy)** | **[Chart Studio](#experimental-data-studio)** |
| [![Stacked bars comparing section lengths across sources](screenshots/venue-anatomy.png)](screenshots/venue-anatomy.png) | [![CSV table, five-color reference palette, SVG line chart and Matplotlib and PGFPlots source tabs](screenshots/chart-studio.png)](screenshots/chart-studio.png) |
| Venue Anatomy separately analyzed [**1,776 papers totaling 34,705 pages**](../data/venue_anatomy.json) across all 12 sources. Compare section lengths in pages or as a share of the body. | The earlier screenshot shows [SafeFetch](https://www.usenix.org/conference/usenixsecurity24/presentation/duta), Fig. 9, selected as a reference. Use it for grouped bars. For coverage curves, choose a line chart. |

When drafting a threat model, compare two single-column figures and trace each arrow that crosses a trust boundary. Open the details to check the original caption, font sizes and red/green color warnings. Then use Blueprint Studio to sketch where your own system checks permissions.

## Quick start

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.12 or later. You can browse the gallery and use the local templates without collecting papers or entering an API key.

<a name="preview-the-gallery-without-downloading-the-92-mib-image-bundle"></a>

### Preview the gallery with on-demand images

```sh
git clone --depth 1 https://github.com/syn796/secfig-atlas.git
cd secfig-atlas
uv run python -m http.server 8000 --bind 127.0.0.1
```

Open the [local gallery](http://127.0.0.1:8000/) and select **EN**. The default **Auto** mode loads figures on demand from the [Hugging Face dataset](https://huggingface.co/datasets/nysnys/secfig-atlas-assets) or the mirror at `hf-mirror.com` when the local bundle is absent. Search for [LOKI](http://127.0.0.1:8000/?q=LOKI&paper_tier=best_paper), open Figure 2 and scroll down the details panel to see its typography and palette. Press `Ctrl+C` to stop the server.

Remote previews and the download command below use `hf_repo_id` in `data/asset_config.json`. If that field is blank, the gallery uses local images only.

### Download the full offline bundle for frequent use or AI agents

The full image set for the current index contains **8,994 WebP files (about 285.5 MiB)**, one thumbnail and one preview per figure. All 8,994 files and the offline archive bundle are fully synced on [Hugging Face](https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/manifest.json) with direct CDN and mirror support.

Run this once from the repository root. Use a second terminal if the server is already running.

```sh
uv run python -m pipeline.assets pull --mirror
```

The command tries `hf-mirror.com` first, verifies the bundle’s SHA-256 checksum and extracts the images to `assets/thumbs/`. Refresh the gallery in **Auto** mode to browse [single-column threat models](http://127.0.0.1:8000/?category=threat_model&layout=single_column) from local files, even offline. You can skip the download if you only query metadata with `pipeline.query`.

### Sync images and deploy to GitHub Pages

Maintainers with the full local bundle should [check image permissions](IMAGES_POLICY.md) and sign in to Hugging Face before validating the files and publishing them to the public dataset.

```sh
uv run python scripts/validate_data.py
uv run python -m pipeline.assets push
```

After the upload succeeds, commit the updated `data/asset_config.json` and gallery index to Git. Keep the image bundle in the dataset.

To run the CI check without a local bundle, use `uv run python scripts/validate_data.py --allow-remote-assets`. It validates paths and existing files and counts missing files without contacting the remote host. Before the first collection, use `--allow-missing-data` to skip a missing `data/figures.json` and try **Blueprint Studio**.

The [GitHub Pages workflow](../.github/workflows/pages.yml) publishes `index.html`, `venues.html`, `charts.html` and the public files in `web/`, `data/` and `docs/`. When `assets/` is absent, the gallery uses the same configuration to load remote images. If local images are available, the workflow publishes only the thumbnails and previews listed in the index. It excludes original PDFs, caches and raw JSONL files. Keep private records outside the published directories.

## Venue and paper tiers

The **venue tier** (`venue_tier`) groups sources into the Big 4 security conferences, top journals, specialized conferences and open preprints. The **paper tier** (`paper_tier`) records honors and artifact certification. Combine the filters to find [experimental charts from gold-tier papers at the Big 4](http://127.0.0.1:8000/?venue_tier=big4&paper_tier=best_paper&visual_pattern=data_chart).

| Gallery label | Criteria in this collection | Figures |
| --- | --- | ---: |
| Gold | Best Paper or Distinguished Paper | 419 |
| Silver (`honorable_mention`) | Honorable Mention (52 figures) or Distinguished Artifact (106 figures) | 158 |
| Teal | Artifact certification without a gold or silver distinction | 618 |
| Main track | No recorded award or artifact badge | 3,302 |

Each figure counts toward one tier. Award-winning papers retain their individual artifact badges, including **Available**, **Functional** and **Reproduced**.

## Experimental Data Studio

Paste a CSV, TSV or Markdown table into the [local chart studio](http://127.0.0.1:8000/charts.html) (`charts.html`). Include a header row, labels or x values in the first column and numbers in the remaining columns.

You can also paste LaTeX tables directly from a paper. If the source contains multiple `tabular*` environments, use **LaTeX table** to choose one. The studio recognizes multiline `\shortstack` headers and compound values. For `6/12 (50.00%)`, it plots the percentage in parentheses.

Choose a line chart, grouped bars, stacked bars, a CDF, a heatmap or a scatter plot. Open **Styles from papers** to browse figures from top conferences. With **Match current type** on by default, the studio shows references of the same chart subtype. One click reproduces the reference chart’s axis frame, gridlines, legend style and placement, bar outlines or line styles, value labels, colors and primary font. Switching references keeps your data intact.

You can also open a chart of the same subtype in the gallery and select **Open in Chart Studio**. Try the [grouped bars from SafeFetch, Fig. 9](http://127.0.0.1:8000/charts.html?ref=usenix_sec-2024-duta-fig9). Check the left and bottom axes, the thin border around the legend at the top and the vertical labels inside the bars against the original. Preview the result at single- or double-column width, then download an SVG or export Matplotlib or PGFPlots source.

## AI Agent Skill

Give your agent [`skills/secfig-atlas/SKILL.md`](../skills/secfig-atlas/SKILL.md) to query figures, section lengths, fonts and palettes offline with `uv run python -m pipeline.query`. These commands find the two LOKI figures and report typography statistics for pipeline diagrams at NDSS.

```sh
uv run python -m pipeline.query figures --venue ndss --tier best_paper --keyword LOKI --json
uv run python -m pipeline.query typography --venue ndss --pattern pipeline
```

## Visual patterns and security research areas

The **visual pattern** (`visual_pattern`) describes how a figure presents information. The **security research area** (`category`) describes what the paper studies. Use either filter on its own or combine them to find, for example, [evaluation charts in LLM and AI security papers](http://127.0.0.1:8000/?category=llm_ai_sec&visual_pattern=data_chart).

Each figure has one of **7 visual patterns** defined in the [shared data model](../pipeline/models.py).

| Visual pattern | Identifier | What the figure shows |
| --- | --- | --- |
| Conceptual | `conceptual` | Assumptions or principles behind different approaches, shown side by side |
| Framework | `framework` | The whole system, its participants and their trust boundaries |
| Pipeline | `pipeline` | Inputs, outputs and branches at each stage |
| Architecture | `architecture` | Modules, interfaces and layers inside a component |
| Sequence | `sequence` | The order of messages and state changes across participants |
| Taxonomy | `taxonomy` | How categories overlap, relate or differ in a tree or matrix |
| Data Chart | `data_chart` | Experimental data and evaluation results in line, bar, scatter or heatmap form |

The **Security domain** filter covers 8 research areas. Each figure has one primary area and up to two secondary areas (`secondary_categories`). The filter matches both. Statistics by area count each figure only under its primary area.

| Security research area | Identifier | What to look for |
| --- | --- | --- |
| Threat Model & Trust Boundary | `threat_model` | Who controls the inputs? Which components are trusted? |
| Attack Flow & Exploit Chain | `attack_flow` | How does the diagram distinguish preconditions from outcomes? Where can a defense intervene? |
| System & Defense Architecture | `system_arch` | Can you distinguish data flow from control flow? Which component enforces policy? |
| Protocol & Crypto Sequence | `protocol_seq` | Who sends each message? How does the figure distinguish local computation from communication? |
| Analysis & Fuzzing Pipeline | `analysis_pipeline` | What enters and leaves each stage? Which stage receives feedback? |
| LLM & AI Security | `llm_ai_sec` | Where does external content enter the context? Who approves the actions a model proposes? |
| Hardware & Side-Channel | `hardware_sidechannel` | Which signals are observable? How are internal states and time scales represented? |
| Empirical & Measurement | `empirical_measurement` | How was the sample selected? Do the groups still share a denominator after filtering? |

Search by title, author, caption, tag or the Chinese or English name of a visual pattern or research area. Every space-separated term must match. Select two figures to compare them side by side. **References** stores saved figure IDs in the current browser. The quality score and reviewer notes are rule-based reading aids.

## Venue Anatomy

Select **Venue Anatomy** in the gallery header or open the [local page](http://127.0.0.1:8000/venues.html) (`venues.html`). This standalone page compares total and body page counts across venues. Switch between estimated pages per section and each section’s share of the body. Select a venue to see how often sections appear, which order they follow and how sample papers divide their pages.

After [collecting paper records](#collect-and-build), run this command from the repository root to generate or refresh the report.

```sh
uv run python -m pipeline.anatomy
```

The command reads `data/papers.jsonl`, deduplicates records by paper ID, reuses cached PDFs and downloads missing copies as needed. Add `--no-download` to use only cached PDFs. The report counts only papers it can parse, so the sample size may differ from the gallery’s. Reload the page once the command writes `data/venue_anatomy.json`. Include this JSON file in the revision you deploy.

## Sources and coverage

The table lists sources by [figure count](../data/stats.json), totaling 4,497 figures. The years represented within **2023–2027** vary by source.

| Source | Figures | Catalog tier | `--venues` identifier | Collection route |
| --- | ---: | --- | --- | --- |
| USENIX Security | 975 | Big 4 | `usenix_sec` | `native` |
| NDSS | 643 | Big 4 | `ndss` | `native` |
| ACM CCS | 630 | Big 4 | `acm_ccs` | `green_oa` |
| IEEE S&P (Oakland) | 507 | Big 4 | `ieee_sp` | `green_oa` |
| PoPETs / PETS | 459 | Privacy Top | `popets` | `native` |
| IACR ePrint | 230 | Crypto OA | `iacr_eprint` | `native` |
| IEEE TIFS | 218 | Top Journal | `ieee_tifs` | `green_oa` |
| IEEE TDSC | 212 | Top Journal | `ieee_tdsc` | `green_oa` |
| ACSAC | 200 | Top Conf | `acsac` | `green_oa` |
| IEEE EuroS&P | 175 | Top Conf | `eurosp` | `green_oa` |
| ACM AsiaCCS | 130 | Top Conf | `asiaccs` | `green_oa` |
| RAID | 118 | Top Conf | `raid` | `green_oa` |

- **Official listings** (`native`) provide bibliographic records and candidate full-text links from the venue or archive.
- **Open-version discovery** (`green_oa`) starts with DBLP records and looks for copies through OpenAlex, Semantic Scholar or arXiv. Keep only the citation if no lawful open version can be verified.

These labels describe the retrieval route. Permission to display each figure requires a separate check. Collect only lawfully open versions. Preserve the authors, title, venue, year, figure number, source URL and assigned DOI. Neither the repository nor the site hosts original PDFs.

## Collect and build

**1. Collect a small sample.** If you already maintain a gallery, try this in a separate working copy. Collection can update an existing JSONL file, and building replaces the index. Run the following in a second terminal to collect up to three papers per source.

```sh
uv run python -m pipeline.collect --venues usenix_sec,ndss --years 2025 --limit-per-venue 3 --output data/papers.jsonl
```

**2. Verify the open versions before extracting figures.** Check titles, authors, `paper_url`, `pdf_url` and `oa_source` in `data/papers.jsonl`. Use only records cleared for processing. The build limit applies to the first six distinct paper IDs in the file.

```sh
uv run python -m pipeline.build_index --input data/papers.jsonl --max-papers 6 --concurrency 2 --dpi 220
uv run python scripts/validate_data.py
```

The extractor uses PyMuPDF to look for Figures 1–12 in the first 14 pages of each PDF and selects up to four figures per paper. After filtering and deduplication, the builder writes thumbnails and previews to `assets/` and the index and statistics to `data/`. `total_papers` counts only papers with at least one retained figure. Before publishing, [review attribution and reuse rights](IMAGES_POLICY.md) for every figure.

**3. Expand the sample.** This example covers the four major security conferences. Each source has a limit of ten papers across all five years combined, including records already in the file. Repeated runs skip known `paper_id` values. With no year specified, collection defaults to the current year, except for IACR ePrint, which uses recent submissions.

```sh
uv run python -m pipeline.collect --venues usenix_sec,ndss,ieee_sp,acm_ccs --years 2023,2024,2025,2026,2027 --limit-per-venue 10 --output data/papers.jsonl
uv run python -m pipeline.collect --help
uv run python -m pipeline.build_index --help
```

Review the new records, then rerun the build without `--max-papers 6` to process the full input. `--concurrency` controls simultaneous PDF downloads and `--dpi` sets rendering resolution. See the [architecture guide](ARCHITECTURE.md) for extraction rules and troubleshooting.

> **Before enabling automated updates**, arrange a rights review before any public release. The [update workflow](../.github/workflows/update-gallery.yml) can commit metadata and images and trigger deployment on the default branch. Its technical checks do not verify permissions or attribution.

## Blueprint Studio

1. **Choose a reference.** Select **Open in Blueprint Studio** in a figure's detail view, or open the studio from the header to browse saved references. You can also start with an empty gallery.
2. **Describe your system.** Under **Templates**, select **Threat model**. Rename the system to “Data access service” and edit the components and trust boundary. Select **Apply** to use a reference palette. Export to Draw.io to reposition nodes.
3. **Inspect and export.** SVG has a live preview. Copy the source or download `.svg`, `.drawio`, `.tex` or `.mmd`. Editing the source creates a separate draft for that format. Save your edits before choosing **Use template** to resume syncing with the fields.

In the optional **Generate** mode, choose a blueprint, provider and model. Enter your API key and an abstract you have permission to share. Select a format and start generation. The browser sends the abstract, diagram settings and reference metadata directly to the provider and updates only that format. Opening the studio from the header can include all saved references. Open it from a figure's detail view to include only that figure.

Local templates require no model calls. **Remember key on this device** stores the key in plain text in `localStorage`. Leave it unchecked on shared devices.

## Contributing and copyright

[Recommend a figure, add a source or improve a blueprint](../CONTRIBUTING.md). The [MIT License](../LICENSE) covers project code. Third-party figures and captions retain their own terms. Cite the original paper when referencing a figure.

[Image policy](IMAGES_POLICY.md) · [Request a takedown or correction](mailto:shaoyinan2023@bupt.edu.cn?subject=%5BSecFig%20Atlas%5D%20Takedown%20%2F%20Correction&body=Atlas%20URL%20or%20figure_id%3A%20%0D%0APaper%20or%20DOI%2C%20figure%20number%3A%20%0D%0AMy%20role%3A%20%0D%0ARequested%20action%20and%20reason%3A%20%0D%0AReply%20address%20(if%20different)%3A%20)
