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


def download_prices(tickers, period="2y"):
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


def compute_signals(close, high, low, vol, cross_days=5, ma_cross_days=10, high_low_days=5, top=25):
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
            "mps": _num(r["MPS"], 1),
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
.switch{display:inline-flex;background:var(--soft);border:1px solid var(--line);border-radius:99px;padding:3px;margin-bottom:16px}
.switch a{padding:6px 14px;border-radius:99px;font-weight:600;font-size:13px;color:var(--muted);text-decoration:none}
.switch a.on{background:var(--accent);color:var(--accent-ink)}
.switch a:not(.on):hover{color:var(--ink)}
.num{font-variant-numeric:tabular-nums}
a{color:inherit}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
h1{font-size:24px;line-height:1.2;margin:0;letter-spacing:-.02em;font-weight:700}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
.iconbtn{background:var(--panel);border:1px solid var(--line);color:var(--muted);border-radius:8px;padding:6px 10px;font:inherit;font-size:13px;cursor:pointer}
.pulse{display:flex;flex-wrap:wrap;gap:8px 22px;margin:18px 0 20px;padding:12px 16px;background:var(--panel);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow);font-size:13px;color:var(--muted)}
.pulse b{color:var(--ink);font-weight:650}
.pulse .tone{font-weight:650}
.tabs{display:inline-flex;background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:3px;gap:2px;margin-bottom:18px}
.tab{border:0;background:transparent;color:var(--muted);font:inherit;font-weight:600;font-size:13px;padding:7px 14px;border-radius:7px;cursor:pointer}
.tab.on{background:var(--panel);color:var(--ink);box-shadow:var(--shadow)}
.view{display:none}.view.on{display:block}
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
  <nav class="switch"><a class="on" href="#">Technical</a><a href="fundamentals.html">Fundamental</a><a href="watchlist.html">Watchlist</a></nav>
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
  </nav>

  <section class="view on" id="v-cand">
    <div class="sechead">
      <div>
        <h2>Buy Candidates</h2>
        <p>Stocks in an uptrend (above the 200-day, 50-day above 200-day), ranked half on 12-month momentum and half on how much they've pulled back (lower RSI). Strong stocks having a dip.</p>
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
      <div><h2 id="sname"></h2><p id="sdesc"></p></div>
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
  {k:"c", h:"Close"}, {k:"chg", h:"Day %"}, {k:"off", h:"Off 52W High"}, {k:"rsi", h:"RSI"}, {k:"sc", h:"Buy Score"}, {k:"mps", h:"Mom. Pullback"}, {k:"mom", h:"12–1 Mom."},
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
</script>
</body>
</html>
"""


def export_technical(results, close, asof, path="technical_latest.json"):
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
            "px": [_num(v) for v in tail[t].values] if t in tail else [],
            "ma": [_num(v) for v in tail50[t].values] if t in tail50 else [],
        }
    with open(path, "w") as fh:
        json.dump({"asof": str(asof), "stocks": rows}, fh, default=lambda o: bool(o) if isinstance(o, (np.bool_,)) else str(o))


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

    results, screens = compute_signals(close, high, low, vol, a.cross_days, a.ma_cross_days,
                                       a.high_low_days, a.top)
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
    export_technical(results, close, asof)

    print(f"\nDone — {len(results)} stocks screened, data as of {asof}.")
    for k, v in screens.items():
        print(f"  {k:<28} {int(v.fillna(False).sum()):>4}")
    print(f"\nSaved: {out}")
    print(f"Dashboard: {os.path.abspath(a.html)}  (double-click it to open in your browser)")


if __name__ == "__main__":
    main()
