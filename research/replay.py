"""Run with python -m research.replay membership.csv market.zip output_dir."""
import hashlib
from pathlib import Path
import sys
from zipfile import ZipFile

import pandas as pd

from .data import membership, prices
from .factors import percentile
from .study import cohort, yearly, matched_dates, hac
from .timebase import exchange, month_ends, research_split


def check(path, digest):
    with open(path, "rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Input fingerprint mismatch for {path}")


def replay(source, archive, output):
    check(source, "36326709d46d6cd25834de5df457b16f5f96fad3a06b9beac28f7b88aa0b0d54")
    check(archive, "072d36a18e3e2f675e7775fcd4ff1af6508a439dc7c39d73ce3be2b432f0f356")
    days = exchange().sessions_in_range("2010-01-01", "2020-04-01")
    dates = month_ends(days)
    dates = dates[dates.year >= 2012]
    raw = pd.read_csv(source, parse_dates=["date"]).set_index("date").tickers
    sets = raw.str.split(",").map(set)
    active = membership(dates, sets.loc[:dates[-1]])
    active = active.loc[:, active.any()]
    data = {}
    with ZipFile(archive) as z:
        for key in [*active.columns, "SPY", "RSP"]:
            folder = "etfs" if key in ("SPY", "RSP") else "stocks"
            name = f"{folder}/{key}.csv"
            if name in z.NameToInfo:
                with z.open(name) as stream:
                    data[key] = pd.read_csv(stream, usecols=["Date", "Adj Close"],
                                            index_col="Date", parse_dates=True)["Adj Close"]
    panel = prices(pd.DataFrame(data), days, list(data))
    px = panel.reindex(columns=active.columns)
    ready = px.rolling(253).count().eq(253).loc[dates] & active
    mom = (px.shift(21) / px.shift(252) - 1).loc[dates]
    top = percentile(mom.where(ready)).ge(80)
    frames = []
    for day in dates:
        members = set(active.columns[active.loc[day]])
        links = {k: k for k in members if k in data}
        frames.append(cohort(panel, day, members, links, set(active.columns[ready.loc[day]]),
                             set(active.columns[top.loc[day]]), 63))
    rows = pd.concat(frames, ignore_index=True)
    dest = Path(output)
    dest.mkdir(exist_ok=True)
    yearly(rows).to_csv(dest / "coverage.csv")
    rows.loc[rows.state != "resolved", ["day", "symbol", "state", "selected"]].to_csv(
        dest / "exceptions.csv", index=False)
    d = matched_dates(rows)
    d["split"] = research_split(days, 63).reindex(d.index)
    d.to_csv(dest / "dates.csv", float_format="%.10g")
    print(yearly(rows).to_string(), rows.state.value_counts(), sep="\n")
    print("Opportunity months", len(dates), "paired", len(d))
    for name in ("pooled", "timing", "selection", "vs_SPY", "vs_RSP"):
        print(name, hac(d[name], days, 63))
    print("Event-weighted", d[["pooled", "timing", "selection"]].mul(
        d.n, axis=0).sum() / d.n.sum())
    print(d.groupby("split").selection.agg(["mean", "count"]))


if __name__ == "__main__":
    replay(*sys.argv[1:])
