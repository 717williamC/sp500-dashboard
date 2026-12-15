"""Deterministic, fictional data. Run as a module to emit the reconciliation."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd

from research.daily import pilot as p
from research.daily.__main__ import audit
from research.daily.source import ingest, sec_packet, exchange

T = pd.Timestamp("2024-05-24")
CAL = exchange()
DAYS = CAL.sessions_window(T, -126)
ENTRY = CAL.next_session(T)
EXIT = CAL.session_offset(ENTRY, 21)


def seal(m, rows, **extra):
    files = dict(prices=p.canonical(rows), **extra)
    m["sources"] = {k: sha256(v).hexdigest() for k, v in files.items()}
    return dict(manifest=p.canonical(m), **files)


def fixture(days=DAYS, n=32):
    rng = np.random.default_rng(3102)
    ids = ["SPY", "RSP", "XLK", "XLE"] + [f"S{i:02}" for i in range(n)]
    roster = {}
    market, a, b = rng.normal(0, 0.01, (3, len(days)))
    rows = []
    for i, k in enumerate(ids):
        sector = "Energy" if i % 2 else "Technology"
        role = "benchmark" if i < 2 else ("sector" if i < 4 else "stock")
        roster[k] = dict(
            symbol=k,
            role=role,
            sector=sector,
            etf="XLE" if i % 2 else "XLK",
            issuer="issuer" + k,
            verified=True,
            **{"class": "A", "from": "2020-01-01", "to": "2025-12-31"},
        )
        noise = rng.normal(0, 0.008, len(days))
        y = (
            [market, market + noise, market + a, market + b][i]
            if i < 4
            else market + (a if i % 2 == 0 else b) + noise
        )
        for d, v in zip(days, 100 * np.exp(np.cumsum(y))):
            rows.append(
                dict(
                    id=k,
                    symbol=k,
                    date=str(d.date()),
                    origin=str(d.date()),
                    close=float(v),
                    level=float(v),
                    dividend=0,
                    split=1,
                    event="none",
                    actions_verified=True,
                    basis="verified_total_return",
                )
            )
    stamp = (CAL.session_close(days[-1]) + pd.Timedelta(minutes=10)).isoformat()
    m = dict(
        schema="daily-1",
        kind="synthetic",
        currency="USD",
        universe=roster,
        start=str(days[0].date()),
        end=str(days[-1].date()),
        provider="fictional",
        license="synthetic",
        identity_evidence="fixture",
        action_evidence="fixture",
        method="raw closes and verified reinvested levels",
        published=stamp,
        retrieved=stamp,
    )
    return m, rows


def demo():
    m, rows = fixture()
    rows.pop()
    rows[-126]["origin"] = None
    rows[-252]["basis"] = "price_adjusted"
    return p.paired(ingest(seal(m, rows)))


class Daily(unittest.TestCase):
    def test_repeat_and_actions(self):
        m, rows = fixture(DAYS[-3:], 1)
        for q, v, d, s in zip(rows[-3:], [100, 100, 49], [0, 0, 1], [1, 1, 2]):
            q.update(
                level=100,
                close=v,
                split=s,
                dividend=d,
                event="ordinary" if d else "none",
            )
        self.assertFalse(ingest(seal(m, rows)).problems)
        for changes in [
            dict(dividend=-1),
            dict(split=0),
            dict(close=48),
            dict(event="merger"),
            dict(actions_verified=False),
            dict(symbol="X"),
            dict(origin=rows[-2]["date"]),
            dict(close=None),
        ]:
            panel = ingest(seal(m, rows[:-1] + [rows[-1] | changes]))
            self.assertIn("S00", panel.problems)

    def test_calendar_and_identity(self):
        m, rows = fixture(DAYS[-3:], 1)
        for bad in [
            dict(date="2024-05-25"),
            dict(id="unknown"),
            dict(date=rows[-2]["date"]),
        ]:
            with self.assertRaises(ValueError):
                ingest(seal(m, rows[:-1] + [rows[-1] | bad]))
        m["universe"]["S00"]["from"] = "2024-05-24"
        self.assertEqual(len(ingest(seal(m, rows)).problems["S00"]), 2)
        files = seal(m, rows)
        with self.assertRaises(ValueError):
            ingest(files | {"prices": b"[]"})

    def test_source_evidence(self):
        m, rows = fixture(DAYS[-2:], 1)
        m.update(kind="research", identity_evidence="ids", action_evidence="actions")
        with self.assertRaisesRegex(ValueError, "original evidence"):
            audit(seal(m, rows))
        extra = dict(vendor=b"test", ids=b"test", actions=b"test")
        self.assertIn("excluded", audit(seal(m, rows, **extra))["fundamentals"]["S00"])
        m["universe"]["S00"]["issuer"] = "issuerSPY"
        with self.assertRaisesRegex(ValueError, "economic security"):
            audit(seal(m, rows, **extra))

    def test_untrusted_claims(self):
        m, rows = fixture(n=1)
        m.update(
            kind="research",
            identity_evidence="ids",
            action_evidence="actions",
            independently_reconciled=True,
        )
        files = seal(m, rows, vendor=b"test", ids=b"test", actions=b"test")
        report = audit(files)
        self.assertNotIn("picks", report)
        self.assertNotIn("provider", report)
        evidence = report["coverage"]["evidence"]
        self.assertEqual(evidence["status"], "unresolved")
        self.assertEqual(evidence["independently_reconciled"], [])
        self.assertEqual(report["coverage"]["usable"]["S00"], 0)
        self.assertEqual(evidence["internally_consistent_rows"]["S00"], 126)
        with self.assertRaisesRegex(ValueError, "coverage only"):
            p.paired(ingest(files))

    def test_costs_independent(self):
        wealth = dict(basket=1.1, SPY=1.0, RSP=0.8, eligible=1.2)
        costs = dict(basket=(1000, 1000), SPY=(0, 0), RSP=(0, 500), eligible=(2000, 0))
        report = p.terminal(wealth, costs)
        # 1.10/1.10 x .90 = .90. SPY stays 1, RSP pays .04, eligible ends at 1.
        for k, v in dict(basket=0.9, SPY=1, RSP=0.76, eligible=1).items():
            leg = report["legs"][k]
            self.assertAlmostEqual(leg["gross_wealth"], wealth[k])
            self.assertAlmostEqual(leg["net_wealth"], v)
            self.assertAlmostEqual(leg["net_return"], v - 1)
        self.assertAlmostEqual(report["excess"]["SPY"], -0.1)
        self.assertAlmostEqual(report["excess"]["RSP"], 0.14)
        self.assertAlmostEqual(report["excess"]["eligible"], -0.1)

    def test_equal_fee_identity(self):
        for basket in (1.0, 0.75, 1.25):
            wealth = dict(basket=basket, SPY=1.0, RSP=0.8, eligible=1.2)
            for bp in (0, 5, 25, 100):
                report = p.terminal(wealth, dict.fromkeys(wealth, (bp, bp)))
                for k, x in report["excess"].items():
                    self.assertAlmostEqual(
                        x, (basket - wealth[k]) * (10000 - bp) / (10000 + bp)
                    )
        for missing in (None, 0, float("nan")):
            with self.assertRaises(ValueError):
                p.terminal(wealth | dict(SPY=missing), dict.fromkeys(wealth, (0, 0)))

    def test_common_sample(self):
        report = demo()
        published = Path(__file__).resolve().parents[1] / "PHASE3_DAILY_COVERAGE.json"
        saved = json.loads(published.read_bytes())
        self.assertEqual(report["ranking"], saved["ranking"])
        self.assertAlmostEqual(report["spearman"], saved["spearman"])
        self.assertEqual(report["paired"], 29)
        self.assertEqual(set(report["excluded"]), {"S29", "S30", "S31"})
        self.assertEqual(
            set(report["ranking"][p.MARKET]), set(report["ranking"][p.SHADOW])
        )
        m, rows = fixture(n=4)
        rows[252]["actions_verified"] = False
        r = p.paired(ingest(seal(m, rows)))
        self.assertEqual((r["market_available"], r["paired"]), (4, 2))

    def test_filing(self):
        m, rows = fixture(DAYS[-1:], 1)
        cik = "0000000123"
        m["universe"]["S00"].update(cik=cik, single_class=True)
        acc = "0000000123-24-000001"
        end = "2024-03-31"
        item = dict(accn=acc, end=end, form="10-K", filed="2024-05-01")
        facts = {
            "cik": 123,
            "facts": {
                "us-gaap": {
                    "NetIncomeLoss": {
                        "units": {"USD": [dict(item, start="2023-04-01", val=-10)]}
                    }
                },
                "dei": {
                    "EntityCommonStockSharesOutstanding": {
                        "units": {"shares": [dict(item, val=100)]}
                    }
                },
            },
        }
        history = dict(
            accessionNumber=[acc],
            form=["10-K"],
            filingDate=["2024-05-01"],
            reportDate=[end],
            acceptanceDateTime=["2024-05-01T14:00Z"],
        )
        ev = dict(accession=acc, end=end, published="2024-05-01T14:10Z")
        proof = dict(
            annual=ev,
            shares=ev,
            cik=cik,
            security="S00",
            verified=True,
            basis_verified=True,
            **{"class": "A"},
            issuer="issuerS00",
            price=rows[-1]["close"],
            shares_count=100,
            source="test",
            cap_date=m["end"],
            cap=rows[-1]["close"] * 100,
        )

        def check(**edits):
            f = seal(
                m,
                rows,
                **{
                    "S00.facts": p.canonical(facts),
                    "S00.submissions": p.canonical(
                        dict(cik=cik, tickers=["S00"], filings=dict(recent=history))
                    ),
                    "S00.evidence": p.canonical(proof | edits),
                },
            )
            return sec_packet(ingest(f), "S00", f)

        self.assertAlmostEqual(check()["earnings"], -10 / proof["cap"])
        for edits in [
            dict(cap=1),
            dict(shares_count=99),
            dict(price=1),
            {"class": "B"},
            dict(annual=ev | dict(accession="0000000123-24-999999")),
            dict(shares=ev | dict(published="2024-05-01T13:00Z")),
            dict(cik="1"),
            dict(annual=ev | dict(published="2024-05-24T21:00Z")),
        ]:
            with self.assertRaises(ValueError):
                check(**edits)
        # An amendment after the cutoff must not leak into an as-of decision.
        for field, value in zip(
            history,
            ["0000000123-24-000002", "10-K/A", "2024-05-28", end, "2024-05-28T14:00Z"],
        ):
            history[field].append(value)
        self.assertIn("earnings", check())
        history["acceptanceDateTime"][1] = "2024-05-20T14:00Z"
        history["filingDate"][1] = "2024-05-20"
        with self.assertRaisesRegex(ValueError, "amendment"):
            check()
        for v in history.values():
            v.pop()
        m["universe"]["S00"]["single_class"] = False
        with self.assertRaises(ValueError):
            check()

    def test_shadow(self):
        m, rows = fixture()
        with tempfile.TemporaryDirectory() as folder, patch.object(p, "now") as clock:
            path = Path(folder) / "test.db"
            files = seal(m, rows)
            for stamp in [CAL.session_close(T), CAL.session_open(ENTRY)]:
                clock.return_value = stamp
                with self.assertRaises(ValueError):
                    p.capture(path, files)
            clock.return_value = CAL.session_close(T) + pd.Timedelta(hours=1)
            with self.assertRaises(ValueError):
                p.capture(path, seal(m | dict(kind="research"), rows))
            key = p.capture(path, files)
            self.assertEqual(key, p.capture(path, files))
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                p.capture(path, seal(m | dict(provider="changed"), rows))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(
                    dict(db.execute("select name,data from originals")), files
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("delete from shadow")

                def outcome(data):
                    return p.evaluate(db, key, p.MARKET, 21, data)

                self.assertEqual(outcome(None)["status"], "pending")
                clock.return_value = CAL.session_close(EXIT) + pd.Timedelta(hours=1)
                self.assertEqual(outcome(None)["status"], "unresolved")
                future, quotes = fixture(CAL.sessions_in_range(ENTRY, EXIT))
                results = outcome(seal(future, quotes))
                self.assertEqual(results["status"], "resolved")
                self.assertAlmostEqual(
                    results["gross"]["SPY"],
                    quotes[21]["close"] / quotes[0]["close"] - 1,
                )
                self.assertLess(
                    results["excess"][25]["SPY"]["basket_only"],
                    results["excess"][0]["SPY"]["both"],
                )
                for sid in ("RSP", "SPY", "S00"):
                    for d in (quotes[0]["date"], quotes[-1]["date"]):
                        partial = [
                            q for q in quotes if (q["id"], q["date"]) != (sid, d)
                        ]
                        unresolved = outcome(seal(future, partial))
                        self.assertEqual(unresolved["status"], "unresolved")
                        self.assertNotIn("gross", unresolved)
                skipped = p.read(db, key)["report"]["ranking"][p.MARKET][-1]
                gap = [
                    q
                    for q in quotes
                    if not (q["id"] == skipped and q["date"] == quotes[5]["date"])
                ]
                self.assertIn(skipped, outcome(seal(future, gap))["issues"])
                future["universe"]["S01"]["class"] = "B"
                self.assertEqual(outcome(seal(future, quotes))["status"], "unresolved")


if __name__ == "__main__":
    print(
        json.dumps(
            dict(label="Synthetic fixture only", **demo()), indent=2, allow_nan=False
        )
    )
