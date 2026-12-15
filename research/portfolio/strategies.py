"""Unvalidated specification contracts for synthetic input ranks only."""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Strategy:
    name: str
    weights: tuple[tuple[str, int], ...]
    gate: str | None = None
    enabled: bool = True
    version: str = "synthetic-v1"

    def score(self, ranks, gates=None):
        if not self.enabled:
            raise ValueError("E requires point-in-time revisions and surprise evidence")
        weights = pd.Series(dict(self.weights), dtype=float)
        if (not self.version or len(weights) != len(self.weights) or weights.sum() != 100
                or not np.isfinite(weights).all() or (weights <= 0).any()
                or not ranks.index.is_unique or not ranks.columns.is_unique):
            raise ValueError("Invalid strategy contract")
        x = ranks.reindex(columns=weights.index)
        if ((x < 0) | (x > 100)).any().any():
            raise ValueError("Expected favorable percentiles in [0,100]")
        coverage = x.notna().dot(weights) / 100
        eligible = coverage.eq(1)
        if self.gate:
            if gates is None or not gates.index.equals(x.index):
                raise ValueError("Aligned gate required")
            flag = gates[self.gate]
            if not pd.api.types.is_bool_dtype(flag):
                raise ValueError("Boolean gate required")
            eligible &= flag.fillna(False)
        score = (x * (weights / 100)).sum(axis=1).where(eligible)
        return pd.DataFrame(dict(score=score, coverage=coverage, eligible=eligible,
                                 version=self.version, strategy=self.name))


CANDIDATES = {
    "A": Strategy("Quality Momentum", (("residual", 40), ("quality", 30),
                                       ("vol_adj", 20), ("strength", 10))),
    "B": Strategy("Momentum Pullback", (("m12_1", 40), ("reversal", 35),
                                        ("vol_adj", 25)), "uptrend"),
    "C": Strategy("Contrarian Recovery", (("severity", 40), ("quality", 30),
                                          ("strength", 30)), "stabilized"),
    "D": Strategy("Fundamental Value", (("value", 50), ("quality", 30), ("strength", 20))),
    "E": Strategy("Earnings Acceleration", (("revisions", 50), ("surprise", 30),
                                            ("growth", 20)), enabled=False),
    "F": Strategy("Defensive Compounders", (("quality", 40), ("low_vol", 30),
                                            ("strength", 30))),
}
