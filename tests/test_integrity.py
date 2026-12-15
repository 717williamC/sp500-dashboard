from datetime import datetime, timezone
import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from research import integrity as i, prospective as p
from research.concentration import review, HERE


class Integrity(unittest.TestCase):
    def setUp(self):
        self.day = pd.Timestamp("2024-05-24")
        days = i.exchange().sessions_window(self.day, -126)
        self.origins = pd.DataFrame(
            {k: days for k in ["stock", "SPY", "sector"]}, index=days
        )
        rng = np.random.default_rng(112)
        m, s, e = rng.normal(0, 0.01, (3, 125))
        self.levels = pd.DataFrame(
            100
            * np.exp(
                np.vstack(
                    [
                        np.zeros(3),
                        np.cumsum(
                            np.column_stack([1.1 * m + 0.4 * s + e, m, s]), axis=0
                        ),
                    ]
                )
            ),
            index=days,
            columns=self.origins.columns,
        )

        def filed(year):
            return dict(
                end=f"{year}-03-31",
                accession=str(year),
                accepted=f"{year}-05-20T18:00Z",
                published=f"{year}-05-20T18:01Z",
                revenue=100,
            )

        self.row = dict(
            security="A",
            issuer="I",
            single_class=True,
            basis_verified=True,
            price_date="2024-05-24",
            currency="USD",
            sector="Energy",
            price=10,
            cap=1000,
            shares=dict(filed(2024), count=100),
            prior=[filed(2022), filed(2023)],
            annual=dict(
                filed(2024),
                revenue=120,
                opinc=12,
                debt=0,
                equity=5,
                netinc=-1,
                ocf=5,
                capex=2,
            ),
        )

    def test_decomposition(self):
        out = i.decompose(self.levels, self.origins, self.day)
        stock, m, s = np.diff(np.log(self.levels), axis=0).T
        x = np.column_stack([np.ones(len(m)), m, s])
        err = stock - x @ np.linalg.pinv(x[:84]) @ stock[:84]
        np.testing.assert_allclose(out["residual"], err, atol=1e-12)
        np.testing.assert_allclose(
            out["intercept"] + out["sector"] + out["market"] + err, stock, atol=1e-12
        )
        self.assertAlmostEqual(
            out["momentum"],
            err[84:105].sum() / np.sqrt(21 * (err[:84] @ err[:84]) / 81),
        )
        self.levels.iloc[-1, 0] *= 2
        changed = i.decompose(self.levels, self.origins, self.day)
        self.assertAlmostEqual(out["momentum"], changed["momentum"])
        self.assertNotEqual(out["reversal"], changed["reversal"])

    def test_stale_and_flat(self):
        self.levels.iloc[-1, 0] = self.levels.iloc[-2, 0]
        i.decompose(self.levels, self.origins, self.day)
        for value, status in [
            (self.origins.index[-2], "stale"),
            (pd.NaT, "unknown"),
            (self.day + pd.Timedelta(days=1), "future"),
        ]:
            self.origins.iloc[-1, 0] = value
            with self.assertRaisesRegex(ValueError, status):
                i.decompose(self.levels, self.origins, self.day)
        self.assertEqual(i.quote_status(np.nan, None, self.day), "missing")

    def test_unidentified(self):
        self.levels["sector"] = self.levels.SPY
        for data in [
            self.levels,
            self.levels.iloc[:-1],
            self.levels.drop(columns="sector"),
        ]:
            with self.assertRaises(ValueError):
                i.decompose(data, self.origins, self.day)

    def test_annual(self):
        factors = i.annual_screen(self.row, self.day)
        self.assertAlmostEqual(factors.pop("growth"), 0.2)
        self.assertEqual(
            factors,
            dict(earnings=-0.001, profitability=0.1, strength=0, cashflow=0.003),
        )
        self.assertEqual(
            set(i.annual_screen(self.row | dict(sector="Financials"), self.day)),
            {"growth", "earnings"},
        )
        self.row["annual"].update(equity=-1, capex=None, revenue=0)
        self.assertEqual(i.annual_screen(self.row, self.day), dict(earnings=-0.001))

    def test_vintages(self):
        for edits in [
            dict(cap=999),
            dict(single_class=False),
            dict(price=-10),
            dict(shares=self.row["shares"] | dict(count=0)),
            dict(annual=self.row["annual"] | dict(published="2024-05-24T20:01Z")),
            dict(shares=self.row["shares"] | dict(published="2024-05-20")),
            dict(
                prior=[self.row["prior"][0] | dict(accession=""), self.row["prior"][1]]
            ),
        ]:
            with self.assertRaises(ValueError):
                i.annual_screen(self.row | edits, self.day)

    def test_report(self):
        result = review()
        self.assertEqual(
            result, json.loads((HERE.parent / "PHASE3_CONCENTRATION.json").read_text())
        )
        self.assertEqual(len(result["factor_pairs"]), 136)
        for v in result["models"].values():
            self.assertEqual(sum(v["top"]["counts"].values()), 25)

    def test_maturity_clock(self):
        start, end = p.schedule(self.day)
        levels = pd.DataFrame(1.0, index=[start, end[21]], columns=["A", "SPY", "RSP"])
        with patch.object(p, "datetime") as clock:
            clock.now.return_value = datetime(2024, 5, 28, tzinfo=timezone.utc)
            self.assertEqual(
                p.compare_window(self.day, 21, levels, ["A"], ["A"]),
                {"status": "pending"},
            )
