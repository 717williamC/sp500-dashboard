"""Independent reconstruction from archive labels. Run from the repository root."""
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import pandas as pd

from .replay import check
from .study import hac
from .timebase import verified, research_split

# Diagnostic, retrospective candidate links only. Never feed into historical decisions.
LINKS = dict(JEC="J", TMK="GL", HCP="PEAK", SYMC="NLOK", BHGE="BKR",
             FII="FHI")


def lag_se(series, days, bandwidth):
    """Independent autocovariance sum on a session grid. Empty dates have zero score."""
    u = (series - series.mean()).reindex(days, fill_value=0).to_numpy()
    ss = u @ u
    for lag in range(1, bandwidth + 1):
        ss += 2 * (1 - lag / (bandwidth + 1)) * (u[:-lag] @ u[lag:])
    return np.sqrt(ss) / len(series)


def sensitivity(pick, observed, missing, lo=-1., hi=1.):
    """Hold picks fixed. Stress the equally weighted reference only."""
    if missing < 0 or lo < -1 or hi < lo or observed.isna().any():
        raise ValueError("Invalid stress inputs")
    return tuple(pick - (observed.sum() + missing * r) / (len(observed) + missing)
                 for r in (hi, lo))


def reconstruct(prices, lists, dates, links):
    days = prices.index
    stats, counts, exceptions = [], [], []
    for day in dates:
        symbols = lists.asof(day).split(",")
        keys = [links.get(s, s) for s in symbols]
        if len(keys) != len(set(keys)):
            raise ValueError(f"Duplicate ID at {day}")
        files = [k for k in keys if k in prices]
        i = days.get_loc(day)
        window = prices.iloc[i-252:i+1][files]
        current = window.iloc[-1].dropna()
        good = window.dropna(axis=1)
        mom = good.iloc[-22] / good.iloc[0] - 1
        picks = mom.index[mom.rank() >= 1 + .8 * (len(mom) - 1)]
        entry = prices.iloc[i+1]
        mature = i+64 < len(prices)
        returns = prices.iloc[i+64] / entry - 1 if mature else entry * np.nan
        universe = returns[good.columns]
        selected = returns[picks]
        counts.append(dict(day=day, members=len(keys), mapped=len(files), priced=len(current),
                           eligible=len(mom), eligible_entries=entry[mom.index].count(),
                           eligible_resolved=universe.count(),
                           eligible_unresolved=universe.isna().sum() if mature else 0,
                           selected=len(picks), entries=entry[picks].count(), resolved=selected.count(),
                           zero=selected.eq(0).sum(), total_loss=selected.eq(-1).sum(),
                           unresolved=selected.isna().sum() if mature else 0,
                           no_entry=entry[picks].isna().sum(), pending=0 if mature else len(picks)))
        if not links:
            for k in keys:
                state = ("unmapped" if k not in prices else "unpriced" if k not in current
                         else "ineligible" if k not in mom else "pending" if not mature
                         else "unresolved" if pd.isna(returns[k]) else None)
                if state:
                    exceptions.append((day, k, state, k in picks))
        if not mature:
            continue
        picked = selected.mean(skipna=False)
        known = universe.dropna()
        gaps = len(universe) - len(known)
        low, high = sensitivity(picked, known, gaps)
        wide_low, wide_high = sensitivity(picked, known, gaps + len(keys) - len(files))
        stats.append(dict(day=day, entry=days[i+1], exit=days[i+64], n=len(picks),
                          eligible=len(mom), gaps=gaps, pick=picked,
                          ew=universe.mean(skipna=False), SPY=returns.SPY, RSP=returns.RSP,
                          observed_only=picked-known.mean(), low=low, high=high,
                          unmatched_low=wide_low, unmatched_high=wide_high))
    totals = pd.DataFrame(counts).set_index("day")
    return pd.DataFrame(stats).set_index("day"), totals.groupby(totals.index.year).sum(), exceptions


def run(source, archive, output):
    check(source, "36326709d46d6cd25834de5df457b16f5f96fad3a06b9beac28f7b88aa0b0d54")
    check(archive, "072d36a18e3e2f675e7775fcd4ff1af6508a439dc7c39d73ce3be2b432f0f356")
    dest = Path(output)
    dest.mkdir(exist_ok=True)
    lists = pd.read_csv(source, index_col=0, parse_dates=True).tickers
    with ZipFile(archive) as z:
        def read(name):
            with z.open(name + ".csv") as f:
                x = pd.read_csv(f, index_col=0, parse_dates=True, usecols=["Date", "Adj Close"])
            return x["Adj Close"].loc["2010":"2020-04-01"]
        data = {b: read("etfs/" + b).dropna() for b in ("SPY", "RSP")}
        days = verified(data["SPY"].index)
        pd.testing.assert_index_equal(days, data["RSP"].index)
        dates = days[(days.month != np.roll(days.month, -1)) & (days.year >= 2012)][:-1]
        names = set.union(*(set(lists.asof(d).split(",")) for d in dates))
        for k in sorted(names | set(LINKS.values())):
            if f"stocks/{k}.csv" in z.NameToInfo:
                data[k] = read("stocks/" + k)
    prices = pd.DataFrame(data, index=days)
    prices = prices.where(prices.gt(0) & np.isfinite(prices))
    base, annual, exc = reconstruct(prices, lists, dates, {})
    original = pd.read_csv("phase1/coverage.csv", index_col=0)
    for year, n in original.distinct_symbols.items():
        symbols = set.union(*(set(lists.asof(d).split(",")) for d in dates if d.year == year))
        if len(symbols) != n:
            raise ValueError("Distinct symbol mismatch")
    annual.index = annual.index.astype("int64")
    pd.testing.assert_frame_equal(annual, original.drop(columns="distinct_symbols"))
    ledger = pd.read_csv("phase1/exceptions.csv", parse_dates=["day"])
    pd.testing.assert_frame_equal(pd.DataFrame(exc, columns=ledger.columns).sort_values(
        ["day", "symbol"]).reset_index(drop=True), ledger)
    complete = base.dropna(subset=["ew"])
    stored = pd.read_csv("phase1/dates.csv", index_col=0, parse_dates=True)
    pd.testing.assert_index_equal(complete.index, stored.index)
    for col in ["pick", "ew", "SPY", "RSP", "n"]:
        np.testing.assert_allclose(complete[col], stored[col], atol=1e-10, rtol=0)
    split = research_split(days, 63)
    for day, row in complete.iterrows():
        expected = ("train" if row.exit < pd.Timestamp("2019-01-01") else "validation"
                    if len(days[(days >= "2019-01-01") & (days < day)]) >= 63 else "purged")
        if split[day] != expected or stored.at[day, "split"] != expected:
            raise ValueError("Split mismatch")
    for b in ["ew", "SPY", "RSP"]:
        x = complete.pick - complete[b]
        se = lag_se(x, days, 63)
        np.testing.assert_allclose(se, hac(x, days, 63)["se"], atol=1e-14, rtol=0)
        print(b, x.mean(), se, (base.pick - base[b]).mean())
    collisions = [d for d in dates if {"KORS", "CPRI"} <= set(lists.asof(d).split(","))]
    print("KORS / CPRI overlap", len(collisions), min(collisions), max(collisions))
    print("RHI last and next valid", prices.RHI.loc[:"2019-07-01"].last_valid_index(),
          prices.RHI.loc["2019-07-01":].first_valid_index())
    alt, counts, _ = reconstruct(prices, lists, dates, LINKS)
    print("Added", (counts - annual).sum())
    print("Alias selection", (alt.pick - alt.ew).loc[complete.index].mean(skipna=False))
    print(base[base.gaps > 0].to_string())
    print(base.mean(numeric_only=True))
    base["alias_selection"] = alt.pick - alt.ew
    base.to_csv(dest / "sensitivity.csv", float_format="%.12g")
    missing = ledger[ledger.state == "unmapped"]
    by_year = pd.crosstab(missing.symbol, missing.day.dt.year)
    by_year["months"] = by_year.sum(axis=1)
    info = pd.read_csv("review/identities.csv", index_col="symbol")
    if set(info.index) != set(by_year.index) or not info.index.is_unique:
        raise ValueError("Identity inventory mismatch")
    report = info.join(by_year).sort_values(["months", "symbol"], ascending=[False, True])
    # One missing name at a time, fixed picks, on the 92 complete dates.
    # Width in bp for a -100% to +100% return stress, averaged over all dates.
    weight = 20000 / (complete.eligible + 1) / len(complete)
    report["stress_width_bp"] = missing.day.map(weight).groupby(missing.symbol).sum().round(4)
    print(report.groupby("category").months.agg(["count", "sum"]))
    report.to_csv(dest / "missing.csv")


if __name__ == "__main__":
    run(*sys.argv[1:])
