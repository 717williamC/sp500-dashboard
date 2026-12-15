"""Daily USD interchange format. Unverified adjustments never enter return panels."""

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
import math
import re

import pandas as pd

from ..integrity import annual_screen
from ..timebase import exchange


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key")
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def day(s):
    d = date.fromisoformat(s)
    require(d.isoformat() == s, "Noncanonical date")
    return pd.Timestamp(d)


def instant(s):
    t = pd.Timestamp(s)
    require(t.tz is not None, "Missing time zone")
    return t


def positive(x):
    return type(x) in (float, int) and math.isfinite(x) and x > 0


@dataclass
class Panel:
    manifest: dict
    levels: pd.DataFrame
    origins: pd.DataFrame
    closes: pd.DataFrame
    problems: dict
    hashes: dict

    def coverage(self):
        return dict(
            expected=len(self.levels),
            usable=self.levels.count().to_dict(),
            exclusions=self.problems,
            hashes=self.hashes,
        )


def ingest(files):
    """files maps source names to original bytes, including manifest and prices."""
    hashes = {k: sha256(v).hexdigest() for k, v in files.items()}
    m = decode(files["manifest"])
    require(
        m["schema"] == "daily-1"
        and m["currency"] == "USD"
        and m["kind"] in ("synthetic", "research"),
        "Unsupported feed",
    )
    for k in ("provider", "license", "method", "identity_evidence", "action_evidence"):
        require(isinstance(m[k], str) and m[k].strip(), k)
    require(
        m["sources"] == {k: v for k, v in hashes.items() if k != "manifest"},
        "Source digest mismatch",
    )
    if m["kind"] == "research":
        evidence = {"vendor", m["identity_evidence"], m["action_evidence"]}
        require(
            len(evidence) == 3
            and not evidence.intersection({"prices", "manifest"})
            and all(files.get(k) for k in evidence),
            "Missing original evidence",
        )
        require(
            instant(m["retrieved"]) <= pd.Timestamp.now(tz="UTC"), "Future retrieval"
        )
    cal = exchange()
    start, end = day(m["start"]), day(m["end"])
    require(
        cal.is_session(start) and cal.is_session(end) and start <= end,
        "Invalid endpoints",
    )
    dates = cal.sessions_in_range(start, end)
    require(
        cal.session_close(end) <= instant(m["published"]) <= instant(m["retrieved"]),
        "Publication chronology",
    )
    roster = m["universe"]
    symbols = set()
    identities = set()
    for key, r in roster.items():
        require(
            re.fullmatch(r"[A-Za-z0-9_.-]+", key)
            and re.fullmatch(r"[A-Z][A-Z0-9.-]*", r["symbol"])
            and r["symbol"] not in symbols,
            "Ambiguous identifier",
        )
        symbols.add(r["symbol"])
        require(
            all(isinstance(r[x], str) and r[x].strip() for x in ("issuer", "class")),
            "Missing issuer or class",
        )
        identity = (r["issuer"], r["class"])
        require(identity not in identities, "Duplicate economic security")
        identities.add(identity)
        if r["role"] in ("stock", "sector"):
            require(
                isinstance(r["sector"], str) and r["sector"].strip(), "Missing sector"
            )
        require(r["role"] in ("stock", "sector", "benchmark"), "Unknown role")
        require(
            (r["role"] == "benchmark") == (r["symbol"] in ("SPY", "RSP")),
            "Benchmark mismatch",
        )
    require({"SPY", "RSP"} <= symbols, "Incomplete benchmark roster")
    data = {k: {} for k in roster}
    for row in decode(files["prices"]):
        sid = row["id"]
        d = day(row["date"])
        require(
            sid in data and d in dates and d not in data[sid],
            "Unexpected or duplicate observation",
        )
        data[sid][d] = row
    levels = pd.DataFrame(index=dates, columns=list(roster), dtype=float)
    closes = levels.copy()
    origins = pd.DataFrame(pd.NaT, index=dates, columns=list(roster))
    issues = {}
    for sid, r in roster.items():
        previous = None
        for d in dates:
            q = data[sid].get(d)
            try:
                require(
                    r["verified"] is True and day(r["from"]) <= d <= day(r["to"]),
                    "identity",
                )
                require(q is not None, "missing")
                require(q["symbol"] == r["symbol"], "symbol change")
                require(q.get("origin") == str(d.date()), "stale or unknown origin")
                require(positive(q["close"]), "invalid close")
                closes.at[d, sid] = q["close"]
                origins.at[d, sid] = d
                require(q["basis"] == "verified_total_return", "unverified adjustment")
                require(
                    q["actions_verified"] is True
                    and q["event"] in ("none", "ordinary"),
                    "unresolved action",
                )
                split, div = q["split"], q["dividend"]
                require(
                    positive(split)
                    and (positive(div) or (type(div) in (int, float) and div == 0)),
                    "invalid action",
                )
                require(
                    (q["event"] == "none") == (split == 1 and div == 0),
                    "event mismatch",
                )
                require(positive(q["level"]), "invalid level")
                if previous:
                    expected = (
                        previous["level"]
                        * split
                        * (q["close"] + div)
                        / previous["close"]
                    )
                    require(
                        math.isclose(expected, q["level"], rel_tol=1e-7), "return chain"
                    )
                levels.at[d, sid] = q["level"]
                previous = q
            except (ValueError, KeyError, TypeError) as e:
                issues.setdefault(sid, {})[str(d.date())] = str(e)
                previous = None
    return Panel(m, levels, origins, closes, issues, hashes)


def sec_packet(panel, sid, files):
    """Strict SEC Companyfacts + Submissions subset, with independently timed release evidence."""
    m = panel.manifest
    r = m["universe"][sid]
    require(
        panel.hashes == {k: sha256(v).hexdigest() for k, v in files.items()},
        "Changed sources",
    )
    facts, sub, proof = [
        decode(files[sid + "." + name]) for name in ("facts", "submissions", "evidence")
    ]
    cik = r["cik"]
    require(
        r["role"] == "stock"
        and r["single_class"] is True
        and r["verified"] is True
        and re.fullmatch(r"[0-9]{10}", cik)
        and int(cik) > 0
        and str(facts["cik"]).zfill(10) == sub["cik"] == proof["cik"] == cik
        and sum(v.get("cik") == cik for v in m["universe"].values()) == 1
        and proof["security"] == sid
        and proof["verified"] is True
        and proof["source"]
        and proof["cap_date"] == m["end"]
        and positive(proof["cap"]),
        "Ambiguous issuer or valuation",
    )
    require(m["end"] not in panel.problems.get(sid, {}), "Unverified valuation quote")
    if m["kind"] == "research":
        require(files.get(proof["source"]), "Missing capitalization evidence")
    recent = sub["filings"]["recent"]

    def pick(key, tag, unit, form):
        ev = proof[key]
        acc = ev["accession"]
        require(
            re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc)
            and recent["accessionNumber"].count(acc) == 1,
            "Accession",
        )
        j = recent["accessionNumber"].index(acc)
        rows = [
            v
            for v in facts["facts"]["dei" if unit == "shares" else "us-gaap"][tag][
                "units"
            ][unit]
            if v["accn"] == acc and v["end"] == ev["end"]
        ]
        require(
            len(rows) == 1
            and rows[0]["form"] == recent["form"][j]
            and recent["form"][j] in form,
            "Ambiguous filing",
        )
        v = rows[0]
        require(
            type(v["val"]) in (int, float)
            and math.isfinite(v["val"])
            and v["filed"] == recent["filingDate"][j]
            and day(v["filed"]) <= day(m["end"]),
            "Fact mismatch",
        )
        if unit == "USD":
            require(
                330 <= (day(v["end"]) - day(v["start"])).days <= 370
                and recent["reportDate"][j] == v["end"],
                "Nonannual",
            )
        return dict(
            end=v["end"],
            accession=acc,
            accepted=recent["acceptanceDateTime"][j],
            published=ev["published"],
        ), v["val"]

    annual, ni = pick("annual", "NetIncomeLoss", "USD", {"10-K"})
    sh, count = pick(
        "shares", "EntityCommonStockSharesOutstanding", "shares", {"10-Q", "10-K"}
    )
    require(
        positive(count) and count == int(count) and proof["basis_verified"] is True,
        "Share basis",
    )
    return annual_screen(
        dict(
            issuer=cik,
            security=sid,
            sector=r["sector"],
            single_class=True,
            currency="USD",
            price_date=m["end"],
            price=panel.closes[sid].iloc[-1],
            basis_verified=True,
            cap=proof["cap"],
            annual=dict(annual, netinc=ni),
            shares=dict(sh, count=count),
        ),
        m["end"],
    )
