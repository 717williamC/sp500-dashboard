"""
Weekly Market Report
--------------------
Every week: which asset classes and sectors led, which are gaining strength or
losing it, and what rates, volatility, the dollar and oil did, plus a plain-English
summary written by fixed rules (no AI, nothing made up).

"Gaining strength" and "on the way out" use the same trend rules as the ETF
backtest (price vs. the 200-day and 10-month averages, and the 3/6/12-month
momentum score), not just last week's return, because one-week moves are mostly noise.

Rebuilds the last 52 weeks from price history on every run, so the archive needs
no storage. Only completed weeks are reported (Friday's close, or the last trading
day of a holiday week).

    %run weekly.py
Output: weekly.html (and weekly_latest.json)
"""

import json
import os
import time

import numpy as np
import pandas as pd

ASSETS = [
    # ticker, name, group
    ("^DJI", "Dow Jones Industrial Average", "US stocks"),
    ("^IXIC", "Nasdaq Composite", "US stocks"),
    ("^GSPC", "S&P 500", "US stocks"),
    ("^RUT", "Russell 2000", "US stocks"),
    # size x style (Russell indexes) and geography: the style box
    ("SPY", "S&P 500 fund", "Size, style & geography"),
    ("QQQ", "Nasdaq 100 fund", "Size, style & geography"),
    ("IWD", "US large value", "Size, style & geography"),
    ("IWB", "US large blend", "Size, style & geography"),
    ("IWF", "US large growth", "Size, style & geography"),
    ("IWS", "US mid value", "Size, style & geography"),
    ("IWR", "US mid blend", "Size, style & geography"),
    ("IWP", "US mid growth", "Size, style & geography"),
    ("IWN", "US small value", "Size, style & geography"),
    ("IWM", "US small blend", "Size, style & geography"),
    ("IWO", "US small growth", "Size, style & geography"),
    ("EFV", "Developed intl value", "Size, style & geography"),
    ("EFA", "Developed intl blend", "Size, style & geography"),
    ("EFG", "Developed intl growth", "Size, style & geography"),
    ("SCZ", "Developed intl small caps", "Size, style & geography"),
    ("EEM", "Emerging markets", "Size, style & geography"),
    ("QUAL", "Quality", "Factors"),
    ("MTUM", "Momentum", "Factors"),
    ("USMV", "Low volatility", "Factors"),
    ("SCHD", "Dividend payers", "Factors"),
    ("RSP", "Equal-weight S&P 500", "Factors"),
    ("VGK", "Europe", "Countries & regions"),
    ("EWJ", "Japan", "Countries & regions"),
    ("MCHI", "China", "Countries & regions"),
    ("XLK", "Technology", "Sectors"),
    ("XLC", "Communication services", "Sectors"),
    ("XLY", "Consumer discretionary", "Sectors"),
    ("XLF", "Financials", "Sectors"),
    ("XLI", "Industrials", "Sectors"),
    ("XLV", "Health care", "Sectors"),
    ("XLP", "Consumer staples", "Sectors"),
    ("XLE", "Energy", "Sectors"),
    ("XLB", "Materials", "Sectors"),
    ("XLU", "Utilities", "Sectors"),
    ("XLRE", "Real estate", "Sectors"),
    ("SHY", "Short Treasuries (1-3 yr)", "Bonds"),
    ("IEF", "Treasuries (7-10 yr)", "Bonds"),
    ("TLT", "Long Treasuries (20+ yr)", "Bonds"),
    ("TIP", "Inflation-protected (TIPS)", "Bonds"),
    ("LQD", "Investment-grade corporates", "Bonds"),
    ("HYG", "High-yield corporates", "Bonds"),
    ("EMB", "Emerging-market bonds", "Bonds"),
    ("GLD", "Gold", "Real assets"),
    ("SLV", "Silver", "Real assets"),
    ("USO", "Crude oil", "Real assets"),
    ("DBC", "Broad commodities", "Real assets"),
    ("VNQ", "REITs", "Real assets"),
    ("UUP", "US dollar", "Currencies & crypto"),
    ("FXE", "Euro", "Currencies & crypto"),
    ("FXY", "Japanese yen", "Currencies & crypto"),
    ("BTC-USD", "Bitcoin", "Currencies & crypto"),
]
GROUPS = ["US stocks", "Size, style & geography", "Factors", "Countries & regions", "Sectors", "Bonds", "Real assets", "Currencies & crypto"]
STYLE_BOX = {   # rows x (value, blend, growth); None = no fund
    "US": [("Large", ["IWD", "IWB", "IWF"]), ("Mid", ["IWS", "IWR", "IWP"]), ("Small", ["IWN", "IWM", "IWO"])],
    "International": [("Developed", ["EFV", "EFA", "EFG"]), ("Developed small", [None, "SCZ", None]),
                      ("Emerging", [None, "EEM", None])],
}
MACRO = {"^TNX": "10-year Treasury yield", "^IRX": "3-month T-bill yield", "^VIX": "VIX (expected volatility)",
         "DX-Y.NYB": "US dollar index", "CL=F": "Crude oil (front month)"}
NAMES = {t: n for t, n, _ in ASSETS}
SYMBOL = {"^DJI": "DOW", "^IXIC": "NASDAQ", "^GSPC": "S&P 500", "^RUT": "R2000"}   # short labels for index tickers
GROUP_OF = {t: g for t, _, g in ASSETS}
SECTORS = [t for t, _, g in ASSETS if g == "Sectors"]
WEEKS = 52
TOP_Q = 0.25          # "top ranks" = top quarter by momentum score


def download(period="4y"):
    import yfinance as yf
    tick = [t for t, _, _ in ASSETS] + list(MACRO)
    data = yf.download(tick, period=period, interval="1d", auto_adjust=True, progress=False, threads=True, group_by="column")
    return data["Close"]


def prepare(close):
    """Align everything to US trading days (bitcoin trades every day; use its value at each US close date)."""
    close = close.sort_index()
    days = close["SPY"].dropna().index
    c = close.ffill(limit=5).reindex(days)
    for y in ("^TNX", "^IRX"):                                  # Yahoo has used both 4.25 and 42.5 for 4.25%
        if y in c and c[y].median() > 20:
            c[y] = c[y] / 10
    return c


def week_ends(days, today=None):
    """Last trading day of each Mon-Fri week; the current week only once it's finished."""
    s = pd.Series(days, index=days)
    g = s.groupby(days.to_period("W-FRI")).last()
    today = pd.Timestamp(today or pd.Timestamp.now(tz="America/New_York").date())
    p = g.index[-1]
    friday = p.end_time.normalize()
    if not (g.iloc[-1].normalize() == friday or today > friday):
        g = g.iloc[:-1]
    return list(g.values.astype("datetime64[ns]"))


def snapshot(c, i, ends):
    """Per-asset state at week-end i."""
    d = pd.Timestamp(ends[i])
    pos = c.index.get_loc(d)
    px = c.iloc[pos]
    back = lambda k: c.iloc[pos - k] if pos - k >= 0 else pd.Series(np.nan, index=c.columns)
    wk = lambda k: c.loc[pd.Timestamp(ends[i - k])] if i - k >= 0 else pd.Series(np.nan, index=c.columns)
    sma200 = c.iloc[max(0, pos - 199):pos + 1].mean() if pos >= 199 else pd.Series(np.nan, index=c.columns)
    prior = c[c.index < d.replace(day=1)]
    me = prior.groupby(prior.index.to_period("M")).last().iloc[-9:]
    ten = pd.concat([me, px.to_frame().T]).mean() if len(me) == 9 else pd.Series(np.nan, index=c.columns)
    score = ((px / back(63) - 1) + (px / back(126) - 1) + (px / back(252) - 1)) / 3
    return pd.DataFrame({"px": px, "r1w": px / wk(1) - 1, "r4w": px / wk(4) - 1, "r13w": px / wk(13) - 1,
                         "r12m": px / back(252) - 1, "score": score, "a200": px > sma200, "ten": px > ten,
                         "ok200": sma200.notna(), "okten": ten.notna()})


def _pct(v, d=1):
    return None if v is None or pd.isna(v) else round(float(v) * 100, d)


def _rankable(df):
    return [t for t in df.index if t in NAMES and pd.notna(df.loc[t, "score"])]


def report(c, ends, i):
    cur, prev = snapshot(c, i, ends), snapshot(c, i - 1, ends)
    tick = [t for t in _rankable(cur) if t in prev.index]
    rank = cur.loc[tick, "score"].rank(ascending=False)
    prank = prev.loc[_rankable(prev), "score"].rank(ascending=False)
    n = len(tick)
    topn = max(1, int(round(n * TOP_Q)))
    rows = []
    for t, name, grp in ASSETS:
        if t not in cur.index or pd.isna(cur.loc[t, "px"]):
            continue
        x, p = cur.loc[t], prev.loc[t]
        cross = lambda k, ok: 0 if not (x[ok] and p[ok]) else (1 if x[k] and not p[k] else -1 if p[k] and not x[k] else 0)
        rows.append({"t": t, "s": SYMBOL.get(t, t), "n": name, "g": grp, "r1w": _pct(x.r1w, 2), "r4w": _pct(x.r4w), "r13w": _pct(x.r13w),
                     "r12m": _pct(x.r12m), "score": _pct(x.score), "rank": int(rank[t]) if t in rank else None,
                     "prank": int(prank[t]) if t in prank else None,
                     "a200": bool(x.a200) if x.ok200 else None, "ten": bool(x.ten) if x.okten else None,
                     "x200": cross("a200", "ok200"), "xten": cross("ten", "okten")})
    R = {r["t"]: r for r in rows}

    gaining, losing = [], []
    for r in rows:
        why_up, why_dn = [], []
        if r["x200"] == 1: why_up.append("crossed above its 200-day average")
        if r["xten"] == 1: why_up.append("crossed above its 10-month average")
        if r["x200"] == -1: why_dn.append("fell below its 200-day average")
        if r["xten"] == -1: why_dn.append("fell below its 10-month average")
        if r["rank"] and r["prank"]:
            if r["rank"] <= topn < r["prank"]: why_up.append(f"moved into the top {topn} by momentum (#{r['prank']} → #{r['rank']})")
            if r["prank"] <= topn < r["rank"]: why_dn.append(f"dropped out of the top {topn} by momentum (#{r['prank']} → #{r['rank']})")
        if why_up: gaining.append({"t": r["t"], "s": r["s"], "n": r["n"], "why": why_up, "r1w": r["r1w"]})
        if why_dn: losing.append({"t": r["t"], "s": r["s"], "n": r["n"], "why": why_dn, "r1w": r["r1w"]})
    gaining.sort(key=lambda z: -len(z["why"])); losing.sort(key=lambda z: -len(z["why"]))

    ranked = sorted([r for r in rows if r["rank"]], key=lambda r: r["rank"])
    leaders = [r for r in ranked if r["a200"] and r["ten"]][:5]
    laggards = [r for r in reversed(ranked) if r["a200"] is False and r["ten"] is False][:5]
    by_week = sorted([r for r in rows if r["r1w"] is not None], key=lambda r: -r["r1w"])
    movers = {"up": by_week[:5], "down": list(reversed(by_week[-5:]))}

    def rot(snap):
        s = snap.loc[[t for t in SECTORS if t in snap.index], "score"].dropna()
        return list(s.nlargest(3).index)
    picks, ppicks = rot(cur), rot(prev)
    rotation = {"picks": [{"t": t, "n": NAMES[t], "ten": R[t]["ten"] if t in R else None} for t in picks],
                "new": [t for t in picks if t not in ppicks], "out": [t for t in ppicks if t not in picks]}

    risk_assets = [r for r in rows if r["g"] in ("US stocks", "Size, style & geography", "Countries & regions", "Sectors", "Real assets") and r["a200"] is not None]
    secs = [r for r in rows if r["g"] == "Sectors" and r["a200"] is not None]
    psec = sum(bool(prev.loc[t, "a200"]) for t in SECTORS if t in prev.index and prev.loc[t, "ok200"])
    breadth = {"risk_up": sum(r["a200"] for r in risk_assets), "risk_n": len(risk_assets),
               "sec_up": sum(r["a200"] for r in secs), "sec_n": len(secs), "sec_up_prev": int(psec)}

    d, dp = pd.Timestamp(ends[i]), pd.Timestamp(ends[i - 1])
    mv = lambda t: (c.loc[d, t], c.loc[dp, t]) if t in c.columns else (np.nan, np.nan)
    tnx, irx, vix, dxy, oil = (mv(t) for t in ("^TNX", "^IRX", "^VIX", "DX-Y.NYB", "CL=F"))
    macro = []
    if pd.notna(tnx[0]):
        macro.append({"k": "10-year yield", "v": f"{tnx[0]:.2f}%", "ch": round((tnx[0] - tnx[1]) * 100), "u": "bp"})
    if pd.notna(irx[0]):
        macro.append({"k": "3-month T-bill", "v": f"{irx[0]:.2f}%", "ch": round((irx[0] - irx[1]) * 100), "u": "bp"})
    curve = curve_p = None
    if pd.notna(tnx[0]) and pd.notna(irx[0]):
        curve, curve_p = tnx[0] - irx[0], tnx[1] - irx[1]
        macro.append({"k": "Yield curve (10y − 3m)", "v": f"{curve * 100:+.0f} bp", "ch": round((curve - curve_p) * 100), "u": "bp"})
    if pd.notna(vix[0]):
        macro.append({"k": "VIX", "v": f"{vix[0]:.1f}", "ch": round(float(vix[0] - vix[1]), 1), "u": "pts"})
    if pd.notna(dxy[0]):
        macro.append({"k": "Dollar index", "v": f"{dxy[0]:.1f}", "ch": round(float(dxy[0] / dxy[1] - 1) * 100, 1), "u": "%"})
    if pd.notna(oil[0]):
        macro.append({"k": "Crude oil", "v": f"${oil[0]:.2f}", "ch": round(float(oil[0] / oil[1] - 1) * 100, 1), "u": "%"})

    summary = write_summary(R, gaining, losing, rotation, breadth, tnx, (curve, curve_p), vix)
    sig = signals(R, rotation, breadth, vix[0], curve)
    return {"week": d.strftime("%Y-%m-%d"), "prev": dp.strftime("%Y-%m-%d"), "summary": summary, "gaining": gaining,
            "losing": losing, "leaders": leaders, "laggards": laggards, "movers": movers, "rotation": rotation,
            "breadth": breadth, "macro": macro, "rows": rows, "topn": topn, "n": n, "signals": sig}


def _s(v, d=1):
    return f"{v:+.{d}f}%"


def write_summary(R, gaining, losing, rotation, breadth, tnx, curve, vix):
    """Plain-English takeaways from fixed rules."""
    out = []
    g = lambda t: R.get(t, {}).get("r1w")
    spy, ief, hyg, iwm, efa, gld = g("SPY"), g("IEF"), g("HYG"), g("IWM"), g("EFA"), g("GLD")
    vch = float(vix[0] - vix[1]) if pd.notna(vix[0]) and pd.notna(vix[1]) else None
    if spy is not None and ief is not None:
        on = (spy > 0) + (hyg is not None and ief is not None and hyg > ief) + (vch is not None and vch < 0)
        tone = "Risk-on week" if on >= 3 and spy > 0.5 else "Risk-off week" if on == 0 and spy < -0.5 else "Mixed week"
        bits = [f"US stocks {_s(spy)}", f"7-10 yr Treasuries {_s(ief)}"]
        if hyg is not None:
            bits.append("high yield " + ("beat" if hyg > ief else "lagged") + " Treasuries")
        if vch is not None:
            bits.append(f"the VIX {'fell' if vch < 0 else 'rose'} to {vix[0]:.1f}")
        out.append(f"{tone}: " + ", ".join(bits) + ".")
    wk = sorted([r for r in R.values() if r["r1w"] is not None and r["g"] not in ("Sectors", "Size, style & geography", "Factors")], key=lambda r: -r["r1w"])
    sec = sorted([r for r in R.values() if r["r1w"] is not None and r["g"] == "Sectors"], key=lambda r: -r["r1w"])
    if wk and sec:
        out.append(f"Best performer: {wk[0]['n']} ({_s(wk[0]['r1w'])}); worst: {wk[-1]['n']} ({_s(wk[-1]['r1w'])}). "
                   f"Top sector: {sec[0]['n']} ({_s(sec[0]['r1w'])}); bottom: {sec[-1]['n']} ({_s(sec[-1]['r1w'])}).")
    # size & style (US style box)
    box = [(f"{size} {st}".lower(), g(t)) for size, ts in STYLE_BOX["US"] for st, t in zip(("value", "blend", "growth"), ts) if t and g(t) is not None]
    if len(box) >= 6:
        best, worst = max(box, key=lambda z: z[1]), min(box, key=lambda z: z[1])
        vg = [(g(ts[0]), g(ts[2])) for _, ts in STYLE_BOX["US"] if g(ts[0]) is not None and g(ts[2]) is not None]
        nv = sum(v > gr for v, gr in vg)
        line = (f"Size and style: {best[0][0].upper() + best[0][1:]} led ({_s(best[1])}) and {worst[0]} lagged ({_s(worst[1])}); "
                + ("Value beat Growth at every size" if nv == len(vg) else "Growth beat Value at every size" if nv == 0
                   else f"Value beat Growth at {nv} of {len(vg)} sizes"))
        iwb = g("IWB")
        if iwm is not None and iwb is not None:
            line += f"; small caps {'beat' if iwm > iwb else 'lagged'} large caps by {abs(iwm - iwb):.1f} points" if abs(iwm - iwb) >= 0.3 else "; small and large caps were roughly even"
        out.append(line + ".")
    # geography
    eem, scz, iwb = g("EEM"), g("SCZ"), g("IWB")
    if efa is not None and iwb is not None:
        line = f"Geography: developed international {_s(efa)} vs US large caps {_s(iwb)}"
        if abs(efa - iwb) >= 0.3:
            line += f" ({'international' if efa > iwb else 'the US'} ahead by {abs(efa - iwb):.1f} points)"
        if eem is not None:
            line += f"; emerging markets {_s(eem)}"
        if scz is not None:
            line += f"; international small caps {_s(scz)}"
        out.append(line + ".")
    # factors
    rsp = g("RSP")
    fac = sorted([r for r in R.values() if r["g"] == "Factors" and r["t"] != "RSP" and r["r1w"] is not None], key=lambda r: -r["r1w"])
    if len(fac) >= 2:
        line = f"Factors: strongest {fac[0]['n']} ({_s(fac[0]['r1w'])}), weakest {fac[-1]['n']} ({_s(fac[-1]['r1w'])})"
        if rsp is not None and spy is not None and abs(rsp - spy) >= 0.5:
            line += f"; the average stock (equal-weight S&P 500) {'beat' if rsp > spy else 'lagged'} the regular S&P 500 by {abs(rsp - spy):.1f} points"
        out.append(line + ".")
    if gld is not None and abs(gld) >= 2:
        out.append(f"Gold {'jumped' if gld > 0 else 'fell'} {abs(gld):.1f}% this week.")
    up = [z["n"] for z in gaining if any("crossed above" in w for w in z["why"])]
    dn = [z["n"] for z in losing if any("fell below" in w for w in z["why"])]
    if up or dn:
        parts = []
        if up: parts.append("turned up: " + ", ".join(up[:4]) + (f" and {len(up) - 4} more" if len(up) > 4 else ""))
        if dn: parts.append("broke down: " + ", ".join(dn[:4]) + (f" and {len(dn) - 4} more" if len(dn) > 4 else ""))
        out.append("Trend changes. " + "; ".join(parts)[0].upper() + "; ".join(parts)[1:] + ".")
    else:
        out.append("No trend changes: nothing crossed its 200-day or 10-month average this week.")
    if pd.notna(tnx[0]) and pd.notna(tnx[1]):
        bp = (tnx[0] - tnx[1]) * 100
        line = f"The 10-year yield {'rose' if bp > 0 else 'fell' if bp < 0 else 'was flat'}" + (f" {abs(bp):.0f} bp" if round(bp) else "") + f" to {tnx[0]:.2f}%"
        cv, cp = curve
        if cv is not None and cp is not None:
            ch = (cv - cp) * 100
            state = "inverted" if cv < 0 else "positive"
            line += f"; the yield curve {'steepened' if ch > 0 else 'flattened'} {abs(ch):.0f} bp and is {state} at {cv * 100:+.0f} bp"
            if (cv < 0) != (cp < 0):
                line += " (it flipped this week)"
        out.append(line + ".")
    b = breadth
    if b["sec_n"]:
        delta = b["sec_up"] - b["sec_up_prev"]
        out.append(f"{b['sec_up']} of {b['sec_n']} sectors are above their 200-day average" + (f" ({'+' if delta > 0 else ''}{delta} vs. last week)" if delta else " (same as last week)")
                   + f"; {b['risk_up']} of {b['risk_n']} stock and real-asset funds are above it.")
    if rotation["picks"]:
        ch = ""
        if rotation["new"]:
            ch = f" New this week: {', '.join(NAMES[t] for t in rotation['new'])}; out: {', '.join(NAMES[t] for t in rotation['out'])}."
        out.append("Sector rotation (top 3 by momentum): " + ", ".join(p["n"] for p in rotation["picks"]) + "." + (ch or " Unchanged from last week."))
    return out


# ---------------------------------------------------------------- what the signals say (rules, not forecasts)
def signals(R, rotation, breadth, vix, curve):
    spy = R.get("SPY", {})
    ten, a200 = spy.get("ten"), spy.get("a200")
    b = breadth
    share = b["sec_up"] / b["sec_n"] if b["sec_n"] else None
    lines = []
    if ten is None:
        return None
    trend = ("healthy", "g", "The S&P 500 is above its 10-month and 200-day averages.") if ten and a200 else \
            ("broken", "r", "The S&P 500 is below its 10-month and 200-day averages.") if not ten and not a200 else \
            ("mixed", "y", f"The S&P 500 is {'above' if ten else 'below'} its 10-month average and {'above' if a200 else 'below'} its 200-day.")
    lines.append({"k": "Trend", "v": trend[0].capitalize(), "tone": trend[1], "why": trend[2] + " This is the rule from your ETF backtest that halved drawdowns."})
    if share is not None:
        tone = "g" if share >= 0.55 else "r" if share < 0.35 else "y"
        lines.append({"k": "Breadth", "v": f"{b['sec_up']} of {b['sec_n']} sectors in uptrends", "tone": tone,
                      "why": "Broad participation makes a rally sturdier; a narrow one leans on a few sectors." })
    if rotation["picks"]:
        lines.append({"k": "Leadership", "v": ", ".join(p["n"] for p in rotation["picks"]), "tone": "",
                      "why": "Top 3 sectors by momentum (average of 3, 6 and 12-month returns): the sector rotation rule."})
    box = [(t, R[t]) for t in ("IWD", "IWB", "IWF", "IWS", "IWR", "IWP", "IWN", "IWM", "IWO") if t in R and R[t].get("r13w") is not None]
    if box:
        t, r = max(box, key=lambda z: z[1]["r13w"])
        lines.append({"k": "Style leader (3 months)", "v": f"{r['n'].replace('US ', '').capitalize()} ({r['r13w']:+.1f}%)", "tone": "", "why": "Which corner of the US style box has the strongest 3-month return."})
    stk, bnd = R.get("SPY", {}).get("r13w"), R.get("IEF", {}).get("r13w")
    if stk is not None and bnd is not None:
        lines.append({"k": "Stocks vs bonds (3 months)", "v": f"Stocks {stk:+.1f}%, Treasuries {bnd:+.1f}%", "tone": "g" if stk > bnd else "y", "why": "Which asset has the stronger recent trend."})
    ctx = []
    if pd.notna(vix):
        ctx.append(f"VIX {vix:.1f} ({'calm' if vix < 15 else 'elevated' if vix >= 25 else 'normal'})")
    cv = curve[0] if isinstance(curve, tuple) else curve
    if cv is not None and pd.notna(cv):
        ctx.append(f"yield curve {'inverted' if cv < 0 else 'positive'} ({cv * 100:+.0f} bp)")
    if ctx:
        lines.append({"k": "Risk gauges", "v": "; ".join(ctx), "tone": "", "why": "Context only: these were not backtested as signals."})
    if trend[0] == "healthy":
        stance = ("Trend healthy and broad: the rules say stay invested." if share is not None and share >= 0.55
                  else "Trend healthy but narrow: the rules say stay invested, with fewer sectors carrying the market.")
    elif trend[0] == "broken":
        stance = "Trend broken: the trend rule says reduce stock exposure (cash or short-term bonds) until the S&P 500 is back above its 10-month average."
    else:
        stance = "Mixed signals: no clear trend call; the 10-month rule decides at month-end."
    if rotation["picks"] and trend[0] != "broken":
        stance += " Sector tilt: " + ", ".join(p["n"] for p in rotation["picks"]) + "."
    return {"stance": stance, "tone": trend[1], "lines": lines}


# ---------------------------------------------------------------- economic data (FRED, official releases)
FRED_SERIES = [  # id, label, how to show it
    ("CPIAUCSL", "CPI inflation", "mm_yy"),
    ("CPILFESL", "Core CPI (excl. food and energy)", "mm_yy"),
    ("PCEPILFE", "Core PCE inflation (the Fed's preferred gauge)", "mm_yy"),
    ("PAYEMS", "Nonfarm payrolls", "jobs"),
    ("UNRATE", "Unemployment rate", "level"),
    ("RSAFS", "Retail sales", "mm"),
    ("A191RL1Q225SBEA", "GDP growth (annualized)", "level"),
    ("ICSA", "Initial jobless claims", "claims"),
]


def fred_history(key, start):
    """Every published version of each series since `start`, so each week shows what was actually released then."""
    import requests
    out = {}
    obs_start = (pd.Timestamp(start) - pd.DateOffset(months=16)).strftime("%Y-%m-%d")
    rt_start = (pd.Timestamp(start) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    for sid, _, _ in FRED_SERIES + [("DFEDTARU", "", ""), ("DFEDTARL", "", "")]:
        try:
            params = {"series_id": sid, "api_key": key, "file_type": "json", "observation_start": obs_start}
            if sid not in ("DFEDTARU", "DFEDTARL"):          # the Fed's target only needs today's version
                params.update({"realtime_start": rt_start, "realtime_end": "9999-12-31"})
            r = requests.get("https://api.stlouisfed.org/fred/series/observations", timeout=60, params=params)
            if r.status_code != 200:
                print(f"  FRED {sid}: HTTP {r.status_code}")
                continue
            df = pd.DataFrame(r.json().get("observations", []))
            if not len(df):
                continue
            df["value"] = pd.to_numeric(df["value"], errors="coerce")
            for c in ("date", "realtime_start"):
                df[c] = pd.to_datetime(df[c])
            df["realtime_end"] = pd.to_datetime(df["realtime_end"].replace("9999-12-31", "2262-01-01"))
            out[sid] = df.dropna(subset=["value"])
            time.sleep(0.5)
        except Exception as e:  # noqa: BLE001
            print(f"  FRED {sid} skipped ({e})")
    return out


def _asof(df, period, when):
    m = df[(df["date"] == period) & (df["realtime_start"] <= when) & (df["realtime_end"] >= when)]
    return float(m["value"].iloc[-1]) if len(m) else None


def econ_for_week(hist, week_end):
    """Official data first released during the week (Monday to the week's last trading day)."""
    end = pd.Timestamp(week_end).normalize()
    start = end - pd.Timedelta(days=end.weekday())
    out = []
    for sid, label, kind in FRED_SERIES:
        df = hist.get(sid)
        if df is None:
            continue
        first = df.groupby("date")["realtime_start"].min()
        released = first[(first >= start) & (first <= end + pd.Timedelta(days=1))]
        dates = sorted(df["date"].unique())
        for period, rel in released.items():
            i = dates.index(period)
            p1 = dates[i - 1] if i >= 1 else None
            p2 = dates[i - 2] if i >= 2 else None
            v, v1 = _asof(df, period, rel), _asof(df, p1, rel) if p1 is not None else None
            v2 = _asof(df, p2, rel) if p2 is not None else None
            per = pd.Timestamp(period)
            plab = (f"Q{(per.month - 1) // 3 + 1} {per.year}" if sid.startswith("A191") else
                    f"week ending {(per + pd.Timedelta(days=0)).strftime('%b %-d')}" if sid == "ICSA" else per.strftime("%b %Y"))
            if v is None:
                continue
            if kind == "mm_yy":
                yy_p = per - pd.DateOffset(years=1)
                vy = _asof(df, yy_p, rel)
                txt = f"{(v / v1 - 1) * 100:+.1f}% month over month" if v1 else ""
                if vy:
                    txt += f", {(v / vy - 1) * 100:+.1f}% year over year"
                if v1 and v2:
                    txt += f" (prior month {(v1 / v2 - 1) * 100:+.1f}%)"
            elif kind == "mm":
                txt = f"{(v / v1 - 1) * 100:+.1f}% month over month" + (f" (prior month {(v1 / v2 - 1) * 100:+.1f}%)" if v1 and v2 else "") if v1 else f"{v:,.0f}"
            elif kind == "jobs":
                txt = f"{(v - v1):+,.0f}K jobs" + (f" (prior month {(v1 - v2):+,.0f}K)" if v1 is not None and v2 is not None else "") if v1 is not None else ""
            elif kind == "claims":
                txt = f"{v / 1000:,.0f}K" + (f" (prior week {v1 / 1000:,.0f}K)" if v1 else "")
            else:
                txt = f"{v:.1f}%" + (f" (prior {v1:.1f}%)" if v1 is not None else "")
            out.append({"d": str(pd.Timestamp(rel).date()), "name": f"{label}, {plab}", "text": txt})
    up, lo = hist.get("DFEDTARU"), hist.get("DFEDTARL")
    if up is not None and lo is not None:
        def lvl(df, d):
            x = df[df["date"] <= d]
            return float(x["value"].iloc[-1]) if len(x) else None
        a, b = lvl(up, start - pd.Timedelta(days=1)), lvl(up, end)
        if a is not None and b is not None and abs(b - a) > 1e-9:
            chg = up[(up["date"] >= start) & (up["date"] <= end) & ((up["value"] - a).abs() > 1e-9)]["date"]
            out.append({"d": str((chg.min() if len(chg) else end).date()), "name": "Federal Reserve", "text":
                        f"{'raised' if b > a else 'cut'} its rate target by {abs(b - a) * 100:.0f} bp to {lvl(lo, end):.2f}–{b:.2f}%"})
    return sorted(out, key=lambda z: z["d"])


# ---------------------------------------------------------------- what moved markets (AI news summary, once a week)
NEWS_FILE = "weekly_news.json"
NEWS_MODEL = "claude-sonnet-5-5"


def news_summary(key, rep, econ):
    """Ask Claude to search the week's financial news and summarize the market-moving events, with sources.
    Only sources that came back from the search are kept; an event without one is dropped."""
    import re
    import requests
    end = pd.Timestamp(rep["week"])
    start = end - pd.Timedelta(days=end.weekday())
    facts = "\n".join("- " + x for x in rep["summary"][:6])
    econ_txt = "\n".join(f"- {e['d']}: {e['name']}: {e['text']}" for e in econ) or "- (none)"
    prompt = f"""You are writing the "What moved markets" section of a weekly market report for the week of {start:%B %-d} to {end:%B %-d, %Y}.

Measured facts for the week (already verified; do not restate them as news):
{facts}

Official economic data released this week:
{econ_txt}

Search reputable financial news (Reuters, AP, CNBC, Bloomberg, WSJ, Financial Times, MarketWatch, Barron's, federalreserve.gov) for what actually happened in markets during this exact week. Then write 3 to 6 events that moved or likely influenced US and global markets: central bank decisions and speeches, economic data surprises, major earnings, policy or geopolitical news, big company news.

Rules:
- Only events from {start:%B %-d} to {end:%B %-d, %Y}. Skip anything you cannot confirm happened that week.
- Say what happened, plainly. Only say it moved markets if a source says so; never invent causes or numbers.
- No predictions and no investment advice.
- Each event needs at least one source URL from your search results.

Reply with ONLY this JSON, no other text:
{{"events": [{{"title": "short headline", "text": "one or two plain-English sentences", "sources": ["https://..."]}}]}}"""
    r = requests.post("https://api.anthropic.com/v1/messages", timeout=300, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": NEWS_MODEL, "max_tokens": 3000, "messages": [{"role": "user", "content": prompt}],
              "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 6}]})
    if r.status_code != 200:
        print(f"  News summary: API error {r.status_code}: {r.text[:200]}")
        return None
    content = r.json().get("content", [])
    seen = {}
    for blk in content:
        if blk.get("type") == "web_search_tool_result" and isinstance(blk.get("content"), list):
            for res in blk["content"]:
                if res.get("url"):
                    seen[res["url"]] = res.get("title") or res["url"]
    text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        print("  News summary: no JSON in the reply")
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        print("  News summary: could not read the reply")
        return None
    events = []
    for e in data.get("events", [])[:6]:
        src = [{"url": u, "title": seen[u]} for u in e.get("sources", []) if u in seen][:3]
        if src and e.get("title") and e.get("text"):
            events.append({"title": str(e["title"])[:120], "text": str(e["text"])[:400], "sources": src})
    if not events:
        print("  News summary: no events with verifiable sources")
        return None
    return {"events": events, "model": NEWS_MODEL, "made": str(pd.Timestamp.now(tz="America/New_York").date())}


def build_reports(close, weeks=WEEKS, today=None):
    c = prepare(close)
    ends = week_ends(c.index, today)
    first = max(1, len(ends) - weeks)
    reps = [report(c, ends, i) for i in range(first, len(ends))]
    return reps[::-1], str(c.index[-1].date())


def build(out="weekly.html", js="weekly_latest.json", close=None, today=None):
    if close is None:
        print("Downloading ETFs and market gauges...")
        close = download()
    reports, asof = build_reports(close, today=today)
    fred_key = os.environ.get("FRED_API_KEY", "").strip()
    if fred_key and reports:
        print("Downloading economic releases from FRED...")
        try:
            hist = fred_history(fred_key, reports[-1]["week"])
            for rep in reports:
                rep["econ"] = econ_for_week(hist, rep["week"])
        except Exception as e:  # noqa: BLE001
            print(f"  Economic data skipped ({e})")
    news = {}
    if os.path.exists(NEWS_FILE):
        try:
            with open(NEWS_FILE) as fh:
                news = json.load(fh)
        except Exception:  # noqa: BLE001
            news = {}
    ai_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if ai_key and reports and reports[0]["week"] not in news:
        print(f"Writing the news summary for the week ending {reports[0]['week']}...")
        try:
            n = news_summary(ai_key, reports[0], reports[0].get("econ", []))
            if n:
                news[reports[0]["week"]] = n
                with open(NEWS_FILE, "w") as fh:
                    json.dump(news, fh, indent=1)
                print(f"  {len(n['events'])} events saved to {NEWS_FILE}")
        except Exception as e:  # noqa: BLE001
            print(f"  News summary skipped ({e})")
    for rep in reports:
        rep["news"] = news.get(rep["week"])
    payload = {"asof": asof, "reports": reports, "groups": GROUPS, "box": STYLE_BOX}
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(PAGE.replace("__DATA__", json.dumps(payload, default=str).replace("</", "<\\/")))
    with open(js, "w") as fh:
        json.dump(reports[0] if reports else {}, fh, default=str)
    if reports:
        print(f"Weekly report for the week ending {reports[0]['week']} ({len(reports)} weeks in the archive).")
        for line in reports[0]["summary"]:
            print("  -", line)
    print(f"Saved: {os.path.abspath(out)}")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Weekly Market Report</title>
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="#0b1020">
<style>
:root{
  --bg:#f5f6f8; --panel:#ffffff; --ink:#111827; --muted:#6b7280; --faint:#9ca3af; --line:#e5e7eb; --soft:#f3f4f6;
  --up:#047857; --up-bg:#e7f6ef; --dn:#b91c1c; --dn-bg:#fdeeee; --warn:#92400e; --warn-bg:#fdf3e1;
  --accent:#0f766e; --accent-soft:#e6f4f2; --accent-ink:#fff; --bar-up:#10b981; --bar-dn:#ef4444;
  --shadow:0 1px 2px rgba(16,24,40,.04),0 1px 3px rgba(16,24,40,.06);
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --warn:#fbbf24; --warn-bg:#33270e;
  --accent:#2dd4bf; --accent-soft:#0f2a29; --accent-ink:#0b0f19; --bar-up:#34d399; --bar-dn:#f87171; --shadow:none;
}}
:root[data-theme="dark"]{
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --warn:#fbbf24; --warn-bg:#33270e;
  --accent:#2dd4bf; --accent-soft:#0f2a29; --accent-ink:#0b0f19; --bar-up:#34d399; --bar-dn:#f87171; --shadow:none;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased;overflow-x:clip}
.wrap{max-width:1100px;margin:0 auto;padding:22px 16px 56px}
.num{font-variant-numeric:tabular-nums}
.switch{display:inline-flex;flex-wrap:wrap;background:var(--soft);border:1px solid var(--line);border-radius:99px;padding:3px;margin-bottom:16px;max-width:100%}
.switch a{padding:6px 14px;border-radius:99px;font-weight:600;font-size:13px;color:var(--muted);text-decoration:none}
.switch a.on{background:var(--accent);color:var(--accent-ink)}
@media (max-width:420px){.switch a{padding:6px 9px;font-size:12.5px}}
.switch a:not(.on):hover{color:var(--ink)}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:12px 16px;flex-wrap:wrap;margin-bottom:18px}
h1{font-size:26px;line-height:1.15;margin:0;letter-spacing:-.02em}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
.ctl{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
select,.iconbtn{background:var(--panel);border:1px solid var(--line);color:var(--ink);border-radius:8px;padding:7px 10px;font:inherit;font-size:13px}
.iconbtn{color:var(--muted);cursor:pointer}
.card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px 20px;box-shadow:var(--shadow);margin-bottom:16px;min-width:0}
.card h2{font-size:16px;margin:0 0 2px;letter-spacing:-.01em}
.card .note{color:var(--muted);font-size:13px;margin:0 0 12px}
.brief{border-left:4px solid var(--accent)}
.brief ol{margin:8px 0 0;padding-left:20px;display:grid;gap:8px}
.brief li{font-size:15px;line-height:1.55}
.brief li::marker{color:var(--accent);font-weight:700}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.two>.card{margin-bottom:0}
.rowgap{margin-bottom:16px}
ul.items{list-style:none;margin:0;padding:0;display:grid;gap:10px}
ul.items li{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:2px 10px;align-items:baseline}
.tk{font-weight:700;font-size:13px;min-width:44px}
.nm{font-size:14px}
.why{grid-column:2/4;color:var(--muted);font-size:12.5px}
.chg{font-size:13px;font-weight:600;text-align:right}
.good{color:var(--up)} .bad{color:var(--dn)} .meh{color:var(--faint)}
.empty{color:var(--muted);font-size:13px;padding:6px 0}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:1px}
.dot.g{background:var(--up)} .dot.r{background:var(--dn)}
.gauges{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.gauge{background:var(--soft);border-radius:12px;padding:11px 13px}
.gauge span{display:block;font-size:12px;color:var(--muted)}
.gauge b{font-size:20px;letter-spacing:-.01em}
.gauge i{font-style:normal;font-size:12.5px;font-weight:600;margin-left:6px}
.bars{display:grid;gap:14px}
.bgrp h3{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);margin:0 0 4px;font-weight:650}
.brow{display:grid;grid-template-columns:minmax(0,190px) minmax(0,1fr) 62px;align-items:center;gap:10px;padding:3px 4px;border-radius:6px;font-size:13px}
.brow:hover{background:var(--soft)}
.brow .lb{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--muted)}
.brow .lb b{color:var(--ink);font-weight:600;margin-right:6px}
.track{position:relative;height:14px}
.track::before{content:"";position:absolute;left:50%;top:-3px;bottom:-3px;border-left:1px solid var(--line)}
.bar{position:absolute;top:3px;height:8px}
.bar.u{left:50%;background:var(--bar-up);border-radius:0 4px 4px 0}
.bar.d{right:50%;background:var(--bar-dn);border-radius:4px 0 0 4px}
.brow .v{text-align:right;font-weight:600}
.picks{display:flex;flex-wrap:wrap;gap:8px}
.pick{background:var(--accent-soft);color:var(--ink);border-radius:10px;padding:8px 12px;font-size:13px}
.pick b{color:var(--accent);margin-right:6px}
.tag{font-size:11px;font-weight:650;border-radius:99px;padding:1px 7px;margin-left:6px}
.tag.new{background:var(--up-bg);color:var(--up)}
.tw{overflow-x:auto;max-width:100%}
table{width:100%;border-collapse:collapse;font-size:13px}
th{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--faint);font-weight:650;text-align:right;padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap;cursor:pointer;user-select:none}
th:first-child,td:first-child{text-align:left}
td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
tr.gh td{background:var(--soft);font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);font-weight:650}
td .sm{color:var(--muted);font-size:12px;margin-left:6px}
.pill{font-size:11.5px;font-weight:650;border-radius:99px;padding:1px 8px}
.pill.g{background:var(--up-bg);color:var(--up)} .pill.r{background:var(--dn-bg);color:var(--dn)}
ul.news,ul.econ,ul.sigs{list-style:none;margin:0;padding:0;display:grid;gap:12px}
ul.news li b{font-size:14.5px}
ul.news li p{margin:2px 0 3px;font-size:14px;line-height:1.55}
.src{font-size:12px}
.src a{color:var(--accent);text-decoration:none}
.src a:hover{text-decoration:underline}
ul.econ{gap:8px}
ul.econ li{display:grid;grid-template-columns:88px minmax(0,1fr);gap:10px;font-size:14px;line-height:1.5}
.ed{color:var(--muted);font-size:12.5px;padding-top:1px}
.sig{border-left:4px solid var(--line)}
.sig.g{border-left-color:var(--up)} .sig.r{border-left-color:var(--dn)} .sig.y{border-left-color:var(--warn)}
.stance{font-size:15.5px;font-weight:600;line-height:1.5;margin:4px 0 14px}
ul.sigs{gap:10px}
ul.sigs li{display:grid;grid-template-columns:minmax(0,170px) minmax(0,1fr);gap:2px 12px;font-size:14px}
.sk{color:var(--muted);font-size:13px}
.sv{font-weight:600}
.sv.g{color:var(--up)} .sv.r{color:var(--dn)} .sv.y{color:var(--warn)}
.sw{grid-column:2;color:var(--muted);font-size:12.5px}
.sbhead{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap}
.seg{display:inline-flex;background:var(--soft);border:1px solid var(--line);border-radius:99px;padding:3px}
.seg button{border:0;background:transparent;color:var(--muted);font:inherit;font-size:12.5px;font-weight:600;padding:4px 11px;border-radius:99px;cursor:pointer}
.seg button.on{background:var(--accent);color:var(--accent-ink)}
.boxes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:6px}
.sbox h3{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);margin:0 0 6px;font-weight:650}
.grid{display:grid;grid-template-columns:minmax(0,92px) repeat(3,minmax(0,1fr));gap:4px}
.ch{font-size:11.5px;color:var(--muted);text-align:center;font-weight:600;padding-bottom:2px}
.rh{font-size:12.5px;color:var(--muted);display:flex;align-items:center;line-height:1.2}
.bx{border-radius:8px;padding:8px 6px;text-align:center;min-height:52px;display:flex;flex-direction:column;justify-content:center;gap:1px;border:1px solid var(--line)}
.bx b{font-size:14px;color:var(--ink)}
.bx span{font-size:11px;color:var(--muted)}
.bx i{font-style:normal;font-size:10px}
.bx.empty{background:transparent;border:1px dashed var(--line)}
.foot{color:var(--muted);font-size:12.5px;line-height:1.6;margin-top:8px}
@media (max-width:760px){ul.sigs li{grid-template-columns:minmax(0,1fr)}.sw{grid-column:1}ul.econ li{grid-template-columns:minmax(0,1fr);gap:0}.boxes{grid-template-columns:minmax(0,1fr)}.two{grid-template-columns:minmax(0,1fr)}.gauges{grid-template-columns:repeat(2,minmax(0,1fr))}.brow{grid-template-columns:minmax(0,120px) minmax(0,1fr) 54px}.brow .lb span{display:none}h1{font-size:22px}.card{padding:16px}}
</style>
</head>
<body>
<div class="wrap">
  <nav class="switch"><a href="index.html">Technical</a><a href="fundamentals.html">Fundamental</a><a href="watchlist.html">Watchlist</a><a class="on" href="#">Weekly</a></nav>
  <header>
    <div><h1>Weekly Market Report</h1><div class="sub" id="sub"></div></div>
    <div class="ctl"><select id="wk" aria-label="Choose a week"></select><button class="iconbtn" id="theme" title="Toggle light/dark">◐ Theme</button></div>
  </header>
  <div id="body"></div>
  <p class="foot">"What moved markets" is written once a week by AI (Claude) from news searches and keeps only events with a source link; it can still be wrong, so check the links. How this works: "Gaining strength" and "On the way out" use the trend rules from the ETF backtest: price crossing its 200-day or 10-month average, or moving in or out of the top quarter by momentum score (average of 3, 6 and 12-month returns). One-week moves are shown separately because on their own they're mostly noise. The summary is written by fixed rules from the numbers, not by hand. Data from Yahoo Finance; ETFs stand in for each asset class. Not investment advice.</p>
</div>
<script>
{
const D = __DATA__;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const n = v => v == null || isNaN(v) ? null : +v;
const sgn = (v, d=1) => n(v)==null ? "—" : (v>0?"+":"") + Number(v).toFixed(d);
const cls = v => n(v)==null ? "meh" : v > 0 ? "good" : v < 0 ? "bad" : "meh";
const day = s => new Date(s + "T12:00:00").toLocaleDateString("en-US", {weekday:"short", month:"short", day:"numeric", year:"numeric"});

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

if (!D.reports.length) { $("body").innerHTML = `<div class="card empty">No completed weeks yet.</div>`; }
$("wk").innerHTML = D.reports.map((r, i) => `<option value="${i}">Week ending ${esc(day(r.week))}${i===0?" (latest)":""}</option>`).join("");
$("wk").onchange = () => draw(+$("wk").value);

const item = (z, showWhy) => `<li><span class="tk">${esc(z.s || z.t)}</span><span class="nm">${esc(z.n)}</span><span class="chg num ${cls(z.r1w)}">${sgn(z.r1w)}%</span>${showWhy ? `<span class="why">${esc(z.why.join("; "))}</span>` : ""}</li>`;
const list = (arr, showWhy, none) => arr.length ? `<ul class="items">${arr.map(z => item(z, showWhy)).join("")}</ul>` : `<div class="empty">${none}</div>`;
const lead = (arr, none) => arr.length ? `<ul class="items">${arr.map(r => `<li><span class="tk">${esc(r.s || r.t)}</span><span class="nm">${esc(r.n)}</span><span class="chg num ${cls(r.r12m)}" title="12-month return">${sgn(r.r12m)}%</span><span class="why">#${r.rank} by momentum · 3-month ${sgn(r.r13w)}%</span></li>`).join("")}</ul>` : `<div class="empty">${none}</div>`;

function bars(rows){
  const max = Math.max(1, ...rows.map(r => Math.abs(n(r.r1w) || 0)));
  return `<div class="bars">${D.groups.map(g => {
    const rs = rows.filter(r => r.g === g && n(r.r1w) != null).sort((a, b) => b.r1w - a.r1w);
    if (!rs.length) return "";
    return `<div class="bgrp"><h3>${esc(g)}</h3>${rs.map(r => {
      const w = Math.abs(r.r1w) / max * 50;
      return `<div class="brow" title="${esc(r.n)}: ${sgn(r.r1w,2)}% this week">
        <div class="lb"><b>${esc(r.s || r.t)}</b><span>${esc(r.n)}</span></div>
        <div class="track"><div class="bar ${r.r1w >= 0 ? "u" : "d"}" style="width:${w.toFixed(2)}%"></div></div>
        <div class="v num ${cls(r.r1w)}">${sgn(r.r1w)}%</div></div>`; }).join("")}</div>`;
  }).join("")}</div>`;
}

const host = u => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch(e) { return "source"; } };
let boxP = "r1w";
function styleBoxes(rows){
  const by = Object.fromEntries(rows.map(r => [r.t, r]));
  const vals = Object.values(D.box).flatMap(g => g.flatMap(([, ts]) => ts)).filter(t => t && by[t] && n(by[t][boxP]) != null).map(t => Math.abs(by[t][boxP]));
  const max = Math.max(1, ...vals);
  const cell = t => {
    if (!t) return `<div class="bx empty"></div>`;
    const r = by[t]; const v = r ? n(r[boxP]) : null;
    const a = v == null ? 0 : Math.min(1, Math.abs(v) / max);
    const bg = v == null ? "var(--soft)" : `color-mix(in srgb, ${v >= 0 ? "var(--bar-up)" : "var(--bar-dn)"} ${Math.round(8 + a * 42)}%, var(--panel))`;
    const tr = r && r.a200 != null ? (r.a200 ? "▲" : "▼") : "";
    return `<div class="bx" style="background:${bg}" title="${esc(r ? r.n : t)}: ${sgn(v)}%${r && r.a200 != null ? (r.a200 ? " · above" : " · below") + " its 200-day" : ""}"><b class="num">${sgn(v)}%</b><span>${esc(t)} <i>${tr}</i></span></div>`;
  };
  return Object.entries(D.box).map(([name, grid]) => `<div class="sbox"><h3>${esc(name)}</h3>
    <div class="grid"><div></div><div class="ch">Value</div><div class="ch">Blend</div><div class="ch">Growth</div>
    ${grid.map(([lab, ts]) => `<div class="rh">${esc(lab)}</div>${ts.map(cell).join("")}`).join("")}</div></div>`).join("");
}
let sortK = null, sortDir = -1;
function table(rows){
  const cols = [["r1w","1 week"],["r4w","1 month"],["r13w","3 months"],["r12m","12 months"],["rank","Momentum rank"],["a200","200-day"],["ten","10-month"]];
  const trend = (v, x) => v == null ? `<span class="meh">—</span>` : `<span class="pill ${v?"g":"r"}">${v?"Above":"Below"}${x?" · new":""}</span>`;
  const body = rs => rs.map(r => `<tr><td><b>${esc(r.s || r.t)}</b><span class="sm">${esc(r.n)}</span></td>
      ${["r1w","r4w","r13w","r12m"].map(k => `<td class="num ${cls(r[k])}">${sgn(r[k])}%</td>`).join("")}
      <td class="num">${r.rank ?? "—"}${r.rank && r.prank && r.rank !== r.prank ? `<span class="sm ${r.rank < r.prank ? "good" : "bad"}">${r.rank < r.prank ? "▲" : "▼"}${Math.abs(r.prank - r.rank)}</span>` : ""}</td>
      <td>${trend(r.a200, r.x200)}</td><td>${trend(r.ten, r.xten)}</td></tr>`).join("");
  let inner;
  if (sortK) {
    const v = r => { const x = r[sortK]; return x == null ? null : typeof x === "boolean" ? +x : sortK === "rank" ? -x : x; };
    inner = body([...rows].sort((a, b) => { const A = v(a), B = v(b); if (A == null) return 1; if (B == null) return -1; return sortDir < 0 ? B - A : A - B; }));
  } else {
    inner = D.groups.map(g => { const rs = rows.filter(r => r.g === g); return rs.length ? `<tr class="gh"><td colspan="8">${esc(g)}</td></tr>` + body(rs) : ""; }).join("");
  }
  return `<div class="tw"><table class="num"><thead><tr><th data-k="">Asset</th>${cols.map(([k,h]) => `<th data-k="${k}">${h}${sortK===k?(sortDir<0?" ▼":" ▲"):""}</th>`).join("")}</tr></thead><tbody>${inner}</tbody></table></div>`;
}

let cur = 0;
function draw(i){
  cur = i;
  const R = D.reports[i]; if (!R) return;
  $("sub").textContent = `Week ending ${day(R.week)} · compared with ${day(R.prev)} · prices through ${D.asof}`;
  const b = R.breadth;
  $("body").innerHTML = `
  <section class="card brief"><h2>The week in brief</h2><ol>${R.summary.map(s => `<li>${esc(s)}</li>`).join("")}</ol></section>
  ${R.news && R.news.events ? `<section class="card"><h2>What moved markets</h2><p class="note">Major events of the week from financial news, summarized by AI (Claude) with sources. Check the links before relying on any of it.</p>
    <ul class="news">${R.news.events.map(e => `<li><b>${esc(e.title)}</b><p>${esc(e.text)}</p><span class="src">${e.sources.map(x => `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(host(x.url))}</a>`).join(" · ")}</span></li>`).join("")}</ul></section>` : ""}
  ${R.econ ? `<section class="card"><h2>Economic data released this week</h2><p class="note">Official numbers as first reported (source: FRED, Federal Reserve Bank of St. Louis).</p>
    ${R.econ.length ? `<ul class="econ">${R.econ.map(e => `<li><span class="ed num">${esc(day(e.d).split(",").slice(0,2).join(","))}</span><span><b>${esc(e.name)}:</b> ${esc(e.text)}</span></li>`).join("")}</ul>` : `<div class="empty">No major releases this week.</div>`}</section>` : ""}
  ${R.signals ? `<section class="card sig ${R.signals.tone}"><h2>What the signals say</h2><p class="note">Rules from your backtests, not forecasts. Not investment advice.</p>
    <p class="stance">${esc(R.signals.stance)}</p>
    <ul class="sigs">${R.signals.lines.map(l => `<li><span class="sk">${esc(l.k)}</span><span class="sv ${l.tone}">${esc(l.v)}</span><span class="sw">${esc(l.why)}</span></li>`).join("")}</ul></section>` : ""}
  <section class="card"><div class="sbhead"><div><h2>Size, style and geography</h2><p class="note">Returns for each box. Shading shows how strong the move was; ▲ means above its 200-day average, ▼ below.</p></div>
    <div class="seg" role="group" aria-label="Period">${[["r1w","1W"],["r4w","1M"],["r13w","3M"],["r12m","12M"]].map(([k,l]) => `<button data-p="${k}" class="${k===boxP?"on":""}">${l}</button>`).join("")}</div></div>
    <div class="boxes" id="boxes">${styleBoxes(R.rows)}</div></section>
  <div class="two rowgap">
    <section class="card"><h2><span class="dot g"></span>Gaining strength</h2><p class="note">Crossed above a trend line or moved into the top ${R.topn} by momentum.</p>${list(R.gaining, true, "Nothing turned up this week.")}</section>
    <section class="card"><h2><span class="dot r"></span>On the way out</h2><p class="note">Fell below a trend line or dropped out of the top ${R.topn}.</p>${list(R.losing, true, "Nothing broke down this week.")}</section>
  </div>
  <div class="two rowgap">
    <section class="card"><h2>Leaders</h2><p class="note">Highest momentum scores among assets above both trend lines.</p>${lead(R.leaders, "No asset is above both trend lines.")}</section>
    <section class="card"><h2>Laggards</h2><p class="note">Lowest momentum scores among assets below both trend lines.</p>${lead(R.laggards, "No asset is below both trend lines.")}</section>
  </div>
  <section class="card"><h2>Rates and risk gauges</h2><p class="note">Change from the previous week's close.</p>
    <div class="gauges">${R.macro.map(m => `<div class="gauge"><span>${esc(m.k)}</span><b class="num">${esc(m.v)}</b><i class="num" style="color:var(--muted)">${m.ch>0?"+":""}${m.ch}${m.u==="%"?"%":" "+m.u}</i></div>`).join("")}</div></section>
  <section class="card"><h2>Sector rotation picks</h2><p class="note">Top 3 sectors by momentum score, the rule from the ETF backtest. ${b.sec_up} of ${b.sec_n} sectors are above their 200-day.</p>
    <div class="picks">${R.rotation.picks.map(p => `<div class="pick"><b>${esc(p.t)}</b>${esc(p.n)}${R.rotation.new.includes(p.t) ? `<span class="tag new">New</span>` : ""}</div>`).join("")}</div>
    ${R.rotation.out.length ? `<p class="note" style="margin:10px 0 0">Dropped out: ${R.rotation.out.map(esc).join(", ")}</p>` : ""}</section>
  <section class="card"><h2>This week's moves by asset class</h2><p class="note">Price change from the previous Friday. Biggest gain: ${esc(R.movers.up[0] ? R.movers.up[0].n : "—")}; biggest drop: ${esc(R.movers.down[0] ? R.movers.down[0].n : "—")}. A single week says little about what comes next.</p>${bars(R.rows)}</section>
  <section class="card"><h2>Every asset</h2><p class="note">Tap a column to sort; tap "Asset" to regroup. "new" means it crossed this week.</p><div id="tbl">${table(R.rows)}</div></section>`;
  bindSort();
  document.querySelectorAll(".seg button").forEach(b => b.onclick = () => {
    boxP = b.dataset.p; document.querySelectorAll(".seg button").forEach(x => x.classList.toggle("on", x === b));
    $("boxes").innerHTML = styleBoxes(D.reports[cur].rows);
  });
}
function bindSort(){
  document.querySelectorAll("#tbl th").forEach(th => th.onclick = () => {
    const k = th.dataset.k || null;
    if (k && sortK === k) sortDir = -sortDir; else { sortK = k; sortDir = -1; }
    $("tbl").innerHTML = table(D.reports[cur].rows); bindSort();
  });
}
draw(0);
}
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
