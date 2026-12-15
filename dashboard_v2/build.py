"""Offline V1 adapter. Read local exports only. Never execute page code."""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = "dashboard.snapshot.v1"


def load(path):
    try:
        raw = path.read_bytes()
        text = raw.decode()
        if path.suffix == ".html":
            text = text.split("const D = ", 1)[1]
            data, end = json.JSONDecoder().raw_decode(text)
            if not text[end:].lstrip().startswith(";"):
                raise ValueError
        else:
            data = json.loads(text)
        if isinstance(data, dict):
            return data, hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError, IndexError):
        pass
    return {}, None


def project(record, fields):
    return {k: record.get(k) for k in fields.split()} if isinstance(record, dict) else {}


def rows(data, fields, key="rows"):
    items = data.get(key)
    if not isinstance(items, list):
        return []
    return [project(r, fields) for r in items if isinstance(r, dict)]


def capture(folder):
    sources = {k: load(folder / (k + ".html")) for k in ("index", "fundamentals", "weekly", "watchlist")}
    tech, fund, week, watch = [v[0] for v in sources.values()]
    etf = project(tech.get("etf"), "rows asof")
    reports = rows(week, "week summary", "reports")
    return dict(version=VERSION, hashes={k: v[1] for k, v in sources.items()},
                technical=tech.get("asof"), equities=rows(tech, "t n s c chg rsi sc stg off"),
                screens=rows(tech, "name tickers", "screens"),
                breadth=project(tech.get("breadth"), "n a200 a50 m50 e821 hi lo"),
                hl=tech.get("hl"), sector=rows(tech, "s n a200 a50 chg", "sectors"),
                funds=rows(fund, "t name sector period pe Quality Value Strength Growth Overall"),
                fundamental=fund.get("asof"), fetched=fund.get("fetched"),
                etfs=rows(etf, "t n g c px r1 r3 r12 rk"), etf=etf.get("asof"),
                weekly=reports[0] if reports else {}, watchDate=watch.get("asof"),
                watchFund=watch.get("fund_asof"), watchTotal=watch.get("watch_total"),
                watch=rows(watch, "t name sector close score Q S", "watch"),
                insider=project(watch.get("insmeta"), "asof complete"),
                suggested=rows(watch, "t name sector close Q S", "sugg"))


def combine(data, root):
    if data.get("version") != VERSION:
        raise ValueError("Unsupported snapshot version")
    bt, _ = load(root / "backtest_summary.json")
    tracking, _ = load(root / "track_record.json")
    if bt.get("version") != 2 or not isinstance(bt.get("signals"), dict):
        bt = {}
    events = [dict(signal=k, **project(v, "n avg win edge")) for k, v in bt.get("signals", {}).items()]
    cohorts = rows(tracking, "date rule picks", "snapshots")
    for cohort in cohorts:
        cohort["picks"] = rows(cohort, "t insiders total", "picks")
    return dict(data, events=events, period=bt.get("period"),
                baseline=project(bt.get("baseline"), "avg3").get("avg3"), cohorts=cohorts)


def encode(data):
    return json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")


def build():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=Path, help="Local saved Pages directory")
    parser.add_argument("--save", action="store_true", help="Replace only the prototype snapshot")
    args = parser.parse_args()
    snapshot = HERE / "snapshot.json"
    data = capture(args.pages) if args.pages else json.loads(snapshot.read_text())
    payload = encode(combine(data, HERE.parent))
    if args.save and args.pages:
        snapshot.write_text(encode(data) + "\n")
    template = (HERE / "index.tpl").read_text()
    html = template.replace("@CSS@", (HERE / "style.css").read_text())
    html = html.replace("@JS@", (HERE / "app.js").read_text()).replace("@DATA@", payload)
    out = HERE / "dist"
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text(html)


if __name__ == "__main__":
    build()
