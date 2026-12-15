"""Stage offline data privately. Only aggregate diagnostics belong in Git."""
from pathlib import Path
import sys
from zipfile import ZipFile

import pandas as pd

from .replay import check
from .timebase import exchange

OLD = "BRK.B BF.B BBT STI CBS VIAB CELG BHGE KORS APC RHT".split()


def load(root):
    paths = {}
    for row in pd.read_csv("recovery/sources.csv").itertuples():
        path = Path(root) / row.filename
        check(path, row.sha256)
        paths[row.key] = path
    return paths


def wide(archive, filename, cols, wanted):
    parts = []
    with ZipFile(archive) as z, z.open(filename) as f:
        for chunk in pd.read_csv(f, usecols=cols, chunksize=300000):
            mask = chunk[cols[0]] >= "2010"
            if wanted is not None:
                mask &= chunk[cols[1]].isin(wanted)
            parts.append(chunk.loc[mask])
    x = pd.concat(parts).pivot(index=cols[0], columns=cols[1], values=cols[2])
    x.index = pd.to_datetime(x.index)
    return x.sort_index()


def stage(root, dest):
    paths = load(root)
    dest = Path(dest)
    dest.mkdir(exist_ok=True)
    raw = pd.read_csv(paths["members"], index_col=0, parse_dates=True).tickers
    wanted = set(",".join(raw.loc["2011":]).split(",")) | {"SPY", "RSP"}
    grid = exchange().sessions_in_range("2010-01-01", "2020-04-01")
    for key, cols, filename in [
        ("bulk", ["Date", "Symbol", "Adj Close"], "history.csv"),
        ("recent", ["date", "symbol", "close"], "sp500_stocks.csv"),
    ]:
        panel = wide(paths[key], filename, cols, None if key == "recent" else wanted | {"BRK-B", "BF-B"})
        panel.to_csv(dest / (key + ".csv"))
    data = {}
    with ZipFile(paths["base"]) as z:
        for k in sorted(wanted):
            name = ("etfs/" if k in ("SPY", "RSP") else "stocks/") + k + ".csv"
            if name in z.NameToInfo:
                with z.open(name) as f:
                    data[k] = pd.read_csv(f, index_col=0, parse_dates=True)["Adj Close"]
    pd.DataFrame(data, index=grid).to_csv(dest / "base.csv")
    data = {}
    with ZipFile(paths["old"]) as z:
        for k in OLD:
            name = "Stocks/" + k.lower().replace(".", "-") + ".us.txt"
            with z.open(name) as f:
                data[k] = pd.read_csv(f, index_col=0, parse_dates=True)["Close"]
    with ZipFile(paths["brk"]) as z, z.open("Berkshire_Hathaway_historical_data.csv") as f:
        b = pd.read_csv(f)
        if not b.ticker.eq("BRK-B").all():
            raise ValueError("Unexpected class")
        data["BRK-B"] = b.set_index(pd.to_datetime(b.Date.str[:10])).Close
    pd.DataFrame(data).sort_index().to_csv(dest / "old.csv")


if __name__ == "__main__":
    stage(*sys.argv[1:])
