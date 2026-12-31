# Citation-weighted Metascience Observatory RNG indices

This repository collects citation counts for the papers listed as random-number-generator (RNG) findings by the Metascience Observatory, and recomputes the main indices on the [RNG analytics page](https://metascienceobservatory.org/scaling-forensic-metascience/findings/rng-analytics) with citation weights.

## Sources and attribution

The original findings and the published analytics come from **The Metascience Observatory**:

- [RNG analytics](https://metascienceobservatory.org/scaling-forensic-metascience/findings/rng-analytics) (updated 27 December 2026)
- [Findings data (CSV)](https://metascienceobservatory.org/scaling-forensic-metascience/findings/projects/europepmc-rng/csv)
- [The Metascience Observatory](https://metascienceobservatory.org/)

Citation counts and background paper data come from [OpenAlex](https://openalex.org/). This is an independent analysis and is not an official publication of The Metascience Observatory.

## 中文摘要

网站的发现列表 CSV 共有 568 个不重复 DOI：513 篇“有发现的论文”，51 篇“未披露的生成数据文件”，4 篇“很轻微的问题”。去掉 4 篇很轻微的问题后剩 564 篇；再去掉一篇与已发表 Cell Reports 论文重复的 bioRxiv 预印本，正好是分析页所说的 563 篇已发表发现。这 563 篇都在 OpenAlex 找到了引用数（2026-12-31 下载）。引用数中位数 4，平均数 14.9，最大 295，其中 108 篇引用数为 0。

网站的指数是“每 10,000 篇 PMC 论文中的发现数”。引用加权的做法是：分子改成这些发现论文的引用数之和，分母改成同一组里全部 PMC 论文（2000–2026）的引用数之和，再乘以 10,000。另外算了两种变体：用 ln(1+引用数) 加权，避免少数高引论文主导；以及按发表年份归一化，即引用数除以同年 PMC 论文的平均引用数。

主要结果：按网站原来的算法，中国的发现率约为美国的 5.6 倍。按引用数加权后约为 4.3 倍，按 ln(1+引用数) 加权约为 4.6 倍，按年份归一化后约为 3.2 倍。加权后中国仍然高于美国，但差距缩小。

公式见 [METHODS.md](METHODS.md)。

## Findings count

| Set | Papers |
|---|---:|
| Unique DOIs in the Observatory CSV | 568 |
| Papers with findings | 513 |
| Undisclosed generated data file | 51 |
| Very minor issues | 4 |
| After dropping very minor issues | 564 |
| After dropping the bioRxiv duplicate of the Cell Reports paper | 563 |
| Of those 563, with an OpenAlex citation count | 563 |

Citation counts of the 563 findings: median 4, mean 14.9, maximum 295, and 108 papers with 0 citations.

## China vs United States

Rates are findings per 10,000 PMC papers, using countries from OpenAlex authorships.

| Weighting | China | United States | China / US | 95% interval |
|---|---:|---:|---:|---|
| Site published | 1.63 | 0.29 | 5.62 | |
| Unweighted, recomputed | 1.62 | 0.28 | 5.77 | 4.74–7.19 |
| Citation-weighted | 0.65 | 0.15 | 4.27 | 2.99–6.23 |
| log(1+citations) weighted | 1.10 | 0.24 | 4.55 | 3.65–5.84 |
| Year-normalized citations | 2.52 | 0.79 | 3.21 | 2.25–4.84 |

## What is weighted

- By publication year
- By journal
- By country of any author
- By corresponding-author country (as shares of findings)
- By funding country
- By funder
- By institution
- Seeds and generator languages (as shares of findings), and the seed-42 share by year

Formulas, the denominator method, and the bootstrap are in [METHODS.md](METHODS.md).

## Layout

- `data/findings_citations.csv` — one row per CSV DOI, with citation count, FWCI, countries, institutions, funders, and whether the row is one of the 563 analytics findings.
- `scripts/fetch_findings_openalex.py` — download OpenAlex records for the findings DOIs. Uses the cached file unless `--refresh` is passed.
- `scripts/build_findings_dataset.py` — build `data/findings_citations.csv`.
- `scripts/fetch_funders.py` — funder id, name and country from the public OpenAlex snapshot.
- `scripts/extract_snapshot_pmc.py` — extract PMC works from the public snapshot. Resumable: parts already in `raw/snapshot_pmc/` are skipped.
- `scripts/fetch_api_citation_histograms.py` — exact live citation histograms for denominator groups. Resumable.
- `scripts/analyze_citation_weighted.py` — weighted indices, intervals, tables and charts.
- `scripts/make_x_figure.py` — create the simple Chinese and English comparison figures for general readers (`figures/x_simple_zh.png`, `figures/x_simple_en.png`). Requires a CJK font such as Noto Sans CJK SC, or set `CJK_FONT` to a font file.
- `scripts/reproduce.sh` — run the steps above in order.
- `results/` — one CSV per index, plus `summary.json`.
- `figures/` — PNG charts comparing the site rate with the weighted rates.
- `raw/` — source CSV, saved pages, OpenAlex responses, histograms.

## Reproduce

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
PY=.venv/bin/python bash scripts/reproduce.sh
```

The snapshot extract is about 780 MB and is used only for the estimated year-normalized denominators and the EU funding-country denominator. Citation denominators come from the live API histograms already stored in `raw/api_histograms/`.

The repository includes the smaller raw inputs needed to reproduce the analysis, including the cached citation data collected on 31 December 2026. Email addresses of individual paper authors have been removed from the cached OpenAlex records; this does not change the dataset or the results.

A fresh clone does not include `raw/snapshot_pmc/` (about 780 MB). The reproduction script downloads and extracts it from the public OpenAlex snapshot, which takes some time and disk space. The extraction is resumable and skips parts already written. The public snapshot changes over time, so a newly extracted snapshot may differ slightly from the one used here for the estimated year-normalized denominators and the EU funding-country denominator.

To rebuild only the dataset, results, and figures once the snapshot extract exists:

```bash
.venv/bin/python scripts/build_findings_dataset.py
.venv/bin/python scripts/analyze_citation_weighted.py
```

The collection scripts contact the OpenAlex API without an email address by default. To include a contact email, set `OPENALEX_MAILTO` before running them.

## Caveats

- Country assignment uses OpenAlex authorship countries, which differ slightly from the site's full-text affiliation countries.
- Year-normalized denominators for groups other than a single year are estimated from the October 2026 snapshot and scaled to live yearly citation totals. The scaling is usually within a few percent, and worse for some small countries.
- The European Union funding-country denominator is estimated from the snapshot, because the API country code misses many EU programmes.
- Seed and language labels are parsed from the finding text and do not match the site's labels exactly. Seed 42 is close (268 here vs 267 on the site).
- A few journal denominators differ from the site, notably The EMBO Journal, JCI Insight and bioRxiv.
- Intervals resample the findings only and treat the denominator as fixed.

## License

- **Code:** [MIT License](LICENSE).
- **Data and figures created for this analysis:** [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/), to the extent that we hold rights in them. Please credit this repository and acknowledge The Metascience Observatory as the source of the findings.
- **Original source material:** The findings list, saved pages, and other material from The Metascience Observatory remain subject to their original terms and are not relicensed here. OpenAlex data is made available by [OpenAlex](https://openalex.org/) under CC0.
