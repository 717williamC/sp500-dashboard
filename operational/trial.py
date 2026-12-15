"""Private Dec 14 replay. Only copied producer code runs under -I -S."""

from io import BytesIO
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from zipfile import ZipFile
from xml.etree import ElementTree

from .export import BASE, FULL, frozen_pins, pack, reconcile, require, verified, c, ui

BASELINE = "95be46d"
WORKBOOK = "b1a041c9f8fc248d78402b0197b0e3817b5e801ae3bb5483e2102cd05b131a59"
# Capture directly on function return, independently of the emitter.
DRIVER = """
import json,sys,os
sys.path.insert(0,os.getcwd())
import watchlist
def observe(frame,event,value):
    if frame.f_code is watchlist.build.__code__ and event=="return":
        with open("memory.json","x") as stream:
            json.dump({k:frame.f_locals[k] for k in ("watch","risk","sugg")},stream,allow_nan=False)
sys.setprofile(observe)
watchlist.build()
sys.setprofile(None)
"""


def workbook(path):
    raw = path.read_bytes()
    require(c.digest(raw) == WORKBOOK, "Wrong trial workbook")
    with ZipFile(BytesIO(raw)) as archive:
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet2.xml"))
    rows = [
        {cell.get("r").rstrip("0123456789"): "".join(cell.itertext()) for cell in row}
        for row in sheet.find("{*}sheetData")
    ]
    header = rows[0]
    result = {r["A"]: {header[k]: v for k, v in r.items()} for r in rows[1:]}
    require(len(result) == len(rows) - 1 == 503, "Workbook universe")
    return result


def inputs(source):
    projection, docs = verified(
        source, frozen_pins(), BASE.parent / "track_record.json"
    )
    index = docs["index.html"]
    stocks = {}
    book = workbook(source / "latest_screen.xlsx")
    for r in index["rows"]:
        w = book[r["t"]]
        require(
            (w["Above 200 SMA"] == "Yes") == bool(r["a200"])
            and (w["50 > 200 SMA"] == "Yes") == bool(r["m"])
            and (w["Stage"] or None) == r["stg"]
            and round(float(w["Close"]), 2) == r["c"],
            "Workbook mismatch",
        )
        stocks[r["t"]] = dict(
            name=r["n"],
            sector=r["s"],
            close=r["c"],
            stage=r["stg"],
            m50=r["m"],
            e821=r["e"],
            bull_days=r["ed"] if r["e"] else None,
            new_high=w["New 52W High (5d)"] == "Yes",
            rm_pct=round(float(w["Resid Pctile"]), 0)
            if w.get("Resid Pctile")
            else None,
            **ui.project(r, "chg off rsi px ma a200"),
        )
    return (
        projection,
        docs,
        {
            "technical_latest.json": pack(dict(asof=index["asof"], stocks=stocks)),
            "fundamentals_latest.json": pack(
                dict(
                    asof=index["asof"],
                    companies=ui.by_ticker(docs["fundamentals.html"]["rows"]),
                )
            ),
        },
    )


def run(source, out):
    require(not out.resolve().is_relative_to(BASE.parent), "Private storage only")
    out.mkdir(mode=0o700)
    projection, docs, files = inputs(source)
    original = subprocess.check_output(
        ["git", "show", BASELINE + ":watchlist.py"], cwd=BASE
    )
    patch = (BASE / "watchlist.proposed.patch").read_bytes()
    (out / "trial.patch").write_bytes(patch)
    for name in ("control", "patched"):
        folder = out / name
        folder.mkdir()
        for filename, raw in files.items():
            (folder / filename).write_bytes(raw)
        (folder / "watchlist.py").write_bytes(original)
        env = {}
        if name == "patched":
            subprocess.run(["git", "apply", "-"], input=patch, cwd=folder, check=True)
            (folder / "operational").mkdir()
            (folder / "operational/sidecar.py").write_bytes(
                (BASE / "sidecar.py").read_bytes()
            )
            env["INDEXSCOPE_FULL_WATCHLIST"] = FULL
        subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", DRIVER],
            cwd=folder,
            env=env,
            check=True,
        )
    before = out / "control"
    after = out / "patched"
    for name in ["memory.json", "watchlist.html"]:
        require(
            (before / name).read_bytes() == (after / name).read_bytes(),
            "Producer changed " + name,
        )
    body = c.decode((after / FULL).read_bytes())
    memory = c.decode((before / "memory.json").read_bytes())
    published = docs["watchlist.html"]
    result = {}
    for key in ("watch", "risk", "sugg"):
        require(pack(memory[key]) == pack(body[key]), "Unsliced array mismatch")
        if key != "sugg":
            require(len(memory[key]) == published[key + "_total"], "Unexpected total")
            require(
                pack(memory[key][:40]) == pack(published[key]),
                "Published prefix mismatch " + key,
            )
        result[key] = dict(count=len(memory[key]), sha256=c.digest(pack(memory[key])))
    # Exercise the full-array consumer on the trial payload only. Never label
    # this replay as the scheduled job or promote it into the published feed.
    trial_page, _ = ui.load(after / "watchlist.html")
    projection["suggested"] = []
    reconcile(projection, trial_page, body)
    report = dict(
        scope="Trial replay only",
        completed=datetime.now(timezone.utc).isoformat(),
        arrays=result,
        originals=frozen_pins() | {"latest_screen.xlsx": WORKBOOK},
        artifacts={
            str(f.relative_to(out)): dict(
                sha256=c.digest(f.read_bytes()), mtime_ns=f.stat().st_mtime_ns
            )
            for f in sorted(out.rglob("*"))
            if f.is_file()
        },
    )
    (out / "trial.json").write_bytes(pack(report))
    print(result)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
