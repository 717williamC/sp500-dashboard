"""Paired residual hypotheses, unsigned local rehearsal and independent outcome checks."""

from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import sqlite3
import subprocess

import numpy as np
import pandas as pd

from ..integrity import SHADOW, decompose
from ..timebase import exchange
from .source import ingest, require, instant, day, decode

MARKET = "daily-market-v1"
HORIZONS = (21, 63, 126, 252)


def benchmarks(panel):
    return {
        r["symbol"]: k
        for k, r in panel.manifest["universe"].items()
        if r["role"] == "benchmark"
    }


def paired(panel):
    require(panel.manifest["kind"] == "synthetic", "Research bundles are coverage only")
    roster = panel.manifest["universe"]
    require(len(panel.levels) == 126, "Need exactly 126 sessions")
    b = benchmarks(panel)
    scores = {}
    excluded = {}
    market_available = 0
    for k, r in roster.items():
        if r["role"] != "stock":
            continue
        try:
            for sid in (k, b["SPY"]):
                require(sid not in panel.problems, f"invalid path {sid}")
            y, m = np.diff(np.log(panel.levels[[k, b["SPY"]]].values), axis=0).T
            x = np.column_stack([np.ones(125), m])
            require(np.linalg.cond(x[:84]) < 1e8, "market design")
            error = y - x @ np.linalg.lstsq(x[:84], y[:84], rcond=None)[0]
            sd = np.linalg.norm(error[:84]) / np.sqrt(82)
            require(sd > 1e-10, "market dispersion")
            market_available += 1
            sector = r["etf"]
            require(
                sector in roster
                and roster[sector]["role"] == "sector"
                and roster[sector]["sector"] == r["sector"],
                "sector mapping",
            )
            require(sector not in panel.problems, f"invalid path {sector}")
            keys = [k, b["SPY"], sector]
            frames = [
                f[keys].set_axis(["stock", "SPY", "sector"], axis=1)
                for f in (panel.levels, panel.origins)
            ]
            joint = decompose(*frames, panel.levels.index[-1])
            scores[k] = {
                MARKET: float(error[84:105].sum() / (sd * np.sqrt(21))),
                SHADOW: float(joint["momentum"]),
            }
        except (KeyError, ValueError) as exc:
            excluded[k] = str(exc)
    frame = pd.DataFrame.from_dict(
        scores, orient="index", columns=[MARKET, SHADOW]
    ).sort_index()
    order = {
        v: list(frame[v].sort_values(ascending=False, kind="stable").index)
        for v in frame
    }
    picks = {v: names[:25] for v, names in order.items()}
    rho = frame.rank().corr().iloc[0, 1] if len(frame) >= 3 else np.nan
    return dict(
        coverage=panel.coverage(),
        market_available=market_available,
        paired=len(scores),
        excluded=excluded,
        scores=scores,
        ranking=order,
        picks=picks,
        sectors={
            v: dict(Counter(roster[k]["sector"] for k in names))
            for v, names in picks.items()
        },
        shared=len(set(picks[MARKET]) & set(picks[SHADOW])),
        spearman=float(rho) if np.isfinite(rho) else None,
    )


def now():
    return pd.Timestamp(datetime.now(timezone.utc))


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def capture(path, files):
    """No date override. Live research manifests are disabled for this release."""
    files = {k: bytes(v) for k, v in files.items()}
    panel = ingest(files)
    m = panel.manifest
    require(m["kind"] == "synthetic", "Real recording disabled")
    cal = exchange()
    t = day(m["end"])
    entry = cal.next_session(t)
    report = paired(panel)
    require(
        report["paired"] >= 25
        and not set(benchmarks(panel).values()).intersection(panel.problems),
        "Insufficient coverage",
    )
    root = Path(__file__).resolve().parents[2]
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()
    code = {
        str(f.relative_to(root)): sha256(f.read_bytes()).hexdigest()
        for f in [
            Path(__file__).resolve(),
            root / "research/daily/source.py",
            root / "research/integrity.py",
            root / "research/timebase.py",
        ]
    }
    key = f"{m['end']}/{MARKET}/{SHADOW}"
    payload = canonical(
        dict(
            label="experimental unsigned synthetic",
            revision=revision,
            code=code,
            session=m["end"],
            entry=str(entry.date()),
            universe=m["universe"],
            report=report,
        )
    )
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS shadow(key TEXT PRIMARY KEY,created TEXT,payload BLOB,checksum TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS originals(key TEXT,name TEXT,data BLOB,PRIMARY KEY(key,name))"
        )
        for table in ("shadow", "originals"):
            for op in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS stop_{table}_{op} BEFORE {op} ON {table}
                    BEGIN SELECT RAISE(ABORT,'append only'); END""")
        stamp = now()
        require(
            cal.session_close(t)
            <= instant(m["retrieved"])
            <= stamp
            < cal.session_open(entry),
            "Outside capture window",
        )
        if db.execute("SELECT 1 FROM shadow WHERE key=?", (key,)).fetchone():
            require(read(db, key) == decode(payload), "Conflicting snapshot")
        else:
            db.executemany(
                "INSERT INTO originals VALUES (?,?,?)",
                [(key, k, v) for k, v in files.items()],
            )
            db.execute(
                "INSERT INTO shadow VALUES (?,?,?,?)",
                (key, stamp.isoformat(), payload, sha256(payload).hexdigest()),
            )
    return key


def read(db, key):
    created, data, digest = db.execute(
        "SELECT created,payload,checksum FROM shadow WHERE key=?", (key,)
    ).fetchone()
    require(sha256(data).hexdigest() == digest, "Damaged record")
    cohort = decode(data)
    originals = dict(db.execute("SELECT name,data FROM originals WHERE key=?", (key,)))
    panel = ingest(originals)
    require(
        panel.hashes == cohort["report"]["coverage"]["hashes"]
        and panel.manifest["universe"] == cohort["universe"]
        and panel.manifest["end"] == cohort["session"]
        and instant(panel.manifest["retrieved"])
        <= instant(created)
        < exchange().session_open(day(cohort["entry"])),
        "Damaged evidence",
    )
    return cohort


def terminal(wealth, fees):
    """Unit starting capital. Fees are entry and exit bp on traded notional."""
    legs = {"basket", "SPY", "RSP", "eligible"}
    require(set(wealth) == set(fees) == legs, "Incomplete legs")
    report = {}
    for name, gross in wealth.items():
        buy, sell = fees[name]
        require(
            all(type(x) in (float, int) and 0 <= x < 10000 for x in (buy, sell)),
            "Invalid costs",
        )
        require(
            type(gross) in (int, float) and np.isfinite(gross) and gross > 0,
            "Missing or unadjudicated wealth",
        )
        net = gross / (1 + buy / 10000) * (1 - sell / 10000)
        report[name] = dict(
            gross_wealth=gross,
            net_wealth=net,
            gross_return=gross - 1,
            net_return=net - 1,
            buy_bp=buy,
            sell_bp=sell,
        )
    return dict(
        legs=report,
        excess={
            k: report["basket"]["net_return"] - v["net_return"]
            for k, v in report.items()
            if k != "basket"
        },
    )


def evaluate(db, key, version, horizon, files):
    """Use a separate complete entry-to-exit source vintage. Never intersect away losses."""
    require(
        version in (MARKET, SHADOW) and horizon in HORIZONS, "Unknown specification"
    )
    cohort = read(db, key)
    cal = exchange()
    entry = cal.next_session(day(cohort["session"]))
    end = cal.session_offset(entry, horizon)
    result = dict(
        version=version,
        entry=str(entry.date()),
        exit=str(end.date()),
        label=cohort["label"],
    )
    stamp = now()
    if stamp < cal.session_close(end):
        return dict(result, status="pending")
    if not files:
        return dict(result, status="unresolved", reason="missing source")
    panel = ingest(files)
    m = panel.manifest
    require(
        m["kind"] == "synthetic" and instant(m["retrieved"]) <= stamp,
        "Unavailable vintage",
    )
    require(
        panel.levels.index.equals(cal.sessions_in_range(entry, end)),
        "Outcome window mismatch",
    )
    old = cohort["universe"]
    report = cohort["report"]
    selected = report["picks"][version]
    eligible = list(report["scores"])
    benchmark = {v["symbol"]: k for k, v in old.items() if v["role"] == "benchmark"}
    names = eligible + list(benchmark.values())
    issues = {}
    for k in names:
        new = m["universe"].get(k, {})
        if any(
            new.get(field) != old[k].get(field)
            for field in ("symbol", "role", "class", "issuer")
        ):
            issues[k] = "identity changed or absent"
        elif k in panel.problems:
            issues[k] = panel.problems[k]
    result["sources"] = panel.hashes
    if issues:
        return dict(result, status="unresolved", issues=issues)
    wealth = panel.levels[names].iloc[-1] / panel.levels[names].iloc[0]
    amounts = {
        "basket": float(wealth[selected].mean(skipna=False)),
        "eligible": float(wealth[eligible].mean(skipna=False)),
        **{s: float(wealth[k]) for s, k in benchmark.items()},
    }
    scenarios = {}
    excess = {}
    for bp in (0, 5, 10, 25):
        both = terminal(amounts, dict.fromkeys(amounts, (bp, bp)))
        basket_only = terminal(
            amounts, dict.fromkeys(amounts, (0, 0)) | {"basket": (bp, bp)}
        )
        scenarios[bp] = dict(both=both["legs"], basket_only=basket_only["legs"])
        excess[bp] = {
            k: dict(both=v, basket_only=basket_only["excess"][k])
            for k, v in both["excess"].items()
        }
    return dict(
        result,
        status="resolved",
        gross={k: v - 1 for k, v in amounts.items()},
        scenarios=scenarios,
        excess=excess,
    )
