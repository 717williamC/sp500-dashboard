"""Offline V2 adapter. Read local exports only. Never execute page code."""

import argparse
import hashlib
import json
from pathlib import Path

if __package__:
    from . import contracts
else:
    import contracts

HERE = Path(__file__).resolve().parent
VERSION = "dashboard.snapshot.v2"


def load(path):
    try:
        raw = path.read_bytes()
        text = raw.decode()
        if path.suffix == ".html":
            text = text.split("const D = ", 1)[1]
            data, end = json.JSONDecoder().raw_decode(text)
            if not text[end:].lstrip().startswith(";"):
                raise ValueError
        else:
            data = json.loads(text)
        if isinstance(data, dict):
            return data, hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError, IndexError):
        pass
    return {}, None


def project(record, fields):
    return (
        {k: record.get(k) for k in fields.split()} if isinstance(record, dict) else {}
    )


def rows(data, fields, key="rows"):
    items = data.get(key)
    if not isinstance(items, list):
        return []
    return [project(r, fields) for r in items if isinstance(r, dict)]


def capture(folder):
    sources = {
        k: load(folder / (k + ".html"))
        for k in ("index", "fundamentals", "weekly", "watchlist")
    }
    tech, fund, week, watch = [v[0] for v in sources.values()]
    etf = project(tech.get("etf"), "rows asof")
    reports = rows(week, "week summary", "reports")
    track = project(watch.get("track"), "months")
    months = rows(track, "date picks 3M 6M", "months")
    for month in months:
        for key in ("3M", "6M"):
            month[key] = project(month[key], "done days")
    rules = watch.get("rules") or {}
    return dict(
        months=months,
        rules=project(rules, "q flags rm") if "rm" in rules else {},
        version=VERSION,
        hashes={k: v[1] for k, v in sources.items()},
        technical=tech.get("asof"),
        equities=rows(tech, "t n s c chg rsi sc stg off a200 a50 m mp pp mom r3 rv"),
        screens=rows(tech, "name tickers", "screens"),
        breadth=project(tech.get("breadth"), "n a200 a50 m50 e821 hi lo"),
        hl=tech.get("hl"),
        sector=rows(tech, "s n a200 a50 chg", "sectors"),
        funds=rows(
            fund,
            "t name sector period pe Quality Value Strength Growth Overall pb ps roe netdebt_ebitda flags industry sector_rank",
        ),
        fundamental=fund.get("asof"),
        fetched=fund.get("fetched"),
        etfs=rows(etf, "t n g c a200 px r1 r3 r12 rk"),
        etf=etf.get("asof"),
        weekly=reports[0] if reports else {},
        watchDate=watch.get("asof"),
        watchFund=watch.get("fund_asof"),
        watchTotal=watch.get("watch_total"),
        watch=rows(watch, "t name sector close score Q S", "watch"),
        insider=project(watch.get("insmeta"), "asof complete"),
        suggested=rows(watch, "t name sector close Q S", "sugg"),
    )


def by_ticker(records):
    indexed = {}
    for row in records:
        symbol = row.get("t")
        if not isinstance(symbol, str) or not symbol.strip() or symbol in indexed:
            raise ValueError("Missing or duplicate ticker in snapshot")
        indexed[symbol] = row
    return indexed


def reconstruct(data):
    """Replicate only the known no-residual-filter legacy watchlist contract."""
    rules = data["rules"]
    dates = {data[k] for k in ("technical", "fundamental", "watchDate", "watchFund")}
    if (
        len(dates) != 1
        or not data["technical"]
        or not data["watch"]
        or rules != {"q": 60, "flags": 1, "rm": None}
    ):
        return []
    stocks, funds = map(by_ticker, (data["equities"], data["funds"]))
    if stocks.keys() != funds.keys() or len(stocks) != data["breadth"].get("n"):
        return []
    candidates = []
    published = by_ticker(data["watch"])
    for t, r in stocks.items():
        f = funds[t]
        flags, quality = f["flags"], f["Quality"]
        stage = r["stg"] == "Stage 2"
        up = r["a200"] is True and r["m"] is True
        if not isinstance(flags, list):
            return []
        if (
            quality is None
            or quality < 60
            or not (stage or up)
            or len(flags) > 1
            or "Losing money" in flags
        ):
            continue
        parts = [
            x
            for x in (quality, f["Strength"], f["Overall"], 100 if stage and up else 75)
            if x is not None
        ]
        candidates.append(
            dict(
                t=t,
                name=f["name"] or r["n"],
                sector=f["sector"] or r["s"],
                close=r["c"],
                score=round(sum(parts) / len(parts)),
                Q=quality,
                S=f["Strength"],
                origin="Published" if t in published else "Reconstructed",
            )
        )
    candidates.sort(key=lambda x: -x["score"])
    if len(candidates) != data["watchTotal"] or len(candidates) < len(published):
        return []
    if any(
        (a["t"], a["score"]) != (b["t"], b["score"])
        for a, b in zip(candidates, data["watch"])
    ):
        return []
    return candidates


def maturity(cohort, months):
    # Use only explicit pending states on an exact cohort match. A reported
    # completion alone cannot establish execution or full exit coverage.
    matches = [
        m
        for m in months
        if m["date"] == cohort["date"]
        and m["picks"] == [p["t"] for p in cohort["picks"]]
    ]
    result = {}
    for key, horizon in (("3M", 63), ("6M", 126)):
        term = matches[0].get(key) if len(matches) == 1 and cohort["date"] else None
        days = term.get("days") if isinstance(term, dict) else None
        result[key] = (
            f"Pending · {days}/{horizon} sessions"
            if type(days) is int and 0 <= days < horizon and term.get("done") is False
            else "Unverified"
        )
    return result


def combine(data, root, study=None, tracker=None, producer=None):
    if data.get("version") != VERSION:
        raise ValueError("Unsupported snapshot version")
    for key in ("equities", "funds", "etfs", "watch"):
        by_ticker(data[key])
    for row in data["equities"]:
        for key in ("sc", "mp", "pp", "rsi"):
            val = row[key]
            if val is not None and (
                type(val) not in (float, int) or not 0 <= val <= 100
            ):
                raise ValueError("Invalid score or percentile")
    bt, bt_hash = study or load(root / "backtest_summary.json")
    tracking, track_hash = tracker or load(root / "track_record.json")
    if bt.get("version") != 2 or not isinstance(bt.get("signals"), dict):
        bt = {}
    events = [
        dict(signal=k, **project(v, "n avg win edge"))
        for k, v in bt.get("signals", {}).items()
    ]
    cohorts = rows(tracking, "date rule picks", "snapshots")
    for cohort in cohorts:
        cohort["picks"] = rows(cohort, "t insiders total", "picks")
        cohort["maturity"] = maturity(cohort, data["months"])
    dates = [c["date"] for c in cohorts if isinstance(c["date"], str)]
    study_source = dict(
        file="backtest_summary.json",
        date=bt.get("period"),
        count=len(events),
        unit="signals",
        schema="backtest.v2",
        sha=bt_hash,
    )
    if producer is not None:
        provenance = producer + [study_source]
    else:
        provenance = []
        for name, day, count, unit in (
            (
                "index",
                data["technical"],
                len(data["equities"]),
                f"stocks + {len(data['etfs'])} ETFs",
            ),
            ("fundamentals", data["fundamental"], len(data["funds"]), "companies"),
            ("weekly", data["weekly"].get("week"), int(bool(data["weekly"])), "report"),
            ("watchlist", data["watchDate"], len(data["watch"]), "published rows"),
        ):
            provenance.append(
                dict(
                    file=name + ".html",
                    date=day,
                    count=count,
                    unit=unit,
                    schema=name + ".adapter.v2",
                    sha=data["hashes"][name],
                )
            )
        provenance.extend(
            [
                study_source,
                dict(
                    file="track_record.json",
                    date=max(dates, default=None),
                    count=len(cohorts),
                    unit=f"cohorts + {sum(len(c['picks']) for c in cohorts)} picks",
                    schema="tracking.adapter.v1",
                    sha=track_hash,
                ),
            ]
        )
    return dict(
        data,
        provenance=provenance,
        reconstructed=reconstruct(data) if producer is None else [],
        events=events,
        period=bt.get("period"),
        baseline=project(bt.get("baseline"), "avg3").get("avg3"),
        cohorts=cohorts,
    )


def encode(data):
    return json.dumps(data, allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )


def verified_inputs(pages=None, exports=None, manifest=None):
    """Build exclusively from the reviewed capture or a hash-pinned producer bundle."""
    reference = contracts.decode((HERE / "provenance.json").read_bytes())
    contracts.require(
        type(reference) is list and len(reference) == 7, "Invalid reference manifest"
    )
    for entry in reference:
        contracts.shape(entry, "file date count unit schema sha")
        contracts.require(
            contracts.count(entry["count"])
            and contracts.text(entry["sha"])
            and len(entry["sha"]) == 64
            and all(c in "0123456789abcdef" for c in entry["sha"]),
            "Invalid reference coverage or digest",
        )
    root = HERE.parent
    study_raw = (root / "backtest_summary.json").read_bytes()
    study = contracts.decode(study_raw)
    contracts.validate_study(study)
    pinned_study = study, contracts.digest(study_raw)
    if not exports:
        raw = (HERE / "snapshot.json").read_bytes()
        data = contracts.decode(raw)
        tracking_raw = (root / "track_record.json").read_bytes()
        tracking = contracts.decode(tracking_raw)
        contracts.validate_tracking(tracking)
        contracts.validate_data(data)
        contracts.require(data["version"] == VERSION, "Snapshot schema")
        contracts.shape(
            data,
            "version hashes "
            + " ".join(v[0] for k, v in contracts.LAYOUT.items() if k != "tracking"),
        )
        contracts.shape(data["hashes"], "index fundamentals weekly watchlist")
        if pages:
            contracts.require(
                capture(pages) == data,
                "Saved Pages capture differs from reviewed fixture",
            )
        result = combine(
            data, root, pinned_study, (tracking, contracts.digest(tracking_raw))
        )
        result["provenance"].append(
            dict(
                file="snapshot.json",
                date=data["technical"],
                count=len(data["equities"]),
                unit="technical rows",
                schema=VERSION,
                sha=contracts.digest(raw),
            )
        )
        contracts.require(
            result["provenance"] == reference,
            "Source digest, date or count differs from pinned manifest",
        )
        result["confirmed"] = False
    else:
        data, tracking, provenance = contracts.read_bundle(exports, manifest)
        raw = (HERE / "snapshot.json").read_bytes()
        contracts.require(
            contracts.digest(raw) == reference[-1]["sha"],
            "Unverified comparison fixture",
        )
        prior = contracts.decode(raw)
        if data["watchDate"] == prior["watchDate"]:
            contracts.require(
                data["watchTotal"] == prior["watchTotal"]
                and data["watch"][: len(prior["watch"])] == prior["watch"],
                "Full watchlist contradicts published snapshot",
            )
        data.update(version=VERSION, hashes={s["file"]: s["sha"] for s in provenance})
        result = combine(data, root, pinned_study, (tracking, None), provenance)
        result["confirmed"] = True
    contracts.require(
        next(s for s in result["provenance"] if s["file"] == "backtest_summary.json")
        == reference[4]
        and reference[4]["sha"] == contracts.digest(study_raw),
        "Unverified study",
    )
    return result


def build():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--pages",
        type=Path,
        help="Reverify original saved HTML against reviewed hashes",
    )
    mode.add_argument("--exports", type=Path, help="Complete producer bundle")
    parser.add_argument(
        "--manifest", type=Path, help="Independently reviewed pins for producer bundle"
    )
    args = parser.parse_args()
    if bool(args.exports) != bool(args.manifest):
        parser.error("Use --exports and --manifest together")
    out = HERE / "dist"
    out.mkdir(exist_ok=True)
    try:
        combined = verified_inputs(args.pages, args.exports, args.manifest)
        if not args.exports:
            raw = (HERE / "experimental.json").read_bytes()
            contracts.require(
                contracts.digest(raw)
                == "e56ba77222b75227f83b06eaa68530f2dd468c169204e3f7076eec2a607c4b1a",
                "Experimental report digest",
            )
            report = contracts.decode(raw)
            contracts.require(
                report["inputs"] == combined["hashes"]
                and report["date"] == combined["technical"]
                and set(report["scores"]) == set(by_ticker(combined["equities"])),
                "Unmatched ranking inputs",
            )
            combined["experimental"] = report
        payload = encode(combined)
    except (
        ValueError,
        KeyError,
        OSError,
        TypeError,
        OverflowError,
        AttributeError,
    ) as exc:
        # Invalidate only generated artifacts, never carry forward a green display.
        (out / "index.html").write_text(
            "<!doctype html><title>Unavailable</title><h1>Data unavailable</h1><p>Input verification failed. Check the build log.</p>"
        )
        for filename in ("watchlist.json", "provenance.json"):
            (out / filename).write_text('{"status":"unavailable"}')
        raise SystemExit(f"Input verification failed: {exc}") from exc
    template = (HERE / "index.tpl").read_text()
    html = template.replace("@CSS@", (HERE / "style.css").read_text())
    html = html.replace(
        "@JS@",
        (HERE / "app.js").read_text()
        + "\n"
        + (HERE / "discovery.js").read_text()
        + "\n"
        + (HERE / "research.js").read_text(),
    ).replace("@DATA@", payload)
    (out / "provenance.json").write_text(encode(combined["provenance"]) + "\n")
    if combined["confirmed"]:
        export = dict(
            version="watchlist.confirmed.v1",
            date=combined["watchDate"],
            status="confirmed",
            hashes=combined["hashes"],
            rows=combined["watch"],
        )
    else:
        export = dict(
            version="watchlist.reconstruction.v1",
            date=combined["watchDate"],
            published=len(combined["watch"]),
            reported_total=combined["watchTotal"],
            status="reconciled" if combined["reconstructed"] else "unavailable",
            hashes=combined["hashes"],
            rows=combined["reconstructed"],
        )
    (out / "watchlist.json").write_text(encode(export) + "\n")
    (out / "index.html").write_text(html)


if __name__ == "__main__":
    build()
