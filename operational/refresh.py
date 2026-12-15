"""Manual local builds. Never update production or dashboard_v2/dist."""

import argparse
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
from .export import BASE, exports, frozen_pins, pack, require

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
            "Local research exports. Publication times unavailable.",
        ),
        ("Event study uses the window end.", "Model scores are descriptive only."),
        ("return issues;", "return issues.concat(D.monitor.alerts);"),
        (" confirmed producer qualifiers.", " reconciled producer qualifiers."),
        (
            "Scores are unvalidated and do not predict a probability.",
            "Descriptive only. No verified total returns or predictive probabilities.",
        ),
    ]:
        app = replace_once(app, old, new)
    js = "\n".join(
        [
            app,
            (ui.HERE / "discovery.js").read_text(),
            (ui.HERE / "research.js").read_text(),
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
            (ui.HERE / "style.css").read_text() + (BASE / "history.css").read_text(),
        ),
        ("@JS@", js),
        ("@DATA@", ui.encode(data)),
    ]:
        template = replace_once(template, old, new)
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
        item = c.decode((folder / "record.json").read_bytes())
        require(folder.name == c.digest(pack(item)), "History integrity")
        for path, h in item["artifacts"].items():
            require(
                re.fullmatch(r"[a-z]+\.(json|html)", path)
                and not (folder / path).is_symlink()
                and c.digest((folder / path).read_bytes()) == h,
                "Changed artifact",
            )
        result.append(dict(item, id=folder.name))
    return sorted(result, key=lambda r: r["created"], reverse=True)


def stage(root, folder, pins, tracker):
    previous = history(root)
    d, docs = exports(folder, pins, tracker)
    report = compute(d, docs)
    prior = previous[0] if previous else None
    created = datetime.now(timezone.utc).isoformat()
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
    alerts = ["Publication times unavailable"]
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
    record = dict(
        created=created,
        adapter={
            k: c.digest((BASE / k).read_bytes())
            for k in ("refresh.py", "export.py", "history.js", "history.css")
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
    # No study is read. Only the original tracker picks and pending states reach the UI.
    cohorts = ui.rows(docs["tracking"]["data"], "date rule picks", "snapshots")
    for row in cohorts:
        row["maturity"] = ui.maturity(row, d["months"])
    d.update(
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
    write(root / "index.html", current)
    return version


def refresh(root, folder, review=None):
    require(not root.is_symlink(), "Unsafe output")
    root = root.resolve()
    require(
        not folder.resolve().is_relative_to(root) and root != folder.resolve(),
        "Separate feed from output",
    )
    require(
        not root.is_relative_to(BASE.parent) or root == BASE / "local",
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
        if review is None:
            pins = frozen_pins()
            tracker = BASE.parent / "track_record.json"
        else:
            require(
                not review.resolve().is_relative_to(folder.resolve()),
                "Keep review outside feed",
            )
            pins = c.decode(review.read_bytes())
            tracker = folder / "track_record.json"
        return stage(root, folder, pins, tracker)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    print(refresh(BASE / "local", args.folder, args.review))
