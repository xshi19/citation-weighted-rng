#!/usr/bin/env python3
"""Exact citation-count histograms from the live OpenAlex API for denominator groups.

OpenAlex group_by=cited_by_count returns only the 200 most common citation counts,
so each request is restricted to a window of 200 citation values (0-199, 200-399, ...).
Within a window every distinct value is returned, which gives the exact histogram.
The tail above TAIL is downloaded record by record (basic paging, max 10,000 records).

Usage: python scripts/fetch_api_citation_histograms.py jobs.json
jobs.json: list of {"name": ..., "filter": ...}
Writes raw/api_histograms/<name>.json. Existing files are skipped (resumable).
Stops cleanly if the daily API budget runs low.
"""
import json, os, sys, time
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "raw" / "api_histograms"
OUT.mkdir(parents=True, exist_ok=True)
MAILTO = os.environ.get("OPENALEX_MAILTO", "").strip()
TAIL = 2000
WIDTH = 200

class BudgetLow(Exception):
    pass

def get(params):
    for k in range(8):
        contact = {"mailto": MAILTO} if MAILTO else {}
        r = requests.get("https://api.openalex.org/works", params={**params, **contact}, timeout=90)
        rem = r.headers.get("x-ratelimit-remaining")
        if rem is not None and int(rem) < 15:
            raise BudgetLow(f"remaining {rem}, reset in {r.headers.get('x-ratelimit-reset')} s")
        if r.status_code == 200:
            return r.json()
        if r.status_code == 429:
            wait = int(r.headers.get("Retry-After", "30"))
            print("429, wait", wait, flush=True)
            if wait > 600:
                raise BudgetLow(f"429 retry-after {wait}")
            time.sleep(wait)
            continue
        print("status", r.status_code, r.text[:200], flush=True)
        time.sleep(3 * (k + 1))
    raise RuntimeError("failed")

def histogram(filt):
    hist = {}
    calls = 0
    for lo in range(0, TAIL, WIDTH):
        hi = lo + WIDTH - 1
        js = get({"filter": f"{filt},cited_by_count:{lo}-{hi}", "group_by": "cited_by_count", "per_page": 200})
        calls += 1
        for g in js.get("group_by", []):
            hist[int(g["key"])] = hist.get(int(g["key"]), 0) + int(g["count"])
    # tail
    page = 1
    tail_n = 0
    while True:
        js = get({"filter": f"{filt},cited_by_count:>{TAIL-1}", "per_page": 200, "page": page, "select": "id,cited_by_count"})
        calls += 1
        total = js["meta"]["count"]
        if total > 9800:
            raise RuntimeError(f"tail too large: {total}")
        res = js["results"]
        for w in res:
            c = int(w["cited_by_count"] or 0)
            hist[c] = hist.get(c, 0) + 1
            tail_n += 1
        if len(res) < 200 or page * 200 >= total:
            break
        page += 1
    n = sum(hist.values())
    cites = sum(k * v for k, v in hist.items())
    return {"hist": {str(k): v for k, v in sorted(hist.items())}, "n": n, "citation_sum": cites,
            "tail_records": tail_n, "calls": calls, "filter": filt,
            "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

def main():
    jobs = json.loads(Path(sys.argv[1]).read_text())
    for j in jobs:
        p = OUT / f"{j['name']}.json"
        if p.exists():
            continue
        try:
            h = histogram(j["filter"])
        except BudgetLow as e:
            print("budget low, stopping:", e, flush=True)
            sys.exit(3)
        h["name"] = j["name"]
        p.write_text(json.dumps(h))
        print(j["name"], "n", h["n"], "cites", h["citation_sum"], "calls", h["calls"], flush=True)

if __name__ == "__main__":
    main()
