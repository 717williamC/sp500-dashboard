"""Daily total-return comparisons. Refuse incomplete or unmatched paths."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..timebase import verified


@dataclass
class Comparison:
    nav: pd.DataFrame
    returns: pd.DataFrame
    excess: pd.DataFrame
    rolling: pd.DataFrame
    annual: pd.DataFrame
    summary: pd.DataFrame
    benchmark_mode: str
    entry: pd.Timestamp
    auction: str


def _ratio(mean, sd):
    return mean / sd if sd > 1e-14 else np.nan


def _regression(y, x, lags):
    """Excess return OLS with Bartlett Newey-West sandwich, intercept included."""
    if len(x) < 3 or np.std(x) < 1e-14:
        return np.nan, np.nan, np.nan
    design = np.column_stack([np.ones(len(x)), x])
    coef = np.linalg.lstsq(design, y, rcond=None)[0]
    scores = design * (y - design @ coef)[:, None]
    meat = scores.T @ scores
    for k in range(1, lags + 1):
        cross = scores[k:].T @ scores[:-k]
        meat += (1 - k / (lags + 1)) * (cross + cross.T)
    bread = np.linalg.pinv(design)
    inverse = bread @ bread.T
    variance = inverse @ meat @ inverse
    return coef[1], coef[0] * 252, np.sqrt(max(0., variance[0, 0])) * 252


def compare(simulation, benchmarks, *, window=63, lags=5,
            benchmark_mode="fully_invested", benchmark_opens=None):
    """Columns are positive total-return levels, e.g. SPY, RSP or a custom index."""
    days = verified(simulation.net.daily.index)
    if (not benchmarks.index.equals(days) or not benchmarks.columns.is_unique
            or benchmarks.empty or benchmarks.isna().any().any()
            or {"gross", "net"}.intersection(benchmarks.columns)
            or not np.isfinite(benchmarks).all().all() or (benchmarks <= 0).any().any()
            or type(window) is not int or window < 1 or type(lags) is not int or lags < 0):
        raise ValueError("Invalid or misaligned benchmark or window")
    books = {"gross": simulation.gross, "net": simulation.net}
    if (not simulation.cash_returns.index.equals(days)
            or any(not book.daily.index.equals(days) or book.daily.order.eq("cancelled").any()
                   for book in books.values())):
        raise ValueError("Unmatched book or cancelled order")
    nav = pd.DataFrame({k: v.daily.nav for k, v in books.items()})
    rf = simulation.cash_returns.iloc[1:].to_numpy()
    if (len(days) < 3 or not np.isfinite(nav).all().all() or (nav.iloc[:-1] <= 0).any().any()
            or not np.isfinite(rf).all()):
        raise ValueError("Incomplete path, insufficient data or undefined post-ruin return")
    if benchmark_mode not in ("fully_invested", "execution_matched"):
        raise ValueError("Unknown benchmark mode")
    matched = benchmark_mode == "execution_matched"
    auction = simulation.execution if matched else "initial_close"
    entry = days[0]
    if matched:
        trades = simulation.net.trades
        buys = trades.loc[trades.notional > 0, "fill"]
        if buys.empty:
            raise ValueError("No portfolio entry to match")
        entry = buys.iloc[0]
    if auction == "next_open":
        if (benchmark_opens is None or not benchmark_opens.index.equals(days)
                or not benchmark_opens.columns.equals(benchmarks.columns)
                or benchmark_opens.isna().any().any()
                or not np.isfinite(benchmark_opens).all().all()
                or (benchmark_opens <= 0).any().any()):
            raise ValueError("Aligned positive total-return opens required")
        base = benchmark_opens.loc[entry]
    else:
        if benchmark_opens is not None:
            raise ValueError("Unused benchmark opens")
        base = benchmarks.loc[entry]
    cash_path = (1 + simulation.cash_returns.loc[:entry]).cumprod() * nav.net.iloc[0]
    levels = benchmarks.div(base) * cash_path.iloc[-1]
    if matched:
        waiting = cash_path.iloc[:-1].to_numpy()[:, None]
        levels.iloc[:len(waiting)] = np.repeat(waiting, len(levels.columns), axis=1)
    if not np.isfinite(levels).all().all() or (levels <= 0).any().any():
        raise ValueError("Invalid benchmark path")
    nav = nav.join(levels)
    returns = nav.pct_change(fill_method=None).iloc[1:]
    trailing = nav / nav.shift(window) - 1
    annual = (1 + returns).groupby(returns.index.year).prod() - 1
    rows, excess, rolling = {}, {}, {}
    for key, book in books.items():
        r = returns[key].to_numpy()
        cash_excess = r - rf
        downside = np.sqrt(np.mean(np.minimum(cash_excess, 0.) ** 2))
        for b in benchmarks:
            pair = key, b
            excess[pair] = returns[key] - returns[b]
            rolling[pair] = trailing[key] - trailing[b]
            active = excess[pair]
            beta, alpha, se = _regression(cash_excess, returns[b].to_numpy() - rf,
                                          min(lags, len(r) - 1))
            rows[pair] = dict(
                cagr=(nav[key].iloc[-1] / nav[key].iloc[0]) ** (252 / len(r)) - 1,
                volatility=np.std(r, ddof=1) * np.sqrt(252),
                sharpe=_ratio(cash_excess.mean(), cash_excess.std(ddof=1)) * np.sqrt(252),
                sortino=_ratio(cash_excess.mean(), downside) * np.sqrt(252),
                max_drawdown=(nav[key] / nav[key].cummax() - 1).min(),
                turnover=book.daily.turnover.sum(),
                annual_turnover=book.daily.turnover.sum() * 252 / len(r),
                tracking_error=active.std() * np.sqrt(252),
                information_ratio=_ratio(active.mean(), active.std()) * np.sqrt(252),
                beta=beta, alpha=alpha, alpha_hac_se=se)
    summary = pd.DataFrame.from_dict(rows, orient="index")
    summary.index.names = ["book", "benchmark"]
    summary["benchmark_mode"] = benchmark_mode
    summary["entry"] = entry
    summary["auction"] = auction
    active_daily = pd.DataFrame(excess)
    active_rolling = pd.DataFrame(rolling)
    for table in (nav, returns, active_daily, active_rolling, annual):
        table.attrs.update(benchmark_mode=benchmark_mode, entry=entry, auction=auction)
    return Comparison(nav, returns, active_daily, active_rolling,
                      annual, summary, benchmark_mode, entry, auction)
