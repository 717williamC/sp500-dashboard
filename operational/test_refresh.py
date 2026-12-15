"""No downloads or producer changes. Simulate a full producer sidecar in temporary storage."""

import tempfile
import unittest
from pathlib import Path

from .export import BASE, PAGES, FULL, TECH, FUND, ETF, write_full, pack, c, ui, exports
from .refresh import refresh, history, rollback, SourceUnavailable


class Refresh(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.folder = root / "feed"
        self.folder.mkdir()
        self.out = root / "review"
        self.review = root / "pins"
        d = c.decode((ui.HERE / "snapshot.json").read_bytes())
        self.d = d

        def extend(row, schema, **extra):
            return dict.fromkeys(schema.split()) | row | extra

        tech = [extend(r, TECH, px=[None] * 63) for r in d["equities"]]
        stocks = ui.by_ticker(tech)
        funds = [
            extend(
                f,
                FUND,
                price=stocks[f["t"]]["c"],
                fin=f["sector"] == "Financials",
                hist={k: {} for k in "revenue opinc netinc eps ocf capex".split()},
            )
            for f in d["funds"]
        ]
        self.feed = [
            dict(
                asof=d["technical"],
                rows=tech,
                screens=d["screens"],
                breadth=d["breadth"],
                sectors=d["sector"],
                hl=d["hl"],
                etf=dict(asof=d["etf"], rows=[extend(r, ETF) for r in d["etfs"]]),
            ),
            dict(asof=d["fundamental"], fetched=d["fetched"], rows=funds),
            dict(asof=d["technical"], reports=[d["weekly"]]),
            dict(
                asof=d["watchDate"],
                fund_asof=d["watchFund"],
                watch=d["watch"],
                watch_total=d["watchTotal"],
                risk=[],
                risk_total=0,
                sugg=d["suggested"],
                sugg_total=len(d["suggested"]),
                insmeta=d["insider"],
                track=dict(months=d["months"]),
                rules=d["rules"],
            ),
        ]
        self.tracker = self.folder / "track_record.json"
        self.tracker.write_bytes((BASE.parent / "track_record.json").read_bytes())
        self.save()

    def save(self):
        for k, data in zip(PAGES, self.feed):
            (self.folder / (k + ".html")).write_bytes(b"const D = " + pack(data) + b";")
        self.pins = {p.name: c.digest(p.read_bytes()) for p in self.folder.iterdir()}
        self.review.write_bytes(pack(self.pins))

    def run_refresh(self):
        return refresh(self.out, self.folder, self.review)

    def test_complete(self):
        watch = self.feed[-1]
        full = [
            ui.project(x, "t name sector close score Q S")
            for x in ui.reconstruct(self.d)
        ]
        risks = []
        funds = ui.by_ticker(self.d["funds"])
        for t in self.feed[0]["rows"]:
            f = funds[t["t"]]
            if f["Quality"] is not None and f["Quality"] < 40 and t["stg"] == "Stage 4":
                values = [
                    f[k] for k in ("Quality", "Strength", "Overall") if f[k] is not None
                ]
                risks.append(dict(t=t["t"], score=round(sum(values) / len(values))))
        risks.sort(key=lambda r: r["score"])
        self.assertEqual(len(risks), 50)
        watch.update(risk=risks[:40], risk_total=len(risks))
        target = self.folder / FULL
        write_full(target, watch, full, risks, watch["sugg"])
        with self.assertRaises(FileExistsError):
            write_full(target, watch, full, risks, watch["sugg"])
        self.save()
        data, docs = exports(self.folder, self.pins, self.tracker)
        self.assertTrue(data["confirmed"])
        self.assertEqual(len(data["watch"]), 69)
        self.assertEqual(docs["watchlist"]["coverage"], "complete")
        doc = c.decode(target.read_bytes())
        doc["risk"][-1]["score"] += 1
        target.write_bytes(pack(doc))
        self.save()
        with self.assertRaisesRegex(ValueError, "Risk order"):
            self.run_refresh()
        doc["risk"][-1]["score"] -= 1
        doc["watch"][-1]["score"] = 0
        target.write_bytes(pack(doc))
        self.save()
        with self.assertRaisesRegex(ValueError, "scores"):
            self.run_refresh()

    def test_staging(self):
        self.feed[2]["reports"][0]["summary"] = [
            "</script><script>window.pwn=1</script>"
        ]
        self.save()
        key = self.run_refresh()
        view = self.out / "index.html"
        self.assertNotIn("<script>window.pwn", view.read_text())
        folder = self.out / "versions" / key
        original = (folder / "record.json").read_bytes()
        self.assertFalse(c.decode(original)["confirmed"])
        self.assertEqual(
            c.decode((folder / "watchlist.json").read_bytes())["coverage"], "partial"
        )
        self.assertEqual(
            c.decode((folder / "models.json").read_bytes())["eligible"][
                "Residual Momentum"
            ],
            0,
        )
        self.feed[2]["reports"][0]["summary"] = ["revision"]
        self.save()
        self.run_refresh()
        self.assertEqual(history(self.out)[0]["changed"], ["weekly"])
        self.assertEqual((folder / "record.json").read_bytes(), original)
        self.tracker.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Changed source"):
            self.run_refresh()
        self.assertIn("Refresh incomplete", view.read_text())
        self.assertEqual(len(history(self.out)), 2)
        (folder / "models.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Changed artifact"):
            self.run_refresh()

    def test_recovery(self):
        key = self.run_refresh()
        self.feed[2]["reports"][0]["summary"] = ["second revision"]
        self.save()
        second = self.run_refresh()
        view = self.out / "index.html"
        rollback(self.out, key)
        self.assertIn("Manual rollback", view.read_text())
        self.assertNotIn("second revision", view.read_text())
        self.tracker.unlink()
        with self.assertRaises(SourceUnavailable):
            self.run_refresh()
        self.assertTrue(
            "Refresh failed" in view.read_text() and "STALE" in view.read_text()
        )
        self.assertNotIn("second revision", view.read_text())
        self.assertEqual([x["id"] for x in history(self.out)], [second, key])
        (self.folder / "weekly.html").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed source"):
            self.run_refresh()
        self.assertIn("Refresh incomplete", view.read_text())
        (self.out / ".catalog").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "inventory"):
            rollback(self.out, second)
        self.assertIn("Refresh incomplete", view.read_text())

    def test_secret(self):
        self.feed[2]["reports"][0]["summary"] = ["token=private-test-credential"]
        self.save()
        with self.assertRaisesRegex(ValueError, "Sensitive"):
            self.run_refresh()
        self.assertNotIn("private-test", (self.out / "index.html").read_text())

    def test_schema(self):
        for obj, key, value in [
            (self.feed[0]["rows"][0], "px", [1]),
            (self.feed[1], "asof", "2020-01-01"),
            (self.feed[3], "watch_total", 68),
            (self.feed[3]["watch"][1], "score", 0),
            (self.feed[0]["rows"][0], "t", "<svg>"),
            (self.feed[1]["rows"][1], "mcap", True),
        ]:
            before = obj[key]
            obj[key] = value
            self.save()
            with self.assertRaises(ValueError):
                self.run_refresh()
            obj[key] = before

    def test_unsafe(self):
        with self.assertRaises(ValueError):
            refresh(self.folder, self.folder, self.review)
        with self.assertRaises(ValueError):
            refresh(self.out, self.folder, self.tracker)
        self.review.write_text('{"a":1,"a":2}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.run_refresh()
