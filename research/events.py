"""Event-level decimal returns, next adjusted close execution, no trading costs."""
import numpy as np
import pandas as pd

from .data import calendar, prices


def matched(adjusted, eligible, signals, horizon, benchmarks=("SPY", "RSP")):
    """Use history()['eligible'] and aligned boolean signal panels.
    Optional additional fixed benchmarks must be valid for this event universe.
    """
    sessions = calendar(eligible.index)
    ids = eligible.columns
    if (not isinstance(horizon, int) or horizon < 1 or not ids.is_unique
            or not signals.index.equals(sessions) or not signals.columns.equals(ids)
            or set(ids).intersection(benchmarks)):
        raise ValueError("Invalid horizon or misaligned panels")
    for panel in (eligible, signals):
        if panel.isna().any().any() or not panel.dtypes.eq(bool).all():
            raise ValueError("Explicit boolean masks required")
    p = prices(adjusted, sessions, [*ids, *benchmarks])
    ret = p.shift(-1 - horizon) / p.shift(-1) - 1
    members = ret[ids].where(eligible)
    expected = eligible.sum(axis=1)
    observed = members.count(axis=1)
    basket = members.mean(axis=1).where(expected == observed)
    rows = []
    for i, j in zip(*np.where(eligible & signals)):
        start, end = i + 1, i + 1 + horizon
        r = members.iat[i, j]
        row = dict(signal=sessions[i], security=ids[j], expected=expected.iat[i],
                   observed=observed.iat[i], stock=r, ew=basket.iat[i],
                   excess_ew=r - basket.iat[i], downside=np.nan, drawdown=np.nan,
                   entry=sessions[start] if start < len(p) else pd.NaT,
                   exit=sessions[end] if end < len(p) else pd.NaT)
        path = p.iloc[start:end + 1, j]
        if end >= len(p):
            row["status"] = "pending"
        elif path.isna().any():
            row["status"] = "missing_endpoint" if pd.isna(r) else "incomplete_path"
        else:
            row["status"] = "complete"
            row["downside"] = path.min() / path.iloc[0] - 1
            row["drawdown"] = (path / path.cummax() - 1).min()
        for b in benchmarks:
            row[b] = ret[b].iat[i]
            row["excess_" + b] = r - row[b]
        rows.append(row)
    return pd.DataFrame(rows)
