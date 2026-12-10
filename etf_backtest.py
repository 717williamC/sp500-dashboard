"""
ETF & Sector Trend Backtest
---------------------------
Tests whether simple, well-known trend rules improve sector and asset-class
ETFs, back to 2003 so the 2008 crash is included.

Rules (chosen in advance from published research, not tuned to this data):
  * 200-day SMA filter     hold the ETF while its close is above its 200-day; else cash
  * 10-month SMA filter    checked once a month (Meb Faber, "A Quantitative Approach
                           to Tactical Asset Allocation", 2007); else cash
  * 50/200 filter          hold while the 50-day is above the 200-day; else cash

Portfolios:
  * 60/40 (SPY / IEF)                     buy-and-hold vs. each sleeve with the 10-month filter
  * 5-asset (SPY, EFA, IEF, VNQ, DBC)     Faber's mix, buy-and-hold vs. 10-month filter.
                                          Published in 2007, so 2007 onward is truly out-of-sample.
  * Sector rotation                       each month hold the 3 sector ETFs with the best
                                          average 3/6/12-month return (+ a version that also
                                          requires each pick to be above its 10-month average)

Mechanics: signals use the close; trades happen the next day. 0.10% cost per
switch. Cash earns T-bill ETF (BIL) returns from mid-2007, 0% before.

Run in Jupyter (same folder as this file):
    %run etf_backtest.py
Output: etf_backtest_results.xlsx and etf_summary.json (read by the dashboard).
"""

import argparse
import json

import numpy as np
import pandas as pd

SECTORS = {
    "XLK": "Technology", "XLF": "Financials", "XLV": "Health Care", "XLE": "Energy",
    "XLI": "Industrials", "XLY": "Consumer Discretionary", "XLP": "Consumer Staples",
    "XLU": "Utilities", "XLB": "Materials", "XLRE": "Real Estate", "XLC": "Communication Services",
}
ASSETS = {
    "SPY": "S&P 500", "QQQ": "Nasdaq 100", "MDY": "Mid caps (S&P 400)", "IWM": "Small caps (Russell 2000)",
    "EFA": "International developed", "EEM": "Emerging markets",
    "TLT": "20+ yr Treasuries", "IEF": "7-10 yr Treasuries", "LQD": "Investment-grade corporates",
    "HYG": "High-yield bonds", "TIP": "TIPS", "GLD": "Gold", "DBC": "Commodities", "VNQ": "US REITs",
}
CASH = "BIL"
COST = 0.001
CRISES = [2008, 2020, 2022]


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
def download(start):
    import yfinance as yf
    tick = list(SECTORS) + list(ASSETS) + [CASH]
    data = yf.download(tick, start=start, interval="1d", auto_adjust=True,
                       progress=True, threads=True, group_by="column")
    return data["Close"].dropna(how="all")


# --------------------------------------------------------------------------
# Signals -> daily positions (applied the day AFTER the signal)
# --------------------------------------------------------------------------
def month_ends(px):
    """Closes on the last trading day of each month (real dates)."""
    return px.groupby(px.index.to_period("M")).tail(1)


def to_daily(sig_on_dates, index):
    """Signal known at a date's close -> position starting the next trading day."""
    return sig_on_dates.reindex(index).ffill().shift(1)


def pos_200(px):
    sma = px.rolling(200).mean()
    return (px > sma).astype(float).where(sma.notna()).shift(1)


def pos_10m(px):
    m = month_ends(px)
    sma = m.rolling(10).mean()
    return to_daily((m > sma).astype(float).where(sma.notna()), px.index)


def pos_5200(px):
    s50, s200 = px.rolling(50).mean(), px.rolling(200).mean()
    return (s50 > s200).astype(float).where(s200.notna()).shift(1)


# --------------------------------------------------------------------------
# Portfolio engine
# --------------------------------------------------------------------------
def run_weights(w, rets):
    """w: daily target weights (columns = assets incl. CASH), already lagged.
    Returns daily portfolio returns net of switching costs."""
    w = w.fillna(0.0)
    gross = (w * rets[w.columns].fillna(0.0)).sum(axis=1)
    turnover = w.diff().abs().sum(axis=1).fillna(0.0)
    return gross - COST * turnover


def timing_weights(px, rets, assets, mix, rule):
    """Fixed mix; each sleeve goes to cash when its rule says 'out'."""
    cols = list(assets) + [CASH]
    w = pd.DataFrame(0.0, index=px.index, columns=cols)
    for a, wt in zip(assets, mix):
        p = rule(px[a]) if rule else pd.Series(1.0, index=px.index).where(px[a].notna())
        w[a] = wt * p
        w[CASH] += wt * (1 - p)
    valid = w[list(assets)].notna().all(axis=1)
    return w.where(valid)


def rotation_weights(px, rets, top=3, trend=False):
    names = [s for s in SECTORS if s in px.columns]
    m = month_ends(px[names])
    score = sum(m / m.shift(k) - 1 for k in (3, 6, 12)) / 3
    above = m > m.rolling(10).mean()
    wm = pd.DataFrame(0.0, index=m.index, columns=names + [CASH])
    for d in m.index:
        s = score.loc[d].dropna()
        if len(s) < top:
            wm.loc[d] = np.nan
            continue
        picks = s.nlargest(top).index
        for p in picks:
            if trend and not bool(above.loc[d, p]):
                wm.loc[d, CASH] += 1 / top
            else:
                wm.loc[d, p] = 1 / top
    return to_daily(wm, px.index)


def equal_sector_weights(px):
    names = [s for s in SECTORS if s in px.columns]
    m = month_ends(px[names])
    avail = m.notna() & (m.shift(12).notna())
    wm = avail.astype(float).div(avail.sum(axis=1), axis=0)
    wm[CASH] = 0.0
    return to_daily(wm.where(avail.sum(axis=1) >= 3), px.index)


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------
def metrics(r, cash_r, invested=None, w=None):
    r = r.dropna()
    if len(r) < 252:
        return None
    yrs = len(r) / 252
    eq = (1 + r).cumprod()
    dd = eq / eq.cummax() - 1
    ex = r - cash_r.reindex(r.index).fillna(0)
    yearly = (1 + r).groupby(r.index.year).prod() - 1
    out = {
        "Start": r.index[0].date().isoformat(),
        "CAGR %": (eq.iloc[-1] ** (1 / yrs) - 1) * 100,
        "Volatility %": r.std() * np.sqrt(252) * 100,
        "Sharpe": ex.mean() / r.std() * np.sqrt(252) if r.std() else np.nan,
        "Max Drawdown %": dd.min() * 100,
        "Worst Year %": yearly.min() * 100,
    }
    for y in CRISES:
        out[f"{y} %"] = yearly.get(y, np.nan) * 100
    if invested is not None:
        out["% Time Invested"] = invested.reindex(r.index).mean() * 100
    if w is not None:
        out["Switches / Yr"] = (w.reindex(r.index).diff().abs().sum(axis=1) > 0.01).sum() / yrs
    return out


def common_start(series_list):
    return max(s.dropna().index[0] for s in series_list)


# --------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="ETF & sector trend backtest")
    p.add_argument("--start", default="2003-01-01")
    p.add_argument("--out", default="etf_backtest_results.xlsx")
    a = p.parse_args()

    print("Downloading ETF prices...")
    px = download(a.start)
    run(px, a.out)


def run(px, out_path):
    px = px.ffill(limit=5)
    rets = px.pct_change()
    if CASH not in rets.columns:
        rets[CASH] = 0.0
    rets[CASH] = rets[CASH].fillna(0.0)
    cash_r = rets[CASH]

    # ---------------- per-ETF trend filters ----------------
    rules = {"200-day": pos_200, "10-month": pos_10m, "50/200": pos_5200}
    per_rows = []
    for t, name in {**ASSETS, **SECTORS}.items():
        if t not in px.columns or px[t].notna().sum() < 400:
            continue
        pos = {k: f(px[t]) for k, f in rules.items()}
        start = common_start(list(pos.values()))
        r = rets[t]
        row = {"ETF": t, "Name": name, "Group": "Sector" if t in SECTORS else "Asset class"}
        bh = metrics(r[r.index >= start], cash_r)
        if bh is None:
            continue
        row["Start"] = bh["Start"]
        row["Buy & Hold CAGR %"], row["Buy & Hold Max DD %"], row["Buy & Hold Sharpe"] = bh["CAGR %"], bh["Max Drawdown %"], bh["Sharpe"]
        for k, ps in pos.items():
            sr = (ps * r + (1 - ps) * cash_r - COST * ps.diff().abs()).where(ps.notna())
            m = metrics(sr[sr.index >= start], cash_r, ps)
            row[f"{k} CAGR %"], row[f"{k} Max DD %"], row[f"{k} Sharpe"] = m["CAGR %"], m["Max Drawdown %"], m["Sharpe"]
            row[f"{k} % Invested"] = m["% Time Invested"]
        per_rows.append(row)
    per = pd.DataFrame(per_rows).set_index("ETF")

    # ---------------- portfolios ----------------
    strategies = {
        "SPY buy & hold": timing_weights(px, rets, ["SPY"], [1.0], None),
        "SPY + 10-month filter": timing_weights(px, rets, ["SPY"], [1.0], pos_10m),
        "SPY + 200-day filter": timing_weights(px, rets, ["SPY"], [1.0], pos_200),
        "60/40 buy & hold": timing_weights(px, rets, ["SPY", "IEF"], [0.6, 0.4], None),
        "60/40 + 10-month filter": timing_weights(px, rets, ["SPY", "IEF"], [0.6, 0.4], pos_10m),
        "5-asset buy & hold": timing_weights(px, rets, ["SPY", "EFA", "IEF", "VNQ", "DBC"], [0.2] * 5, None),
        "5-asset + 10-month filter": timing_weights(px, rets, ["SPY", "EFA", "IEF", "VNQ", "DBC"], [0.2] * 5, pos_10m),
        "Sectors equal-weight": equal_sector_weights(px),
        "Sector rotation (top 3)": rotation_weights(px, rets, 3, trend=False),
        "Sector rotation (top 3) + trend": rotation_weights(px, rets, 3, trend=True),
    }
    # compare everything over the same period (latest start among strategies)
    srets = {k: run_weights(w, rets).where(w.notna().any(axis=1) & w.fillna(0).sum(axis=1).gt(0.5)) for k, w in strategies.items()}
    start = common_start(list(srets.values()))
    rows = []
    for k, r in srets.items():
        w = strategies[k]
        inv = 1 - w[CASH].fillna(0) if CASH in w else None
        m = metrics(r[r.index >= start], cash_r, inv, w)
        m["Strategy"] = k
        rows.append(m)
    strat = pd.DataFrame(rows).set_index("Strategy")
    strat.insert(0, "Group", ["S&P 500"] * 3 + ["60/40"] * 2 + ["5-asset"] * 2 + ["Sectors"] * 3)

    # monthly equity curves for the dashboard chart
    curves = {}
    for k, r in srets.items():
        rr = r[r.index >= start].fillna(0)
        eq = (1 + rr).cumprod()
        me = eq.groupby(eq.index.to_period("M")).last()
        curves[k] = [round(float(v), 4) for v in me.values]
    curve_dates = [str(pd.Period(p)) for p in me.index]

    # ---------------- outputs ----------------
    write_excel(per, strat, out_path, start)
    summary = {
        "period": f"{start.date()} to {px.index[-1].date()}",
        "strategies": {k: {c: (None if pd.isna(v) else (round(float(v), 2) if not isinstance(v, str) else v))
                           for c, v in row.items()} for k, row in strat.iterrows()},
        "per_etf": {t: {c: (None if pd.isna(v) else (round(float(v), 2) if not isinstance(v, str) else v))
                        for c, v in row.items()} for t, row in per.iterrows()},
        "curves": {"dates": curve_dates, "series": curves},
    }
    with open("etf_summary.json", "w") as fh:
        json.dump(summary, fh)

    pd.set_option("display.width", 200)
    show = strat[["CAGR %", "Volatility %", "Sharpe", "Max Drawdown %", "2008 %", "2020 %", "2022 %", "% Time Invested"]]
    print(f"\nStrategies, {start.date()} to {px.index[-1].date()}:\n")
    print(show.astype(float).round(2).to_string())
    cols = ["Buy & Hold CAGR %", "10-month CAGR %", "Buy & Hold Max DD %", "10-month Max DD %",
            "Buy & Hold Sharpe", "10-month Sharpe"]
    print("\nEach ETF: buy & hold vs. 10-month filter:\n")
    print(per[cols].astype(float).round(2).to_string())
    print(f"\nSaved: {out_path} and etf_summary.json")
    return per, strat


NOTES = [
    ("How to read this", ""),
    ("CAGR %", "Compound annual growth rate: the steady yearly return that gets you the same ending value."),
    ("Max Drawdown %", "Worst peak-to-trough drop. Trend rules are mainly meant to shrink this."),
    ("Sharpe", "Return above cash per unit of volatility. Higher = better risk-adjusted. ~0.5 is typical for stocks."),
    ("2008 / 2020 / 2022 %", "Calendar-year returns in the three big selloffs of the period."),
    ("% Time Invested", "Share of days the rule was in the ETF rather than cash."),
    ("", ""),
    ("Method", ""),
    ("Timing", "Signals use the day's close; positions change the next trading day (no look-ahead). 0.10% cost per switch."),
    ("10-month rule", "Checked on the last trading day of each month: in if the month-end close is above the average of the last 10 month-end closes."),
    ("Cash", "Earns BIL (1-3 month T-bill ETF) returns once BIL exists (mid-2007), 0% before."),
    ("Rotation", "Month-end score = average of 3, 6 and 12-month returns. Hold the top 3 sector ETFs equally next month. "
                 "XLRE and XLC join once they have 12 months of history. '+ trend' sends a pick to cash if it's below its 10-month average."),
    ("Comparisons", "All strategies are compared over the same dates (from when the latest one has enough history)."),
    ("Caveats", "Taxes are ignored (switching in a taxable account matters). One historical path; trend rules can lag in "
                "sharp V-shaped recoveries (e.g. 2020) and whipsaw in choppy markets. Not investment advice."),
]


def write_excel(per, strat, path, start):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    hdr = PatternFill("solid", fgColor="1F3864")
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        strat.round(2).to_excel(xw, sheet_name="Strategies", startrow=2)
        per.round(2).to_excel(xw, sheet_name="Each ETF", startrow=2)
        pd.DataFrame(NOTES, columns=["Item", "Explanation"]).to_excel(xw, sheet_name="Notes", index=False)
        titles = {"Strategies": f"Portfolio strategies, same period from {start.date()}",
                  "Each ETF": "Each ETF: buy & hold vs. trend filters (each from its own start date)"}
        for ws in xw.book.worksheets:
            if ws.title == "Notes":
                ws.column_dimensions["A"].width = 22
                ws.column_dimensions["B"].width = 120
                for c in ws[1]:
                    c.font, c.fill = Font(bold=True, color="FFFFFF"), hdr
                for row in ws.iter_rows(min_row=2):
                    if row[0].value and not row[1].value:
                        row[0].font = Font(bold=True, size=12)
                    row[1].alignment = Alignment(wrap_text=True, vertical="top")
                continue
            ws["A1"] = titles[ws.title]
            ws["A1"].font = Font(bold=True, size=13)
            ws.freeze_panes = "B4"
            ws.column_dimensions["A"].width = 32
            for i, c in enumerate(ws[3], start=1):
                c.font, c.fill = Font(bold=True, color="FFFFFF"), hdr
                c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
                L = get_column_letter(i)
                if i > 1:
                    ws.column_dimensions[L].width = 22 if c.value == "Name" else 11
                for cell in ws[L][3:]:
                    if isinstance(cell.value, float):
                        cell.number_format = "0.00"
            ws.row_dimensions[3].height = 45


if __name__ == "__main__":
    main()
