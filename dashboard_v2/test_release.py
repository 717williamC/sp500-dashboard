"""Exercise the real build in disposable directories. No producer writes."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from dashboard_v2 import build, contracts


class Release(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.ui = self.root / "dashboard_v2"
        self.ui.mkdir()
        for file in build.HERE.iterdir():
            if file.is_file():
                shutil.copy(file, self.ui)
        for name in ("backtest_summary.json", "track_record.json"):
            shutil.copy(build.HERE.parent / name, self.root)
        self.data = json.loads((self.ui / "snapshot.json").read_text())

    def run_build(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-B", str(self.ui / "build.py"), *args],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        html = (self.ui / "dist/index.html").read_text()
        if not ok:
            self.assertIn("Data unavailable", html)
            self.assertNotIn("snapshot", html)
            self.assertEqual(
                json.loads((self.ui / "dist/watchlist.json").read_text()),
                {"status": "unavailable"},
            )
        return html

    def bundle(self):
        # Synthetic contract fixture. Never claim the reconstructed list as a producer file.
        d = self.data
        d.update(json.loads((self.root / "track_record.json").read_text()))
        d["watchTotal"] = len(d["watch"])
        for field in (
            "technical",
            "fundamental",
            "etf",
            "watchDate",
            "watchFund",
            "fetched",
        ):
            d[field] = "2026-12-11"
        d["insider"]["asof"] = "2026-12-11"
        self.docs = {}
        for name, (fields, _, _) in contracts.LAYOUT.items():
            payload = {k: d[k] for k in fields.split()}
            stamp, n = contracts.measure(name, payload)
            self.docs[name] = dict(
                schema=name + ".v1",
                generated_at="2026-12-15T00:00:00Z",
                as_of=stamp,
                row_count=n,
                expected_count=n,
                coverage="complete",
                data=payload,
            )
        self.folder = self.root / "feeds"
        self.folder.mkdir()
        self.manifest = self.root / "pins.json"
        self.args = ["--exports", self.folder, "--manifest", self.manifest]
        self.pin()

    def pin(self):
        hashes = {}
        for name, doc in self.docs.items():
            raw = json.dumps(doc).encode()
            (self.folder / (name + ".json")).write_bytes(raw)
            hashes[name] = contracts.digest(raw)
        self.manifest.write_text(
            json.dumps(
                dict(
                    version="release.v1",
                    files=hashes,
                    approved_watchlist=hashes["watchlist"],
                )
            )
        )

    def test_complete_synthetic_contract(self):
        self.bundle()
        before = self.manifest.read_bytes()
        html = self.run_build(*self.args)
        self.assertIn('"confirmed":true', html)
        self.assertIn('"reconstructed":[]', html)
        self.assertEqual(before, self.manifest.read_bytes())
        self.assertEqual(
            json.loads((self.ui / "dist/watchlist.json").read_text())["status"],
            "confirmed",
        )

    def test_bad_release_invalidates_previous_output(self):
        self.run_build()
        self.bundle()
        self.docs["watchlist"]["data"]["watchTotal"] = 69
        self.pin()
        self.run_build(*self.args, ok=False)
        self.docs["watchlist"]["data"]["watchTotal"] = 40
        self.pin()
        pins = json.loads(self.manifest.read_text())
        pins["approved_watchlist"] = None
        self.manifest.write_text(json.dumps(pins))
        self.run_build(*self.args, ok=False)

    def test_inaccessible_and_changed_files(self):
        self.bundle()
        (self.folder / "technical.json").write_text("{}")
        self.run_build(*self.args, ok=False)
        self.pin()
        (self.folder / "weekly.json").unlink()
        self.run_build(*self.args, ok=False)
        with self.assertRaises(PermissionError):
            from unittest.mock import patch

            with patch.object(Path, "read_bytes", side_effect=PermissionError):
                contracts.read_bundle(self.folder, self.manifest)

    def test_all_envelopes(self):
        self.bundle()
        for name, doc in self.docs.items():
            for key, bad in (
                ("schema", "unknown"),
                ("coverage", "partial"),
                ("row_count", True),
                ("expected_count", -1),
                ("generated_at", "2026-12-14"),
                ("generated_at", "2099-01-01T10:00:00Z"),
                ("as_of", "2026-02-30"),
            ):
                with self.subTest(name=name, key=key):
                    old = doc[key]
                    doc[key] = bad
                    self.pin()
                    with self.assertRaises(ValueError):
                        contracts.read_bundle(self.folder, self.manifest)
                    doc[key] = old

    def test_all_payloads(self):
        self.bundle()
        for name, target, key, value in [
            ("technical", self.data["equities"][0], "m", 1),
            ("fundamental", self.data["funds"][0], "flags", "none"),
            ("etf", self.data["etfs"][0], "px", [1]),
            ("weekly", self.data["weekly"], "summary", [None]),
            ("watchlist", self.data["watch"][0], "score", 101),
            ("tracking", self.data["snapshots"][0]["picks"][0], "insiders", False),
        ]:
            with self.subTest(name=name):
                old = target[key]
                target[key] = value
                self.pin()
                with self.assertRaises(ValueError):
                    contracts.read_bundle(self.folder, self.manifest)
                target[key] = old

    def test_mixed_dates_and_mismatched_tickers(self):
        self.bundle()
        self.data["funds"][0]["t"] = "ZZZZZ"
        self.pin()
        self.run_build(*self.args, ok=False)
        self.data["funds"][0]["t"] = "MMM"
        doc = self.docs["fundamental"]
        doc["as_of"] = doc["data"]["fundamental"] = "2026-12-13"
        self.pin()
        self.run_build(*self.args, ok=False)

    def test_frozen_input_drift(self):
        for path in (
            self.ui / "snapshot.json",
            self.root / "track_record.json",
            self.root / "backtest_summary.json",
        ):
            with self.subTest(file=path.name):
                raw = path.read_bytes()
                path.write_bytes(raw + b" ")
                self.run_build(ok=False)
                path.write_bytes(raw)
        self.data["hashes"]["weekly"] = "0" * 64
        (self.ui / "snapshot.json").write_text(json.dumps(self.data))
        self.run_build(ok=False)

    def test_strict_json(self):
        for raw in ['{"a":1,"a":2}', '{"a":NaN}']:
            with self.assertRaises(ValueError):
                contracts.decode(raw)

    def test_same_date_requires_full_list(self):
        self.bundle()
        for name, key in (
            ("technical", "technical"),
            ("fundamental", "fundamental"),
            ("etf", "etf"),
            ("watchlist", "watchDate"),
        ):
            doc = self.docs[name]
            doc["as_of"] = doc["data"][key] = "2026-12-14"
        self.docs["watchlist"]["data"]["watchFund"] = "2026-12-14"
        self.pin()
        self.run_build(*self.args, ok=False)

    def test_breadth_and_cohort_validation(self):
        self.data["breadth"]["a200"] = 100
        with self.assertRaisesRegex(ValueError, "Breadth"):
            contracts.validate_data(self.data)
        tracking = json.loads((self.root / "track_record.json").read_text())
        tracking["snapshots"][0]["picks"] *= 2
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            contracts.validate_tracking(tracking)
