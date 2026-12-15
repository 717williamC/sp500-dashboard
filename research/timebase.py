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


def etf_timeline(target, close, convention="next_close", opening=None):
    """Binary ETF timing diagnostic. Start flat, no costs, zero cash rate.
    All marks must share one adjustment basis. No implicit fills across gaps.
    """
    verified(target.index)
    if not target.isin([0, 1]).all():
        raise ValueError("A binary decision is required on each session")
    if convention not in {"signal_close", "next_open", "next_close"}:
        raise ValueError("Unsupported convention")
    marks = [close, opening] if convention == "next_open" else [close]
    for mark in marks:
        if (mark is None or not mark.index.equals(target.index) or mark.isna().any()
                or not mark.between(0, float("inf"), inclusive="neither").all()):
            raise ValueError("Stop at incomplete quote history")
    at_close = target if convention == "signal_close" else target.shift(1, fill_value=0)
    overnight = at_close.shift(1, fill_value=0)
    if convention == "next_open":
        intraday = at_close
        growth = (1 + overnight * (opening / close.shift() - 1)) * (
            1 + intraday * (close / opening - 1))
    else:
        intraday = overnight
        growth = 1 + overnight * (close / close.shift() - 1)
    return pd.DataFrame(dict(decision=target, overnight=overnight, intraday=intraday,
                             at_close=at_close, accrual=growth - 1))
