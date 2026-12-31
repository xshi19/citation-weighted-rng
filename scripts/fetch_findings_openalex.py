#!/usr/bin/env python3
"""Fetch OpenAlex records for every DOI in the Observatory RNG findings CSV."""
import json, os, time, sys
from pathlib import Path
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
MAILTO = os.environ.get("OPENALEX_MAILTO", "").strip()
CONTACT = {"mailto": MAILTO} if MAILTO else {}
SELECT = ",".join([
    "id","doi","ids","title","display_name","publication_year","publication_date","cited_by_count",
    "fwci","citation_normalized_percentile","primary_location","authorships","funders","awards",
    "institutions","countries_distinct_count","primary_topic","type","is_retracted","updated_date",
])

def get(url, params, tries=6):
    for k in range(tries):
        r = requests.get(url, params=params, timeout=60)
        if r.status_code == 200:
            return r
        if r.status_code in (429, 500, 502, 503, 504):
            wait = int(r.headers.get("Retry-After", "5"))
            print("retry", r.status_code, wait, r.text[:200], flush=True)
            time.sleep(min(wait, 120))
            continue
        print("error", r.status_code, r.text[:300], flush=True)
        r.raise_for_status()
    raise RuntimeError("too many retries")

def main():
    cached = RAW / "openalex_findings.json"
    if cached.exists() and "--refresh" not in sys.argv:
        print("using cached", cached, "(pass --refresh to download again)")
        return
    d = pd.read_csv(RAW / "findings.csv")
    dois = [x.strip().lower() for x in d["doi"]]
    out = {}
    for i in range(0, len(dois), 50):
        batch = dois[i:i+50]
        filt = "doi:" + "|".join(batch)
        r = get("https://api.openalex.org/works", {"filter": filt, "per_page": 100, "select": SELECT, **CONTACT})
        js = r.json()
        for w in js["results"]:
            doi = (w.get("doi") or "").lower().replace("https://doi.org/", "")
            out[doi] = w
        print(i, "got", len(js["results"]), "remaining", r.headers.get("x-ratelimit-remaining"), flush=True)
        time.sleep(0.2)
    missing = [x for x in dois if x not in out]
    print("matched", len(out), "missing", len(missing), missing)
    # fallback: search missing by doi endpoint
    for doi in missing:
        r = requests.get("https://api.openalex.org/works/doi:" + doi, params={"select": SELECT, **CONTACT}, timeout=60)
        if r.status_code == 200:
            out[doi] = r.json()
            print("fallback ok", doi)
        else:
            print("fallback fail", doi, r.status_code)
    (RAW / "openalex_findings.json").write_text(json.dumps({"fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "works": out}, ensure_ascii=False))
    print("saved", len(out))

if __name__ == "__main__":
    main()
