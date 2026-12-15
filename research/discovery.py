"""Single-snapshot research only. No outcomes, training or portfolio simulation."""

from datetime import date
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import numpy as np
import pandas as pd

from dashboard_v2.build import load, verified_inputs, HERE

VERSION = "sampled-v1"
# Frozen hypotheses. No score imputation or partial-weight rescaling.
MODELS = {
    "Quality Momentum": dict(residual=40, profitability=30, adjusted=20, strength=10),
    "Momentum Pullback": dict(momentum=40, reversal=35, adjusted=25),
    "Residual Momentum": dict(residual=60, relative=25, consistency=15),
    "Contrarian Recovery": dict(severity=40, profitability=30, strength=30),
    "Fundamental Value": dict(earnings=25, cashflow=25, profitability=30, strength=20),
    "Defensive Compounders": dict(profitability=40, stability=30, strength=30),
    "Volatility Compression": dict(
        compression=40, consistency=25, volume=20, acceleration=15
    ),
    "Sector Rotation": dict(rotation=40, relative=30, acceleration=15, growth=15),
}
GATES = {"Momentum Pullback": "uptrend", "Contrarian Recovery": "recovery"}
SECTORS = dict(
    zip(
        (
            "Technology",
            "Financials",
            "Health Care",
            "Energy",
            "Industrials",
            "Consumer Discretionary",
            "Consumer Staples",
            "Utilities",
            "Materials",
            "Real Estate",
            "Communication Services",
        ),
        "XLK XLF XLV XLE XLI XLY XLP XLU XLB XLRE XLC".split(),
    )
)
SECTORS["Information Technology"] = SECTORS["Technology"]


def finite(x):
    return type(x) in (float, int) and np.isfinite(x)


def annual(f, asof):
    """Require the three consecutive annual observations for acceleration only."""
    history = f["hist"]
    revenue = history["revenue"]
    ends = sorted(
        date.fromisoformat(k) for k in revenue if date.fromisoformat(k) <= asof
    )
    out = {}
    if not ends or (asof - ends[-1]).days > 550:
        return out
    end = ends[-1].isoformat()

    def item(key):
        return history.get(key, {}).get(end)

    cap = f["mcap"]
    if finite(cap) and cap > 0:
        if finite(item("netinc")):
            out["earnings"] = item("netinc") / cap
        if (
            not f["fin"]
            and finite(item("ocf"))
            and finite(item("capex"))
            and item("capex") >= 0
        ):
            out["cashflow"] = (item("ocf") - item("capex")) / cap
    if (
        finite(item("revenue"))
        and item("revenue") > 0
        and finite(item("opinc"))
        and not f["fin"]
    ):
        out["profitability"] = item("opinc") / item("revenue")
    if len(ends) >= 3:
        a, b, c = ends[-3:]
        x, y, z = [revenue[d.isoformat()] for d in (a, b, c)]
        if all(330 <= (j - i).days <= 400 for i, j in [(a, b), (b, c)]) and all(
            finite(v) and v > 0 for v in (x, y, z)
        ):
            out["growth"] = z / y - y / x
    return out


def samples(px):
    if len(px) != 63 or not all(finite(x) and x > 0 for x in px):
        return None
    p = np.asarray(px, dtype=float)
    # Conservative screen for visible carry-forward. Hidden fills remain possible.
    if np.any(np.diff(p) == 0):
        return None
    return np.diff(np.log(p))


def price_factors(r, spy, sector):
    out = {}
    p = r["px"]
    y = samples(p)
    if finite(r["mom"]):
        out["momentum"] = r["mom"] / 100
    if finite(r["off"]):
        out["severity"] = -r["off"] / 100
    if finite(r["rv"]) and r["rv"] >= 0 and finite(r["chg"]):
        out["volume"] = float(np.sign(r["chg"]) * np.log1p(r["rv"]))
    if finite(sector.get("r3")) and sector["r3"] > -100:
        out["rotation"] = sector["r3"] / 100
        if finite(r["r3"]):
            out["relative"] = (1 + r["r3"] / 100) / (1 + out["rotation"]) - 1
    out["uptrend"] = r["a200"] is True and out.get("momentum", 0) > 0
    out["recovery"] = False
    if y is None:
        return out
    sigma = y.std(ddof=1) * np.sqrt(126)
    if sigma > 1e-10:
        out["stability"] = -sigma
        if "momentum" in out:
            out["adjusted"] = out["momentum"] / sigma
    out["consistency"] = np.mean(y > 0)
    out["acceleration"] = y[-10:].sum() - y[-20:-10].sum()
    earlier = y[-40:-10].std(ddof=1)
    if earlier > 1e-10:
        out["compression"] = 1 - y[-10:].std(ddof=1) / earlier
    if finite(r["c"]):
        out["recovery"] = r["c"] > p[-11] and r["c"] > np.mean(p[-10:])
    if spy is not None:
        X = np.column_stack([np.ones(62), spy])
        if np.linalg.cond(X[:41]) < 1e8:
            beta = np.linalg.lstsq(X[:41], y[:41], rcond=None)[0]
            errors = y - X @ beta
            sd = errors[:41].std(ddof=2)
            if sd > 1e-10:
                out["residual"] = errors[41:52].sum() / (sd * np.sqrt(11))
                out["reversal"] = -errors[-10:].sum() / (sd * np.sqrt(10))
    return out


def normalize(values):
    n = values.count()
    return (
        (values.rank(method="average") - 1) * 100 / (n - 1)
        if n >= 2
        else values * np.nan
    )


def rank_models(raw):
    ranks = (
        raw.drop(columns=["uptrend", "recovery"])
        .replace([np.inf, -np.inf], np.nan)
        .apply(normalize)
    )
    scores = {}
    for name, weights in MODELS.items():
        w = pd.Series(weights)
        result = ranks.reindex(columns=w.index).dot(w / 100)
        if name in GATES:
            result = result.where(raw[GATES[name]].eq(True))
        scores[name] = result
    return ranks, pd.DataFrame(scores)


def leaders(s):
    return s.dropna().sort_index().sort_values(ascending=False, kind="stable").head(25)


def pairs(frame, overlap=False):
    result = []
    for a, b in combinations(frame.columns, 2):
        subset = frame[[a, b]].dropna()
        rho = None
        if len(subset) >= 3 and subset.nunique().min() > 1:
            rho = round(float(subset.rank().corr().iloc[0, 1]), 4)
        row = dict(a=a, b=b, n=len(subset), rho=rho)
        if overlap:
            x, y = [set(leaders(frame[k]).index) for k in (a, b)]
            row.update(shared=len(x & y), union=len(x | y))
        result.append(row)
    return result


def analyze(tech, fund, etfs, asof):
    if set(tech) != set(fund):
        raise ValueError("Unmatched universe")
    spy = samples(etfs.get("SPY", {}).get("px", []))
    records = {}
    for t, r in tech.items():
        f = fund[t]
        if r["s"] != f["sector"] or not np.isclose(
            f["price"], r["c"], atol=0.00505, rtol=0
        ):
            raise ValueError(f"Mismatched company snapshot {t}")
        factors = price_factors(r, spy, etfs.get(SECTORS.get(r["s"]), {}))
        factors.update(annual(f, asof))
        if finite(f["debt_eq"]) and f["debt_eq"] >= 0 and not f["fin"] and f["period"]:
            factors["strength"] = -f["debt_eq"]
        records[t] = factors
    raw = pd.DataFrame.from_dict(records, orient="index").sort_index()
    for key in sorted(set().union(*MODELS.values())):
        if key not in raw:
            raw[key] = np.nan
    ranks, scores = rank_models(raw)
    scores["Legacy"] = pd.Series({t: r["sc"] for t, r in tech.items()})
    ordered = {k: list(leaders(scores[k]).index) for k in scores}

    def clean(frame):
        return json.loads(frame.to_json(orient="index", double_precision=10))

    return dict(
        version=VERSION,
        date=asof.isoformat(),
        weights=MODELS,
        raw=clean(raw),
        ranks=clean(ranks),
        scores=clean(scores),
        top=ordered,
        coverage=ranks.count().to_dict(),
        eligible=scores.count().to_dict(),
        factors=pairs(ranks),
        models=pairs(scores, True),
    )


def snapshot(tech, fund, etfs, asof, hashes):
    report = analyze(tech, fund, etfs, asof)
    report.update(inputs=hashes, code=sha256(Path(__file__).read_bytes()).hexdigest())
    return report


def generate(folder):
    checked = verified_inputs(pages=folder)

    def read(name):
        obj, h = load(folder / (name + ".html"))
        if h != checked["hashes"][name] or obj["asof"] != checked["technical"]:
            raise ValueError("Unverified source")
        return {r["t"]: r for r in obj["rows"]}

    report = snapshot(
        read("index"),
        read("fundamentals"),
        {r["t"]: r for r in checked["etfs"]},
        date.fromisoformat(checked["technical"]),
        checked["hashes"],
    )
    (HERE / "experimental.json").write_text(
        json.dumps(report, allow_nan=False, separators=(",", ":")) + "\n"
    )


if __name__ == "__main__":
    import sys

    generate(Path(sys.argv[1]))
