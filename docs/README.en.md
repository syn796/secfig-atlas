<p align="center"><img src="./banner.png" alt="SecFig Atlas Banner" width="100%"></p>

<p align="center"><strong>SecFig Atlas</strong> · Explore figures from security papers and turn your own designs and data into editable vector graphics.</p>

<p align="center">
  <a href="https://syn796.github.io/secfig-atlas/"><img src="https://img.shields.io/badge/Live-Demo-087F73?logo=githubpages&amp;logoColor=white" alt="Live Demo"></a>
  <a href="https://huggingface.co/datasets/nysnys/secfig-atlas-assets"><img src="https://img.shields.io/badge/Hugging_Face-Dataset-FFD21E?logo=huggingface&amp;logoColor=FFD21E" alt="Hugging Face Dataset"></a>
  <a href="../data/stats.json"><img src="https://img.shields.io/badge/Figures-4%2C497-315B8A" alt="Figures: 4,497"></a>
  <a href="../data/stats.json"><img src="https://img.shields.io/badge/Venues-12_Top_Security_Venues-315B8A" alt="Venues: 12 Top Security Venues"></a>
  <a href="../LICENSE"><img src="https://img.shields.io/badge/License-MIT-546278" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="https://syn796.github.io/secfig-atlas/"><strong>Figure Gallery</strong></a> &nbsp;·&nbsp;
  <a href="https://syn796.github.io/secfig-atlas/venues.html"><strong>Venue Anatomy</strong></a> &nbsp;·&nbsp;
  <a href="https://syn796.github.io/secfig-atlas/charts.html"><strong>Chart Studio</strong></a> &nbsp;·&nbsp;
  <a href="https://huggingface.co/datasets/nysnys/secfig-atlas-assets"><strong>Hugging Face Dataset</strong></a> &nbsp;·&nbsp;
  <strong>English</strong> / <a href="../README.md">中文</a>
</p>

## Features

### Security figure gallery

[**4,497 figures · 1,605 papers · 12 sources · 2023–2027**](../data/stats.json) from security conferences, journals and the IACR ePrint archive.

- Each card shows its **visual pattern**. The 7 labels are Conceptual, Framework, Pipeline, Architecture, Sequence, Taxonomy and Data Chart.
- Filter by **Best Paper / Spotlight / Poster**. The gallery groups honorable mentions, distinguished artifacts and artifact certifications under Spotlight. Poster covers regular papers.
- Page through the grid with long titles hidden, switch to list view to read titles, or compare two [single-column threat models](https://syn796.github.io/secfig-atlas/?category=threat_model&layout=single_column) side by side.
- Zoom and pan in the full-screen lightbox. Inspect fonts, point sizes and red–green color blindness warnings, then click **Download high-res figure** to save a WebP.

### Blueprint Studio BETA

- Bring a figure into the studio from the lightbox, or **search the full gallery and select multiple references**. Zoom in on the reference on the left, preview your SVG on the right and apply the palette in one click.
- Choose from [8 security diagram templates](../web/templates/blueprints.json), including threat models and protocol sequences. Changes to components, trust boundaries and colors carry across **SVG / Draw.io / LaTeX TikZ / Mermaid** source files.
- Offline templates need no API key. For **optional AI generation**, the browser sends your abstract, settings and metadata from up to 6 references to your chosen provider. The model combines layout, color and typography cues to generate code for the selected format.

### Venue Anatomy

- A separate sample of [**1,776 papers**](../data/venue_anatomy.json) spans **34,705 pages**. Compare total and body pages across venues, then see each section’s estimated length and share of the main text.
- [3,645 gallery figures (81.05%)](../data/font_stats.json) contain PDF vector text with extractable fonts and point sizes. Browse font rankings, common colors and palette combinations.
- Compare line widths and the share of dashed lines by visual pattern across [793,475 PDF vector strokes](../data/style_stats.json).

### Chart Studio & AI Agent Skill

- Paste a CSV, TSV, Markdown or LaTeX `tabular` table. Choose a matching reference from **1,998 experimental charts** to reuse its axes, grid, legend, fonts and palette.
- Preview your data live, download the **SVG** or export **Matplotlib / PGFPlots** code. Try [the grouped bars from SafeFetch, Fig. 9](https://syn796.github.io/secfig-atlas/charts.html?ref=usenix_sec-2024-duta-fig9).
- Give your coding assistant [`skills/secfig-atlas/SKILL.md`](../skills/secfig-atlas/SKILL.md) to look up figures, section lengths, fonts and palettes from the command line. This example finds 3 line charts.

```sh
uv run python -m pipeline.query figures --pattern data_chart --chart-subtype line --limit 3 --json
```

## Screenshots

| [![Gallery filters and figure cards](./screenshots/gallery-overview.png)](./screenshots/gallery-overview.png)<br>**Figure Gallery · Browse by visual pattern** | [![The lightbox showing font sizes and palette for LOKI Figure 2](./screenshots/lightbox-typography.png)](./screenshots/lightbox-typography.png)<br>**Lightbox · Inspect type and color** |
| :---: | :---: |
| [![Stacked bars comparing section lengths across venues](./screenshots/venue-anatomy.png)](./screenshots/venue-anatomy.png)<br>**Venue Anatomy · Compare section lengths** | [![Table input, SVG preview and source tabs in Chart Studio](./screenshots/chart-studio.png)](./screenshots/chart-studio.png)<br>**Chart Studio · Plot a table and export code** |

## Quick start

Use Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
git clone --depth 1 https://github.com/syn796/secfig-atlas.git
cd secfig-atlas
uv run python -m http.server 8000 --bind 127.0.0.1
```

Open the [local gallery](http://127.0.0.1:8000/) and select **EN**. **Auto** mode prefers local images and loads missing ones from Hugging Face or its mirror on demand. You can skip the full image download.

| Task | Run from the repository root |
| --- | --- |
| Download the offline bundle (add `--mirror` to try the mirror first) | `uv run python -m pipeline.assets pull` |
| Validate the index and any local images | `uv run python -m pipeline.validate --allow-remote-assets` |
| Require every image locally | `uv run python -m pipeline.validate` |
| Run unit tests | `uv run pytest` |

<details>
<summary><strong>Collect papers and build a sample index</strong></summary>

This example collects up to three NDSS 2025 papers. Check the source links and [image permissions](./IMAGES_POLICY.md) before extracting figures. The sample index and section statistics go to `.cache/demo/`, leaving the gallery index intact.

```sh
uv run python -m pipeline.collect --venues ndss --years 2025 --limit-per-venue 3 --output .cache/demo/papers.jsonl
uv run python -m pipeline.build_index --input .cache/demo/papers.jsonl --output .cache/demo/data/figures.json --thumbs-dir .cache/demo/assets/thumbs
uv run python -m pipeline.anatomy --input .cache/demo/papers.jsonl --output .cache/demo/data/venue_anatomy.json
uv run python -m pipeline.validate --root .cache/demo
```

</details>

## Repository layout

| Path | Contents |
| --- | --- |
| [`index.html`](../index.html) · [`venues.html`](../venues.html) · [`charts.html`](../charts.html) | Gallery and Blueprint Studio, Venue Anatomy, Chart Studio |
| [`web/`](../web/) | Frontend scripts, styles and blueprint templates |
| [`pipeline/`](../pipeline/) · [`pipeline/validate.py`](../pipeline/validate.py) | Collection, extraction, analysis, search, asset management and validation |
| [`data/`](../data/) · [`data/awards_manifest.jsonl`](../data/awards_manifest.jsonl) | Paper records, figure index, statistics, image source settings and awards manifest |
| [`docs/audits/awards-coverage.md`](./audits/awards-coverage.md) | Award coverage audit |
| [`skills/secfig-atlas/`](../skills/secfig-atlas/) | Search and drawing instructions for coding assistants |
| [`tests/`](../tests/) | Python unit tests |

[Architecture](./ARCHITECTURE.md) · [Contributing](../CONTRIBUTING.md) · [Image policy](./IMAGES_POLICY.md) · [Takedowns and corrections](./IMAGES_POLICY.md#下架与更正流程)

The [MIT License](../LICENSE) covers the code. Third-party figures and captions retain their own terms. Cite the original paper when using a figure.
