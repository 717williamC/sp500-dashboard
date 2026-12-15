"""Manual local builds. Never update production or dashboard_v2/dist."""

import argparse
from contextlib import contextmanager
import base64
from datetime import datetime, timezone, date
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import re
import tempfile

from dashboard_v2 import build as ui, contracts as c
from research import discovery
from .library import library, extend
from .movement import changes as movement
from .export import SourceUnavailable, BASE, exports, frozen_pins, pack, require

MODEL = "descriptive-sampled-v1"
FAIL = b"<!doctype html><title>IndexScope unavailable</title><h1>Refresh incomplete</h1><p>No current data. Check the local validation log. Archived views are for comparison only.</p>"


def compute(d, docs):
    report = discovery.analyze(
        *[
            ui.by_ticker(docs[k]["data"]["rows"])
            for k in ("technical", "fundamental", "etf")
        ],
        date.fromisoformat(d["technical"]),
    )
    report.update(
        version=MODEL,
        scope="Descriptive only",
        inputs={k: c.digest(pack(v)) for k, v in docs.items()},
        code=c.digest(Path(discovery.__file__).read_bytes()),
    )
    return report


def replace_once(text, a, b):
    require(text.count(a) == 1, "Frozen template changed")
    return text.replace(a, b)


def render(data):
    # Compose the read-only frozen UI in memory. Refuse ambiguous extension points.
    app = (ui.HERE / "app.js").read_text()
    start = app.index("    case 6:")
    stop = app.index("    case 7:", start)
    app = (
        app[:start]
        + """    case 6:
      $("body").innerHTML = '<article class="panel"><h2>IndexScope Quant Lab</h2><p>Restricted · Historical testing and prospective evaluation require independently verified inputs. No connection to this research snapshot.</p></article>';
      break;
"""
        + app[stop:]
    )
    for old, new in [
        ('"Backtesting Lab"', '"Quant Lab · Locked"'),
        ('"Live Track Record"', '"Recorded Picks"'),
        (
            '  ["Event study", String(D.period || "").split(" to ")[1], D.events.length, 40],',
            "",
        ),
        ("stamp(9)", '"Separate product · Access disabled"'),
        (
            "Frozen local exports.",
            "End-of-day research exports. See snapshot history for publication evidence.",
        ),
        ("Event study uses the window end.", "Model scores are descriptive only."),
        (
            'age > limit ? "Stale" : "Recent"',
            'age > limit || D.monitor.fallback ? "Stale" : "Recent"',
        ),
        ("return issues;", "return issues.concat(D.monitor.alerts);"),
        (" confirmed producer qualifiers.", " reconciled producer qualifiers."),
        (
            "Scores are unvalidated and do not predict a probability.",
            "Descriptive only. No verified total returns or predictive probabilities.",
        ),
    ]:
        app = replace_once(app, old, new)
    app = replace_once(
        app, "age > limit ||", "(limit === 4 && pastDeadline()) || age > limit ||"
    )
    research = (ui.HERE / "research.js").read_text()
    css = (BASE / "history.css").read_text()
    if "library" in data:
        app, research = extend(app, research, replace_once)
        research = "\n".join(
            [
                (BASE / "weekly.js").read_text(),
                (BASE / "tools.js").read_text(),
                research,
            ]
        )
        css += (BASE / "weekly.css").read_text()
    js = "\n".join(
        [
            "function pastDeadline(){return Date.now() >= Date.parse(D.monitor.current.deadline)}",
            app,
            (ui.HERE / "discovery.js").read_text(),
            research,
            (BASE / "history.js").read_text(),
        ]
    )
    template = (ui.HERE / "index.tpl").read_text()
    script_hash = base64.b64encode(sha256(js.encode()).digest()).decode()
    for old, new in [
        (
            "script-src 'unsafe-inline'",
            f"script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'",
        ),
        ("V2 prototype · Read only", "V2 Research Platform"),
        ("IndexScope · S&amp;P 500 Research", "IndexScope V2 Research Platform"),
        (
            '<section id="content"',
            '<details id="versions" class="guide"><summary>Snapshot history &amp; methodology</summary><div id="archive"></div></details><section id="content"',
        ),
        (
            "@CSS@",
            (ui.HERE / "style.css").read_text() + css,
        ),
        ("@JS@", js),
        ("@DATA@", ui.encode(data)),
    ]:
        template = replace_once(template, old, new)
    require(
        not re.search(
            r"(?i)(?:/workspace/|/home/|-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_|sk-[a-zA-Z0-9_-]{24,}|(?:password|token|api[_-]?key|authorization)\s*[=:]\s*[^\s]{6,}|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,})",
            template,
        ),
        "Sensitive output blocked",
    )
    return template.encode()


def write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
    os.replace(tmp.name, path)


def history(root):
    result = []
    for folder in (root / "versions").iterdir():
        require(
            not folder.is_symlink() and re.fullmatch("[a-f0-9]{64}", folder.name),
            "Unsafe version directory",
        )
        record = folder / "record.json"
        require(not record.is_symlink(), "Unsafe record")
        raw = record.read_bytes()
        item = c.decode(raw)
        require(raw == pack(item), "Changed record")
        require(
            set(item["artifacts"])
            == {k + ".json" for k in c.LAYOUT} | {"models.json", "index.html"},
            "Incomplete archive",
        )
        require(folder.name == c.digest(pack(item)), "History integrity")
        for path, h in item["artifacts"].items():
            require(
                re.fullmatch(r"[a-z]+\.(json|html)", path)
                and not (folder / path).is_symlink()
                and c.digest((folder / path).read_bytes()) == h,
                "Changed artifact",
            )
        result.append(dict(item, id=folder.name))
    result.sort(key=lambda r: r["created"], reverse=True)
    catalog = root / ".catalog"
    require(not catalog.is_symlink(), "Unsafe catalog")
    if result or catalog.exists():
        require(
            catalog.exists()
            and c.decode(catalog.read_bytes()) == [r["id"] for r in result],
            "History inventory mismatch",
        )
    return result


def stage(root, folder, pins, tracker, previous, receipt=None):
    d, docs = exports(folder, pins, tracker)
    report = compute(d, docs)
    if receipt:
        require(d["technical"] == receipt["session"], "Wrong market session")
        require(
            len(d["equities"]) == 503
            and len(d["etfs"]) == 25
            and all(report["eligible"][m] >= 25 for m in report["weights"]),
            "Review coverage change",
        )
    prior = previous[0] if previous else None
    created = datetime.now(timezone.utc).isoformat()
    if receipt and prior:
        archive = root / "versions" / prior["id"]
        old_cache = c.decode((archive / "fundamental.json").read_bytes())["data"][
            "fetched"
        ]
        require(d["fetched"] >= old_cache, "Regressed cache")
        old_track = c.decode((archive / "tracking.json").read_bytes())["data"][
            "snapshots"
        ]
        require(
            all(row in docs["tracking"]["data"]["snapshots"] for row in old_track),
            "Rewritten tracking history",
        )
    if prior:
        require(created > prior["created"], "Clock regression")
        for src in prior["sources"]:
            require(docs[src["name"]]["as_of"] >= src["date"], "Regressed source date")
    artifacts = {k + ".json": pack(v) for k, v in docs.items()}
    artifacts["models.json"] = pack(report)
    sources = [
        dict(
            name=k,
            file=k + ".json",
            sha=report["inputs"][k],
            schema=v["schema"],
            date=v["as_of"],
            count=v["count"],
            unit="records",
            coverage=v["coverage"],
        )
        for k, v in docs.items()
    ]
    alerts = [
        "Insider raw feed unavailable · published suggestions only",
        "Valuations at "
        + d["fundamental"]
        + " · SEC cache "
        + d["fetched"]
        + " · filing timestamps unavailable",
    ]
    if not d["insider"]["complete"] or (
        receipt and any("insider buying" in w for w in receipt["warnings"])
    ):
        alerts.append("Insider update unavailable · no confirmed count")
        d["insider"]["complete"] = False
        d["suggested"] = []
    if not receipt:
        alerts.append("Publication times unavailable")
    if len(docs["weekly"]["data"]["reports"]) < 52:
        alerts.append("Partial weekly history")
    if any(not f["period"] for f in d["funds"]):
        alerts.append(
            f"Missing financial periods · {sum(not f['period'] for f in d['funds'])}"
        )
    if prior and prior["method"]["version"] == MODEL:
        require(
            prior["method"]["engine"] == report["code"]
            and prior["method"]["weights"] == report["weights"]
            and prior["method"]["gates"] == discovery.GATES,
            "Version model changes before refresh",
        )
    w = docs["watchlist"]["data"]
    for key in ("risk", "sugg"):
        if len(w[key]) < w[key + "_total"]:
            alerts.append(
                f"{key.title()} list partial · {len(w[key])}/{w[key + '_total']}"
            )
    if len(d["equities"]) != 503 or len(d["etfs"]) != 25:
        alerts.append("Universe size changed since frozen review")
    if any(report["eligible"][m] < 25 for m in report["weights"]):
        alerts.append("Fewer than 25 eligible in a model")
    if not d["confirmed"]:
        alerts.append("Full producer file unavailable")
    changes = []
    if prior:
        for src in prior["sources"]:
            k = src["name"]
            if src["sha"] != report["inputs"][k]:
                changes.append(k)
                if docs[k]["as_of"] == src["date"]:
                    alerts.append(k + " revised on same date")
        if prior["inputs"] == pins:
            alerts.append("Source files unchanged since previous build")
        require(not prior["confirmed"] or d["confirmed"], "Lost complete watchlist")
    if prior:
        for source in prior["sources"]:
            if docs[source["name"]]["count"] < source["count"]:
                alerts.append(source["name"] + " row count decreased")
    method = dict(
        version=MODEL,
        engine=report["code"],
        weights=report["weights"],
        gates=discovery.GATES,
        policy="Global percentiles, complete inputs per model, no imputation. Sampled SPY residuals. No return verification.",
    )
    from .schedule import deadline

    record = dict(
        deadline=deadline(d["technical"]),
        created=created,
        adapter={
            k: c.digest((BASE / k).read_bytes())
            for k in (
                "refresh.py",
                "export.py",
                "history.js",
                "history.css",
                "library.py",
                "weekly.js",
                "weekly.css",
                "tools.js",
                "schedule.py",
                "movement.py",
                "launch.py",
            )
        },
        asof=d["technical"],
        sources=sources,
        inputs=pins,
        method=method,
        eligible=report["eligible"],
        confirmed=d["confirmed"],
        changed=changes,
        coverage=report["coverage"],
        alerts=alerts,
    )
    if receipt:
        record["publication"] = receipt
        alerts.extend(receipt["warnings"])
    if prior and prior["asof"] < record["asof"] and prior["method"] == method:
        old = root / "versions" / prior["id"] / "models.json"
        d["movement"] = movement(c.decode(old.read_bytes()), report)
    # No study is read. Only the original tracker picks and pending states reach the UI.
    cohorts = ui.rows(docs["tracking"]["data"], "date rule picks", "snapshots")
    for row in cohorts:
        row["maturity"] = ui.maturity(row, d["months"])
    d.update(
        library=library(d, docs),
        experimental=report,
        cohorts=cohorts,
        provenance=sources,
        monitor=dict(current=record, alerts=alerts, history=previous, archived=True),
    )
    archived = render(d)
    artifacts["index.html"] = archived
    record = dict(record, artifacts={k: c.digest(v) for k, v in artifacts.items()})
    version = c.digest(pack(record))
    artifacts["record.json"] = pack(record)
    d["monitor"]["archived"] = False
    current = render(d)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        for key, raw in artifacts.items():
            (stage / key).write_bytes(raw)
            require((stage / key).read_bytes() == raw, "Staging mismatch")
        dest = root / "versions" / version
        require(not dest.exists(), "Version exists")
        stage.rename(dest)
    write(root / ".catalog", pack([version] + [r["id"] for r in previous]))
    write(root / ".active", version.encode())
    write(root / "index.html", current)
    return version


@contextmanager
def locked(root):
    require(not root.is_symlink(), "Unsafe output")
    root = root.resolve()
    require(
        not root.is_relative_to(BASE.parent) or root == BASE / "private",
        "Use an isolated output directory",
    )
    root.mkdir(exist_ok=True, parents=True)
    marker = root / ".indexscope-dev"
    if not marker.exists():
        require(not any(root.iterdir()), "Refuse unrelated output")
        marker.touch(exist_ok=False)
    require(
        not marker.is_symlink() and not (root / "versions").is_symlink(),
        "Unsafe directory",
    )
    with marker.open("r") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        write(root / "index.html", FAIL)
        (root / "versions").mkdir(exist_ok=True)
        yield root, history(root)


def show_archive(root, version, reason):
    records = history(root)
    selected = next((r for r in records if r["id"] == version), None)
    require(selected is not None, "Unknown archive")
    raw = (root / "versions" / version / "index.html").read_bytes()
    require(c.digest(raw) == selected["artifacts"]["index.html"], "Changed view")
    # Render a clean root view from the verified embedded data. No file paths in warnings.
    start = '<script type="application/json" id="snapshot">'
    data = c.decode(raw.decode().split(start, 1)[1].split("</script>", 1)[0])
    require(data["technical"] == selected["asof"], "Archive date")
    warning = (
        f"{reason} · STALE · Last verified snapshot {data['technical']} · Not current"
    )
    data["monitor"].update(
        archived=False,
        history=[r for r in records if r["id"] != version],
        fallback=warning,
    )
    data["monitor"]["alerts"].insert(0, warning)
    write(root / ".active", version.encode())
    write(root / "index.html", render(data))


def rollback(root, version):
    with locked(root) as (root, _):
        show_archive(root, version, "Manual rollback")


def refresh(root, folder, review=None, *, receipt=None):
    require(
        not folder.resolve().is_relative_to(root.resolve())
        and not root.resolve().is_relative_to(folder.resolve()),
        "Separate feed from output",
    )
    with locked(root) as (root, previous):
        active = root / ".active"
        if previous:
            require(
                not active.is_symlink()
                and active.read_text() in {r["id"] for r in previous},
                "Invalid active revision",
            )
        if review is None:
            pins = frozen_pins()
            tracker = BASE.parent / "track_record.json"
        else:
            require(
                not review.is_symlink()
                and not review.resolve().is_relative_to(folder.resolve()),
                "Keep review outside feed",
            )
            pins = c.decode(review.read_bytes())
            tracker = folder / "track_record.json"
        try:
            return stage(root, folder, pins, tracker, previous, receipt)
        except SourceUnavailable:
            if previous:
                show_archive(root, active.read_text(), "Refresh failed")
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--root", type=Path, default=BASE / "private")
    parser.add_argument("--rollback")
    args = parser.parse_args()
    if args.rollback and not args.folder and not args.review:
        rollback(args.root, args.rollback)
    elif args.folder and not args.rollback:
        print(refresh(args.root, args.folder, args.review))
    else:
        parser.error("Choose a feed directory or --rollback VERSION")
