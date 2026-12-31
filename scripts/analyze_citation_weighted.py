#!/usr/bin/env python3
"""Citation-weighted versions of the Metascience Observatory RNG analytics indices.

Numerator: the 563 published findings, weighted by citations.
Denominator: all OpenAlex works with a PMC id, published 2000-2026, in the same group,
weighted the same way. Denominator citation histograms come from the live OpenAlex API
(raw/api_histograms), fetched by fetch_api_citation_histograms.py.

Weightings
  count     each paper counts 1 (the site's own index)
  cites     weight = citation count
  log       weight = log(1 + citation count)
  yearnorm  weight = citation count / mean citation count of PMC papers from the same year
"""
import json, math, re, glob
from pathlib import Path
from collections import defaultdict, Counter

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
RAW, DATA = ROOT / "raw", ROOT / "data"
RES, FIG = ROOT / "results", ROOT / "figures"
HIST = RAW / "api_histograms"
RES.mkdir(exist_ok=True)
FIG.mkdir(exist_ok=True)

B = 4000
SEED = 20261231
WEIGHTS = ["count", "cites", "log", "yearnorm"]
WLABEL = {
    "count": "Unweighted (site method)",
    "cites": "Citation-weighted",
    "log": "log(1+citations) weighted",
    "yearnorm": "Year-normalized citations",
}

def num(x):
    x = str(x).replace(",", "").replace("%", "").strip()
    try:
        return float(x)
    except ValueError:
        return np.nan

def read_tables():
    soup = BeautifulSoup((RAW / "rng_analytics.html").read_text(encoding="utf-8"), "lxml")
    tables = []
    for t in soup.find_all("table"):
        heads = [th.get_text(" ", strip=True) for th in t.find_all("th")]
        rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr")[1:]]
        tables.append((heads, rows))
    return tables

def year_site():
    a = (RAW / "rng_analytics.flight.txt").read_text(encoding="utf-8")
    rows = []
    for m in re.finditer(r'"title":"(\d{4}): ([\d.]+) per 10,000 \(95% interval ([\d.]+) to ([\d.]+)\); (\d+) findings among ([\d,]+) PMC papers published that year"', a):
        rows.append({"group": m.group(1), "site_rate": float(m.group(2)), "site_lo": float(m.group(3)),
                     "site_hi": float(m.group(4)), "site_findings": int(m.group(5)),
                     "site_denom": int(m.group(6).replace(",", ""))})
    return pd.DataFrame(rows).drop_duplicates("group")

def load_hist(name):
    p = HIST / f"{name}.json"
    if not p.exists():
        return None
    return json.loads(p.read_text())

def denom_from_hist(h, ym):
    hist = {int(k): v for k, v in h["hist"].items()}
    return {
        "n": sum(hist.values()),
        "cites": sum(k * v for k, v in hist.items()),
        "log": sum(math.log1p(k) * v for k, v in hist.items()),
        "hist": hist,
    }

def split(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return []
    return [p for p in str(x).split(";") if p]

# ---------------------------------------------------------------- data
f = pd.read_csv(DATA / "findings_citations.csv")
f = f[f.in_analytics_563].reset_index(drop=True)
N = len(f)

ym = {}
year_den = {}
for y in range(2000, 2027):
    h = load_hist(f"year_{y}")
    d = denom_from_hist(h, None)
    year_den[y] = d
    ym[y] = d["cites"] / d["n"]

cites = f.cited_by_count.fillna(0).to_numpy(float)
years = f.year.astype(int).to_numpy()
W = {
    "count": np.ones(N),
    "cites": cites,
    "log": np.log1p(cites),
    "yearnorm": np.array([c / ym[y] for c, y in zip(cites, years)]),
}

rng = np.random.default_rng(SEED)
BOOT = rng.integers(0, N, size=(B, N))  # shared resamples of the 563 findings

def group_stats(mask, den):
    """mask: boolean array over findings. den: dict with denominator totals per weighting."""
    out = {"findings": int(mask.sum())}
    boots = {}
    for w in WEIGHTS:
        nw = W[w] * mask
        dtot = den[w]
        rate = 1e4 * nw.sum() / dtot if dtot else np.nan
        bs = 1e4 * nw[BOOT].sum(axis=1) / dtot if dtot else np.full(B, np.nan)
        boots[w] = bs
        lo, hi = np.nanpercentile(bs, [2.5, 97.5])
        out[f"num_{w}"] = float(nw.sum())
        out[f"den_{w}"] = float(dtot)
        out[f"rate_{w}"] = float(rate)
        out[f"lo_{w}"] = float(lo)
        out[f"hi_{w}"] = float(hi)
    return out, boots

def den_for_years(year_list_counts):
    """yearnorm denominator for a group = sum over its papers of c / mean_year.
    From a histogram we cannot split by year, so yearnorm denominators for non-year groups
    are computed from the snapshot with a year-level calibration (see below)."""
    raise NotImplementedError

# ---------------------------------------------------------------- snapshot calibration for yearnorm denominators
import duckdb
con = duckdb.connect()
con.execute("""CREATE TABLE pmc AS SELECT * FROM read_parquet('%s')
               WHERE publication_year BETWEEN 2000 AND 2026""" % (RAW / "snapshot_pmc" / "part_*.parquet"))
snap_year = con.execute("""SELECT publication_year AS y, count(*) n, sum(cited_by_count) c,
                          sum(ln(1+cited_by_count)) l FROM pmc GROUP BY 1""").df()
snap_year["y"] = snap_year.y.astype(int)
sy_n = dict(zip(snap_year.y, snap_year.n))
sy_c = dict(zip(snap_year.y, snap_year.c))
sy_l = dict(zip(snap_year.y, snap_year.l))
# API year-normalized denominator contribution: for papers of year y, sum c_i / ym[y].
# Scale snapshot's sum_{i in group, year y} c_i / mean_snap_y by (api mean / ...) handled below.

def calibrated_yearnorm_den(group_year_df):
    """group_year_df: columns y, n, cites from snapshot for one group.
    Estimate sum_i c_i / ym[year_i] = sum_y cites_{g,y} / ym[y] * (api_year_cites_y / snap_year_cites_y).
    """
    tot = 0.0
    for r in group_year_df.itertuples():
        y = int(r.y)
        if y not in ym or not sy_c.get(y):
            continue
        scale = year_den[y]["cites"] / sy_c[y]
        tot += (r.cites * scale) / ym[y]
    return tot

def snapshot_group_years(kind):
    if kind == "country":
        q = "SELECT c AS g, publication_year AS y, count(*) n, sum(cited_by_count) cites FROM pmc, unnest(countries) u(c) GROUP BY 1,2"
    elif kind == "corr":
        q = "SELECT c AS g, publication_year AS y, count(*) n, sum(cited_by_count) cites FROM pmc, unnest(corresponding_countries) u(c) GROUP BY 1,2"
    elif kind == "journal":
        q = "SELECT journal_id AS g, publication_year AS y, count(*) n, sum(cited_by_count) cites FROM pmc GROUP BY 1,2"
    elif kind == "funder":
        q = "SELECT c AS g, publication_year AS y, count(*) n, sum(cited_by_count) cites FROM pmc, unnest(funder_ids) u(c) GROUP BY 1,2"
    elif kind == "institution":
        q = "SELECT c AS g, publication_year AS y, count(*) n, sum(cited_by_count) cites FROM pmc, unnest(institution_ids) u(c) GROUP BY 1,2"
    elif kind == "fundcountry":
        return None
    df = con.execute(q).df()
    df["y"] = df.y.astype(int)
    return df

summary = {"findings": N,
           "citations_live_median": float(np.median(cites)),
           "citations_live_mean": float(np.mean(cites)),
           "citations_live_max": float(np.max(cites)),
           "citations_zero": int((cites == 0).sum()),
           "citations_sum": float(cites.sum())}

tables = read_tables()

def table_rows(i):
    return tables[i][1]

# ================================================================ YEAR
rows = []
yst = year_site().set_index("group")
for y in range(2008, 2027):
    mask = years == y
    d = year_den[y]
    den = {"count": d["n"], "cites": d["cites"], "log": d["log"], "yearnorm": d["n"]}  # sum c/mean = n within one year
    st, _ = group_stats(mask, den)
    st["group"] = str(y)
    if str(y) in yst.index:
        for k in ["site_rate", "site_lo", "site_hi", "site_findings", "site_denom"]:
            st[k] = yst.loc[str(y), k]
    rows.append(st)
res_year = pd.DataFrame(rows)

# ================================================================ COUNTRY
countries_tbl = table_rows(3)
country_names = pd.read_csv(RAW / "openalex_countries.csv")
name2code = dict(zip(country_names.display_name, country_names.country_code))
code2name = dict(zip(country_names.country_code, country_names.display_name))
f_countries = [set(split(x)) for x in f.countries]
f_corr = [set(split(x)) for x in f.corresponding_countries]
snap_country_year = snapshot_group_years("country")

def country_den(code):
    h = load_hist(f"country_{code}")
    if h is None:
        return None
    d = denom_from_hist(h, ym)
    gy = snap_country_year[snap_country_year.g == code]
    d["yearnorm"] = calibrated_yearnorm_den(gy)
    return d

rows = []
country_boots = {}
for r in countries_tbl:
    name, findings, corr, pmc, rate = r[0], int(r[1]), int(r[2]), int(num(r[3])), num(r[4])
    lo, hi = [num(x) for x in r[5].split(" to ")]
    code = name2code.get(name)
    if findings < 5 or code is None:
        continue
    d = country_den(code)
    if d is None:
        continue
    mask = np.array([code in cs for cs in f_countries])
    den = {"count": d["n"], "cites": d["cites"], "log": d["log"], "yearnorm": d["yearnorm"]}
    st, bs = group_stats(mask, den)
    country_boots[code] = bs
    st.update({"group": name, "code": code, "site_findings": findings, "site_corresponding": corr,
               "site_denom": pmc, "site_rate": rate, "site_lo": lo, "site_hi": hi,
               "oa_findings": int(mask.sum())})
    rows.append(st)
res_country = pd.DataFrame(rows).sort_values("site_rate", ascending=False)

# China / US ratios
def ratio_ci(bs_a, bs_b):
    rr = bs_a / bs_b
    return tuple(np.nanpercentile(rr, [2.5, 97.5]))

ratios = []
for w in WEIGHTS:
    a = res_country[res_country.code == "CN"].iloc[0]
    b = res_country[res_country.code == "US"].iloc[0]
    lo, hi = ratio_ci(country_boots["CN"][w], country_boots["US"][w])
    ratios.append({"weighting": w, "china_rate": a[f"rate_{w}"], "us_rate": b[f"rate_{w}"],
                   "china_us_ratio": a[f"rate_{w}"] / b[f"rate_{w}"], "ratio_lo": lo, "ratio_hi": hi,
                   "china_findings_oa": int(a.oa_findings), "us_findings_oa": int(b.oa_findings)})
res_ratio = pd.DataFrame(ratios)
site_cn = res_country[res_country.code == "CN"].iloc[0].site_rate
site_us = res_country[res_country.code == "US"].iloc[0].site_rate

# corresponding-author country: shares (site gives counts, not rates)
rows = []
for r in countries_tbl:
    name, corr = r[0], int(r[2])
    code = name2code.get(name)
    if corr < 5 or code is None:
        continue
    mask = np.array([code in cs for cs in f_corr])
    st = {"group": name, "code": code, "site_corresponding": corr, "oa_corresponding": int(mask.sum())}
    for w in WEIGHTS:
        nw = W[w] * mask
        share = nw.sum() / W[w].sum()
        bs = nw[BOOT].sum(axis=1) / W[w][BOOT].sum(axis=1)
        lo, hi = np.percentile(bs, [2.5, 97.5])
        st[f"share_{w}"] = float(share)
        st[f"lo_{w}"] = float(lo)
        st[f"hi_{w}"] = float(hi)
    rows.append(st)
res_corr = pd.DataFrame(rows).sort_values("site_corresponding", ascending=False)

# ================================================================ JOURNAL
jobs_j = {j["label"]: j for j in json.loads((RAW / "jobs_journals.json").read_text())}
snap_journal_year = snapshot_group_years("journal")
rows = []
for r in table_rows(2):
    name, findings, scanned, rate = r[0], int(r[1]), int(num(r[2])), num(r[3])
    lo, hi = [num(x) for x in r[4].split(" to ")]
    job = jobs_j.get(name)
    if job is None:
        continue
    sid = job["name"].replace("journal_", "")
    h = load_hist(job["name"])
    d = denom_from_hist(h, ym)
    gy = snap_journal_year[snap_journal_year.g == f"https://openalex.org/{sid}"]
    yn = calibrated_yearnorm_den(gy)
    mask = (f.journal.str.lower() == name.lower()).to_numpy()
    den = {"count": d["n"], "cites": d["cites"], "log": d["log"], "yearnorm": yn}
    st, _ = group_stats(mask, den)
    st.update({"group": name, "site_findings": findings, "site_denom": scanned, "site_rate": rate,
               "site_lo": lo, "site_hi": hi, "oa_findings": int(mask.sum())})
    rows.append(st)
res_journal = pd.DataFrame(rows).sort_values("site_rate", ascending=False)

# ================================================================ FUNDING COUNTRY
funders_meta = json.loads((RAW / "openalex_funders.json").read_text())
funder_country = {}
for x in funders_meta:
    cc = x.get("country_code")
    fid = x["id"].split("/")[-1]
    if cc is None or (isinstance(cc, float) and np.isnan(cc)) or str(cc) in ("nan", "None", ""):
        cc = None
    funder_country[fid] = cc
    funder_country[x["id"]] = cc

def is_eu_funder(fid, name):
    cc = funder_country.get(fid)
    if cc == "EU":
        return True
    if cc is None:
        n = name or ""
        keys = ["European Commission", "Horizon", "H2020", "FP7", "European Research Council", "European Regional Development",
                "NextGenerationEU", "European Union", "Marie", "Framework Programme"]
        return any(k.lower() in n.lower() for k in keys)
    return False

# snapshot funder -> country, for denominator yearnorm of funding countries
# Build funding-country membership per finding from OpenAlex funders
f_funders = []
for ids, names in zip(f.openalex_funder_ids, f.openalex_funders):
    pairs = list(zip(split(ids), split(names)))
    f_funders.append(pairs)

def finding_fund_countries(pairs):
    out = set()
    for fid, name in pairs:
        if is_eu_funder(fid, name):
            out.add("EU")
        cc = funder_country.get(fid)
        if cc and cc != "EU":
            out.add(cc)
    return out

f_fc = [finding_fund_countries(p) for p in f_funders]

# snapshot funding country by year: map funder ids to countries
fmap = pd.DataFrame({"fid": [x["id"] for x in funders_meta],
                     "cc": [None if str(x.get("country_code")) in ("nan", "None", "") else x.get("country_code") for x in funders_meta],
                     "fname": [x["name"] for x in funders_meta]})
fmap["eu"] = [is_eu_funder(fid.split("/")[-1], nm) for fid, nm in zip(fmap.fid, fmap.fname)]
con.register("fmap", fmap)
snap_fc_year = con.execute("""
WITH x AS (
  SELECT publication_year AS y, cited_by_count, unnest(funder_ids) AS fid
  FROM pmc
), j AS (
  SELECT x.y, x.cited_by_count, fmap.cc, fmap.eu FROM x JOIN fmap ON fmap.fid = x.fid
)
SELECT y, cc, eu, count(*) n, sum(cited_by_count) cites, sum(ln(1+cited_by_count)) logs FROM j GROUP BY 1,2,3
""").df()

def fc_yearnorm(code):
    if code == "EU":
        sub = snap_fc_year[snap_fc_year.eu]
    else:
        sub = snap_fc_year[(snap_fc_year.cc == code) & (~snap_fc_year.eu)]
    gy = sub.groupby("y", as_index=False)[["n", "cites"]].sum()
    return calibrated_yearnorm_den(gy)

jobs_fc = {j["label"]: j for j in json.loads((RAW / "jobs_fundcountries.json").read_text())}
rows = []
for r in table_rows(5):
    name, findings, pmc, rate = r[0], int(r[1]), int(num(r[2])), num(r[3])
    lo, hi = [num(x) for x in r[4].split(" to ")]
    job = jobs_fc.get(name)
    code = job["name"].replace("fundcountry_", "") if job else None
    if code == "EU":
        # country_code EU misses EU programmes; use calibrated snapshot
        d = None
    else:
        h = load_hist(job["name"]) if job else None
        d = denom_from_hist(h, ym) if h else None
    yn = fc_yearnorm(code) if code else np.nan
    if d is None:
        # calibrated snapshot totals for count/cites/log
        if code == "EU":
            sub = snap_fc_year[snap_fc_year.eu]
        else:
            sub = snap_fc_year[snap_fc_year.cc == code]
        # calibrate counts and cites by year
        cn = cc_ = cl = 0.0
        for rr in sub.groupby("y", as_index=False)[["n", "cites", "logs"]].sum().itertuples():
            y = int(rr.y)
            if y not in year_den or not sy_n.get(y):
                continue
            cn += rr.n * year_den[y]["n"] / sy_n[y]
            cc_ += rr.cites * year_den[y]["cites"] / sy_c[y]
            if sy_l.get(y):
                cl += rr.logs * year_den[y]["log"] / sy_l[y]
        d = {"n": cn, "cites": cc_, "log": cl}
    mask = np.array([code in cs for cs in f_fc])
    den = {"count": d["n"], "cites": d["cites"], "log": d["log"] if d["log"] == d["log"] else np.nan, "yearnorm": yn}
    st, _ = group_stats(mask, den)
    st.update({"group": name, "code": code, "site_findings": findings, "site_denom": pmc, "site_rate": rate,
               "site_lo": lo, "site_hi": hi, "oa_findings": int(mask.sum()),
               "denominator_source": "snapshot calibrated" if code == "EU" else "live API"})
    rows.append(st)
res_fundcountry = pd.DataFrame(rows).sort_values("site_rate", ascending=False)

# ================================================================ FUNDER
jobs_fu = json.loads((RAW / "jobs_funders.json").read_text())
label_to_job = {j["label"]: j for j in jobs_fu}
snap_funder_year = snapshot_group_years("funder")
rows = []
funder_boots = {}
for r in table_rows(7):
    name, findings, pmc, rate = r[0], int(r[1]), int(num(r[2])), num(r[3])
    lo, hi = [num(x) for x in r[4].split(" to ")]
    job = label_to_job.get(name)
    if job is None:
        continue
    h = load_hist(job["name"])
    if h is None:
        continue
    d = denom_from_hist(h, ym)
    ids = set(job["ids"])
    full_ids = {f"https://openalex.org/{i}" for i in ids} | ids
    gy = snap_funder_year[snap_funder_year.g.isin(full_ids)].groupby("y", as_index=False)[["n", "cites"]].sum()
    yn = calibrated_yearnorm_den(gy)
    mask = np.array([bool(ids & set(split(x))) for x in f.openalex_funder_ids])
    den = {"count": d["n"], "cites": d["cites"], "log": d["log"], "yearnorm": yn}
    st, bs = group_stats(mask, den)
    st.update({"group": name, "site_findings": findings, "site_denom": pmc, "site_rate": rate,
               "site_lo": lo, "site_hi": hi, "oa_findings": int(mask.sum())})
    rows.append(st)
res_funder = pd.DataFrame(rows).sort_values("site_rate", ascending=False)

# ================================================================ INSTITUTION
jobs_in = json.loads((RAW / "jobs_institutions.json").read_text())
label_to_inst = {j["label"]: j for j in jobs_in}
snap_inst_year = snapshot_group_years("institution")
rows = []
for r in table_rows(8):
    name, findings, pmc, rate = r[0], int(r[1]), int(num(r[2])), num(r[3])
    lo, hi = [num(x) for x in r[4].split(" to ")]
    job = label_to_inst.get(name)
    if job is None:
        continue
    h = load_hist(job["name"])
    if h is None:
        continue
    d = denom_from_hist(h, ym)
    iid = job["name"].replace("inst_", "")
    gy = snap_inst_year[snap_inst_year.g == f"https://openalex.org/{iid}"].groupby("y", as_index=False)[["n", "cites"]].sum()
    yn = calibrated_yearnorm_den(gy)
    mask = np.array([iid in {v.split("/")[-1] for v in split(x)} for x in f.institution_ids])
    den = {"count": d["n"], "cites": d["cites"], "log": d["log"], "yearnorm": yn}
    st, _ = group_stats(mask, den)
    st.update({"group": name, "site_findings": findings, "site_denom": pmc, "site_rate": rate,
               "site_lo": lo, "site_hi": hi, "oa_findings": int(mask.sum())})
    rows.append(st)
res_inst = pd.DataFrame(rows).sort_values("site_rate", ascending=False)

# ================================================================ SEEDS AND LANGUAGES (shares)
def share_table(labels, min_count=2):
    rows = []
    vc = pd.Series(labels).value_counts()
    for lab, cnt in vc.items():
        if cnt < min_count:
            continue
        mask = np.array([x == lab for x in labels])
        st = {"group": lab, "findings": int(mask.sum())}
        for w in WEIGHTS:
            nw = W[w] * mask
            st[f"share_{w}"] = float(nw.sum() / W[w].sum())
            bs = nw[BOOT].sum(axis=1) / W[w][BOOT].sum(axis=1)
            lo, hi = np.percentile(bs, [2.5, 97.5])
            st[f"lo_{w}"] = float(lo)
            st[f"hi_{w}"] = float(hi)
        rows.append(st)
    return pd.DataFrame(rows)

res_seed = share_table(f.seed_label.fillna("unknown").tolist(), min_count=4)
res_lang = share_table(f.language.fillna("unknown").tolist(), min_count=1)

# seed 42 by year: share of findings that year
rows = []
seed42 = (f.seed_label == "42").to_numpy()
for y in range(2014, 2027):
    ym_mask = years == y
    st = {"group": str(y), "findings": int(ym_mask.sum()), "seed42": int((ym_mask & seed42).sum())}
    for w in WEIGHTS:
        denw = (W[w] * ym_mask).sum()
        numw = (W[w] * ym_mask * seed42).sum()
        st[f"share_{w}"] = float(numw / denw) if denw else np.nan
    rows.append(st)
res_seed42_year = pd.DataFrame(rows)

# site seed table
site_seed = pd.DataFrame([{"seed": r[0], "site_findings": int(r[1]), "site_share": num(r[2]) / 100} for r in table_rows(0)])

# ================================================================ save
outputs = {
    "year": res_year, "country": res_country, "corresponding_country_share": res_corr,
    "journal": res_journal, "funding_country": res_fundcountry, "funder": res_funder,
    "institution": res_inst, "seed_share": res_seed, "language_share": res_lang,
    "seed42_by_year": res_seed42_year, "china_us_ratio": res_ratio,
}
for k, v in outputs.items():
    v.to_csv(RES / f"index_{k}.csv", index=False)
site_seed.to_csv(RES / "site_seed_table.csv", index=False)

summary["site_china_rate"] = float(site_cn)
summary["site_us_rate"] = float(site_us)
summary["site_china_us_ratio"] = float(site_cn / site_us)
summary["ratios"] = res_ratio.to_dict("records")
summary["year_mean_citations"] = {str(k): v for k, v in ym.items()}
(RES / "summary.json").write_text(json.dumps(summary, indent=1, default=float))

print("findings", N)
print(res_ratio.to_string(index=False))
print("\nCOUNTRY")
cols = ["group", "site_findings", "oa_findings", "site_rate", "rate_count", "rate_cites", "rate_log", "rate_yearnorm"]
print(res_country[cols].to_string(index=False))
print("\nYEAR")
print(res_year[["group", "findings", "site_rate", "rate_count", "rate_cites", "rate_log", "rate_yearnorm"]].to_string(index=False))

# ================================================================ figures
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "figure.dpi": 130, "savefig.bbox": "tight"})
COLORS = {"site": "#4b5563", "count": "#9ca3af", "cites": "#2563eb", "log": "#0891b2", "yearnorm": "#d97706"}

def short(s, n=42):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"

def grouped_bars(df, title, path, label_col="group", top=None, site=True, xlabel="per 10,000 papers"):
    d = df.copy()
    if top:
        d = d.head(top)
    d = d.iloc[::-1]
    series = []
    if site and "site_rate" in d:
        series.append(("Site published rate", d["site_rate"].to_numpy(float), COLORS["site"]))
    series += [
        ("Unweighted, recomputed", d["rate_count"].to_numpy(float), COLORS["count"]),
        ("Citation-weighted", d["rate_cites"].to_numpy(float), COLORS["cites"]),
        ("log(1+citations) weighted", d["rate_log"].to_numpy(float), COLORS["log"]),
        ("Year-normalized citations", d["rate_yearnorm"].to_numpy(float), COLORS["yearnorm"]),
    ]
    n = len(series)
    h = 0.8 / n
    fig, ax = plt.subplots(figsize=(10, max(3.5, 0.42 * len(d) + 1.2)))
    y = np.arange(len(d))
    for i, (lab, vals, col) in enumerate(series):
        ax.barh(y + (i - (n - 1) / 2) * h, vals, height=h, label=lab, color=col)
    ax.set_yticks(y)
    ax.set_yticklabels([short(x) for x in d[label_col]])
    ax.set_xlabel(xlabel)
    ax.set_title(title)
    ax.legend(fontsize=8, loc="lower right")
    fig.savefig(path)
    plt.close(fig)

def share_bars(df, title, path, top=None):
    d = df.copy()
    if top:
        d = d.head(top)
    d = d.iloc[::-1]
    series = [
        ("Unweighted share", d["share_count"].to_numpy(float) * 100, COLORS["count"]),
        ("Citation-weighted share", d["share_cites"].to_numpy(float) * 100, COLORS["cites"]),
        ("log(1+citations) weighted share", d["share_log"].to_numpy(float) * 100, COLORS["log"]),
        ("Year-normalized weighted share", d["share_yearnorm"].to_numpy(float) * 100, COLORS["yearnorm"]),
    ]
    n = len(series)
    h = 0.8 / n
    fig, ax = plt.subplots(figsize=(10, max(3.2, 0.45 * len(d) + 1.2)))
    y = np.arange(len(d))
    for i, (lab, vals, col) in enumerate(series):
        ax.barh(y + (i - (n - 1) / 2) * h, vals, height=h, label=lab, color=col)
    ax.set_yticks(y)
    ax.set_yticklabels([short(x) for x in d["group"]])
    ax.set_xlabel("share of findings (%)")
    ax.set_title(title)
    ax.legend(fontsize=8, loc="lower right")
    fig.savefig(path)
    plt.close(fig)

# year: lines
fig, ax = plt.subplots(figsize=(9, 4.8))
x = res_year.group.astype(int)
ax.plot(x, res_year.site_rate, "o-", color=COLORS["site"], label="Site published rate")
ax.plot(x, res_year.rate_count, "s--", color=COLORS["count"], label="Unweighted, recomputed")
ax.plot(x, res_year.rate_cites, "o-", color=COLORS["cites"], label="Citation-weighted")
ax.plot(x, res_year.rate_log, "o-", color=COLORS["log"], label="log(1+citations) weighted")
ax.set_xlabel("publication year")
ax.set_ylabel("per 10,000 PMC papers")
ax.set_title("Findings by publication year: unweighted vs citation-weighted")
ax.legend(fontsize=8)
fig.savefig(FIG / "by_year.png")
plt.close(fig)

grouped_bars(res_country.sort_values("site_rate", ascending=False), "By country of any author (countries with at least 5 findings)", FIG / "by_country.png")
grouped_bars(res_journal.sort_values("site_rate", ascending=False), "By journal (journals with at least 3 findings)", FIG / "by_journal.png", top=20)
grouped_bars(res_fundcountry.sort_values("site_rate", ascending=False), "By country of funding (at least 3 findings)", FIG / "by_funding_country.png")
grouped_bars(res_funder[res_funder.site_findings >= 5].sort_values("site_rate", ascending=False), "By funder (funders with at least 5 findings)", FIG / "by_funder.png", top=25)
grouped_bars(res_inst[res_inst.site_findings >= 5].sort_values("site_rate", ascending=False), "By institution (institutions with at least 5 findings)", FIG / "by_institution.png", top=25)
share_bars(res_corr.sort_values("site_corresponding", ascending=False), "Corresponding-author country: share of findings", FIG / "corresponding_country_share.png", top=17)
share_bars(res_seed.sort_values("findings", ascending=False), "Seeds: share of findings", FIG / "seed_share.png")
share_bars(res_lang.sort_values("findings", ascending=False), "Language of the matched generator: share of findings", FIG / "language_share.png")

fig, ax = plt.subplots(figsize=(8, 4.5))
x = res_seed42_year.group.astype(int)
ax.plot(x, res_seed42_year.share_count * 100, "o-", color=COLORS["count"], label="Unweighted")
ax.plot(x, res_seed42_year.share_cites * 100, "o-", color=COLORS["cites"], label="Citation-weighted")
ax.plot(x, res_seed42_year.share_log * 100, "o-", color=COLORS["log"], label="log(1+citations) weighted")
ax.set_ylabel("share of that year's findings labelled seed 42 (%)")
ax.set_xlabel("publication year")
ax.set_title("Seed 42 by publication year")
ax.legend(fontsize=8)
fig.savefig(FIG / "seed42_by_year.png")
plt.close(fig)

# China vs US ratio
fig, ax = plt.subplots(figsize=(7, 4.2))
labs = ["Site\npublished", "Unweighted\nrecomputed", "Citation-\nweighted", "log(1+citations)\nweighted", "Year-normalized\ncitations"]
vals = [site_cn / site_us] + [float(res_ratio[res_ratio.weighting == w].china_us_ratio.iloc[0]) for w in WEIGHTS]
cols = [COLORS["site"], COLORS["count"], COLORS["cites"], COLORS["log"], COLORS["yearnorm"]]
los = [np.nan] + [float(res_ratio[res_ratio.weighting == w].ratio_lo.iloc[0]) for w in WEIGHTS]
his = [np.nan] + [float(res_ratio[res_ratio.weighting == w].ratio_hi.iloc[0]) for w in WEIGHTS]
ax.bar(range(len(vals)), vals, color=cols)
for i, (v, lo, hi) in enumerate(zip(vals, los, his)):
    if lo == lo:
        ax.plot([i, i], [lo, hi], color="black", lw=1)
    ax.text(i, v + 0.08, f"{v:.2f}x", ha="center", fontsize=9)
ax.set_xticks(range(len(vals)))
ax.set_xticklabels(labs, fontsize=8)
ax.set_ylabel("China rate / US rate")
ax.set_title("China vs United States ratio under each weighting")
ax.axhline(1, color="#999", lw=0.8)
fig.savefig(FIG / "china_us_ratio.png")
plt.close(fig)
print("figures written")
