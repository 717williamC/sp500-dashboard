"""Exchange-local session labels, UTC information cutoffs."""
from functools import lru_cache

import exchange_calendars as xc
import pandas as pd

from .data import calendar


@lru_cache
def exchange():
    return xc.get_calendar("XNYS", start="1995-01-01", end="2030-12-31")


def verified(days):
    calendar(days)
    if not days.equals(exchange().sessions_in_range(days[0], days[-1])):
        raise ValueError("Require every XNYS session, including dates with no quotes")
    return days


def month_ends(days):
    verified(days)
    sessions = exchange().sessions
    last = sessions[~sessions.to_period("M").duplicated(keep="last")]
    return days.intersection(last)


def public(row, session, releases):
    """releases maps accession to timezone-aware first public dissemination."""
    cutoff = exchange().session_close(pd.Timestamp(session))
    if not row.get("end") or pd.Timestamp(row["end"]) > pd.Timestamp(session):
        return False
    stamp = releases.get(row["accn"]) if row.get("accn") else None
    if stamp is None:
        return bool(row.get("filed")) and pd.Timestamp(row["filed"]) < pd.Timestamp(session)
    stamp = pd.Timestamp(stamp)
    if stamp.tz is None:
        raise ValueError("Publication timestamp needs timezone")
    return stamp <= cutoff


def etf_exposure(target):
    """Dense close decisions. Exposure for return ending at t follows t-2 decision."""
    verified(target.index)
    return target.shift(2)


def research_split(days, horizon, boundary="2019-01-01"):
    """Purge training labels at boundary and embargo validation. No holdout."""
    verified(days)
    if horizon < 1:
        raise ValueError("Positive session horizon required")
    cut = days.searchsorted(pd.Timestamp(boundary))
    out = pd.Series("purged", index=days)
    out.iloc[:max(0, cut - horizon - 1)] = "train"
    out.iloc[cut + horizon:] = "validation"
    out.iloc[-(horizon + 1):] = "pending"
    return out
