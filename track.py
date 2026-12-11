"""
Live track record for the insider-buying list
---------------------------------------------
Once a month (the first daily run of each month) the current Suggested buys / Insider buys
list is saved to track_record.json with its date and rule. Nothing is ever changed afterward,
so this is a true out-of-sample test: results the rule has never seen.

Every run then scores each month's basket: equal amounts in each pick, bought at that day's
close, against the equal-weight S&P 500 (RSP, the closest match to the backtest's "average
stock") and the S&P 500 (SPY). Total returns (dividends and splits included). Results lock in
at about 3 months (63 trading days) and 6 months (126 trading days); before that they show "so far".

Run after insiders.py and before watchlist.py:
    %run track.py
Writes: track_record.json (the saved lists, kept in the repository) and track_scores.json.
"""

import json
import os

import pandas as pd

import watchlist as W

RECORD = "track_record.json"
SCORES = "track_scores.json"
HORIZONS = {"3M": 63, "6M": 126}
BENCH = "RSP"


def load(path, default):
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return default


def snapshot(today, tech="technical_latest.json", fund="fundamentals_latest.json",
             ins="insiders_latest.json", bt="fundamentals_backtest.json", record=RECORD):
    """Save this month's list if it hasn't been saved yet. Returns True if a new month was added."""
    rec = load(record, {"snapshots": []})
    month = today[:7]
    if any(s["month"] == month for s in rec["snapshots"]):
        return False
    if not (os.path.exists(tech) and os.path.exists(ins)):
        print("Track record: no insider or technical data yet; nothing saved.")
        return False
    T, Fd = load(tech, {}), load(fund, {"companies": {}})
    ins_live = load(ins, None)
    if not ins_live or not ins_live.get("complete", True):
        print("Track record: insider data still catching up; will save this month's list on a later run.")
        return False
    ins_bt = (load(bt, {}) or {}).get("insider")
    picks, rule = W.suggested(T, Fd, ins_live, ins_bt)
    dec = (ins_bt or {}).get("decision") or {}
    gate = ((ins_bt or {}).get("hold") or {}).get("gate") or {}
    on_hold = bool(gate.get("use") and (T.get("market") or {}).get("ten") is False)
    rec["snapshots"].append({"month": month, "date": T.get("asof") or today, "rule": rule,
                             "suggested": bool(dec.get("proven")), "on_hold": on_hold,
                             "picks": [{"t": p["t"], "insiders": p["ins"]["insiders"], "total": p["ins"]["total"]} for p in picks]})
    with open(record, "w") as fh:
        json.dump(rec, fh, indent=1)
    print(f"Track record: saved {len(picks)} picks for {month}.")
    return True


def score(record=RECORD, out=SCORES, prices=None):
    rec = load(record, {"snapshots": []})
    snaps = rec["snapshots"]
    if not snaps:
        with open(out, "w") as fh:
            json.dump({"months": [], "summary": None}, fh)
        return None
    if prices is None:
        import yfinance as yf
        tick = sorted({p["t"] for s in snaps for p in s["picks"]} | {BENCH, "SPY"})
        start = (pd.Timestamp(min(s["date"] for s in snaps)) - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
        data = yf.download(tick, start=start, auto_adjust=True, progress=False, threads=True, group_by="column")
        prices = data["Close"] if "Close" in data else data
    px = prices.sort_index().ffill(limit=5)
    days = px[BENCH].dropna().index
    rows = []
    for s in snaps:
        after = days[days >= pd.Timestamp(s["date"])]
        if not len(after):
            continue
        i0 = days.get_loc(after[0])
        res = {"month": s["month"], "date": s["date"], "n": len(s["picks"]), "suggested": s["suggested"],
               "picks": [p["t"] for p in s["picks"]]}
        for h, k in HORIZONS.items():
            i1 = min(i0 + k, len(days) - 1)
            done = i0 + k <= len(days) - 1
            d0, d1 = days[i0], days[i1]
            r = lambda t: (px.at[d1, t] / px.at[d0, t] - 1) if t in px and pd.notna(px.at[d0, t]) and pd.notna(px.at[d1, t]) else None
            rets = [x for x in (r(p["t"]) for p in s["picks"]) if x is not None]
            basket = sum(rets) / len(rets) if rets else None
            b, spy = r(BENCH), r("SPY")
            res[h] = {"done": done, "days": i1 - i0, "basket": _p(basket), "bench": _p(b), "spy": _p(spy),
                      "excess": _p(basket - b) if basket is not None and b is not None else None}
        rows.append(res)
    summary = {}
    for h in HORIZONS:
        closed = [r[h] for r in rows if r[h]["done"] and r[h]["excess"] is not None]
        if closed:
            summary[h] = {"months": len(closed), "avg_excess": round(sum(c["excess"] for c in closed) / len(closed), 2),
                          "beat": sum(c["excess"] > 0 for c in closed),
                          "avg_basket": round(sum(c["basket"] for c in closed) / len(closed), 2)}
    payload = {"since": snaps[0]["month"], "months": rows[::-1], "summary": summary, "bench": BENCH,
               "empty_months": sum(1 for s in snaps if not s["picks"])}
    with open(out, "w") as fh:
        json.dump(payload, fh)
    print(f"Track record: {len(rows)} months tracked; closed 3-month results: {summary.get('3M')}")
    return payload


def _p(v):
    return None if v is None or pd.isna(v) else round(float(v) * 100, 2)


def main():
    today = str(pd.Timestamp.now(tz="America/New_York").date())
    snapshot(today)
    score()


if __name__ == "__main__":
    main()
