from io import StringIO
import unittest

import numpy as np
import pandas as pd

from research.recovery import at_date, bind, crosswalk, evaluate, normalize
from research.timebase import exchange


class Identities(unittest.TestCase):
    def setUp(self):
        self.book = crosswalk()

    def test_evidence_and_bounds(self):
        for key, value in [("evidence", ""), ("evidence", self.book.iloc[1].evidence),
                           ("status", "inferred"), ("valid_to", ""), ("valid_to", "2000-01-01"),
                           ("cik", ""), ("share_class", "A")]:
            changed = self.book.copy()
            changed.loc[0, key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                crosswalk(StringIO(changed.to_csv(index=False)))

    def test_inclusive_conflicts(self):
        row = self.book.iloc[[0]].copy()
        for col in ["ticker", "source"]:
            other = row.copy()
            other["valid_from"] = row.valid_to
            other[col] = "DIFFERENT"
            with self.assertRaises(ValueError):
                crosswalk(StringIO(pd.concat([row, other]).to_csv(index=False)))
        other = self.book.iloc[[1]].copy()
        other["source"], other["column"] = "brk", "BRK-B"
        with self.assertRaises(ValueError):
            crosswalk(StringIO(pd.concat([row, other]).to_csv(index=False)))

    def test_kors(self):
        before = pd.Timestamp("2018-12-31")
        after = pd.Timestamp("2019-01-02")
        old = at_date(self.book, before)
        new = at_date(self.book, after)
        self.assertNotIn("CPRI", old)
        self.assertNotIn("KORS", new)
        self.assertEqual(old["KORS"], new["CPRI"])
        self.assertEqual(normalize(["KORS", "CPRI"], before, self.book), [new["CPRI"]])
        with self.assertRaises(ValueError):
            normalize(["CPRI", "CPRI"], after, self.book)

    def test_no_successor_fill(self):
        book = self.book[self.book.ticker.isin(["BBT", "TFC"])]
        days = pd.to_datetime(["2019-12-05", "2019-12-06", "2019-12-09"])
        source = pd.DataFrame({"BBT": [50, 60, 70], "TFC": [1, 2, 3]}, index=days)
        result = bind(book, {"old": source}, days)
        np.testing.assert_allclose(result.iloc[:, 0], [50., np.nan, np.nan])
        edited = book.copy()
        edited.loc[edited.ticker == "TFC", ["column", "source"]] = ["TFC", "old"]
        with self.assertRaises(ValueError):
            bind(edited, {"old": source}, days)

    def test_combination_boundary(self):
        before = at_date(self.book, pd.Timestamp("2017-06-30"))
        self.assertNotIn("BHGE", before)
        self.assertEqual(normalize(["BHGE"], pd.Timestamp("2017-06-30"), self.book), ["unverified:BHGE"])
        prior = at_date(self.book, pd.Timestamp("2019-10-17"))
        later = at_date(self.book, pd.Timestamp("2019-10-18"))
        self.assertEqual(prior["BHGE"], later["BKR"])
        self.assertNotEqual(prior["CBS"], prior["VIAB"])
        self.assertNotEqual(prior["BBT"], prior["STI"])


class Recovery(unittest.TestCase):
    def test_future_gap(self):
        days = exchange().sessions_in_range("2017-01-01", "2019-01-01")
        p = pd.DataFrame(dict(A=np.arange(len(days)) + 100., B=100.), index=days)
        lists = pd.Series(["A,B"], index=days[[252]])
        a = evaluate(p, lists)[0].iloc[0]
        self.assertAlmostEqual(a.pick, 416/353 - 1)
        p.iloc[316, 0] = np.nan
        b = evaluate(p, lists)[0].iloc[0]
        self.assertEqual((a.eligible, a.picks, b.entered), (2, 1, 1))
        self.assertEqual(b.unresolved, 1)
        self.assertTrue(np.isnan(b.spread))

    def test_unmatched(self):
        x = pd.read_csv("recovery/unmatched.csv", index_col=0)
        self.assertEqual((len(x), x.member_months.sum()), (107, 5279))
        np.testing.assert_array_equal(x.iloc[:, 4:9].sum(axis=1), x.member_months)
        self.assertEqual(x.loc["KORS", "duplicate_label"], 32)
        self.assertEqual(x.loc["BHGE", "unresolved_identity"], 66)
        self.assertEqual(x.loc["BRK.B", "available"], 99)

    def test_attribution(self):
        x = pd.read_csv("recovery/stage_spreads.csv", index_col=0)
        report = pd.read_csv("recovery/attribution.csv", index_col=0)
        archived = pd.read_csv("phase1/dates.csv", index_col=0)
        np.testing.assert_allclose(x.baseline.dropna(), archived.selection, atol=1e-10)
        np.testing.assert_allclose(x.baseline, x.deduplicated, atol=1e-12)
        self.assertEqual(len(x.dropna()), 89)
        self.assertAlmostEqual(report.step_pp.sum(), (x.dropna().RHI-x.dropna().baseline).mean()*100)
        self.assertEqual(x.index[x.baseline.isna() & x.RHI.notna()].tolist(),
                         ["2019-03-29", "2019-04-30", "2019-05-31"])

    def test_coverage(self):
        c = pd.read_csv("recovery/annual.csv", index_col=0)
        orig = pd.read_csv("phase1/coverage.csv", index_col=0)
        delta = pd.read_csv("recovery/impact.csv")
        self.assertEqual(c.members.sum(), orig.members.sum()-32)
        self.assertEqual(c.eligible.sum(), orig.eligible.sum()+delta.delta_eligible.sum())
        gaps = pd.read_csv("recovery/exceptions.csv")
        self.assertEqual(c.unresolved.sum(), gaps.state.eq("missing_exit").sum())
        self.assertEqual(c.resolved.sum(), c.entered.sum()-gaps.selected.sum())
        x = pd.read_csv("recovery/extension.csv")
        self.assertLessEqual(x.day.max(), "2026-08-18")
        self.assertTrue((x.full_253 <= x.price).all())
