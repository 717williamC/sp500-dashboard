"""Fixed-cohort event diagnostics. No capital account or simulated rebalancing."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import prices
from .timebase import exchange, verified


@dataclass(frozen=True)
class Conversion:
    """One effective-session exchange. All terms on the deal's raw share basis."""
    when: pd.Timestamp
    successor: str
    ratio: float
    old_shares_per_unit: float
    new_shares_per_unit: float
    cash_per_share: float = 0.

    def validate(self, key):
        scales = np.asarray([self.ratio, self.old_shares_per_unit, self.new_shares_per_unit])
        if (not self.successor or self.successor == key or not np.isfinite(scales).all()
                or (scales <= 0).any() or not np.isfinite(self.cash_per_share)
                or self.cash_per_share < 0):
            raise ValueError("Invalid conversion terms")

    def value(self, mark):
        return self.old_shares_per_unit * (
            self.cash_per_share + self.ratio * mark / self.new_shares_per_unit)


def cohort(panel, day, members, links, eligible, selected, horizon, settlements=None):
    """One row per member. links is the as-of symbol -> price ID crosswalk.
    settlements maps ID to (first terminal session, proceeds per adjusted unit)
    or a Conversion with independently reconciled share bases.
    Explicit proceeds remain in cash at zero interest until horizon.
    """
    days = verified(panel.index)
    if (not selected <= eligible <= members or not members or horizon <= 0
            or len(set(links.values())) != len(links) or not links.keys() <= members
            or set(links.values()) & {"SPY", "RSP"}):
        raise ValueError("Inconsistent cohort or mapping")
    i = days.get_loc(day)
    start, end = i + 1, i + 1 + horizon
    entry = days[start] if start < len(days) else pd.NaT
    exit_day = days[end] if end < len(days) else pd.NaT
    ids = pd.Index(list(links.values()) + ["SPY", "RSP"])
    p = prices(panel.iloc[i:end + 1], days[i:end + 1], ids)
    rows = []
    for symbol in sorted(members):
        key = links.get(symbol)
        priced = key is not None and pd.notna(p.at[day, key])
        ok = symbol in eligible
        if ok and not priced:
            raise ValueError("Eligible without a signal mark")
        row = dict(day=day, symbol=symbol, mapped=key is not None, priced=priced,
                   eligible=ok, selected=symbol in selected, entry=entry, exit=exit_day,
                   entered=False, terminal=False, stock=np.nan, gaps=False)
        state = "unmapped" if key is None else "unpriced" if not priced else "ineligible"
        if ok:
            terminal = (settlements or {}).get(key)
            if terminal is not None:
                if isinstance(terminal, Conversion):
                    terminal.validate(key)
                    when = terminal.when
                else:
                    when, cash = terminal
                    if not np.isfinite(cash) or cash < 0:
                        raise ValueError("Invalid terminal record")
                if (not isinstance(when, pd.Timestamp) or when.tz is not None
                        or when != when.normalize() or not exchange().is_session(when)):
                    raise ValueError("Invalid effective session")
            if pd.isna(entry):
                state = "pending_entry"
            elif (terminal and when <= entry) or pd.isna(p.at[entry, key]):
                state = "no_entry"
            else:
                row["entered"] = True
                state = "pending" if pd.isna(exit_day) else "unresolved"
                last = days[min(end, len(days) - 1)]
                if terminal and when <= last:
                    row["terminal"] = True
                    last = when
                path = p.loc[entry:last, key]
                row["gaps"] = path.iloc[:-1].isna().any()
                if pd.notna(exit_day):
                    mark = path.iloc[-1]
                    if row["terminal"]:
                        if isinstance(terminal, Conversion):
                            successor = terminal.successor
                            follow = settlements.get(successor)
                            if follow is not None:
                                effective = follow.when if isinstance(follow, Conversion) else follow[0]
                                if effective <= exit_day:
                                    raise ValueError("Resolve chained actions separately")
                            leg = prices(panel.loc[when:exit_day], days[days.get_loc(when):end+1],
                                         [successor])[successor]
                            row["gaps"] |= leg.iloc[:-1].isna().any()
                            mark = terminal.value(leg.iloc[-1])
                        else:
                            mark = cash
                    if pd.notna(mark):
                        row["stock"] = mark / path.iloc[0] - 1
                        state = "resolved"
        rows.append(dict(row, state=state))
    df = pd.DataFrame(rows)
    for b in ("SPY", "RSP"):
        df[b] = p.at[exit_day, b] / p.at[entry, b] - 1 if pd.notna(exit_day) else np.nan
    basket = df.loc[df.eligible, "stock"]
    df["ew"] = basket.mean(skipna=False)
    for b in ("SPY", "RSP", "ew"):
        df["excess_" + b] = df.stock - df[b]
    return df


def yearly(rows):
    """Counts use member-date observations except distinct_symbols."""
    s = rows.selected
    x = rows.assign(members=1, eligible_entries=rows.entered,
                    eligible_resolved=rows.stock.notna(),
                    eligible_unresolved=rows.state.eq("unresolved"), entries=s & rows.entered,
                    resolved=s & rows.stock.notna(), zero=s & rows.stock.eq(0),
                    total_loss=s & rows.stock.eq(-1), unresolved=s & rows.state.eq("unresolved"),
                    no_entry=s & rows.state.eq("no_entry"),
                    pending=s & rows.state.str.startswith("pending"))
    g = x.groupby(x.day.dt.year)
    out = g[["members", "mapped", "priced", "eligible", "eligible_entries", "eligible_resolved",
             "eligible_unresolved", "selected", "entries",
             "resolved", "zero", "total_loss", "unresolved", "no_entry", "pending"]].sum()
    out.insert(0, "distinct_symbols", g.symbol.nunique())
    return out


def matched_dates(rows):
    """Complete dates only. Decompose relative to the same calendar of opportunities."""
    if rows.duplicated(["day", "symbol"]).any():
        raise ValueError("Repeated constituent")
    d = rows.groupby("day")[["ew", "SPY", "RSP"]].first().dropna()
    picks = rows[rows.selected].groupby("day").stock.mean()
    d["n"] = rows[rows.selected].groupby("day").size().reindex(d.index, fill_value=0)
    d["pick"] = picks.reindex(d.index)
    d["selection"] = d.pick - d.ew
    d["timing"] = d.ew - d.ew.mean()
    d["pooled"] = d.pick - d.ew.mean()
    for b in ["SPY", "RSP"]:
        d["vs_" + b] = d.pick - d[b]
    return d


def hac(series, sessions, horizon):
    """Bartlett HAC on date means using actual session distances, including gaps."""
    verified(sessions)
    x = series.dropna().sort_index()
    positions = sessions.get_indexer(x.index)
    if horizon < 1 or (positions < 0).any() or not x.index.is_unique:
        raise ValueError("Invalid sampling grid")
    n = len(x)
    result = dict(dates=n, mean=x.mean(), se=np.nan, t=np.nan)
    if n < 3 or positions[-1] - positions[0] < 2 * horizon:
        return result
    u = x.to_numpy() - x.mean()
    distance = np.abs(positions[:, None] - positions)
    kernel = np.maximum(1 - distance / (horizon + 1), 0)
    se = np.sqrt(max(0, u @ kernel @ u)) / n
    if se > 0:
        result.update(se=se, t=x.mean() / se)
    return result
