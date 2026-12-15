"""Shared unvalidated V2 factors. Supply adjusted total-return closes."""
import numpy as np
import pandas as pd

from .data import membership, prices


def percentile(x):
    """Average tied ranks scaled to endpoints. Singleton is neutral."""
    x = x.where(np.isfinite(x))
    n = x.count(axis=1)
    ranks = x.rank(axis=1, method="average")
    return (ranks - 1).div((n - 1).clip(lower=1), axis=0).mul(100).mask(
        ranks.notna() & ranks.eq(1).mul(n.eq(1), axis=0), 50
    )


def history(adjusted, sessions, snapshots):
    active = membership(sessions, snapshots)
    p = prices(adjusted, sessions, active.columns)
    mom = p.shift(21) / p.shift(252) - 1
    vol = p.pct_change(fill_method=None).rolling(252).std() * np.sqrt(252)
    eligible = active & p.notna() & mom.notna() & vol.gt(0)
    raw = {
        "M12_1": mom,
        "VolAdj": mom / vol.where(vol > 0),
        "Drawdown": p / p.rolling(252).max() - 1,
    }
    result = {"member": active, "eligible": eligible}
    for name, values in raw.items():
        result[name] = values.where(active & p.notna())
        result[name + "_rank"] = percentile(values.where(eligible))
    return result


def live(adjusted, sessions, snapshots):
    """Same computation as replay through the last supplied closed session."""
    return pd.DataFrame({k: v.iloc[-1] for k, v in history(
        adjusted, sessions, snapshots
    ).items()}).loc[lambda x: x.member]
