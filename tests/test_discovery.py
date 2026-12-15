"""Synthetic equations, exclusions, archive and frozen-output reconciliation."""

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research import discovery as d, prospective as p


class Factors(unittest.TestCase):
    def test_percentiles(self):
        np.testing.assert_allclose(
            d.normalize(pd.Series([3, 1, 1, np.nan])), [100, 25, 25, np.nan]
        )
        self.assertTrue(d.normalize(pd.Series([1])).isna().all())

    def test_annual(self):
        years = ["2022-12-31", "2023-12-31", "2024-12-31", "2026-12-31"]
        f = dict(
            fin=False,
            mcap=200,
            hist=dict(revenue=dict(zip(years, [100, 110, 132, 9999]))),
        )
        for key, value in dict(ocf=20, capex=4, netinc=-8, opinc=33).items():
            f["hist"][key] = {years[2]: value}
        when = date(2025, 4, 1)
        result = d.annual(f, when)
        self.assertAlmostEqual(result["growth"], 0.1)
        self.assertEqual(result["earnings"], -0.04)
        self.assertEqual(result["cashflow"], 0.08)
        self.assertEqual(result["profitability"], 0.25)
        self.assertNotIn("cashflow", d.annual(dict(f, fin=True), when))
        del f["hist"]["capex"]
        self.assertNotIn("cashflow", d.annual(f, when))
        self.assertEqual(d.annual(f, date(2026, 10, 1)), {})

    def test_windows(self):
        x = np.linspace(-0.02, 0.02, 62)
        noise = np.cos(np.arange(41)) * 0.002
        design = np.column_stack((np.ones(41), x[:41]))
        noise -= design @ np.linalg.lstsq(design, noise, rcond=None)[0]
        y = 0.0003 + 0.65 * x + np.r_[noise, np.full(11, 0.004), np.full(10, -0.002)]
        prices = 100 * np.exp(np.r_[0, np.cumsum(y)])
        row = dict(
            px=prices.tolist(), c=120, mom=10, off=-20, rv=2, chg=-1, r3=21, a200=True
        )
        r = d.price_factors(row, x, dict(r3=10))
        sd = np.sqrt(noise @ noise / 39)
        self.assertAlmostEqual(r["residual"], 0.044 / (sd * np.sqrt(11)))
        self.assertAlmostEqual(r["reversal"], 0.02 / (sd * np.sqrt(10)))
        self.assertAlmostEqual(r["relative"], 0.1)
        self.assertAlmostEqual(r["adjusted"], 0.1 / (np.std(y, ddof=1) * np.sqrt(126)))
        self.assertAlmostEqual(r["acceleration"], sum(y[-10:]) - sum(y[-20:-10]))
        self.assertAlmostEqual(r["volume"], -np.log(3))
        self.assertAlmostEqual(
            r["compression"], 1 - np.std(y[-10:], ddof=1) / np.std(y[-40:-10], ddof=1)
        )
        self.assertEqual(r["consistency"], sum(y > 0) / 62)
        self.assertNotIn("residual", d.price_factors(row, np.ones(62), {}))
        row["px"][5] = row["px"][4]
        self.assertNotIn("adjusted", d.price_factors(row, x, {}))

    def test_weighting_and_gates(self):
        factors = set().union(*d.MODELS.values())
        frame = pd.DataFrame({k: [0.0, 1.0, 2.0] for k in sorted(factors)})
        frame["recovery"] = [False, True, True]
        frame["uptrend"] = [True, False, True]
        frame["residual"] = [2.0, 1.0, 0.0]
        frame.loc[2, "strength"] = np.nan
        ranks, scores = d.rank_models(frame)
        self.assertEqual(scores.loc[0, "Quality Momentum"], 40)
        self.assertTrue(pd.isna(scores.loc[2, "Quality Momentum"]))
        self.assertTrue(pd.isna(scores.loc[1, "Momentum Pullback"]))
        self.assertTrue(pd.isna(scores.loc[0, "Contrarian Recovery"]))
        self.assertTrue(all(sum(w.values()) == 100 for w in d.MODELS.values()))
        self.assertNotIn("Earnings Acceleration", scores)
        self.assertEqual(len(scores.columns), 8)

    def test_dependence(self):
        f = pd.DataFrame({"a": range(50), "b": range(49, -1, -1)})
        pair = d.pairs(f, True)[0]
        self.assertEqual(pair["rho"], -1)
        self.assertEqual(pair["shared"], 0)
        self.assertEqual(pair["union"], 50)

    def test_frozen_math(self):
        report = json.loads((d.HERE / "experimental.json").read_text())
        self.assertEqual(
            report["code"], hashlib.sha256(Path(d.__file__).read_bytes()).hexdigest()
        )
        for name, weights in d.MODELS.items():
            scores = {
                t: row[name]
                for t, row in report["scores"].items()
                if row[name] is not None
            }
            self.assertEqual(len(scores), report["eligible"][name])
            self.assertEqual(
                sorted(scores, key=lambda t: (-scores[t], t))[:25], report["top"][name]
            )
            for t, v in scores.items():
                self.assertAlmostEqual(
                    v, sum(report["ranks"][t][k] * w / 100 for k, w in weights.items())
                )


class Archive(unittest.TestCase):
    def test_clock_and_conflicts(self):
        # Synthetic predictions and simulated clock. Never write a real snapshot.
        symbols = [f"T{i:02}" for i in range(25)]
        report = dict(
            version=d.VERSION,
            weights=d.MODELS,
            date="2024-05-24",
            code=hashlib.sha256(Path(d.__file__).read_bytes()).hexdigest(),
            raw={t: {} for t in symbols},
            ranks={t: {} for t in symbols},
            eligible=dict.fromkeys(d.MODELS, 25),
            scores={t: dict.fromkeys(d.MODELS, 1.0) for t in symbols},
            top={m: symbols for m in d.MODELS},
        )
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(p, "datetime") as clock,
        ):
            path = Path(folder) / "test.db"
            folder = Path(folder)
            trust = {}

            def run(*args):
                return subprocess.check_output(["openssl", *args], cwd=folder)

            for role in ("publisher", "vault"):
                run("genpkey", "-algorithm", "ED25519", "-out", role)
                trust[role] = run("pkey", "-in", role, "-pubout")

            def sign(role, data):
                (folder / "msg").write_bytes(p.canonical([role, data]))
                return run("pkeyutl", "-sign", "-rawin", "-inkey", role, "-in", "msg")

            universe = {t: "ID" + t for t in symbols}
            sources = {
                k: k.encode() for k in ("index", "fundamentals", "weekly", "watchlist")
            }
            report["inputs"] = {k: p.digest(v) for k, v in sources.items()}
            sources["universe"] = p.canonical(universe)

            def make():
                pub = dict(
                    releases=dict.fromkeys(sources, "2024-05-24T20:02Z"),
                    hashes={k: p.digest(v) for k, v in sources.items()},
                    published="2024-05-24T20:10Z",
                    session=report["date"],
                    replay=p.digest(p.canonical(report)),
                    temporal_audit="passed",
                )
                sig = sign("publisher", pub)
                backup = p.envelope(report, pub, sig, universe)
                receipt = dict(
                    hashes=pub["hashes"],
                    digest=p.digest(backup),
                    stored="2024-05-24T20:30Z",
                    retention="locked",
                )
                return dict(
                    sources=sources,
                    publication=pub,
                    signature=sig,
                    backup=backup,
                    receipt=receipt,
                    proof=sign("vault", receipt),
                )

            packet = make()

            def save(**changes):
                return p.record(path, report, **(packet | changes))

            with self.assertRaisesRegex(ValueError, "disabled"):
                save()
            with patch.object(p, "TRUST", trust):
                for day, h in [(24, 19), (28, 14)]:
                    clock.now.return_value = datetime(
                        2024, 5, day, h, tzinfo=timezone.utc
                    )
                    with self.assertRaises(ValueError):
                        save()
                clock.now.return_value = datetime(2024, 5, 24, 21, tzinfo=timezone.utc)
                for k in ("backup", "proof", "signature"):
                    with self.assertRaises(ValueError):
                        save(**{k: b"invalid"})
                with self.assertRaises(ValueError):
                    save(sources=sources | {"index": b"changed"})
                self.assertFalse(path.exists())
                self.assertEqual(save(), save())
                report["scores"]["T00"]["Quality Momentum"] = 2.0
                with self.assertRaises(ValueError):
                    save()
                with self.assertRaisesRegex(ValueError, "Conflicting"):
                    save(**make())
                del report["raw"]["T01"]
                with self.assertRaisesRegex(ValueError, "universe"):
                    save(**make())
            with sqlite3.connect(path) as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM captures").fetchone()[0], 1
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("DELETE FROM captures")

    def test_horizons(self):
        day = pd.Timestamp("2024-05-24")
        entry, ends = p.schedule(day)
        self.assertEqual(str(entry.date()), "2024-05-28")
        levels = pd.DataFrame(
            [[100] * 4, [120, 90, 110, 105]],
            index=[entry, ends[21]],
            columns=["A", "B", "SPY", "RSP"],
        )

        def compare(h):
            return p.compare_window(day, h, levels, ["A"], ["A", "B"])

        self.assertAlmostEqual(compare(21)["vs_spy"], 0.1)
        self.assertAlmostEqual(compare(21)["vs_rsp"], 0.15)
        self.assertAlmostEqual(compare(21)["vs_eligible"], 0.15)
        for h in (63, 126, 252):
            self.assertEqual(compare(h)["status"], "pending")
        levels.iloc[-1, 1] = np.nan
        self.assertEqual(compare(21)["status"], "unresolved")
