"""Retrospective integrity diagnostics. No production or portfolio entry point."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from .data import prices
from .factors import percentile
from .recovery_inputs import load
from .replay import check
from .review import reconstruct
from .timebase import exchange, month_ends, verified

BOOK = Path("recovery")
LEGACY = ["BF.B", "BBT", "STI", "CBS", "VIAB", "CELG", "APC", "RHT"]


def crosswalk(path=BOOK / "crosswalk.csv"):
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    for key in ["valid_from", "valid_to"]:
        frame[key] = pd.to_datetime(frame[key], format="%Y-%m-%d")
    evidence = set(pd.read_csv(BOOK / "evidence.csv").source)
    if frame.empty:
        raise ValueError("No evidence")
    for row in frame.itertuples():
        if (not row.cik.isdigit() or len(row.cik) != 10 or not row.ticker.strip()
                or not row.share_class.strip() or not row.status == "verified"
                or row.security != f"{int(row.cik)}-{row.share_class}"
                or row.evidence not in evidence
                or not row.evidence.startswith(f"https://www.sec.gov/Archives/edgar/data/{int(row.cik)}/")
                or pd.isna(row.valid_from) or pd.isna(row.valid_to)
                or row.valid_from > row.valid_to or bool(row.source) != bool(row.column)):
            raise ValueError(f"Invalid evidence or interval for {row.ticker}")
    for fields in [["ticker"], ["security"], ["source", "column"]]:
        check_rows = frame[frame.source.ne("")] if len(fields) > 1 else frame
        for _, g in check_rows.sort_values("valid_from").groupby(fields):
            if (g.valid_from <= g.valid_to.shift()).any():
                raise ValueError(f"Overlapping inclusive intervals for {fields}")
    return frame


def at_date(walk, date):
    valid = walk[(walk.valid_from <= date) & (date <= walk.valid_to)]
    return valid.set_index("ticker").security.to_dict()


def normalize(symbols, date, walk):
    """Only collapse the documented duplicate. Fail on any new collision."""
    lookup = at_date(walk, date)
    if len(symbols) != len(set(symbols)):
        raise ValueError("Duplicate membership label")
    keys = {}
    known = set(walk.ticker)
    for label in symbols:
        alias = "KORS" if label == "CPRI" and date < pd.Timestamp("2019-01-02") else label
        key = lookup.get(alias, label)
        if alias not in lookup and alias in known:
            key = "unverified:" + label
        if key in keys and {label, keys[key]} != {"KORS", "CPRI"}:
            raise ValueError(f"Unexpected duplicate {key}")
        keys[key] = label
    return sorted(keys)


def observed(frame, dates):
    return frame.reindex(dates).where(lambda x: np.isfinite(x) & x.gt(0))


def bind(walk, panels, days):
    mapped = {}
    for security, group in walk.groupby("security"):
        inputs = group.loc[group.source.ne(""), ["source", "column"]].drop_duplicates()
        if len(inputs) != 1:
            raise ValueError("No automatic series splicing")
        source, column = inputs.iloc[0]
        valid = pd.Series(False, index=days)
        for row in group[group.source.ne("")].itertuples():
            valid |= (days >= row.valid_from) & (days <= row.valid_to)
        mapped[security] = panels[source][column].reindex(days).where(valid)
    return pd.DataFrame(mapped)


def evaluate(px, lists, blocked=None):
    """Vectorized fixed screen. Unknown exit of any eligible name invalidates EW."""
    d = lists.index
    active = pd.DataFrame([{s: True for s in s_list.split(",")} for s_list in lists],
                          index=d).eq(True)
    p = px.reindex(columns=active.columns)
    current = p.loc[d].notna() & active
    ok = p.rolling(253).count().loc[d].eq(253) & active
    for security, mask in (blocked or {}).items():
        ok.loc[mask, security] = False
        current.loc[mask, security] = False
    scores = (p.shift(21) / p.shift(252) - 1).loc[d].where(ok)
    picks = percentile(scores).ge(80)
    entry = p.shift(-1).loc[d]
    returns = (p.shift(-64).loc[d] / entry - 1).where(ok)
    mature = pd.Series(px.index.get_indexer(d) + 64 < len(px), index=d)
    unresolved = ok & returns.isna()
    basket = returns.mean(axis=1).mask(unresolved.any(axis=1))
    picked = returns.where(picks).mean(axis=1).mask((unresolved & picks).any(axis=1))
    stats = pd.DataFrame(dict(members=active.sum(axis=1), marked=current.sum(axis=1),
                              eligible=ok.sum(axis=1), picks=picks.sum(axis=1),
                              entered=(picks & entry.notna()).sum(axis=1),
                              resolved=(picks & returns.notna()).sum(axis=1),
                              unresolved=unresolved.sum(axis=1).where(mature, 0),
                              pending=(~mature), pick=picked, ew=basket, spread=picked-basket))
    by_id = pd.DataFrame(dict(members=active.sum(), marked=current.sum(), eligible=ok.sum(),
                              picks=picks.sum(), entered=(picks & entry.notna()).sum(),
                              resolved=(picks & returns.notna()).sum(),
                              unresolved=unresolved.loc[mature].sum()))
    exceptions = []
    for i, j in zip(*np.where(active & (~ok | returns.isna()))):
        state = ("missing_mark" if not current.iat[i, j] else "short_or_gap" if not ok.iat[i, j]
                 else "pending" if not mature.iat[i] else "no_entry" if pd.isna(entry.iat[i, j])
                 else "missing_exit")
        exceptions.append((d[i], active.columns[j], state, picks.iat[i, j]))
    return stats, by_id, pd.DataFrame(exceptions, columns=["date", "key", "state", "selected"])


def extension(raw, panels, dest):
    sessions = exchange().sessions_in_range("2020-04-02", "2026-12-14")
    ends = month_ends(sessions)
    rows = []
    for source in ["bulk", "recent"]:
        panel = panels[source]
        for day in ends[ends <= min(panel.index[-1], raw.index[-1])]:
            labels = raw.asof(day).split(",")
            keys = [k.replace(".", "-") for k in labels]
            p = panel.reindex(index=exchange().sessions_window(day, -253), columns=keys)
            rows.append(dict(source=source, day=day, members=len(keys),
                             linked_columns=sum(k in panel for k in keys), price=p.iloc[-1].count(),
                             full_253=p.notna().all().sum(),
                             gaps="|".join(sorted(p.columns[p.iloc[-1].isna()]))))
    pd.DataFrame(rows).to_csv(dest / "extension.csv", index=False)
    x = panels["recent"].reindex(sessions)
    pd.DataFrame(dict(available=x.count(axis=1), membership_stale=sessions > raw.index[-1]),
                 index=sessions).to_csv(dest / "sessions.csv", index_label="day")


def audit(px, lists, stats):
    independent, counts, _ = reconstruct(px, lists, lists.index, {})
    sample = stats.loc[~stats.pending]
    pd.testing.assert_index_equal(independent.index, sample.index)
    for col in ["pick", "ew"]:
        np.testing.assert_allclose(independent[col], sample[col], atol=1e-12, rtol=0)
    annual = stats.groupby(stats.index.year).sum(numeric_only=True)
    for a, b in [("members","members"), ("marked","priced"), ("eligible","eligible"),
                 ("picks","selected"), ("entered","entries"), ("resolved","resolved"),
                 ("unresolved","eligible_unresolved")]:
        np.testing.assert_array_equal(annual[a], counts[b])


def run(root, stage, output):
    files = load(root)
    dest = Path(output)
    dest.mkdir(exist_ok=True)
    panels = {}
    for line in (BOOK / "staged.sha256").read_text().splitlines():
        digest, name = line.split()
        path = Path(stage) / name
        check(path, digest)
        p = pd.read_csv(path, index_col=0, parse_dates=True)
        panels[path.stem] = observed(p, p.index)
    panels["brk"] = panels["old"]
    raw = pd.read_csv(files["members"], index_col=0, parse_dates=True).tickers
    extension(raw, panels, dest)
    px = panels["base"].copy()
    days = verified(px.index)
    dates = month_ends(days)
    dates = dates[dates.year >= 2012]
    dates.name = "day"
    original = raw.reindex(dates, method="ffill")
    walk = crosswalk()
    if not walk.ticker.is_unique:
        raise ValueError("This fixed replay requires explicit handling of reused tickers")
    ids = walk.set_index("ticker").security.to_dict()
    mapped = bind(walk, panels, days)
    normalized = pd.Series([",".join(normalize(raw.asof(d).split(","), d, walk))
                            for d in dates], index=dates)
    check_pairs = {}
    for k, x, y in [
        ("KORS", panels["old"].KORS, px.CPRI), ("BHGE", panels["old"].BHGE, px.BKR),
        ("BRK.B", panels["old"]["BRK.B"], mapped[ids["BRK.B"]]),
        ("RHI", px.RHI.loc[:"2019-06-25"], mapped[ids["RHI"]]),
        ("BF.B inventory only", panels["old"]["BF.B"], panels["recent"]["BF-B"])]:
        pair = pd.concat([x, y], axis=1).reindex(days).dropna()
        ret = pair.pct_change(fill_method=None)
        check_pairs[k] = dict(first=pair.index[0], last=pair.index[-1], marks=len(pair),
                              correlation=ret.corr().iloc[0,1],
                              max_abs_difference=(ret.iloc[:, 0]-ret.iloc[:, 1]).abs().max())
    pd.DataFrame(check_pairs).T.to_csv(dest / "overlap.csv")
    if original.str.split(",").map(len).sum() - normalized.str.split(",").map(len).sum() != 32:
        raise ValueError("Unexpected membership change")
    stages = {}
    stages["baseline"], before, _ = evaluate(px, original)
    fixed = pd.read_csv("phase1/dates.csv", index_col=0, parse_dates=True)
    pd.testing.assert_index_equal(stages["baseline"].spread.dropna().index, fixed.index)
    np.testing.assert_allclose(stages["baseline"].spread.dropna(), fixed.selection, atol=1e-10)
    # Same price availability as legacy. Collapse duplicate labels without adding data.
    for ticker in ["CPRI", "BKR", "RHI", "TFC", "VIAC"]:
        px[ids[ticker]] = px[ticker]
    # Before source activation, mask observations where the only member
    # label had no file. Keep the same dates and usable quotes as the baseline.
    blocked = {ids[t]: ~original.str.split(",").map(lambda a: t in a)
               for t in ("CPRI", "BKR", "TFC", "VIAC")}
    stages["deduplicated"], _, _ = evaluate(px, normalized, blocked)
    np.testing.assert_allclose(stages["deduplicated"].spread, stages["baseline"].spread,
                               atol=1e-12, rtol=0)
    # Quarantine prices before the documented merger boundary on successor labels.
    for ticker in ["TFC", "VIAC"]:
        start = walk.loc[walk.ticker == ticker, "valid_from"].iloc[0]
        px.loc[px.index < start, ids[ticker]] = np.nan
    for ticker in ("TFC", "VIAC"):
        del blocked[ids[ticker]]
    stages["action_boundary"], _, _ = evaluate(px, normalized, blocked)
    for ticker in ["KORS", "BHGE", "BRK.B", *LEGACY, "RHI"]:
        key = ids[ticker]
        px[key] = mapped[key]
        blocked.pop(key, None)
        stages[ticker], after, missing = evaluate(px, normalized, blocked)
    final = stages["RHI"]
    audit(px, normalized, final)
    final.to_csv(dest / "dates.csv")
    missing.to_csv(dest / "exceptions.csv", index=False)
    annual = final.groupby(dates.year).sum()[["members","marked","eligible","picks","entered",
                                             "resolved","unresolved","pending"]]
    annual.rename(columns={"pending":"pending_dates"}).to_csv(dest / "annual.csv")
    changes = []
    for ticker, security in ids.items():
        if ticker not in before.index:
            continue
        for date in dates:
            if ticker not in original[date].split(","):
                continue
            economic = security if security in normalized[date].split(",") else None
            if ticker == "KORS" and "CPRI" in original[date].split(","):
                state = "duplicate_label"
            elif economic is None:
                state = "unresolved_identity"
            elif pd.isna(px.at[date, economic]):
                state = "no_quote"
            else:
                state = "available"
            changes.append((date,ticker,economic,state))
    identity = pd.DataFrame(changes, columns=["date","ticker","security","state"])
    identity.loc[identity.ticker.isin(["TFC", "VIAC"]), "state"] = "quarantined"
    identity.to_csv(dest / "identity_checks.csv", index=False)
    archive = pd.read_csv("phase1/exceptions.csv", parse_dates=["day"])
    unmatched = archive[archive.state.eq("unmapped")][["day","symbol"]]
    links = unmatched.merge(identity, left_on=["day","symbol"], right_on=["date","ticker"],
                            how="left", validate="one_to_one")
    links["state"] = links.state.fillna("no_verified_link")
    summary = pd.crosstab(links.symbol, links.state)
    leads = pd.read_csv("review/identities.csv", index_col="symbol").rename(
        columns={"review_note":"prior_hypothesis", "category":"prior_category"})
    summary["member_months"] = summary.sum(axis=1)
    summary["status"] = np.where(summary.index.isin(ids), "reviewed", "unresolved")
    leads.join(summary).sort_values("member_months", ascending=False, kind="stable").to_csv(
        dest / "unmatched.csv")
    impacts = []
    for security, g in walk.groupby("security"):
        tickers = list(g.ticker)
        old = before.reindex(tickers).sum()
        new = after.loc[security]
        marks = px[security].dropna()
        impacts.append(dict(security=security, tickers="/".join(tickers), first=marks.index.min(),
                            last=marks.index.max(), quotes=len(marks), **new.to_dict(),
                            **{"delta_"+k:int(v) for k,v in (new-old).items()}))
    # Counts for unresolved historical labels must stay in the denominator.
    for label in after.index[after.index.str.startswith("unverified:")]:
        row = after.loc[label]
        impacts.append(dict(security=label, tickers=label.split(":")[1], quotes=0,
                            **row.to_dict(), **{"delta_"+k:int(v) for k,v in row.items()}))
    pd.DataFrame(impacts).to_csv(dest / "impact.csv", index=False)
    # Company-month exceptions and duplicate collapses must conserve observations.
    if len(links) != 5279 or len(missing) + final.eligible.sum() - (
            final.loc[final.pending, "eligible"].sum() + final.unresolved.sum()) != final.members.sum():
        raise ValueError("Member-month reconciliation failed")
    table = pd.DataFrame({k:s.spread for k,s in stages.items()})
    common = table.dropna()
    if common.empty:
        raise ValueError("No common dates")
    report = pd.DataFrame(dict(complete=table.count(), mean_pp=table.mean()*100,
                               common_dates=len(common), common_pp=common.mean()*100,
                               step_pp=common.mean().diff()*100))
    report.to_csv(dest / "attribution.csv", index_label="stage")
    table.to_csv(dest / "stage_spreads.csv")
    print(report.to_string())
    print("Baseline dates lost", fixed.index.difference(final.spread.dropna().index))
    print("New dates", final.spread.dropna().index.difference(fixed.index))


if __name__ == "__main__":
    run(*sys.argv[1:])
