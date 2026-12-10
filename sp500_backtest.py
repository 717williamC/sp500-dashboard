"""
S&P 500 Signal Backtest (v2)
----------------------------
Answers: "When this signal fired in the past, what happened next?"

What's new in v2
  * Point-in-time membership: a signal only counts if the stock was actually
    in the S&P 500 THAT DAY (free dataset: github.com/fja05680/sp500). Stocks
    later removed from the index are included if Yahoo still has their prices.
  * Bias Check tab: the same results under the old method (today's members
    only) next to the point-in-time results, so you can see how much
    survivorship bias moved each number.
  * Downside: average worst drop during the window, and how often the stock
    fell 20%+ at some point in the window, vs. the average stock.
  * Robustness: median edge, edge excluding 2020, edge year by year.
  * Trend STATES (e.g. "above the 200-day") tested alongside one-day EVENTS.
  * A plain-English verdict for every signal (also shown on the dashboard).
  * v4: Weinstein 10-week / 30-week rising averages (Stage 2 / Stage 4).
  * v3: momentum ranking, pullback-in-uptrend setups, and the Buy Score
    (top 25 candidates each day) used by the screener's Buy Candidates tab.

Run in Jupyter (same folder as this file):
    %run sp500_backtest.py
Takes ~5-10 minutes (downloads ~850 stocks back to 2009).

Output:
  backtest_results.xlsx   - Scorecard, Returns, Risk, By Year, Bias Check, Notes
  backtest_summary.json   - read by sp500_screener.py for the HTML dashboard
"""

import argparse
import json
import re
from io import StringIO

import numpy as np
import pandas as pd

HORIZONS = {"1M": 21, "3M": 63, "6M": 126}
BIG_LOSS = -0.20          # "fell 20%+ at some point in the window"
MIN_EVENTS_PER_YEAR = 30  # years with fewer signals don't count toward consistency

MEMBERSHIP_URL = ("https://raw.githubusercontent.com/fja05680/sp500/master/"
                  "S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv")

# Pure ticker changes, so a company's index history follows it to its current
# Yahoo symbol (e.g. Facebook's years as FB count for META).
RENAMES = {
    "FB": "META", "ANTM": "ELV", "FISV": "FI", "PKI": "RVTY", "WLTW": "WTW",
    "ABC": "COR", "HFC": "DINO", "BLL": "BALL", "RE": "EG", "FLT": "CPAY",
    "PEAK": "DOC", "JEC": "J", "CDAY": "DAY", "COG": "CTRA", "SYMC": "GEN",
    "NLOK": "GEN", "FBHS": "FBIN", "TMK": "GL", "HRS": "LHX", "KORS": "CPRI",
}

# name: (type, direction)
SIGNAL_META = {
    "8-21 Bull Cross": ("Event", "bull"),
    "8-21 Bull Cross + Above 200": ("Event", "bull"),
    "8-21 Bull Cross + Below 200": ("Event", "bull"),
    "8-21 Bear Cross": ("Event", "bear"),
    "Golden Cross": ("Event", "bull"),
    "Death Cross": ("Event", "bear"),
    "Reclaim 200 SMA": ("Event", "bull"),
    "Lose 200 SMA": ("Event", "bear"),
    "New 52W High": ("Event", "bull"),
    "New 52W High on Volume": ("Event", "bull"),
    "New 52W Low": ("Event", "bear"),
    "Enter Bull MA Stack": ("Event", "bull"),
    "Enter Bear MA Stack": ("Event", "bear"),
    "Setup: Pullback in Uptrend": ("Event", "bull"),
    "30W Turns Up": ("Event", "bull"),
    "Enter Stage 2": ("Event", "bull"),
    "Setup: RSI < 40 in Uptrend": ("Event", "bull"),
    "State: 8 above 21 EMA": ("State", "bull"),
    "State: 8 below 21 EMA": ("State", "bear"),
    "State: 50 above 200 SMA": ("State", "bull"),
    "State: 50 below 200 SMA": ("State", "bear"),
    "State: Above 200 SMA": ("State", "bull"),
    "State: Below 200 SMA": ("State", "bear"),
    "State: Bull MA Stack": ("State", "bull"),
    "State: Bear MA Stack": ("State", "bear"),
    "State: Within 5% of 52W High": ("State", "bull"),
    "State: 20%+ Below 52W High": ("State", "bear"),
    "State: Stage 2 (above rising 30W)": ("State", "bull"),
    "State: 10W & 30W Rising": ("State", "bull"),
    "State: Stage 4 (below falling 30W)": ("State", "bear"),
    "State: Top 20% Momentum": ("State", "bull"),
    "State: Bottom 20% Momentum": ("State", "bear"),
    "Buy Score: Top 25": ("Score", "bull"),
    "Buy Score: 70+": ("Score", "bull"),
    "Momentum Pullback: Top 25": ("Score", "bull"),
    "Momentum Pullback: Top 25 in Uptrend": ("Score", "bull"),
    "State: Top 20% Momentum Pullback": ("State", "bull"),
    "State: Bottom 20% Momentum Pullback": ("State", "bear"),
    "Residual Momentum: Top 25": ("Score", "bull"),
    "State: Top 20% Residual Momentum": ("State", "bull"),
    "State: Bottom 20% Residual Momentum": ("State", "bear"),
    "State: Top 20% Residual Momentum (market-only)": ("State", "bull"),
}


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
def yahoo(t):
    return RENAMES.get(t, t).replace(".", "-")


def get_current_members():
    import requests
    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    html = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30).text
    tbl = pd.read_html(StringIO(html))[0]
    return sorted(set(tbl["Symbol"].map(yahoo)))


def load_membership(source, start):
    """Point-in-time membership: DataFrame of change dates -> set of Yahoo tickers."""
    raw = pd.read_csv(source)
    raw["date"] = pd.to_datetime(raw["date"])
    raw = raw.sort_values("date")
    # keep the last list before `start` plus everything after
    first = raw[raw["date"] <= pd.Timestamp(start)].index
    if len(first):
        raw = raw.loc[raw.index >= first[-1]]
    lists = []
    for s in raw["tickers"]:
        names = [t for t in s.split(",") if not re.search(r"-\d{6}$", t)]
        lists.append(set(yahoo(t) for t in names))
    return pd.Series(lists, index=raw["date"].values)


def membership_mask(membership, index, columns):
    """Bool DataFrame (trading days x tickers): was the stock in the index that day?"""
    col_pos = {t: i for i, t in enumerate(columns)}
    rows = np.zeros((len(membership), len(columns)), dtype=bool)
    for r, members in enumerate(membership.values):
        for t in members:
            j = col_pos.get(t)
            if j is not None:
                rows[r, j] = True
    which = np.searchsorted(membership.index.values, index.values, side="right") - 1
    out = rows[np.clip(which, 0, None)]
    out[which < 0] = False
    return pd.DataFrame(out, index=index, columns=columns)


def download(tickers, start):
    import yfinance as yf
    data = yf.download(sorted(set(tickers)) + ["SPY"], start=start, interval="1d",
                       auto_adjust=True, progress=True, threads=True, group_by="column")
    close, high, low, vol = (data[k] for k in ("Close", "High", "Low", "Volume"))
    spy = close["SPY"]
    keep = [t for t in close.columns if t != "SPY" and close[t].notna().sum() > 300]
    f32 = lambda df: df[keep].astype("float32")
    return f32(close), f32(high), f32(low), f32(vol), spy


# --------------------------------------------------------------------------
# Signals (same definitions as the screener)
# --------------------------------------------------------------------------
def _cross(fast, slow):
    above, prev = fast > slow, fast.shift(1) > slow.shift(1)
    ok = fast.notna() & slow.notna() & fast.shift(1).notna() & slow.shift(1).notna()
    return above & ~prev & ok, ~above & prev & ok


def _first_in(flag, n=20):
    """True only on the first occurrence in n days (a run of 15 straight new
    highs counts once)."""
    prior = flag.shift(1).rolling(n, min_periods=1).max().fillna(0).astype(bool)
    return flag & ~prior


def rsi(close, n=14):
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + gain / loss)


def buy_score(close, sma50, sma200, rsi14, universe=None, top=25):
    """Same definition as the screener.
    Gate: uptrend (price > 200-day and 50-day > 200-day).
    Score 0-100 = 50% momentum percentile (12-month return skipping the last
    month, ranked vs. all S&P 500 stocks that day) + 50% pullback percentile
    (lower RSI(14) = bigger pullback = higher score)."""
    mom = close.shift(21) / close.shift(252) - 1
    r = rsi14
    if universe is not None:
        mom, r = mom.where(universe), r.where(universe)
    mom_pct = mom.rank(axis=1, pct=True)
    pull_pct = 1 - r.rank(axis=1, pct=True)
    gate = (close > sma200) & (sma50 > sma200)
    score = (100 * (0.5 * mom_pct + 0.5 * pull_pct)).where(gate)
    top_n = score.rank(axis=1, ascending=False, method="first") <= top
    return score, top_n, mom_pct


def weekly_ma(close, weeks):
    """Weinstein-style moving average of WEEKLY closes, as a daily series.
    The current (unfinished) week uses the latest close, like a weekly chart,
    so on any day only prices known that day are used (no look-ahead)."""
    wk = close.index.to_period("W-FRI")
    wclose = close.groupby(wk).last()
    prev = wclose.rolling(weeks - 1).sum().shift(1)        # the previous weeks-1 completed weeks
    prev = prev.reindex(wk)
    prev.index = close.index
    return (prev + close) / weeks


def weekly_trend(close, rising_days=20):
    """10-week and 30-week averages and whether each is rising (higher than ~4 weeks ago)."""
    ma10, ma30 = weekly_ma(close, 10), weekly_ma(close, 30)
    up10 = (ma10 > ma10.shift(rising_days)).where(ma10.shift(rising_days).notna())
    up30 = (ma30 > ma30.shift(rising_days)).where(ma30.shift(rising_days).notna())
    dn30 = (ma30 < ma30.shift(rising_days)).where(ma30.shift(rising_days).notna())
    return ma10, ma30, up10, up30, dn30


def momentum_pullback(close):
    """Momentum-adjusted pullback = 12-month return - 3-month return - 3 x 1-month return.
    High = strong for most of the past year but down over the last month."""
    r12 = close / close.shift(252) - 1
    r3 = close / close.shift(63) - 1
    r1 = close / close.shift(21) - 1
    return r12 - r3 - 3 * r1


def factor_returns(start="2005-01-01"):
    """Monthly factor returns from ETFs (always current on Yahoo):
    MKT = SPY - T-bill, SMB = IWM - SPY (small minus large), HML = IWD - IWF (value minus growth).
    RF = 13-week T-bill yield (^IRX) at the previous month-end, as a monthly rate."""
    import yfinance as yf
    data = yf.download(["SPY", "IWM", "IWD", "IWF", "^IRX"], start=start, interval="1d",
                       auto_adjust=True, progress=False, threads=True, group_by="column")
    c = data["Close"].ffill()
    m = c.groupby(c.index.to_period("M")).last()
    ret = m[["SPY", "IWM", "IWD", "IWF"]].pct_change()
    rf = (m["^IRX"] / 100 / 12).shift(1)
    f = pd.DataFrame({"MKT": ret["SPY"] - rf, "SMB": ret["IWM"] - ret["SPY"], "HML": ret["IWD"] - ret["IWF"], "RF": rf})
    return f.dropna()


def monthly_returns(close, drop_partial=False):
    """Month-end to month-end returns, indexed by month (Period). Optionally drop an unfinished current month."""
    c = close.ffill(limit=5)
    m = c.groupby(c.index.to_period("M")).last()
    if drop_partial and len(m) and c.index[-1].to_period("M") == m.index[-1]:
        nxt = c.index[-1] + pd.offsets.BDay(1)
        if nxt.to_period("M") == m.index[-1]:          # the month isn't over yet
            m = m.iloc[:-1]
    return m.pct_change()


def residual_momentum(mret, factors, kind="ff3", window=36):
    """Residual momentum (Blitz, Huij & Van Vliet 2011), one value per stock per formation month m:
    regress each stock's excess return on the factors over the 36 months ending at m-1,
    take the residuals for months m-11 .. m-1 (t-12 .. t-2, skipping the latest month),
    RM = sum of those 11 residuals / their standard deviation.
    kind = "ff3" (MKT, SMB, HML) or "mkt" (market only). Returns DataFrame (formation month x stock)."""
    cols = ["MKT", "SMB", "HML"] if kind == "ff3" else ["MKT"]
    f = factors.reindex(mret.index)
    ex = mret.sub(f["RF"], axis=0)
    months = list(mret.index)
    out = {}
    for i in range(window, len(months)):
        win = slice(i - window, i)                       # months m-36 .. m-1
        X = f[cols].iloc[win]
        if X.isna().any().any():
            continue
        Y = ex.iloc[win]
        ok = Y.notna().all()
        if not ok.any():
            continue
        Xm = np.column_stack([np.ones(len(X)), X.values])
        Ym = Y.loc[:, ok].values
        beta, *_ = np.linalg.lstsq(Xm, Ym, rcond=None)
        resid = Ym - Xm @ beta
        r11 = resid[-11:]                                # months m-11 .. m-1
        sd = r11.std(axis=0, ddof=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            rm = np.where(sd > 0, r11.sum(axis=0) / sd, np.nan)
        out[months[i]] = pd.Series(rm, index=Y.columns[ok])
    return pd.DataFrame(out).T.reindex(columns=mret.columns)


def residual_momentum_daily(close, factors, kind="ff3"):
    """Residual momentum as a daily series: the value formed at each month-end applies from that
    month-end's close until the next month-end (no look-ahead)."""
    mret = monthly_returns(close)
    rm = residual_momentum(mret, factors, kind)
    if rm.empty:
        return pd.DataFrame(np.nan, index=close.index, columns=close.columns)
    last_day = close.groupby(close.index.to_period("M")).apply(lambda x: x.index[-1])
    rm.index = [last_day[p] for p in rm.index]
    return rm.reindex(close.index).ffill()


def build_signals(close, high, low, vol, universe=None, factors=None):
    ema8 = close.ewm(span=8, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()
    sma50 = close.rolling(50).mean()
    sma200 = close.rolling(200).mean()
    hi52 = high.rolling(252, min_periods=252).max()
    lo52 = low.rolling(252, min_periods=252).min()
    vol50 = vol.rolling(50).mean()

    ema_up, ema_dn = _cross(ema8, ema21)
    gold, death = _cross(sma50, sma200)
    reclaim200, lose200 = _cross(close, sma200)
    new_hi = _first_in(high >= hi52)
    new_lo = _first_in(low <= lo52)
    bull_stack = (close > ema8) & (ema8 > ema21) & (ema21 > sma50) & (sma50 > sma200)
    bear_stack = (close < ema8) & (ema8 < ema21) & (ema21 < sma50) & (sma50 < sma200)
    above200 = close > sma200
    big_vol = vol > 1.5 * vol50
    off_high = close / hi52 - 1
    rsi14 = rsi(close)
    uptrend = above200 & (sma50 > sma200)
    score, top25, mom_pct = buy_score(close, sma50, sma200, rsi14, universe)
    ma10w, ma30w, up10, up30, dn30 = weekly_trend(close)
    up10, up30, dn30 = (x.fillna(False).astype(bool) for x in (up10, up30, dn30))
    stage2 = (close > ma30w) & up30
    stage4 = (close < ma30w) & dn30
    both_up = (ma10w > ma30w) & up10 & up30
    # Momentum-adjusted pullback: 12-month return - 3-month return - 3 x 1-month return
    mps = momentum_pullback(close)
    if universe is not None:
        mps = mps.where(universe)
    guard = stage2 | uptrend
    mps_top = mps.rank(axis=1, ascending=False, method="first") <= 25
    mps_top_guard = mps.where(guard).rank(axis=1, ascending=False, method="first") <= 25
    mps_pct = mps.rank(axis=1, pct=True)
    # Residual momentum (Blitz, Huij & Van Vliet): 3-factor and market-only versions
    resid = {}
    if factors is not None:
        rm3 = residual_momentum_daily(close, factors, "ff3")
        rm1 = residual_momentum_daily(close, factors, "mkt")
        if universe is not None:
            rm3, rm1 = rm3.where(universe), rm1.where(universe)
        p3, p1 = rm3.rank(axis=1, pct=True), rm1.rank(axis=1, pct=True)
        resid = {
            "Residual Momentum: Top 25": rm3.rank(axis=1, ascending=False, method="first") <= 25,
            "State: Top 20% Residual Momentum": p3 >= 0.8,
            "State: Bottom 20% Residual Momentum": p3 <= 0.2,
            "State: Top 20% Residual Momentum (market-only)": p1 >= 0.8,
        }

    valid = sma200.notna() & hi52.notna() & close.notna()   # same warm-up for every signal
    sig = {
        "8-21 Bull Cross": ema_up,
        "8-21 Bull Cross + Above 200": ema_up & above200,
        "8-21 Bull Cross + Below 200": ema_up & ~above200,
        "8-21 Bear Cross": ema_dn,
        "Golden Cross": gold,
        "Death Cross": death,
        "Reclaim 200 SMA": reclaim200,
        "Lose 200 SMA": lose200,
        "New 52W High": new_hi,
        "New 52W High on Volume": new_hi & big_vol,
        "New 52W Low": new_lo,
        "Enter Bull MA Stack": _first_in(bull_stack),
        "Enter Bear MA Stack": _first_in(bear_stack),
        "Setup: Pullback in Uptrend": ema_dn & uptrend,
        "30W Turns Up": _first_in(up30 & ~up30.shift(1, fill_value=False)),
        "Enter Stage 2": _first_in(stage2),
        "Setup: RSI < 40 in Uptrend": _first_in((rsi14 < 40) & uptrend),
        "State: 8 above 21 EMA": ema8 > ema21,
        "State: 8 below 21 EMA": ema8 < ema21,
        "State: 50 above 200 SMA": sma50 > sma200,
        "State: 50 below 200 SMA": sma50 < sma200,
        "State: Above 200 SMA": above200,
        "State: Below 200 SMA": close < sma200,
        "State: Bull MA Stack": bull_stack,
        "State: Bear MA Stack": bear_stack,
        "State: Within 5% of 52W High": off_high >= -0.05,
        "State: 20%+ Below 52W High": off_high <= -0.20,
        "State: Stage 2 (above rising 30W)": stage2,
        "State: 10W & 30W Rising": both_up,
        "State: Stage 4 (below falling 30W)": stage4,
        "State: Top 20% Momentum": mom_pct >= 0.8,
        "State: Bottom 20% Momentum": mom_pct <= 0.2,
        "Buy Score: Top 25": top25,
        "Buy Score: 70+": score >= 70,
        "Momentum Pullback: Top 25": mps_top,
        "Momentum Pullback: Top 25 in Uptrend": mps_top_guard,
        **resid,
        "State: Top 20% Momentum Pullback": mps_pct >= 0.8,
        "State: Bottom 20% Momentum Pullback": mps_pct <= 0.2,
    }
    return {k: (v & valid).values for k, v in sig.items()}, valid.values


# --------------------------------------------------------------------------
# Backtest
# --------------------------------------------------------------------------
def prepare(close, high, low, vol, spy, rank_universe=None, factors=None):
    close, high, low = close.ffill(limit=5), high.ffill(limit=5), low.ffill(limit=5)
    vol = vol.fillna(0)
    spy = spy.reindex(close.index).ffill()
    signals, valid = build_signals(close, high, low, vol, rank_universe, factors)

    fwd, spy_fwd, mdd = {}, {}, {}
    entry = close.shift(-1)
    for label, h in HORIZONS.items():
        fwd[label] = (close.shift(-(1 + h)) / entry - 1).values
        spy_fwd[label] = (spy.shift(-(1 + h)) / spy.shift(-1) - 1).values
        # worst close from entry through the end of the window, vs entry
        fut_min = close[::-1].rolling(h + 1, min_periods=h + 1).min()[::-1].shift(-1)
        mdd[label] = (fut_min / entry - 1).values
    years = close.index.year.values
    return dict(signals=signals, valid=valid, fwd=fwd, spy_fwd=spy_fwd, mdd=mdd,
                years=years, shape=close.shape, index=close.index)


def evaluate(P, universe):
    """universe: bool ndarray (days x tickers) of which stock-days count."""
    shape, years = P["shape"], P["years"]
    yr_grid = np.broadcast_to(years[:, None], shape)
    ylist = np.unique(years)
    rows, by_year, extra = [], {}, {}

    for label in HORIZONS:
        f, mdd = P["fwd"][label], P["mdd"][label]
        sp = np.broadcast_to(P["spy_fwd"][label][:, None], shape)
        ok = P["valid"] & universe & np.isfinite(f) & np.isfinite(sp) & np.isfinite(mdd)
        bf, bm = f[ok], mdd[ok]
        base = dict(avg=bf.mean(), med=np.median(bf), win=(bf > 0).mean(), spy=sp[ok].mean(),
                    dd=bm.mean(), big=(bm <= BIG_LOSS).mean())
        if label == "3M":
            by = yr_grid[ok]
            base_year = pd.Series(np.bincount(by - ylist[0], weights=bf) /
                                  np.maximum(np.bincount(by - ylist[0]), 1),
                                  index=np.arange(ylist[0], ylist[0] + len(np.bincount(by - ylist[0]))))
            nx = by != 2020
            base_ex2020 = bf[nx].mean()

        rows.append(dict(Signal="Baseline: any stock, any day", Horizon=label, N=int(ok.sum()),
                         Avg=base["avg"], Median=base["med"], Win=base["win"], BeatSPY=np.nan,
                         vsSPY=base["avg"] - base["spy"], Edge=0.0, MedEdge=0.0,
                         DD=base["dd"], Big=base["big"]))
        for name, s in P["signals"].items():
            m = s & ok
            r, rs, rd = f[m], sp[m], mdd[m]
            if not len(r):
                continue
            rows.append(dict(Signal=name, Horizon=label, N=int(m.sum()), Avg=r.mean(),
                             Median=np.median(r), Win=(r > 0).mean(), BeatSPY=(r > rs).mean(),
                             vsSPY=(r - rs).mean(), Edge=r.mean() - base["avg"],
                             MedEdge=np.median(r) - base["med"], DD=rd.mean(),
                             Big=(rd <= BIG_LOSS).mean()))
            if label == "3M":
                ys = yr_grid[m]
                cnt = np.bincount(ys - ylist[0], minlength=len(base_year))
                tot = np.bincount(ys - ylist[0], weights=r, minlength=len(base_year))
                with np.errstate(invalid="ignore", divide="ignore"):
                    e = pd.Series(tot / cnt, index=base_year.index) - base_year
                e[cnt < MIN_EVENTS_PER_YEAR] = np.nan
                by_year[name] = e * 100
                extra[name] = r[ys != 2020].mean() - base_ex2020 if (ys != 2020).any() else np.nan
        if label == "3M":
            extra["Baseline: any stock, any day"] = 0.0

    long = pd.DataFrame(rows)
    pct = ["Avg", "Median", "Win", "BeatSPY", "vsSPY", "Edge", "MedEdge", "DD", "Big"]
    long[pct] = long[pct] * 100
    by_year = pd.DataFrame(by_year).T
    by_year = by_year.loc[:, by_year.notna().any()]
    return long, by_year, {k: v * 100 for k, v in extra.items()}


def scorecard(long, by_year, ex2020):
    g = lambda h: long[long.Horizon == h].set_index("Signal")
    m1, m3, m6 = g("1M"), g("3M"), g("6M")
    base6 = m6.loc["Baseline: any stock, any day"]
    rows = []
    for name in m3.index:
        typ, direction = SIGNAL_META.get(name, ("—", "—"))
        yrs = by_year.loc[name].dropna() if name in by_year.index else pd.Series(dtype=float)
        pos, tot = int((yrs > 0).sum()), int(len(yrs))
        e3, e6, x = m3.loc[name, "Edge"], m6.loc[name, "Edge"], ex2020.get(name, np.nan)
        share = pos / tot if tot else np.nan
        if name.startswith("Baseline"):
            ret = risk = "—"
        else:
            if e3 >= 0.5 and share >= 0.7 and x > 0.25:
                ret = "Consistently outperformed"
            elif e3 <= -0.5 and share <= 0.3 and x < -0.25:
                ret = "Consistently underperformed"
            else:
                ret = "No reliable edge"
            ratio = m6.loc[name, "Big"] / base6["Big"] if base6["Big"] else np.nan
            risk = "Higher crash risk" if ratio >= 1.25 else "Lower crash risk" if ratio <= 0.8 else "Normal crash risk"
        rows.append({
            "Signal": name, "Type": typ, "Bull/Bear": direction, "# Signals (3M)": m3.loc[name, "N"],
            "3M Avg Return %": m3.loc[name, "Avg"], "3M Edge %": e3, "3M Median Edge %": m3.loc[name, "MedEdge"],
            "Years Edge > 0": f"{pos} / {tot}" if tot else "—", "3M Edge ex-2020 %": x,
            "1M Edge %": m1.loc[name, "Edge"], "6M Edge %": e6,
            "6M Fell 20%+ %": m6.loc[name, "Big"], "6M Avg Worst Drop %": m6.loc[name, "DD"],
            "Return Verdict": ret, "Risk Verdict (6M)": risk,
        })
    sc = pd.DataFrame(rows).set_index("Signal")
    base = sc.loc[["Baseline: any stock, any day"]]
    rest = sc.drop(index="Baseline: any stock, any day")
    rest["_t"] = rest["Type"].map({"Score": 0, "Event": 1, "State": 2})
    rest = rest.sort_values(["_t", "3M Edge %"], ascending=[True, False]).drop(columns="_t")
    return pd.concat([base, rest])


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------
NOTES = [
    ("How to read this", ""),
    ("Edge %", "THE KEY NUMBER. Average return after the signal minus the average return of any S&P 500 member on any day, "
               "over the same horizon. Positive = picked better-than-average stocks."),
    ("Median Edge %", "Same idea using medians, so a few huge winners can't drive it."),
    ("Years Edge > 0", "In how many calendar years the 3-month edge was positive (years with fewer than "
                       f"{MIN_EVENTS_PER_YEAR} signals are skipped). A real effect should be positive in most years."),
    ("Edge ex-2020", "The 3-month edge with 2020 (COVID crash and rebound) removed."),
    ("Fell 20%+ %", "Share of signals where the stock closed 20% or more below the entry price at some point in the window. "
                    "Compare with the baseline row: this is the crash-risk test."),
    ("Avg Worst Drop %", "Average of the deepest close-to-close drop from entry during the window."),
    ("Return Verdict", "Consistently outperformed: 3M edge >= +0.5%, positive in >= 70% of years, and still positive without 2020. "
                       "Consistently underperformed: the mirror image. Otherwise: no reliable edge."),
    ("Risk Verdict", "6-month 'fell 20%+' rate vs. the average stock: 25%+ higher = higher crash risk; 20%+ lower = lower crash risk."),
    ("Buy Score", "Only stocks in an uptrend (price > 200-day, 50-day > 200-day) qualify. Score = 50% momentum percentile "
                  "(12-month return skipping the last month, vs. all S&P 500 members that day) + 50% pullback percentile "
                  "(lower RSI(14) = higher). 'Top 25' = the 25 highest scores each day, held as a daily state."),
    ("10W / 30W", "Stan Weinstein's moving averages of WEEKLY closes (the current week uses the latest close). 'Rising' = higher "
                  "than 4 weeks earlier. Stage 2 = price above a rising 30-week average; Stage 4 = below a falling one. "
                  "'30W Turns Up' and 'Enter Stage 2' count once per 20 trading days."),
    ("Momentum Pullback", "12-month return - 3-month return - 3 x 1-month return, ranked across S&P 500 members each day. "
                          "'Top 25' takes the 25 highest; 'in Uptrend' only considers stocks in Stage 2 or above the 200-day with the 50-day above it."),
    ("Residual Momentum", "Blitz, Huij & Van Vliet (2011). Each month, regress a stock's excess return on the factors over the past 36 "
                          "months (ending last month); RM = sum of the residuals for months t-12..t-2 / their standard deviation. "
                          "3-factor = market, size (IWM - SPY), value (IWD - IWF); market-only uses the market alone. T-bill = ^IRX."),
    ("Event vs State", "Events happen on one day (a cross, a new high). States describe a chart on any day (above the 200-day). "
                       "States are tested on every day they're true, so their counts are much larger."),
    ("Bearish signals", "For bear signals, underperformance or higher crash risk means the warning worked."),
    ("", ""),
    ("Method", ""),
    ("Universe", "Point-in-time S&P 500 membership (github.com/fja05680/sp500). A stock-day counts only if the stock was in "
                 "the index that day. Entry = next day's close, so no look-ahead."),
    ("Bias Check tab", "Old method (today's members only, all days) vs. point-in-time. The difference is roughly how much "
                       "survivorship / hindsight bias the old method added."),
    ("Remaining bias", "Stocks with no Yahoo data (mostly acquired or bankrupt companies) are still missing. Acquisitions usually "
                       "end at a premium, bankruptcies at a total loss, so results for 'buy weakness' signals may still be "
                       "somewhat flattered. Professional data (Norgate, CRSP) would close this gap."),
    ("Other caveats", "Signals close in time aren't independent. No commissions, slippage or taxes. Not investment advice."),
]


def style_sheet(ws, title, hdr_row, first_col_width=32):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    hdr = PatternFill("solid", fgColor="1F3864")
    pos, neg = PatternFill("solid", fgColor="C6EFCE"), PatternFill("solid", fgColor="FFC7CE")
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=13)
    ws.freeze_panes = ws.cell(row=hdr_row + 1, column=2)
    ws.column_dimensions["A"].width = first_col_width
    heads = [c.value for c in ws[hdr_row]]
    for i, h in enumerate(heads, start=1):
        L = get_column_letter(i)
        c = ws[f"{L}{hdr_row}"]
        c.font, c.fill = Font(bold=True, color="FFFFFF"), hdr
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
        if i > 1:
            ws.column_dimensions[L].width = 24 if h and "Verdict" in str(h) else 11
        hs = str(h or "")
        color = ("Edge" in hs or "vs SPY" in hs or hs.isdigit() or "Change" in hs)
        for cell in ws[L][hdr_row:]:
            v = cell.value
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cell.number_format = "#,##0" if hs.startswith("#") or hs == "N" else "0.0"
                if color and v != 0:
                    cell.fill = pos if v > 0 else neg
            elif isinstance(v, str) and "Verdict" in hs:
                if v.startswith("Consistently out") or v.startswith("Lower"):
                    cell.fill = pos
                elif v.startswith("Consistently under") or v.startswith("Higher"):
                    cell.fill = neg
    ws.row_dimensions[hdr_row].height = 48


def write_outputs(results, compare, xlsx, js, period):
    long, by_year, ex2020 = results
    sc = scorecard(long, by_year, ex2020)

    nice = {"N": "# Signals", "Avg": "Avg Return %", "Median": "Median %", "Win": "Win Rate %",
            "BeatSPY": "Beat SPY %", "vsSPY": "vs SPY %", "Edge": "Edge %", "MedEdge": "Median Edge %",
            "DD": "Avg Worst Drop %", "Big": "Fell 20%+ %"}
    order = list(sc.index)

    def wide(cols):
        w = long.pivot(index="Signal", columns="Horizon", values=cols)
        w = w.reindex(order)
        w.columns = [f"{h} {nice[c]}" for c, h in w.columns]
        return w[[f"{h} {nice[c]}" for h in HORIZONS for c in cols]]

    returns = wide(["N", "Avg", "Median", "Win", "BeatSPY", "vsSPY", "Edge", "MedEdge"])
    risk = wide(["DD", "Big"])

    bias = None
    if compare is not None:
        old_long, old_year, _ = compare
        o = old_long[old_long.Horizon == "3M"].set_index("Signal")
        n = long[long.Horizon == "3M"].set_index("Signal")
        bias = pd.DataFrame({
            "Old: 3M Avg %": o["Avg"], "Point-in-time: 3M Avg %": n["Avg"],
            "Old: 3M Edge %": o["Edge"], "Point-in-time: 3M Edge %": n["Edge"],
            "Change in Edge": n["Edge"] - o["Edge"],
            "Old: Years Edge > 0": [f"{int((old_year.loc[s].dropna() > 0).sum())} / {int(old_year.loc[s].notna().sum())}"
                                    if s in old_year.index else "—" for s in o.index],
        }).reindex(order)
        bias["Point-in-time: Years Edge > 0"] = sc["Years Edge > 0"]

    with pd.ExcelWriter(xlsx, engine="openpyxl") as xw:
        sc.round(2).to_excel(xw, sheet_name="Scorecard", startrow=2)
        returns.round(2).to_excel(xw, sheet_name="Returns", startrow=2)
        risk.round(2).to_excel(xw, sheet_name="Risk", startrow=2)
        by_year.round(1).to_excel(xw, sheet_name="By Year (3M Edge)", startrow=2)
        if bias is not None:
            bias.round(2).to_excel(xw, sheet_name="Bias Check", startrow=2)
        pd.DataFrame(NOTES, columns=["Item", "Explanation"]).to_excel(xw, sheet_name="Notes", index=False)

        titles = {"Scorecard": "Scorecard — 3M unless noted",
                  "Returns": "Returns after each signal",
                  "Risk": "Downside after each signal (compare with the baseline row)",
                  "By Year (3M Edge)": "3-month edge by calendar year",
                  "Bias Check": "Old method (today's members) vs point-in-time membership"}
        from openpyxl.styles import Alignment, Font, PatternFill
        for ws in xw.book.worksheets:
            if ws.title == "Notes":
                ws.column_dimensions["A"].width = 22
                ws.column_dimensions["B"].width = 120
                for c in ws[1]:
                    c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")
                for row in ws.iter_rows(min_row=2):
                    if row[0].value and not row[1].value:
                        row[0].font = Font(bold=True, size=12)
                    row[1].alignment = Alignment(wrap_text=True, vertical="top")
                continue
            style_sheet(ws, f"{titles[ws.title]} · S&P 500, {period}", hdr_row=3)

    base = sc.loc["Baseline: any stock, any day"]
    out = {"period": period, "version": 2,
           "baseline": {"big6": round(float(base["6M Fell 20%+ %"]), 1), "avg3": round(float(base["3M Avg Return %"]), 2)},
           "signals": {}}
    m3 = long[long.Horizon == "3M"].set_index("Signal")
    for name in sc.index:
        if name.startswith("Baseline"):
            continue
        r = sc.loc[name]
        out["signals"][name] = {
            "type": r["Type"], "dir": r["Bull/Bear"], "n": int(r["# Signals (3M)"]),
            "avg": round(float(r["3M Avg Return %"]), 2), "win": round(float(m3.loc[name, "Win"]), 1),
            "edge": round(float(r["3M Edge %"]), 2), "edge6": round(float(r["6M Edge %"]), 2),
            "years_positive": r["Years Edge > 0"], "big6": round(float(r["6M Fell 20%+ %"]), 1),
            "verdict": r["Return Verdict"], "risk": r["Risk Verdict (6M)"],
            "ex2020": None if pd.isna(r["3M Edge ex-2020 %"]) else round(float(r["3M Edge ex-2020 %"]), 2),
        }
    with open(js, "w") as fh:
        json.dump(out, fh, indent=1)
    return sc, bias


def main():
    p = argparse.ArgumentParser(description="Backtest S&P 500 technical signals")
    p.add_argument("--start", default="2009-01-01", help="Price history start (signals begin ~1 year later)")
    p.add_argument("--membership", default=MEMBERSHIP_URL, help="Historical membership CSV (URL or file)")
    p.add_argument("--current-only", action="store_true", help="Old method: today's members only")
    p.add_argument("--out", default="backtest_results.xlsx")
    a = p.parse_args()

    current = get_current_members()
    membership = None
    if not a.current_only:
        try:
            print("Loading point-in-time S&P 500 membership...")
            membership = load_membership(a.membership, a.start)
        except Exception as e:  # noqa: BLE001
            print(f"  Couldn't load membership ({e}). Falling back to today's members only.")
    universe = set(current) | (set().union(*membership.values) if membership is not None else set())

    print(f"Downloading {len(universe)} tickers + SPY since {a.start}. Expect a few minutes, and some "
          f"'possibly delisted' messages for old tickers — that's normal.")
    close, high, low, vol, spy = download(universe, a.start)
    factors = None
    try:
        factors = factor_returns(a.start)
        print(f"Factor data: {factors.index[0]} to {factors.index[-1]}")
    except Exception as e:  # noqa: BLE001
        print(f"  Factor data unavailable ({e}); residual momentum skipped this run.")
    print(f"Got prices for {close.shape[1]} stocks. Running backtest...")
    cur_mask = np.broadcast_to(close.columns.isin(current)[None, :], close.shape)
    pit_df = membership_mask(membership, close.index, close.columns) if membership is not None else None
    P = prepare(close, high, low, vol, spy, pit_df if pit_df is not None
                else pd.DataFrame(cur_mask, index=close.index, columns=close.columns), factors)

    if membership is not None:
        pit = pit_df.values
        results, compare = evaluate(P, pit), evaluate(P, cur_mask)
        removed = sorted(set(close.columns) - set(current))
        print(f"  Includes {len(removed)} stocks that were in the S&P 500 at some point but aren't today.")
    else:
        results, compare = evaluate(P, cur_mask), None

    sig_days = P["index"][P["valid"].any(axis=1)]
    period = f"{sig_days[0].date()} to {P['index'][-1].date()}"
    sc, bias = write_outputs(results, compare, a.out, "backtest_summary.json", period)

    pd.set_option("display.width", 200)
    show = sc[["Type", "3M Edge %", "Years Edge > 0", "3M Edge ex-2020 %", "6M Edge %",
               "6M Fell 20%+ %", "Return Verdict", "Risk Verdict (6M)"]].copy()
    for c in ["3M Edge %", "3M Edge ex-2020 %", "6M Edge %", "6M Fell 20%+ %"]:
        show[c] = show[c].astype(float).round(2)
    print("\nScorecard:\n")
    print(show.to_string())
    if bias is not None:
        print("\nBias check (3M edge, old method -> point-in-time):\n")
        print(bias[["Old: 3M Edge %", "Point-in-time: 3M Edge %", "Change in Edge"]].astype(float).round(2).to_string())
    print(f"\nSaved: {a.out} and backtest_summary.json")


if __name__ == "__main__":
    main()
