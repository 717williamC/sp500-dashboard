"""Offline P1 contracts. Session labels are local exchange dates without timezone."""
from datetime import date, timedelta

import numpy as np
import pandas as pd

import fundamentals


def calendar(index):
    if (not isinstance(index, pd.DatetimeIndex) or index.empty or index.tz is not None
            or not index.is_unique or not index.is_monotonic_increasing
            or not index.equals(index.normalize()) or index.hasnans):
        raise ValueError("Expected unique ordered local session dates")
    return index


def membership(sessions, snapshots):
    """Full sets of permanent IDs keyed by first effective AND known session."""
    calendar(sessions)
    calendar(snapshots.index)
    if snapshots.index[0] > sessions[0]:
        raise ValueError("Initial membership unknown")
    if not all(isinstance(s, (set, frozenset)) and s for s in snapshots):
        raise ValueError("Missing or malformed membership")
    ids = sorted(set.union(set(), *snapshots))
    active = snapshots.reindex(sessions, method="ffill")
    return pd.DataFrame([{k: k in row for k in ids} for row in active], index=sessions)


def filing_snapshot(companyfacts, session):
    """Date-only SEC fallback. Defer signal-day filings until a later session."""
    cutoff = date.fromisoformat(session)
    facts = {}
    for ns, tags in companyfacts["facts"].items():
        facts[ns] = {}
        for tag, block in tags.items():
            units = {}
            for unit, rows in block["units"].items():
                units[unit] = [
                    row for row in rows if row.get("filed") and row.get("end")
                    and date.fromisoformat(row["filed"]) < cutoff
                    and date.fromisoformat(row["end"]) <= cutoff
                ]
            facts[ns][tag] = {"units": units}
    return fundamentals.extract({"facts": facts}, asof=str(cutoff - timedelta(days=1)))


def market_cap(raw_close, shares, splits):
    """Unadjusted trade price and reported shares. Supply ratios after share
    measurement through valuation only, with 1 on confirmed non-split days.
    """
    values = np.asarray([raw_close, shares, *splits], dtype=float)
    if not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("Unknown or invalid valuation input")
    return values.prod()


def prices(frame, sessions, ids):
    calendar(frame.index)
    calendar(sessions)
    if not frame.columns.is_unique:
        raise ValueError("Duplicate security")
    p = frame.reindex(index=sessions, columns=ids).astype(float)
    return p.where(np.isfinite(p) & (p > 0))


def action_return(previous_close, close, ratio, distribution):
    """Reconcile raw quotes to a vendor return. New shares per old share,
    gross cash per new share on ex-date, reinvested at close.
    """
    values = np.array([previous_close, close, ratio, distribution], dtype=float)
    if not np.isfinite(values).all() or (values[:3] <= 0).any() or distribution < 0:
        raise ValueError("Incomplete or invalid corporate action")
    return ratio * (close + distribution) / previous_close - 1
