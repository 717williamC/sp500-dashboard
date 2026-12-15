"""All quotes, scores and cash flows in this suite are invented fixtures."""
import unittest

import numpy as np
import pandas as pd

from research.portfolio.allocation import allocate, monthly
from research.portfolio.engine import Action, simulate
from research.portfolio.metrics import compare
from research.portfolio.strategies import CANDIDATES
from research.portfolio.validation import folds, monthly_factors, block_interval, holm
from research.timebase import exchange


class Accounting(unittest.TestCase):
    def setUp(self):
        self.d = exchange().sessions_in_range("2024-05-23", "2024-05-31")
        self.p = pd.DataFrame({"A": [50., 100., 110., 99., 99., 99.], "B": 50.}, index=self.d)
        self.t = pd.DataFrame({"A": [1.]}, index=self.d[:1])

    def book(self, *events, **kwargs):
        return simulate(self.p, self.t, initial=1000., bps=0, actions=events, **kwargs).net

    def test_next_close(self):
        b = self.book()
        np.testing.assert_allclose(b.daily.nav, [1000, 1000, 1100, 990, 990, 990])
        self.assertEqual(self.d[2], pd.Timestamp("2024-05-28"))
        self.assertEqual(b.trades.fill.iloc[0], self.d[1])
        self.assertEqual(b.trades.shares.iloc[0], 10)

    def test_next_open(self):
        opens = self.p.copy()
        opens.iloc[1, 0] = 80
        b = self.book(execution="next_open", opening=opens)
        self.assertEqual(b.shares.A.iloc[1], 12.5)
        self.assertEqual(b.daily.nav.iloc[1], 1250.)
        with self.assertRaises(ValueError):
            self.book(execution="next_open")

    def test_prefix(self):
        b = self.book()
        self.p.iloc[4:, 0] = 10000
        self.t.loc[self.d[3]] = 0.
        pd.testing.assert_frame_equal(self.book().daily.iloc[:4], b.daily.iloc[:4])

    def test_monthly_drift(self):
        d = exchange().sessions_in_range("2024-01-31", "2024-03-04")
        p = pd.DataFrame(100., index=d, columns=["A", "B"])
        p.loc["2024-02-02":, "A"] = 200
        t = monthly(p)
        self.assertEqual(list(t.index.day), [31, 29])
        b = simulate(p, t, initial=1000, bps=0).net
        self.assertAlmostEqual(b.weights.A.iloc[2], 2/3)
        self.assertEqual(b.shares.A.loc["2024-02-29"], 5.)
        self.assertEqual(b.shares.A.loc["2024-03-01"], 3.75)
        self.assertEqual(b.shares.B.loc["2024-03-01"], 7.5)
        self.assertEqual(b.daily.traded.loc["2024-03-01"], 500.)
        self.assertAlmostEqual(b.daily.turnover.loc["2024-03-01"], 1/3)

    def test_fees_and_switch(self):
        self.p["A"] = 100.
        self.t["B"] = 0.
        self.t.loc[self.d[1]] = [0., 1.]
        s = simulate(self.p, self.t, initial=1001)
        self.assertEqual(s.gross.daily.nav.iloc[-1], 1001)
        self.assertAlmostEqual(s.net.daily.nav.iloc[1], 1000)
        self.assertAlmostEqual(s.net.daily.fees.iloc[1], 1)
        # Sell 1000, pay 1, invest 999 inclusive of buy fee.
        self.assertAlmostEqual(s.net.daily.nav.iloc[2], 999/1.001)
        self.assertAlmostEqual(s.net.daily.traded.iloc[2], 1000 + 999/1.001)
        self.assertAlmostEqual(s.net.trades.fee.sum(), 1001 - s.net.daily.nav.iloc[-1])
        self.assertTrue((s.net.daily.cash >= 0).all())

    def test_cash_drag(self):
        self.t["A"] = .5
        rates = pd.Series([0., 0., .01, 0., 0., 0.], index=self.d)
        b = self.book(cash_returns=rates)
        self.assertEqual(b.daily.cash.iloc[2], 505)
        self.assertEqual(b.daily.nav.iloc[2], 1055)

    def test_split(self):
        self.p.iloc[2:, 0] = 50.
        b = self.book(Action(self.d[2], "A", "split", ratio=2))
        self.assertEqual(b.shares.A.iloc[2], 20)
        self.assertEqual(b.daily.nav.iloc[2], 1000)
        self.assertEqual(b.daily.turnover.iloc[2], 0)

    def test_dividend_entitlement_and_sale(self):
        self.t.loc[self.d[1]] = 0.
        self.p.iloc[2:, 0] = 98.
        b = self.book(Action(self.d[2], "A", "dividend", cash=2, pay=self.d[4]))
        self.assertEqual(b.daily.cash.iloc[2], 980)
        self.assertEqual(b.daily.receivable.iloc[3], 20)
        self.assertEqual(b.daily.cash.iloc[4], 1000)
        np.testing.assert_allclose(b.daily.nav, 1000)

    def test_no_ex_day_entitlement(self):
        b = self.book(Action(self.d[1], "A", "dividend", cash=20))
        self.assertEqual(b.daily.nav.iloc[1], 1000)

    def test_merger_with_existing_holding(self):
        self.t["A"], self.t["B"] = .5, .5
        self.p.iloc[2:, 0] = np.nan
        b = self.book(Action(self.d[2], "A", "merger", ratio=2, successor="B", cash=10, pay=self.d[2]))
        self.assertEqual(b.shares.B.iloc[2], 20)
        self.assertEqual(b.shares.A.iloc[2], 0)
        self.assertEqual(b.daily.nav.iloc[2], 1050)
        self.assertEqual(b.daily.cash.iloc[2], 50)

    def test_zero_recovery(self):
        b = self.book(Action(self.d[2], "A", "delist", cash=0))
        self.assertEqual(b.daily.nav.iloc[2], 0)
        self.assertEqual(b.daily["return"].iloc[2], -1)
        self.assertEqual(b.shares.A.iloc[2], 0)

    def test_missing_price_and_reappearance(self):
        self.p.iloc[2, 0] = 0.
        self.t.loc[self.d[1]] = 0.
        s = simulate(self.p, self.t, bps=0)
        self.assertEqual(s.net.shares.A.iloc[3], 1000)
        self.assertEqual(s.net.daily.order.iloc[2], "cancelled")
        self.assertTrue(pd.isna(s.net.daily.nav.iloc[2]))
        self.assertEqual(s.net.daily.nav.iloc[3], 99000)
        self.assertTrue(pd.isna(s.net.daily["return"].iloc[3]))
        with self.assertRaises(ValueError):
            compare(s, self.p[["B"]])

    def test_uncertain_events(self):
        for kind in ["dividend", "merger", "delist", "unknown", "split"]:
            with self.subTest(kind=kind):
                b = self.book(Action(self.d[2], "A", kind))
                self.assertTrue(b.daily.nav.iloc[2:].isna().all())
                self.assertEqual(b.shares.A.iloc[-1], 10)
                self.assertIn("unknown_" + kind + ":A", b.daily.issues.iloc[-1])

    def test_missing_successor(self):
        self.p.iloc[2:, 1] = np.nan
        b = self.book(Action(self.d[2], "A", "merger", cash=0, ratio=.5, successor="B"))
        self.assertEqual(b.shares.B.iloc[-1], 5)
        self.assertTrue(pd.isna(b.daily.nav.iloc[-1]))

    def test_missing_cash_flow(self):
        self.t["A"] = .5
        rates = pd.Series(0., index=self.d)
        rates.iloc[2] = np.nan
        self.assertTrue(self.book(cash_returns=rates).daily.nav.iloc[2:].isna().all())

    def test_reject_invalid(self):
        for w in [-.1, 1.1, np.nan, np.inf]:
            with self.assertRaises(ValueError):
                simulate(self.p, self.t * w)
        with self.assertRaises(ValueError):
            self.book(Action(self.d[1], "A", "split", ratio=0))
        with self.assertRaises(ValueError):
            self.book(*[Action(self.d[1], "A", "dividend", cash=1)] * 2)
        with self.assertRaises(ValueError):
            simulate(self.p.drop(self.d[2]), self.t)

    def test_cash_conservation(self):
        rng = np.random.default_rng(4)
        p = pd.DataFrame(rng.uniform(1, 100, (6, 4)), index=self.d, columns=list("ABCD"))
        t = pd.DataFrame(rng.dirichlet(np.ones(4), size=6), index=self.d, columns=p.columns)
        for bps in (0, 5, 10, 20):
            b = simulate(p, t, bps=bps).net
            pnl = (b.shares.shift() * p.diff()).sum(axis=1)
            np.testing.assert_allclose(b.daily.nav, 100000 + (pnl - b.daily.fees).cumsum())
            self.assertTrue((b.shares >= 0).all().all())


class Selection(unittest.TestCase):
    def test_cap(self):
        x = pd.Series(dict(A=60, B=20, C=10, D=10))
        sectors = pd.Series(dict(A="x", B="x", C="y", D="z"))
        w = allocate(x, method="factor", sectors=sectors, cap=.4)
        np.testing.assert_allclose(w, [.3, .1, .3, .3])
        w = allocate(x, count=3, cap=.25, sectors=sectors)
        np.testing.assert_allclose(w, [.125, .125, .25, 0])
        with self.assertRaises(ValueError):
            allocate(x, cap=.25, sectors=sectors.drop("B"))

    def test_tie_and_missing(self):
        scores = pd.Series(dict(Z=9., A=9., B=np.nan))
        self.assertEqual(allocate(scores, 1).A, 1.)
        with self.assertRaises(ValueError):
            allocate(-scores, method="factor")

    def test_strategy_contracts(self):
        self.assertEqual(set(CANDIDATES), set("ABCDEF"))
        for key, model in CANDIDATES.items():
            x = pd.DataFrame({k: [50., 50.] for k, _ in model.weights})
            if key == "E":
                with self.assertRaises(ValueError):
                    model.score(x)
                continue
            x.iloc[1, -1] = np.nan
            gates = pd.DataFrame({"uptrend": [True, True], "stabilized": [True, True]})
            result = model.score(x, gates)
            self.assertEqual(result.score.iloc[0], 50)
            self.assertFalse(result.eligible.iloc[1])
            self.assertLess(result.coverage.iloc[1], 1)
            if model.gate:
                self.assertFalse(model.score(x, ~gates).eligible.any())


class Metrics(unittest.TestCase):
    def setUp(self):
        self.d = exchange().sessions_in_range("2024-05-23", "2024-05-31")
        self.p = pd.DataFrame({"A": [50., 100., 110., 99., 99., 99.]}, index=self.d)
        self.t = pd.DataFrame({"A": [1.]}, index=self.d[:1])
        self.s = simulate(self.p, self.t, bps=0)
        self.b = pd.DataFrame(dict(SPY=[10., 10., 10.5, 9.975, 9.975, 9.975],
                                   RSP=10., Custom=20.), index=self.d)

    def test_hand_metrics(self):
        c = compare(self.s, self.b, window=2)
        m = c.summary.loc[("net", "SPY")]
        self.assertAlmostEqual(m.cagr, .99**(252/5)-1)
        self.assertAlmostEqual(m.max_drawdown, -.1)
        self.assertAlmostEqual(m.volatility, np.sqrt(.02/4*252))
        self.assertAlmostEqual(m.sharpe, 0.)
        self.assertAlmostEqual(m.sortino, 0.)
        self.assertAlmostEqual(m.tracking_error, np.sqrt(.005/4*252))
        self.assertAlmostEqual(m.information_ratio, 0.)
        self.assertAlmostEqual(m.beta, 2.)
        self.assertAlmostEqual(m.alpha, 0.)
        self.assertAlmostEqual(m.alpha_hac_se, 0.)
        self.assertEqual(m.turnover, 1.)
        self.assertAlmostEqual(c.nav.SPY.iloc[-1], 99750.)
        self.assertAlmostEqual(c.excess["net", "SPY"].iloc[1], .05)
        self.assertAlmostEqual(c.rolling["net", "SPY"].iloc[3], -.0075)
        self.assertAlmostEqual(c.annual.net.iloc[0], -.01)
        self.assertTrue(np.isnan(c.summary.loc[("net", "Custom"), "beta"]))

    def test_cash_adjusted(self):
        cash = pd.Series([0., 0., .01, .01, .01, .01], index=self.d)
        s = simulate(self.p, self.t, bps=0, cash_returns=cash)
        m = compare(s, self.b).summary.loc[("gross", "SPY")]
        # Cash is zero after the first trade. Relative to cash the sum is -4%.
        self.assertAlmostEqual(m.sortino, -.008 / np.sqrt((.11**2+2*.01**2)/5)*np.sqrt(252))
        self.assertAlmostEqual(m.sharpe, -.008/np.sqrt((.0204-5*.008**2)/4)*np.sqrt(252))

    def test_initial_loss(self):
        s = simulate(self.p, self.t, bps=100)
        self.assertAlmostEqual(compare(s, self.b).summary.loc[("net","RSP"),"max_drawdown"], -.1)
        flat = simulate(self.p*0+1, self.t, bps=100)
        self.assertAlmostEqual(compare(flat, self.b).summary.loc[("net","SPY"),"max_drawdown"],
                               1/1.01-1)

    def test_misalignment(self):
        for frame in [self.b.iloc[::-1], self.b.iloc[1:], self.b.mask(self.b == 10.5),
                      self.b.rename(columns={"RSP": "SPY"}), self.b*0]:
            with self.assertRaises(ValueError):
                compare(self.s, frame)


class Validation(unittest.TestCase):
    def setUp(self):
        self.d = exchange().sessions_in_range("2024-01-02", "2024-05-31")

    def test_fold_boundaries(self):
        d = self.d
        a, b = folds(d, [(d[30], d[50]), (d[60], d[90])], 5)
        self.assertEqual(a.train[-1], d[18])
        self.assertEqual(a.assessment[0], d[30])
        self.assertEqual(a.assessment[-1], d[44])
        self.assertEqual(b.train[-1], d[48])
        self.assertEqual(b.assessment[-1], d[84])
        self.assertEqual(d[d.get_loc(a.train[-1])+6], d[24])
        with self.assertRaises(ValueError):
            folds(d, [(d[30], d[50])], 5, embargo=4)
        with self.assertRaises(ValueError):
            folds(d, [(d[30], d[50]), (d[50], d[80])], 5)

    def test_deciles_ic(self):
        x = pd.DataFrame(np.tile(np.arange(10.), (len(self.d), 1)), index=self.d)
        y = -x/100
        bins, report = monthly_factors(x, y)
        np.testing.assert_equal(bins.iloc[0].tolist(), list(range(1, 11)))
        np.testing.assert_allclose(report.ic, -1)
        np.testing.assert_allclose(report.spread, -.09)
        y.loc[report.index[0], 9] = np.nan
        bins2, report2 = monthly_factors(x, y)
        pd.testing.assert_frame_equal(bins, bins2)
        self.assertTrue(np.isnan(report2.spread.iloc[0]))
        self.assertEqual(report2.paired.iloc[0], 9)
        x[0] = x[1]
        tied, _ = monthly_factors(x, y)
        self.assertTrue(tied[0].eq(tied[1]).all())

    def test_joint_blocks(self):
        data = pd.DataFrame({"a": np.arange(len(self.d), dtype=float)}, index=self.d)
        data["b"] = -data.a
        result = block_interval(data, 10, draws=100)
        pd.testing.assert_frame_equal(result, block_interval(data, 10, draws=100))
        self.assertAlmostEqual(result.lower.a, -result.upper.b)
        with self.assertRaises(ValueError):
            block_interval(data, len(data))

    def test_multiplicity(self):
        result = holm(pd.Series({"b": .03, "a": .01, "c": .04}))
        np.testing.assert_allclose(result, [.06, .03, .06])
        with self.assertRaises(ValueError):
            holm(pd.Series([np.nan, .02]))


class EdgeCases(unittest.TestCase):
    def setUp(self):
        self.days = exchange().sessions_in_range("2024-07-01", "2024-07-11")
        self.close = pd.DataFrame(10., index=self.days, columns=["A", "B"])
        self.target = pd.DataFrame({"A": [1.]}, index=self.days[:1])

    def test_cancelled_without_missing_nav(self):
        opens = self.close.copy()
        opens.iloc[1, 0] = np.nan
        s = simulate(self.close, self.target, execution="next_open", opening=opens)
        self.assertTrue(s.net.daily.nav.eq(100000).all())
        self.assertEqual(s.net.daily.order.iloc[1], "cancelled")
        self.assertTrue(s.net.trades.empty)
        with self.assertRaises(ValueError):
            compare(s, self.close)

    def test_newey_west(self):
        n = len(self.days)-1
        x = np.linspace(-.03, .03, n)
        y = np.sin(np.arange(n))*.01
        p = pd.DataFrame({"A": np.r_[1., np.cumprod(1+y)]}, index=self.days)
        b = pd.DataFrame({"SPY": np.r_[1., np.cumprod(1+x)]}, index=self.days)
        s = simulate(p, self.target, execution="next_open", opening=p*0+1, bps=0)
        m = compare(s, b, lags=2).summary.loc[("net", "SPY")]
        # With x centered, the intercept is mean(y) and its influence is residual/n.
        beta = (x @ y)/(x @ x)
        u = y - y.mean() - beta*x
        v = (u@u + 4/3*(u[1:]@u[:-1]) + 2/3*(u[2:]@u[:-2]))/n**2
        self.assertAlmostEqual(m.beta, beta)
        self.assertAlmostEqual(m.alpha, y.mean()*252)
        self.assertAlmostEqual(m.alpha_hac_se, np.sqrt(v)*252)

    def test_illiquid_receivable(self):
        t = self.target.copy()
        t.loc[self.days[1]] = 0.
        t["B"] = [0., 1.]
        e = Action(self.days[2], "A", "delist", cash=8, pay=self.days[4])
        s = simulate(self.close, t, actions=[e], bps=0)
        self.assertEqual(s.net.shares.B.iloc[2], 0)
        self.assertEqual(s.net.daily.nav.iloc[2], 80000)
        self.assertEqual(s.net.daily.cash.iloc[4], 80000)

    def test_no_repurchase_or_security_reuse(self):
        t = self.target.copy()
        t.loc[self.days[2]] = 1.
        e = Action(self.days[2], "A", "delist", cash=10, pay=self.days[2])
        s = simulate(self.close, t, actions=[e], bps=0)
        self.assertEqual(s.net.daily.order.iloc[3], "cancelled")
        with self.assertRaises(ValueError):
            simulate(self.close, t, actions=[e, Action(self.days[4], "A", "split", ratio=2)])

    def test_capped_cash(self):
        t = allocate(pd.Series(dict(A=1., B=2.)), method="factor",
                     sectors=pd.Series(dict(A="x", B="x")), cap=.25)
        s = simulate(self.close, pd.DataFrame([t], index=self.days[:1]), bps=0)
        self.assertAlmostEqual(s.net.daily.cash.iloc[1], 75000)
        self.assertAlmostEqual(s.net.weights.sum(axis=1).iloc[1], .25)

    def test_no_partial_month_signal(self):
        t = monthly(self.close)
        self.assertTrue(t.empty)
        self.assertTrue(simulate(self.close, t).net.trades.empty)
