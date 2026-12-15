"""Locked prospective capture rehearsal. Never run by the UI build."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import subprocess
from types import MappingProxyType
from contextlib import closing

import numpy as np
import pandas as pd

from .discovery import GATES, MODELS, VERSION, leaders
from .timebase import exchange

HORIZONS = (21, 63, 126, 252)


def schedule(session):
    cal = exchange()
    entry = cal.next_session(session)
    return entry, {n: cal.session_offset(entry, n) for n in HORIZONS}


# No production trust roots until independent review. No caller-supplied switches.
PIN = "451a624dba373c694e51ec7fbe2365f0bbd0feecd9ee6dbf433b31e3c7ed7952"
CONFIG = "9ecc178a655fdf791021b32d8b498473ebd389b186beb35ffdaa475b5baf62c8"
PROTOCOL = "forward-3.1"
TRUST = MappingProxyType({})


def canonical(value):
    return json.dumps(
        value, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(role, message, signature):
    """Detached Ed25519 signatures, role-separated, over canonical JSON."""
    if role not in TRUST or len(set(TRUST.values())) != 2:
        raise ValueError("Live recording disabled pending independent review")
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        for name, content in (
            ("key", TRUST[role]),
            ("msg", canonical([role, message])),
            ("sig", signature),
        ):
            (folder / name).write_bytes(content)
        result = subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-rawin",
                "-pubin",
                "-inkey",
                "key",
                "-in",
                "msg",
                "-sigfile",
                "sig",
            ],
            cwd=folder,
            capture_output=True,
        )
        if result.returncode:
            raise ValueError("Invalid proof")


def envelope(report, publication, signature, universe):
    entry, ends = schedule(pd.Timestamp(report["date"]))
    return canonical(
        dict(
            protocol=PROTOCOL,
            config=CONFIG,
            gates=GATES,
            report=report,
            publication=publication,
            signature=signature.hex(),
            universe=universe,
            entry=str(entry.date()),
            exits={str(k): str(v.date()) for k, v in ends.items()},
            benchmarks=["SPY", "RSP", "eligible_equal_weight"],
        )
    )


def record(path, report, *, sources, publication, signature, backup, receipt, proof):
    """Independent publisher attests exact replay. Vault signs durable readback."""
    # Bind a private copy so the caller cannot mutate the payload after verification.
    report, publication, receipt = json.loads(canonical([report, publication, receipt]))
    verify("publisher", publication, signature)
    now = pd.Timestamp(datetime.now(timezone.utc))
    day = pd.Timestamp(report["date"])
    cal = exchange()
    entry, ends = schedule(day)
    close = cal.session_close(day)
    released = pd.Timestamp(publication["published"])
    stored = pd.Timestamp(receipt["stored"])
    if (
        report["date"] != day.date().isoformat()
        or released.tz is None
        or stored.tz is None
        or not close <= released <= stored <= now < cal.session_open(entry)
    ):
        raise ValueError("Outside prospective window")
    if (
        report["version"] != VERSION
        or digest(canonical([VERSION, MODELS, GATES])) != CONFIG
        or report["weights"] != MODELS
        or report["code"] != PIN
        or digest(Path(__file__).with_name("discovery.py").read_bytes()) != PIN
    ):
        raise ValueError("Unapproved revision")
    if set(sources) != {
        "index",
        "fundamentals",
        "weekly",
        "watchlist",
        "universe",
    } or not all(sources.values()):
        raise ValueError("Missing sources")
    hashes = {k: digest(v) for k, v in sources.items()}
    if (
        publication["hashes"] != hashes
        or publication["session"] != report["date"]
        or publication["replay"] != digest(canonical(report))
        or publication["temporal_audit"] != "passed"
        or report["inputs"] != {k: v for k, v in hashes.items() if k != "universe"}
    ):
        raise ValueError("Unverified replay")
    releases = publication["releases"]
    if set(releases) != set(hashes):
        raise ValueError("Incomplete publication history")
    for source, stamp in releases.items():
        observed = pd.Timestamp(stamp)
        if (
            observed.tz is None
            or not observed <= released
            or (source in {"index", "fundamentals"} and observed < close)
        ):
            raise ValueError("Invalid source publication")
    # A signed roster of ticker -> dated economic security ID includes excluded names.
    universe = json.loads(sources["universe"])
    if (
        sources["universe"] != canonical(universe)
        or len(universe) < 25
        or not all(isinstance(i, str) and i.strip() for i in universe.values())
        or len(set(universe.values())) != len(universe)
        or any(set(report[k]) != set(universe) for k in ("scores", "raw", "ranks"))
    ):
        raise ValueError("Incomplete universe")
    scores = pd.DataFrame.from_dict(report["scores"], orient="index")
    if set(scores.columns) - {"Legacy"} != set(MODELS) or any(
        not scores[m].dropna().between(0, 100).all()
        or scores[m].count() != report["eligible"][m]
        or list(leaders(scores[m]).index) != report["top"][m]
        for m in MODELS
    ):
        raise ValueError("Selection mismatch")
    payload = envelope(report, publication, signature, universe)
    key = digest(payload)
    verify("vault", receipt, proof)
    if (
        backup != payload
        or receipt["hashes"] != hashes
        or receipt["digest"] != key
        or receipt["retention"] != "locked"
    ):
        raise ValueError("Backup verification failed")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS captures(
            session TEXT, version TEXT, recorded_utc TEXT, digest TEXT, payload BLOB,
            receipt BLOB, proof BLOB, PRIMARY KEY(session,version))""")
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS captures_{op} BEFORE {op} ON captures
                        BEGIN SELECT RAISE(ABORT,'append only'); END""")
        params = (report["date"], VERSION)
        saved = db.execute(
            "SELECT digest,payload,receipt,proof FROM captures WHERE session=? AND version=?",
            params,
        ).fetchone()
        evidence = (key, payload, canonical(receipt), proof)
        if saved is None:
            db.execute(
                "INSERT INTO captures VALUES (?,?,?,?,?,?,?)",
                (*params, now.isoformat(), *evidence),
            )
        elif saved != evidence:
            raise ValueError("Conflicting record")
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
    if pd.Timestamp(datetime.now(timezone.utc)) < exchange().session_close(exit_day):
        return {"status": "pending"}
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
