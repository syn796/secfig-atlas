<p align="center"><img src="./banner.png" alt="SecFig Atlas Banner" width="100%"></p>

<p align="center"><strong>SecFig Atlas</strong> · Explore figures from security papers and turn your own designs and data into editable vector graphics.</p>

<p align="center">
  <a href="https://syn796.github.io/secfig-atlas/"><img src="https://img.shields.io/badge/Live-Demo-087F73?logo=githubpages&amp;logoColor=white" alt="Live Demo"></a>
  <a href="https://huggingface.co/datasets/nysnys/secfig-atlas-assets"><img src="https://img.shields.io/badge/Hugging_Face-Dataset-FFD21E?logo=huggingface&amp;logoColor=FFD21E" alt="Hugging Face Dataset"></a>
  <a href="../data/stats.json"><img src="https://img.shields.io/badge/Figures-4%2C497-315B8A" alt="Figures: 4,497"></a>
  <a href="../data/stats.json"><img src="https://img.shields.io/badge/Venues-12_Top_Security_Venues-315B8A" alt="Venues: 12 Top Security Venues"></a>
  <a href="../LICENSE"><img src="https://img.shields.io/badge/Code_License-MIT-546278" alt="Code License: MIT"></a>
  <a href="./IMAGES_POLICY.md"><img src="https://img.shields.io/badge/Figures-See_Image_Policy-087F73" alt="Figures: See Image Policy"></a>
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

[**4,497 figures · 1,605 papers · 12 sources · 2023–2027**](../data/stats.json) · [View coverage by venue](#coverage)

- Browse [**7 visual patterns**](#patterns), from trust boundary diagrams to curves showing false positive rates.
- Select multiple venues, years, domains, venue tiers, honors, visual patterns, column layouts or colors. All figures appear by default. A figure must match at least one choice in each active group. Click × to remove a tag. Click **Clear** or uncheck the last item to remove that group's restriction.
- Filter by **Paper awards / Mentions & artifacts / No record**. The second group includes honorable mentions, runners-up, artifact awards and badges. These labels describe the available metadata. Open a figure to see the original awards and badges.
- Let the grid fit the screen or choose **1–5 columns**. The browser remembers your choice and reduces the column count on narrow screens. The URL keeps your filters and page number. Switch to list view to read titles or compare two [single-column threat models](https://syn796.github.io/secfig-atlas/?category=threat_model&layout=single_column) side by side.
- The gallery chooses thumbnails or high-resolution previews based on the displayed image size and screen pixel density. In one column, the image area adapts to the figure's aspect ratio. If the preview fails to load, the thumbnail remains available.
- Hover over a thumbnail for 0.4 seconds to see a larger preview when space permits. Move away, scroll or press Esc to dismiss it. Use **Hover preview** in the toolbar to turn this off.
- Open a figure and click **Share** to copy a direct link with just the figure ID.
- When likes are enabled, click the heart on a card or in the lightbox to like a figure. Click again to undo. The **Popular** tab shows figures with at least one like in the selected period. Filter the [7-day](https://syn796.github.io/secfig-atlas/?sort=hot7), [30-day](https://syn796.github.io/secfig-atlas/?sort=hot30) and [all-time](https://syn796.github.io/secfig-atlas/?sort=likes) rankings by venue, year or domain. Each anonymous identity can like a figure once. Clearing site data removes your identity. [How likes work](ARCHITECTURE.md#likes)
- **References** shows recently viewed figures by date below your saved figures. Search by paper, venue or figure number, save a figure, remove individual visits or clear history. This browser keeps only the IDs and opening times of the 30 most recent figures. Hovering adds no entries.
- Zoom and pan in the full-screen lightbox. Inspect fonts, point sizes and red–green color blindness warnings, then click **Download high-res figure** to save a WebP.

### Blueprint Studio BETA

- Bring a figure into the studio from the lightbox, or **search the full gallery and select multiple references**. Zoom in on the reference on the left, preview your SVG on the right and apply the palette in one click.
- Choose from [8 security diagram templates](../web/templates/blueprints.json), including threat models and protocol sequences. Changes to components, trust boundaries and colors carry across **SVG / Draw.io / LaTeX TikZ / Mermaid** source files.
- Offline templates need no API key. For **optional AI generation**, the browser sends your abstract, settings and metadata from up to 6 references to your chosen provider. The model combines layout, color and typography cues to generate code for the selected format.

### Venue Anatomy

- Compare total and body page counts across venues in a separate sample of [**1,776 papers**](../data/venue_anatomy.json). See each section’s estimated length and share of the main text.
- Explore common fonts, colors and palettes. Compare stroke widths and the share of dashed lines by visual pattern. [View dataset-wide findings](#measurements)

### Chart Studio & AI Agent Skill

- Paste a CSV, TSV, Markdown or LaTeX `tabular` table. Choose a matching reference from **1,998 experimental charts** to reuse its axes, grid, legend, fonts and palette.
- In cumulative CDF mode, values marked with `%` are percentages. Unmarked values in each column use the 0–100 scale if its header specifies a percentage unit such as `CDF (%)` or any unmarked value in it exceeds 1. Otherwise they use the 0–1 scale. A condition such as `Loss=1%` does not specify a unit. Write small percentages explicitly, e.g. `0.5%`.
- Preview your data live, download the **SVG** or export **Matplotlib / PGFPlots** code. Try [the grouped bars from SafeFetch, Fig. 9](https://syn796.github.io/secfig-atlas/charts.html?ref=usenix_sec-2024-duta-fig9).
- Give your coding assistant [`skills/secfig-atlas/SKILL.md`](../skills/secfig-atlas/SKILL.md) to look up figures, section lengths, fonts and palettes from the command line. This example finds 3 line charts.

```sh
uv run python -m pipeline.query figures --pattern data_chart --chart-subtype line --limit 3 --json
```

## Screenshots

<table>
  <tr>
    <td align="center" colspan="2">
      <a href="./screenshots/gallery-overview.png"><img src="./screenshots/gallery-overview.png" alt="Gallery filters and figure cards" width="100%"></a><br>
      <strong>Figure Gallery · Browse by visual pattern</strong>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="./screenshots/lightbox-typography.png"><img src="./screenshots/lightbox-typography.png" alt="Fonts, point sizes and color palette for Fuzzilicon Figure 2" width="100%"></a><br>
      <strong>Lightbox · Inspect typography and color</strong>
    </td>
    <td align="center" width="50%">
      <a href="./screenshots/blueprint-studio.png"><img src="./screenshots/blueprint-studio.png" alt="Blueprint Studio showing selected references, a paper figure and an editable SVG draft" width="100%"></a><br>
      <strong>Blueprint Studio · Compare your draft with selected references</strong>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="./screenshots/venue-anatomy.png"><img src="./screenshots/venue-anatomy.png" alt="Stacked bars comparing the share of text devoted to each section across venues" width="100%"></a><br>
      <strong>Venue Anatomy · Compare section lengths</strong>
    </td>
    <td align="center" width="50%">
      <a href="./screenshots/chart-studio.png"><img src="./screenshots/chart-studio.png" alt="Tabular data, a grouped bar chart and source code tabs in Chart Studio" width="100%"></a><br>
      <strong>Chart Studio · Plot a table and export code</strong>
    </td>
  </tr>
</table>

## Quick start

Use Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
git clone --depth 1 https://github.com/syn796/secfig-atlas.git
cd secfig-atlas
uv run python -m pipeline.serve
```

The local preview runs at <http://127.0.0.1:8000/> by default. Select **EN** to switch to English. **Auto** mode prefers local images and loads missing ones from Hugging Face or its mirror on demand. You can skip the full image download.

| Task | Run from the repository root |
| --- | --- |
| Download the offline bundle (add `--mirror` to try the mirror first) | `uv run python -m pipeline.assets pull` |
| Validate the index and any local images | `uv run python -m pipeline.validate --allow-remote-assets` |
| Require every image locally | `uv run python -m pipeline.validate` |
| Run Python tests | `uv run pytest` |
| Run front-end and likes tests (Node.js 24+) | `node --test tests/*.cjs` |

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

<a name="coverage"></a>

## 📊 Coverage Across 12 Top Security Venues & Journals

| Venue / Journal | Type | Years | Papers | Figures | Figures from award-winning papers | Median Total Pages |
| --- | --- | :---: | ---: | ---: | ---: | ---: |
| [USENIX Security](https://syn796.github.io/secfig-atlas/?venue=usenix_sec) | Conference | 2023–2026 | 362 | 975 | 90 | 19 |
| [NDSS](https://syn796.github.io/secfig-atlas/?venue=ndss) | Conference | 2023–2026 | 217 | 643 | 71 | 18 |
| [ACM CCS](https://syn796.github.io/secfig-atlas/?venue=acm_ccs) | Conference | 2023–2026 | 222 | 630 | 170 | 18 |
| [IEEE S&P](https://syn796.github.io/secfig-atlas/?venue=ieee_sp) | Conference | 2023–2027 | 180 | 507 | 88 | 19 |
| [PoPETs / PETS](https://syn796.github.io/secfig-atlas/?venue=popets) | Journal / symposium | 2023–2026 | 175 | 459 | 0 | 19 |
| [IACR ePrint](https://syn796.github.io/secfig-atlas/?venue=iacr_eprint) | Preprint archive | 2024–2026 | 107 | 230 | 0 | 21 |
| [IEEE TIFS](https://syn796.github.io/secfig-atlas/?venue=ieee_tifs) | Journal | 2024–2026 | 68 | 218 | 0 | 14 |
| [IEEE TDSC](https://syn796.github.io/secfig-atlas/?venue=ieee_tdsc) | Journal | 2024–2026 | 65 | 212 | 0 | 16 |
| [ACSAC](https://syn796.github.io/secfig-atlas/?venue=acsac) | Conference | 2024–2026 | 61 | 200 | 0 | 16 |
| [IEEE EuroS&P](https://syn796.github.io/secfig-atlas/?venue=eurosp) | Conference | 2024–2026 | 58 | 175 | 0 | 19 |
| [ACM AsiaCCS](https://syn796.github.io/secfig-atlas/?venue=asiaccs) | Conference | 2024–2026 | 43 | 130 | 0 | 16 |
| [RAID](https://syn796.github.io/secfig-atlas/?venue=raid) | Conference | 2024–2026 | 47 | 118 | 0 | 17 |
| **Total** | — | **2023–2027** | **1,605** | **4,497** | **419** | — |

**Papers** counts distinct `paper_id` values in the [gallery index](../data/figures.json). [Figures from award-winning papers](https://syn796.github.io/secfig-atlas/?paper_tier=best_paper) counts figures with `paper_tier == 'best_paper'`, including both Best and Distinguished Papers. [Venue Anatomy](../data/venue_anatomy.json) reports page medians by source only, using a separate sample of 1,776 papers.

<a name="patterns"></a>

## 🧭 Visual patterns and award-winning papers at the four major security conferences

| Visual pattern | Figures (share) | Typical section and use |
| :--- | ---: | :--- |
| [`conceptual`](https://syn796.github.io/secfig-atlas/?visual_pattern=conceptual) | 551 (12.25%) | **Introduction** · Compare authorization decisions for the same request under different trust assumptions. |
| [`framework`](https://syn796.github.io/secfig-atlas/?visual_pattern=framework) | 699 (15.54%) | **Threat model** · Identify parties, protected assets and data flows across trust boundaries. |
| [`pipeline`](https://syn796.github.io/secfig-atlas/?visual_pattern=pipeline) | 574 (12.76%) | **Methods** · Trace raw logs to alerts, showing filters and intermediate results. |
| [`architecture`](https://syn796.github.io/secfig-atlas/?visual_pattern=architecture) | 529 (11.76%) | **Implementation** · Map calls and data flows between the policy engine and the enforcement point. |
| [`sequence`](https://syn796.github.io/secfig-atlas/?visual_pattern=sequence) | 108 (2.40%) | **Protocol design** · Show the order of messages between a requester, an issuer and a verifier. |
| [`taxonomy`](https://syn796.github.io/secfig-atlas/?visual_pattern=taxonomy) | 38 (0.85%) | **Related work** · Compare defenses in a matrix of threat assumptions and protection goals. |
| [`data_chart`](https://syn796.github.io/secfig-atlas/?visual_pattern=data_chart) | 1,998 (44.43%) | **Evaluation** · Plot the tradeoff between detection and false positive rates on an ROC curve. |

<details><summary><strong>🏆 Eight figures from award-winning papers</strong></summary>

<table>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.usenix.org/conference/usenixsecurity24/presentation/kondracki"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/usenix_sec/2024/usenix_sec-2024-kondracki-fig1.webp" alt="WASABO components for staging web applications and testing fingerprinting tools" width="100%"></a><br>
      <a href="https://www.usenix.org/conference/usenixsecurity24/presentation/kondracki" title="Smudged Fingerprints: Characterizing and Improving the Performance of Web Application Fingerprinting"><strong>USENIX Security 2024 · Fig. 1</strong></a><br>
      Architecture · Kondracki &amp; Nikiforakis
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.usenix.org/conference/usenixsecurity24/presentation/chen-yihao"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/usenix_sec/2024/usenix_sec-2024-chen-yihao-fig9.webp" alt="Heat maps and network plots comparing anomalous and legitimate route changes" width="100%"></a><br>
      <a href="https://www.usenix.org/conference/usenixsecurity24/presentation/chen-yihao" title="Learning with Semantics: Towards a Semantics-Aware Routing Anomaly Detection System"><strong>USENIX Security 2024 · Fig. 9</strong></a><br>
      Data Chart · Chen et al.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://arxiv.org/pdf/2505.03555"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ieee_sp/2025/ieee_sp-2025-YaoS25-fig1.webp" alt="A short program, its control-flow graph and a minimum path cover" width="100%"></a><br>
      <a href="https://arxiv.org/pdf/2505.03555" title="Empc: Effective Path Prioritization for Symbolic Execution with Path Cover"><strong>IEEE S&amp;P 2025 · Fig. 1</strong></a><br>
      Conceptual · Yao &amp; She
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://arxiv.org/pdf/2308.15259"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ieee_sp/2024/ieee_sp-2024-WunderKEGB24-fig7.webp" alt="Stacked bars showing agreement with positive and negative usability statements" width="100%"></a><br>
      <a href="https://arxiv.org/pdf/2308.15259" title="Shedding Light on CVSS Scoring Inconsistencies: A User-Centric Study on Evaluating Widespread Security Vulnerabilities"><strong>IEEE S&amp;P 2024 · Fig. 7</strong></a><br>
      Data Chart · Wunder et al.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://arxiv.org/pdf/2411.07441.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/acm_ccs/2025/acm_ccs-2025-NayakW0KF25-fig2.webp" alt="Categories of deceptive interface patterns and examples of each" width="100%"></a><br>
      <a href="https://arxiv.org/pdf/2411.07441.pdf" title="Automatically Detecting Online Deceptive Patterns"><strong>ACM CCS 2025 · Fig. 2</strong></a><br>
      Taxonomy · Nayak et al.
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://opencryptology.org/2024/418.pdf"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/acm_ccs/2024/acm_ccs-2024-TasSZMKBN24-fig1.webp" alt="The sequence of messages between a server, a client and a smart contract" width="100%"></a><br>
      <a href="https://opencryptology.org/2024/418.pdf" title="Atomic and Fair Data Exchange via Blockchain"><strong>ACM CCS 2024 · Fig. 1</strong></a><br>
      Sequence · Tas et al.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.ndss-symposium.org/ndss-paper/safesplit-a-novel-defense-against-client-side-backdoor-attacks-in-split-learning/"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ndss/2025/ndss-2025-safesplit-a-novel-defense-against-client-side-backdoor-attacks-in-split-learning-fig2.webp" alt="Client devices and a central server in the SafeSplit learning model" width="100%"></a><br>
      <a href="https://www.ndss-symposium.org/ndss-paper/safesplit-a-novel-defense-against-client-side-backdoor-attacks-in-split-learning/" title="SafeSplit: A Novel Defense Against Client-Side Backdoor Attacks in Split Learning"><strong>NDSS 2025 · Fig. 2</strong></a><br>
      Framework · Rieger et al.
    </td>
    <td align="center" width="50%" valign="bottom">
      <a href="https://www.ndss-symposium.org/ndss-paper/loki-proactively-discovering-online-scams-by-mining-toxic-search-queries/"><img src="https://huggingface.co/datasets/nysnys/secfig-atlas-assets/resolve/main/assets/thumbs/ndss/2026/ndss-2026-loki-proactively-discovering-online-scams-by-mining-toxic-search-queries-fig1.webp" alt="How LOKI filters search queries and classifies websites" width="100%"></a><br>
      <a href="https://www.ndss-symposium.org/ndss-paper/loki-proactively-discovering-online-scams-by-mining-toxic-search-queries/" title="LOKI: Proactively Discovering Online Scam Websites by Mining Toxic Search Queries"><strong>NDSS 2026 · Fig. 1</strong></a><br>
      Pipeline · Paudel &amp; Stringhini
    </td>
  </tr>
</table>

These WebP thumbnails are cropped and resized from the linked papers. The original authors and publishers retain their rights. Cite the source paper and check the [image policy](./IMAGES_POLICY.md) before reuse.

</details>

<a name="measurements"></a>

## 🔬 Empirical Security Figure Style Benchmarks (Dataset-Wide Findings)

| Benchmark | Distribution and context |
| :--- | :--- |
| [**Typography**](../data/font_stats.json) · **81.05%** of figures (3,645/4,497) contain embedded PDF vector text. Taking one median font size per figure gives a median of **6.25 pt** (IQR **5.25–7.54 pt**). | Most common primary fonts among figures with vector text<br>Times / Nimbus Roman · 1,058 (**29.03%**)<br>Helvetica / Arial · 711 (**19.51%**)<br>DejaVu / Matplotlib Sans · 621 (**17.04%**) |
| [**Color Palettes & Accessibility**](../data/style_stats.json) · Neutral tones dominated 3,140 figures (**69.82%**). **91.75%** (4,126/4,497) passed the [red–green colorblindness check](../data/figures.json). It flags palettes in which red and green each account for at least 3%. | Most frequent pairs and their representative colors<br>Academic Blue + Neutral Gray · 857 (**19.06%**)<br>`#D9E7FB` `#EAEAEA`<br>Crimson Red + Neutral Gray · 698 (**15.52%**)<br>`#F7CDCC` `#EFEFEF` |
| [**Vector Stroke Widths & Dashed Styles**](../data/style_stats.json) · Across **793,475 PDF vector strokes** in 3,410 figures, the median width was **0.30 pt** (IQR **0.17–0.44 pt**). | **86.49%** of strokes (686,312) were thinner than 0.6 pt. Dashed strokes accounted for **3.03%** of all strokes and appeared in **44.19%** of figures with vector strokes. |
| [**Caption Length**](../data/figures.json) · The 4,497 captions had a median length of **16 words** (IQR **7–33 words**, mean **24.85**). | [**Paper Page Budget**](../data/venue_anatomy.json) · For the 1,776 papers, mean body length was **14.25 pages**. Mean shares of body text by character count were **21.47%** for evaluation, **12.05%** for introductions and **11.38%** for design and methodology. |

Caption counts exclude the figure label and number. After Unicode NFKC normalization, English words with internal hyphens or apostrophes count as one word. Body length and section shares use the rounded venue averages weighted by each venue’s paper count.

## Acknowledgements

We thank [Top-Conf Figure Gallery](https://github.com/qwdwqfwq/topconf-paper-figure-gallery) for inspiring our approach to browsing and filtering research figures.

SecFig Atlas focuses on cybersecurity research. We developed the code independently, compiled our own paper and figure index, and built tools for analyzing paper structure, measuring figure styles, and creating editable graphics.

## License and Copyright

The [MIT License](../LICENSE) covers the project's code and original documentation.

Figures, captions, and other third-party materials belong to their respective rights holders and remain subject to the license terms of the original works. Before reusing or adapting any of these materials, check the applicable license and credit the source.

[Technical architecture](./ARCHITECTURE.md) · [Contributing](../CONTRIBUTING.md) · [Image copyright and usage policy](./IMAGES_POLICY.md) · [Request a takedown or correction](./IMAGES_POLICY.md#下架与更正流程)
