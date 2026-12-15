"""Opt-in private runner. Read public sources, emit only reviewed-template HTML."""

import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener, HTTPRedirectHandler

from .export import PAGES, c, pack, require
from .refresh import history, refresh, show_archive, locked
from .schedule import target

API = "https://api.github.com/repos/717williamC/sp500-dashboard/"
SITE = "https://717williamc.github.io/sp500-dashboard/"
RUNS = API + "actions/workflows/daily.yml/runs?per_page=1"
CORE = (
    "Run the screener (technical page)",
    "Build the fundamentals page",
    "Build the watchlist page",
    "Build the weekly report",
    "Prepare the website",
)
OPTIONAL = (
    "Check recent insider buying (SEC Form 4)",
    "Update the live track record",
    "Save the track record (once a month, when a new list is added)",
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(url):
    request = Request(
        url, headers={"Cache-Control": "no-cache", "User-Agent": "IndexScope-V2"}
    )
    with build_opener(NoRedirect).open(request, timeout=25) as response:
        raw = response.read(32_000_001)
        require(response.status == 200 and 0 < len(raw) <= 32_000_000, "HTTP payload")
        return raw, response.headers.get("Last-Modified")


def api(url):
    return c.decode(get(url)[0])


def gate(run, jobs, day):
    require(
        run["event"] == "schedule"
        and run["head_branch"] == "main"
        and run["created_at"][:10] == day
        and run["status"] == "completed"
        and run["conclusion"] == "success",
        "Daily publication pending or failed",
    )
    require(
        {j["name"]: j["conclusion"] for j in jobs}
        == {"build": "success", "deploy": "success"}
        and len(jobs) == 2,
        "Jobs incomplete",
    )
    build = next(j for j in jobs if j["name"] == "build")
    steps = {s["name"]: s["conclusion"] for s in build["steps"]}
    require(all(steps.get(k) == "success" for k in CORE), "Required generator failed")
    return [k + " · unavailable" for k in OPTIONAL if steps.get(k) != "success"]


def capture(day, folder):
    run = api(RUNS)["workflow_runs"][0]
    rid = int(run["id"])
    jobs = api(API + f"actions/runs/{rid}/jobs")["jobs"]
    warnings = gate(run, jobs, day)
    sha = api(API + "commits/main")["sha"]
    require(re.fullmatch("[0-9a-f]{40}", sha), "Invalid revision")
    urls = {k + ".html": SITE + k + ".html" for k in PAGES}
    urls["track_record.json"] = (
        f"https://raw.githubusercontent.com/717williamC/sp500-dashboard/{sha}/track_record.json"
    )
    pins, stamps = {}, {}
    for name, url in urls.items():
        raw, stamp = get(url)
        if name.endswith(".html"):
            when = parsedate_to_datetime(stamp)
            require(
                datetime.fromisoformat(run["created_at"])
                <= when
                <= datetime.fromisoformat(run["updated_at"]),
                "Wrong Pages publication",
            )
            stamps[name] = stamp
        pins[name] = c.digest(raw)
        (folder / name).write_bytes(raw)
    require(len(set(stamps.values())) == 1, "Mixed Pages publication")
    for name, url in urls.items():
        raw, stamp = get(url)
        require(
            c.digest(raw) == pins[name] and stamps.get(name, stamp) == stamp,
            "Unstable source",
        )
    latest = api(RUNS)["workflow_runs"][0]
    require(
        all(latest[k] == run[k] for k in ("id", "run_attempt", "updated_at", "status")),
        "Publication changed",
    )
    return pins, dict(
        session=day,
        run=rid,
        revision=run["head_sha"],
        tracker=sha,
        pages=stamps,
        checked=datetime.now(timezone.utc).isoformat(),
        warnings=warnings,
        evidence="Two matching reads · no producer signature",
    )


def update(root, day):
    records = history(root)
    require(
        records and (root / ".active").read_text() == records[0]["id"],
        "Seed or review rollback first",
    )
    if records[0]["asof"] >= day:
        return True
    try:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "feed"
            folder.mkdir()
            pins, receipt = capture(day, folder)
            review = Path(tmp) / "pins"
            review.write_bytes(pack(pins))
            refresh(root, folder, review, receipt=receipt)
    except Exception as exc:
        # Revalidate private history before exposing any recovery view.
        print("Refresh rejected", type(exc).__name__, file=sys.stderr)
        with locked(root) as (root, verified):
            require(verified[0]["id"] == records[0]["id"], "Concurrent change")
            show_archive(root, records[0]["id"], "Refresh failed")
        return False
    return True


def site(root, dest):
    records = history(root)
    active = (root / ".active").read_text()
    require(active in {r["id"] for r in records}, "Unknown release")
    # Verify the mutable root against an independently reconstructed entry.
    from .refresh import render

    def payload(raw):
        return c.decode(
            raw.split(b'<script type="application/json" id="snapshot">', 1)[1].split(
                b"</script>", 1
            )[0]
        )

    entry = (root / "index.html").read_bytes()
    data = payload((root / "versions" / active / "index.html").read_bytes())
    data["monitor"]["archived"] = False
    warning = payload(entry)["monitor"].get("fallback")
    if warning:
        require(
            warning
            in [
                f"{label} · STALE · Last verified snapshot {data['technical']} · Not current"
                for label in ("Manual rollback", "Refresh failed")
            ],
            "Unsafe fallback",
        )
        data["monitor"].update(
            fallback=warning, history=[r for r in records if r["id"] != active]
        )
        data["monitor"]["alerts"].insert(0, warning)
    require(render(data) == entry, "Changed entry")
    dest.mkdir(exist_ok=False)
    (dest / "index.html").write_bytes(entry)
    total = len(entry)
    for record in records:
        rel = Path("versions") / record["id"] / "index.html"
        raw = (root / rel).read_bytes()
        total += len(raw)
        require(
            total < 850_000_000 and c.digest(raw) == record["artifacts"]["index.html"],
            "Site limit or changed view",
        )
        (dest / rel).parent.mkdir(parents=True)
        (dest / rel).write_bytes(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--daily", action="store_true")
    args = parser.parse_args()
    day = target(datetime.now(timezone.utc)) if args.daily else None
    ok = not day or update(args.root, day)
    site(args.root, args.destination)
    sys.exit(0 if ok else 2)
