"""Point-in-time score snapshots to long-only targets."""
import numpy as np
import pandas as pd

from ..timebase import month_ends


def allocate(scores, count=25, method="equal", sectors=None, cap=None):
    """Tie-break by stable string ID. Constraints apply within the selected set."""
    if (not scores.index.is_unique or not all(isinstance(k, str) for k in scores.index)
            or type(count) is not int or count < 1 or method not in ("equal", "factor")
            or np.isinf(scores).any()):
        raise ValueError("Invalid allocation inputs")
    s = scores.dropna().sort_index().sort_values(ascending=False, kind="stable")
    if method == "factor":
        if (s < 0).any():
            raise ValueError("Factor weights must be nonnegative")
        s = s[s > 0]
    s = s.head(count)
    raw = s.astype(float) if method == "factor" else pd.Series(1., index=s.index)
    out = pd.Series(0., index=scores.index)
    if cap is not None:
        if not 0 < cap <= 1 or sectors is None or not sectors.index.is_unique:
            raise ValueError("Require a valid cap and dated sectors")
        group = sectors.reindex(raw.index)
        if group.isna().any() or group.eq("").any():
            raise ValueError("Unknown sector")
    # Fix all binding groups, then redistribute remaining capacity proportionally.
    while len(raw):
        proposed = raw / raw.sum() * max(0., 1 - out.sum())
        if cap is None:
            out.loc[raw.index] = proposed
            break
        totals = proposed.groupby(group).transform("sum")
        binds = totals > cap
        if not binds.any():
            out.loc[raw.index] = proposed
            break
        out.loc[raw.index[binds]] = proposed[binds] * cap / totals[binds]
        raw = raw[~binds]
    return out


def monthly(scores, *, sectors=None, **options):
    """Daily snapshots required. Missing all scores is a data failure."""
    dates = month_ends(scores.index)
    if sectors is not None and not sectors.index.equals(scores.index):
        raise ValueError("Sector dates must match")
    result = []
    for day in dates:
        if scores.loc[day].isna().all():
            raise ValueError(f"Missing selection snapshot on {day}")
        labels = None if sectors is None else sectors.loc[day]
        result.append(allocate(scores.loc[day], sectors=labels, **options))
    return pd.DataFrame(result, index=dates, columns=scores.columns, dtype=float)
