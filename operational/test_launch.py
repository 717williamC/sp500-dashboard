"""Offline tests. No Actions dispatch, public pushes or live market calls."""

from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from . import test_refresh
from .launch import gate, capture, update, site, CORE, OPTIONAL, API, RUNS
from .export import pack
from .schedule import target, deadline
from .movement import changes


class Launch(TestCase):
    def setUp(self):
        self.day = "2026-12-14"
        self.run = dict(
            id=1,
            event="schedule",
            head_branch="main",
            head_sha="b" * 40,
            run_attempt=1,
            created_at=self.day + "T23:30:00Z",
            updated_at=self.day + "T23:45:00Z",
            status="completed",
            conclusion="success",
        )
        self.jobs = [
            dict(
                name="build",
                conclusion="success",
                steps=[dict(name=k, conclusion="success") for k in CORE + OPTIONAL],
            ),
            dict(name="deploy", conclusion="success"),
        ]

    def fixture(self):
        t = test_refresh.Refresh()
        t.setUp()
        self.addCleanup(t.doCleanups)
        return t

    def test_sessions(self):
        for instant, expected in [
            ("2026-12-25T23:20", None),
            ("2026-12-26T02:15", None),
            ("2026-12-15T00:15", self.day),
            ("2026-12-14T22:30", None),
        ]:
            self.assertEqual(
                target(datetime.fromisoformat(instant + "+00:00")), expected
            )
        self.assertEqual(deadline("2026-12-24"), "2026-12-29T03:00:00+00:00")

    def test_jobs(self):
        self.assertFalse(gate(self.run, self.jobs, self.day))
        self.jobs[0]["steps"][-1]["conclusion"] = "failure"
        self.assertTrue(gate(self.run, self.jobs, self.day))
        for k in ("event", "created_at", "status", "conclusion", "head_branch"):
            with self.assertRaises(ValueError):
                gate(dict(self.run, **{k: "wrong"}), self.jobs, self.day)
        self.jobs[0]["steps"][1]["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            gate(self.run, self.jobs, self.day)

    def test_capture(self):
        t = self.fixture()
        calls = []

        def read(url):
            if url.startswith(API):
                body = {
                    RUNS: dict(workflow_runs=[self.run]),
                    API + "commits/main": dict(sha="a" * 40),
                    API + "actions/runs/1/jobs": dict(jobs=self.jobs),
                }
                return pack(body[url]), None
            calls.append(url)
            return (
                t.folder / url.split("/")[-1]
            ).read_bytes(), "Mon, 14 Dec 2026 23:40:00 GMT"

        dest = t.folder.parent / "read"
        dest.mkdir()
        with patch("operational.launch.get", side_effect=read):
            self.assertEqual(capture(self.day, dest)[0], t.pins)
            self.assertEqual(len(calls), 10)

            def changed(url):
                raw, stamp = read(url)
                return (raw + b"!" if stamp and len(calls) > 15 else raw), stamp

            with (
                patch("operational.launch.get", side_effect=changed),
                self.assertRaisesRegex(ValueError, "Unstable"),
            ):
                capture(self.day, dest)

    def test_fail_closed(self):
        t = self.fixture()
        key = t.run_refresh()
        dest = t.out.parent / "site"
        with patch("operational.launch.capture", side_effect=TimeoutError) as fetch:
            self.assertTrue(update(t.out, self.day))
            fetch.assert_not_called()
            self.assertFalse(update(t.out, "2026-12-15"))
        site(t.out, dest)
        self.assertIn("STALE", (dest / "index.html").read_text())
        self.assertEqual(len(list(dest.rglob("*.html"))), 2)
        self.assertFalse(list(dest.rglob("*.json")))
        self.assertEqual((t.out / ".active").read_text(), key)
        (t.out / "index.html").write_bytes(
            (dest / "index.html").read_bytes() + b"<script>"
        )
        with self.assertRaisesRegex(ValueError, "Changed entry"):
            site(t.out, dest.parent / "bad")

    def test_missing_insider(self):
        t = self.fixture()
        t.feed[-1].update(insmeta=None, sugg=[], sugg_total=0)
        t.save()
        t.run_refresh()
        self.assertIn("no confirmed count", (t.out / "index.html").read_text())

    def test_movement(self):
        def report(names, score):
            return dict(
                date=self.day,
                weights={"M": {"q": 40}},
                top={"M": names},
                ranks={"B": {"q": score}},
            )

        rows = changes(report(["A", "B"], 25), report(["B", "C"], 50))["models"]["M"]
        self.assertEqual(
            rows[0], dict(ticker="B", prior=2, current=1, contributions={"q": 10})
        )
        self.assertIsNone(rows[1]["prior"])
        self.assertIsNone(rows[2]["current"])
        self.assertIsNone(rows[2]["contributions"]["q"])

    def test_two_session_promotion(self):
        # Synthetic adapter fixtures. Stub scores to exercise the minimum
        # coverage gate without treating synthetic prices as research.
        from .refresh import compute, history

        t = self.fixture()

        def fake_compute(d, docs):
            report = compute(d, docs)
            for key in report["weights"]:
                report["eligible"][key] = 25
            return report

        def feed_date(day):
            for obj in t.feed:
                obj["asof"] = day
            t.feed[0]["etf"]["asof"] = day
            t.feed[1]["fetched"] = "2026-12-10"
            t.feed[-1]["fund_asof"] = day
            t.feed[-1]["insmeta"]["asof"] = day
            t.save()

        def read(day, folder):
            for file in t.folder.iterdir():
                (folder / file.name).write_bytes(file.read_bytes())
            return t.pins, dict(session=day, warnings=[])

        with (
            patch("operational.refresh.compute", side_effect=fake_compute),
            patch("operational.launch.capture", side_effect=read),
        ):
            feed_date("2026-12-11")
            first = t.run_refresh()
            self.assertFalse(update(t.out, self.day))
            self.assertEqual(len(history(t.out)), 1)
            feed_date(self.day)
            self.assertTrue(update(t.out, self.day))
            self.assertTrue(update(t.out, self.day))
            records = history(t.out)
            self.assertEqual(len(records), 2)
            self.assertEqual(records[1]["id"], first)
            dest = t.out.parent / "new"
            site(t.out, dest)
            self.assertIn('"movement":', (dest / "index.html").read_text())
            self.assertTrue((dest / "versions" / first / "index.html").is_file())
