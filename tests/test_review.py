import unittest

import numpy as np
import pandas as pd

from research.review import lag_se, sensitivity
from research.signals import residual
from research.study import cohort, Conversion, hac
from research.timebase import exchange, etf_exposure, etf_timeline, research_split


class Timing(unittest.TestCase):
    def setUp(self):
        self.days = exchange().sessions_in_range("2024-05-23", "2024-05-31")
        self.target = pd.Series([1, 1, 0, 1, 0, 0], self.days)
        self.close = pd.Series([100., 110., 99., 198., 99., 108.9], self.days)

    def test_ownership(self):
        actual = etf_timeline(self.target, self.close)
        self.assertEqual(actual.at_close.tolist(), [0, 1, 1, 0, 1, 0])
        self.assertEqual(actual.overnight.tolist(), [0, 0, 1, 1, 0, 1])
        np.testing.assert_allclose(actual.accrual, [np.nan, 0, -.1, 1, 0, .1])
        np.testing.assert_equal(etf_exposure(self.target).iloc[2:].to_numpy(),
                                actual.overnight.iloc[2:].to_numpy())
        self.assertNotEqual(etf_exposure(self.target).shift(2).iloc[4], actual.overnight.iloc[4])

    def test_other_fills(self):
        signal = etf_timeline(self.target, self.close, "signal_close")
        np.testing.assert_allclose(signal.accrual, [np.nan, .1, -.1, 0, -.5, 0])
        opens = pd.Series([100., 105., 90., 110., 90., 100.], self.days)
        early = etf_timeline(self.target, self.close, "next_open", opens)
        np.testing.assert_allclose(early.accrual,
                                   [np.nan, 110/105-1, -.1, 110/99-1, .1, 100/99-1])

    def test_gaps(self):
        self.assertEqual(self.days[2], pd.Timestamp("2024-05-28"))
        with self.assertRaises(ValueError):
            etf_exposure(self.target.drop(self.days[2]))
        with self.assertRaises(ValueError):
            etf_timeline(self.target, self.close.mask(self.close == 110))
        with self.assertRaises(ValueError):
            etf_timeline(self.target, self.close, "next_open", self.close.iloc[1:])


class Actions(unittest.TestCase):
    def setUp(self):
        self.d = exchange().sessions_in_range("2024-05-23", "2024-05-29")
        self.p = pd.DataFrame({"A": [100., 100., np.nan, np.nan],
                               "B": [30., 40., 50., 60.]}, index=self.d)

    def outcome(self, event):
        return cohort(self.p, self.d[0], {"A"}, {"A": "A"}, {"A"}, {"A"}, 2,
                      {"A": event}).iloc[0]

    def test_pre_entry(self):
        for t in self.d[:2]:
            x = self.outcome((t, 50))
            self.assertEqual(x.state, "no_entry")
            self.assertTrue(np.isnan(x.stock))

    def test_after_horizon(self):
        after = (pd.Timestamp("2024-05-30"), 20)
        self.assertEqual(self.outcome(after).state, "unresolved")
        self.p.loc[self.d[-1], "A"] = 110
        self.assertAlmostEqual(self.outcome(after).stock, .1)

    def test_effective_date(self):
        with self.assertRaises(ValueError):
            self.outcome((pd.Timestamp("2024-05-27"), 10))
        self.assertEqual(self.outcome((self.d[-1], 0)).stock, -1)
        self.p.loc[self.d[-1], "A"] = 0
        self.assertEqual(self.outcome(None).state, "unresolved")

    def test_conversion(self):
        deal = Conversion(self.d[2], "B", 2, 1, 1)
        self.assertAlmostEqual(self.outcome(deal).stock, .2)
        # Half an old share buys one new share. Each new unit is half a share.
        split = Conversion(self.d[2], "B", 2, .5, .5, 10)
        self.assertAlmostEqual(self.outcome(split).stock, .25)
        self.p.loc[self.d[-1], "B"] = np.nan
        self.assertEqual(self.outcome(split).state, "unresolved")
        for ratio in (0, -1, np.nan):
            with self.assertRaises(ValueError):
                self.outcome(Conversion(self.d[2], "B", ratio, 1, 1))


class Arithmetic(unittest.TestCase):
    def test_stress(self):
        np.testing.assert_allclose(sensitivity(.1, pd.Series([.1, .2]), 1),
                                   [.1 - 1.3/3, .1 + .7/3])

    def test_hac_split(self):
        d = exchange().sessions_in_range("2017-01-01", "2020-06-30")
        x = pd.Series(np.random.default_rng(71).normal(size=len(d)), d).iloc[::19]
        for h in [1, 21, 63, 126]:
            self.assertAlmostEqual(hac(x, d, h)["se"], lag_se(x, d, h))
            split = research_split(d, h)
            train = np.flatnonzero(split == "train")[-1]
            self.assertEqual(d[train+1+h], pd.Timestamp("2018-12-31"))
            self.assertEqual(d[train+2+h], pd.Timestamp("2019-01-02"))
            self.assertEqual((split == "pending").sum(), h+1)
            self.assertEqual(np.flatnonzero(split == "validation")[0], train + 2*h + 2)

    def test_qr_residual(self):
        d = exchange().sessions_in_range("2019-01-01", "2023-12-29")
        rng = np.random.default_rng(31)
        px = pd.DataFrame({"A": np.exp(rng.normal(0, .01, len(d)).cumsum())}, index=d)
        m = px.groupby(d.to_period("M")).last()
        f = pd.DataFrame(rng.normal(0, .01, (len(m), 4)), index=m.index,
                         columns=["MKT", "SMB", "HML", "RF"])
        f["available"] = m.index.to_timestamp("M").tz_localize("UTC")
        sets = pd.Series([{"A"}], index=d[:1])
        q, _ = np.linalg.qr(np.column_stack([np.ones(36), f.iloc[-37:-1, :3]]))
        y = (m.A.pct_change() - f.RF).iloc[-37:-1].values
        tail = (y - q @ (q.T @ y))[-11:]
        expected = tail.sum() / tail.std(ddof=1)
        for price in (1., 1000.):
            px.iloc[-1, 0] = price
            raw, _ = residual(px, sets, f)
            self.assertAlmostEqual(raw.iloc[-1, 0], expected, places=11)


class Reconciliation(unittest.TestCase):
    def test_review_counts(self):
        inventory = pd.read_csv("review/missing.csv", index_col="symbol")
        c = pd.read_csv("phase1/coverage.csv", index_col=0)
        self.assertTrue(inventory.index.is_unique)
        self.assertEqual(len(inventory), 107)
        self.assertEqual(inventory.months.sum(), 5279)
        for year, row in c.iterrows():
            self.assertEqual(inventory[str(year)].sum(), row.members - row.mapped)
        d = pd.read_csv("review/sensitivity.csv", index_col=0)
        self.assertTrue(d.index.is_unique)
        self.assertEqual(len(d), 95)
        self.assertEqual(d.gaps.sum(), 3)
        self.assertEqual(d.loc[d.gaps > 0, "n"].sum(), 291)
        self.assertTrue((d.low <= d.high).all())
        self.assertTrue(d.loc[d.gaps > 0, "ew"].isna().all())

    def test_chained_actions(self):
        d = exchange().sessions_in_range("2024-05-23", "2024-05-29")
        p = pd.DataFrame({"A": 100., "B": 60.}, index=d)
        terms = {"A": Conversion(d[2], "B", 2, 1, 1), "B": (pd.Timestamp("2024-05-30"), 0)}
        args = (p, d[0], {"A"}, {"A": "A"}, {"A"}, {"A"}, 2, terms)
        self.assertAlmostEqual(cohort(*args).stock.iloc[0], .2)
        terms["B"] = (d[-1], 0)
        with self.assertRaises(ValueError):
            cohort(*args)
