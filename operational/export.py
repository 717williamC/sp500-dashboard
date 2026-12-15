"""Read local, independently pinned producer payloads. No network or generator invocation."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from dashboard_v2 import build as ui, contracts as c
from dashboard_v2.contracts import require
from .sidecar import write_full as write_full

BASE = Path(__file__).resolve().parent
PAGES = ("index", "fundamentals", "weekly", "watchlist")
FULL = "watchlist_full.json"
FIELDS = "t name sector close score Q S"


def pack(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":")).encode()


TECH = "t n s c chg off rsi rv e ed m md a200 a50 stg sc mp pp mps rm mom r3 px ma"
FUND = "t name sector industry price mcap fin period pe pb ps ev_ebitda fcf_yield gross_m op_m net_m roe roic cash_conv int_cov netdebt_ebitda cur_ratio debt_eq rev_g1 rev_g3 eps_g1 eps_g3 op_m_chg share_chg3 Value Quality Strength Growth Overall rank sector_rank Value_cov Quality_cov Strength_cov Growth_cov flags hist"
ETF = "t n g c r1 r3 r12 a200 m ten sc rk px"


def frozen_pins():
    return {
        i["file"]: i["sha"]
        for i in c.decode((ui.HERE / "provenance.json").read_bytes())
        if i["file"] in [*(k + ".html" for k in PAGES), "track_record.json"]
    }


class SourceUnavailable(OSError):
    """Only missing or timed-out reviewed input files."""


def validate_optional(d, watch):
    if watch.get("insmeta") is None:
        require(watch["sugg"] == [] and watch["sugg_total"] == 0, "Undated suggestions")
        # The frozen validator insists on a dated structure. Only validate the
        # other fields through this copy. No proxy date reaches data or storage.
        c.validate_data(dict(d, insider=dict(asof=d["watchDate"], complete=False)))
        d["insider"] = dict(asof=None, complete=False)
    else:
        c.validate_data(d)


def verified(folder, pins, tracking):
    names = {k + ".html" for k in PAGES} | {"track_record.json"}
    require(type(pins) is dict, "Review pins must be an object")
    if FULL in pins or (folder / FULL).exists() or (folder / FULL).is_symlink():
        names.add(FULL)
    require(
        type(pins) is dict
        and all(
            isinstance(h, str) and len(h) == 64 and set(h) <= set("0123456789abcdef")
            for h in pins.values()
        ),
        "Invalid source pin",
    )
    require(set(pins) == names, "Incomplete or unexpected review manifest")
    objects = {}
    unavailable = []
    with TemporaryDirectory() as tmp:
        for key in sorted(names):
            path = tracking if key == "track_record.json" else folder / key
            require(not path.is_symlink(), "Unsafe input")
            try:
                size = path.stat().st_size
                require(path.is_file() and size <= 32_000_000, "Unsafe input")
                raw = path.read_bytes()
            except (FileNotFoundError, TimeoutError):
                unavailable.append(key)
                continue
            require(c.digest(raw) == pins[key], f"Changed source {key}")
            if key.endswith(".html"):
                tail = raw.decode().split("const D = ", 1)
                require(len(tail) == 2, "Missing payload")
                obj, end = json.JSONDecoder(object_pairs_hook=c.unique).raw_decode(
                    tail[1]
                )
                require(tail[1][end:].lstrip().startswith(";"), "Payload boundary")
                (Path(tmp) / key).write_bytes(raw)
            else:
                obj = c.decode(raw)
            pack(obj)
            objects[key] = obj
        if unavailable:
            raise SourceUnavailable(", ".join(unavailable))
        d = ui.capture(Path(tmp))
    validate_optional(d, objects["watchlist.html"])
    track = objects["track_record.json"]
    c.validate_tracking(track)
    tech, fund, week, watch = [objects[k + ".html"] for k in PAGES]
    require(
        week["asof"] == d["technical"]
        and all(x["date"] <= d["technical"] for x in track["snapshots"]),
        "Mixed vintage",
    )
    c.records(week["reports"], "week")
    prior = None
    for r in week["reports"]:
        c.day(r["week"])
        require(
            r["week"] <= week["asof"]
            and (prior is None or prior > r["week"])
            and c.strings(r["summary"]),
            "Weekly history",
        )
        prior = r["week"]
    for r in tech["etf"]["rows"]:
        c.shape(r, ETF)
    for t in tech["rows"]:
        c.shape(t, TECH)
        require(
            len(t["px"]) == 63
            and all(v is None or c.number(v) and v > 0 for v in t["px"]),
            "Price samples",
        )
    for f in fund["rows"]:
        c.shape(f, FUND)
        require(
            type(f["fin"]) is bool and f["fin"] == (f["sector"] == "Financials"),
            "Sector classification",
        )
        for k in ("mcap", "debt_eq", "price"):
            require(f[k] is None or c.number(f[k]), k)
        c.shape(f["hist"], "revenue opinc netinc eps ocf capex")
        for items in f["hist"].values():
            for end, value in items.items():
                require(
                    c.day(end) <= c.day(d["technical"])
                    and (value is None or c.number(value)),
                    "Annual history",
                )
    return d, objects


def reconcile(d, watch, full):
    """Independent projected rule, then actual legacy eligibility and stable order."""
    require(d["rules"] == dict(q=60, flags=1, rm=None), "New watch rules need review")
    funds = ui.by_ticker(d["funds"])
    expected = []
    risks = []
    for t in d["equities"]:
        f = funds[t["t"]]
        quality = f["Quality"]
        stage = t["stg"] == "Stage 2"
        trend = t["a200"] is True and t["m"] is True
        eligible = (
            quality is not None
            and quality >= 60
            and (stage or trend)
            and len(f["flags"]) <= 1
            and "Losing money" not in f["flags"]
        )
        if quality is not None and quality < 40 and t["stg"] == "Stage 4":
            values = [
                x for x in (quality, f["Strength"], f["Overall"]) if x is not None
            ]
            risks.append((t["t"], round(sum(values) / len(values))))
        if eligible:
            parts = [
                f["Quality"],
                f["Strength"],
                f["Overall"],
                100 if stage and trend else 75,
            ]
            parts = [x for x in parts if x is not None]
            expected.append(
                dict(
                    t=t["t"],
                    name=f["name"],
                    sector=f["sector"],
                    close=t["c"],
                    score=round(sum(parts) / len(parts)),
                    Q=f["Quality"],
                    S=f["Strength"],
                )
            )
    expected.sort(key=lambda r: -r["score"])
    n = len(d["watch"])
    require(
        n == min(40, len(expected))
        and expected[:n] == d["watch"]
        and len(expected) == d["watchTotal"],
        "Qualifier mismatch",
    )
    replay = ui.reconstruct(d)
    require([ui.project(r, FIELDS) for r in replay] == expected, "Rule disagreement")

    if full is not None:
        c.shape(full, "schema asof fund_asof rules watch risk sugg")
        require(
            full["schema"] == "watchlist.full.v1"
            and all(full[k] == watch[k] for k in ("asof", "fund_asof", "rules")),
            "Producer lineage",
        )
    for name in ("watch", "risk", "sugg"):
        rows = (full or watch)[name]
        require(
            c.count(watch[name + "_total"])
            and len(watch[name]) == min(40, watch[name + "_total"])
            and rows[:40] == watch[name]
            and (full is None or len(rows) == watch[name + "_total"]),
            "Producer slice",
        )
        require(
            c.records(rows, empty=True) <= funds.keys(),
            "Unexpected producer identifier",
        )
    if full is not None:
        require(
            [ui.project(r, FIELDS) for r in full["watch"]] == expected,
            "Producer order, fields or scores",
        )
        risks.sort(key=lambda pair: pair[1])
        require(
            [(r["t"], r["score"]) for r in full["risk"]] == risks,
            "Risk order or scores",
        )
        d["watch"] = expected
        d["suggested"] = ui.rows(full, "t name sector close Q S", "sugg")
        validate_optional(d, watch)
    return replay


def exports(folder, pins, tracking):
    d, src = verified(folder, pins, tracking)
    tech, fund, week, watch = [src[k + ".html"] for k in PAGES]
    full = src.get(FULL)
    replay = reconcile(d, watch, full)
    tracking = src["track_record.json"]
    confirmed = full is not None
    result = {}

    def add(name, stamp, items, total, payload, *files):
        require(c.count(total) and total >= len(items), "Control count")
        result[name] = dict(
            schema="indexscope." + name + ".v2",
            as_of=stamp,
            count=len(items),
            expected=total,
            coverage="complete" if len(items) == total else "partial",
            sources={k: pins[k] for k in files},
            data=payload,
        )

    add(
        "technical",
        d["technical"],
        tech["rows"],
        d["breadth"]["n"],
        ui.project(tech, "asof rows screens params breadth sectors hl top"),
        "index.html",
    )
    # Backtest summaries embedded in screen rows are outside the descriptive contract.
    for screen in result["technical"]["data"]["screens"]:
        screen.pop("bt", None)
        screen.pop("btkey", None)
    add(
        "fundamental",
        d["fundamental"],
        fund["rows"],
        d["breadth"]["n"],
        ui.project(fund, "asof fetched rows sectors mkt weights"),
        "fundamentals.html",
    )
    add("etf", d["etf"], d["etfs"], len(d["etfs"]), tech["etf"], "index.html")
    add(
        "weekly",
        d["weekly"]["week"],
        week["reports"],
        len(week["reports"]),
        week,
        "weekly.html",
    )
    lists = ui.project(
        watch,
        "asof fund_asof rules watch_total risk_total sugg_total insmeta insrule market track",
    )
    lists["track"] = {"months": d["months"]}
    lists.update(ui.project(full or watch, "watch risk sugg"))
    add(
        "watchlist",
        d["watchDate"],
        lists["watch"],
        d["watchTotal"],
        lists,
        "watchlist.html",
        *([FULL] if confirmed else []),
    )
    result["watchlist"]["lists"] = {
        k: dict(count=len(lists[k]), expected=lists[k + "_total"])
        for k in ("watch", "risk", "sugg")
    }
    add(
        "tracking",
        max(r["date"] for r in tracking["snapshots"]),
        tracking["snapshots"],
        len(tracking["snapshots"]),
        tracking,
        "track_record.json",
    )
    d.update(confirmed=confirmed, reconstructed=[] if confirmed else replay)
    return d, result
