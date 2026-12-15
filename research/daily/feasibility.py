"""Read-only field counts. Never computes returns, scores or selections."""

from collections import Counter, defaultdict
import csv
from hashlib import sha256, file_digest
from io import TextIOWrapper
import json
import math
from pathlib import Path
from zipfile import ZipFile

from ..timebase import exchange

FUNDS = "SPY RSP XLK XLE".split()
STOCKS = "AAPL MSFT XOM CVX JNJ JPM KO WMT CAT DIS".split()
DATES = [
    set(map(str, exchange().sessions_window(end, -126).date))
    for end in ("2020-03-31", "2024-03-28")
]


def sec(folder, sym):
    raw = [(folder / (sym + "." + name)).read_bytes() for name in ("sub", "facts")]
    sub, facts = map(json.loads, raw)
    recent = sub["filings"]["recent"]
    result = dict(
        cik=sub["cik"],
        symbols=len(sub["tickers"]),
        hashes=[sha256(b).hexdigest() for b in raw],
        matches=sym in sub["tickers"] and str(facts["cik"]).zfill(10) == sub["cik"],
    )
    for field, forms, group, tag, unit in [
        ("annual", ("10-K",), "us-gaap", "NetIncomeLoss", "USD"),
        (
            "cover",
            ("10-Q", "10-K"),
            "dei",
            "EntityCommonStockSharesOutstanding",
            "shares",
        ),
    ]:
        j = next(
            (
                j
                for j, f in enumerate(recent["form"])
                if f in forms and recent["filingDate"][j] <= "2026-12-15"
            ),
            None,
        )
        if j is None:
            result[field] = None
            continue
        acc = recent["accessionNumber"][j]
        rows = facts["facts"].get(group, {}).get(tag, {}).get("units", {}).get(unit, [])
        result[field] = dict(
            accession=acc,
            accepted=recent["acceptanceDateTime"][j],
            newer_amendments=sum(f in ("10-K/A", "10-Q/A") for f in recent["form"][:j]),
            fact_rows=sum(
                v["accn"] == acc
                and (field == "cover" or v["end"] == recent["reportDate"][j])
                for v in rows
            ),
        )
    if sym in {"AAPL", "WMT"}:
        tag = "StockholdersEquityNoteStockSplitConversionRatio1"
        events = facts["facts"]["us-gaap"][tag]["units"]["pure"]
        result["split"] = next(
            {k: v[k] for k in ("accn", "end", "val")}
            for v in events
            if "2020" <= v["end"] < "2025"
        )
    return result


def inspect(folder):
    names = FUNDS + STOCKS
    counts = {k: Counter() for k in names}
    values = defaultdict(dict)
    dates = DATES[0] | DATES[1]

    def add(k, src, d, c, a):
        if d not in dates:
            return
        period = "20" if d in DATES[0] else "24"
        count = counts[k]
        if (src, d) in values[k]:
            count["duplicate"] += 1
            return
        values[k][src, d] = None
        for label, v in (("close", c), ("adj", a)):
            try:
                price = float(v)
            except ValueError:
                continue
            if math.isfinite(price) and price > 0:
                count[src + period + "_" + label] += 1
                if label == "close":
                    values[k][src, d] = price

    hashes = {}
    for f in ("market.zip", "ericstanley.zip"):
        with (folder / f).open("rb") as stream:
            hashes[f] = file_digest(stream, "sha256").hexdigest()
    with ZipFile(folder / "market.zip") as z:
        for k in names:
            path = ("etfs/" if k in FUNDS else "stocks/") + k + ".csv"
            if path in z.namelist():
                for r in csv.DictReader(TextIOWrapper(z.open(path))):
                    add(k, "J", r["Date"], r["Close"], r["Adj Close"])
    with ZipFile(folder / "ericstanley.zip") as z:
        wanted = {k.encode(): k for k in names}
        for f in ("history", "dividends", "splits"):
            with z.open(f + ".csv") as stream:
                next(stream)
                for line in stream:
                    if line[:4] not in (b"2019", b"2020", b"2023", b"2024"):
                        continue
                    row, symbol = line.rstrip().rsplit(b",", 1)
                    if symbol not in wanted:
                        continue
                    k = wanted[symbol]
                    fields = row.decode().split(",")
                    d = fields[0]
                    if f == "splits" and k in {"AAPL", "WMT"} and d >= "2020-04-01":
                        counts[k]["split_" + d + "_" + fields[1]] += 1
                    if f == "history":
                        add(k, "E", d, fields[4], fields[5])
                    elif d in dates:
                        counts[k][f + d[2:4]] += 1
    filings = {k: sec(folder / "trial", k) for k in STOCKS}
    for k in ("AAPL", "WMT"):
        ratio = filings[k]["split"]["val"]
        counts[k]["agree_after_ratio"] = sum(
            abs(values[k]["J", d] - ratio * values[k]["E", d]) <= 0.01
            for d in DATES[0]
            if values[k].get(("J", d)) and values[k].get(("E", d))
        )
    for k in names:
        counts[k]["close_agree_cent"] = sum(
            abs(values[k]["J", d] - values[k]["E", d]) <= 0.01
            for d in DATES[0]
            if values[k].get(("J", d)) and values[k].get(("E", d))
        )
    return dict(
        windows=[(min(s), max(s), len(s)) for s in DATES],
        archives=hashes,
        counts=counts,
        sec=filings,
    )


if __name__ == "__main__":
    import sys

    print(json.dumps(inspect(Path(sys.argv[1])), indent=2, sort_keys=True))
