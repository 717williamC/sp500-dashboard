"""
S&P 500 Fundamentals
--------------------
Pulls every S&P 500 company's reported financials from SEC EDGAR (free,
official 10-K / 10-Q data), adds today's prices, and scores each company
against the other companies in its own sector on:

  * Value      earnings yield, free-cash-flow yield, EBITDA / EV, sales / price, book / price
  * Quality    ROIC, ROE, operating margin, gross margin, cash conversion, margin stability
  * Strength   interest coverage, net debt / EBITDA, current ratio, debt / equity
  * Growth     revenue growth (1y, 3y), earnings growth (1y, 3y; net income, so stock splits don't distort it)

Banks, insurers and other Financials are scored on P/E, P/B, ROE, debt / equity
and growth only (EV/EBITDA, margins and current ratio don't apply to them).

The SEC asks every request to include a contact email. This script reads it
from the SEC_CONTACT environment variable (on GitHub: a repository secret).
In Jupyter, set it once per session before running:
    %env SEC_CONTACT=you@example.com

Output: fundamentals.html (its own page, separate from the technical dashboard)
and fundamentals_cache.json (the raw SEC numbers, refreshed weekly).

Run in Jupyter (same folder as this file):
    %run fundamentals.py            # fetch from the SEC + build the page (~3-6 min)
    %run fundamentals.py --build    # rebuild the page from the cache with today's prices
    %run fundamentals.py --fetch    # only refresh the SEC cache
"""

import argparse
import json
import os
import time
from datetime import date, datetime, timedelta
from io import StringIO

import numpy as np
import pandas as pd

CACHE = "fundamentals_cache.json"
OUT_HTML = "fundamentals.html"
TAX = 0.21

CONCEPTS = {   # first tag a company reports wins
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                "RevenuesNetOfInterestExpense"],
    "cogs": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
    "gross": ["GrossProfit"],
    "opinc": ["OperatingIncomeLoss"],
    "netinc": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
           "DepreciationAmortizationAndAccretionNet", "Depreciation"],
    "interest": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt",
                 "InterestAndDebtExpense"],
    "dilshares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    # balance sheet (point in time)
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "assets": ["Assets"],
    "curassets": ["AssetsCurrent"],
    "curliab": ["LiabilitiesCurrent"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "ltdebt": ["LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"],
    "stdebt": ["LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "shortborrow": ["ShortTermBorrowings", "CommercialPaper"],
}
FLOWS = ["revenue", "cogs", "gross", "opinc", "netinc", "eps", "ocf", "capex", "da", "interest", "dilshares"]
STOCKS = ["equity", "assets", "curassets", "curliab", "cash", "ltdebt", "stdebt", "shortborrow"]
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "40-F"}


# --------------------------------------------------------------------------
# SEC EDGAR
# --------------------------------------------------------------------------
def sp500_table():
    import requests
    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    html = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30).text
    t = pd.read_html(StringIO(html))[0]
    t = t.rename(columns={"Symbol": "ticker", "Security": "name", "GICS Sector": "sector",
                          "GICS Sub-Industry": "industry", "CIK": "cik"})
    t["ticker"] = t["ticker"].str.replace(".", "-", regex=False)
    return t[["ticker", "name", "sector", "industry", "cik"]]


def fetch_facts(cik, session):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
    for attempt in range(4):
        r = session.get(url, timeout=60)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 404:
            return None
        time.sleep(2 * (attempt + 1))
    return None


def _d(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def _units(facts, tags, prefer=("USD", "USD/shares", "shares"), asof=None):
    """All rows for a concept across its alternative tags, each marked with the tag's priority (0 = preferred).
    Companies switch tags over the years (e.g. to the ASC 606 revenue tag in 2018), so every tag is kept
    and, period by period, the preferred tag wins. With `asof`, only filings made by that date are used."""
    out = []
    for ns in ("us-gaap", "ifrs-full"):
        block = facts.get("facts", {}).get(ns, {})
        for p, tag in enumerate(tags):
            if tag not in block:
                continue
            units = block[tag].get("units", {})
            for u in prefer:
                rows = units.get(u)
                if rows:
                    for x in rows:
                        if x.get("form") in FORMS and (asof is None or x.get("filed", "") <= asof):
                            out.append({**x, "p": p})
                    break
    return out


def _better(new, old):
    """Preferred tag first; within a tag, the latest filing (restatements win)."""
    return old is None or new["p"] < old["p"] or (new["p"] == old["p"] and new.get("filed", "") > old.get("filed", ""))


def flow_series(rows):
    """One value per period, then split into fiscal years and year-to-date periods."""
    best = {}
    for x in rows:
        if "start" not in x:
            continue
        key = (x["start"], x["end"])
        if _better(x, best.get(key)):
            best[key] = x
    annual, ytd = {}, []
    for (s, e), x in best.items():
        days = (_d(e) - _d(s)).days
        if 350 <= days <= 380:
            if e not in annual or _better(x, annual[e]):
                annual[e] = x
        elif 80 <= days < 350:
            ytd.append((_d(s), _d(e), x["val"]))
    return {e: annual[e]["val"] for e in sorted(annual)}, ytd


def ttm(annual, ytd):
    """Trailing twelve months = last fiscal year + this year's year-to-date - last year's same period.
    Falls back to the last fiscal year when no matching quarter is found."""
    if not annual:
        return None, None
    fy_end = _d(list(annual)[-1])
    fy_val = list(annual.values())[-1]
    cur = [(s, e, v) for s, e, v in ytd if e > fy_end and 0 <= (s - fy_end).days <= 10]
    if not cur:
        return fy_val, fy_end.isoformat()
    s, e, v = max(cur, key=lambda z: z[1])
    prev_end, prev_start = e - timedelta(days=365), s - timedelta(days=365)
    prev = [pv for ps, pe, pv in ytd if abs((pe - prev_end).days) <= 10 and abs((ps - prev_start).days) <= 10]
    if not prev:
        return fy_val, fy_end.isoformat()
    return fy_val + v - prev[0], e.isoformat()


def stock_latest(rows):
    """Latest balance-sheet value (preferred tag, latest filing for each date)."""
    best = {}
    for x in rows:
        if "start" in x:
            continue
        if _better(x, best.get(x["end"])):
            best[x["end"]] = x
    if not best:
        return None, None
    e = max(best)
    return best[e]["val"], e


def shares_outstanding(facts, asof=None):
    """Cover-page share count from the latest filing (as of `asof`), summed across share classes."""
    rows = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    rows = [x for x in rows if asof is None or x.get("filed", "") <= asof]
    if not rows:
        return None, None
    last_filed = max(x.get("filed", "") for x in rows)
    latest = [x for x in rows if x.get("filed", "") == last_filed]
    end = max(x["end"] for x in latest)
    vals = [x["val"] for x in latest if x["end"] == end]
    return (float(sum(vals)) if vals else None), end


def extract(facts, asof=None):
    """Everything the page needs from one company's SEC facts, as plain numbers.
    With `asof` (YYYY-MM-DD), uses only what had been filed by that date (for backtests)."""
    out = {"annual": {}, "ttm": {}, "bs": {}}
    for k in FLOWS:
        annual, ytd = flow_series(_units(facts, CONCEPTS[k], asof=asof))
        if annual:
            out["annual"][k] = dict(list(annual.items())[-6:])
        if k != "dilshares":
            v, end = ttm(annual, ytd)
            if v is not None:
                out["ttm"][k] = v
                if k == "revenue":
                    out["ttm_end"] = end
    for k in STOCKS:
        v, end = stock_latest(_units(facts, CONCEPTS[k], asof=asof))
        if v is not None:
            out["bs"][k] = v
            if k == "equity":
                out["bs_end"] = end
    out["shares"], out["shares_end"] = shares_outstanding(facts, asof)
    if "gross" not in out["ttm"] and "revenue" in out["ttm"] and "cogs" in out["ttm"]:
        out["ttm"]["gross"] = out["ttm"]["revenue"] - out["ttm"]["cogs"]
    return out


def fetch_all(table, contact, cache_path=CACHE):
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": f"SP500 dashboard {contact}", "Accept-Encoding": "gzip, deflate"})
    data, failed = {}, []
    ciks = table.drop_duplicates("cik")
    for i, r in enumerate(ciks.itertuples(), 1):
        try:
            facts = fetch_facts(r.cik, s)
            if facts:
                data[str(int(r.cik))] = extract(facts)
            else:
                failed.append(r.ticker)
        except Exception:  # noqa: BLE001
            failed.append(r.ticker)
        if i % 50 == 0:
            print(f"  {i} / {len(ciks)} companies")
        time.sleep(0.12)                 # SEC limit is 10 requests per second
    payload = {"fetched": date.today().isoformat(), "companies": data}
    with open(cache_path, "w") as fh:
        json.dump(payload, fh)
    print(f"Fetched {len(data)} companies from the SEC; {len(failed)} failed{': ' + ', '.join(failed[:20]) if failed else ''}")
    return payload


# --------------------------------------------------------------------------
# Metrics and scores
# --------------------------------------------------------------------------
def _ok(x):
    return x is not None and not (isinstance(x, float) and (np.isnan(x) or np.isinf(x)))


def _div(a, b):
    if not _ok(a) or not _ok(b) or b == 0:
        return np.nan
    return a / b


def _cagr(series, years):
    vals = list(series.values())
    if len(vals) < years + 1:
        return np.nan
    a, b = vals[-1 - years], vals[-1]
    if not _ok(a) or not _ok(b) or a <= 0 or b <= 0:
        return np.nan
    return (b / a) ** (1 / years) - 1


def _share_change(dil):
    """3-year change in diluted share count; a jump of 1.8x or more (or a drop to 0.55x) is a stock split, not dilution."""
    if len(dil) < 4 or not dil[-4]:
        return np.nan
    r = dil[-1] / dil[-4]
    return np.nan if r >= 1.8 or r <= 0.55 else r - 1


EQUAL_WEIGHTS = {"Value": 0.25, "Quality": 0.25, "Strength": 0.25, "Growth": 0.25}
# Metrics that don't apply to banks, insurers and other Financials (excluded for them, not treated as missing)
NOT_FOR_FINANCIALS = {"ps", "ebitda_ev", "fcf_yield", "op_m", "gross_m", "roic", "cash_conv", "margin_stab",
                      "int_cov", "netdebt_ebitda", "cur_ratio"}
MIN_OOS_IC = 0.02        # a calibrated weighting must show at least this rank correlation on unseen data...
MIN_OOS_GAIN = 0.01      # ...and beat equal weights by at least this much, or it's treated as noise


def calibration_ok(cal):
    """Use calibrated weights only if they show a real edge out of sample, not a rounding-error improvement."""
    try:
        o = cal["ic_out"]
        return o["calibrated"] >= MIN_OOS_IC and o["calibrated"] - o["equal"] >= MIN_OOS_GAIN
    except (KeyError, TypeError):
        return False


def compute(table, cache, prices, weights=None):
    rows = []
    comp = cache["companies"]
    for r in table.itertuples():
        c = comp.get(str(int(r.cik)))
        if not c:
            continue
        t, bs, an = c["ttm"], c["bs"], c["annual"]
        fin = r.sector == "Financials"
        price = prices.get(r.ticker, np.nan)
        sh = c.get("shares")
        mcap = price * sh if _ok(sh) and _ok(price) else np.nan
        debt = sum((bs.get(k) or 0) for k in ("ltdebt", "stdebt", "shortborrow"))
        cash = bs.get("cash") or 0
        ni, rev, op, eq = t.get("netinc"), t.get("revenue"), t.get("opinc"), bs.get("equity")
        ebitda = op + (t.get("da") or 0) if _ok(op) else np.nan
        ev = mcap + debt - cash if _ok(mcap) else np.nan
        fcf = t["ocf"] - (t.get("capex") or 0) if _ok(t.get("ocf")) else np.nan
        invested = debt + (eq or 0) - cash
        orv, oop = an.get("revenue", {}), an.get("opinc", {})
        common = [e for e in oop if e in orv]
        op_m_hist = [oop[e] / orv[e] for e in common if orv[e]]
        dil = list(an.get("dilshares", {}).values())

        m = {
            "ticker": r.ticker, "name": r.name, "sector": r.sector, "industry": r.industry,
            "price": price, "mcap": mcap, "fin": fin, "period": c.get("ttm_end"),
            # valuation
            "pe": _div(mcap, ni) if _ok(ni) and ni > 0 else np.nan,
            "ey": _div(ni, mcap),
            "pb": _div(mcap, eq) if _ok(eq) and eq > 0 else np.nan,
            "ps": np.nan if fin else _div(mcap, rev),
            "ev_ebitda": _div(ev, ebitda) if not fin and _ok(ebitda) and ebitda > 0 else np.nan,
            "ebitda_ev": np.nan if fin else _div(ebitda, ev),
            "fcf_yield": np.nan if fin else _div(fcf, mcap),
            # quality
            "gross_m": np.nan if fin else _div(t.get("gross"), rev),
            "op_m": np.nan if fin else _div(op, rev),
            "net_m": _div(ni, rev),
            "roe": _div(ni, eq) if _ok(eq) and eq > 0 else np.nan,
            "roic": _div(op * (1 - TAX), invested) if not fin and _ok(op) and invested > 0 else np.nan,
            "cash_conv": _div(t.get("ocf"), ni) if not fin and _ok(ni) and ni > 0 else np.nan,
            "margin_stab": -float(np.std(op_m_hist)) if len(op_m_hist) >= 3 and not fin else np.nan,
            # strength
            "int_cov": _div(op, t.get("interest")) if not fin else np.nan,
            "netdebt_ebitda": _div(debt - cash, ebitda) if not fin and _ok(ebitda) and ebitda > 0 else np.nan,
            "cur_ratio": np.nan if fin else _div(bs.get("curassets"), bs.get("curliab")),
            "debt_eq": _div(debt, eq) if _ok(eq) and eq > 0 else np.nan,
            # growth
            "rev_g1": _cagr(orv, 1), "rev_g3": _cagr(orv, 3),
            "eps_g1": _cagr(an.get("netinc", {}), 1), "eps_g3": _cagr(an.get("netinc", {}), 3),   # earnings growth (net income: unaffected by stock splits)
            "op_m_chg": (op_m_hist[-1] - float(np.mean(op_m_hist[-4:-1]))) if len(op_m_hist) >= 4 and not fin else np.nan,
            "share_chg3": _share_change(dil),
            "fcf": fcf, "ni": ni if _ok(ni) else np.nan, "rev": rev,
            "hist": {k: an.get(k, {}) for k in ("revenue", "opinc", "netinc", "eps", "ocf", "capex")},
        }
        rows.append(m)
    df = pd.DataFrame(rows).set_index("ticker")
    num = [c for c in df.columns if c not in ("name", "sector", "industry", "period", "hist", "fin")]
    df[num] = df[num].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)

    # ---- sector-relative percentile scores (0-100, higher = better) ----
    def pct(col, higher=True):
        x = df[col] if higher else -df[col]
        return x.groupby(df["sector"]).rank(pct=True) * 100

    parts = {
        "Value": [("ey", True), ("fcf_yield", True), ("ebitda_ev", True), ("ps", False), ("pb", False)],
        "Quality": [("roic", True), ("roe", True), ("op_m", True), ("gross_m", True), ("cash_conv", True), ("margin_stab", True)],
        "Strength": [("int_cov", True), ("netdebt_ebitda", False), ("cur_ratio", True), ("debt_eq", False)],
        "Growth": [("rev_g1", True), ("rev_g3", True), ("eps_g1", True), ("eps_g3", True)],
    }
    need = np.where(df["fin"], 1, 2)                # minimum metrics actually reported to get a score
    for score, cols in parts.items():
        ranks = pd.concat([pct(c, h) for c, h in cols], axis=1)
        ranks.columns = [c for c, _ in cols]
        # Which metrics apply to each company: banks/insurers skip the industrial-company metrics.
        applies = pd.DataFrame({c: ~df["fin"] if c in NOT_FOR_FINANCIALS else True for c, _ in cols}, index=df.index)
        have = ranks.notna() & applies
        # A metric that applies but wasn't reported counts as average (50th percentile), not skipped,
        # so a company can't score high just because its weak numbers are missing.
        filled = ranks.where(have, 50.0).where(applies)
        df[score] = filled.mean(axis=1).where(have.sum(axis=1) >= need)
        df[score + "_cov"] = [f"{h} of {a}" for h, a in zip(have.sum(axis=1), applies.sum(axis=1))]
    w = pd.Series(weights or EQUAL_WEIGHTS).reindex(list(parts)).fillna(0)
    sc = df[list(parts)]
    wsum = sc.notna().mul(w, axis=1).sum(axis=1)
    df["Overall"] = (sc.fillna(0).mul(w, axis=1).sum(axis=1) / wsum.replace(0, np.nan)).where(sc.notna().sum(axis=1) >= 3)
    df["rank"] = df["Overall"].rank(ascending=False, method="min")
    df["sector_rank"] = df.groupby("sector")["Overall"].rank(ascending=False, method="min")

    # ---- red flags ----
    def flags(m):
        f = []
        if _ok(m["ni"]) and m["ni"] < 0:
            f.append("Losing money")
        if _ok(m["op_m_chg"]) and m["op_m_chg"] < -0.03:
            f.append("Margin down 3+ pts")
        if _ok(m["netdebt_ebitda"]) and m["netdebt_ebitda"] > 4:
            f.append("Net debt > 4x EBITDA")
        if _ok(m["int_cov"]) and m["int_cov"] < 3:
            f.append("Interest coverage < 3x")
        if _ok(m["cash_conv"]) and m["cash_conv"] < 0.7:
            f.append("Weak cash conversion")
        if _ok(m["fcf"]) and not m["fin"] and m["fcf"] < 0:
            f.append("Negative free cash flow")
        if _ok(m["rev_g1"]) and m["rev_g1"] < -0.05:
            f.append("Revenue down 5%+")
        if _ok(m["share_chg3"]) and m["share_chg3"] > 0.10:
            f.append("Shares up 10%+ in 3y")
        return f
    df["flags"] = [flags(m) for _, m in df.iterrows()]
    return df


# --------------------------------------------------------------------------
# Prices
# --------------------------------------------------------------------------
def latest_prices(tickers):
    import yfinance as yf
    data = yf.download(list(tickers), period="5d", interval="1d", auto_adjust=False,
                       progress=False, threads=True, group_by="column")
    close = data["Close"].ffill().iloc[-1]
    return close.to_dict(), str(data.index[-1].date())


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------
def _clean(v, nd=4):
    if v is None:
        return None
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, float, np.floating, np.integer)):
        return None if pd.isna(v) or np.isinf(v) else round(float(v), nd)
    return v


def build_page(df, asof, fetched, path=OUT_HTML, backtest=None, weights_used=None):
    cols = ["name", "sector", "industry", "price", "mcap", "fin", "period", "pe", "pb", "ps", "ev_ebitda", "fcf_yield",
            "gross_m", "op_m", "net_m", "roe", "roic", "cash_conv", "int_cov", "netdebt_ebitda", "cur_ratio",
            "debt_eq", "rev_g1", "rev_g3", "eps_g1", "eps_g3", "op_m_chg", "share_chg3",
            "Value", "Quality", "Strength", "Growth", "Overall", "rank", "sector_rank",
            "Value_cov", "Quality_cov", "Strength_cov", "Growth_cov"]
    rows = []
    for t, r in df.iterrows():
        d = {"t": t, **{c: _clean(r[c]) for c in cols}, "flags": list(r["flags"])}
        d["hist"] = {k: {e: _clean(v, 4) for e, v in s.items()} for k, s in r["hist"].items()}
        rows.append(d)
    keys = ["pe", "ev_ebitda", "fcf_yield", "op_m", "roe", "rev_g1"]
    med = df.groupby("sector")[keys].median()
    sectors = [{"s": s, **{c: _clean(med.loc[s, c]) for c in keys}, "n": int((df["sector"] == s).sum())} for s in med.index]
    mkt = {c: _clean(df[c].median()) for c in keys}
    bt = None
    if backtest:
        bt = {k: backtest.get(k) for k in ("period", "split", "scores", "calibration", "portfolio", "portfolio_calibrated")}
    payload = {"asof": asof, "fetched": fetched, "rows": rows, "sectors": sectors, "mkt": mkt,
               "bt": bt, "weights": weights_used or EQUAL_WEIGHTS}
    html = PAGE.replace("__DATA__", json.dumps(payload, default=str).replace("</", "<\\/"))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)


def export_fundamentals(df, asof, path="fundamentals_latest.json"):
    """Per-company scores and key metrics for the Watchlist page (watchlist.py)."""
    keep = ["name", "sector", "mcap", "fin", "pe", "fcf_yield", "roic", "roe", "op_m", "rev_g1", "netdebt_ebitda",
            "int_cov", "Value", "Quality", "Strength", "Growth", "Overall", "sector_rank"]
    out = {t: {**{k: _clean(r[k]) for k in keep}, "flags": list(r["flags"])} for t, r in df.iterrows()}
    with open(path, "w") as fh:
        json.dump({"asof": asof, "companies": out}, fh, default=str)


def main():
    p = argparse.ArgumentParser(description="S&P 500 fundamentals")
    p.add_argument("--fetch", action="store_true", help="only refresh the SEC cache")
    p.add_argument("--build", action="store_true", help="only rebuild the page from the cache")
    a = p.parse_args()
    do_fetch = a.fetch or not a.build
    do_build = a.build or not a.fetch

    print("Loading the S&P 500 list...")
    table = sp500_table()
    if do_fetch:
        contact = os.environ.get("SEC_CONTACT", "").strip()
        if "@" not in contact:
            print("Set your contact email first (the SEC requires it). In Jupyter:  %env SEC_CONTACT=you@example.com")
            return
        print(f"Downloading financials for {table['cik'].nunique()} companies from SEC EDGAR (a few minutes)...")
        fetch_all(table, contact)
    if do_build:
        if not os.path.exists(CACHE):
            print(f"No {CACHE} yet: run once without --build first.")
            return
        with open(CACHE) as fh:
            cache = json.load(fh)
        print("Downloading latest prices...")
        prices, asof = latest_prices(table["ticker"])
        bt, weights = None, None
        if os.path.exists("fundamentals_backtest.json"):
            with open("fundamentals_backtest.json") as fh:
                bt = json.load(fh)
            cal = bt.get("calibration", {})
            cal["use"] = calibration_ok(cal)          # re-check with the strict rule, whatever the file says
            if cal["use"]:
                weights = cal.get("weights")
                print(f"Using calibrated weights from the backtest: {weights}")
            else:
                print("Calibrated weights showed no real out-of-sample edge; keeping equal weights.")
        df = compute(table, cache, prices, weights)
        build_page(df, asof, cache.get("fetched", ""), backtest=bt, weights_used=weights)
        export_fundamentals(df, asof)
        top = df.sort_values("Overall", ascending=False).head(10)
        print("\nTop 10 by overall score:")
        print(top[["name", "sector", "Value", "Quality", "Strength", "Growth", "Overall"]].round(0).to_string())
        print(f"\nSaved: {os.path.abspath(OUT_HTML)}")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>S&amp;P 500 Fundamentals</title>
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="#0b1020">
<style>
:root{
  --bg:#f5f6f8; --panel:#ffffff; --ink:#111827; --muted:#6b7280; --faint:#9ca3af; --line:#e5e7eb; --soft:#f3f4f6;
  --up:#047857; --up-bg:#e7f6ef; --dn:#b91c1c; --dn-bg:#fdeeee; --accent:#0f766e; --accent-soft:#e3f3f1; --accent-ink:#fff;
  --tech:#1e3a8a; --shadow:0 1px 2px rgba(16,24,40,.04),0 1px 3px rgba(16,24,40,.06);
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --accent:#2dd4bf; --accent-soft:#11302d; --accent-ink:#0b0f19;
  --tech:#8fb0ff; --shadow:none;
}}
:root[data-theme="dark"]{
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --accent:#2dd4bf; --accent-soft:#11302d; --accent-ink:#0b0f19;
  --tech:#8fb0ff; --shadow:none;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1240px;margin:0 auto;padding:22px 16px 56px}
.num{font-variant-numeric:tabular-nums}
.switch{display:inline-flex;flex-wrap:wrap;max-width:100%;background:var(--soft);border:1px solid var(--line);border-radius:99px;padding:3px;margin-bottom:16px}
.switch a{padding:6px 14px;border-radius:99px;font-weight:600;font-size:13px;color:var(--muted);text-decoration:none}
.switch a.on{background:var(--accent);color:var(--accent-ink)}
.switch a:not(.on):hover{color:var(--ink)}
@media (max-width:420px){.switch a{padding:6px 9px;font-size:12.5px}}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
h1{font-size:24px;line-height:1.2;margin:0;letter-spacing:-.02em}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
.iconbtn{background:var(--panel);border:1px solid var(--line);color:var(--muted);border-radius:8px;padding:6px 10px;font:inherit;font-size:13px;cursor:pointer}
.pulse{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:1px;margin:18px 0 20px;background:var(--line);border:1px solid var(--line);border-radius:12px;overflow:hidden;box-shadow:var(--shadow)}
.pulse div{background:var(--panel);padding:10px 14px}
.pulse .k{font-size:12px;color:var(--muted)}
.pulse .v{font-size:20px;font-weight:700;letter-spacing:-.01em}
.tabs{display:inline-flex;flex-wrap:wrap;background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:3px;gap:2px;margin-bottom:16px}
.tab{border:0;background:transparent;color:var(--muted);font:inherit;font-weight:600;font-size:13px;padding:7px 13px;border-radius:7px;cursor:pointer}
.tab.on{background:var(--panel);color:var(--ink);box-shadow:var(--shadow)}
.intro{color:var(--muted);margin:0 0 14px;max-width:760px}
.tools{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
input,select{background:var(--panel);border:1px solid var(--line);color:var(--ink);border-radius:8px;padding:7px 10px;font:inherit;font-size:13px}
input{flex:1;min-width:180px}
.tbl{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel);box-shadow:var(--shadow)}
table{width:100%;border-collapse:collapse;font-size:13px}
th{position:sticky;top:0;background:var(--soft);text-align:right;font-weight:600;color:var(--muted);padding:9px 10px;white-space:nowrap;cursor:pointer;user-select:none;border-bottom:1px solid var(--line);font-size:12px}
th.l,td.l{text-align:left} th.sorted{color:var(--ink)}
td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
tbody tr{cursor:pointer}
tbody tr:hover{background:var(--soft)}
tr:last-child td{border-bottom:none}
.tk{color:var(--accent);font-weight:700}
.name{max-width:210px;overflow:hidden;text-overflow:ellipsis;color:var(--muted)}
.sc{display:inline-block;min-width:34px;text-align:center;border-radius:6px;padding:1px 6px;font-weight:650;font-size:12px}
.barcell{display:flex;align-items:center;gap:8px;justify-content:flex-end}
.bar{width:70px;height:6px;background:var(--soft);border-radius:99px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--accent);border-radius:99px}
.good{color:var(--up)} .bad{color:var(--dn)} .meh{color:var(--faint)}
.pill{display:inline-block;border-radius:6px;padding:1px 7px;font-size:12px;font-weight:600;background:var(--dn-bg);color:var(--dn);margin:1px 2px}
.foot{color:var(--faint);font-size:12px;margin-top:12px}
.view{display:none}.view.on{display:block}
.h3{font-size:14px;font-weight:650;margin:4px 0 10px}
.mb{margin-bottom:18px}
/* detail drawer */
.scrim{position:fixed;inset:0;background:rgba(0,0,0,.35);display:none;z-index:10}
.scrim.on{display:block}
.drawer{position:fixed;top:0;right:0;bottom:0;width:min(560px,100%);background:var(--bg);border-left:1px solid var(--line);z-index:11;transform:translateX(100%);transition:transform .2s ease;overflow-y:auto;padding:20px 18px 40px}
.drawer.on{transform:none}
.dhead{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}
.dhead h2{margin:0;font-size:20px;letter-spacing:-.01em}
.close{border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:8px;font:inherit;padding:4px 10px;cursor:pointer}
.scores{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:14px 0}
.scores>div{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px 10px}
.scores .sc{font-size:16px;padding:2px 8px}
.scores .k{font-size:11px;color:var(--muted)}
.scores .v{font-size:20px;font-weight:700}
.scores .cov{font-size:11px;color:var(--faint);margin-top:2px}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 18px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:6px 12px;margin-bottom:14px}
.kv{display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid var(--line);font-size:13px}
.kv span:first-child{color:var(--muted)}
.kv small{color:var(--faint);font-weight:400}
.chart{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin-bottom:14px}
.btp{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:18px;box-shadow:var(--shadow)}
.btp h3{margin:0 0 2px;font-size:15px}
.btp .sub{margin:0 0 10px}
.btgrid{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:16px;align-items:start}
.btgrid .tbl{box-shadow:none}
.vd{font-weight:600}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin-top:6px}
.legend i{display:inline-block;width:14px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px}
.btnote{font-size:13px;color:var(--muted);margin-top:10px}
@media (max-width:900px){.btgrid{grid-template-columns:minmax(0,1fr)}}
@media (max-width:900px){.pulse{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:520px){.pulse{grid-template-columns:repeat(2,minmax(0,1fr))}.scores{grid-template-columns:repeat(3,minmax(0,1fr))}.grid2{grid-template-columns:1fr}h1{font-size:20px}}
</style>
</head>
<body>
<div class="wrap">
  <nav class="switch"><a href="index.html">Technical</a><a class="on" href="#">Fundamental</a><a href="watchlist.html">Watchlist</a><a href="weekly.html">Weekly</a></nav>
  <header>
    <div><h1>S&amp;P 500 Fundamentals</h1><div class="sub" id="asof"></div></div>
    <button class="iconbtn" id="theme" title="Toggle light/dark">◐ Theme</button>
  </header>
  <div class="pulse num" id="pulse"></div>

  <nav class="tabs">
    <button class="tab on" data-v="rank">Rankings</button>
    <button class="tab" data-v="val">Valuation</button>
    <button class="tab" data-v="qual">Quality &amp; Strength</button>
    <button class="tab" data-v="grow">Growth</button>
    <button class="tab" data-v="flags">Red Flags</button>
  </nav>

  <section class="view on" id="v-rank">
    <p class="intro">Each company is scored 0–100 against the other companies in its own sector on four things: <b>Value</b> (how cheap), <b>Quality</b> (how profitable and steady), <b>Strength</b> (balance sheet) and <b>Growth</b>. <span id="wnote">Overall is their average.</span> Click any company for its details.</p>
    <div id="btpanel"></div>
    <div id="t-rank"></div>
  </section>
  <section class="view" id="v-val">
    <p class="intro">What you pay for each company's earnings, cash flow and sales. Lower multiples and higher yields are cheaper. Compare within a sector: software always looks more expensive than utilities.</p>
    <div class="h3">Sector medians</div><div class="tbl mb" id="secmed"></div>
    <div id="t-val"></div>
  </section>
  <section class="view" id="v-qual">
    <p class="intro">How profitable the business is (margins, returns on capital, earnings that turn into cash) and how safe its balance sheet is (debt and interest coverage). Banks and insurers show only ROE and debt/equity.</p>
    <div id="t-qual"></div>
  </section>
  <section class="view" id="v-grow">
    <p class="intro">Growth from each company's last few annual reports: revenue and earnings (net income) over 1 and 3 years, whether operating margins are widening, and whether the share count is rising (dilution).</p>
    <div id="t-grow"></div>
  </section>
  <section class="view" id="v-flags">
    <p class="intro">Warning signs worth checking before owning a stock. One flag isn't a verdict; several together deserve a closer look at the filings.</p>
    <div id="t-flags"></div>
  </section>

  <div class="foot" id="foot"></div>
</div>

<div class="scrim" id="scrim"></div>
<aside class="drawer" id="drawer" aria-hidden="true"></aside>

<script>
{
const D = __DATA__;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const n = v => v == null || isNaN(v) ? null : +v;
const F = {
  pct: (v, d=1) => n(v)==null ? "—" : (v*100).toFixed(d) + "%",
  spct: (v, d=1) => n(v)==null ? "—" : (v>0?"+":"") + (v*100).toFixed(d) + "%",
  x: (v, d=1) => n(v)==null ? "—" : v.toFixed(d) + "x",
  usd: v => n(v)==null ? "—" : "$" + v.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}),
  big: v => { if (n(v)==null) return "—"; const a = Math.abs(v); return (v<0?"−":"") + "$" + (a>=1e12 ? (a/1e12).toFixed(2)+"T" : a>=1e9 ? (a/1e9).toFixed(1)+"B" : (a/1e6).toFixed(0)+"M"); },
  sc: v => n(v)==null ? "—" : Math.round(v),
  eps: v => n(v)==null ? "—" : "$" + v.toFixed(2),
};
const rows = D.rows;
const byT = Object.fromEntries(rows.map(r => [r.t, r]));
const secMed = Object.fromEntries(D.sectors.map(s => [s.s, s]));

// ---------- theme ----------
(() => {
  let t = null; try { t = localStorage.getItem("sp-theme"); } catch(e){}
  if (t) document.documentElement.dataset.theme = t;
  $("theme").onclick = () => {
    const dark = matchMedia("(prefers-color-scheme: dark)").matches;
    const cur = document.documentElement.dataset.theme || (dark ? "dark" : "light");
    const nxt = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = nxt;
    try { localStorage.setItem("sp-theme", nxt); } catch(e){}
  };
})();

// ---------- header ----------
$("asof").textContent = `Prices as of ${D.asof} · financials from SEC filings (pulled ${D.fetched}) · ${rows.length} companies`;
const M = D.mkt;
$("pulse").innerHTML = [
  ["Median P/E", F.x(M.pe)], ["Median EV/EBITDA", F.x(M.ev_ebitda)], ["Median FCF yield", F.pct(M.fcf_yield)],
  ["Median op. margin", F.pct(M.op_m)], ["Median ROE", F.pct(M.roe)], ["Median revenue growth", F.spct(M.rev_g1)],
].map(([k,v]) => `<div><div class="k">${k}</div><div class="v">${v}</div></div>`).join("");
$("foot").textContent = "Scores are percentiles within each GICS sector (higher = better). Trailing-twelve-month figures combine the last 10-K with the latest 10-Q. Data: SEC EDGAR company filings and Yahoo Finance prices. Not investment advice.";

// ---------- tabs ----------
document.querySelectorAll(".tab").forEach(b => b.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("on", x===b));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("on", v.id === "v-"+b.dataset.v));
  try { localStorage.setItem("sp-ftab", b.dataset.v); } catch(e){}
});
try { const t = localStorage.getItem("sp-ftab"); if (t) document.querySelector(`.tab[data-v="${t}"]`)?.click(); } catch(e){}

// ---------- score chip colour ----------
function chip(v){
  if (n(v)==null) return `<span class="meh">—</span>`;
  const mix = Math.round(Math.abs(v-50)/50*55)+8;
  const col = v >= 50 ? "var(--up)" : "var(--dn)";
  return `<span class="sc" style="background:color-mix(in srgb, ${col} ${mix}%, transparent);color:${v>=50?"var(--up)":"var(--dn)"}">${Math.round(v)}</span>`;
}
const barcell = v => n(v)==null ? `<span class="meh">—</span>` : `<span class="barcell"><span class="bar"><i style="width:${v}%"></i></span><b>${Math.round(v)}</b></span>`;
const tone = (v, good, bad) => n(v)==null ? "" : (v >= good ? "good" : v <= bad ? "bad" : "");

// ---------- generic table ----------
const SECTORS = [...new Set(rows.map(r => r.sector))].sort();
function makeTable(host, cols, opts){
  const st = { q:"", sec:"", key: opts.sort, dir: opts.dir ?? -1 };
  host.innerHTML = `<div class="tools"><input placeholder="Search company or ticker…" aria-label="Search"><select aria-label="Sector"><option value="">All sectors</option>${SECTORS.map(s=>`<option>${esc(s)}</option>`).join("")}</select></div>
    <div class="tbl"><table><thead><tr></tr></thead><tbody></tbody></table></div><div class="foot"></div>`;
  const [inp, sel] = host.querySelectorAll("input,select");
  const thead = host.querySelector("thead tr"), tbody = host.querySelector("tbody"), foot = host.querySelector(".foot");
  inp.oninput = () => { st.q = inp.value.trim().toLowerCase(); draw(); };
  sel.onchange = () => { st.sec = sel.value; draw(); };
  function draw(){
    thead.innerHTML = cols.map(c => `<th class="${c.l?"l":""} ${c.k===st.key?"sorted":""}" data-k="${c.k}">${c.h}${c.k===st.key?(st.dir>0?" ▲":" ▼"):""}</th>`).join("");
    thead.querySelectorAll("th").forEach(th => th.onclick = () => {
      const k = th.dataset.k; if (k === st.key) st.dir = -st.dir; else { st.key = k; st.dir = cols.find(c=>c.k===k).asc ? 1 : -1; } draw();
    });
    let list = (opts.filter ? rows.filter(opts.filter) : rows)
      .filter(r => !st.sec || r.sector === st.sec)
      .filter(r => !st.q || r.t.toLowerCase().includes(st.q) || (r.name||"").toLowerCase().includes(st.q));
    const col = cols.find(c => c.k === st.key), val = col.sv || (r => r[st.key]);
    list.sort((a,b) => { const x = val(a), y = val(b);
      if (x==null && y==null) return 0; if (x==null) return 1; if (y==null) return -1;
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * st.dir; });
    tbody.innerHTML = list.length ? list.map(r => `<tr data-t="${esc(r.t)}">${cols.map(c => `<td class="${c.l?"l":""} ${c.cls?c.cls(r):""} num">${c.f(r)}</td>`).join("")}</tr>`).join("")
      : `<tr><td colspan="${cols.length}" class="meh" style="text-align:center;padding:24px">No companies match.</td></tr>`;
    tbody.querySelectorAll("tr[data-t]").forEach(tr => tr.onclick = () => openDetail(tr.dataset.t));
    foot.textContent = `${list.length} companies · click a column to sort · click a row for details`;
  }
  draw();
}
const C = {
  t: {k:"t", h:"Ticker", l:1, asc:1, f:r => `<span class="tk">${esc(r.t)}</span>`},
  name: {k:"name", h:"Company", l:1, asc:1, f:r => `<span class="name" title="${esc(r.name)}">${esc(r.name)}</span>`},
  sector: {k:"sector", h:"Sector", l:1, asc:1, f:r => `<span class="name">${esc(r.sector)}</span>`},
  mcap: {k:"mcap", h:"Market cap", f:r => F.big(r.mcap)},
};

// Rankings
makeTable($("t-rank"), [
  {k:"rank", h:"#", asc:1, f:r => r.rank==null ? "—" : Math.round(r.rank)},
  C.t, C.name, C.sector,
  {k:"Overall", h:"Overall", f:r => barcell(r.Overall)},
  {k:"Value", h:"Value", f:r => chip(r.Value)},
  {k:"Quality", h:"Quality", f:r => chip(r.Quality)},
  {k:"Strength", h:"Strength", f:r => chip(r.Strength)},
  {k:"Growth", h:"Growth", f:r => chip(r.Growth)},
  C.mcap,
  {k:"flags", h:"Flags", sv:r => r.flags.length, f:r => r.flags.length ? `<span class="pill">${r.flags.length}</span>` : `<span class="meh">0</span>`},
], {sort:"Overall"});

// Valuation
$("secmed").innerHTML = `<table><thead><tr><th class="l">Sector</th><th>Companies</th><th>P/E</th><th>EV/EBITDA</th><th>FCF yield</th><th>Op. margin</th><th>ROE</th><th>Revenue growth</th></tr></thead><tbody>${
  D.sectors.map(s => `<tr style="cursor:default"><td class="l">${esc(s.s)}</td><td class="num">${s.n}</td><td class="num">${F.x(s.pe)}</td><td class="num">${F.x(s.ev_ebitda)}</td><td class="num">${F.pct(s.fcf_yield)}</td><td class="num">${F.pct(s.op_m)}</td><td class="num">${F.pct(s.roe)}</td><td class="num">${F.spct(s.rev_g1)}</td></tr>`).join("")}</tbody></table>`;
makeTable($("t-val"), [
  C.t, C.name, C.sector, C.mcap,
  {k:"pe", h:"P/E", asc:1, f:r => F.x(r.pe)},
  {k:"ev_ebitda", h:"EV/EBITDA", asc:1, f:r => F.x(r.ev_ebitda)},
  {k:"ps", h:"P/S", asc:1, f:r => F.x(r.ps)},
  {k:"pb", h:"P/B", asc:1, f:r => F.x(r.pb)},
  {k:"fcf_yield", h:"FCF yield", f:r => F.pct(r.fcf_yield), cls:r => tone(r.fcf_yield, .05, 0)},
  {k:"Value", h:"Value score", f:r => chip(r.Value)},
], {sort:"Value"});

// Quality & strength
makeTable($("t-qual"), [
  C.t, C.name, C.sector,
  {k:"gross_m", h:"Gross margin", f:r => F.pct(r.gross_m)},
  {k:"op_m", h:"Op. margin", f:r => F.pct(r.op_m), cls:r => tone(r.op_m, .2, 0)},
  {k:"roe", h:"ROE", f:r => F.pct(r.roe), cls:r => tone(r.roe, .15, 0)},
  {k:"roic", h:"ROIC", f:r => F.pct(r.roic), cls:r => tone(r.roic, .12, 0)},
  {k:"cash_conv", h:"Cash conv.", f:r => F.x(r.cash_conv,2), cls:r => tone(r.cash_conv, 1, .7)},
  {k:"int_cov", h:"Interest cov.", f:r => F.x(r.int_cov), cls:r => tone(r.int_cov, 8, 3)},
  {k:"netdebt_ebitda", h:"Net debt/EBITDA", asc:1, f:r => n(r.netdebt_ebitda)!=null && r.netdebt_ebitda < 0 ? "Net cash" : F.x(r.netdebt_ebitda), cls:r => n(r.netdebt_ebitda)==null ? "" : r.netdebt_ebitda > 4 ? "bad" : r.netdebt_ebitda < 1 ? "good" : ""},
  {k:"debt_eq", h:"Debt/Equity", asc:1, f:r => F.x(r.debt_eq,2)},
  {k:"Quality", h:"Quality", f:r => chip(r.Quality)},
  {k:"Strength", h:"Strength", f:r => chip(r.Strength)},
], {sort:"Quality"});

// Growth
makeTable($("t-grow"), [
  C.t, C.name, C.sector,
  {k:"rev_g1", h:"Revenue 1y", f:r => F.spct(r.rev_g1), cls:r => tone(r.rev_g1, .1, -.0001)},
  {k:"rev_g3", h:"Revenue 3y/yr", f:r => F.spct(r.rev_g3), cls:r => tone(r.rev_g3, .1, -.0001)},
  {k:"eps_g1", h:"Earnings 1y", f:r => F.spct(r.eps_g1), cls:r => tone(r.eps_g1, .1, -.0001)},
  {k:"eps_g3", h:"Earnings 3y/yr", f:r => F.spct(r.eps_g3), cls:r => tone(r.eps_g3, .1, -.0001)},
  {k:"op_m_chg", h:"Margin vs 3y avg", f:r => n(r.op_m_chg)==null ? "—" : (r.op_m_chg>0?"+":"") + (r.op_m_chg*100).toFixed(1) + " pts", cls:r => tone(r.op_m_chg, .01, -.03)},
  {k:"share_chg3", h:"Shares 3y", asc:1, f:r => F.spct(r.share_chg3), cls:r => n(r.share_chg3)==null ? "" : r.share_chg3 > .1 ? "bad" : r.share_chg3 < -.03 ? "good" : ""},
  {k:"Growth", h:"Growth score", f:r => chip(r.Growth)},
], {sort:"Growth"});

// Red flags
makeTable($("t-flags"), [
  C.t, C.name, C.sector,
  {k:"flags", h:"Flags", sv:r => r.flags.length, f:r => `<span class="pill">${r.flags.length}</span>`},
  {k:"fl", h:"Warning signs", l:1, sv:r => r.flags.join(), f:r => r.flags.map(f => `<span class="pill">${esc(f)}</span>`).join("")},
  {k:"Overall", h:"Overall", f:r => chip(r.Overall)},
], {sort:"flags", filter: r => r.flags.length > 0});

// ---------- backtest panel ----------
(() => {
  const W = D.weights || {}, B = D.bt;
  const eq = Object.values(W).every(v => Math.abs(v - 0.25) < 1e-6);
  $("wnote").textContent = eq ? "Overall is their average." :
    "Overall weights them by what worked in the backtest: " + Object.entries(W).filter(([,v]) => v > 0).map(([k,v]) => `${k} ${Math.round(v*100)}%`).join(", ") + ".";
  if (!B) { $("btpanel").innerHTML = `<div class="btp"><h3>Backtest</h3><div class="sub">Run <code>fundamentals_backtest.py</code> to see whether these scores picked better stocks historically.</div></div>`; return; }
  const S = B.scores, C = B.calibration || {}, P = B.portfolio || {};
  const vcls = v => v.startsWith("Consistently picked better") ? "good" : v.startsWith("Consistently picked worse") ? "bad" : "meh";
  const sg = v => v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(1) + "%";
  const order = ["Overall","Value","Quality","Strength","Growth"].filter(k => S[k]);
  const table = `<div class="tbl"><table><thead><tr><th class="l">Score</th><th class="l">Verdict</th><th>Top 20% vs avg (3M)</th><th>Years positive</th><th>Fell 20%+ top / bottom</th></tr></thead><tbody>
    ${order.map(k => { const v = S[k]; return `<tr style="cursor:default"><td class="l"><b>${k}</b></td><td class="l vd ${vcls(v.verdict)}">${esc(v.verdict.replace("Consistently picked ","Picked ").replace(" stocks",""))}</td><td class="num ${v.top_ex["3M"]>0?"good":v.top_ex["3M"]<0?"bad":""}">${sg(v.top_ex["3M"])}</td>
      <td class="num">${esc(v.years_positive)}</td><td class="num">${v.crash_top}% / ${v.crash_bot}%</td></tr>`; }).join("")}
  </tbody></table></div>`;
  // growth of $1: top 25 vs average member
  let chart = "";
  if (P.curve_top && P.curve_top.length > 2) {
    const a = P.curve_top, b = P.curve_all, n2 = a.length, all = a.concat(b);
    const lo = Math.log(Math.min(...all)), hi = Math.log(Math.max(...all));
    const Wd = 460, H = 190, L = 40, R = 8, T = 8, Bm = 22;
    const x = i => L + i/(n2-1)*(Wd-L-R), y = v => T + (1-(Math.log(v)-lo)/((hi-lo)||1))*(H-T-Bm);
    const path = arr => "M" + arr.map((v,i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" L");
    let g = "";
    [1,1.5,2,3,4,6,8,12].filter(v => Math.log(v)>=lo-.01 && Math.log(v)<=hi+.01).forEach(v => g += `<line x1="${L}" x2="${Wd-R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L-6}" y="${y(v)+4}" text-anchor="end" font-size="10" fill="var(--faint)">$${v}</text>`);
    let last = -9; P.dates.forEach((d,i) => { const yr = +d.slice(0,4); if (d.slice(5)==="01" && yr-last >= 3) { last = yr; g += `<text x="${x(i)}" y="${H-6}" text-anchor="middle" font-size="10" fill="var(--faint)">${yr}</text>`; } });
    g += `<path d="${path(b)}" fill="none" stroke="var(--faint)" stroke-width="1.6" stroke-dasharray="4 3"/><path d="${path(a)}" fill="none" stroke="var(--accent)" stroke-width="2"/>`;
    chart = `<div><div class="h3" style="margin:0">Top 25 by Overall vs. average member <span class="meh" style="font-weight:400">· growth of $1, rebalanced monthly</span></div>
      <svg viewBox="0 0 ${Wd} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="Growth of one dollar">${g}</svg>
      <div class="legend"><span><i style="background:var(--accent)"></i>Top 25: ${P.top["CAGR %"]}%/yr, worst drop ${P.top["Max Drawdown %"]}%</span><span><i style="background:var(--faint)"></i>Average member: ${P.all["CAGR %"]}%/yr, worst drop ${P.all["Max Drawdown %"]}%</span></div></div>`;
  }
  const calTxt = C.weights ? (C.use
      ? `Calibration: weights set from data before ${esc(B.split)}, then checked on ${esc(B.split)} onward. They beat equal weights on that unseen period (rank correlation ${C.ic_out.calibrated} vs ${C.ic_out.equal}), so Overall uses them.`
      : `Calibration: weights set from data before ${esc(B.split)} were checked on ${esc(B.split)} onward and showed no real edge there (rank correlation ${C.ic_out.calibrated} for calibrated vs ${C.ic_out.equal} for equal weights; a real edge needs about 0.02 or more), so Overall keeps equal weights instead of fitting noise.`) : "";
  $("btpanel").innerHTML = `<div class="btp"><h3>Did these scores pick better stocks?</h3>
    <div class="sub">Backtest ${esc(B.period)} · scored each month with only filings public at the time · S&P 500 members at the time</div>
    <div class="btgrid">${table}${chart}</div><div class="btnote">${calTxt} Top 20% = the best-scoring fifth of the index each month; "vs avg" compares it with the average member over the next 3 months.</div></div>`;
})();

// ---------- detail drawer ----------
function revChart(r){
  const rev = r.hist.revenue || {}, op = r.hist.opinc || {};
  const yrs = Object.keys(rev).slice(-5);
  if (yrs.length < 2) return "";
  const vals = yrs.map(y => rev[y]), mx = Math.max(...vals.map(v => Math.abs(v || 0))) || 1;
  const W = 520, H = 150, pad = 22, bw = (W - pad*2) / yrs.length;
  let g = "";
  yrs.forEach((y,i) => {
    const v = rev[y] || 0, h = (Math.abs(v)/mx) * (H - 44), x = pad + i*bw + bw*0.18, w = bw*0.64;
    const m = op[y] != null && v ? op[y]/v : null;
    g += `<rect x="${x}" y="${H-20-h}" width="${w}" height="${h}" rx="4" fill="var(--accent)" opacity="${i===yrs.length-1?1:.55}"/>`;
    g += `<text x="${x+w/2}" y="${H-24-h}" text-anchor="middle" font-size="11" fill="var(--ink)" font-weight="600">${F.big(v)}</text>`;
    g += `<text x="${x+w/2}" y="${H-5}" text-anchor="middle" font-size="11" fill="var(--faint)">FY${y.slice(0,4)}${m!=null?" · "+(m*100).toFixed(0)+"%":""}</text>`;
  });
  return `<div class="chart"><div class="h3" style="margin:0 0 4px">Revenue by fiscal year <span class="meh" style="font-weight:400">· operating margin under each bar</span></div>
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="Revenue by year">${g}</svg></div>`;
}
function histTable(r){
  const h = r.hist, yrs = Object.keys(h.revenue || h.netinc || {}).slice(-5);
  if (!yrs.length) return "";
  const line = (lab, key, fmt) => `<tr style="cursor:default"><td class="l">${lab}</td>${yrs.map(y => `<td class="num">${fmt((h[key]||{})[y])}</td>`).join("")}</tr>`;
  const fcf = y => { const o = (h.ocf||{})[y], c = (h.capex||{})[y]; return o==null ? null : o - (c||0); };
  return `<div class="tbl mb"><table><thead><tr><th class="l">Fiscal year</th>${yrs.map(y => `<th>${y.slice(0,4)}</th>`).join("")}</tr></thead><tbody>
    ${line("Revenue","revenue",F.big)}${line("Operating income","opinc",F.big)}${line("Net income","netinc",F.big)}${line("EPS (diluted)","eps",F.eps)}
    <tr style="cursor:default"><td class="l">Free cash flow</td>${yrs.map(y => `<td class="num">${F.big(fcf(y))}</td>`).join("")}</tr>
  </tbody></table></div>`;
}
function openDetail(t){
  const r = byT[t]; if (!r) return;
  const s = secMed[r.sector] || {};
  const kv = (k, v, med) => `<div class="kv"><span>${k}</span><span class="num"><b>${v}</b>${med ? ` <small>sector ${med}</small>` : ""}</span></div>`;
  const fin = r.fin;
  $("drawer").innerHTML = `
    <div class="dhead"><div><div class="sub" style="margin:0">${esc(r.sector)} · ${esc(r.industry||"")}</div><h2>${esc(r.name)} <span class="tk">${esc(r.t)}</span></h2>
      <div class="sub">${F.usd(r.price)} · market cap ${F.big(r.mcap)} · overall rank ${r.rank==null?"—":"#"+Math.round(r.rank)} of ${rows.length}, #${r.sector_rank==null?"—":Math.round(r.sector_rank)} in sector</div></div>
      <button class="close" id="close" aria-label="Close">✕</button></div>
    <div class="scores">${["Overall","Value","Quality","Strength","Growth"].map(k => `<div><div class="k">${k}</div><div class="v">${chip(r[k])}</div>${r[k+"_cov"] ? `<div class="cov">${esc(r[k+"_cov"])} metrics</div>` : ""}</div>`).join("")}</div>
    <div class="foot" style="margin:-6px 0 12px">Metrics a company doesn't report count as average for its sector, so missing data can't inflate a score.</div>
    ${r.flags.length ? `<div class="mb">${r.flags.map(f => `<span class="pill">${esc(f)}</span>`).join("")}</div>` : ""}
    ${revChart(r)}
    <div class="grid2">
      ${kv("P/E", F.x(r.pe), F.x(s.pe))}
      ${fin ? kv("P/B", F.x(r.pb)) : kv("EV/EBITDA", F.x(r.ev_ebitda), F.x(s.ev_ebitda))}
      ${fin ? "" : kv("FCF yield", F.pct(r.fcf_yield), F.pct(s.fcf_yield))}
      ${fin ? "" : kv("Op. margin", F.pct(r.op_m), F.pct(s.op_m))}
      ${kv("ROE", F.pct(r.roe), F.pct(s.roe))}
      ${fin ? "" : kv("ROIC", F.pct(r.roic))}
      ${fin ? "" : kv("Interest coverage", F.x(r.int_cov))}
      ${fin ? "" : kv("Net debt / EBITDA", n(r.netdebt_ebitda)!=null && r.netdebt_ebitda < 0 ? "Net cash" : F.x(r.netdebt_ebitda))}
      ${kv("Debt / equity", F.x(r.debt_eq,2))}
      ${kv("Revenue growth 1y", F.spct(r.rev_g1), F.spct(s.rev_g1))}
      ${kv("Earnings growth 3y/yr", F.spct(r.eps_g3))}
      ${kv("Shares 3y", F.spct(r.share_chg3))}
    </div>
    ${histTable(r)}
    <div class="foot">Latest quarter: ${esc(r.period || "—")}. Trailing-twelve-month figures; history from annual 10-K filings.
      <a href="https://www.sec.gov/edgar/search/#/q=${encodeURIComponent(r.name||r.t)}" target="_blank" rel="noopener" style="color:var(--accent)">Search SEC filings ↗</a></div>`;
  $("drawer").classList.add("on"); $("scrim").classList.add("on"); $("drawer").setAttribute("aria-hidden","false");
  $("close").onclick = closeDetail; $("drawer").scrollTop = 0;
}
function closeDetail(){ $("drawer").classList.remove("on"); $("scrim").classList.remove("on"); $("drawer").setAttribute("aria-hidden","true"); }
$("scrim").onclick = closeDetail;
document.addEventListener("keydown", e => { if (e.key === "Escape") closeDetail(); });
}
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
