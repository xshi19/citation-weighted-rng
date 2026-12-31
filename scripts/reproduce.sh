#!/usr/bin/env bash
# Rebuild the findings table, citation histograms (if missing) and weighted indices.
# Snapshot extraction and histogram download are resumable: existing outputs are skipped.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python3}

mkdir -p raw data results figures
if [ ! -f raw/findings.csv ]; then
  curl -fsSL -o raw/findings.csv \
    "https://metascienceobservatory.org/scaling-forensic-metascience/findings/projects/europepmc-rng/csv"
fi

$PY scripts/fetch_findings_openalex.py
$PY scripts/build_findings_dataset.py

if [ ! -f raw/openalex_funders.json ]; then
  $PY scripts/fetch_funders.py
fi

# Year-normalized denominators and institution mapping use the snapshot extract.
$PY scripts/extract_snapshot_pmc.py

for jobs in raw/jobs_years.json raw/jobs_countries.json raw/jobs_journals.json \
            raw/jobs_fundcountries.json raw/jobs_funders.json raw/jobs_institutions.json; do
  $PY scripts/fetch_api_citation_histograms.py "$jobs"
done

$PY scripts/analyze_citation_weighted.py
echo "done: results/ and figures/"
