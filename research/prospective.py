"""Opt-in, append-only prospective signal capture. Never run by the UI build."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

import numpy as np
import pandas as pd

from .discovery import MODELS, VERSION, leaders
from .timebase import exchange

HORIZONS = (21, 63, 126, 252)


def schedule(session):
    cal = exchange()
    entry = cal.next_session(session)
    return entry, {n: cal.session_offset(entry, n) for n in HORIZONS}


def record(path, report):
    """Caller supplies a newly verified report. Wall clock is never a CLI argument."""
    now = pd.Timestamp(datetime.now(timezone.utc))
    day = pd.Timestamp(report["date"])
    if report["date"] != day.date().isoformat():
        raise ValueError("Canonical session date required")
    cal = exchange()
    entry, ends = schedule(day)
    if not cal.session_close(day) <= now < cal.session_open(entry):
        raise ValueError("Outside prospective capture window")
    if report["version"] != VERSION or report["weights"] != MODELS:
        raise ValueError("Unrecognized model revision")
    if (
        report["code"]
        != hashlib.sha256(
            Path(__file__).with_name("discovery.py").read_bytes()
        ).hexdigest()
    ):
        raise ValueError("Code revision mismatch")
    if set(report["inputs"]) != {
        "index",
        "fundamentals",
        "weekly",
        "watchlist",
    } or not all(
        isinstance(v, str) and len(v) == 64 and set(v) <= set("0123456789abcdef")
        for v in report["inputs"].values()
    ):
        raise ValueError("Incomplete provenance")
    scores = pd.DataFrame.from_dict(report["scores"], orient="index")
    # Recheck selections, including deterministic tie breaking.
    if set(scores.columns) - {"Legacy"} != set(MODELS) or any(
        not scores[m].dropna().between(0, 100).all() for m in MODELS
    ):
        raise ValueError("Invalid model scores")
    if len(scores) < 25 or any(
        list(leaders(scores[m]).index) != report["top"][m] for m in MODELS
    ):
        raise ValueError("Selection mismatch")
    payload = json.dumps(
        dict(
            report=report,
            entry=str(entry.date()),
            exits={k: str(v.date()) for k, v in ends.items()},
            benchmarks=["SPY", "RSP", "eligible_equal_weight"],
        ),
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    key = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS signals(
            session TEXT, version TEXT, recorded_utc TEXT, digest TEXT, payload TEXT,
            PRIMARY KEY(session,version))""")
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS deny_{op} BEFORE {op} ON signals
                        BEGIN SELECT RAISE(ABORT,'append only'); END""")
        db.execute(
            "INSERT OR IGNORE INTO signals VALUES (?,?,?,?,?)",
            (report["date"], VERSION, now.isoformat(), key, payload),
        )
        saved = db.execute(
            "SELECT digest FROM signals WHERE session=? AND version=?",
            (report["date"], VERSION),
        ).fetchone()
        if saved != (key,):
            raise ValueError(
                "Conflicting record. Preserve original and version changes separately."
            )
    return key


def compare_window(session, horizon, levels, picks, eligible):
    """Synthetic or independently verified total-return levels. Never shrink baskets."""
    entry, ends = schedule(session)
    exit_day = ends[horizon]
    if (
        not levels.index.is_unique
        or not levels.index.is_monotonic_increasing
        or not levels.columns.is_unique
        or len(picks) == 0
        or len(eligible) == 0
        or len(set(picks)) != len(picks)
        or len(set(eligible)) != len(eligible)
        or not set(picks) <= set(eligible)
    ):
        raise ValueError("Invalid comparison")
    if levels.empty or levels.index[-1] < exit_day:
        return {"status": "pending"}
    names = list(dict.fromkeys([*eligible, "SPY", "RSP"]))
    pair = levels.reindex(index=[entry, exit_day], columns=names)
    if not np.isfinite(pair.to_numpy()).all() or (pair <= 0).any().any():
        return {"status": "unresolved"}
    ret = pair.iloc[1] / pair.iloc[0] - 1
    basket = ret.loc[list(picks)].mean()
    return dict(
        status="resolved",
        gross=basket,
        vs_spy=basket - ret.SPY,
        vs_rsp=basket - ret.RSP,
        vs_eligible=basket - ret.loc[list(eligible)].mean(),
    )
