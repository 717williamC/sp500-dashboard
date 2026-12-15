"""Two self-financing books with raw prices, explicit entitlements and fractional shares."""
from dataclasses import dataclass
from math import isfinite

import numpy as np
import pandas as pd

from ..timebase import verified, exchange


UNSUPPORTED = {'unknown', 'spinoff', 'contingent', 'cash_in_lieu'}
TERMINAL = UNSUPPORTED | {'merger', 'delist'}


@dataclass(frozen=True)
class Action:
    day: pd.Timestamp
    symbol: str
    kind: str
    cash: float | None = None
    ratio: float | None = None
    successor: str | None = None
    pay: pd.Timestamp | None = None


@dataclass
class Book:
    daily: pd.DataFrame
    shares: pd.DataFrame
    weights: pd.DataFrame
    trades: pd.DataFrame


@dataclass
class Simulation:
    gross: Book
    net: Book
    targets: pd.DataFrame
    cash_returns: pd.Series
    execution: str
    weight_basis: str


def _schedule(events, days, names):
    schedule = {}
    for e in events:
        if (e.day not in days or not isinstance(e.day, pd.Timestamp) or e.symbol not in names
                or e.kind not in TERMINAL | {"split", "dividend"}):
            raise ValueError("Invalid action, date or security")
        if any(isinstance(value, (bool, np.bool_)) for value in (e.cash, e.ratio)):
            raise ValueError("Boolean action terms are ambiguous")
        if e.cash is not None and (not isfinite(e.cash) or e.cash < 0
                                   or e.kind not in {"dividend", "merger", "delist"}):
            raise ValueError("Invalid cash terms")
        if e.ratio is not None and (not isfinite(e.ratio) or e.ratio <= 0
                                    or e.kind not in {"split", "merger"}):
            raise ValueError("Invalid conversion ratio")
        if e.successor is not None and (e.kind != "merger" or e.successor not in names
                                        or e.successor == e.symbol):
            raise ValueError("Invalid successor")
        if e.pay is not None and (e.kind not in {"dividend", "merger", "delist"}
                                  or not isinstance(e.pay, pd.Timestamp) or e.pay not in exchange().sessions
                                  or e.pay < e.day):
            raise ValueError("Invalid payment date")
        group = schedule.setdefault(e.day, [])
        if any(old.symbol == e.symbol or old.successor == e.symbol
               or e.successor == old.symbol for old in group):
            raise ValueError("Ambiguous simultaneous actions")
        group.append(e)
    terminal = set()
    for date in sorted(schedule):
        for event in schedule[date]:
            if event.symbol in terminal or event.successor in terminal:
                raise ValueError("Action references a retired security ID")
            if event.kind in TERMINAL:
                terminal.add(event.symbol)
    return schedule


def _rebalance(quantity, cash, marks, target, rate):
    """Solve post-fee liquid wealth exactly up to floating point precision."""
    current = quantity * marks
    capital = cash + current.sum()
    lo, hi = 0., capital
    if rate:
        for _ in range(64):
            mid = (lo + hi) / 2
            if mid + rate * np.abs(target * mid - current).sum() <= capital:
                lo = mid
            else:
                hi = mid
    wealth = lo if rate else capital
    desired = target * wealth
    delta = desired - current
    fee = np.abs(delta).sum() * rate
    residual = capital - desired.sum() - fee
    if residual < -1e-10 * max(capital, 1):
        raise ArithmeticError("Negative cash")
    # An exhausted budget must not finance a later order with rounding dust.
    if target.sum() >= 1.:
        if abs(residual) > 1e-10 * max(capital, 1):
            raise ArithmeticError("Unreconciled full investment")
        residual = 0.
    return desired / marks, max(0., residual), delta, fee, capital


def _book(close, fills, targets, actions, cash_rates, initial, rate):
    names = close.columns
    shares = np.zeros(len(names))
    cash = initial
    unpaid, retired, blocked = {}, set(), set()
    history, positions, weights, trades = [], [], [], []
    for i, day in enumerate(close.index):
        notes = []
        if cash and not isfinite(cash_rates.iat[i]):
            blocked.add("unknown_cash_return")
        elif cash:
            cash *= 1 + cash_rates.iat[i]
        cash += unpaid.pop(day, 0.)
        # Today's actions belong to holders before the session's trades.
        for event in actions.get(day, ()):
            key, kind = event.symbol, event.kind
            j = names.get_loc(key)
            units = shares[j]
            if kind in TERMINAL:
                retired.add(key)
            if not units:
                continue
            if (kind in UNSUPPORTED or (kind in ("split", "merger") and event.ratio is None)
                    or (kind == "merger" and event.successor is None)
                    or (kind != "split" and event.cash is None)):
                blocked.add(f"unknown_{kind}:{key}")
                continue
            if kind == "split":
                shares[j] *= event.ratio
                continue
            if kind == "merger":
                shares[names.get_loc(event.successor)] += units * event.ratio
            if kind in ("merger", "delist"):
                shares[j] = 0
            amount = units * event.cash
            if not amount:
                continue
            if event.pay is None:
                # Fixed entitlement, but availability cannot be reconstructed.
                unpaid[None] = unpaid.get(None, 0.) + amount
                blocked.add(f"unknown_payment:{key}")
            elif event.pay == day:
                cash += amount
            else:
                unpaid[event.pay] = unpaid.get(event.pay, 0.) + amount

        fees = volume = turnover = 0.
        signal = close.index[i-1] if i else None
        status = "hold"
        if signal in targets.index:
            target = targets.loc[signal].to_numpy()
            required = (target > 0) | (shares > 0)
            quotes = fills.loc[day].to_numpy()
            unavailable = required & (~np.isfinite(quotes) | (quotes <= 0) | names.isin(retired))
            if unavailable.any() or blocked:
                status = "cancelled"
                notes.extend("no_fill:" + name for name in names[unavailable])
            elif target.any() and not cash and not (shares[required] * quotes[required]).sum():
                # Validate post-action liquidity before changing either ledger.
                status = "cancelled"
                notes.append("no_liquid_capital")
            else:
                status = "filled"
                marks = np.where(required, quotes, 1.)
                before = shares.copy()
                shares, cash, delta, fees, capital = _rebalance(shares, cash, marks, target, rate)
                volume = np.abs(delta).sum()
                denominator = capital + sum(unpaid.values())
                turnover = volume / denominator if denominator else 0.
                if not volume:
                    status = "unchanged"
                for j in np.flatnonzero(delta):
                    trades.append((signal, day, names[j], shares[j] - before[j],
                                   marks[j], delta[j], abs(delta[j]) * rate))

        closing = close.loc[day].to_numpy()
        held = shares > 0
        missing = held & (~np.isfinite(closing) | (closing <= 0))
        notes.extend("no_mark:" + name for name in names[missing])
        assets = shares * np.where(held, closing, 0.)
        due = sum(unpaid.values())
        nav = np.nan if blocked or missing.any() else cash + due + assets.sum()
        if not isfinite(cash) or not np.isfinite(shares).all() or np.isinf(nav):
            raise ArithmeticError("Non-finite ledger")
        positions.append(shares.copy())
        weights.append(assets / nav if nav > 0 else np.full(len(names), np.nan))
        history.append(dict(nav=nav, cash=np.nan if blocked else cash, receivable=due,
                            fees=fees, traded=volume, turnover=turnover, order=status,
                            issues=tuple(sorted(blocked) + notes)))
    daily = pd.DataFrame(history, index=close.index)
    daily["return"] = daily.nav.pct_change(fill_method=None)
    return Book(
        daily,
        pd.DataFrame(positions, index=close.index, columns=names),
        pd.DataFrame(weights, index=close.index, columns=names),
        pd.DataFrame(trades, columns=["signal", "fill", "security", "shares",
                                      "price", "notional", "fee"]),
    )


def simulate(close, targets, *, initial=100_000., bps=10., execution="next_close",
             opening=None, actions=(), cash_returns=None, weight_basis="liquid"):
    """Sparse target rows decided after close. A row of zeros explicitly goes to cash."""
    if weight_basis != "liquid":
        raise ValueError("Only liquid targets supported. Total NAV includes unspendable claims.")
    days = verified(close.index)
    names = close.columns
    if (not len(names) or not names.is_unique or not all(isinstance(k, str) for k in names)
            or not isfinite(initial) or initial <= 0 or not 0 <= bps < 10_000
            or execution not in ("next_close", "next_open")):
        raise ValueError("Invalid portfolio configuration")
    if (not isinstance(targets.index, pd.DatetimeIndex) or not targets.index.is_unique or not targets.index.isin(days).all()
            or not targets.columns.is_unique or not targets.columns.isin(names).all()):
        raise ValueError("Unknown or duplicate target labels")
    targets = targets.reindex(columns=names, fill_value=0.).astype(float).sort_index()
    if (not np.isfinite(targets).all().all() or (targets < 0).any().any()
            or (targets.sum(axis=1) > 1 + 1e-12).any()):
        raise ValueError("Require finite long-only unlevered targets")
    if execution == "next_open" and (opening is None or not opening.index.equals(days)
                                      or not opening.columns.equals(names)):
        raise ValueError("Aligned raw opens required")
    close = close.astype(float)
    fills = close if execution == "next_close" else opening.astype(float)
    rates = pd.Series(0., index=days) if cash_returns is None else cash_returns.astype(float)
    if not rates.index.equals(days) or rates.iloc[0] != 0 or (rates < -1).any():
        raise ValueError("Cash returns must align and start at zero")
    schedule = _schedule(actions, days, names)
    args = close, fills, targets, schedule, rates, float(initial)
    return Simulation(_book(*args, 0.), _book(*args, bps / 10_000), targets, rates, execution, weight_basis)
