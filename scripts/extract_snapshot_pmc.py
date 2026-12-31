#!/usr/bin/env python3
"""Stream the public OpenAlex parquet snapshot and keep works that have a PubMed Central location.

Writes raw/snapshot_pmc/part_*.parquet, one row per PMC work:
id, doi, publication_year, cited_by_count, fwci, journal (primary source), field,
countries (any author), corresponding_countries, institutions, funders.

PMC membership is detected from the work's locations: a location whose source name
contains "PubMed Central" (OpenAlex uses "PubMed Central" and "Europe PMC (PubMed Central)"),
or whose URL is an ncbi PMC article.
Each snapshot file is written as its own part, so re-running skips parts already done.
"""
import json, time, os, gc
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pyarrow.fs as fs
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
PARTS = RAW / "snapshot_pmc"
MANIFEST = "https://openalex.s3.amazonaws.com/data/parquet/manifest.json"

COLS = [
    "id", "doi", "publication_year", "cited_by_count", "fwci",
    "primary_location.source.display_name", "primary_location.source.id",
    "primary_topic.field.display_name",
    "locations.list.element.source.display_name",
    "locations.list.element.landing_page_url",
    "locations.list.element.pdf_url",
    "authorships.list.element.countries",
    "authorships.list.element.is_corresponding",
    "authorships.list.element.author_position",
    "authorships.list.element.institutions.list.element.id",
    "authorships.list.element.institutions.list.element.display_name",
    "funders.list.element.id",
    "funders.list.element.display_name",
]

SCHEMA = pa.schema([
    ("id", pa.string()), ("doi", pa.string()), ("publication_year", pa.int32()),
    ("cited_by_count", pa.int64()), ("fwci", pa.float64()),
    ("journal", pa.string()), ("journal_id", pa.string()), ("field", pa.string()),
    ("countries", pa.list_(pa.string())), ("corresponding_countries", pa.list_(pa.string())),
    ("institution_ids", pa.list_(pa.string())), ("institution_names", pa.list_(pa.string())),
    ("funder_ids", pa.list_(pa.string())), ("funder_names", pa.list_(pa.string())),
])

def is_pmc(locs):
    for loc in locs or []:
        nm = ((loc.get("source") or {}).get("display_name") or "").lower()
        if "pubmed central" in nm:
            return True
        u = (loc.get("landing_page_url") or "") + " " + (loc.get("pdf_url") or "")
        if "ncbi.nlm.nih.gov/pmc/articles" in u or "pmc.ncbi.nlm.nih.gov/articles" in u:
            return True
    return False

def process(args):
    idx, url = args
    out = PARTS / f"part_{idx:04d}.parquet"
    if out.exists():
        return idx, -1, -1
    s3 = fs.S3FileSystem(anonymous=True, region="us-east-1")
    for attempt in range(6):
        try:
            pf = pq.ParquetFile(s3.open_input_file(url))
            tb = pf.read(columns=COLS)
            break
        except Exception as e:
            print("retry", url, repr(e)[:200], flush=True)
            time.sleep(5 * (attempt + 1))
    else:
        raise RuntimeError(url)
    n = tb.num_rows
    cols = {name: tb.column(name).to_pylist() for name in
            ["id", "doi", "publication_year", "cited_by_count", "fwci", "primary_location", "primary_topic", "locations", "authorships", "funders"]}
    del tb
    rows = []
    for i in range(n):
        if not is_pmc(cols["locations"][i]):
            continue
        countries, corr, insts = set(), set(), {}
        any_corr = False
        auths = cols["authorships"][i] or []
        for a in auths:
            cs = [c for c in (a.get("countries") or []) if c]
            countries.update(cs)
            if a.get("is_corresponding"):
                any_corr = True
                corr.update(cs)
            for ins in a.get("institutions") or []:
                if ins and ins.get("id"):
                    insts[ins["id"]] = ins.get("display_name")
        if not any_corr:
            for a in auths:
                if a.get("author_position") == "first":
                    corr.update(c for c in (a.get("countries") or []) if c)
                    break
        src = (cols["primary_location"][i] or {}).get("source") or {}
        funders = [(f.get("id"), f.get("display_name")) for f in (cols["funders"][i] or []) if f and f.get("id")]
        doi = cols["doi"][i]
        rows.append({
            "id": cols["id"][i],
            "doi": doi.replace("https://doi.org/", "").lower() if doi else None,
            "publication_year": cols["publication_year"][i],
            "cited_by_count": cols["cited_by_count"][i] or 0,
            "fwci": cols["fwci"][i],
            "journal": src.get("display_name"),
            "journal_id": src.get("id"),
            "field": ((cols["primary_topic"][i] or {}).get("field") or {}).get("display_name"),
            "countries": sorted(countries),
            "corresponding_countries": sorted(corr),
            "institution_ids": list(insts.keys()),
            "institution_names": list(insts.values()),
            "funder_ids": [f[0] for f in funders],
            "funder_names": [f[1] for f in funders],
        })
    tmp = out.with_suffix(".tmp")
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), tmp, compression="zstd")
    os.replace(tmp, out)
    k = len(rows)
    del cols, rows
    gc.collect()
    return idx, n, k

def main():
    PARTS.mkdir(parents=True, exist_ok=True)
    man = requests.get(MANIFEST, timeout=120).json()
    works = [e for e in man["entities"] if e.get("entity") == "works"][0]
    urls = [f["url"].replace("s3://", "") for f in works["files"]]
    print("files", len(urls), "manifest date", man.get("date"), flush=True)
    scanned = pmc = 0
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(process, (i, u)) for i, u in enumerate(urls)]
        for j, fut in enumerate(as_completed(futs), 1):
            idx, n, k = fut.result()
            if n > 0:
                scanned += n
                pmc += k
            if j % 25 == 0 or j == len(urls):
                print(f"{j}/{len(urls)} scanned {scanned} pmc {pmc} {time.time()-t0:.0f}s", flush=True)
    meta = {"snapshot_manifest_date": man.get("date"), "files": len(urls),
            "extracted_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (RAW / "snapshot_pmc_works.meta.json").write_text(json.dumps(meta, indent=1))
    print(meta, flush=True)

if __name__ == "__main__":
    main()
