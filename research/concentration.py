"""Reproduce diagnostics without changing published ranks."""

from collections import Counter
from hashlib import sha256
import json

import numpy as np
import pandas as pd

from .discovery import HERE, leaders


def distribution(series):
    counts = Counter(series)
    return dict(
        counts=dict(sorted(counts.items())),
        effective=round(len(series) ** 2 / sum(n * n for n in counts.values()), 3),
    )


def review():
    data = (HERE / "experimental.json").read_bytes()
    digest = sha256(data).hexdigest()
    if digest != "e56ba77222b75227f83b06eaa68530f2dd468c169204e3f7076eec2a607c4b1a":
        raise ValueError("Unexpected revision")
    r = json.loads(data)
    frozen = (HERE / "snapshot.json").read_bytes()
    if (
        sha256(frozen).hexdigest()
        != "960bcf3977cd7dfa1b7c21204ccd8ca653908e06cdcb1267c6f2f309545cc6fa"
    ):
        raise ValueError("Unexpected sector snapshot")
    sector = pd.Series({x["t"]: x["s"] for x in json.loads(frozen)["equities"]})
    scores = pd.DataFrame(r["scores"]).T
    ranks = pd.DataFrame(r["ranks"]).T
    full = ranks.notna().all(axis=1)
    debt = ranks.index[pd.DataFrame(r["raw"]).T.strength.eq(0)]
    models = {}
    counts = Counter()
    for m, top in r["top"].items():
        eligible = scores[m].dropna()
        if m != "Legacy":
            counts.update(top)

        def stress(s):
            retained = set(top).intersection(leaders(s).index)
            return dict(
                n=int(s.count()),
                retained=len(retained),
                lost=sorted(set(top) - retained),
            )

        missing = {k: int(ranks[k].isna().sum()) for k in r["weights"].get(m, {})}
        models[m] = dict(
            top=distribution(sector.loc[top]),
            universe=distribution(sector.loc[eligible.index]),
            missing=missing,
            complete=stress(scores.loc[full, m]),
            exclude_zero_debt=stress(
                scores[m].drop(debt) if "strength" in missing else scores[m]
            ),
        )
    eigen = np.linalg.eigvalsh(ranks.loc[full].rank().corr())
    return dict(
        source=digest,
        complete=int(full.sum()),
        zero_debt=len(debt),
        effective_names=round(200**2 / sum(x * x for x in counts.values()), 3),
        effective_factors=round(float(eigen.sum() ** 2 / (eigen @ eigen)), 3),
        models=models,
        factor_pairs=r["factors"],
        model_pairs=r["models"],
    )


if __name__ == "__main__":
    print(json.dumps(review(), indent=2, allow_nan=False))
