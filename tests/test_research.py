import unittest

import numpy as np
import pandas as pd

import etf_backtest
import sp500_backtest
import sp500_screener
import watchlist
from research.data import action_return, filing_snapshot, market_cap, membership
from research.events import matched
from research.factors import history, live, percentile


class Research(unittest.TestCase):
    def setUp(self):
        self.days = pd.to_datetime(["2024-05-24", "2024-05-28", "2024-05-29", "2024-05-30"])
        self.p = pd.DataFrame(dict(A=[50, 100, 150, 120], B=[1, 1, 1, 1],
                                   SPY=[40, 50, 51, 55], RSP=[20, 25, 24, 24]), index=self.days)
        self.mask = pd.DataFrame(True, index=self.days, columns=["A", "B"])

    def event(self):
        return matched(self.p, self.mask, self.mask, 2).iloc[0]

    def test_calendar_and_benchmarks(self):
        e = self.event()
        self.assertEqual((e.entry, e.exit), (self.days[1], self.days[3]))
        for key, value in dict(stock=.2, excess_SPY=.1, excess_RSP=.24,
                               excess_ew=.1, downside=0, drawdown=-.2).items():
            self.assertAlmostEqual(e[key], value)
        self.assertEqual(matched(self.p, self.mask, self.mask, 2).iloc[-1].status, "pending")

    def test_missing_exit(self):
        self.p.loc[self.days[-1], "B"] = np.nan
        e = self.event()
        self.assertTrue(np.isnan(e.ew))
        self.assertEqual((e.expected, e.observed), (2, 1))
        self.p.loc[self.days[1], "A"] = 0
        self.assertEqual(self.event().status, "missing_endpoint")

    def test_gap(self):
        self.p.loc[self.days[2], "A"] = np.nan
        self.p.loc[self.days[1], "SPY"] = np.nan
        e = self.event()
        self.assertEqual(e.status, "incomplete_path")
        self.assertTrue(np.isnan(e.drawdown) and np.isnan(e.excess_SPY))
        self.assertAlmostEqual(e.stock, .2)

    def test_actions(self):
        self.assertEqual(market_cap(50, 10, [2]), market_cap(100, 10, []))
        with self.assertRaises(ValueError):
            market_cap(50, 10, [np.nan])
        # $100 pre-split, then $50 post-split, then $49 plus a $1 dividend.
        # Vendor total-return index stays flat. Do not credit cash twice.
        returns = [action_return(100, 50, 2, 0), action_return(50, 49, 1, 1)]
        self.assertEqual(returns, [0, 0])
        self.assertAlmostEqual(action_return(100, 54, 2, 1), .1)
        self.p["A"] = 98 * np.cumprod([1, 1, *(1 + r for r in returns)])
        self.assertEqual(self.event().stock, 0)

    def test_members(self):
        sets = pd.Series([{"A"}, {"B"}], index=self.days[[0, 2]])
        self.assertEqual(membership(self.days, sets).A.tolist(), [True, True, False, False])
        with self.assertRaises(ValueError):
            membership(self.days, sets.iloc[1:])
        with self.assertRaises(ValueError):
            membership(self.days[::-1], sets)

    def test_filing(self):
        rows = [dict(end="2024-03-31", val=v, filed=f, form="10-Q")
                for v, f in [(10, "2024-05-23"), (20, "2024-05-24"), (99, "")]]
        facts = {"facts": {"us-gaap": {"StockholdersEquity": {"units": {"USD": rows}}}}}
        for day, expected in [("2024-05-24", 10), ("2024-05-28", 20)]:
            self.assertEqual(filing_snapshot(facts, day)["bs"]["equity"], expected)

    def test_ranks(self):
        x = pd.DataFrame([[1, 1, 3, np.nan], [1, np.nan, np.inf, np.nan]])
        np.testing.assert_allclose(percentile(x), [[25, 25, 100, np.nan],
                                                   [50, np.nan, np.nan, np.nan]])

    def test_prefix(self):
        d = pd.bdate_range("2020-01-01", periods=270)
        p = pd.DataFrame(dict(A=np.arange(270.) + 100, B=10.), index=d)
        sets = pd.Series([{"A", "B"}, {"B"}], index=d[[0, 260]])
        snapshot = live(p.iloc[:253], d[:253], sets.iloc[:1])
        p.iloc[253:, 0] = 900
        replay = history(p, d, sets)
        for k in replay:
            pd.testing.assert_series_equal(snapshot[k], replay[k].iloc[252], check_names=False)
        self.assertAlmostEqual(snapshot.at["A", "M12_1"], 2.31)
        self.assertFalse(snapshot.at["B", "eligible"])
        self.assertFalse(replay["eligible"].iloc[:252].any().any())
        p.iloc[100, 0] = np.nan
        self.assertFalse(live(p, d[:253], sets).at["A", "eligible"])


class Legacy(unittest.TestCase):
    def test_etf_timing(self):
        d = pd.date_range("2024-01-02", periods=2)
        w = etf_backtest.to_daily(pd.Series([1.], index=d[:1]), d)
        self.assertAlmostEqual((w * pd.Series([100., 110.], index=d).pct_change()).iloc[1], .1)

    def test_missing_residual(self):
        self.assertTrue(watchlist.qualifies({"stage": "Stage 2"}, {"Quality": 60}, 20)[0])

    def test_buy_score(self):
        p = pd.DataFrame({"A": np.arange(300.) + 100}, index=pd.bdate_range("2020", periods=300))
        score, _, _ = sp500_backtest.buy_score(
            p, p.rolling(50).mean(), p.rolling(200).mean(), sp500_backtest.rsi(p))
        current, _ = sp500_screener.compute_signals(p, p, p, p)
        self.assertEqual(score.iloc[-1, 0], 50)
        self.assertEqual(current.at["A", "Buy Score"], 50)
