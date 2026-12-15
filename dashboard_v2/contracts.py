"""Executable contracts for the private, read-only V1 interchange."""

import hashlib
import json
import math
import re
from datetime import date, datetime, timezone
from collections import Counter

# Envelope data keys, primary collection and source date. Tracking is append only.
LAYOUT = {
    "technical": (
        "technical equities screens breadth hl sector",
        "equities",
        "technical",
    ),
    "fundamental": ("fundamental fetched funds", "funds", "fundamental"),
    "etf": ("etf etfs", "etfs", "etf"),
    "weekly": ("weekly", "summary", "week"),
    "watchlist": (
        "watchDate watchFund watchTotal watch suggested insider rules months",
        "watch",
        "watchDate",
    ),
    "tracking": ("snapshots", "snapshots", "date"),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON key")
    return obj


def decode(raw):
    return json.loads(
        raw,
        object_pairs_hook=unique,
        parse_constant=lambda value: require(False, "Nonfinite JSON"),
    )


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def day(value):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("Invalid source date") from None
    require(
        parsed.isoformat() == value and parsed <= datetime.now(timezone.utc).date(),
        "Future or noncanonical source date",
    )
    return parsed


def shape(obj, keys):
    require(
        type(obj) is dict and set(obj) == set(keys.split()), f"Expected fields {keys}"
    )


def text(v):
    return isinstance(v, str) and bool(v.strip())


def ticker(v):
    return text(v) and bool(re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,15}", v))


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


def count(v):
    return type(v) is int and v >= 0


def score(v):
    return number(v) and 0 <= v <= 100


def strings(v):
    return type(v) is list and all(map(text, v))


def check(row, **groups):
    """All fields required. Only fields in nullable groups may be null."""
    kinds = dict(
        symbol=ticker,
        label=text,
        string=lambda x: isinstance(x, str),
        quantity=count,
        percent=score,
        boolean=lambda x: type(x) is bool,
        numeric=number,
        positive=lambda x: number(x) and x > 0,
        flags=strings,
        date=day,
    )
    shape(row, " ".join(groups.values()))
    for group, names in groups.items():
        for name in names.split():
            if group.startswith("nullable_") and row[name] is None:
                continue
            require(
                kinds[group.removeprefix("nullable_")](row[name]), f"Invalid {name}"
            )


def records(items, key="t", empty=False):
    require(type(items) is list and (items or empty), f"Missing {key} records")
    require(all(type(r) is dict and text(r.get(key)) for r in items), f"Invalid {key}")
    keys = {r[key] for r in items}
    require(len(keys) == len(items), f"Duplicate {key}")
    return keys


def validate_tracking(tracking):
    shape(tracking, "snapshots")
    records(tracking["snapshots"], "month")
    for c in tracking["snapshots"]:
        require(type(c.get("on_hold", False)) is bool, "Invalid hold state")
        check(
            {k: v for k, v in c.items() if k not in ("picks", "on_hold")},
            label="month rule",
            date="date",
            boolean="suggested",
        )
        require(c["date"][:7] == c["month"], "Cohort month mismatch")
        records(c.get("picks"), empty=True)
        for pick in c["picks"]:
            check(pick, symbol="t", quantity="insiders", positive="total")


def validate_study(bt):
    shape(bt, "period version baseline signals")
    require(
        type(bt["version"]) is int and bt["version"] == 2 and text(bt["period"]),
        "Study version",
    )
    start, end = bt["period"].split(" to ")
    require(day(start) <= day(end), "Study window")
    check(bt["baseline"], percent="big6", numeric="avg3")
    require(type(bt["signals"]) is dict and bt["signals"], "Missing signals")
    for name, row in bt["signals"].items():
        require(text(name), "Signal name")
        check(
            row,
            quantity="n",
            numeric="avg edge edge6",
            nullable_numeric="ex2020",
            percent="win big6",
            label="type dir years_positive verdict risk",
        )


def validate_data(d):
    for key in ("technical", "fundamental", "etf", "watchDate", "watchFund", "fetched"):
        day(d[key])
    require(
        len(
            {
                d[k]
                for k in ("technical", "fundamental", "etf", "watchDate", "watchFund")
            }
        )
        == 1,
        "Inconsistent snapshot dates",
    )
    require(d["fetched"] <= d["fundamental"], "Cache after snapshot")
    universe = records(d["equities"])
    require(universe == records(d["funds"]), "Technical/fundamental ticker mismatch")
    for r in d["equities"]:
        check(
            r,
            symbol="t",
            label="n s",
            nullable_positive="c",
            nullable_label="stg",
            nullable_boolean="a200 a50 m",
            nullable_percent="rsi sc mp pp",
            nullable_numeric="chg off mom r3 rv",
        )
    for r in d["funds"]:
        check(
            r,
            symbol="t",
            label="name sector",
            string="industry",
            nullable_date="period",
            nullable_numeric="pe pb ps roe netdebt_ebitda",
            nullable_positive="sector_rank",
            nullable_percent="Quality Growth Strength Value Overall",
            nullable_flags="flags",
        )
        require(
            not r["period"] or r["period"] <= d["fundamental"],
            "Fiscal date after snapshot",
        )
    records(d["screens"], "name")
    for r in d["screens"]:
        check(r, label="name", flags="tickers")
        require(
            set(r["tickers"]) <= universe
            and len(set(r["tickers"])) == len(r["tickers"]),
            "Screen membership",
        )
    check(d["breadth"], quantity="n hi lo", percent="a200 a50 m50 e821")
    require(
        d["breadth"]["n"] == len(universe)
        and count(d["hl"])
        and d["hl"] > 0
        and max(d["breadth"][k] for k in ("hi", "lo")) <= len(universe),
        "Breadth counts",
    )
    for field, mark in (("a200", "a200"), ("a50", "a50"), ("m50", "m")):
        actual = round(
            100 * sum(r[mark] is True for r in d["equities"]) / len(universe)
        )
        require(d["breadth"][field] == actual, "Breadth percentage mismatch")
    records(d["sector"], "s")
    for s in d["sector"]:
        check(s, label="s", quantity="n", percent="a200 a50", nullable_numeric="chg")
    require(
        Counter(r["s"] for r in d["equities"]) == {s["s"]: s["n"] for s in d["sector"]},
        "Sector counts",
    )
    require("SPY" in records(d["etfs"]), "Missing SPY")
    for r in d["etfs"]:
        check(
            {k: v for k, v in r.items() if k != "px"},
            symbol="t",
            label="n g",
            nullable_positive="c rk",
            nullable_numeric="r1 r3 r12",
            nullable_boolean="a200",
        )
        px = r.get("px")
        require(
            type(px) is list
            and len(px) == 63
            and all(v is None or number(v) and v > 0 for v in px),
            "ETF samples",
        )
    check(d["weekly"], date="week", flags="summary")
    require(d["weekly"]["summary"], "Empty weekly report")
    check(d["insider"], date="asof", boolean="complete")
    require(d["insider"]["asof"] <= d["watchDate"], "Insider date after watchlist")
    check(d["rules"], percent="q", quantity="flags", nullable_percent="rm")
    require(
        count(d["watchTotal"]) and len(d["watch"]) <= d["watchTotal"], "Watchlist total"
    )
    for key in ("watch", "suggested"):
        require(records(d[key], empty=True) <= universe, "Unexpected watchlist symbol")
        for r in d[key]:
            check(
                r,
                symbol="t",
                label="name sector",
                nullable_positive="close",
                nullable_percent="Q S" + (" score" if key == "watch" else ""),
            )
    records(d["months"], "date", empty=True)
    for m in d["months"]:
        shape(m, "date picks 3M 6M")
        require(
            day(m["date"]) <= day(d["watchDate"])
            and strings(m["picks"])
            and all(map(ticker, m["picks"]))
            and len(set(m["picks"])) == len(m["picks"]),
            "Tracker picks",
        )
        for key, h in (("3M", 63), ("6M", 126)):
            check(m[key], boolean="done", quantity="days")
            require(
                m[key]["days"] <= h and m[key]["done"] == (m[key]["days"] == h),
                "Tracker maturity",
            )


def measure(name, data):
    keys, rows, date_key = LAYOUT[name]
    shape(data, keys)
    obj = data["weekly"] if name == "weekly" else data
    require(type(obj) is dict and type(obj.get(rows)) is list, "Expected collection")
    n = len(obj[rows])
    if name == "tracking":
        validate_tracking(data)
        stamp = max(c["date"] for c in data["snapshots"])
    else:
        stamp = obj.get(date_key)
    day(stamp)
    return stamp, n


def read_bundle(folder, manifest):
    """Trust boundary is a separately reviewed manifest outside the feed."""
    pins = decode(manifest.read_bytes())
    shape(pins, "version files approved_watchlist")
    require(pins["version"] == "release.v1", "Manifest version")
    shape(pins["files"], " ".join(LAYOUT))
    merged, sources = {}, []
    for name in LAYOUT:
        raw = (folder / (name + ".json")).read_bytes()
        sha = digest(raw)
        require(pins["files"][name] == sha, f"{name} hash mismatch")
        doc = decode(raw)
        shape(doc, "schema generated_at as_of row_count expected_count coverage data")
        require(doc["schema"] == name + ".v1", f"{name} schema")
        date_text, n = measure(name, doc["data"])
        require(doc["as_of"] == date_text, f"{name} source date")
        when = doc["generated_at"]
        require(
            text(when)
            and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", when)
            and date_text <= when[:10]
            and datetime.fromisoformat(when) <= datetime.now(timezone.utc),
            f"{name} publication time",
        )
        require(
            count(doc["row_count"])
            and doc["row_count"] == n
            and count(doc["expected_count"])
            and doc["expected_count"] == n
            and doc["coverage"] == "complete",
            f"{name} incomplete",
        )
        if name == "watchlist":
            require(
                pins["approved_watchlist"] == sha and doc["data"]["watchTotal"] == n,
                "Independent full watchlist confirmation required",
            )
        merged.update(doc["data"])
        sources.append(
            dict(
                file=name + ".json",
                sha=sha,
                date=date_text,
                count=n,
                unit=LAYOUT[name][1],
                schema=doc["schema"],
                generated_at=when,
            )
        )
    tracking = dict(snapshots=merged.pop("snapshots"))
    validate_data(merged)
    require(merged["insider"]["complete"], "Incomplete insider data")
    require(
        all(c["date"] <= merged["watchDate"] for c in tracking["snapshots"]),
        "Cohort after watchlist",
    )
    require(
        merged["weekly"]["week"] <= merged["technical"],
        "Weekly after technical snapshot",
    )
    return merged, tracking, sources
