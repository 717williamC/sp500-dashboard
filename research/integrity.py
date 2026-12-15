"""Shadow calculations only. No fallback into frozen sampled-v1."""

import numpy as np
import pandas as pd

from .timebase import exchange

BASELINE = "sampled-v1/SPY"
SHADOW = "daily-sector-v1"


def quote_status(price, observed, session):
    """observed is the originating session, never the vendor row date after filling."""
    if pd.isna(price) or not np.isfinite(price) or price <= 0:
        return "missing"
    if pd.isna(observed):
        return "unknown"
    if observed < session:
        return "stale"
    return "observed" if observed == session else "future"


def decompose(levels, origins, session):
    """Verified total-return indices in USD. Caller verifies security and sector identities."""
    days = exchange().sessions_window(pd.Timestamp(session), -126)
    cols = ["stock", "SPY", "sector"]
    for frame in (levels, origins):
        if not frame.index.equals(days) or list(frame) != cols:
            raise ValueError("Require aligned 126-session window")
    for key in cols:
        for day, price, source in zip(days, levels[key], origins[key]):
            status = quote_status(price, source, day)
            if status != "observed":
                raise ValueError(f"{key} {day}: {status}")
    y, m, s = np.diff(np.log(levels.to_numpy(dtype=float)), axis=0).T
    market = np.column_stack([np.ones(len(m)), m])

    def fit(x, target):
        if np.linalg.cond(x[:84]) >= 1e8:
            raise ValueError("Unidentified exposure")
        return np.linalg.lstsq(x[:84], target[:84], rcond=None)[0]

    industry = s - market @ fit(market, s)
    intercept, beta, gamma = fit(np.column_stack([market, industry]), y)
    error = y - intercept - beta * m - gamma * industry
    scale = np.sqrt(error[:84] @ error[:84] / 81)
    if scale <= 1e-10:
        raise ValueError("No residual dispersion")
    return dict(
        version=SHADOW,
        intercept=intercept,
        market=beta * m,
        sector=gamma * industry,
        residual=error,
        momentum=error[84:105].sum() / (scale * np.sqrt(21)),
        reversal=-error[105:].sum() / (scale * np.sqrt(20)),
    )


def annual_screen(row, session):
    """Conservative single-class, USD annual packet. Entire packet fails closed."""
    day = pd.Timestamp(session)
    close = exchange().session_close(day)
    if (
        not row["issuer"]
        or not row["security"]
        or not row["sector"]
        or row["single_class"] is not True
        or row["currency"] != "USD"
        or row["price_date"] != day.date().isoformat()
        or row["basis_verified"] is not True
    ):
        raise ValueError("Unverified valuation basis")

    def check(packet, age):
        end = pd.Timestamp(packet["end"])
        filed = pd.Timestamp(packet["accepted"])
        public = pd.Timestamp(packet["published"])
        if (
            not packet["accession"]
            or end != end.normalize()
            or filed.tz is None
            or public.tz is None
            or not end.tz_localize("UTC") <= filed <= public <= close
            or not 0 <= (day - end).days <= age
        ):
            raise ValueError("Ineligible fact vintage")
        return end

    sh = row["shares"]
    check(sh, 120)
    annual = row["annual"]
    end = check(annual, 550)
    price, count, cap = row["price"], sh["count"], row["cap"]
    if not all(np.isfinite(v) and v > 0 for v in (price, count, cap)) or not np.isclose(
        price * count, cap, rtol=0, atol=0.01
    ):
        raise ValueError("Inconsistent capitalization")
    result = {}

    def valid(key):
        return annual.get(key) is not None and np.isfinite(annual[key])

    if valid("netinc"):
        result["earnings"] = annual["netinc"] / cap
    if row["sector"] != "Financials":
        if valid("ocf") and valid("capex") and annual["capex"] >= 0:
            result["cashflow"] = (annual["ocf"] - annual["capex"]) / cap
        if valid("opinc") and valid("revenue") and annual["revenue"] > 0:
            result["profitability"] = annual["opinc"] / annual["revenue"]
        if (
            valid("debt")
            and annual["debt"] >= 0
            and valid("equity")
            and annual["equity"] > 0
        ):
            result["strength"] = -annual["debt"] / annual["equity"]
    if len(row.get("prior", [])) == 2:
        a, b = row["prior"]
        t, u = check(a, 1350), check(b, 950)
        x, y, z = (p.get("revenue") for p in (a, b, annual))
        if all(330 <= n <= 400 for n in ((u - t).days, (end - u).days)) and all(
            v is not None and np.isfinite(v) and v > 0 for v in (x, y, z)
        ):
            result["growth"] = z / y - y / x
    return result
