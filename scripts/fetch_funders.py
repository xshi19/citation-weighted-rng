#!/usr/bin/env python3
"""Download OpenAlex funder ids, names and country codes from the public parquet snapshot.

The live /funders endpoint needs an API key for cursor paging, so this uses the
public snapshot instead (no key). Writes raw/openalex_funders.json.
"""
import json
from pathlib import Path
import duckdb
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
MANIFEST = "https://openalex.s3.amazonaws.com/data/parquet/funders/manifest.json"

man = requests.get(MANIFEST, timeout=60).json()
urls = [f["url"].replace("s3://openalex/", "https://openalex.s3.amazonaws.com/") for f in man["files"]]
con = duckdb.connect()
con.execute("INSTALL httpfs; LOAD httpfs;")
df = con.execute(
    "SELECT id, display_name, country_code FROM read_parquet(?)", [urls]
).df()
rows = [
    {"id": r.id, "name": r.display_name,
     "country_code": None if r.country_code is None or str(r.country_code) in ("nan", "None", "") else r.country_code}
    for r in df.itertuples()
]
(RAW / "openalex_funders.json").write_text(json.dumps(rows, ensure_ascii=False))
print("funders", len(rows), "snapshot", man.get("date"))
