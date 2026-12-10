"""
S&P 500 Technical Screener
--------------------------
Pulls the current S&P 500 constituents, downloads ~2 years of daily prices,
and flags which stocks qualify for common chart setups:

  * 8 EMA vs 21 EMA           (trend + recent bullish/bearish crossovers)
  * 50 SMA vs 200 SMA         (trend + recent golden/death crosses)
  * Price above 50 / 200 SMA
  * New 52-week highs / lows  (today and within the last N days)
  * Full bullish MA stack     (Price > 8 EMA > 21 EMA > 50 SMA > 200 SMA)
  * RSI(14) and % off 52-week high for context

Output: an Excel workbook (one tab per screen) and sp500_dashboard.html, which
opens on a ranked Buy Candidates view (uptrend + momentum + pullback).
If backtest_summary.json (from sp500_backtest.py) is in the same folder, the
dashboard shows each screen's historical edge.

Setup (one time):
    pip install yfinance pandas openpyxl lxml requests

Run in Jupyter (same folder as this file):
    %run sp500_screener.py

Run:
    python sp500_screener.py                      # full S&P 500
    python sp500_screener.py --tickers AAPL MSFT  # quick test on a few names
    python sp500_screener.py --cross-days 3 --ma-cross-days 20 --out my_screen.xlsx
"""

import argparse
import datetime as dt
import sys
from io import StringIO

import numpy as np
import pandas as pd


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
def get_sp500_constituents() -> pd.DataFrame:
    """Current S&P 500 members (ticker, name, sector) from Wikipedia."""
    import requests

    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    html = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30).text
    tbl = pd.read_html(StringIO(html))[0]
    tbl = tbl.rename(columns={"Symbol": "Ticker", "Security": "Name", "GICS Sector": "Sector"})
    # Yahoo uses '-' where Wikipedia uses '.' (e.g., BRK.B -> BRK-B)
    tbl["Ticker"] = tbl["Ticker"].str.replace(".", "-", regex=False)
    return tbl[["Ticker", "Name", "Sector"]].set_index("Ticker")


def download_prices(tickers, period="4y"):
    """Return (close, high, low, volume) DataFrames: rows = dates, columns = tickers."""
    import yfinance as yf

    data = yf.download(
        list(tickers), period=period, interval="1d",
        auto_adjust=True, progress=True, threads=True, group_by="column",
    )
    if isinstance(data.columns, pd.MultiIndex):
        close, high, low, vol = data["Close"], data["High"], data["Low"], data["Volume"]
    else:  # single ticker
        t = list(tickers)[0]
        close, high, low, vol = (data[[c]].rename(columns={c: t}) for c in ("Close", "High", "Low", "Volume"))

    good = close.columns[close.notna().sum() > 0]
    missing = sorted(set(tickers) - set(good))
    if missing:
        print(f"\nNo data for {len(missing)} ticker(s): {', '.join(missing)}")
    return close[good], high[good], low[good], vol[good]


# --------------------------------------------------------------------------
# Indicators
# --------------------------------------------------------------------------
def _crosses(fast: pd.DataFrame, slow: pd.DataFrame):
    """Boolean frames marking the day fast crosses above / below slow."""
    above = fast > slow
    prev_above = fast.shift(1) > slow.shift(1)
    valid = fast.notna() & slow.notna() & fast.shift(1).notna() & slow.shift(1).notna()
    up = above & ~prev_above & valid
    down = ~above & prev_above & valid
    return up, down


def _days_since(events: pd.DataFrame) -> pd.Series:
    """Trading days since the most recent True in each column (NaN if never)."""
    rev = events.iloc[::-1].reset_index(drop=True)
    out = rev.idxmax().astype(float)
    out[~rev.any()] = np.nan
    return out


def rsi(close: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + gain / loss)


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


def compute_signals(close, high, low, vol, cross_days=5, ma_cross_days=10, high_low_days=5, top=25, factors=None):
    close, high, low = close.ffill(), high.ffill(), low.ffill()
    vol = vol.fillna(0)
    rel_vol = vol / vol.rolling(50).mean()

    ema8 = close.ewm(span=8, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()
    sma50 = close.rolling(50).mean()
    sma200 = close.rolling(200).mean()
    hi52 = high.rolling(252, min_periods=200).max()
    lo52 = low.rolling(252, min_periods=200).min()

    ema_up, ema_dn = _crosses(ema8, ema21)
    sma_up, sma_dn = _crosses(sma50, sma200)
    new_hi = high >= hi52
    new_lo = low <= lo52

    last = lambda df: df.iloc[-1]
    c = last(close)
    out = pd.DataFrame({
        "Close": c,
        "Chg %": (c / close.iloc[-2] - 1) * 100,
        "8 EMA": last(ema8),
        "21 EMA": last(ema21),
        "50 SMA": last(sma50),
        "200 SMA": last(sma200),
        "52W High": last(hi52),
        "52W Low": last(lo52),
        "% Off 52W High": (c / last(hi52) - 1) * 100,
        "% Above 52W Low": (c / last(lo52) - 1) * 100,
        "RSI 14": last(rsi(close)),
        "Rel Vol": last(rel_vol),
        "8 > 21 EMA": last(ema8) > last(ema21),
        "Days Since 8/21 Bull Cross": _days_since(ema_up),
        "Days Since 8/21 Bear Cross": _days_since(ema_dn),
        "50 > 200 SMA": last(sma50) > last(sma200),
        "Days Since Golden Cross": _days_since(sma_up),
        "Days Since Death Cross": _days_since(sma_dn),
        "Above 50 SMA": c > last(sma50),
        "Above 200 SMA": c > last(sma200),
        "New 52W High Today": last(new_hi),
        "New 52W Low Today": last(new_lo),
        f"New 52W High ({high_low_days}d)": new_hi.tail(high_low_days).any(),
        f"New 52W Low ({high_low_days}d)": new_lo.tail(high_low_days).any(),
        f"New 52W High on Volume ({high_low_days}d)": (new_hi & (rel_vol > 1.5)).tail(high_low_days).any(),
    })
    out["Bull MA Stack"] = (c > out["8 EMA"]) & (out["8 EMA"] > out["21 EMA"]) & \
                           (out["21 EMA"] > out["50 SMA"]) & (out["50 SMA"] > out["200 SMA"])
    out["Bear MA Stack"] = (c < out["8 EMA"]) & (out["8 EMA"] < out["21 EMA"]) & \
                           (out["21 EMA"] < out["50 SMA"]) & (out["50 SMA"] < out["200 SMA"])

    # Buy Score (same definition as sp500_backtest.py):
    #   only stocks in an uptrend (price > 200-day and 50-day > 200-day) qualify;
    #   score = 50% momentum percentile (12-month return skipping the last month)
    #         + 50% pullback percentile (lower RSI(14) = bigger dip = higher score)
    mom = last(close.shift(21) / close.shift(252) - 1)
    mom_pct = mom.rank(pct=True)
    pull_pct = 1 - out["RSI 14"].rank(pct=True)
    uptrend = (c > out["200 SMA"]) & (out["50 SMA"] > out["200 SMA"])
    out["12-1 Mom %"] = mom * 100
    out["3M Return %"] = (c / close.iloc[-64] - 1) * 100 if len(close) > 64 else np.nan
    out["Mom Pctile"] = mom_pct * 100
    out["Pullback Pctile"] = pull_pct * 100
    out["Buy Score"] = (100 * (0.5 * mom_pct + 0.5 * pull_pct)).where(uptrend)
    candidates = out["Buy Score"].rank(ascending=False, method="first") <= top

    # Weinstein 10-week / 30-week averages of weekly closes; rising = higher than 4 weeks ago
    ma10w, ma30w, up10, up30, dn30 = weekly_trend(close)
    out["10W MA"], out["30W MA"] = last(ma10w), last(ma30w)
    out["10W Rising"], out["30W Rising"] = last(up10), last(up30)
    u30 = up30.fillna(False).astype(bool)
    turned = u30 & ~u30.shift(1, fill_value=False)
    out["Days Since 30W Turned Up"] = _days_since(turned)
    stage2 = (c > out["30W MA"]) & (out["30W Rising"] == True)
    stage4 = (c < out["30W MA"]) & (last(dn30) == True)
    out["Stage"] = np.where(out["30W MA"].isna(), None, np.where(stage2, "Stage 2", np.where(stage4, "Stage 4", "Transition")))

    # Momentum-adjusted pullback = 12M return - 3M return - 3 x 1M return (same as sp500_backtest.py)
    if len(close) > 253:
        r12, r3, r1 = (c / close.iloc[-1 - k] - 1 for k in (252, 63, 21))
        out["MPS"] = (r12 - r3 - 3 * r1) * 100
    else:
        out["MPS"] = np.nan
    out["MPS Pctile"] = out["MPS"].rank(pct=True) * 100
    in_trend = (out["Stage"] == "Stage 2") | ((out["Above 200 SMA"] == True) & (out["50 > 200 SMA"] == True))
    mps_raw = out["MPS"].rank(ascending=False, method="first") <= top
    mps_guard = out["MPS"].where(in_trend).rank(ascending=False, method="first") <= top

    # Residual momentum (same definition as sp500_backtest.py), formed at the last completed month-end
    out["Resid Mom"], out["Resid Mom (mkt)"] = np.nan, np.nan
    if factors is not None:
        mret = monthly_returns(close, drop_partial=True)
        for col, kind in (("Resid Mom", "ff3"), ("Resid Mom (mkt)", "mkt")):
            rm = residual_momentum(mret, factors, kind)
            if not rm.empty:
                out[col] = rm.iloc[-1].reindex(out.index)
    out["Resid Pctile"] = out["Resid Mom"].rank(pct=True) * 100
    out["Resid Pctile (mkt)"] = out["Resid Mom (mkt)"].rank(pct=True) * 100

    # Not enough history for the 200 SMA -> don't let NaN comparisons count as False signals
    short_hist = out["200 SMA"].isna()
    for col in ["50 > 200 SMA", "Above 200 SMA", "Bull MA Stack", "Bear MA Stack"]:
        out[col] = out[col].astype(object).where(~short_hist, None)

    screens = {
        "Buy Candidates": candidates,
        "Momentum Pullback": mps_guard,
        "Momentum Pullback (raw)": mps_raw,
        "12-1 Momentum (top 20%)": out["Mom Pctile"] >= 80,
        "12-1 Momentum (bottom 20%)": out["Mom Pctile"] <= 20,
        "Residual Momentum (top 20%)": out["Resid Pctile"] >= 80,
        "Residual Momentum (bottom 20%)": out["Resid Pctile"] <= 20,
        "Residual Momentum, market-only (top 20%)": out["Resid Pctile (mkt)"] >= 80,
        "8-21 Bull Cross": out["Days Since 8/21 Bull Cross"] < cross_days,
        "8-21 Bear Cross": out["Days Since 8/21 Bear Cross"] < cross_days,
        "8-21 Bull Cross + Above 200": (out["Days Since 8/21 Bull Cross"] < cross_days) & (out["Above 200 SMA"] == True),
        "8 above 21 EMA": out["8 > 21 EMA"] == True,
        "Golden Cross": out["Days Since Golden Cross"] < ma_cross_days,
        "Death Cross": out["Days Since Death Cross"] < ma_cross_days,
        "50 above 200 SMA": out["50 > 200 SMA"] == True,
        "Above 200 SMA": out["Above 200 SMA"] == True,
        "Stage 2 (above rising 30W)": out["Stage"] == "Stage 2",
        "10W & 30W Rising": (out["10W MA"] > out["30W MA"]) & (out["10W Rising"] == True) & (out["30W Rising"] == True),
        "30W Just Turned Up": out["Days Since 30W Turned Up"] < ma_cross_days,
        "Stage 4 (below falling 30W)": out["Stage"] == "Stage 4",
        "New 52W Highs": out[f"New 52W High ({high_low_days}d)"],
        "New 52W Highs on Volume": out[f"New 52W High on Volume ({high_low_days}d)"],
        "New 52W Lows": out[f"New 52W Low ({high_low_days}d)"],
        "Bull MA Stack": out["Bull MA Stack"] == True,
        "Bear MA Stack": out["Bear MA Stack"] == True,
    }
    return out, screens


# --------------------------------------------------------------------------
# Excel output
# --------------------------------------------------------------------------
def write_excel(results, screens, path, asof, settings):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    green, red = PatternFill("solid", fgColor="C6EFCE"), PatternFill("solid", fgColor="FFC7CE")
    header_fill = PatternFill("solid", fgColor="1F3864")

    summary = pd.DataFrame({
        "Screen": list(screens),
        "# Stocks": [int(m.fillna(False).sum()) for m in screens.values()],
    })
    summary["% of Universe"] = (summary["# Stocks"] / len(results) * 100).round(1)

    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="Summary", index=False, startrow=3)
        ws = xw.sheets["Summary"]
        ws["A1"] = f"S&P 500 Technical Screen — data as of {asof}"
        ws["A1"].font = Font(bold=True, size=14)
        ws["A2"] = settings

        ordered = results.sort_values("% Off 52W High", ascending=False)
        ordered.to_excel(xw, sheet_name="All Stocks")
        for name, mask in screens.items():
            df = ordered[mask.reindex(ordered.index).fillna(False).astype(bool)]
            if name == "Buy Candidates":
                df = df.sort_values("Buy Score", ascending=False)
            df.to_excel(xw, sheet_name=name[:31])

        for ws in xw.book.worksheets:
            hdr_row = 4 if ws.title == "Summary" else 1
            for cell in ws[hdr_row]:
                if cell.value is not None:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = header_fill
                    cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            ws.row_dimensions[hdr_row].height = 32
            if ws.title == "Summary":
                for col, w in zip("ABC", (24, 10, 14)):
                    ws.column_dimensions[col].width = w
                continue

            ws.freeze_panes = "B2"
            ws.auto_filter.ref = ws.dimensions
            headers = [c.value for c in ws[1]]
            for idx, h in enumerate(headers, start=1):
                letter = get_column_letter(idx)
                ws.column_dimensions[letter].width = 26 if h == "Name" else (20 if h == "Sector" else 12)
                for cell in ws[letter][1:]:
                    v = cell.value
                    if isinstance(v, bool):
                        cell.value = "Yes" if v else ""
                        if v:
                            cell.fill = red if any(k in str(h) for k in ("Bear", "Low", "Death")) else green
                        cell.alignment = Alignment(horizontal="center")
                    elif isinstance(v, float):
                        if h and h.startswith("Days Since"):
                            cell.number_format = "0"
                        elif h and (h in ("Buy Score", "MPS") or "Pctile" in h):
                            cell.number_format = "0"
                        elif h and ("%" in h or h in ("RSI 14", "Rel Vol")):
                            cell.number_format = "0.0"
                        else:
                            cell.number_format = "#,##0.00"



# --------------------------------------------------------------------------
# ETFs & sectors (live trend status + rotation picks)
# --------------------------------------------------------------------------
ETF_SECTORS = {
    "XLK": "Technology", "XLF": "Financials", "XLV": "Health Care", "XLE": "Energy",
    "XLI": "Industrials", "XLY": "Consumer Discretionary", "XLP": "Consumer Staples",
    "XLU": "Utilities", "XLB": "Materials", "XLRE": "Real Estate", "XLC": "Communication Services",
}
ETF_ASSETS = {
    "SPY": "S&P 500", "QQQ": "Nasdaq 100", "MDY": "Mid caps (S&P 400)", "IWM": "Small caps (Russell 2000)",
    "EFA": "International developed", "EEM": "Emerging markets",
    "TLT": "20+ yr Treasuries", "IEF": "7-10 yr Treasuries", "LQD": "Investment-grade corporates",
    "HYG": "High-yield bonds", "TIP": "TIPS", "GLD": "Gold", "DBC": "Commodities", "VNQ": "US REITs",
}


def get_etf_view(close=None):
    """Trend status for sector and asset-class ETFs, plus this month's rotation picks
    (same rules as etf_backtest.py)."""
    if close is None:
        import yfinance as yf
        data = yf.download(list(ETF_SECTORS) + list(ETF_ASSETS), period="3y", interval="1d",
                           auto_adjust=True, progress=False, threads=True, group_by="column")
        close = data["Close"]
    close = close.dropna(how="all").ffill(limit=5)
    me = close.groupby(close.index.to_period("M")).tail(1)
    # if the latest month isn't finished, the rotation uses the last COMPLETED month-end
    if me.index[-1] == close.index[-1] and close.index[-1].month == (close.index[-1] + pd.offsets.BDay(1)).month:
        me = me.iloc[:-1]
    ret = lambda k: (close.iloc[-1] / close.iloc[-1 - k] - 1) * 100
    s50, s200 = close.rolling(50).mean().iloc[-1], close.rolling(200).mean().iloc[-1]
    ten = me.rolling(10).mean().iloc[-1]
    in10 = me.iloc[-1] > ten
    score_live = sum(close.iloc[-1] / close.iloc[-1 - k] - 1 for k in (63, 126, 252)) / 3 * 100
    score_me = sum(me.iloc[-1] / me.iloc[-1 - k] - 1 for k in (3, 6, 12)) / 3 * 100
    sec_rank = score_live[[t for t in ETF_SECTORS if t in close.columns]].rank(ascending=False)
    tail = close.iloc[-126::2]

    rows = []
    for t, name in {**ETF_ASSETS, **ETF_SECTORS}.items():
        if t not in close.columns or close[t].notna().sum() < 260:
            continue
        rows.append({
            "t": t, "n": name, "g": "Sector" if t in ETF_SECTORS else "Asset class",
            "c": _num(close[t].iloc[-1]), "r1": _num(ret(21)[t], 1), "r3": _num(ret(63)[t], 1),
            "r12": _num(ret(252)[t], 1), "a200": bool(close[t].iloc[-1] > s200[t]),
            "m": bool(s50[t] > s200[t]), "ten": bool(in10[t]),
            "sc": _num(score_live[t], 1), "rk": int(sec_rank[t]) if t in sec_rank.index else None,
            "px": [_num(v) for v in tail[t].values],
        })
    secs = score_me[[t for t in ETF_SECTORS if t in score_me.index]].dropna()
    picks = [{"t": t, "n": ETF_SECTORS[t], "sc": _num(secs[t], 1), "ten": bool(in10.get(t, False))}
             for t in secs.nlargest(3).index]
    return {"rows": rows, "picks": picks, "month": str(me.index[-1].date()), "asof": str(close.index[-1].date())}

# --------------------------------------------------------------------------
# HTML dashboard
# --------------------------------------------------------------------------
SCREEN_INFO = {
    # screen name: (description, bearish?, backtest key)
    "Buy Candidates": ("The {top} highest Buy Scores today: strong 12-month momentum plus a short-term pullback, uptrends only.", False, "Buy Score: Top 25"),
    "Momentum Pullback": ("Top {top} by 12-month return - 3-month return - 3 x 1-month return, among stocks still in an uptrend: strong over the year, dipped last month.", False, "Momentum Pullback: Top 25 in Uptrend"),
    "Momentum Pullback (raw)": ("Top {top} by the same formula with no trend filter. Can include stocks that broke down last month.", False, "Momentum Pullback: Top 25"),
    "12-1 Momentum (top 20%)": ("Classic Jegadeesh-Titman momentum: return from 12 months ago to 1 month ago, top fifth of the S&P 500. Skips the last month to avoid short-term reversal.", False, "State: Top 20% Momentum"),
    "12-1 Momentum (bottom 20%)": ("The weakest fifth of the S&P 500 by 12-1 momentum. In the backtest, these crashed more often than average.", True, "State: Bottom 20% Momentum"),
    "Residual Momentum (top 20%)": ("Top fifth by residual momentum: stock-specific strength over months t-12 to t-2 after removing market, size and value effects, scaled by its consistency.", False, "State: Top 20% Residual Momentum"),
    "Residual Momentum (bottom 20%)": ("Bottom fifth by residual momentum: the weakest stock-specific performance after removing market, size and value effects.", True, "State: Bottom 20% Residual Momentum"),
    "Residual Momentum, market-only (top 20%)": ("Top fifth by the simplified version: stock-specific strength after removing only the market's effect (beta).", False, "State: Top 20% Residual Momentum (market-only)"),
    "8-21 Bull Cross": ("8-day EMA crossed above the 21-day EMA in the last {cd} trading days.", False, "8-21 Bull Cross"),
    "8-21 Bull Cross + Above 200": ("Fresh 8/21 bullish cross while the stock is above its 200-day.", False, "8-21 Bull Cross + Above 200"),
    "8-21 Bear Cross": ("8-day EMA crossed below the 21-day EMA in the last {cd} trading days.", True, "8-21 Bear Cross"),
    "8 above 21 EMA": ("8-day EMA is above the 21-day EMA. Short-term uptrend in place.", False, "State: 8 above 21 EMA"),
    "Golden Cross": ("50-day SMA crossed above the 200-day SMA in the last {mcd} trading days.", False, "Golden Cross"),
    "Death Cross": ("50-day SMA crossed below the 200-day SMA in the last {mcd} trading days.", True, "Death Cross"),
    "50 above 200 SMA": ("50-day SMA is above the 200-day SMA. Long-term uptrend in place.", False, "State: 50 above 200 SMA"),
    "Above 200 SMA": ("Price is above its 200-day SMA.", False, "State: Above 200 SMA"),
    "Stage 2 (above rising 30W)": ("Price above a rising 30-week average (Weinstein Stage 2, the advancing stage).", False, "State: Stage 2 (above rising 30W)"),
    "10W & 30W Rising": ("10-week average above the 30-week, and both rising. Uptrend confirmed on both timeframes.", False, "State: 10W & 30W Rising"),
    "30W Just Turned Up": ("The 30-week average started rising in the last {mcd} trading days.", False, "30W Turns Up"),
    "Stage 4 (below falling 30W)": ("Price below a falling 30-week average (Weinstein Stage 4, the declining stage).", True, "State: Stage 4 (below falling 30W)"),
    "New 52W Highs": ("Made a new 52-week high in the last {hl} trading days.", False, "New 52W High"),
    "New 52W Highs on Volume": ("New 52-week high in the last {hl} days on volume at least 1.5x its 50-day average.", False, "New 52W High on Volume"),
    "New 52W Lows": ("Made a new 52-week low in the last {hl} trading days.", True, "New 52W Low"),
    "Bull MA Stack": ("Price > 8 EMA > 21 EMA > 50 SMA > 200 SMA. Every timeframe trending up.", False, "State: Bull MA Stack"),
    "Bear MA Stack": ("Price < 8 EMA < 21 EMA < 50 SMA < 200 SMA. Every timeframe trending down.", True, "State: Bear MA Stack"),
}


def _num(v, nd=2):
    try:
        if v is None or pd.isna(v):
            return None
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


def write_dashboard(results, screens, path, asof, args, backtest=None, close=None, etf=None, etf_bt=None):
    import json

    def flag(v):
        return None if v is None or (isinstance(v, float) and np.isnan(v)) else bool(v)

    # 6-month mini charts: every 2nd close + 50-day SMA
    spark = {}
    if close is not None:
        cl = close.ffill()
        s50 = cl.rolling(50).mean()
        tail, tail50 = cl.iloc[-126::2], s50.iloc[-126::2]
        for t in results.index:
            if t in tail.columns:
                spark[t] = ([_num(v) for v in tail[t].values], [_num(v) for v in tail50[t].values])

    rows = []
    for t, r in results.iterrows():
        bull, bear = r["Days Since 8/21 Bull Cross"], r["Days Since 8/21 Bear Cross"]
        gold, death = r["Days Since Golden Cross"], r["Days Since Death Cross"]
        sp = spark.get(t, ([], []))
        rows.append({
            "t": t, "n": r["Name"] if isinstance(r["Name"], str) else "",
            "s": r["Sector"] if isinstance(r["Sector"], str) else "",
            "c": _num(r["Close"]), "chg": _num(r["Chg %"]), "off": _num(r["% Off 52W High"], 1),
            "rsi": _num(r["RSI 14"], 0), "rv": _num(r["Rel Vol"]),
            "e": flag(r["8 > 21 EMA"]), "ed": _num(bull if r["8 > 21 EMA"] else bear, 0),
            "m": flag(r["50 > 200 SMA"]), "md": _num(gold if r["50 > 200 SMA"] else death, 0),
            "a200": flag(r["Above 200 SMA"]), "a50": flag(r["Above 50 SMA"]),
            "stg": r["Stage"] if isinstance(r["Stage"], str) else None,
            "sc": _num(r["Buy Score"], 0), "mp": _num(r["Mom Pctile"], 0), "pp": _num(r["Pullback Pctile"], 0),
            "mps": _num(r["MPS"], 1), "rm": _num(r["Resid Mom"], 2),
            "mom": _num(r["12-1 Mom %"], 1), "r3": _num(r["3M Return %"], 1),
            "px": sp[0], "ma": sp[1],
        })

    fmt = dict(cd=args.cross_days, mcd=args.ma_cross_days, hl=args.high_low_days, top=args.top)
    bt_sig = (backtest or {}).get("signals", {})
    scr = []
    for name, mask in screens.items():
        desc, bearish, key = SCREEN_INFO.get(name, ("", False, None))
        tick = list(mask[mask.fillna(False).astype(bool)].index)
        if name == "Buy Candidates":
            tick = list(results.loc[tick, "Buy Score"].sort_values(ascending=False).index)
        scr.append({"name": name, "desc": desc.format(**fmt), "bear": bearish, "tickers": tick,
                    "bt": bt_sig.get(key) if key else None, "btkey": key})

    n = len(results)
    pct = lambda s: round(100 * (s == True).sum() / max(n, 1))
    hl = args.high_low_days
    breadth = {
        "n": n, "a200": pct(results["Above 200 SMA"]), "a50": pct(results["Above 50 SMA"]),
        "e821": pct(results["8 > 21 EMA"]), "m50": pct(results["50 > 200 SMA"]),
        "hi": int(results[f"New 52W High ({hl}d)"].sum()), "lo": int(results[f"New 52W Low ({hl}d)"].sum()),
        "bull": int((results["Bull MA Stack"] == True).sum()), "bear": int((results["Bear MA Stack"] == True).sum()),
        "up": int((results["Buy Score"].notna()).sum()),
    }
    sectors = []
    if results["Sector"].notna().any():
        for sec, g in results.groupby("Sector"):
            sectors.append({"s": sec, "n": len(g),
                            "a200": round(100 * (g["Above 200 SMA"] == True).mean()),
                            "a50": round(100 * (g["Above 50 SMA"] == True).mean()),
                            "chg": _num(g["Chg %"].mean())})
        sectors.sort(key=lambda d: -d["a200"])

    payload = {"asof": str(asof), "hl": hl, "top": args.top, "rows": rows, "screens": scr,
               "params": {"cd": args.cross_days, "mcd": args.ma_cross_days, "hl": args.high_low_days, "top": args.top},
               "breadth": breadth, "sectors": sectors,
               "btperiod": (backtest or {}).get("period"), "btbase": (backtest or {}).get("baseline"),
               "etf": etf, "etfbt": etf_bt}
    html = DASHBOARD_TEMPLATE.replace("__DATA__", json.dumps(payload, default=str)
                                      .replace("</", "<\\/"))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)


DASHBOARD_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>S&amp;P 500 Technical Screen</title>
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="manifest" href="manifest.webmanifest">
<meta name="apple-mobile-web-app-title" content="S&amp;P Screen">
<meta name="theme-color" content="#0b1020">
<style>
:root{
  --bg:#f5f6f8; --panel:#ffffff; --ink:#111827; --muted:#6b7280; --faint:#9ca3af; --line:#e5e7eb; --soft:#f3f4f6;
  --up:#047857; --up-bg:#e7f6ef; --dn:#b91c1c; --dn-bg:#fdeeee; --accent:#1e3a8a; --accent-soft:#e8edfb; --accent-ink:#fff;
  --shadow:0 1px 2px rgba(16,24,40,.04),0 1px 3px rgba(16,24,40,.06);
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --accent:#8fb0ff; --accent-soft:#1b2744; --accent-ink:#0b0f19;
  --shadow:none;
}}
:root[data-theme="dark"]{
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --accent:#8fb0ff; --accent-soft:#1b2744; --accent-ink:#0b0f19;
  --shadow:none;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1240px;margin:0 auto;padding:28px 16px 56px}
.switch{display:inline-flex;flex-wrap:wrap;max-width:100%;background:var(--soft);border:1px solid var(--line);border-radius:99px;padding:3px;margin-bottom:16px}
.switch a{padding:6px 14px;border-radius:99px;font-weight:600;font-size:13px;color:var(--muted);text-decoration:none}
.switch a.on{background:var(--accent);color:var(--accent-ink)}
.switch a:not(.on):hover{color:var(--ink)}
@media (max-width:420px){.switch a{padding:6px 9px;font-size:12.5px}}
.num{font-variant-numeric:tabular-nums}
a{color:inherit}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
h1{font-size:24px;line-height:1.2;margin:0;letter-spacing:-.02em;font-weight:700}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
.iconbtn{background:var(--panel);border:1px solid var(--line);color:var(--muted);border-radius:8px;padding:6px 10px;font:inherit;font-size:13px;cursor:pointer}
.pulse{display:flex;flex-wrap:wrap;gap:8px 22px;margin:18px 0 20px;padding:12px 16px;background:var(--panel);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow);font-size:13px;color:var(--muted)}
.pulse b{color:var(--ink);font-weight:650}
.pulse .tone{font-weight:650}
.tabs{display:inline-flex;flex-wrap:wrap;max-width:100%;background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:3px;gap:2px;margin-bottom:18px}
.tab{border:0;background:transparent;color:var(--muted);font:inherit;font-weight:600;font-size:13px;padding:7px 14px;border-radius:7px;cursor:pointer}
.tab.on{background:var(--panel);color:var(--ink);box-shadow:var(--shadow)}
.view{display:none}.view.on{display:block}
.guide{display:grid;grid-template-columns:230px minmax(0,1fr);gap:32px;align-items:start}
.gindex{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto;font-size:13px;padding:4px 6px 4px 0;scrollbar-width:thin}
.gindex a{display:block;color:var(--muted);text-decoration:none;padding:5px 10px;border-radius:8px;border-left:2px solid transparent;transition:background .2s,color .2s,border-color .2s}
.gindex a:hover{background:var(--soft);color:var(--ink)}
.gindex a.on{color:var(--ink);background:var(--soft);border-left-color:var(--accent);font-weight:600}
.gi-h{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);font-weight:650;margin:16px 0 4px 10px}
.gi-h:first-child{margin-top:0}
.gmain{min-width:0;max-width:820px}
.gsearch{position:relative;margin-bottom:22px}
.gsearch input{width:100%;padding:11px 14px 11px 38px;border-radius:12px;font-size:14px;transition:border-color .2s,box-shadow .2s}
.gsearch input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 20%,transparent)}
.gsearch svg{position:absolute;left:13px;top:50%;transform:translateY(-50%);color:var(--faint)}
.gjump{display:none;width:100%;margin-bottom:12px;padding:10px 12px;border-radius:12px;font-size:14px}
.gstart{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:20px 22px;margin-bottom:34px;box-shadow:var(--shadow)}
.gstart h2{font-size:19px;margin:0 0 4px;letter-spacing:-.01em}
.gstart>p{margin:0 0 16px;color:var(--muted);font-size:14px;line-height:1.6;max-width:62ch}
.gtiles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.gtile{background:var(--bg);border:1px solid var(--line);border-radius:12px;padding:13px 15px}
.gtile b{display:block;font-size:14px;margin-bottom:3px}
.gtile p{margin:0;font-size:13.5px;line-height:1.6;color:var(--muted)}
.gkinds{display:flex;flex-wrap:wrap;gap:8px 16px;margin-top:14px;font-size:13px;color:var(--muted)}
.gsec{margin-bottom:40px;scroll-margin-top:16px}
.gsec>h2{font-size:20px;margin:0 0 4px;letter-spacing:-.015em}
.gnote{color:var(--muted);margin:0 0 16px;font-size:14px;line-height:1.6;max-width:62ch}
.gcard{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:20px 22px;margin-bottom:14px;box-shadow:var(--shadow);scroll-margin-top:16px;transition:box-shadow .3s,border-color .3s,transform .3s}
.gcard.bear{border-left:3px solid color-mix(in srgb,var(--dn) 60%,var(--line))}
.gcard.flash{border-color:var(--accent);box-shadow:0 0 0 4px color-mix(in srgb,var(--accent) 22%,transparent)}
.ghead{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.ghead h3{margin:0;font-size:17px;letter-spacing:-.01em}
.gtag{font-size:11.5px;font-weight:650;border-radius:99px;padding:3px 10px;background:var(--soft);color:var(--muted);white-space:nowrap}
.gtag.r{background:var(--dn-bg);color:var(--dn)} .gtag.a{background:var(--accent-soft);color:var(--accent)} .gtag.e{background:var(--up-bg);color:var(--up)}
.gline{font-size:15.5px;line-height:1.55;margin:0 0 12px;font-weight:500}
.gcard p.gtext{margin:0 0 14px;font-size:14px;line-height:1.65;color:var(--muted);max-width:66ch}
.gex{background:var(--soft);border-radius:12px;padding:12px 15px;margin:0 0 14px;font-size:14px;line-height:1.6}
.gex .gk{display:block;margin-bottom:3px}
.guse{display:flex;gap:10px;align-items:flex-start;font-size:14px;line-height:1.6;margin:0 0 14px}
.guse .gk{flex:none;padding-top:3px}
.gk{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);font-weight:650}
.grule{margin:0 0 14px;font-size:13.5px}
.grule summary{cursor:pointer;color:var(--accent);font-weight:600;list-style:none;display:inline-flex;align-items:center;gap:6px;border-radius:6px}
.grule summary::-webkit-details-marker{display:none}
.grule summary::before{content:"";width:6px;height:6px;border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:rotate(-45deg);transition:transform .2s}
.grule[open] summary::before{transform:rotate(45deg)}
.grule p{margin:8px 0 0;padding:10px 14px;border-left:2px solid var(--line);color:var(--muted);line-height:1.6;font-size:13.5px}
.gbt{display:flex;flex-direction:column;gap:8px;padding-top:14px;border-top:1px solid var(--line)}
.gpills{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.gpill{font-size:12px;font-weight:650;border-radius:99px;padding:3px 10px;background:var(--soft);color:var(--muted)}
.gpill.good{background:var(--up-bg);color:var(--up)} .gpill.bad{background:var(--dn-bg);color:var(--dn)}
.gbt p{margin:0;font-size:13.5px;line-height:1.6;color:var(--muted)}
.gbt p b{color:var(--ink)}
.gfoot{display:flex;justify-content:flex-end;margin-top:14px}
.glist{border:1px solid var(--line);background:var(--bg);color:var(--accent);font:inherit;font-size:13px;font-weight:600;border-radius:99px;padding:7px 14px;cursor:pointer;transition:background .2s,border-color .2s}
.glist:hover{background:var(--accent-soft);border-color:var(--accent)}
.gdefs{background:var(--panel);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow);overflow:hidden}
.gdef{display:grid;grid-template-columns:190px minmax(0,1fr);gap:16px;padding:13px 18px;border-bottom:1px solid var(--line);font-size:14px;line-height:1.6}
.gdef:last-child{border-bottom:0}
.gdef span{color:var(--muted)}
.gempty{display:none;color:var(--muted);text-align:center;padding:30px 0;font-size:14px}
.glink{display:inline-block;margin-top:6px;font-size:13px;font-weight:600;color:var(--accent);text-decoration:none}
.glink:hover{text-decoration:underline}
@media (prefers-reduced-motion:reduce){.gcard,.gindex a,.glist,.grule summary::before{transition:none}}
@media (max-width:860px){.guide{grid-template-columns:minmax(0,1fr);gap:0}.gindex{display:none}.gjump{display:block}.gtiles{grid-template-columns:minmax(0,1fr)}.gcard,.gstart{padding:16px}.gdef{grid-template-columns:minmax(0,1fr);gap:2px}.gfoot{justify-content:stretch}.glist{width:100%}}
.sechead{display:flex;justify-content:space-between;align-items:flex-start;gap:20px;flex-wrap:wrap;margin-bottom:16px}
.sechead h2{font-size:18px;margin:0 0 4px;letter-spacing:-.01em}
.sechead p{margin:0;color:var(--muted);max-width:620px}
.sechead>div:first-child{flex:1 1 360px;min-width:0}
.bt{flex:0 1 440px;min-width:0;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px;font-size:13px;box-shadow:var(--shadow)}
.bt .h{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--faint);margin-bottom:6px;font-weight:600}
.bt .row{display:flex;gap:4px 16px;flex-wrap:wrap}
.bt .v{margin-top:6px;font-weight:600}
.good{color:var(--up)} .bad{color:var(--dn)} .meh{color:var(--muted)}
.tools{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
input,select{background:var(--panel);border:1px solid var(--line);color:var(--ink);border-radius:8px;padding:7px 10px;font:inherit;font-size:13px}
input{flex:1;min-width:180px}
/* candidate cards */
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px}
.cc{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 16px 12px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:8px;min-width:0}
.cc .top{display:flex;align-items:baseline;gap:8px}
.cc .rk{color:var(--faint);font-size:12px;font-weight:600}
.cc .tk{font-size:18px;font-weight:700;letter-spacing:-.01em;text-decoration:none;color:var(--ink)}
.cc .tk:hover{color:var(--accent)}
.cc .score{margin-left:auto;text-align:right}
.cc .score b{font-size:20px;font-weight:700}
.cc .score span{display:block;font-size:10px;color:var(--faint);text-transform:uppercase;letter-spacing:.06em;margin-top:-2px}
.cc .nm{color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:-6px}
.spark{width:100%;height:58px;display:block}
.bars{display:grid;grid-template-columns:auto 1fr auto;gap:4px 8px;align-items:center;font-size:12px;color:var(--muted)}
.bar{height:6px;background:var(--soft);border-radius:99px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--accent);border-radius:99px}
.facts{display:grid;grid-template-columns:repeat(3,1fr);border-top:1px solid var(--line);padding-top:8px;gap:8px}
.facts span{display:block;font-size:11px;color:var(--faint)}
.facts b{font-size:14px;font-weight:650;color:var(--ink)}
.facts b.good{color:var(--up)} .facts b.bad{color:var(--dn)}
.cc .chart{font-size:12px;font-weight:600;color:var(--accent);text-decoration:none}
.cc .chart:hover{text-decoration:underline}
.note{margin-top:16px;padding:12px 14px;border-radius:12px;background:var(--accent-soft);font-size:13px;color:var(--ink)}
.note b{font-weight:650}
/* screens */
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:16px}
.chip{border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:99px;padding:5px 11px;font:inherit;font-size:13px;cursor:pointer;display:inline-flex;gap:6px;align-items:center}
.chip b{font-weight:600;color:var(--faint)}
.chip.bear{border-color:color-mix(in srgb,var(--dn) 30%,var(--line))}
.chip.on{background:var(--ink);color:var(--panel);border-color:var(--ink)}
.chip.on b{color:inherit;opacity:.7}
.tbl{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel);box-shadow:var(--shadow)}
table{width:100%;border-collapse:collapse;font-size:13px}
th{position:sticky;top:0;background:var(--soft);text-align:right;font-weight:600;color:var(--muted);padding:9px 10px;white-space:nowrap;cursor:pointer;user-select:none;border-bottom:1px solid var(--line);font-size:12px}
th.l,td.l{text-align:left} th.sorted{color:var(--ink)}
td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
tr:last-child td{border-bottom:none}
tbody tr:hover{background:var(--soft)}
a.tkl{color:var(--accent);font-weight:650;text-decoration:none}
a.tkl:hover{text-decoration:underline}
.name{max-width:200px;overflow:hidden;text-overflow:ellipsis;color:var(--muted)}
.mini{width:84px;height:24px;display:block}
.pill{display:inline-block;border-radius:6px;padding:1px 7px;font-size:12px;font-weight:600}
.pill.u{background:var(--up-bg);color:var(--up)} .pill.d{background:var(--dn-bg);color:var(--dn)} .pill.n{background:var(--soft);color:var(--muted)}
.empty{padding:28px;text-align:center;color:var(--muted)}
.foot{color:var(--faint);font-size:12px;margin-top:12px}
/* market */
.kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-bottom:12px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow)}
.kpi .k{color:var(--muted);font-size:12px}
.kpi .v{font-size:26px;font-weight:700;margin-top:2px;letter-spacing:-.01em}
.kpi .d{color:var(--faint);font-size:12px}
.meter{height:6px;background:var(--soft);border-radius:99px;margin-top:10px;overflow:hidden;display:flex}
.meter i{display:block;height:100%}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;box-shadow:var(--shadow)}
.panel h3{font-size:13px;color:var(--muted);margin:0 0 12px;font-weight:600}
.secgrid{columns:2;column-gap:40px}
.sec{display:grid;grid-template-columns:170px 1fr 44px;align-items:center;gap:10px;padding:5px 0;font-size:13px;break-inside:avoid}
.sec .nm{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sec .track{height:8px;background:var(--soft);border-radius:99px;overflow:hidden}
.sec .track i{display:block;height:100%;background:var(--accent);border-radius:99px}
.sec .pv{text-align:right;font-weight:600}
@media (max-width:1000px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:760px){.secgrid{columns:1}}
@media (max-width:520px){.sec{grid-template-columns:120px 1fr 40px}.kpi .v{font-size:22px}h1{font-size:20px}}
/* etf */
.h3{font-size:14px;font-weight:650;margin:22px 0 10px;letter-spacing:-.005em}
.h3 span{font-weight:400;color:var(--muted);font-size:13px;margin-left:6px}
.picks{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.pk{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 16px;box-shadow:var(--shadow)}
.pk .t{font-size:18px;font-weight:700}
.pk .n{color:var(--muted);font-size:12px}
.pk .row{display:flex;justify-content:space-between;align-items:center;margin-top:10px;font-size:13px}
.seg{display:inline-flex;gap:4px;flex-wrap:wrap;margin-bottom:10px}
.seg button{border:1px solid var(--line);background:var(--panel);color:var(--muted);border-radius:99px;padding:4px 11px;font:inherit;font-size:12px;cursor:pointer}
.seg button.on{background:var(--ink);color:var(--panel);border-color:var(--ink)}
.chartbox{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow)}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin-top:6px}
.legend i{display:inline-block;width:14px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px;align-items:start}
.two td.l{white-space:normal;min-width:120px}
.hl td{font-weight:650}
@media (max-width:900px){.two{grid-template-columns:minmax(0,1fr)}}
@media (max-width:620px){.picks{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
  <nav class="switch"><a class="on" href="#">Technical</a><a href="fundamentals.html">Fundamental</a><a href="watchlist.html">Watchlist</a><a href="weekly.html">Weekly</a></nav>
  <header>
    <div><h1>S&amp;P 500 Technical Screen</h1><div class="sub" id="asof"></div></div>
    <button class="iconbtn" id="theme" title="Toggle light/dark">◐ Theme</button>
  </header>
  <div class="pulse num" id="pulse"></div>

  <nav class="tabs" role="tablist">
    <button class="tab on" data-v="cand">Buy Candidates</button>
    <button class="tab" data-v="screens">Screens</button>
    <button class="tab" data-v="etf">ETFs &amp; Sectors</button>
    <button class="tab" data-v="market">Market</button>
    <button class="tab" data-v="guide">Guide</button>
  </nav>

  <section class="view on" id="v-cand">
    <div class="sechead">
      <div>
        <h2>Buy Candidates</h2>
        <p>Stocks in an uptrend (above the 200-day, 50-day above 200-day), ranked half on 12-month momentum and half on how much they've pulled back (lower RSI). Strong stocks having a dip.</p>
        <a href="#" class="glink" onclick="event.preventDefault();openGuide(slug('Buy Candidates'))">How the Buy Score works →</a>
      </div>
      <div class="bt" id="cand-bt"></div>
    </div>
    <div class="tools"><select id="cand-sector"><option value="">All sectors</option></select></div>
    <div class="cards" id="cards"></div>
    <div class="note"><b>Before buying anything:</b> open the chart with RSI(14) and price relative to $SPX, check the next earnings date and recent news, and size the position for the risk. The score narrows the list; it doesn't make the decision. Not investment advice.</div>
  </section>

  <section class="view" id="v-screens">
    <div class="chips" id="chips"></div>
    <div class="sechead">
      <div><h2 id="sname"></h2><p id="sdesc"></p><a href="#" class="glink" id="sguide">What is this measuring? Open the guide →</a></div>
      <div class="bt" id="bt"></div>
    </div>
    <div class="tools">
      <input id="q" placeholder="Search ticker or name…" autocomplete="off">
      <select id="sector"><option value="">All sectors</option></select>
    </div>
    <div class="tbl"><table><thead><tr id="thead"></tr></thead><tbody id="tbody"></tbody></table></div>
    <div class="foot" id="count"></div>
  </section>

  <section class="view" id="v-etf">
    <div class="sechead">
      <div>
        <h2>ETFs &amp; Sectors</h2>
        <p>Trend status for sector and asset-class ETFs. This is where trend rules have the strongest research behind them: they're mostly about stepping aside before big drawdowns.</p>
      </div>
    </div>
    <div id="etf-body"></div>
  </section>

  <section class="view" id="v-guide">
    <div class="sechead"><div><h2>Guide</h2><p>What every screen looks for, in plain English, with an example and what history says about it.</p></div></div>
    <div class="guide">
      <nav class="gindex" id="gindex" aria-label="Guide contents"></nav>
      <div class="gmain">
        <select class="gjump" id="gjump" aria-label="Jump to a screen"></select>
        <div class="gsearch"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><input id="gq" type="search" placeholder="Search: RSI, golden cross, crash risk…" autocomplete="off" aria-label="Search the guide"></div>
        <div id="gbody"></div>
        <p class="gempty" id="gempty">Nothing matches that search.</p>
      </div>
    </div>
  </section>

  <section class="view" id="v-market">
    <div class="kpis" id="kpis"></div>
    <div class="panel"><h3>Sector breadth · % of stocks above their 200-day</h3><div id="sectors" class="secgrid"></div></div>
  </section>

  <div class="foot">Tickers open StockCharts. Data: Yahoo Finance daily closes, split/dividend-adjusted. Backtest results are historical and don't guarantee future returns.</div>
</div>

<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const fmt = (v, d=2) => v==null ? "—" : Number(v).toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
const sgn = (v, d=1) => v==null ? "—" : (v>0?"+":"") + fmt(v,d);
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const scLink = t => `https://stockcharts.com/sc3/ui/?s=${encodeURIComponent(t.replace("-", "."))}`;
const byT = Object.fromEntries(D.rows.map(r => [r.t, r]));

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

// ---------- tabs ----------
document.querySelectorAll(".tab").forEach(b => b.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("on", x===b));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("on", v.id === "v-"+b.dataset.v));
  try { localStorage.setItem("sp-tab", b.dataset.v); } catch(e){}
});
try { const t = localStorage.getItem("sp-tab"); if (t) document.querySelector(`.tab[data-v="${t}"]`)?.click(); } catch(e){}

// ---------- header ----------
const B = D.breadth;
$("asof").textContent = `Data as of ${D.asof} · ${B.n} stocks`;
const tone = B.a200 >= 60 && B.hi > B.lo ? ["Healthy", "good"] : B.a200 < 40 && B.lo > B.hi ? ["Weak", "bad"] : ["Mixed", "meh"];
$("pulse").innerHTML =
  `<span>Breadth: <span class="tone ${tone[1]}">${tone[0]}</span></span>` +
  `<span><b>${B.a200}%</b> above 200-day</span>` +
  `<span><b>${B.a50}%</b> above 50-day</span>` +
  `<span><b class="good">${B.hi}</b> new highs · <b class="bad">${B.lo}</b> new lows <span style="color:var(--faint)">(${D.hl}d)</span></span>` +
  `<span><b>${B.up}</b> stocks in an uptrend</span>`;

// ---------- sparkline ----------
function spark(px, ma, cls){
  const p = (px||[]).filter(v => v!=null);
  if (p.length < 3) return `<svg class="${cls}"></svg>`;
  const all = p.concat((ma||[]).filter(v => v!=null));
  const lo = Math.min(...all), hi = Math.max(...all), W = 100, H = 30, pad = 2;
  const x = i => (i/(px.length-1))*W, y = v => H - pad - ((v-lo)/((hi-lo)||1))*(H-2*pad);
  const path = arr => arr.map((v,i) => v==null ? null : `${x(i).toFixed(2)},${y(v).toFixed(2)}`).filter(Boolean).join(" L");
  const up = p[p.length-1] >= p[0];
  const col = up ? "var(--up)" : "var(--dn)";
  const line = "M" + path(px);
  const area = line + ` L${W},${H} L0,${H} Z`;
  const mal = (ma||[]).some(v => v!=null) ? `<path d="M${path(ma)}" fill="none" stroke="var(--faint)" stroke-width="1" stroke-dasharray="2 2" vector-effect="non-scaling-stroke"/>` : "";
  return `<svg class="${cls}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">
    <path d="${area}" fill="${col}" opacity=".08"/>${mal}
    <path d="${line}" fill="none" stroke="${col}" stroke-width="1.6" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`;
}

// ---------- backtest box ----------
function btBox(s){
  if (!s || !s.bt) return `<div class="h">Backtest</div><span class="meh">Run <code>sp500_backtest.py</code> in this folder to see how this has done historically.</span>`;
  const b = s.bt, e = b.edge, isState = b.type === "State" || b.type === "Score";
  const bk = s.btkey.replace("State: ","");
  const label = (bk !== s.name && !s.name.startsWith(bk) && !s.btkey.startsWith("Buy Score")) ? ` · tested as “${esc(s.btkey.replace("State: ",""))}”` : "";
  if (!b.verdict) return `<div class="h">3 months after</div><div class="row num"><span>Avg <b>${sgn(b.avg)}%</b></span><span>vs avg stock <b>${sgn(e)}%</b></span></div><div class="v meh">Rerun the latest sp500_backtest.py for verdicts.</div>`;
  const outp = b.verdict.startsWith("Consistently out"), under = b.verdict.startsWith("Consistently under");
  const retCls = outp ? (s.bear ? "bad" : "good") : under ? (s.bear ? "good" : "bad") : "meh";
  const retTxt = outp ? (s.bear ? "Contrarian: these stocks went on to beat the average stock." : "Consistently beat the average stock.")
               : under ? (s.bear ? "Warning worked: these stocks consistently lagged." : "Consistently lagged the average stock.")
               : "No reliable return edge.";
  const rc = b.risk.startsWith("Lower") ? "good" : b.risk.startsWith("Higher") ? "bad" : "meh";
  const rt = b.risk.startsWith("Lower") ? "Lower crash risk" : b.risk.startsWith("Higher") ? "Higher crash risk" : "Normal crash risk";
  const base = D.btbase ? D.btbase.big6 : null;
  return `<div class="h">Backtest · ${isState ? "while in this condition" : "after this signal"} · next 3 months${label}</div>
    <div class="row num"><span>vs avg stock <b class="${e>0?"good":e<0?"bad":""}">${sgn(e)}%</b></span><span>Edge positive <b>${esc(b.years_positive)}</b> yrs</span><span>Avg <b>${sgn(b.avg)}%</b></span></div>
    <div class="row num" style="margin-top:2px"><span class="meh">Robustness:</span><span>6 months <b class="${b.edge6>0?"good":b.edge6<0?"bad":""}">${sgn(b.edge6)}%</b></span>${b.ex2020!==undefined ? `<span>without 2020 <b class="${b.ex2020>0?"good":b.ex2020<0?"bad":""}">${sgn(b.ex2020)}%</b></span>` : `<span class="meh">without 2020: after next backtest run</span>`}</div>
    <div class="v ${retCls}">${retTxt}</div>
    <div class="row num" style="margin-top:2px"><span class="${rc}"><b>${rt}</b></span><span class="meh">fell 20%+ within 6 mo: ${fmt(b.big6,0)}% vs ${fmt(base,0)}% typical</span></div>
    <div class="meh" style="margin-top:4px;font-size:12px">${esc(D.btperiod||"")}</div>`;
}

// ---------- candidates ----------
const CAND = D.screens.find(s => s.name === "Buy Candidates");
$("cand-bt").innerHTML = btBox(CAND);
[...new Set(D.rows.map(r => r.s).filter(Boolean))].sort().forEach(s => {
  $("cand-sector").insertAdjacentHTML("beforeend", `<option>${esc(s)}</option>`);
  $("sector").insertAdjacentHTML("beforeend", `<option>${esc(s)}</option>`);
});
function renderCards(){
  const sec = $("cand-sector").value;
  const list = (CAND ? CAND.tickers : []).map((t,i) => [i+1, byT[t]]).filter(([,r]) => r && (!sec || r.s === sec));
  $("cards").innerHTML = list.length ? list.map(([rk, r]) => `
    <div class="cc">
      <div class="top"><span class="rk">#${rk}</span><a class="tk" href="${scLink(r.t)}" target="_blank" rel="noopener">${esc(r.t)}</a>
        <div class="score num"><b>${fmt(r.sc,0)}</b><span>Buy score</span></div></div>
      <div class="nm" title="${esc(r.n)}">${esc(r.n)}${r.s ? " · " + esc(r.s) : ""}</div>
      ${spark(r.px, r.ma, "spark")}
      <div class="bars num">
        <span>Momentum</span><div class="bar"><i style="width:${r.mp||0}%"></i></div><span>top ${Math.max(1, Math.round(100-(r.mp||0)))}%</span>
        <span>Pullback</span><div class="bar"><i style="width:${r.pp||0}%"></i></div><span>RSI ${fmt(r.rsi,0)}</span>
      </div>
      <div class="facts num"><div><span>12-month</span><b class="${r.mom>0?"good":"bad"}">${sgn(r.mom,0)}%</b></div><div><span>Off high</span><b>${fmt(r.off,1)}%</b></div><div><span>Today</span><b class="${r.chg>0?"good":r.chg<0?"bad":""}">${sgn(r.chg,1)}%</b></div></div>
      <a class="chart" href="${scLink(r.t)}" target="_blank" rel="noopener">Open chart on StockCharts ↗</a>
    </div>`).join("") : `<div class="empty">No candidates${sec ? " in this sector" : ""} today. If the market is broadly in a downtrend, few stocks pass the uptrend filter.</div>`;
}
$("cand-sector").onchange = renderCards;
renderCards();

// ---------- screens ----------
const SCREENS = [{name:"All Stocks", desc:"Every stock in the universe.", bear:false, tickers:D.rows.map(r=>r.t), bt:null, btkey:null},
                 ...D.screens.filter(s => s.name !== "Buy Candidates")];
let cur = 1, sortKey = "off", sortDir = -1;
const COLS = [
  {k:"t", h:"Ticker", l:1}, {k:"px", h:"6 months", l:1}, {k:"n", h:"Name", l:1}, {k:"s", h:"Sector", l:1},
  {k:"c", h:"Close"}, {k:"chg", h:"Day %"}, {k:"off", h:"Off 52W High"}, {k:"rsi", h:"RSI"}, {k:"sc", h:"Buy Score"}, {k:"mps", h:"Mom. Pullback"}, {k:"mom", h:"12–1 Mom."}, {k:"rm", h:"Resid. Mom."},
  {k:"ed", h:"8 / 21"}, {k:"md", h:"50 / 200"}, {k:"stg", h:"30-week"}, {k:"a200", h:"vs 200-day"},
];
const crossPill = (st, d) => st==null ? `<span class="pill n">n/a</span>` : `<span class="pill ${st?"u":"d"}">${st?"Bull":"Bear"}${d!=null?` ${fmt(d,0)}d`:""}</span>`;
function cell(r, k){
  switch(k){
    case "t": return `<td class="l"><a class="tkl" href="${scLink(r.t)}" target="_blank" rel="noopener">${esc(r.t)}</a></td>`;
    case "px": return `<td class="l">${spark(r.px, r.ma, "mini")}</td>`;
    case "n": return `<td class="l name" title="${esc(r.n)}">${esc(r.n)}</td>`;
    case "s": return `<td class="l name">${esc(r.s)}</td>`;
    case "c": return `<td class="num">${fmt(r.c)}</td>`;
    case "chg": return `<td class="num ${r.chg>0?"good":r.chg<0?"bad":""}">${sgn(r.chg,2)}</td>`;
    case "off": return `<td class="num">${r.off==null?"—":fmt(r.off,1)+"%"}</td>`;
    case "rsi": return `<td class="num">${fmt(r.rsi,0)}</td>`;
    case "rm": return `<td class="num ${r.rm>0?"good":r.rm<0?"bad":""}">${r.rm==null?`<span class="meh">—</span>`:(r.rm>0?"+":"")+fmt(r.rm,2)}</td>`;
    case "mom": return `<td class="num ${r.mom>0?"good":r.mom<0?"bad":""}">${r.mom==null?`<span class="meh">—</span>`:(r.mom>0?"+":"")+fmt(r.mom,0)+"%"}</td>`;
    case "mps": return `<td class="num">${r.mps==null?`<span class="meh">—</span>`:(r.mps>0?"+":"")+fmt(r.mps,1)}</td>`;
    case "sc": return `<td class="num">${r.sc==null?`<span class="meh">—</span>`:fmt(r.sc,0)}</td>`;
    case "ed": return `<td>${crossPill(r.e, r.ed)}</td>`;
    case "md": return `<td>${crossPill(r.m, r.md)}</td>`;
    case "stg": return `<td>${r.stg==null?`<span class="pill n">n/a</span>`:`<span class="pill ${r.stg==="Stage 2"?"u":r.stg==="Stage 4"?"d":"n"}">${r.stg==="Transition"?"Flat":r.stg}</span>`}</td>`;
    case "a200": return `<td>${r.a200==null?`<span class="pill n">n/a</span>`:`<span class="pill ${r.a200?"u":"d"}">${r.a200?"Above":"Below"}</span>`}</td>`;
  }
}
function sortVal(r, k){
  if (k==="ed") return r.e==null ? null : (r.e?1:-1) * (1000 - (r.ed??999));
  if (k==="md") return r.m==null ? null : (r.m?1:-1) * (1000 - (r.md??999));
  if (k==="a200") return r.a200==null ? null : +r.a200;
  if (k==="stg") return r.stg==null ? null : ({"Stage 2":2,"Transition":1,"Stage 4":0})[r.stg];
  if (k==="px") { const p = (r.px||[]).filter(v=>v!=null); return p.length ? p[p.length-1]/p[0] : null; }
  return r[k];
}
function chips(){
  $("chips").innerHTML = SCREENS.map((s,i) =>
    `<button class="chip ${s.bear?"bear":""} ${i===cur?"on":""}" data-i="${i}">${esc(s.name)} <b class="num">${s.tickers.length}</b></button>`).join("");
  $("chips").querySelectorAll(".chip").forEach(b => b.onclick = () => { cur = +b.dataset.i; renderTable(); });
}
function renderTable(){
  chips();
  const s = SCREENS[cur];
  $("sname").textContent = s.name; $("sdesc").textContent = s.desc;
  $("sguide").hidden = s.name === "All Stocks";
  $("sguide").onclick = ev => { ev.preventDefault(); openGuide(slug(s.name)); };
  $("bt").innerHTML = s.btkey ? btBox(s) : `<div class="h">Backtest</div><span class="meh">Pick a screen to see its backtest.</span>`;
  $("thead").innerHTML = COLS.map(c => `<th class="${c.l?"l":""} ${c.k===sortKey?"sorted":""}" data-k="${c.k}">${c.h}${c.k===sortKey?(sortDir>0?" ▲":" ▼"):""}</th>`).join("");
  $("thead").querySelectorAll("th").forEach(th => th.onclick = () => {
    const k = th.dataset.k; if (k===sortKey) sortDir = -sortDir; else { sortKey = k; sortDir = ["t","n","s"].includes(k) ? 1 : -1; }
    renderTable();
  });
  const q = $("q").value.trim().toLowerCase(), sec = $("sector").value;
  let rows = s.tickers.map(t => byT[t]).filter(Boolean)
    .filter(r => !q || r.t.toLowerCase().includes(q) || (r.n||"").toLowerCase().includes(q))
    .filter(r => !sec || r.s === sec);
  rows.sort((a,b) => {
    const x = sortVal(a, sortKey), y = sortVal(b, sortKey);
    if (x==null && y==null) return 0; if (x==null) return 1; if (y==null) return -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * sortDir;
  });
  $("tbody").innerHTML = rows.length ? rows.map(r => `<tr>${COLS.map(c => cell(r, c.k)).join("")}</tr>`).join("")
    : `<tr><td class="empty" colspan="${COLS.length}">No stocks match this screen today.</td></tr>`;
  $("count").textContent = `${rows.length} of ${s.tickers.length} shown · click a column to sort · 8/21 and 50/200 show the current trend and days since the last cross · 30-week: Stage 2 = above a rising 30-week average, Stage 4 = below a falling one · dashed line on charts = 50-day`;
}
$("q").oninput = renderTable; $("sector").onchange = renderTable;
renderTable();

// ---------- ETFs & sectors ----------
function lineChart(dates, series, cols){
  const keys = Object.keys(series); if (!keys.length) return "";
  const W = 640, H = 240, L = 44, R = 10, T = 10, Bm = 24;
  const all = keys.flatMap(k => series[k]).filter(v => v > 0);
  const lo = Math.log(Math.min(...all)), hi = Math.log(Math.max(...all));
  const n = dates.length;
  const x = i => L + (i/(n-1))*(W-L-R), y = v => T + (1 - (Math.log(v)-lo)/((hi-lo)||1))*(H-T-Bm);
  let g = "";
  // y gridlines at "nice" multiples
  const ticks = [0.5,1,1.5,2,3,4,5,6,8,10,15,20].filter(v => Math.log(v) >= lo-0.01 && Math.log(v) <= hi+0.01);
  ticks.forEach(v => { g += `<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L-6}" y="${y(v)+4}" text-anchor="end" font-size="10" fill="var(--faint)">$${v}</text>`; });
  // x labels every ~4 years
  let last = -99; dates.forEach((d,i) => { const yr = +d.slice(0,4); if (d.slice(5,7)==="01" && yr - last >= 4) { last = yr; g += `<text x="${x(i)}" y="${H-6}" text-anchor="middle" font-size="10" fill="var(--faint)">${yr}</text>`; } });
  keys.forEach((k,j) => { g += `<path d="M${series[k].map((v,i)=>`${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" L")}" fill="none" stroke="${cols[j]}" stroke-width="${j===0?1.6:2}" ${j===0?'stroke-dasharray="4 3"':''}/>`; });
  return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="Growth of $1">${g}</svg>
    <div class="legend">${keys.map((k,j)=>`<span><i style="background:${cols[j]}"></i>${esc(k)} · ${fmt(series[k][series[k].length-1],2)}x</span>`).join("")}</div>`;
}
function renderETF(){
  const E = D.etf, EB = D.etfbt, el = $("etf-body");
  if (!E) { el.innerHTML = `<div class="empty">ETF data couldn't be downloaded on this run.</div>`; return; }
  const pill = (b, y, n) => `<span class="pill ${b?"u":"d"}">${b?y:n}</span>`;
  const pct = v => v==null ? `<span class="meh">—</span>` : `<span class="${v>0?"good":v<0?"bad":""}">${sgn(v,1)}%</span>`;
  const table = (rows, sector) => `<div class="tbl"><table><thead><tr>
      <th class="l">ETF</th><th class="l">6 months</th><th class="l">Name</th>${sector?"<th>Rank</th>":""}<th>1M</th><th>3M</th><th>12M</th>
      <th>vs 200-day</th><th>50 / 200</th><th>10-month</th></tr></thead><tbody>
      ${rows.map(r => `<tr><td class="l"><a class="tkl" href="${scLink(r.t)}" target="_blank" rel="noopener">${esc(r.t)}</a></td>
        <td class="l">${spark(r.px, null, "mini")}</td><td class="l name">${esc(r.n)}</td>${sector?`<td class="num">${r.rk??"—"}</td>`:""}
        <td class="num">${pct(r.r1)}</td><td class="num">${pct(r.r3)}</td><td class="num">${pct(r.r12)}</td>
        <td>${pill(r.a200,"Above","Below")}</td><td>${pill(r.m,"Bull","Bear")}</td><td>${pill(r.ten,"In","Out")}</td></tr>`).join("")}
      </tbody></table></div>`;
  const assets = E.rows.filter(r => r.g === "Asset class");
  const sectors = E.rows.filter(r => r.g === "Sector").sort((a,b) => (a.rk??99) - (b.rk??99));
  const inCount = E.rows.filter(r => r.ten).length;
  let h = `<div class="pulse num" style="margin-top:0"><span><b>${inCount}</b> of ${E.rows.length} ETFs above their 10-month average</span>
     <span><b>${sectors.filter(r=>r.a200).length}</b> of ${sectors.length} sectors above their 200-day</span><span style="color:var(--faint)">Prices as of ${esc(E.asof)}</span></div>`;
  h += `<div class="h3">Sector rotation picks <span>top 3 by average 3/6/12-month return at the ${esc(E.month)} month-end · rebalances monthly</span></div>
    <div class="picks">${E.picks.map((p,i) => `<div class="pk"><div class="n">#${i+1} · ${esc(p.n)}</div>
      <div class="t"><a class="tkl" style="color:var(--ink)" href="${scLink(p.t)}" target="_blank" rel="noopener">${esc(p.t)}</a></div>
      <div class="row"><span class="meh">Momentum score <b style="color:var(--ink)">${sgn(p.sc,1)}%</b></span>${pill(p.ten,"In uptrend","Below 10-mo → cash")}</div></div>`).join("")}</div>`;
  h += `<div class="h3">Asset classes</div>${table(assets,false)}`;
  h += `<div class="h3">Sectors <span>ranked by average 3/6/12-month return</span></div>${table(sectors,true)}`;
  h += `<div class="foot">10-month = month-end close above its 10-month average (Faber rule). "In" means the trend rule would hold it; "Out" means cash.</div>`;

  if (!EB) {
    h += `<div class="h3">Backtest</div><div class="note">Run <code>etf_backtest.py</code> once in this folder to see how these trend rules did since 2003.</div>`;
    el.innerHTML = h; return;
  }
  const G = {"S&P 500":["SPY buy & hold","SPY + 10-month filter","SPY + 200-day filter"],
             "60/40":["60/40 buy & hold","60/40 + 10-month filter"],
             "5-asset":["5-asset buy & hold","5-asset + 10-month filter"],
             "Sectors":["Sectors equal-weight","Sector rotation (top 3)","Sector rotation (top 3) + trend"]};
  const S = EB.strategies;
  h += `<div class="h3">Backtest: do trend rules help? <span>${esc(EB.period)} · growth of $1, log scale</span></div>
    <div class="seg" id="etf-seg">${Object.keys(G).map((g,i)=>`<button data-g="${esc(g)}" class="${i===0?"on":""}">${esc(g)}</button>`).join("")}</div>
    <div class="two"><div class="chartbox" id="etf-chart"></div><div id="etf-stats"></div></div>
    <div class="note" style="margin-top:12px"><b>How to read it:</b> trend rules usually give up a little in strong bull markets (and in fast V-shaped rebounds like 2020) in exchange for much smaller drawdowns in long bear markets like 2008. Compare <b>Max drawdown</b> and <b>Sharpe</b>, not just the ending value. Ignores taxes on switching.</div>`;
  el.innerHTML = h;
  const cols = ["var(--faint)", "var(--accent)", "var(--up)"];
  const show = g => {
    const keys = G[g].filter(k => EB.curves.series[k]);
    $("etf-chart").innerHTML = lineChart(EB.curves.dates, Object.fromEntries(keys.map(k => [k, EB.curves.series[k]])), cols);
    $("etf-stats").innerHTML = `<div class="tbl"><table><thead><tr><th class="l">Strategy</th><th>CAGR</th><th>Max DD</th><th>Sharpe</th><th>2008</th><th>2022</th><th>Invested</th></tr></thead><tbody>
      ${keys.map(k => { const m = S[k]; return `<tr><td class="l">${esc(k)}</td><td class="num">${fmt(m["CAGR %"],1)}%</td>
        <td class="num bad">${fmt(m["Max Drawdown %"],0)}%</td><td class="num">${fmt(m["Sharpe"],2)}</td>
        <td class="num">${pct(m["2008 %"])}</td><td class="num">${pct(m["2022 %"])}</td><td class="num">${fmt(m["% Time Invested"],0)}%</td></tr>`; }).join("")}
      </tbody></table></div>`;
    document.querySelectorAll("#etf-seg button").forEach(b => b.classList.toggle("on", b.dataset.g === g));
  };
  document.querySelectorAll("#etf-seg button").forEach(b => b.onclick = () => show(b.dataset.g));
  show("S&P 500");
}
renderETF();

// ---------- market ----------
const kpi = (k, v, d, m) => `<div class="kpi"><div class="k">${k}</div><div class="v num">${v}</div><div class="d">${d}</div>${m||""}</div>`;
const pm = p => `<div class="meter"><i style="width:${p}%;background:var(--accent)"></i></div>`;
const split = (a, b) => { const t = Math.max(a+b,1); return `<div class="meter"><i style="width:${100*a/t}%;background:var(--up)"></i><i style="width:${100*b/t}%;background:var(--dn)"></i></div>`; };
$("kpis").innerHTML =
  kpi("Above 200-day", B.a200+"%", "Long-term trend", pm(B.a200)) +
  kpi("Above 50-day", B.a50+"%", "Intermediate trend", pm(B.a50)) +
  kpi("8 EMA > 21 EMA", B.e821+"%", "Short-term trend", pm(B.e821)) +
  kpi("New highs / lows", `<span class="good">${B.hi}</span> <span class="meh">/</span> <span class="bad">${B.lo}</span>`, `Last ${D.hl} trading days`, split(B.hi, B.lo)) +
  kpi("Bull / bear stacks", `<span class="good">${B.bull}</span> <span class="meh">/</span> <span class="bad">${B.bear}</span>`, "Fully aligned MAs", split(B.bull, B.bear));
$("sectors").innerHTML = D.sectors.length ? D.sectors.map(s =>
  `<div class="sec"><div class="nm" title="${esc(s.s)} · ${s.n} stocks · ${s.a50}% above 50-day">${esc(s.s)}</div>
   <div class="track"><i style="width:${s.a200}%"></i></div><div class="pv num">${s.a200}%</div></div>`).join("")
  : `<div class="empty">Sector data isn't available for a custom ticker list.</div>`;

// ---------- guide ----------
const P = D.params || {cd:5, mcd:10, hl:5, top:25};
const slug = s => "g-" + String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
const KIND = {"Score":["Ranking","a"], "Trend state":["Ongoing",""], "Event":["Just happened","e"], "Risk":["Warning","r"]};
const START = [
  ["Moving average", "The average price over the last so many days. It smooths out the daily noise so you can see which way a stock is really heading. Price above a rising average usually means an uptrend."],
  ["Fast vs. slow averages", "A short average (8 days) reacts quickly to new prices; a long one (200 days) moves slowly. When the fast one crosses the slow one, the trend may be changing."],
  ["Momentum", "Stocks that have gone up the most over the past year have tended to keep going up for a while. Several screens here are built on that idea."],
  ["The backtest", "Every card ends with how stocks on that screen did over the next 3 months, going back to 2009, compared with the average S&P 500 stock. It's history, not a promise."],
];
const GUIDE = [
 {group:"Strong stocks on a dip", note:"These look for stocks that did well over the past year but have slipped lately, the idea being to buy strength while it's on sale.", items:[
  {name:"Buy Candidates", tab:"cand", kind:"Score",
   line:"Strong stocks that are taking a breather.",
   plain:"It only looks at stocks that are already in a healthy uptrend. Among those, it favors the ones that rose the most over the past year and have cooled off the most recently.",
   example:"A stock is up 60% over the past year, better than almost every other stock, but it's dipped over the last two weeks. It scores near the top.",
   rule:`Must be above its 200-day average, with the 50-day above the 200-day. Buy Score = half momentum rank (12-month return, skipping the last month) + half pullback rank (lower 14-day RSI = bigger dip). Top ${P.top} shown.`,
   use:"A shortlist to research. Look at the chart and the news to see why it dipped before doing anything."},
  {name:"Momentum Pullback", kind:"Score",
   line:"A great year, a quiet few months, and a dip last month, but the bigger trend still intact.",
   plain:"Gives points for a strong 12-month return, takes points away for a hot last 3 months, and gives extra points for a drop in the last month. Only stocks still in a long-term uptrend can qualify.",
   example:"Up 52% this year, up 1% over 3 months, down 5% last month: 52 − 1 + (3 × 5) = a score of 66. Strong year, quiet quarter, recent dip.",
   rule:`Score = 12-month return − 3-month return − 3 × 1-month return. Only stocks in Stage 2, or above the 200-day with the 50-day above it. Top ${P.top} shown.`,
   use:"The safer version of the pullback idea, since the trend filter keeps out stocks that are breaking down."},
  {name:"Momentum Pullback (raw)", kind:"Score",
   line:"The same score with no safety filter.",
   plain:"Uses the same math, but any stock can qualify, including ones that fell hard last month for a bad reason.",
   example:"Up 30% this year but down 15% last month. The big drop pushes its score near the top, even if the drop was bad news.",
   rule:`Score = 12-month return − 3-month return − 3 × 1-month return, across the whole S&P 500. Top ${P.top} shown.`,
   use:"It can pick stocks that are breaking down, so look at the crash risk below. If you use it, spread out across many names and keep positions small."},
  {name:"12-1 Momentum (top 20%)", kind:"Trend state",
   line:"Last year's biggest winners.",
   plain:"Ranks every stock by how much it rose over the past year, ignoring the most recent month, and keeps the top fifth. This is the classic momentum measure from academic research.",
   example:"A stock was $80 a year ago and $120 a month ago. That's +50%. If that beats 80% of the index, it's on the list.",
   rule:"Momentum = price 1 month ago ÷ price 12 months ago − 1. Top 20% of the S&P 500. The last month is skipped because very short-term moves tend to snap back.",
   use:"Shows which stocks the market has rewarded most. Compare its history with Momentum Pullback below."},
  {name:"12-1 Momentum (bottom 20%)", kind:"Risk", bear:true,
   line:"Last year's biggest losers.",
   plain:"The bottom fifth of the index by the same measure.",
   example:"A stock that went from $100 to $70 over the year (not counting last month) is down 30% and likely lands here.",
   rule:"Bottom 20% of the S&P 500 by (price 1 month ago ÷ price 12 months ago − 1).",
   use:"A warning list. Check the crash risk below before owning anything here."},
 ]},
 {group:"Momentum that isn't just the market", note:"When the whole market rises, risky stocks rise even more, just because they're risky. These screens strip that out to find stocks that did well on their own.", items:[
  {name:"Residual Momentum (top 20%)", kind:"Trend state",
   line:"Stocks that beat what the market alone would have given them.",
   plain:"For each stock, it estimates how much it 'should' have moved given what the market (and small vs. large, cheap vs. expensive stocks) did. Whatever is left over is the company's own performance. Steady leftover gains rank highest.",
   example:"The market is up 20%. Stock A is up 40%, but it always moves about twice as much as the market, so 40% is just what you'd expect: nothing extra. Stock B is up 25% but usually moves less than the market, so you'd only expect about 14%: it earned 11% on its own. B ranks higher here, even though A went up more.",
   rule:"Each month, compare the stock's last 36 monthly returns with the market, size (IWM − SPY) and value (IWD − IWF). Add up the unexplained part over months 12 to 2 ago and divide by how bumpy it was. Top 20% of the S&P 500.",
   use:"A steadier kind of momentum. In the original research it had fewer big crashes than plain momentum; check the history below for how it did here."},
  {name:"Residual Momentum, market-only (top 20%)", kind:"Trend state",
   line:"The same idea, only removing the market's effect.",
   plain:"Skips the small-vs-large and cheap-vs-expensive adjustments and only removes how much the stock normally follows the market.",
   example:"It's exactly the Stock A and Stock B math above.",
   rule:"Same as above, but compared with the market alone. Top 20% of the S&P 500.",
   use:"Compare it with the full version. If the two look alike, removing the market is doing most of the work."},
  {name:"Residual Momentum (bottom 20%)", kind:"Risk", bear:true,
   line:"Stocks that did worse than the market says they should have.",
   plain:"Underperformance that can't be blamed on the market. Something specific to the company has been going wrong.",
   example:"Based on how the market did, a stock should have gained 15%. It fell 5% instead. That's a big shortfall of its own.",
   rule:"Bottom 20% of the S&P 500 by the full residual momentum score.",
   use:"A warning list. Check the crash risk below."},
 ]},
 {group:"Short-term trend (weeks)", note:"Uses the 8-day and 21-day averages, which react quickly to new prices.", items:[
  {name:"8-21 Bull Cross", kind:"Event",
   line:"The short-term trend just turned up.",
   plain:"The last couple of weeks' prices have moved above the past month's average.",
   example:"A stock drifts down for three weeks, then rallies for four days. The day the fast average passes the slow one is the cross.",
   rule:`The 8-day EMA crossed above the 21-day EMA in the last ${P.cd} trading days.`,
   use:"An early sign that selling has paused. It works best alongside the longer trend."},
  {name:"8-21 Bull Cross + Above 200", kind:"Event",
   line:"A dip that may be ending, in a stock that's already in a long uptrend.",
   plain:"The same short-term turn up, but only for stocks still above their long-term average.",
   example:"A stock that's been climbing all year pulls back for two weeks, then turns back up while staying above its 200-day average.",
   rule:`8-day EMA crossed above the 21-day in the last ${P.cd} trading days, and price is above the 200-day average.`,
   use:"The classic 'buy the dip in an uptrend' setup."},
  {name:"8-21 Bear Cross", kind:"Event", bear:true,
   line:"The short-term trend just turned down.",
   plain:"Recent prices have dropped below the past month's average.",
   example:"After a strong run, a stock falls on five of seven days. The fast average dips under the slow one.",
   rule:`The 8-day EMA crossed below the 21-day EMA in the last ${P.cd} trading days.`,
   use:"A heads-up that a run is cooling off."},
  {name:"8 above 21 EMA", kind:"Trend state",
   line:"The short-term trend is up right now.",
   plain:"No cross needed. The fast average is simply above the slow one today.",
   example:"Usually about half the S&P 500. Any stock that's risen steadily over the past month will be here.",
   rule:"The 8-day EMA is above the 21-day EMA today.",
   use:"A quick health check. The count also tells you how the whole market feels."},
 ]},
 {group:"Long-term trend (months)", note:"Uses the 50-day and 200-day averages, the trend lines Wall Street watches most.", items:[
  {name:"Golden Cross", kind:"Event",
   line:"The medium-term trend just moved above the long-term trend.",
   plain:"Often seen as the start of a lasting uptrend. Because these averages are slow, it shows up late.",
   example:"A stock bottoms in March and climbs all summer. By August its 50-day average rises past its 200-day.",
   rule:`The 50-day average crossed above the 200-day average in the last ${P.mcd} trading days.`,
   use:"Confirms a recovery. By the time it happens, much of the move is often already done."},
  {name:"Death Cross", kind:"Event", bear:true,
   line:"The medium-term trend just fell below the long-term trend.",
   plain:"The mirror image of the golden cross. It sounds scary, but check what actually happened next below.",
   example:"A stock slides for three months. Its 50-day average sinks below its 200-day.",
   rule:`The 50-day average crossed below the 200-day average in the last ${P.mcd} trading days.`,
   use:"Marks a damaged trend. The history may surprise you."},
  {name:"50 above 200 SMA", kind:"Trend state",
   line:"A long-term uptrend is in place.",
   plain:"The 50-day average is above the 200-day average today.",
   example:"Any stock that has mostly risen over the past 6 to 12 months.",
   rule:"50-day simple moving average > 200-day simple moving average.",
   use:"A basic answer to the question 'is this stock in an uptrend?'"},
  {name:"Above 200 SMA", kind:"Trend state",
   line:"The price is above its long-term average.",
   plain:"The simplest and most common trend test there is.",
   example:"The 200-day average is $95 and the stock closes at $102. It's above.",
   rule:"Today's close > 200-day simple moving average.",
   use:"A quick first filter."},
 ]},
 {group:"Weekly trend (Weinstein's stages)", note:"Based on weekly charts, from Stan Weinstein's classic trading book. 'Rising' means the average is higher than it was about a month ago.", items:[
  {name:"Stage 2 (above rising 30W)", kind:"Trend state",
   line:"Above a long-term average that's also going up.",
   plain:"Weinstein called this the 'advancing' stage, the one he liked to own.",
   example:"The 30-week average is $88, up from $85 a month ago, and the stock is at $96.",
   rule:"Price above the 30-week moving average, and the 30-week is higher than 4 weeks ago.",
   use:"A trend-health filter."},
  {name:"10W & 30W Rising", kind:"Trend state",
   line:"A healthy uptrend on two timeframes at once.",
   plain:"Both the 10-week (about 2½ months) and the 30-week (about 7 months) averages are rising, and the faster one is on top.",
   example:"10-week at $104 (up from $99), 30-week at $96 (up from $93).",
   rule:"10-week average above the 30-week, and both higher than 4 weeks ago.",
   use:"A stricter version of Stage 2 for smooth, orderly uptrends."},
  {name:"30W Just Turned Up", kind:"Event",
   line:"A long-term average that just started rising again.",
   plain:"After moving sideways or down, the 30-week average has just turned up for the first time. That can mean a new uptrend is starting.",
   example:"A stock goes sideways for six months, its 30-week average flattens out, then ticks up.",
   rule:`The 30-week average turned higher than its level 4 weeks earlier, in the last ${P.mcd} trading days.`,
   use:"Early notice. Wait for the price to break above its sideways range."},
  {name:"Stage 4 (below falling 30W)", kind:"Risk", bear:true,
   line:"Below a long-term average that's going down.",
   plain:"Weinstein's 'declining' stage, the one he said to avoid.",
   example:"The 30-week average is $70, down from $74, and the stock is at $62.",
   rule:"Price below the 30-week average, and the 30-week is lower than 4 weeks ago.",
   use:"A warning list."},
 ]},
 {group:"Highs and lows", note:"Compares today's price with the highest and lowest prices of the past year.", items:[
  {name:"New 52W Highs", kind:"Event",
   line:"Trading higher than at any point in the past year.",
   plain:"A sign of leadership. Buyers are willing to pay more than ever before.",
   example:"The highest price all year was $150. Today it hit $152.",
   rule:`Made a new 52-week high in the last ${P.hl} trading days.`,
   use:"Shows which stocks are leading."},
  {name:"New 52W Highs on Volume", kind:"Event",
   line:"A new high, with far more shares trading hands than usual.",
   plain:"Heavy trading on a breakout is read as stronger conviction behind the move.",
   example:"It normally trades 2 million shares a day and hit a new high on 3.5 million.",
   rule:`New 52-week high in the last ${P.hl} days, on a day with at least 1.5× the 50-day average volume.`,
   use:"Check its history to see if the volume really mattered."},
  {name:"New 52W Lows", kind:"Event", bear:true,
   line:"Trading lower than at any point in the past year.",
   plain:"A sign of weakness. No buyer has been willing to step in at higher prices.",
   example:"The lowest price all year was $40. Today it hit $38.",
   rule:`Made a new 52-week low in the last ${P.hl} trading days.`,
   use:"Signals weakness."},
 ]},
 {group:"Everything lined up", note:"Every average, from fastest to slowest, stacked in order.", items:[
  {name:"Bull MA Stack", kind:"Trend state",
   line:"Every timeframe agrees the stock is going up.",
   plain:"Price is above the short averages, which are above the medium ones, which are above the long one.",
   example:"Price $120 > 8-day $118 > 21-day $114 > 50-day $108 > 200-day $95.",
   rule:"Price > 8-day EMA > 21-day EMA > 50-day SMA > 200-day SMA.",
   use:"The cleanest-looking uptrends."},
  {name:"Bear MA Stack", kind:"Risk", bear:true,
   line:"Every timeframe agrees the stock is going down.",
   plain:"The perfect upside-down version of the bull stack.",
   example:"Price $60 < 8-day $62 < 21-day $65 < 50-day $70 < 200-day $82.",
   rule:"Price < 8-day EMA < 21-day EMA < 50-day SMA < 200-day SMA.",
   use:"A warning list: the most consistent downtrends."},
 ]},
];
const COLUMNS = [
  ["6 months", "A tiny price chart of the last 6 months. Green means up over that time, red means down. The dashed line is the 50-day average."],
  ["Off 52W High", "How far the price is below its highest point of the past year. −10% means 10% below the peak."],
  ["RSI", "A 0–100 gauge of recent buying vs. selling. Above 70 means it ran up fast. Below 30–40 means it's been sold off."],
  ["Buy Score", "0–100 rank for Buy Candidates. A dash means the stock isn't in an uptrend, so it doesn't qualify."],
  ["Mom. Pullback", "The pullback score: 12-month return − 3-month return − 3 × 1-month return. Higher means a strong year with a recent dip."],
  ["12–1 Mom.", "The return from a year ago to a month ago."],
  ["Resid. Mom.", "How much the stock beat what the market alone would explain, adjusted for how bumpy it was. +2 or higher is strong and steady; −2 or lower is consistently weak."],
  ["8 / 21", "Short-term trend: Bull if the 8-day is above the 21-day, Bear if below, plus how many days since it flipped."],
  ["50 / 200", "Long-term trend: Bull if the 50-day is above the 200-day, Bear if below, plus days since the last cross."],
  ["30-week", "Weinstein stage: Stage 2 (above a rising 30-week), Stage 4 (below a falling one), or Flat."],
  ["vs 200-day", "Whether today's price is above or below its 200-day average."],
];
const TERMS = [
  ["vs avg stock", "How much better or worse these stocks did over the next 3 months than the average S&P 500 stock. +1.0% means one percentage point better. Close to 0 means no better than picking at random."],
  ["Edge positive X / Y yrs", "The luck test: how many years it came out ahead. Something real should work most years, not just one or two lucky ones."],
  ["Avg", "The plain average 3-month return, before comparing it with anything."],
  ["Verdict", "'Consistently beat' needs all three: at least +0.5%, ahead in at least 70% of years, and still ahead without 2020. Anything less is 'No reliable edge'."],
  ["Crash risk", "How often a stock fell 20% or more at some point in the next 6 months. A typical stock does this about 19% of the time. Lower is safer."],
  ["6 months / without 2020", "The same test over a longer stretch, and with the 2020 COVID crash and rebound removed. A real pattern should hold up in both."],
  ["Just happened vs. ongoing", "'Just happened' screens (a cross, a new high) are tested from the day they happen. 'Ongoing' screens (above the 200-day) are tested on every day they're true."],
  ["Fair history", "Each stock only counts while it was actually in the S&P 500, including companies that were later dropped. That way the past isn't made to look better by only using today's survivors."],
];
function btSummary(b, bear){
  if (!b) return `<p>No history yet. It fills in after the next backtest run.</p>`;
  const e = b.edge, outp = (b.verdict||"").startsWith("Consistently out"), under = (b.verdict||"").startsWith("Consistently under");
  const cls = outp ? (bear ? "bad" : "good") : under ? (bear ? "good" : "bad") : "";
  const verdict = outp ? (bear ? "Bounced back: beat the average" : "Consistently beat the average")
                : under ? (bear ? "Warning held up: lagged" : "Consistently lagged the average") : "No reliable edge";
  const rk = (b.risk||"").startsWith("Lower") ? ["Lower crash risk","good"] : (b.risk||"").startsWith("Higher") ? ["Higher crash risk","bad"] : ["Normal crash risk",""];
  const better = e == null ? "about the same as" : e >= 0 ? `<b>${sgn(e)}%</b> better than` : `<b>${sgn(e)}%</b> worse than`;
  const yrs = String(b.years_positive||"—").replace(/\s*\/\s*/, " of ");
  return `<div class="gpills"><span class="gk">History</span><span class="gpill ${cls}">${verdict}</span><span class="gpill ${rk[1]}">${rk[0]}</span></div>
    <p>Over the next 3 months these stocks did ${better} the average stock, and came out ahead in <b>${esc(yrs)}</b> years. <b>${fmt(b.big6,0)}%</b> of them dropped 20% or more within 6 months (typical: ${fmt(D.btbase ? D.btbase.big6 : null,0)}%).</p>`;
}
function renderGuide(){
  const allScreens = D.screens;
  const btFor = name => (allScreens.find(s => s.name === name) || {}).bt;
  const card = it => { const k = KIND[it.kind] || [it.kind,""]; return `<article class="gcard ${it.bear?"bear":""}" id="${slug(it.name)}" data-text="${esc([it.name,k[0],it.line,it.plain,it.example,it.rule,it.use].join(" ").toLowerCase())}">
      <div class="ghead"><h3>${esc(it.name)}</h3><span class="gtag ${k[1]}">${esc(k[0])}</span></div>
      <p class="gline">${esc(it.line)}</p>
      <p class="gtext">${esc(it.plain)}</p>
      <div class="gex"><span class="gk">Example</span>${esc(it.example)}</div>
      <div class="guse"><span class="gk">Use it</span><span>${esc(it.use)}</span></div>
      <details class="grule"><summary>The exact rule</summary><p>${esc(it.rule)}</p></details>
      <div class="gbt">${btSummary(btFor(it.name), it.bear)}</div>
      <div class="gfoot"><button class="glist" data-name="${esc(it.name)}" data-tab="${it.tab||"screens"}">See today's list →</button></div>
    </article>`; };
  const defs = rows => `<div class="gdefs">${rows.map(([k,v]) => `<div class="gdef" data-text="${esc((k+" "+v).toLowerCase())}"><b>${esc(k)}</b><span>${esc(v)}</span></div>`).join("")}</div>`;
  const start = `<section class="gstart gsec" id="g-start"><h2>Start here</h2><p>Each screen is a filter that pulls out stocks matching one pattern. Four ideas explain almost all of them.</p>
      <div class="gtiles">${START.map(([k,v]) => `<div class="gtile"><b>${esc(k)}</b><p>${esc(v)}</p></div>`).join("")}</div>
      <div class="gkinds"><span><span class="gtag e">Just happened</span> a fresh signal</span><span><span class="gtag">Ongoing</span> true right now</span><span><span class="gtag a">Ranking</span> a top-${P.top} list</span><span><span class="gtag r">Warning</span> a weak spot</span></div></section>`;
  const idx = [["Basics", [["g-start","Start here"]]]].concat(GUIDE.map(g => [g.group, g.items.map(it => [slug(it.name), it.name])]), [["Reference", [["g-columns","Table columns"],["g-terms","Reading the history"]]]]);
  $("gindex").innerHTML = idx.map(([h, ls]) => `<div class="gi-h">${esc(h)}</div>` + ls.map(([id,t]) => `<a href="#" data-id="${id}">${esc(t)}</a>`).join("")).join("");
  $("gjump").innerHTML = `<option value="">Jump to…</option>` + idx.map(([h, ls]) => `<optgroup label="${esc(h)}">${ls.map(([id,t]) => `<option value="${id}">${esc(t)}</option>`).join("")}</optgroup>`).join("");
  $("gjump").onchange = () => { const v = $("gjump").value; $("gjump").value = ""; if (v) openGuide(v); };
  $("gbody").innerHTML = start + GUIDE.map(g => `<section class="gsec"><h2>${esc(g.group)}</h2><p class="gnote">${esc(g.note)}</p>${g.items.map(card).join("")}</section>`).join("")
    + `<section class="gsec" id="g-columns"><h2>Table columns</h2><p class="gnote">What each column in the stock tables means.</p>${defs(COLUMNS)}</section>`
    + `<section class="gsec" id="g-terms"><h2>Reading the history</h2><p class="gnote">How to read the backtest box on every screen. Tested over ${esc(D.btperiod||"the backtest period")}.</p>${defs(TERMS)}</section>`;
  $("gindex").querySelectorAll("a").forEach(a => a.onclick = ev => { ev.preventDefault(); openGuide(a.dataset.id); });
  $("gbody").querySelectorAll(".glist").forEach(b => b.onclick = () => seeList(b.dataset.name, b.dataset.tab));
  $("gq").oninput = () => {
    const q = $("gq").value.trim().toLowerCase();
    document.querySelectorAll("#gbody .gcard, #gbody .gdef").forEach(el => el.hidden = !!q && !el.dataset.text.includes(q));
    const st = document.getElementById("g-start"); if (st) st.hidden = !!q;
    document.querySelectorAll("#gbody .gsec:not(.gstart)").forEach(sec => sec.hidden = !!q && !sec.querySelector(".gcard:not([hidden]), .gdef:not([hidden])"));
    $("gempty").style.display = q && !document.querySelector("#gbody .gcard:not([hidden]), #gbody .gdef:not([hidden])") ? "block" : "none";
  };
  if ("IntersectionObserver" in window) {
    const links = new Map([...$("gindex").querySelectorAll("a")].map(a => [a.dataset.id, a]));
    const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { links.forEach(a => a.classList.remove("on")); const a = links.get(e.target.id); if (a) { a.classList.add("on"); const n = $("gindex"); if (a.offsetTop < n.scrollTop || a.offsetTop > n.scrollTop + n.clientHeight - 40) n.scrollTop = a.offsetTop - 80; } } }), {rootMargin:"-15% 0px -75% 0px"});
    document.querySelectorAll("#gbody .gcard, #g-start, #g-columns, #g-terms").forEach(el => io.observe(el));
  }
}
function showTab(v){ const b = document.querySelector(`.tab[data-v="${v}"]`); if (b) b.click(); }
function openGuide(id){
  showTab("guide"); $("gq").value = ""; $("gq").oninput();
  const el = document.getElementById(id); if (!el) return;
  el.scrollIntoView({behavior:"smooth", block:"start"});
  el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 1400);
}
function seeList(name, tab){
  if (tab === "cand") { showTab("cand"); window.scrollTo({top:0, behavior:"smooth"}); return; }
  const i = SCREENS.findIndex(s => s.name === name);
  if (i >= 0) { cur = i; showTab("screens"); renderTable(); $("chips").scrollIntoView({behavior:"smooth", block:"start"}); }
}
renderGuide();
</script>
</body>
</html>
"""


def export_technical(results, close, asof, path="technical_latest.json", etf=None):
    """Per-stock technical state for the Watchlist page (watchlist.py)."""
    import json
    hl = [c for c in results.columns if c.startswith("New 52W High (")][0]
    cl = close.ffill()
    tail, tail50 = cl.iloc[-126::2], cl.rolling(50).mean().iloc[-126::2]
    rows = {}
    for t, r in results.iterrows():
        rows[t] = {
            "name": r["Name"] if isinstance(r["Name"], str) else t,
            "sector": r["Sector"] if isinstance(r["Sector"], str) else "",
            "close": _num(r["Close"]), "chg": _num(r["Chg %"]), "rsi": _num(r["RSI 14"], 0),
            "off": _num(r["% Off 52W High"], 1), "stage": r["Stage"] if isinstance(r["Stage"], str) else None,
            "a200": r["Above 200 SMA"] if r["Above 200 SMA"] is not None else None,
            "m50": r["50 > 200 SMA"] if r["50 > 200 SMA"] is not None else None,
            "e821": bool(r["8 > 21 EMA"]), "bull_days": _num(r["Days Since 8/21 Bull Cross"], 0),
            "up30": bool(r["30W Rising"]) if r["30W Rising"] is not None and not (isinstance(r["30W Rising"], float) and np.isnan(r["30W Rising"])) else None,
            "new_high": bool(r[hl]), "rv": _num(r["Rel Vol"]),
            "rm": _num(r.get("Resid Mom"), 2), "rm_pct": _num(r.get("Resid Pctile"), 0),
            "px": [_num(v) for v in tail[t].values] if t in tail else [],
            "ma": [_num(v) for v in tail50[t].values] if t in tail50 else [],
        }
    with open(path, "w") as fh:
        spy = next((x for x in (etf or {}).get("rows", []) if x.get("t") == "SPY"), None)
        market = {"ten": spy["ten"], "a200": spy["a200"], "r12": spy.get("r12"), "asof": (etf or {}).get("asof")} if spy else None
        json.dump({"asof": str(asof), "stocks": rows, "market": market}, fh, default=lambda o: bool(o) if isinstance(o, (np.bool_,)) else str(o))


# --------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="S&P 500 technical screener")
    p.add_argument("--tickers", nargs="*", help="Screen these tickers instead of the full S&P 500")
    p.add_argument("--cross-days", type=int, default=5, help="8/21 EMA cross counts as 'recent' within N trading days (default 5)")
    p.add_argument("--ma-cross-days", type=int, default=10, help="50/200 SMA cross counts as 'recent' within N trading days (default 10)")
    p.add_argument("--high-low-days", type=int, default=5, help="New 52W high/low within the last N trading days (default 5)")
    p.add_argument("--out", default=None, help="Output .xlsx path")
    p.add_argument("--html", default="sp500_dashboard.html", help="Output dashboard path")
    p.add_argument("--top", type=int, default=25, help="Number of Buy Candidates (default 25)")
    a = p.parse_args()

    if a.tickers:
        meta = pd.DataFrame(index=pd.Index([t.upper() for t in a.tickers], name="Ticker"),
                            columns=["Name", "Sector"])
    else:
        print("Fetching S&P 500 constituents...")
        meta = get_sp500_constituents()
    print(f"Downloading prices for {len(meta)} tickers...")
    close, high, low, vol = download_prices(meta.index)
    if close.empty:
        sys.exit("No price data downloaded.")
    factors = None
    try:
        factors = factor_returns()
    except Exception as e:  # noqa: BLE001
        print(f"  Factor data unavailable ({e}); residual momentum skipped today.")

    results, screens = compute_signals(close, high, low, vol, a.cross_days, a.ma_cross_days,
                                       a.high_low_days, a.top, factors)
    results = meta.join(results, how="inner")
    screens = {k: v.reindex(results.index) for k, v in screens.items()}

    asof = close.index[-1].date()
    out = a.out or f"sp500_screen_{asof}.xlsx"
    settings = (f"Recent 8/21 cross: last {a.cross_days} days | Recent 50/200 cross: last "
                f"{a.ma_cross_days} days | 52W high/low: last {a.high_low_days} days")
    write_excel(results, screens, out, asof, settings)

    import json, os
    bt = None
    if os.path.exists("backtest_summary.json"):
        with open("backtest_summary.json") as fh:
            bt = json.load(fh)
    etf, etf_bt = None, None
    try:
        print("Downloading sector & asset-class ETFs...")
        etf = get_etf_view()
    except Exception as e:  # noqa: BLE001
        print(f"  ETF section skipped ({e})")
    if os.path.exists("etf_summary.json"):
        with open("etf_summary.json") as fh:
            etf_bt = json.load(fh)
    write_dashboard(results, screens, a.html, asof, a, bt, close, etf, etf_bt)
    export_technical(results, close, asof, etf=etf)

    print(f"\nDone — {len(results)} stocks screened, data as of {asof}.")
    for k, v in screens.items():
        print(f"  {k:<28} {int(v.fillna(False).sum()):>4}")
    print(f"\nSaved: {out}")
    print(f"Dashboard: {os.path.abspath(a.html)}  (double-click it to open in your browser)")


if __name__ == "__main__":
    main()
