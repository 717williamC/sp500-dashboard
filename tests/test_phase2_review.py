"""Synthetic adversarial review. No data retrieval."""
import statistics as stats
import unittest
from math import sqrt

import numpy as np
import pandas as pd

from research.portfolio.engine import Action, simulate
from research.portfolio.metrics import compare
from research.portfolio.validation import block_interval, folds, holm
from research.timebase import exchange, month_ends


class Review(unittest.TestCase):
    def setUp(self):
        self.d = exchange().sessions_in_range("2024-05-23", "2024-05-31")
        self.p = pd.DataFrame(10., index=self.d, columns=list("AB"))
        self.t = pd.DataFrame([[1., 0.], [0., 1.]], index=self.d[:2], columns=self.p.columns)

    def run_event(self, kind, **terms):
        event = Action(self.d[2], "A", kind, **terms)
        return simulate(self.p, self.t, actions=[event], initial=100, bps=0)

    def test_unknown_availability(self):
        for kind in ("delist", "merger", "dividend"):
            terms = dict(successor="B", ratio=.5) if kind == "merger" else {}
            s = self.run_event(kind, cash=8, **terms)
            for b in (s.net, s.gross):
                self.assertTrue(b.daily.receivable.iloc[2:].eq(80).all())
                self.assertTrue(b.daily.nav.iloc[2:].isna().all())
                self.assertIn("unknown_payment:A", b.daily.issues.iloc[2])
                self.assertEqual(b.daily.order.iloc[2], "cancelled")
                self.assertEqual(len(b.trades), 1)
            with self.assertRaises(ValueError):
                compare(s, self.p)

    def test_unsupported(self):
        for kind in ("spinoff", "contingent", "cash_in_lieu"):
            b = self.run_event(kind).net
            self.assertTrue(b.shares.A.iloc[2:].eq(10).all())
            self.assertTrue(b.daily.nav.iloc[2:].isna().all())
            self.assertEqual(b.daily.order.iloc[2], "cancelled")
            self.assertIn("unknown_" + kind + ":A", b.daily.issues.iloc[2])

    def test_false_is_not_zero_recovery(self):
        with self.assertRaises(ValueError):
            self.run_event("delist", cash=False)

    def test_delist_dates(self):
        for pay in [self.d[1], pd.Timestamp("2024-05-27")]:
            with self.assertRaises(ValueError):
                self.run_event("delist", cash=8, pay=pay)
        b = self.run_event("delist", cash=8, pay=self.d[2]).net
        self.assertEqual(b.shares.B.iloc[2], 8)
        b = self.run_event("delist", cash=8, pay=self.d[4]).net
        np.testing.assert_equal(b.daily.cash.tolist(), [100, 0, 0, 0, 80, 80])
        self.assertEqual(b.daily.order.iloc[2], "cancelled")
        self.assertIn("no_liquid_capital", b.daily.issues.iloc[2])
        self.assertTrue(b.shares.B.eq(0).all())
        b = self.run_event("delist", cash=8, pay=pd.Timestamp("2024-06-03")).net
        self.assertEqual(b.daily.receivable.iloc[-1], 80)
        self.assertEqual(b.daily.cash.iloc[-1], 0)
        self.assertEqual(b.daily.nav.iloc[-1], 80)

    def test_fee_dust_cannot_fund_an_order(self):
        event = Action(self.d[2], "A", "delist", cash=8, pay=self.d[4])
        for rate in (10, 37, 100):
            b = simulate(self.p, self.t, actions=[event], bps=rate).net
            self.assertEqual(b.daily.cash.iloc[1], 0)
            self.assertEqual(b.daily.order.iloc[2], "cancelled")
            self.assertEqual(len(b.trades), 1)

    def test_liquid_merger(self):
        self.t.iloc[1] = [0., .5]
        self.t.loc[self.d[3]] = [0., 1.]
        s = self.run_event("merger", ratio=.8, successor="B", cash=2, pay=self.d[4])
        self.assertEqual(s.weight_basis, "liquid")
        b = s.net
        np.testing.assert_allclose(b.daily.nav, 100)
        np.testing.assert_allclose(b.shares.B, [0, 0, 4, 4, 10, 10])
        np.testing.assert_allclose(b.daily.cash, [100, 0, 40, 40, 0, 0])
        np.testing.assert_allclose(b.daily.turnover, [0, 1, .4, 0, .6, 0])
        self.assertAlmostEqual(b.weights.B.iloc[2], .4)
        with self.assertRaises(ValueError):
            simulate(self.p, self.t, weight_basis="total_nav")

    def test_retired_target(self):
        self.t.iloc[1] = [.5, .5]
        b = self.run_event("merger", ratio=.8, successor="B", cash=2, pay=self.d[2]).net
        self.assertEqual(b.daily.order.iloc[2], "cancelled")
        self.assertIn("no_fill:A", b.daily.issues.iloc[2])
        self.assertEqual(b.shares.B.iloc[2], 8)
        self.assertEqual(b.daily.cash.iloc[2], 20)

    def test_ex_dividend_and_reversal(self):
        self.p.loc[self.d[2]:, "A"] = 8.
        self.t.loc[self.d[2]] = [1., 0.]
        for timing in ("next_open", "next_close"):
            opens = self.p.copy()
            opens.iloc[2, 0] = 7.
            event = Action(self.d[2], "A", "dividend", cash=2, pay=self.d[4])
            b = simulate(self.p, self.t, initial=100, bps=0, opening=opens,
                         execution=timing, actions=[event]).net
            liquid = 70 if timing == "next_open" else 80
            self.assertEqual(b.shares.B.iloc[2], liquid / 10)
            self.assertEqual(b.shares.A.iloc[3], liquid / 8)
            self.assertEqual(b.daily.nav.iloc[2], liquid + 20)
            self.assertEqual(b.daily.cash.iloc[4], 20)
            self.assertEqual(b.daily.receivable.iloc[4], 0)

    def test_split_then_missing_open(self):
        self.p.loc[self.d[2]:, "A"] = 5.
        opens = self.p.copy()
        opens.iloc[2, 1] = np.nan
        b = simulate(self.p, self.t, initial=100, bps=0, execution="next_open",
                     opening=opens, actions=[Action(self.d[2], "A", "split", ratio=2)]).net
        self.assertEqual(b.daily.order.iloc[2], "cancelled")
        self.assertTrue(b.shares.A.iloc[2:].eq(20).all())
        np.testing.assert_allclose(b.daily.nav, 100)

    def test_timing(self):
        levels = pd.DataFrame({"SPY": [10, 11, 12, 15, 15, 15], "RSP": 10.}, index=self.d)
        opens = levels.copy()
        opens.iloc[2, 0] = 10
        cash = pd.Series([0., .01, .02, 0., 0., 0.], index=self.d)
        for timing in ("next_open", "next_close"):
            s = simulate(self.p, self.t.iloc[1:], initial=100, bps=0, cash_returns=cash,
                         opening=self.p, execution=timing)
            full = compare(s, levels)
            self.assertEqual(full.benchmark_mode, "fully_invested")
            self.assertAlmostEqual(full.nav.SPY.iloc[2], 120)
            kw = dict(benchmark_mode="execution_matched")
            if timing == "next_open":
                with self.assertRaises(ValueError):
                    compare(s, levels, **kw)
                kw["benchmark_opens"] = opens
            matched = compare(s, levels, **kw)
            self.assertEqual(matched.entry, self.d[2])
            self.assertEqual(matched.excess.attrs["benchmark_mode"], "execution_matched")
            self.assertTrue(matched.summary.auction.eq(timing).all())
            factor = 1.2 if timing == "next_open" else 1
            x = 103.02 * factor
            np.testing.assert_allclose(matched.nav.SPY, [100, 101, x, 1.25*x, 1.25*x, 1.25*x])
            self.assertAlmostEqual(matched.excess["net", "SPY"].iloc[1], 1.02*(1-factor))
            self.assertAlmostEqual(full.excess["net", "SPY"].iloc[0], -.09)
            with self.assertRaises(ValueError):
                compare(s, levels, benchmark_opens=opens)
        with self.assertRaises(ValueError):
            compare(simulate(self.p, self.t*0), levels, benchmark_mode="execution_matched")

    def test_random_books(self):
        rng = np.random.default_rng(312)
        d = exchange().sessions_in_range("2024-01-02", "2024-04-30")
        p = pd.DataFrame(rng.uniform(8, 12, (len(d), 3)), index=d, columns=list("ABC"))
        t = pd.DataFrame(rng.dirichlet([1]*4, len(d))[:, :3], index=d, columns=p.columns)
        rates = pd.Series(rng.uniform(-.001, .002, len(d)), index=d)
        rates.iloc[0] = 0
        actions = [Action(d[i], "A", "dividend", cash=.5, pay=d[i+5])
                   for i in range(2, len(d)-5, 4)]
        for timing in ("next_close", "next_open"):
            fill = p if timing == "next_close" else p * rng.uniform(.9, 1.1, p.shape)
            s = simulate(p, t, bps=37, actions=actions, opening=fill,
                         cash_returns=rates, execution=timing)
            for b, fee in [(s.net, .0037), (s.gross, 0.)]:
                before = b.shares.shift(fill_value=0.)
                change = (b.shares - before) * fill
                volume = change.abs().sum(axis=1)
                claims = pd.Series(0., index=d)
                for e in actions:
                    claims[e.day] = before.A[e.day] * .5
                paid = claims.shift(5, fill_value=0.)
                due = (claims-paid).cumsum()
                cash = b.daily.cash.shift(fill_value=100000.) * (1+rates) + paid
                pre = cash + (before * fill).sum(axis=1)
                np.testing.assert_allclose(b.daily.fees, volume*fee)
                np.testing.assert_allclose(b.daily.turnover, volume/(pre+due))
                np.testing.assert_allclose(b.daily.cash, cash-change.sum(axis=1)-volume*fee)
                np.testing.assert_allclose(b.daily.nav, pre-volume*fee+due+
                                           (b.shares*(p-fill)).sum(axis=1))
                self.assertTrue(b.daily.cash.ge(0).all())

    def test_reference_metrics(self):
        self.p.A = [10, 10, 11, 9, 10, 9.5]
        s = simulate(self.p, self.t.iloc[:1], initial=101, bps=100)
        levels = pd.DataFrame({"M": [10, 10, 10.5, 10, 11, 10]}, index=self.d)
        row = compare(s, levels).summary.loc["net", "M"]
        r = [-1/101, .1, -2/11, 1/9, -.05]
        b = [0, .05, -1/21, .1, -1/11]
        active = [i-j for i, j in zip(r, b)]
        fit = stats.linear_regression(b, r)
        self.assertAlmostEqual(row.beta, fit.slope)
        self.assertAlmostEqual(row.alpha, 252*fit.intercept)
        self.assertAlmostEqual(row.volatility, sqrt(252)*stats.stdev(r))
        self.assertAlmostEqual(row.sharpe, sqrt(252)*stats.mean(r)/stats.stdev(r))
        downside = sqrt(stats.mean(min(0, x)**2 for x in r))
        self.assertAlmostEqual(row.sortino, sqrt(252)*stats.mean(r)/downside)
        self.assertAlmostEqual(row.information_ratio, sqrt(252)*stats.mean(active)/stats.stdev(active))
        self.assertAlmostEqual(row.max_drawdown, -2/11)
        self.assertAlmostEqual(row.cagr, (95/101)**(252/5)-1)
        self.assertAlmostEqual(row.turnover, 100/101)

    def test_maturity(self):
        d = exchange().sessions_in_range("2024-01-02", "2024-05-31")
        for h in (1, 5, 10):
            f, = folds(d, [(d[40], d[41+h])], h, embargo=12)
            self.assertEqual(list(f.assessment), [d[40]])
            self.assertEqual(d.get_loc(f.train[-1])+1+h, 27)
            with self.assertRaises(ValueError):
                folds(d, [(d[40], d[40+h])], h)

    def test_bootstrap_grid_and_reference(self):
        d = month_ends(exchange().sessions_in_range("2024-01-02", "2024-07-31"))
        data = pd.DataFrame({"x": range(7)}, index=d)
        result = block_interval(data, 3, grid="monthly", draws=100, seed=33)
        rng = np.random.default_rng(33)
        samples = []
        for _ in range(100):
            rows = [(start+k)%7 for start in rng.integers(7, size=3) for k in range(3)]
            samples.append(sum(rows[:7])/7)
        np.testing.assert_allclose(result.loc["x", ["lower", "upper"]],
                                   np.quantile(samples, [.025, .975]))
        for frame, grid in [(data.drop(d[2]), "monthly"), (self.p.drop(self.d[2]), "daily")]:
            with self.assertRaises(ValueError):
                block_interval(frame, 2, grid=grid)

    def test_family(self):
        p = pd.Series({"a": .02, "b": .02})
        np.testing.assert_allclose(holm(p, family=["b", "a"]), .04)
        with self.assertRaises(ValueError):
            holm(p, family=["a", "b", "c"])
        with self.assertRaises(ValueError):
            holm(p > 0)

    def test_zero_capital_never_enters_solver(self):
        from unittest.mock import patch
        rates = pd.Series([0., -1., 0., 0., 0., 0.], index=self.d)
        with patch("research.portfolio.engine._rebalance", side_effect=AssertionError):
            s = simulate(self.p, self.t, cash_returns=rates)
        for book in (s.net, s.gross):
            self.assertTrue(book.daily.order.iloc[1:3].eq("cancelled").all())
            self.assertTrue(book.shares.eq(0).all().all())
            self.assertTrue(book.daily.cash.iloc[1:].eq(0).all())
            self.assertTrue(book.trades.empty)

    def test_cancel_matches_no_order_after_settlement_and_split(self):
        p = self.p.copy()
        p.iloc[3, 1] = np.nan
        t = self.t.iloc[:1].copy()
        t.iloc[0] = [.5, 0.]
        actions = [Action(self.d[2], "A", "dividend", cash=2, pay=self.d[3]),
                   Action(self.d[3], "A", "split", ratio=2)]
        rates = pd.Series([0., 0., 0., .1, 0., 0.], index=self.d)
        for timing in ("next_open", "next_close"):
            kw = dict(initial=100, bps=25, actions=actions, cash_returns=rates,
                      execution=timing, opening=p)
            control = simulate(p, t, **kw)
            order = pd.concat([t, self.t.iloc[1:].set_axis(self.d[2:3])])
            actual = simulate(p, order, **kw)
            # Five shares become ten. $50 cash earns $5 before $10 settles.
            self.assertEqual(actual.gross.shares.A.iloc[3], 10)
            self.assertAlmostEqual(actual.gross.daily.cash.iloc[3], 65)
            for b, ref in [(actual.net, control.net), (actual.gross, control.gross)]:
                self.assertEqual(b.daily.order.iloc[3], "cancelled")
                pd.testing.assert_frame_equal(b.shares, ref.shares)
                pd.testing.assert_frame_equal(b.trades, ref.trades)
                cols = ["cash", "receivable", "fees", "turnover", "traded", "nav"]
                pd.testing.assert_frame_equal(b.daily[cols], ref.daily[cols])
