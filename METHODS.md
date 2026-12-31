# Methods and formulas

Citation-weighted versions of the main indices on the Metascience Observatory RNG analytics page
(https://metascienceobservatory.org/scaling-forensic-metascience/findings/rng-analytics, updated 27 December 2026).

## Which papers count as findings

The public findings CSV has 568 unique DOIs:

- 513 papers with findings
- 51 papers with an undisclosed generated data file
- 4 very minor issues

The analytics page reports 563 published findings. The reconciliation is:

568 − 4 very minor issues = 564, then drop the bioRxiv preprint `10.1101/2024.05.23.595581`, which is the same paper as the published Cell Reports article `10.1016/j.celrep.2025.116672`. That leaves 563.

All 563 have an OpenAlex `cited_by_count`. Citations were taken from the live OpenAlex API on 31 December 2026 (UTC fetch time 2026-12-31T17:25:34Z). Where the site CSV already listed a citation count, it matched OpenAlex.

## The site index

The site reports a rate per 10,000 papers:

\[
r_g = 10{,}000 \times \frac{F_g}{N_g}
\]

where \(F_g\) is the number of findings in group \(g\), and \(N_g\) is the number of papers in that group in the denominator. The denominator is OpenAlex works that have a PubMed Central id and were published in 2000–2026. A paper can belong to more than one country, because countries come from author affiliations.

## Citation-weighted rate

Each paper is given a weight \(w_i\). The weighted rate is

\[
r_g^{(w)} = 10{,}000 \times \frac{\sum_{i \in \text{findings in } g} w_i}{\sum_{j \in \text{PMC papers in } g} w_j}
\]

The numerator uses the 563 findings. The denominator uses all PMC papers in the same group, weighted the same way. Four weights are reported:

| Name | Weight \(w_i\) |
|---|---|
| `count` | 1. This is the site's own unweighted index. |
| `cites` | the paper's citation count \(c_i\) |
| `log` | \(\ln(1 + c_i)\), which stops a few highly cited papers from dominating |
| `yearnorm` | \(c_i / \bar{c}_{y(i)}\), citations divided by the mean citation count of PMC papers published in the same year |

Within a single publication year, the year-normalized rate equals the citation-weighted rate, because every paper in that year is divided by the same mean.

## Denominators

Citation sums for the denominators come from the live OpenAlex API, not from the public snapshot. The snapshot (manifest date 2026-10-14) is older: its citation counts are lower, and it is missing many 2026 PMC papers.

For each denominator group, the exact distribution of `cited_by_count` was downloaded with `group_by=cited_by_count`. That grouping returns only the 200 most common citation values, so each request was limited to a window of 200 citation values (0–199, 200–399, and so on). Papers with more than 1,999 citations were downloaded one by one. From the histogram:

\[
\sum_j 1,\qquad \sum_j c_j,\qquad \sum_j \ln(1+c_j)
\]

are exact for that group, as of the download on 31 December 2026.

The year-normalized denominator needs citations split by publication year:

\[
\sum_j \frac{c_j}{\bar{c}_{y(j)}}
\]

A citation histogram does not split by year. For groups other than a single year, this sum is estimated from the snapshot, then scaled year by year so that the snapshot's citation totals match the live API:

\[
\sum_y \frac{C^{\text{snap}}_{g,y}}{\bar{c}_y} \times \frac{C^{\text{API}}_{\text{all},y}}{C^{\text{snap}}_{\text{all},y}}
\]

For a single year this is unnecessary, and the year-normalized denominator is just the number of PMC papers that year.

The European Union funding-country denominator cannot be taken from the API filter `funders.country_code:EU`, because many EU programmes have no country code. It is estimated from the snapshot with the same year-by-year scaling, including the log denominator.

## Shares

Corresponding-author country, seed, and language are reported as shares of the findings, because the site gives counts rather than rates for these:

\[
s_g^{(w)} = \frac{\sum_{i \in g} w_i}{\sum_{\text{all findings}} w_i}
\]

The corresponding author is the author marked corresponding, or the first author if none is marked. Seed and language labels are read from the finding text, so they are close to the site's labels but not identical.

## Intervals

Each weighted rate has a 95% interval from 4,000 bootstrap resamples of the 563 findings. The same resamples are used for every group. The denominator is treated as fixed. The China/US ratio interval is the percentile interval of the bootstrap ratios.

## Country assignment

Findings are assigned countries from OpenAlex authorships. The site uses affiliations parsed from full-text XML, so counts differ slightly (China 296 here vs 298 on the site; United States 105 vs 109).
