import unittest

import numpy as np
import pandas as pd

from research.data import filing_snapshot
from research.signals import residual, watch_history, watch_live
from research.study import cohort, yearly, matched_dates, hac
from research.timebase import exchange, verified, etf_exposure, month_ends, research_split


class Clock(unittest.TestCase):
    def test_session(self):
        d = exchange().sessions_in_range("2024-03-27", "2024-04-02")
        self.assertEqual(list(d.day), [27, 28, 1, 2])
        self.assertEqual(month_ends(d).tolist(), [d[1]])
        with self.assertRaises(ValueError):
            verified(d.delete(1))
        self.assertFalse(exchange().is_session("2025-01-09"))

    def test_etf(self):
        d = exchange().sessions_in_range("2024-05-24", "2024-05-29")
        r = pd.Series([100., 110., 99.], d).pct_change()
        target = pd.Series([1., 0., 0.], d)
        self.assertAlmostEqual((r * target.shift()).sum(), .1)
        self.assertAlmostEqual((r * etf_exposure(target)).sum(), -.1)

    def test_early_close(self):
        rows = [dict(end="2024-09-30", filed="2024-11-29", form="10-Q", accn="a", val=5)]
        facts = {"facts": {"us-gaap": {"StockholdersEquity": {"units": {"USD": rows}}}}}
        def value(stamp):
            return filing_snapshot(facts, "2024-11-29", {"a": stamp})["bs"].get("equity")
        self.assertEqual(value("2024-11-29T12:59:59-05:00"), 5)
        self.assertIsNone(value("2024-11-29T18:00:01Z"))
        self.assertIsNone(value(None))
        with self.assertRaises(ValueError):
            value("2024-11-29 12:00")

    def test_split(self):
        days = exchange().sessions_in_range("2018-01-01", "2019-12-31")
        labels = research_split(days, 63)
        boundary = days.searchsorted("2019-01-01")
        self.assertLess(np.flatnonzero(labels == "train")[-1] + 64, boundary)
        self.assertEqual(np.flatnonzero(labels == "validation")[0], boundary + 63)
        self.assertNotIn("holdout", set(labels))


class Study(unittest.TestCase):
    def setUp(self):
        self.d = exchange().sessions_in_range("2024-05-23", "2024-05-29")
        self.p = pd.DataFrame(100., index=self.d, columns=["A", "B", "SPY", "RSP"])
        self.p.loc[self.d[2], "A"] = np.nan

    def rows(self, terminal=None):
        return cohort(self.p, self.d[0], {"A", "B", "C"}, {"A": "A", "B": "B"},
                      {"A", "B"}, {"A", "B"}, 2, terminal)

    def test_gap_and_unmapped(self):
        x = self.rows()
        self.assertTrue(x.gaps.iloc[0])
        self.assertEqual(x.state.tolist(), ["resolved", "resolved", "unmapped"])
        self.assertEqual(yearly(x).iloc[0].zero, 2)

    def test_liquidation(self):
        self.p.loc[self.d[-1], "A"] = np.nan
        x = self.rows()
        self.assertTrue(x.ew.isna().all())
        self.assertTrue(matched_dates(x).empty)
        self.assertEqual(yearly(x).iloc[0].unresolved, 1)
        for cash in [0, 50, 100]:
            y = self.rows({"A": (self.d[2], cash)})
            self.assertAlmostEqual(y.stock.iloc[0], cash / 100 - 1)
            self.assertEqual(yearly(y).iloc[0].total_loss, int(cash == 0))

    def test_no_entry(self):
        self.p.loc[self.d[1], "A"] = np.nan
        self.assertEqual(self.rows().state.iloc[0], "no_entry")
        self.assertEqual(yearly(self.rows()).iloc[0].entries, 1)

    def test_timing_only(self):
        x = self.rows()
        x["selected"] = False
        self.p.iloc[-1] = 110
        y = self.rows()
        y["day"] = self.d[1]
        d = matched_dates(pd.concat([x, y]))
        self.assertAlmostEqual(d.pooled.mean(), .05)
        self.assertAlmostEqual(d.selection.mean(), 0)
        self.assertAlmostEqual(d.timing[d.pick.notna()].mean(), .05)

    def test_hac(self):
        d = exchange().sessions_in_range("2024-05-01", "2024-05-15")
        x = pd.Series([1., 1., -1., -1.], d[[0, 1, 6, 7]])
        self.assertAlmostEqual(hac(x, d, 1)["se"], np.sqrt(6) / 4)
        self.assertTrue(np.isnan(hac(x, d, 5)["t"]))


class Signals(unittest.TestCase):
    def setUp(self):
        d = exchange().sessions_in_range("2020-01-01", "2024-04-15")
        rng = np.random.default_rng(80)
        self.p = pd.DataFrame(np.exp(rng.normal(.001, .002, (len(d), 2)).cumsum(0)),
                              index=d, columns=["A", "B"])
        self.s = pd.Series([{"A", "B"}], index=d[:1])
        ends = month_ends(d)
        self.f = pd.DataFrame(rng.normal(0, .01, (len(ends), 4)),
                              index=ends.to_period("M"), columns=["MKT", "SMB", "HML", "RF"])
        self.f["available"] = exchange().schedule.loc[ends, "close"].array

    def inputs(self, p):
        return p, self.s, self.f, p * 0 + 60, p * 0, p < 0, 20

    def test_prefix(self):
        h = watch_history(*self.inputs(self.p))
        self.assertEqual(h["watch"].iloc[-1].sum(), 1)
        for day in ["2024-03-15", "2024-03-28", "2024-04-15"]:
            live = watch_live(*self.inputs(self.p.loc[:day]))
            for key, frame in h.items():
                pd.testing.assert_series_equal(frame.loc[day], live[key], check_names=False)

    def test_expiry(self):
        self.f.loc["2024-02", "available"] = pd.Timestamp("2024-04-01", tz="UTC")
        h = watch_history(*self.inputs(self.p))
        self.assertTrue(h["rm"].loc["2024-03-27"].notna().all())
        self.assertTrue(h["rm"].iloc[-1].isna().all())
        self.assertFalse(h["watch"].iloc[-1].any())

    def test_rank_universe(self):
        self.s.loc[self.p.index[-1]] = {"B"}
        _, rank = residual(self.p, self.s, self.f)
        self.assertTrue(np.isnan(rank.A.iloc[-1]))
        self.assertEqual(rank.B.iloc[-1], 50)


class Report(unittest.TestCase):
    def test_waterfall(self):
        c = pd.read_csv("phase1/coverage.csv", index_col=0)
        x = pd.read_csv("phase1/exceptions.csv", parse_dates=["day"])
        d = pd.read_csv("phase1/dates.csv")
        self.assertTrue((c.members == c.eligible_resolved + x.groupby(x.day.dt.year).size()).all())
        self.assertTrue((c.selected == c.resolved + c.no_entry + c.pending + c.unresolved).all())
        self.assertEqual(len(d), 92)
        self.assertEqual(set(d.day).intersection(x.loc[x.state == "unresolved", "day"]
                                                .dt.strftime("%Y-%m-%d")), set())
        np.testing.assert_allclose(d.selection + d.timing, d.pooled, atol=1e-9)
        self.assertAlmostEqual(d.selection.mean(), -.00466275676)
