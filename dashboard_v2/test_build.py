import json
import tempfile
import unittest
from pathlib import Path

from dashboard_v2.build import capture, combine, encode, load, HERE


class Adapter(unittest.TestCase):
    def test_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = combine(capture(root), root)
            for key in ("events", "cohorts", "etfs", "watch", "funds", "equities"):
                self.assertEqual(data[key], [])
            self.assertIsNone(data["baseline"])
            self.assertIsNone(data["technical"])

    def test_projection(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "index.html"
            path.write_text('const D = {"rows":[{"t":"X","sc":0,"other":7}]};alert(1)')
            before = path.read_bytes()
            data = capture(root)
            row, = data["equities"]
            self.assertIsNone(row["c"])
            self.assertEqual(row["sc"], 0)
            self.assertNotIn("other", row)
            self.assertEqual(before, path.read_bytes())
            path.write_text("const D = computeSomething();")
            self.assertEqual(load(path), ({}, None))

    def test_safe_embedding(self):
        data = {"name": "</script><script>alert(1)</script>"}
        self.assertNotIn("<", encode(data))
        self.assertEqual(json.loads(encode(data)), data)
        with self.assertRaises(ValueError):
            encode(float("nan"))

    def test_versions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                combine({"version": "v9"}, root)
            (root / "backtest_summary.json").write_text('{"version":3,"signals":{"bad":{}}}')
            self.assertEqual(combine(capture(root), root)["events"], [])

    def test_snapshot(self):
        data = json.loads((HERE / "snapshot.json").read_text())
        self.assertEqual(len(data["equities"]), 503)
        self.assertEqual(len(data["funds"]), 503)
        self.assertEqual(len(data["etfs"]), 25)
        self.assertEqual(data["watchTotal"], 69)
        self.assertEqual(len(data["watch"]), 40)
        self.assertTrue(all(len(value) == 64 for value in data["hashes"].values()))
