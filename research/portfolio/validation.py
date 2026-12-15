"""Synthetic validation primitives. No fitting or hyperparameter search."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..timebase import verified, month_ends, exchange


@dataclass(frozen=True)
class Fold:
    train: pd.DatetimeIndex
    assessment: pd.DatetimeIndex


def folds(days, windows, horizon, *, embargo=None):
    """Expanding training. Each inclusive window bounds decisions AND realized exits.
    Windows are validation only. Reserve any final holdout outside this function.
    """
    verified(days)
    embargo = horizon if embargo is None else embargo
    if type(horizon) is not int or horizon < 1 or type(embargo) is not int or embargo < horizon:
        raise ValueError("Embargo must cover the longest horizon")
    previous = -1
    result = []
    for start, stop in windows:
        a, b = days.get_indexer([pd.Timestamp(start), pd.Timestamp(stop)])
        if a <= previous or b < a:
            raise ValueError("Require ordered, nonoverlapping session windows")
        # Entry at i+1, exit at i+1+h. Last training exit is a-embargo-1.
        train_end = a - embargo - horizon - 1
        test_end = b - horizon
        if train_end <= 0 or test_end <= a:
            raise ValueError("No mature training or assessment labels")
        result.append(Fold(days[:train_end], days[a:test_end]))
        previous = b
    return result


def monthly_factors(scores, labels):
    """Assign deciles before inspecting outcomes. Labels are forward decimal returns."""
    if (not scores.index.equals(labels.index) or not scores.columns.equals(labels.columns)
            or not scores.columns.is_unique or np.isinf(scores).any().any()
            or np.isinf(labels).any().any()):
        raise ValueError("Misaligned or invalid panels")
    dates = month_ends(scores.index)
    x, y = scores.loc[dates], labels.loc[dates]
    ranks = x.rank(axis=1, method="average")
    bins = np.ceil(10 * (ranks - .5).div(x.count(axis=1), axis=0)).astype("Int64")
    rows = []
    for d in dates:
        paired = pd.concat([x.loc[d], y.loc[d]], axis=1).dropna()
        ic = np.nan
        if len(paired) >= 3 and paired.nunique().min() > 1:
            ic = paired.rank().corr().iloc[0, 1]
        row = dict(scored=x.loc[d].count(), paired=len(paired), ic=ic)
        for k in range(1, 11):
            values = y.loc[d, bins.loc[d].eq(k).fillna(False)]
            row[f"d{k}"] = values.mean(skipna=False)
        row["spread"] = row["d10"] - row["d1"]
        rows.append(row)
    return bins, pd.DataFrame(rows, index=dates)


def block_interval(values, block, *, draws=2000, confidence=.95, seed=0, grid="daily"):
    """Circular date-block percentile interval for mean, jointly across columns."""
    if (not isinstance(values.index, pd.DatetimeIndex) or values.index.hasnans
            or not values.index.is_unique or not values.index.is_monotonic_increasing
            or not values.columns.is_unique or values.isna().any().any()
            or not np.isfinite(values).all().all()
            or type(block) is not int or block < 1 or len(values) < 2 * block
            or type(draws) is not int or draws < 2 or not 0 < confidence < 1):
        raise ValueError("Need ordered complete dates and at least two blocks")
    dates = values.index
    if grid == "daily":
        verified(dates)
    elif grid == "monthly":
        sessions = exchange().sessions_in_range(dates[0], dates[-1])
        if not dates.equals(month_ends(sessions)):
            raise ValueError("Require consecutive XNYS month ends")
    else:
        raise ValueError("Unknown sampling grid")
    n = len(values)
    rng = np.random.default_rng(seed)
    data = values.to_numpy()
    means = np.empty((draws, len(values.columns)))
    for i in range(draws):
        starts = rng.integers(n, size=(n + block - 1) // block)
        indices = (starts[:, None] + np.arange(block)).ravel()[:n] % n
        means[i] = data[indices].mean(axis=0)
    tail = (1 - confidence) / 2
    lo, hi = np.quantile(means, [tail, 1 - tail], axis=0)
    return pd.DataFrame(dict(mean=values.mean(), lower=lo, upper=hi))


def holm(pvalues, *, family=None):
    """Step-down family-wise adjusted p values. Provide every prespecified trial."""
    if family is not None:
        expected = pd.Index(family)
        if not expected.is_unique or not expected.sort_values().equals(pvalues.index.sort_values()):
            raise ValueError("Trial family mismatch")
    if (pd.api.types.is_bool_dtype(pvalues) or not pd.api.types.is_numeric_dtype(pvalues)
            or pvalues.empty or not pvalues.index.is_unique or pvalues.isna().any()
            or not pvalues.between(0, 1).all()):
        raise ValueError("Provide a complete named family of probabilities")
    ordered = pvalues.sort_values(kind="stable")
    adjusted = (ordered * np.arange(len(ordered), 0, -1)).cummax().clip(upper=1)
    return adjusted.reindex(pvalues.index)
