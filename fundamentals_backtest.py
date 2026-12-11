"""
S&P 500 Fundamentals Backtest + Calibration
-------------------------------------------
Question: did the Value / Quality / Strength / Growth scores on the Fundamental
page pick better S&P 500 stocks than average, 2012 to today?

How it stays honest
  * Point-in-time: at each month-end, a company is scored only with filings the SEC
    had already published that day (each filing's "filed" date).
  * Point-in-time membership: a company counts only while it was in the S&P 500
    (github.com/fja05680/sp500), including companies later removed that still trade.
  * Split-correct market caps: share counts from filings are put on today's
    split-adjusted basis before multiplying by price.
  * Entry is the trading day after month-end. No future data is used to score.

Calibration
  * Weights for the four scores are set from 2012-2018 only (in-sample): each score
    gets weight in proportion to how well it predicted 3-month returns (its average
    rank correlation, floored at zero).
  * They are then tested once on 2019-today (out-of-sample). The dashboard uses the
    calibrated weights only if they beat equal weights out-of-sample.

Needs the SEC contact email:   %env SEC_CONTACT=you@example.com   (GitHub: the SEC_CONTACT secret)
Run in Jupyter (same folder as fundamentals.py and sp500_backtest.py):
    %run fundamentals_backtest.py           (~15-30 minutes: ~800 companies' full filing history)
Output: fundamentals_backtest_results.xlsx and fundamentals_backtest.json (read by fundamentals.py)
"""

import argparse
import json
import os
import time
from io import StringIO

import numpy as np
import pandas as pd

import fundamentals as F
import sp500_backtest as TB

START_PRICES = "2010-06-01"
FIRST_MONTH = "2012-01-31"
SPLIT_DATE = "2019-01-01"          # calibrate before, test on and after
HORIZONS = {"3M": 63, "6M": 126, "12M": 252}
SCORES = ["Value", "Quality", "Strength", "Growth"]
METRICS = {   # metric: higher is better?
    "pe": False, "ev_ebitda": False, "fcf_yield": True, "ps": False, "pb": False,
    "roic": True, "roe": True, "op_m": True, "gross_m": True, "cash_conv": True,
    "int_cov": True, "netdebt_ebitda": False, "debt_eq": False,
    "rev_g1": True, "rev_g3": True, "eps_g1": True, "eps_g3": True,
}

# SIC code -> GICS-style sector, for companies no longer in the index (current members use real GICS sectors)
SIC_RANGES = [
    ((6500, 6553), "Real Estate"), ((6798, 6798), "Real Estate"), ((6000, 6799), "Financials"),
    ((4900, 4949), "Utilities"), ((1300, 1399), "Energy"), ((2900, 2999), "Energy"),
    ((2830, 2836), "Health Care"), ((3841, 3851), "Health Care"), ((8000, 8099), "Health Care"), ((8731, 8731), "Health Care"),
    ((3570, 3579), "Information Technology"), ((3600, 3699), "Information Technology"), ((7370, 7379), "Information Technology"),
    ((3820, 3829), "Information Technology"),
    ((4800, 4899), "Communication Services"), ((2710, 2741), "Communication Services"), ((7810, 7829), "Communication Services"),
    ((2000, 2199), "Consumer Staples"), ((2840, 2844), "Consumer Staples"), ((5400, 5499), "Consumer Staples"), ((5140, 5149), "Consumer Staples"),
    ((1000, 1499), "Materials"), ((2600, 2699), "Materials"), ((2800, 2829), "Materials"), ((2850, 2899), "Materials"), ((3300, 3399), "Materials"),
    ((3710, 3716), "Consumer Discretionary"), ((2300, 2399), "Consumer Discretionary"), ((5000, 5999), "Consumer Discretionary"),
    ((7000, 7099), "Consumer Discretionary"), ((3940, 3949), "Consumer Discretionary"), ((7900, 7999), "Consumer Discretionary"),
]


def sic_sector(sic):
    try:
        sic = int(sic)
    except (TypeError, ValueError):
        return "Industrials"
    for (lo, hi), name in SIC_RANGES:
        if lo <= sic <= hi:
            return name
    return "Industrials"


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
def sec_session(contact):
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": f"SP500 dashboard {contact}", "Accept-Encoding": "gzip, deflate"})
    return s


def cik_map(session):
    r = session.get("https://www.sec.gov/files/company_tickers.json", timeout=60)
    r.raise_for_status()
    return {v["ticker"].upper().replace(".", "-"): int(v["cik_str"]) for v in r.json().values()}


def build_universe(session):
    """Point-in-time S&P 500 membership, with CIK and sector for every ticker we can price."""
    cur = F.sp500_table()
    cur_cik = dict(zip(cur["ticker"], cur["cik"]))
    cur_sector = dict(zip(cur["ticker"], cur["sector"]))
    membership = TB.load_membership(TB.MEMBERSHIP_URL, "2011-01-01")
    tickers = sorted(set(cur["ticker"]) | set().union(*membership.values))
    sec = cik_map(session)
    rows = []
    for t in tickers:
        cik = cur_cik.get(t) or sec.get(t)
        if cik:
            rows.append({"ticker": t, "cik": int(cik), "sector": cur_sector.get(t), "name": t, "industry": ""})
    uni = pd.DataFrame(rows)
    # sector for former members from their SEC industry (SIC) code
    for i in uni.index[uni["sector"].isna()]:
        try:
            r = session.get(f"https://data.sec.gov/submissions/CIK{uni.at[i, 'cik']:010d}.json", timeout=60)
            uni.at[i, "sector"] = sic_sector(r.json().get("sic")) if r.status_code == 200 else "Industrials"
        except Exception:  # noqa: BLE001
            uni.at[i, "sector"] = "Industrials"
        time.sleep(0.12)
    return uni, membership


def download_prices(tickers, start=START_PRICES):
    import yfinance as yf
    data = yf.download(sorted(set(tickers)) + ["SPY"], start=start, interval="1d", auto_adjust=False,
                       actions=True, progress=True, threads=True, group_by="column")
    adj, close, splits = data["Adj Close"], data["Close"], data["Stock Splits"].fillna(0)
    keep = [t for t in adj.columns if t != "SPY" and adj[t].notna().sum() > 300]
    return adj[keep], close[keep], splits[keep], adj["SPY"]


def split_factor_after(splits_col):
    """For each date d: product of split ratios AFTER d (to put an old share count on today's basis)."""
    s = splits_col.replace(0, 1.0).fillna(1.0)
    rev_cum = s[::-1].cumprod()[::-1]           # product from d to the end, including d
    return (rev_cum / s).astype(float)          # exclude d itself


# --------------------------------------------------------------------------
# Snapshots: each company's fundamentals as known at each month-end
# --------------------------------------------------------------------------
def company_snapshots(facts, months):
    """{month-end: extract(...) as of that date}, recomputed only when a new filing has appeared."""
    filed = sorted({x.get("filed", "") for ns in ("us-gaap", "dei", "ifrs-full")
                    for tag in facts.get("facts", {}).get(ns, {}).values()
                    for rows in tag.get("units", {}).values() for x in rows if x.get("filed")})
    if not filed:
        return {}
    out, last_key, last_val = {}, None, None
    fd = np.array(filed)
    for m in months:
        i = np.searchsorted(fd, m, side="right") - 1
        if i < 0:
            continue
        key = fd[i]
        if key != last_key:
            last_key, last_val = key, F.extract(facts, asof=key)
        out[m] = last_val
    return out


# --------------------------------------------------------------------------
# Scoring each month
# --------------------------------------------------------------------------
def score_months(uni, snaps, members, close, factor, months):
    """Long table: one row per (month, ticker) with scores and metrics as known at that month-end."""
    frames = []
    for m in months:
        mts = pd.Timestamp(m)
        loc = close.index.searchsorted(mts, side="right") - 1
        if loc < 0:
            continue
        day = close.index[loc]
        mem = members.loc[day] if day in members.index else None
        table, cache, prices = [], {}, {}
        for r in uni.itertuples():
            if mem is None or r.ticker not in mem.index or not mem[r.ticker]:
                continue
            snap = snaps.get(r.ticker, {}).get(m)
            if not snap or r.ticker not in close.columns:
                continue
            px = close.at[day, r.ticker]
            if pd.isna(px) or not snap.get("shares"):
                continue
            # put the filing's share count on today's split-adjusted basis
            send = pd.Timestamp(snap.get("shares_end") or m)
            fl = factor[r.ticker]
            fpos = fl.index.searchsorted(send, side="right") - 1
            f = float(fl.iloc[fpos]) if fpos >= 0 else float(fl.iloc[0])
            key = f"{r.ticker}"
            cache[key] = snap
            table.append({"ticker": r.ticker, "name": r.ticker, "sector": r.sector, "industry": "", "cik": key})
            prices[r.ticker] = px * f
        if len(table) < 50:
            continue
        tdf = pd.DataFrame(table)
        df = F.compute(tdf.assign(cik=range(len(tdf))), {"companies": {str(i): cache[t] for i, t in enumerate(tdf["ticker"])}}, prices)
        keep = df[SCORES + ["Overall", "sector"] + list(METRICS)].copy()
        keep["nflags"] = df["flags"].apply(len)
        keep["losing"] = df["flags"].apply(lambda f: "Losing money" in f)
        keep["month"], keep["day"] = m, day
        frames.append(keep.reset_index())
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def add_forward(long, adj, spy):
    """Forward returns from the trading day after month-end, and the worst drop within 6 months."""
    idx = adj.index
    pos = {d: i for i, d in enumerate(idx)}
    A = adj.ffill(limit=5)
    for h_name, h in HORIZONS.items():
        vals = []
        for d, t in zip(long["day"], long["ticker"]):
            i = pos[d] + 1
            if i + h >= len(idx) or t not in A.columns:
                vals.append(np.nan)
                continue
            a, b = A[t].iat[i], A[t].iat[i + h]
            vals.append(b / a - 1 if a and not np.isnan(a) and not np.isnan(b) else np.nan)
        long[f"fwd_{h_name}"] = vals
    dd = []
    for d, t in zip(long["day"], long["ticker"]):
        i = pos[d] + 1
        if i + 126 >= len(idx) or t not in A.columns:
            dd.append(np.nan)
            continue
        seg = A[t].iloc[i:i + 127].values
        dd.append(np.nanmin(seg) / seg[0] - 1 if seg[0] and not np.isnan(seg[0]) else np.nan)
    long["mdd_6M"] = dd
    return long


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------
def monthly_ic(long, col, ret="fwd_3M", higher=True):
    s = long[[col, ret, "month"]].dropna()
    if s.empty:
        return pd.Series(dtype=float)
    ic = s.groupby("month").apply(lambda g: g[col].rank().corr(g[ret].rank()) if len(g) > 20 else np.nan)
    return ic if higher else -ic


def quintile_stats(long, col):
    s = long.dropna(subset=[col]).copy()
    s["q"] = s.groupby("month")[col].transform(lambda x: pd.qcut(x.rank(method="first"), 5, labels=False) + 1)
    out = {}
    for h in HORIZONS:
        r = f"fwd_{h}"
        ex = s[r] - s.groupby("month")[r].transform("mean")
        out[h] = ex.groupby(s["q"]).mean() * 100
    crash = (s["mdd_6M"] <= -0.20).groupby(s["q"]).mean() * 100
    top = s[s["q"] == 5]
    ex3 = (top["fwd_3M"] - s.groupby("month")["fwd_3M"].transform("mean").loc[top.index])
    yearly = ex3.groupby(pd.to_datetime(top["month"]).dt.year).mean()
    yearly = yearly[top.groupby(pd.to_datetime(top["month"]).dt.year).size() >= 30]
    return out, crash, yearly * 100


def verdict(ic_mean, ic_t, top_ex, years_share):
    if ic_mean > 0.02 and ic_t > 2 and top_ex > 0.5 and years_share >= 0.7:
        return "Consistently picked better stocks"
    if ic_mean < -0.02 and ic_t < -2 and top_ex < -0.5 and years_share <= 0.3:
        return "Consistently picked worse stocks"
    return "No reliable edge"


def evaluate(long):
    res, ics = {}, {}
    for col in SCORES + ["Overall", "Calibrated"]:
        if col not in long:
            continue
        ic = monthly_ic(long, col)
        q, crash, yearly = quintile_stats(long, col)
        ic_mean = float(ic.mean())
        ic_t = float(ic.mean() / ic.std() * np.sqrt(ic.count())) if ic.std() else 0.0
        yp = float((yearly > 0).mean()) if len(yearly) else np.nan
        top_ex3 = float(q["3M"].get(5, np.nan))
        res[col] = {
            "ic": round(ic_mean, 4), "ic_t": round(ic_t, 2), "ic_pos": round(float((ic > 0).mean()) * 100, 1),
            "top_ex": {h: round(float(q[h].get(5, np.nan)), 2) for h in HORIZONS},
            "bot_ex": {h: round(float(q[h].get(1, np.nan)), 2) for h in HORIZONS},
            "quintiles_3M": [round(float(q["3M"].get(i, np.nan)), 2) for i in range(1, 6)],
            "crash_top": round(float(crash.get(5, np.nan)), 1), "crash_bot": round(float(crash.get(1, np.nan)), 1),
            "years_positive": f"{int((yearly > 0).sum())} / {len(yearly)}",
            "verdict": verdict(ic_mean, ic_t, top_ex3, yp if not np.isnan(yp) else 0),
        }
        ics[col] = ic
    met = []
    for m, hi in METRICS.items():
        ic = monthly_ic(long, m, higher=hi)
        if ic.count():
            met.append({"Metric": m, "Better when": "higher" if hi else "lower", "Avg IC": ic.mean(),
                        "IC t-stat": ic.mean() / ic.std() * np.sqrt(ic.count()) if ic.std() else 0,
                        "% months IC > 0": (ic > 0).mean() * 100})
    return res, pd.DataFrame(met).set_index("Metric").sort_values("Avg IC", ascending=False), ics


def calibrate(long):
    ins = long[long["month"] < SPLIT_DATE]
    ics = {s: float(monthly_ic(ins, s).mean()) for s in SCORES}
    pos = {s: max(v, 0.0) for s, v in ics.items()}
    tot = sum(pos.values())
    w = {s: (v / tot if tot > 0 else 0.25) for s, v in pos.items()}
    sc = long[SCORES]
    wv = pd.Series(w)
    wsum = sc.notna().mul(wv, axis=1).sum(axis=1)
    long["Calibrated"] = (sc.fillna(0).mul(wv, axis=1).sum(axis=1) / wsum.replace(0, np.nan)).where(sc.notna().sum(axis=1) >= 3)
    ins, oos = long[long["month"] < SPLIT_DATE], long[long["month"] >= SPLIT_DATE]
    oos_cal, oos_eq = float(monthly_ic(oos, "Calibrated").mean()), float(monthly_ic(oos, "Overall").mean())
    ins_cal, ins_eq = float(monthly_ic(ins, "Calibrated").mean()), float(monthly_ic(ins, "Overall").mean())
    return {"weights": {k: round(v, 3) for k, v in w.items()}, "in_sample_ic": {k: round(v, 4) for k, v in ics.items()},
            "ic_in": {"calibrated": round(ins_cal, 4), "equal": round(ins_eq, 4)},
            "ic_out": {"calibrated": round(oos_cal, 4), "equal": round(oos_eq, 4)},
            "use": bool(oos_cal >= F.MIN_OOS_IC and oos_cal - oos_eq >= F.MIN_OOS_GAIN)}


def portfolio(long, adj, col, top=25):
    """Equal-weight top-N by score, rebalanced each month, vs the equal-weight average member."""
    idx = adj.index
    pos = {d: i for i, d in enumerate(idx)}
    days = sorted(long["day"].unique())
    rows = []
    for d0, d1 in zip(days[:-1], days[1:]):
        g = long[long["day"] == d0].dropna(subset=[col])
        if len(g) < 50:
            continue
        i0, i1 = pos[d0] + 1, pos[d1] + 1
        if i1 >= len(idx):
            break
        r = (adj.iloc[i1] / adj.iloc[i0] - 1)
        allr = r.reindex(g["ticker"]).dropna()
        pick = r.reindex(g.nlargest(top, col)["ticker"]).dropna()
        rows.append({"month": d1, "top": pick.mean(), "all": allr.mean()})
    p = pd.DataFrame(rows).set_index("month")

    def stats(x):
        eq = (1 + x).cumprod()
        yrs = len(x) / 12
        return {"CAGR %": round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 2), "Volatility %": round(x.std() * np.sqrt(12) * 100, 2),
                "Sharpe (no cash)": round(x.mean() / x.std() * np.sqrt(12), 2) if x.std() else None,
                "Max Drawdown %": round((eq / eq.cummax() - 1).min() * 100, 1)}
    out = {"top": stats(p["top"]), "all": stats(p["all"]),
           "beat_months": round(float((p["top"] > p["all"]).mean()) * 100, 1),
           "dates": [d.strftime("%Y-%m") for d in p.index],
           "curve_top": [round(v, 4) for v in (1 + p["top"]).cumprod()],
           "curve_all": [round(v, 4) for v in (1 + p["all"]).cumprod()]}
    return out


def add_technical(long, close, adj=None, factors=None):
    """Technical state at each month-end from prices up to that day (same definitions as the screener).
    With factors, also residual momentum (3-factor, same as the screener) and its percentile among
    that month's scored stocks."""
    c = close.ffill(limit=5)
    _, ma30, _, up30, dn30 = TB.weekly_trend(c)
    sma50, sma200 = c.rolling(50).mean(), c.rolling(200).mean()
    states = {
        "stage2": (c > ma30) & up30.fillna(False).astype(bool),
        "stage4": (c < ma30) & dn30.fillna(False).astype(bool),
        "uptrend": (c > sma200) & (sma50 > sma200),
    }
    key = pd.MultiIndex.from_arrays([long["day"], long["ticker"]])
    for name, df in states.items():
        st = df.stack()
        long[name] = st.reindex(key).fillna(False).astype(bool).values
    long["rm"] = np.nan
    if factors is not None and adj is not None:
        rm = TB.residual_momentum_daily(adj, factors, "ff3")
        long["rm"] = rm.stack().reindex(key).values
    long["rm_pct"] = long.groupby("month")["rm"].rank(pct=True) * 100
    return long


# Residual momentum filters tested on top of the Watchlist rule. Fixed in advance; the milder one
# is preferred if both pass, so the choice isn't made by picking whichever looked best.
RM_VARIANTS = [("rm_not_bottom20", "Residual momentum not in the bottom 20%", 20.0),
               ("rm_top_half", "Residual momentum in the top half", 50.0)]


def _rule_stats(long, m, ex, ex6, min_year=30):
    g = long[m & long["fwd_3M"].notna()]
    if not len(g):
        return None
    e = ex[g.index]
    yrs = e.groupby(pd.to_datetime(g["month"]).dt.year)
    yearly = yrs.mean()[yrs.size() >= min_year]
    late = pd.to_datetime(g["month"]) >= pd.Timestamp(SPLIT_DATE)
    return {
        "per_month": round(float(m.groupby(long["month"]).sum().mean()), 1),
        "excess_3m": round(float(e.mean() * 100), 2),
        "excess_6m": round(float(ex6[g.index].mean() * 100), 2),
        "excess_3m_2019": round(float(e[late.values].mean() * 100), 2) if late.any() else None,
        "years_positive": f"{int((yearly > 0).sum())} / {len(yearly)}",
        "years_share": round(float((yearly > 0).mean()), 3) if len(yearly) else None,
        "crash": round(float((g["mdd_6M"] <= -0.20).mean() * 100), 1),
        "n": int(len(g)),
    }


def _better(v, b):
    """A filter is adopted only if it is at least as good on every check, over the same months."""
    if not v or not b:
        return False
    return (v["excess_3m"] >= b["excess_3m"] and v["excess_6m"] >= b["excess_6m"] and v["crash"] <= b["crash"]
            and (v["years_share"] or 0) >= (b["years_share"] or 0)
            and (v["excess_3m_2019"] if v["excess_3m_2019"] is not None else -1e9) >= (b["excess_3m_2019"] if b["excess_3m_2019"] is not None else 1e9))


def watchlist_rules(long):
    """The Watchlist page's exact rules, evaluated every month, plus the residual momentum filters."""
    import watchlist as W
    q = long["Quality"]
    watch = (q >= W.WATCH_MIN_QUALITY) & (long["stage2"] | long["uptrend"]) & (long["nflags"] <= W.MAX_FLAGS) & ~long["losing"]
    risk = (q < W.RISK_MAX_QUALITY) & long["stage4"]
    ex = long["fwd_3M"] - long.groupby("month")["fwd_3M"].transform("mean")
    ex6 = long["fwd_6M"] - long.groupby("month")["fwd_6M"].transform("mean")
    base_crash = round(float((long["mdd_6M"] <= -0.20).mean() * 100), 1)
    out = {}
    for name, m in (("watch", watch), ("risk", risk)):
        st = _rule_stats(long, m, ex, ex6)
        if st:
            out[name] = {**st, "crash_base": base_crash}
    has = long["rm"].notna()
    if has.any():
        base = _rule_stats(long, watch & has, ex, ex6)      # same months as the filters, for a fair comparison
        out["watch_same_months"] = {**base, "crash_base": base_crash, "label": "Watchlist rule (months with residual momentum)"}
        adopt = None
        for key, label, cut in RM_VARIANTS:
            st = _rule_stats(long, watch & has & (long["rm_pct"] > cut), ex, ex6)
            if st:
                ok = _better(st, base)
                out[key] = {**st, "crash_base": base_crash, "label": label, "cut": cut, "passes": ok}
                if ok and adopt is None:
                    adopt = key
        out["decision"] = {"adopt": adopt, "cut": out[adopt]["cut"] if adopt else None,
                           "label": out[adopt]["label"] if adopt else None}
    return out


# Insider buying rules, fixed in advance. Each filter is kept only if it's at least as good as the
# simpler rule on every check; the final rule is called a "suggested buy" only if it also clears the bar below.
INSIDER_RULES = [("ins_any", "Insider buying alone"),
                 ("ins_quality", "Insider buying + Quality filter"),
                 ("ins_quality_trend", "Insider buying + Quality + trend filters")]
CONTROL_LABELS = {"ins_quality": "Quality filter alone, no insider buying (comparison)",
                  "ins_quality_trend": "Quality + trend filters alone, no insider buying (comparison)"}
SUGGEST_MIN_EDGE = 0.5        # % per 3 months vs the average stock
SUGGEST_MIN_YEARS = 0.6       # share of years with a positive edge
INSIDER_MIN_YEAR = 15         # insider buys are rarer, so a year counts with 15+ observations


def add_insider(long, uni, sess, months):
    """Insider-buying trigger at each month-end (filings on or before that day only)."""
    import insiders as I
    ciks = set(int(c) for c in uni["cik"].dropna())
    start = (pd.Timestamp(months[0]) - pd.Timedelta(days=I.WINDOW_DAYS + 5)).strftime("%Y-%m-%d")
    print("Downloading SEC insider-trading data sets (Form 4)...")
    p = I.history(sess, ciks, start=start)
    trig = I.trigger_table(p, months)
    tick = uni.drop_duplicates("ticker").set_index("ticker")["cik"].astype(int)
    long["cik"] = long["ticker"].map(tick)
    key = pd.MultiIndex.from_arrays([pd.to_datetime(long["month"]), long["cik"]])
    t = trig.set_index(["date", "cik"])
    long["ins"] = key.isin(t.index)
    long["ins_n"] = t["insiders"].reindex(key).fillna(0).values
    long["has_ins_data"] = pd.to_datetime(long["month"]) <= (p["filed"].max() if len(p) else pd.Timestamp("1900-01-01"))
    print(f"  insider trigger: {int(long['ins'].sum())} stock-months out of {int(long['has_ins_data'].sum())}")
    return long


def insider_rules(long):
    import watchlist as W
    if "ins" not in long or not long["ins"].any():
        return None
    ex = long["fwd_3M"] - long.groupby("month")["fwd_3M"].transform("mean")
    ex6 = long["fwd_6M"] - long.groupby("month")["fwd_6M"].transform("mean")
    base_crash = round(float((long.loc[long["has_ins_data"], "mdd_6M"] <= -0.20).mean() * 100), 1)
    q = long["Quality"]
    fund_ok = (q >= W.WATCH_MIN_QUALITY) & (long["nflags"] <= W.MAX_FLAGS) & ~long["losing"]
    trend_ok = long["stage2"] | long["uptrend"]
    masks = {"ins_any": long["ins"], "ins_quality": long["ins"] & fund_ok,
             "ins_quality_trend": long["ins"] & fund_ok & trend_ok}
    # the same filters on stocks WITHOUT insider buying, same months: shows what the insiders themselves add
    controls = {"ins_quality": fund_ok & ~long["ins"] & long["has_ins_data"],
                "ins_quality_trend": fund_ok & trend_ok & ~long["ins"] & long["has_ins_data"]}
    out = {}
    for key, label in INSIDER_RULES:
        st = _rule_stats(long, masks[key], ex, ex6, INSIDER_MIN_YEAR)
        if st:
            out[key] = {**st, "label": label, "crash_base": base_crash}
    chosen = "ins_any" if "ins_any" in out else None
    for key in ("ins_quality", "ins_quality_trend"):
        if chosen and key in out:
            out[key]["passes"] = _better(out[key], out[chosen])
            if out[key]["passes"]:
                chosen = key
    c = out.get(chosen)
    ctrl, adds, adds19 = None, None, None
    if chosen in controls:
        ctrl = _rule_stats(long, controls[chosen], ex, ex6)
        if ctrl:
            ctrl = {**ctrl, "label": CONTROL_LABELS[chosen], "crash_base": base_crash}
            out["control"] = ctrl
            adds = round(c["excess_3m"] - ctrl["excess_3m"], 2)
            if c["excess_3m_2019"] is not None and ctrl["excess_3m_2019"] is not None:
                adds19 = round(c["excess_3m_2019"] - ctrl["excess_3m_2019"], 2)
    insiders_add = ctrl is None or (adds is not None and adds > 0 and adds19 is not None and adds19 > 0)
    proven = bool(c and c["excess_3m"] >= SUGGEST_MIN_EDGE and (c["years_share"] or 0) >= SUGGEST_MIN_YEARS
                  and (c["excess_3m_2019"] or -1) > 0 and c["excess_6m"] > 0 and insiders_add)
    out["decision"] = {"rule": chosen, "label": c["label"] if c else None, "proven": proven,
                       "insiders_add": adds, "insiders_add_2019": adds19, "insiders_add_ok": insiders_add,
                       "bar": {"edge": SUGGEST_MIN_EDGE, "years": SUGGEST_MIN_YEARS}}
    return out


# How to hold Suggested buys, fixed in advance. Every exit is measured against the equal-weight
# average of S&P 500 members over exactly the days the stock was held.
EXIT_RULES = [("hold3", "Hold 3 months", 63, None, None),
              ("hold6", "Hold 6 months", 126, None, None),
              ("trend6", "Hold up to 6 months, sell early if it closes below its 200-day average", 126, "trend", None),
              ("stop6", "Hold up to 6 months, sell early if it falls 15% from the purchase price", 126, "stop", -0.15)]
GATE_MIN_OFF = 30          # the market gate needs at least this many cases bought during broken markets
GATE_T = -2.0              # ...and those buys must be clearly worse (t-stat of the difference), not just worse by chance


def _insider_mask(long, key):
    import watchlist as W
    q = long["Quality"]
    fund_ok = (q >= W.WATCH_MIN_QUALITY) & (long["nflags"] <= W.MAX_FLAGS) & ~long["losing"]
    trend_ok = long["stage2"] | long["uptrend"]
    return {"ins_any": long["ins"], "ins_quality": long["ins"] & fund_ok,
            "ins_quality_trend": long["ins"] & fund_ok & trend_ok}[key]


def _exit_stats(tr, key):
    if not len(tr):
        return None
    e = tr[key + "_ex"]
    yrs = e.groupby(tr["year"])
    yearly = yrs.mean()[yrs.size() >= INSIDER_MIN_YEAR]
    late = tr["year"] >= pd.Timestamp(SPLIT_DATE).year
    days = tr[key + "_days"].mean()
    # excess per month held = average excess / average months held (an average of per-trade ratios would let a few
    # very short holds dominate), so short and long holds compare fairly
    mo = tr[key + "_days"] / 21
    pm = e.mean() / mo.mean()
    pm19 = e[late].mean() / mo[late].mean() if late.any() else None
    return {"pm": round(float(pm * 100), 3), "pm_2019": round(float(pm19 * 100), 3) if pm19 is not None else None,
            "excess": round(float(e.mean() * 100), 2),
            "excess_2019": round(float(e[late].mean() * 100), 2) if late.any() else None,
            "per_month": round(float(e.mean() * 100 / (days / 21)), 2),
            "years_positive": f"{int((yearly > 0).sum())} / {len(yearly)}",
            "years_share": round(float((yearly > 0).mean()), 3) if len(yearly) else None,
            "win": round(float((e > 0).mean() * 100), 1),
            "deep_loss": round(float((tr[key + "_low"] <= -0.20).mean() * 100), 1),
            "days": round(float(days)), "n": int(len(tr))}


def _exit_better(v, b):
    """At least as good as the simpler way of holding on every measure, per month held."""
    return bool(v and b and v["pm"] >= b["pm"] and (v["pm_2019"] if v["pm_2019"] is not None else -1e9) >= (b["pm_2019"] if b["pm_2019"] is not None else 1e9)
                and (v["years_share"] or 0) >= (b["years_share"] or 0) and v["deep_loss"] <= b["deep_loss"])


def exit_and_gate(long, adj, members, spy, rule):
    """For the insider rule in use: compare ways of holding, and whether to skip buys in broken markets."""
    if not rule:
        return None
    mask = _insider_mask(long, rule) & long["fwd_3M"].notna()
    cases = long[mask]
    A = adj.ffill(limit=5)
    rets = A.pct_change().where(members.reindex(index=A.index, columns=A.columns).fillna(False).astype(bool))
    ew = (1 + rets.mean(axis=1).fillna(0)).cumprod()
    sma200 = A.rolling(200).mean()
    pos = {d: i for i, d in enumerate(A.index)}
    rows = []
    for d, t, m in zip(cases["day"], cases["ticker"], cases["month"]):
        i0 = pos[d] + 1
        if t not in A.columns or i0 + 126 >= len(A.index):
            continue                                      # every exit needs the full 6 months, so all are compared on the same cases
        p = A[t].values[i0:i0 + 127]
        if np.isnan(p[0]) or p[0] <= 0:
            continue
        sm = sma200[t].values[i0:i0 + 127]
        e0 = ew.values[i0]
        row = {"year": pd.Timestamp(m).year}
        for key, _, h, kind, stop in EXIT_RULES:
            j = h
            for k in range(1, h + 1):
                if np.isnan(p[k]):
                    continue
                if kind == "trend" and not np.isnan(sm[k]) and p[k] < sm[k]:
                    j = k; break
                if kind == "stop" and p[k] / p[0] - 1 <= stop:
                    j = k; break
            pj = p[j] if not np.isnan(p[j]) else pd.Series(p[:j + 1]).ffill().iloc[-1]
            r = pj / p[0] - 1
            row[key + "_ex"] = r - (ew.values[i0 + j] / e0 - 1)
            row[key + "_days"] = j
            row[key + "_low"] = np.nanmin(p[:j + 1]) / p[0] - 1
        rows.append(row)
    out = {"rule": rule, "exits": {}, "gate": None}
    tr = pd.DataFrame(rows)
    if len(tr):
        for key, label, *_ in EXIT_RULES:
            st = _exit_stats(tr, key)
            if st:
                out["exits"][key] = {**st, "label": label}
        chosen = "hold3"
        for key in ("hold6", "trend6", "stop6"):
            if key in out["exits"]:
                out["exits"][key]["passes"] = _exit_better(out["exits"][key], out["exits"][chosen])
                if out["exits"][key]["passes"]:
                    chosen = key
        out["exit"] = {"key": chosen, "label": out["exits"][chosen]["label"]}
    # market gate: S&P 500 above its 10-month average at the month-end the stock qualified
    me = spy.groupby(spy.index.to_period("M")).last()
    healthy = (me > me.rolling(10).mean()).rename("healthy")
    per = pd.to_datetime(long["month"]).dt.to_period("M")
    ok = per.map(healthy).fillna(True).astype(bool)
    ex = long["fwd_3M"] - long.groupby("month")["fwd_3M"].transform("mean")
    ex6 = long["fwd_6M"] - long.groupby("month")["fwd_6M"].transform("mean")
    allc = _rule_stats(long, mask, ex, ex6, INSIDER_MIN_YEAR)
    on = _rule_stats(long, mask & ok, ex, ex6, INSIDER_MIN_YEAR)
    off = _rule_stats(long, mask & ~ok, ex, ex6, 1)
    t = None
    # one observation per month (stocks bought in the same month move together, so counting each would overstate the evidence)
    eon = ex[mask & ok & long["fwd_3M"].notna()].groupby(long["month"]).mean()
    eoff = ex[mask & ~ok & long["fwd_3M"].notna()].groupby(long["month"]).mean()
    if len(eon) > 2 and len(eoff) > 2:
        se = np.sqrt(eon.var() / len(eon) + eoff.var() / len(eoff))
        t = round(float((eoff.mean() - eon.mean()) / se), 2) if se > 0 else None
    use = bool(off and on and off["n"] >= GATE_MIN_OFF and len(eoff) >= 12 and t is not None and t <= GATE_T and off["excess_3m"] < 0)
    out["gate"] = {"all": allc, "on": on, "off": off, "use": use, "min_off": GATE_MIN_OFF, "t": t, "t_needed": GATE_T, "off_months_with_buys": int(len(eoff)),
                   "months_off": int((~healthy.reindex(per.unique()).fillna(True).astype(bool)).sum())}
    return out


# --------------------------------------------------------------------------
def write_outputs(res, metrics, cal, port, port_cal, period, wl=None, ins=None, xlsx="fundamentals_backtest_results.xlsx", js="fundamentals_backtest.json"):
    rows = []
    for k, v in res.items():
        rows.append({"Score": k, "Verdict": v["verdict"], "Avg IC (3M)": v["ic"], "IC t-stat": v["ic_t"], "% months IC > 0": v["ic_pos"],
                     **{f"Top 20% vs avg {h} %": v["top_ex"][h] for h in HORIZONS},
                     **{f"Bottom 20% vs avg {h} %": v["bot_ex"][h] for h in HORIZONS},
                     "Top 20% years positive (3M)": v["years_positive"],
                     "Top 20% fell 20%+ (6M) %": v["crash_top"], "Bottom 20% fell 20%+ (6M) %": v["crash_bot"]})
    summary = pd.DataFrame(rows).set_index("Score")
    quint = pd.DataFrame({k: v["quintiles_3M"] for k, v in res.items()}, index=[f"Q{i} (worst→best)" if i == 1 else f"Q{i}" for i in range(1, 6)]).T
    calib = pd.DataFrame({"In-sample IC (2012-2018)": cal["in_sample_ic"], "Calibrated weight": cal["weights"]})
    calib.loc["Overall IC: in-sample (equal / calibrated)"] = [cal["ic_in"]["equal"], cal["ic_in"]["calibrated"]]
    calib.loc["Overall IC: out-of-sample 2019+ (equal / calibrated)"] = [cal["ic_out"]["equal"], cal["ic_out"]["calibrated"]]
    port_df = pd.DataFrame({"Top 25 by Overall": port["top"], "Top 25 by Calibrated": port_cal["top"], "Average member": port["all"]}).T
    notes = pd.DataFrame([
        ("Avg IC", "Rank correlation between the score and the next 3-month return, averaged over months. 0 = no link; 0.03-0.05 is a useful factor in practice."),
        ("IC t-stat", "How reliably the IC differs from zero. Above about 2 is unlikely to be luck."),
        ("Top 20% vs avg", "How much the top fifth of stocks by the score beat (or lagged) the average member over the horizon."),
        ("Quintiles", "Average 3-month excess return for each fifth, worst score (Q1) to best (Q5). A real factor rises steadily from Q1 to Q5."),
        ("Calibration", f"Weights are set from in-sample months (before {SPLIT_DATE}) only, then tested on later months. The dashboard uses them only if they beat equal weights out-of-sample."),
        ("Point-in-time", "Each month uses only filings already filed with the SEC by that month-end, and only stocks in the S&P 500 that month."),
        ("Caveats", "Companies with no price data (mostly acquired or bankrupt) are missing. Sectors for former members come from SEC industry codes. No costs or taxes. Not investment advice."),
    ], columns=["Item", "Explanation"])
    with pd.ExcelWriter(xlsx, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="Scores")
        quint.to_excel(xw, sheet_name="Quintiles (3M excess %)")
        metrics.round(4).to_excel(xw, sheet_name="Each metric")
        calib.to_excel(xw, sheet_name="Calibration")
        port_df.to_excel(xw, sheet_name="Top 25 portfolio")
        if wl:
            pd.DataFrame({k: v for k, v in wl.items() if k != "decision"}).T.rename(index={"watch": "Watchlist rule", "risk": "Risk list rule"}).to_excel(xw, sheet_name="Watchlist rule")
        if ins:
            pd.DataFrame({k: v for k, v in ins.items() if k not in ("decision", "hold")}).T.to_excel(xw, sheet_name="Insider buying")
            if ins.get("hold") and ins["hold"].get("exits"):
                pd.DataFrame(ins["hold"]["exits"]).T.to_excel(xw, sheet_name="Insider exits")
        notes.to_excel(xw, sheet_name="Notes", index=False)
        for ws in xw.book.worksheets:
            ws.column_dimensions["A"].width = 44
            for col in "BCDEFGHIJKLMNOP":
                ws.column_dimensions[col].width = 16
    out = {"period": period, "split": SPLIT_DATE, "scores": res, "calibration": cal,
           "portfolio": port, "portfolio_calibrated": {k: port_cal[k] for k in ("top", "beat_months")},
           "metrics": {m: {"ic": round(float(r["Avg IC"]), 4), "t": round(float(r["IC t-stat"]), 2)} for m, r in metrics.iterrows()},
           "watchlist": ({k: ({**v, "period": period} if k != "decision" else v) for k, v in wl.items()} if wl else None),
           "insider": ({k: ({**v, "period": period} if k not in ("decision", "hold") else v) for k, v in ins.items()} if ins else None)}
    with open(js, "w") as fh:
        json.dump(out, fh)
    return summary


def month_list(close):
    return [d.strftime("%Y-%m-%d") for d in pd.date_range(FIRST_MONTH, close.index[-1], freq="ME")]


def run(uni, membership, snaps, adj, close, splits, spy, factors=None, sess=None):
    """snaps: {ticker: {month-end: point-in-time fundamentals}} (see company_snapshots)."""
    months = month_list(close)
    members = TB.membership_mask(membership, close.index, close.columns)
    factor = pd.DataFrame({t: split_factor_after(splits[t]) for t in close.columns})
    long = score_months(uni[uni["ticker"].isin(close.columns)], snaps, members, close, factor, months)
    long = add_forward(long, adj, spy)
    long = add_technical(long, close, adj, factors)
    wl = watchlist_rules(long)
    ins = None
    if sess is not None:
        try:
            long = add_insider(long, uni, sess, months)
            ins = insider_rules(long)
            if ins and ins["decision"]["rule"]:
                ins["hold"] = exit_and_gate(long, adj, members, spy, ins["decision"]["rule"])
        except Exception as e:  # noqa: BLE001
            print(f"  Insider backtest skipped ({e})")
    cal = calibrate(long)
    res, metrics, _ = evaluate(long)
    port = portfolio(long, adj, "Overall")
    port_cal = portfolio(long, adj, "Calibrated")
    period = f"{long['month'].min()} to {long['month'].max()}"
    summary = write_outputs(res, metrics, cal, port, port_cal, period, wl, ins)
    print(f"\nWatchlist rule: {wl.get('watch')}\nRisk list rule: {wl.get('risk')}")
    for k, _, _ in RM_VARIANTS:
        if k in wl:
            print(f"  + {wl[k]['label']}: {wl[k]} -> {'passes' if wl[k]['passes'] else 'does not pass'}")
    if "decision" in wl:
        print(f"Watchlist residual momentum filter: {wl['decision']['label'] or 'none adopted (keeping the current rule)'}")
    if ins:
        for k in [k for k, _ in INSIDER_RULES] + ["control"]:
            if k in ins:
                print(f"  {ins[k]['label']}: {ins[k]}")
        h = ins.get("hold") or {}
        for k, v in (h.get("exits") or {}).items():
            print(f"  exit {v['label']}: {v}")
        if h.get("exit"):
            print(f"Holding rule used: {h['exit']['label']}")
        if h.get("gate"):
            g = h["gate"]
            print(f"Market gate: bought in broken markets {g['off']}; healthy {g['on']} -> {'USE the gate' if g['use'] else 'no gate'}")
        d = ins["decision"]
        if d.get("insiders_add") is not None:
            print(f"  Insiders add {d['insiders_add']:+.2f}% per 3 months over the same filters ({d['insiders_add_2019']}% after 2019)")
        print(f"Insider rule used: {ins['decision']['label']} -> {'SUGGESTED BUYS (cleared the bar)' if ins['decision']['proven'] else 'research list only (did not clear the bar)'}")
    return long, summary, cal, port


def main():
    argparse.ArgumentParser(description="Backtest the fundamental scores").parse_args()
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if "@" not in contact:
        print("Set your contact email first (the SEC requires it). In Jupyter:  %env SEC_CONTACT=you@example.com")
        return
    s = sec_session(contact)
    print("Building the point-in-time S&P 500 universe...")
    uni, membership = build_universe(s)
    print(f"Downloading prices for {len(uni)} tickers since {START_PRICES}...")
    adj, close, splits, spy = download_prices(uni["ticker"])
    uni = uni[uni["ticker"].isin(close.columns)]
    months = month_list(close)
    tick_by_cik = uni.groupby("cik")["ticker"].apply(list).to_dict()
    print(f"Downloading full SEC filing history for {len(tick_by_cik)} companies (this is the slow part)...")
    snaps = {}
    for i, (cik, ticks) in enumerate(tick_by_cik.items(), 1):
        try:
            fx = F.fetch_facts(cik, s)
            if fx:
                sn = company_snapshots(fx, months)      # keep only the monthly snapshots, drop the raw filing data
                for t in ticks:
                    snaps[t] = sn
            del fx
        except Exception:  # noqa: BLE001
            pass
        if i % 50 == 0:
            print(f"  {i} / {len(tick_by_cik)}")
        time.sleep(0.12)
    print(f"Got filing history for {len(snaps)} tickers. Scoring every month...")
    factors = None
    try:
        print("Downloading factor ETFs for residual momentum...")
        factors = TB.factor_returns("2005-01-01")
    except Exception as e:  # noqa: BLE001
        print(f"  Residual momentum skipped ({e})")
    long, summary, cal, port = run(uni, membership, snaps, adj, close, splits, spy, factors, s)
    pd.set_option("display.width", 200)
    print("\nScores (top 20% vs average member, 3 months):\n")
    print(summary[["Verdict", "Avg IC (3M)", "IC t-stat", "Top 20% vs avg 3M %", "Top 20% years positive (3M)",
                   "Top 20% fell 20%+ (6M) %", "Bottom 20% fell 20%+ (6M) %"]].to_string())
    print(f"\nCalibrated weights (from 2012-2018): {cal['weights']}")
    print(f"Out-of-sample IC 2019+: equal {cal['ic_out']['equal']}, calibrated {cal['ic_out']['calibrated']} -> "
          f"{'USING calibrated weights' if cal['use'] else 'keeping equal weights'}")
    print(f"\nTop 25 by Overall: {port['top']}  |  Average member: {port['all']}")
    print("\nSaved: fundamentals_backtest_results.xlsx and fundamentals_backtest.json")


if __name__ == "__main__":
    main()
