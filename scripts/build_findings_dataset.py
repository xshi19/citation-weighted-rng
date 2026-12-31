#!/usr/bin/env python3
"""Build one row per RNG finding from the Observatory CSV, the findings-list page data, and OpenAlex."""
import json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)

def flight_papers():
    f = (RAW / "findings_list.flight.txt").read_text(encoding="utf-8")
    dec = json.JSONDecoder()
    papers = []
    for m in re.finditer(r'\{"added":', f):
        obj, _ = dec.raw_decode(f, m.start())
        papers.append(obj)
    return {p["doi"].lower(): p for p in papers}

def seeds_of(s):
    s = s or ""
    out = []
    for m in re.finditer(r"(?:seeds?|seeded with|seeding(?: both)? with)\s*(?:of\s*)?([0-9][0-9,\s\u2013\-andto]*)", s, re.I):
        out += re.findall(r"\d+", m.group(1))
    for m in re.finditer(r"(?:set\.seed|np\.random\.seed|RandomState|default_rng|random\.seed|rng)\(\s*(\d+)\s*\)", s):
        out.append(m.group(1))
    seen = []
    for x in out:
        if x not in seen:
            seen.append(x)
    return seen

def language_of(s):
    s = s or ""
    is_r = ("R's" in s) or ("set.seed" in s)
    is_m = "MATLAB" in s
    if is_r and not is_m:
        return "R"
    if is_m and not is_r:
        return "MATLAB"
    if is_r and is_m:
        return "R"
    return "Python"

def seed_label(s, lang):
    s = s or ""
    seeds = seeds_of(s)
    matlab_default = lang == "MATLAB" and bool(re.search(r"default|5489", s, re.I))
    if matlab_default:
        return "MATLAB default", seeds
    if "42" in seeds:
        return "42", seeds
    if seeds:
        return seeds[0], seeds
    return "unknown", seeds

def main():
    d = pd.read_csv(RAW / "findings.csv")
    d["doi_l"] = d["doi"].str.strip().str.lower()
    page = flight_papers()
    oa = json.loads((RAW / "openalex_findings.json").read_text())
    works = oa["works"]
    fetched = oa["fetched_utc"]
    labels = json.loads((RAW / "funder_labels.json").read_text())

    # OpenAlex id per DOI, to find the preprint/published duplicate
    d["openalex_id"] = d["doi_l"].map(lambda x: works[x]["id"] if x in works else None)

    rows = []
    for r in d.itertuples(index=False):
        doi = r.doi_l
        w = works.get(doi, {})
        p = page.get(doi, {})
        ids = w.get("ids") or {}
        pmcid = (ids.get("pmcid") or "").rstrip("/").split("/")[-1] or None
        countries, corr, inst_ids, inst_names = set(), set(), {}, []
        any_corr = False
        auths = w.get("authorships") or []
        for a in auths:
            cs = [c for c in (a.get("countries") or []) if c]
            countries.update(cs)
            if a.get("is_corresponding"):
                any_corr = True
                corr.update(cs)
            for ins in a.get("institutions") or []:
                if ins and ins.get("id"):
                    inst_ids[ins["id"]] = ins.get("display_name")
        if not any_corr:
            for a in auths:
                if a.get("author_position") == "first":
                    corr.update(c for c in (a.get("countries") or []) if c)
                    break
        funders = w.get("funders") or []
        site_funders = p.get("funders") or []
        lang = language_of(r.finding)
        slab, seeds = seed_label(r.finding, lang)
        cnp = w.get("citation_normalized_percentile") or {}
        category = "very minor" if isinstance(r.minor, str) else (
            "undisclosed generated data file" if r.severity == "undisclosed generated data file" else "papers with findings")
        rows.append({
            "doi": doi,
            "pmcid": pmcid,
            "openalex_id": w.get("id"),
            "openalex_doi": (w.get("doi") or "").replace("https://doi.org/", "").lower() or None,
            "title": r.title,
            "journal": r.journal,
            "year": int(r.year),
            "category": category,
            "review": r.review,
            "source": r.source,
            "site_citations": None if pd.isna(r.citations) else int(r.citations),
            "cited_by_count": w.get("cited_by_count"),
            "fwci": w.get("fwci"),
            "citation_normalized_percentile": cnp.get("value") if isinstance(cnp, dict) else None,
            "countries": ";".join(sorted(countries)),
            "corresponding_countries": ";".join(sorted(corr)),
            "institution_ids": ";".join(inst_ids.keys()),
            "institutions": ";".join(v or "" for v in inst_ids.values()),
            "openalex_funder_ids": ";".join((f.get("id") or "").split("/")[-1] for f in funders),
            "openalex_funders": ";".join(f.get("display_name") or "" for f in funders),
            "site_funder_keys": ";".join(site_funders),
            "site_funders": ";".join(labels.get(k, {}).get("name", k) for k in site_funders),
            "language": lang,
            "seed_label": slab,
            "seeds_mentioned": ";".join(seeds),
            "finding": r.finding,
            "openalex_fetched_utc": fetched,
        })
    out = pd.DataFrame(rows)
    # published set used by the analytics page: drop very minor, and drop the bioRxiv version
    # whose published version (same OpenAlex work) is also listed.
    out["duplicate_of"] = None
    published_mask = out["category"] != "very minor"
    dup_ids = out.loc[published_mask, "openalex_id"].value_counts()
    dup_ids = set(dup_ids[dup_ids > 1].index)
    for oid in dup_ids:
        sub = out[(out.openalex_id == oid) & published_mask]
        # keep the non-preprint row
        keep = sub[~sub.doi.str.startswith("10.1101/")]
        drop = sub[sub.doi.str.startswith("10.1101/")]
        if len(keep) == 1 and len(drop) >= 1:
            out.loc[drop.index, "duplicate_of"] = keep.iloc[0].doi
    out["in_analytics_563"] = published_mask & out["duplicate_of"].isna()
    out.to_csv(DATA / "findings_citations.csv", index=False)
    print("rows", len(out))
    print(out.category.value_counts().to_dict())
    print("analytics set", int(out.in_analytics_563.sum()))
    print("with citation count", int(out.loc[out.in_analytics_563, "cited_by_count"].notna().sum()))
    print("duplicates", out.loc[out.duplicate_of.notna(), ["doi", "duplicate_of"]].to_dict("records"))
    s = out[out.in_analytics_563]
    print("citations median/mean/max/zero", s.cited_by_count.median(), round(s.cited_by_count.mean(), 2), s.cited_by_count.max(), int((s.cited_by_count == 0).sum()))
    print("language", s.language.value_counts().to_dict())
    print("seed", s.seed_label.value_counts().head(8).to_dict())
    print("fwci missing", int(s.fwci.isna().sum()))

if __name__ == "__main__":
    main()
