"""P1 live and historical watch decisions on unrounded as-of inputs."""
import numpy as np
import pandas as pd

from .data import membership, prices
from .factors import percentile
from .timebase import exchange, month_ends, verified


def residual(adjusted, snapshots, monthly_factors):
    """Monthly proxy regression, 36 complete prior months, skip current month.
    Factors have a monthly PeriodIndex, decimal returns and UTC availability.
    """
    days = verified(adjusted.index)
    ends = month_ends(days)
    members = membership(days, snapshots)
    px = prices(adjusted, days, members.columns)
    ret = px.loc[ends].pct_change(fill_method=None)
    if not monthly_factors.index.is_unique:
        raise ValueError("Duplicate factor month")
    f = monthly_factors.reindex(ends.to_period("M"))
    available = f["available"]
    if not isinstance(available.dtype, pd.DatetimeTZDtype):
        raise ValueError("Timezone-aware factor availability required")
    factors = f[["MKT", "SMB", "HML", "RF"]].to_numpy(dtype=float)
    raw = pd.DataFrame(np.nan, index=ends, columns=px.columns)
    for i in range(37, len(ends)):
        window = slice(i - 36, i)
        block = factors[window]
        stamps = available.iloc[window]
        if (not np.isfinite(block).all() or stamps.isna().any()
                or stamps.max() > exchange().session_close(ends[i])):
            continue
        design = np.column_stack([np.ones(36), block[:, :3]])
        y = ret.iloc[window].to_numpy() - block[:, 3:4]
        valid = np.isfinite(y).all(axis=0)
        if not valid.any() or np.linalg.matrix_rank(design) < 4:
            continue
        y = y[:, valid]
        beta = np.linalg.lstsq(design, y, rcond=None)[0]
        tail = (y - design @ beta)[-11:]
        sd = tail.std(axis=0, ddof=1)
        raw.loc[ends[i], valid] = tail.sum(axis=0) / np.where(sd > 1e-12, sd, np.nan)
    # Carry a whole row, including its NaNs, until the next completed month.
    current = raw.reindex(days, method="ffill").where(members & px.notna())
    return current, percentile(current)


def watch_history(adjusted, snapshots, monthly_factors, quality, flags, losing, cut):
    """Quality, flag count and loss flag are aligned as-of panels without fills."""
    from sp500_backtest import weekly_trend

    raw, rank = residual(adjusted, snapshots, monthly_factors)
    for x in (quality, flags, losing):
        if not x.index.equals(raw.index) or not x.columns.equals(raw.columns):
            raise ValueError("Misaligned watch inputs")
    px = prices(adjusted, raw.index, raw.columns)
    _, ma30, _, rising, falling = weekly_trend(px)
    sma200 = px.rolling(200).mean()
    complete = px.rolling(200).count().eq(200)
    stage2 = (px > ma30) & rising.eq(True)
    uptrend = (px > sma200) & (px.rolling(50).mean() > sma200)
    valid = membership(raw.index, snapshots) & complete & np.isfinite(quality)
    watch = (valid & (stage2 | uptrend) & quality.ge(60)
             & flags.ge(0) & flags.le(1) & losing.eq(False))
    if cut is not None:
        if cut not in (20, 50):
            raise ValueError("Unknown residual filter")
        watch &= rank.gt(cut)
    risk = valid & quality.lt(40) & (px < ma30) & falling.eq(True)
    return dict(rm=raw, rm_pct=rank, watch=watch.fillna(False), risk=risk.fillna(False))


def watch_live(*args, **kwargs):
    return pd.DataFrame({k: x.iloc[-1] for k, x in watch_history(*args, **kwargs).items()})
