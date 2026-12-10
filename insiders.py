"""
Insider buying (SEC Form 4)
---------------------------
Finds open-market purchases of their own company's stock by officers and directors
of S&P 500 companies. Research (e.g. Lakonishok & Lee 2001; Cohen, Malloy & Pomorski
2012) found these purchases tend to precede better returns; insider SALES carry little
information (people sell for taxes, houses, diversification), so they're ignored.

The trigger, fixed in advance and used identically in the backtest and on the page:
  an officer or director bought at least $50,000 of stock on the open market
  (Form 4 transaction code "P"), in filings made in the last 60 days.

Live use (daily):     %env SEC_CONTACT=you@example.com   then   %run insiders.py
  -> insiders_latest.json   (insider_cache.json keeps filings already read, so later runs are fast)
Backtest use: fundamentals_backtest.py calls history() and trigger_table().
"""

import json
import os
import re
import time
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

import pandas as pd

WINDOW_DAYS = 60
MIN_VALUE = 50_000
LOOKBACK_DAYS = WINDOW_DAYS + 15
CACHE = "insider_cache.json"
OUT = "insiders_latest.json"
DATASETS_PAGE = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
TIME_BUDGET = 25 * 60          # stop fetching after this many seconds; the next run continues from the cache
PAUSE = 0.12                   # SEC asks for at most 10 requests a second


def session(contact):
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": f"SP500 dashboard {contact}", "Accept-Encoding": "gzip, deflate"})
    return s


def get(sess, url, tries=4, timeout=60, **kw):
    for k in range(tries):
        r = sess.get(url, timeout=timeout, **kw)
        time.sleep(PAUSE)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 * (k + 1))
            continue
        return r
    return r


# ---------------------------------------------------------------- Form 4 XML
def _t(el, path):
    x = el.find(path)
    return x.text.strip() if x is not None and x.text else None


def _flag(el, path):
    v = (_t(el, path) or "").lower()
    return v in ("1", "true")


def _f(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_form4(xml_text):
    """Open-market purchases by officers/directors in one Form 4. Returns a list of buys."""
    root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    if (_t(root, "documentType") or "").upper() not in ("4",):
        return []
    owners = []
    for o in root.findall("reportingOwner"):
        rel = o.find("reportingOwnerRelationship")
        if rel is None:
            continue
        director, officer = _flag(rel, "isDirector"), _flag(rel, "isOfficer")
        if not (director or officer):
            continue
        title = _t(rel, "officerTitle") if officer else None
        owners.append({"owner": _t(o, "reportingOwnerId/rptOwnerName") or "Insider",
                       "title": title or ("Director" if director else "Officer")})
    if not owners:
        return []
    buys = []
    for tr in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        if (_t(tr, "transactionCoding/transactionCode") or "").upper() != "P":
            continue
        if (_t(tr, "transactionAmounts/transactionAcquiredDisposedCode/value") or "").upper() != "A":
            continue
        sh = _f(_t(tr, "transactionAmounts/transactionShares/value"))
        px = _f(_t(tr, "transactionAmounts/transactionPricePerShare/value"))
        if not sh or not px or sh <= 0 or px <= 0:
            continue
        buys.append({"date": (_t(tr, "transactionDate/value") or "")[:10], "shares": sh, "price": px,
                     "value": round(sh * px, 2), **owners[0]})
    return buys


# ---------------------------------------------------------------- live: recent filings
def recent_filings(sess, cik, since):
    r = get(sess, f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    if r.status_code != 200:
        return []
    rec = r.json().get("filings", {}).get("recent", {})
    out = []
    for form, filed, acc, doc in zip(rec.get("form", []), rec.get("filingDate", []),
                                     rec.get("accessionNumber", []), rec.get("primaryDocument", [])):
        if form == "4" and filed >= since:
            out.append({"acc": acc, "filed": filed, "doc": doc})
    return out


def xml_url(cik, acc, doc):
    # primaryDocument is often the rendered page ("xslF345X05/form4.xml"); the raw XML has the same name one folder up
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc.split('/')[-1]}"


def load_cache(path=CACHE):
    if os.path.exists(path):
        try:
            with open(path) as fh:
                return json.load(fh)
        except Exception:  # noqa: BLE001
            pass
    return {}


def save_cache(cache, path=CACHE):
    with open(path, "w") as fh:
        json.dump(cache, fh)


def summarize(buys, asof, window=WINDOW_DAYS, min_value=MIN_VALUE):
    """buys: rows with filed, owner, title, date, value. Per company over the window ending at asof."""
    if not len(buys):
        return None
    b = buys[(buys["filed"] > asof - pd.Timedelta(days=window)) & (buys["filed"] <= asof)]
    if not len(b):
        return None
    per = b.groupby("owner")["value"].sum()
    if per.max() < min_value:
        return None
    top = (b.groupby(["owner", "title"], as_index=False)
             .agg(value=("value", "sum"), date=("date", "max"), price=("price", "mean"))
             .sort_values("value", ascending=False))
    return {"insiders": int((per > 0).sum()), "total": round(float(b["value"].sum())),
            "last_filed": str(b["filed"].max().date()),
            "buys": [{"owner": r.owner, "title": r.title, "value": round(float(r.value)), "date": r.date,
                      "price": round(float(r.price), 2)} for r in top.head(5).itertuples()]}


def live(contact, table=None, cache_path=CACHE, out=OUT, today=None):
    import fundamentals as F
    sess = session(contact)
    table = table if table is not None else F.sp500_table()
    today = pd.Timestamp(today or pd.Timestamp.now(tz="America/New_York").date())
    since = (today - pd.Timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    cache = {k: v for k, v in load_cache(cache_path).items() if v.get("filed", "") >= since}
    by_cik = table.groupby("cik")["ticker"].apply(list).to_dict()
    start, new, done = time.time(), 0, True
    for i, (cik, ticks) in enumerate(by_cik.items(), 1):
        if time.time() - start > TIME_BUDGET:
            done = False
            print(f"  time budget reached after {i - 1} companies; the next run continues from here")
            break
        try:
            for f in recent_filings(sess, cik, since):
                if f["acc"] in cache:
                    continue
                r = get(sess, xml_url(cik, f["acc"], f["doc"]))
                buys = parse_form4(r.text) if r.status_code == 200 else []
                cache[f["acc"]] = {"cik": int(cik), "filed": f["filed"], "buys": buys}
                new += 1
                if new % 200 == 0:
                    save_cache(cache, cache_path)
        except Exception as e:  # noqa: BLE001
            print(f"  {ticks[0]}: skipped ({e})")
        if i % 100 == 0:
            print(f"  {i} / {len(by_cik)} companies, {new} new filings read")
    save_cache(cache, cache_path)
    rows = [{**b, "cik": v["cik"], "filed": pd.Timestamp(v["filed"])} for v in cache.values() for b in v["buys"]]
    buys = pd.DataFrame(rows, columns=["cik", "filed", "owner", "title", "date", "value", "price", "shares"])
    names = dict(zip(table["ticker"], table["name"]))
    companies = {}
    for cik, g in buys.groupby("cik"):
        s = summarize(g, today)
        if s:
            for t in by_cik.get(cik, []):
                companies[t] = {**s, "cik": int(cik), "name": names.get(t, t)}
    payload = {"asof": str(today.date()), "window": WINDOW_DAYS, "min_value": MIN_VALUE, "complete": done,
               "filings_read": len(cache), "companies": companies}
    with open(out, "w") as fh:
        json.dump(payload, fh)
    print(f"Insider buying: {len(companies)} S&P 500 stocks triggered in the last {WINDOW_DAYS} days "
          f"({len(cache)} Form 4 filings checked{'' if done else ', partial'}). Saved {out}")
    return payload


# ---------------------------------------------------------------- history: SEC quarterly data sets
def zip_urls(sess):
    html = get(sess, DATASETS_PAGE).text
    out = {}
    for href, y, q in re.findall(r'href="([^"]*?(\d{4})q([1-4])_form345\.zip)"', html, flags=re.I):
        out[(int(y), int(q))] = href if href.startswith("http") else "https://www.sec.gov" + href
    return out


def _member(z, stem):
    for n in z.namelist():
        if n.upper().split("/")[-1].startswith(stem.upper() + "."):
            return n
    raise KeyError(stem)


def _tsv(z, stem, cols):
    import csv
    with z.open(_member(z, stem)) as fh:
        return pd.read_csv(fh, sep="\t", usecols=lambda c: c in cols, dtype=str, quoting=csv.QUOTE_NONE,
                           on_bad_lines="skip", encoding="utf-8", encoding_errors="replace", low_memory=False)


def purchases_from_zip(content, ciks):
    """One quarterly data set -> officer/director open-market purchases at the given issuers."""
    z = zipfile.ZipFile(BytesIO(content))
    sub = _tsv(z, "SUBMISSION", {"ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK"})
    doc = sub["DOCUMENT_TYPE"].fillna("").str.upper().str.replace("FORM", "").str.strip()
    sub = sub[doc == "4"].copy()
    sub["cik"] = pd.to_numeric(sub["ISSUERCIK"], errors="coerce")
    sub = sub[sub["cik"].isin(ciks)]
    own = _tsv(z, "REPORTINGOWNER", {"ACCESSION_NUMBER", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP", "RPTOWNER_TITLE"})
    rel = own["RPTOWNER_RELATIONSHIP"].fillna("").str.upper()
    own = own[rel.str.contains("DIRECTOR") | rel.str.contains("OFFICER")].drop_duplicates("ACCESSION_NUMBER")
    nd = _tsv(z, "NONDERIV_TRANS", {"ACCESSION_NUMBER", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES",
                                    "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"})
    nd = nd[(nd["TRANS_CODE"].fillna("").str.upper() == "P") & (nd["TRANS_ACQUIRED_DISP_CD"].fillna("").str.upper() == "A")].copy()
    nd["shares"] = pd.to_numeric(nd["TRANS_SHARES"], errors="coerce")
    nd["price"] = pd.to_numeric(nd["TRANS_PRICEPERSHARE"], errors="coerce")
    nd = nd[(nd["shares"] > 0) & (nd["price"] > 0)]
    m = nd.merge(sub, on="ACCESSION_NUMBER").merge(own, on="ACCESSION_NUMBER")
    if not len(m):
        return pd.DataFrame(columns=["cik", "filed", "owner", "value"])
    return pd.DataFrame({"cik": m["cik"].astype(int),
                         "filed": pd.to_datetime(m["FILING_DATE"], format="%d-%b-%Y", errors="coerce"),
                         "owner": m["RPTOWNERNAME"].fillna("Insider"),
                         "value": m["shares"] * m["price"]}).dropna(subset=["filed"])


def history(sess, ciks, start="2011-07-01", end=None):
    """All officer/director purchases at these issuers, from the SEC's quarterly data sets."""
    urls = zip_urls(sess)
    s = pd.Timestamp(start)
    want = sorted(k for k in urls if (k[0], k[1]) >= (s.year, (s.month - 1) // 3 + 1))
    if end is not None:
        e = pd.Timestamp(end)
        want = [k for k in want if (k[0], k[1]) <= (e.year, (e.month - 1) // 3 + 1)]
    parts = []
    for k in want:
        try:
            r = get(sess, urls[k], timeout=300)
            if r.status_code == 200:
                parts.append(purchases_from_zip(r.content, set(ciks)))
                print(f"  insider data {k[0]} Q{k[1]}: {len(parts[-1])} purchases")
        except Exception as e:  # noqa: BLE001
            print(f"  insider data {k[0]} Q{k[1]} skipped ({e})")
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["cik", "filed", "owner", "value"])


def trigger_table(purchases, dates, window=WINDOW_DAYS, min_value=MIN_VALUE):
    """For each date: issuers where one officer/director bought >= min_value in filings within the window.
    Returns DataFrame [date, cik, insiders, total] for triggered issuers only (filed on or before the date)."""
    out = []
    p = purchases.sort_values("filed")
    for d in pd.to_datetime(pd.Index(dates)):
        w = p[(p["filed"] > d - pd.Timedelta(days=window)) & (p["filed"] <= d)]
        if not len(w):
            continue
        per = w.groupby(["cik", "owner"])["value"].sum().reset_index()
        g = per.groupby("cik").agg(top=("value", "max"), insiders=("owner", "nunique"), total=("value", "sum"))
        g = g[g["top"] >= min_value]
        for cik, r in g.iterrows():
            out.append({"date": d, "cik": int(cik), "insiders": int(r.insiders), "total": float(r.total)})
    return pd.DataFrame(out, columns=["date", "cik", "insiders", "total"])


def main():
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if "@" not in contact:
        print("Set your contact email first (the SEC requires it). In Jupyter:  %env SEC_CONTACT=you@example.com")
        return
    live(contact)


if __name__ == "__main__":
    main()
