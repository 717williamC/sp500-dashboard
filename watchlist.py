"""
S&P 500 Watchlist (technical + fundamental crossover)
-----------------------------------------------------
Combines the two sides of the dashboard with fixed rules taken from what the
backtests found (both sides managed RISK better than they picked winners):

  Watchlist   strong business + healthy trend
              - Quality score >= 60 within its sector (high-Quality names crashed ~1/3 less often)
              - Stage 2 (above a rising 30-week average) OR uptrend (above 200-day, 50-day above 200-day)
              - at most one red flag, and not losing money

  Risk list   weak business + broken trend
              - Quality score < 40 within its sector
              - Stage 4 (below a falling 30-week average)

Each stock lists the reasons it qualified and any cautions. The same rules are
backtested in fundamentals_backtest.py; results show on the page when available.

Reads technical_latest.json (from sp500_screener.py) and fundamentals_latest.json
(from fundamentals.py --build). Run after both:
    %run watchlist.py
Output: watchlist.html
"""

import json
import os

WATCH_MIN_QUALITY = 60
RISK_MAX_QUALITY = 40
MAX_FLAGS = 1
MAX_LIST = 40


def ok(v):
    return v is not None and v == v


def qualifies(t, f, rm_cut=None):
    """Exactly the rule the backtest tests. rm_cut: residual momentum percentile a stock must be above,
    used only if the fundamentals backtest adopted that filter (stocks without a value are not excluded)."""
    q = f.get("Quality")
    stage2 = t.get("stage") == "Stage 2"
    uptrend = bool(t.get("a200")) and bool(t.get("m50"))
    flags = f.get("flags", [])
    watch = ok(q) and q >= WATCH_MIN_QUALITY and (stage2 or uptrend) and len(flags) <= MAX_FLAGS and "Losing money" not in flags
    if watch and rm_cut is not None and ok(t.get("rm_pct")) and t["rm_pct"] <= rm_cut:
        watch = False
    risk = ok(q) and q < RISK_MAX_QUALITY and t.get("stage") == "Stage 4"
    return watch, risk, stage2, uptrend


def reasons_for(t, f, stage2, uptrend):
    r, c = [], []
    q, v, s, g = (f.get(k) for k in ("Quality", "Value", "Strength", "Growth"))
    r.append(f"Quality {round(q)}: top {max(1, round(100 - q))}% of its sector" if q >= 80 else f"Quality {round(q)}: above most of its sector")
    if stage2:
        r.append("Stage 2: above a rising 30-week average")
    if uptrend:
        r.append("Uptrend: above the 200-day, 50-day above the 200-day")
    if ok(s) and s >= 70:
        r.append(f"Strong balance sheet (Strength {round(s)})")
    if ok(f.get("netdebt_ebitda")) and f["netdebt_ebitda"] < 0:
        r.append("More cash than debt")
    if ok(v) and v >= 70:
        r.append(f"Cheap vs. its sector (Value {round(v)})")
    if ok(g) and g >= 70:
        r.append(f"Growing faster than its sector (Growth {round(g)})")
    if ok(f.get("roic")) and f["roic"] >= 0.15:
        r.append(f"High return on capital (ROIC {f['roic'] * 100:.0f}%)")
    if not f.get("flags"):
        r.append("No red flags")
    rsi = t.get("rsi")
    if ok(rsi) and rsi <= 40:
        r.append(f"Pulled back: RSI {round(rsi)} inside an uptrend")
    if t.get("e821") and ok(t.get("bull_days")) and t["bull_days"] <= 5:
        r.append(f"Fresh 8/21 bull cross ({round(t['bull_days'])}d ago)")
    if t.get("new_high"):
        r.append("New 52-week high")
    rp = t.get("rm_pct")
    if ok(rp) and rp >= 80:
        r.append(f"Strong residual momentum: top {max(1, round(100 - rp))}% after removing the market")
    # cautions
    if ok(rsi) and rsi >= 70:
        c.append(f"RSI {round(rsi)}: extended")
    for fl in f.get("flags", []):
        c.append(fl)
    if ok(v) and v <= 25:
        c.append(f"Expensive vs. its sector (Value {round(v)})")
    if ok(g) and g <= 25:
        c.append(f"Slow growth vs. its sector (Growth {round(g)})")
    if ok(t.get("off")) and t["off"] <= -20:
        c.append(f"{t['off']:.0f}% below its 52-week high")
    if ok(rp) and rp <= 20:
        c.append("Weak residual momentum: bottom 20% after removing the market")
    return r, c


def risk_reasons(t, f):
    r = [f"Quality {round(f['Quality'])}: bottom of its sector", "Stage 4: below a falling 30-week average"]
    s = f.get("Strength")
    if ok(s) and s <= 30:
        r.append(f"Weak balance sheet (Strength {round(s)})")
    r += f.get("flags", [])
    if ok(t.get("off")) and t["off"] <= -30:
        r.append(f"{t['off']:.0f}% below its 52-week high")
    return r


INSIDER_FILTERS = {   # rule key from the backtest -> which filters apply on top of the insider trigger
    "ins_any": (False, False), "ins_quality": (True, False), "ins_quality_trend": (True, True)}


def suggested(T, Fd, ins_live, ins_bt):
    """Stocks with recent insider buying that pass the filters the backtest kept."""
    if not ins_live:
        return [], None
    dec = (ins_bt or {}).get("decision") or {}
    rule = dec.get("rule") or "ins_any"
    need_fund, need_trend = INSIDER_FILTERS.get(rule, (False, False))
    out = []
    for tk, ins in ins_live.get("companies", {}).items():
        t, f = T["stocks"].get(tk), Fd["companies"].get(tk)
        if not t:
            continue
        f = f or {}
        q, flags = f.get("Quality"), f.get("flags", [])
        fund_ok = ok(q) and q >= WATCH_MIN_QUALITY and len(flags) <= MAX_FLAGS and "Losing money" not in flags
        stage2 = t.get("stage") == "Stage 2"
        uptrend = bool(t.get("a200")) and bool(t.get("m50"))
        if (need_fund and not fund_ok) or (need_trend and not (stage2 or uptrend)):
            continue
        cautions = []
        if t.get("stage") == "Stage 4":
            cautions.append("Stage 4: below a falling 30-week average")
        if ok(q) and q < RISK_MAX_QUALITY:
            cautions.append(f"Low Quality score ({round(q)})")
        cautions += [x for x in flags]
        if ok(t.get("rsi")) and t["rsi"] >= 70:
            cautions.append(f"RSI {round(t['rsi'])}: extended")
        if ok(t.get("rm_pct")) and t["rm_pct"] <= 20:
            cautions.append("Weak residual momentum: bottom 20% after removing the market")
        good = []
        if fund_ok:
            good.append(f"Quality {round(q)}, no more than {MAX_FLAGS} red flag, profitable")
        if stage2 or uptrend:
            good.append("Healthy trend: " + ("Stage 2" if stage2 else "above the 200-day, 50-day above it"))
        out.append({"t": tk, "name": f.get("name") or t.get("name") or ins.get("name"), "sector": f.get("sector") or t.get("sector"),
                    "close": t.get("close"), "rsi": t.get("rsi"), "off": t.get("off"), "stage": t.get("stage"), "pe": f.get("pe"),
                    "Q": q, "V": f.get("Value"), "S": f.get("Strength"), "G": f.get("Growth"), "rmp": t.get("rm_pct"),
                    "px": t.get("px", []), "ma": t.get("ma", []), "ins": ins, "good": good, "cautions": cautions})
    out.sort(key=lambda d: (-d["ins"]["insiders"], -d["ins"]["total"]))
    return out, rule


def build(tech_path="technical_latest.json", fund_path="fundamentals_latest.json",
          bt_path="fundamentals_backtest.json", out="watchlist.html", ins_path="insiders_latest.json",
          track_path="track_scores.json"):
    with open(tech_path) as fh:
        T = json.load(fh)
    with open(fund_path) as fh:
        Fd = json.load(fh)
    bt, ins_bt, ins_live = None, None, None
    if os.path.exists(bt_path):
        with open(bt_path) as fh:
            full = json.load(fh)
        bt, ins_bt = full.get("watchlist"), full.get("insider")
    if os.path.exists(ins_path):
        with open(ins_path) as fh:
            ins_live = json.load(fh)
    track = None
    if os.path.exists(track_path):
        with open(track_path) as fh:
            track = json.load(fh)
    decision = (bt or {}).get("decision") or {}
    rm_cut = decision.get("cut") if decision.get("adopt") else None
    rmtest = None
    if bt and "watch_same_months" in bt:
        rmtest = {"base": bt["watch_same_months"], "adopt": decision.get("adopt"), "label": decision.get("label"),
                  "variants": [bt[k] for k in ("rm_not_bottom20", "rm_top_half") if k in bt]}

    watch, risk = [], []
    for tk, t in T["stocks"].items():
        f = Fd["companies"].get(tk)
        if not f:
            continue
        w, rk, stage2, uptrend = qualifies(t, f, rm_cut)
        base = {"t": tk, "name": f.get("name") or t.get("name"), "sector": f.get("sector") or t.get("sector"),
                "close": t.get("close"), "chg": t.get("chg"), "rsi": t.get("rsi"), "off": t.get("off"),
                "stage": t.get("stage"), "pe": f.get("pe"), "mcap": f.get("mcap"),
                "Q": f.get("Quality"), "V": f.get("Value"), "S": f.get("Strength"), "G": f.get("Growth"), "O": f.get("Overall"),
                "px": t.get("px", []), "ma": t.get("ma", []), "rmp": t.get("rm_pct")}
        if w:
            reasons, cautions = reasons_for(t, f, stage2, uptrend)
            trend = 100 if (stage2 and uptrend) else 75
            parts = [x for x in (f.get("Quality"), f.get("Strength"), f.get("Overall"), trend) if ok(x)]
            watch.append({**base, "score": round(sum(parts) / len(parts)), "reasons": reasons, "cautions": cautions})
        elif rk:
            parts = [x for x in (f.get("Quality"), f.get("Strength"), f.get("Overall")) if ok(x)]
            risk.append({**base, "score": round(sum(parts) / len(parts)) if parts else None, "reasons": risk_reasons(t, f)})
    watch.sort(key=lambda d: -d["score"])
    risk.sort(key=lambda d: (d["score"] if d["score"] is not None else 99))
    sugg, ins_rule = suggested(T, Fd, ins_live, ins_bt)
    payload = {"asof": T.get("asof"), "fund_asof": Fd.get("asof"), "watch": watch[:MAX_LIST], "watch_total": len(watch),
               "sugg": sugg[:MAX_LIST], "sugg_total": len(sugg), "insbt": ins_bt, "insrule": ins_rule, "track": track,
               "insmeta": {k: ins_live.get(k) for k in ("asof", "window", "min_value", "complete")} if ins_live else None,
               "risk": risk[:MAX_LIST], "risk_total": len(risk), "bt": bt, "market": T.get("market"), "rmtest": rmtest,
               "rules": {"q": WATCH_MIN_QUALITY, "rq": RISK_MAX_QUALITY, "flags": MAX_FLAGS, "rm": rm_cut, "rmlabel": decision.get("label")}}
    html = PAGE.replace("__DATA__", json.dumps(payload, default=str).replace("</", "<\\/"))
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"Watchlist: {len(watch)} stocks qualify (showing top {min(len(watch), MAX_LIST)}); risk list: {len(risk)}; "
          f"insider-buying list: {len(sugg)}" + ("" if ins_live else " (no insiders_latest.json yet)") + ".")
    print(f"Saved: {os.path.abspath(out)}")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>S&amp;P 500 Watchlist</title>
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="#0b1020">
<style>
:root{
  --bg:#f5f6f8; --panel:#ffffff; --ink:#111827; --muted:#6b7280; --faint:#9ca3af; --line:#e5e7eb; --soft:#f3f4f6;
  --up:#047857; --up-bg:#e7f6ef; --dn:#b91c1c; --dn-bg:#fdeeee; --warn:#92400e; --warn-bg:#fdf3e1;
  --accent:#a16207; --accent-ink:#fff; --shadow:0 1px 2px rgba(16,24,40,.04),0 1px 3px rgba(16,24,40,.06);
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --warn:#fbbf24; --warn-bg:#33270e;
  --accent:#facc15; --accent-ink:#0b0f19; --shadow:none;
}}
:root[data-theme="dark"]{
  --bg:#0b0f19; --panel:#121826; --ink:#e6e9ef; --muted:#9aa3b2; --faint:#6b7486; --line:#222b3c; --soft:#182032;
  --up:#34d399; --up-bg:#0f2e24; --dn:#f87171; --dn-bg:#341819; --warn:#fbbf24; --warn-bg:#33270e;
  --accent:#facc15; --accent-ink:#0b0f19; --shadow:none;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1240px;margin:0 auto;padding:22px 16px 56px}
.num{font-variant-numeric:tabular-nums}
.switch{display:inline-flex;flex-wrap:wrap;max-width:100%;background:var(--soft);border:1px solid var(--line);border-radius:99px;padding:3px;margin-bottom:16px}
.switch a{padding:6px 14px;border-radius:99px;font-weight:600;font-size:13px;color:var(--muted);text-decoration:none}
.switch a.on{background:var(--accent);color:var(--accent-ink)}
.switch a:not(.on):hover{color:var(--ink)}
@media (max-width:420px){.switch a{padding:6px 9px;font-size:12.5px}}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
h1{font-size:24px;line-height:1.2;margin:0;letter-spacing:-.02em}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
.iconbtn{background:var(--panel);border:1px solid var(--line);color:var(--muted);border-radius:8px;padding:6px 10px;font:inherit;font-size:13px;cursor:pointer}
.rules{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:18px 0}
.rule{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 16px;box-shadow:var(--shadow)}
.rule h3{margin:0 0 4px;font-size:14px}
.rule ul{margin:4px 0 0;padding-left:18px;color:var(--muted);font-size:13px}
.bt{margin-top:8px;font-size:13px;border-top:1px solid var(--line);padding-top:8px}
.tabs{display:inline-flex;flex-wrap:wrap;background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:3px;gap:2px;margin-bottom:14px}
.tab{border:0;background:transparent;color:var(--muted);font:inherit;font-weight:600;font-size:13px;padding:7px 13px;border-radius:7px;cursor:pointer}
.tab.on{background:var(--panel);color:var(--ink);box-shadow:var(--shadow)}
.tab b{color:var(--faint);font-weight:600;margin-left:4px}
.tools{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;align-items:center}
select{background:var(--panel);border:1px solid var(--line);color:var(--ink);border-radius:8px;padding:7px 10px;font:inherit;font-size:13px}
.count{color:var(--muted);font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.cc{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 16px 12px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:8px;min-width:0}
.cc.risk{border-color:color-mix(in srgb,var(--dn) 35%,var(--line))}
.top{display:flex;align-items:baseline;gap:8px}
.rk{color:var(--faint);font-size:12px;font-weight:600}
.tk{font-size:18px;font-weight:700;text-decoration:none;color:var(--ink)}
.tk:hover{color:var(--accent)}
.score{margin-left:auto;text-align:right}
.score b{font-size:20px}
.score span{display:block;font-size:10px;color:var(--faint);text-transform:uppercase;letter-spacing:.06em;margin-top:-2px}
.nm{color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:-6px}
.spark{width:100%;height:50px;display:block}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{font-size:12px;font-weight:600;border-radius:6px;padding:1px 7px;background:var(--soft);color:var(--muted)}
.chip.g{background:var(--up-bg);color:var(--up)} .chip.r{background:var(--dn-bg);color:var(--dn)}
.chip.sty{background:transparent;border:1px solid var(--line);color:var(--ink)}
ul.why{list-style:none;margin:0;padding:0;font-size:13px;display:grid;gap:3px}
ul.why li{display:flex;gap:7px;align-items:flex-start}
ul.why li::before{content:"✓";color:var(--up);font-weight:700;flex:none}
ul.why.caution li::before{content:"!";color:var(--warn);font-weight:800;width:10px;text-align:center}
ul.why.caution li{color:var(--warn)}
ul.why.bad li::before{content:"✕";color:var(--dn)}
.facts{display:grid;grid-template-columns:repeat(4,1fr);border-top:1px solid var(--line);padding-top:8px;gap:6px}
.facts span{display:block;font-size:11px;color:var(--faint)}
.facts b{font-size:13px}
.links{display:flex;gap:14px;font-size:12px;font-weight:600}
.links a{color:var(--accent);text-decoration:none}
.links a:hover{text-decoration:underline}
.good{color:var(--up)} .bad{color:var(--dn)} .meh{color:var(--faint)}
.empty{padding:28px;text-align:center;color:var(--muted);background:var(--panel);border:1px solid var(--line);border-radius:12px}
.note{margin-top:16px;padding:12px 14px;border-radius:12px;background:var(--warn-bg);font-size:13px}
.view{display:none}.view.on{display:block}
.mkt{display:flex;gap:12px;align-items:flex-start;margin:18px 0 0;padding:12px 16px;border-radius:12px;border:1px solid var(--line);background:var(--panel);box-shadow:var(--shadow);font-size:13.5px;line-height:1.55}
.mkt .dot{flex:none;width:10px;height:10px;border-radius:50%;margin-top:5px;background:var(--faint)}
.mkt.g .dot{background:var(--up)} .mkt.r{background:var(--dn-bg);border-color:color-mix(in srgb,var(--dn) 30%,var(--line))} .mkt.r .dot{background:var(--dn)}
.mkt.y{background:var(--warn-bg)} .mkt.y .dot{background:var(--warn)}
.mkt b{font-weight:650}
.rmt{margin-top:8px;border-top:1px solid var(--line);padding-top:8px;font-size:12.5px;color:var(--muted)}
.rmt .tw{overflow-x:auto;max-width:100%}
.rmt table{width:100%;border-collapse:collapse;margin-top:4px}
.rmt td,.rmt th{padding:3px 4px;text-align:right;white-space:nowrap}
.rmt th{font-weight:600;color:var(--faint);font-size:11px;white-space:normal}
.rmt td:first-child,.rmt th:first-child{text-align:left;white-space:normal}
.rmt .pass{color:var(--up);font-weight:650} .rmt .fail{color:var(--faint)}
.insbox{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow);margin-bottom:14px;font-size:13.5px;line-height:1.55}
.insbox h3{margin:0 0 4px;font-size:15px}
.insbox p{margin:4px 0;color:var(--muted)}
.status{display:inline-block;font-weight:650;border-radius:99px;padding:2px 10px;font-size:12.5px;margin:4px 0}
.status.g{background:var(--up-bg);color:var(--up)} .status.y{background:var(--warn-bg);color:var(--warn)}
ul.ins{list-style:none;margin:0;padding:8px 10px;background:var(--soft);border-radius:10px;font-size:13px;display:grid;gap:3px}
ul.ins li b{font-weight:650}
.inshead{font-size:12.5px;font-weight:650;color:var(--ink)}
.plan{font-size:12.5px;font-weight:600;color:var(--accent);background:color-mix(in srgb,var(--accent) 10%,transparent);border-radius:8px;padding:5px 9px}
details.track{margin-top:10px;border-top:1px solid var(--line);padding-top:8px}
details.track summary{cursor:pointer;font-weight:600;color:var(--ink);list-style:none;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}
details.track summary::-webkit-details-marker{display:none}
details.track summary::before{content:"▸";color:var(--faint);transition:transform .2s}
details.track[open] summary::before{transform:rotate(90deg)}
.rmt table.keep td:last-child,.rmt table.keep th:last-child{display:table-cell}
details.track summary span{font-weight:400;color:var(--muted);font-size:13px}
@media (max-width:760px){.rules{grid-template-columns:1fr}}
@media (max-width:520px){.rmt td:last-child,.rmt th:last-child{display:none}h1{font-size:20px}.facts{grid-template-columns:repeat(2,1fr)}}
</style>
</head>
<body>
<div class="wrap">
  <nav class="switch"><a href="index.html">Technical</a><a href="fundamentals.html">Fundamental</a><a class="on" href="#">Watchlist</a><a href="weekly.html">Weekly</a></nav>
  <header>
    <div><h1>Watchlist</h1><div class="sub" id="asof"></div></div>
    <button class="iconbtn" id="theme" title="Toggle light/dark">◐ Theme</button>
  </header>

  <div class="mkt" id="mkt" hidden></div>
  <section class="rules">
    <div class="rule"><h3>On the watchlist: strong business + healthy trend</h3><ul id="r-watch"></ul><div class="bt" id="bt-watch"></div><div class="rmt" id="rmt" hidden></div></div>
    <div class="rule"><h3>On the risk list: weak business + broken trend</h3><ul id="r-risk"></ul><div class="bt" id="bt-risk"></div></div>
  </section>

  <nav class="tabs">
    <button class="tab on" data-v="watch">Watchlist <b id="n-watch"></b></button>
    <button class="tab" data-v="risk">Risk list <b id="n-risk"></b></button>
    <button class="tab" data-v="ins"><span id="ins-name">Insider buys</span> <b id="n-ins"></b></button>
  </nav>
  <div class="tools"><select id="sector" aria-label="Sector"><option value="">All sectors</option></select><span class="count" id="count"></span></div>
  <section class="view on" id="v-watch"><div class="cards" id="c-watch"></div></section>
  <section class="view" id="v-risk"><div class="cards" id="c-risk"></div></section>
  <section class="view" id="v-ins"><div class="insbox" id="insbox"></div><div class="cards" id="c-ins"></div></section>

  <div class="note"><b>How to use this:</b> the rules come from the backtests, which found these signals better at flagging risk than at picking winners. Treat the watchlist as names worth researching, not buy signals: open the chart, read the filings, check earnings dates and size positions for the risk. Not investment advice.</div>
</div>

<script>
{
const D = __DATA__;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const n = v => v == null || isNaN(v) ? null : +v;
const fmt = (v, d=1) => n(v)==null ? "—" : Number(v).toFixed(d);
const sgn = (v, d=1) => n(v)==null ? "—" : (v>0?"+":"") + Number(v).toFixed(d);
const scLink = t => `https://stockcharts.com/sc3/ui/?s=${encodeURIComponent(t.replace("-", "."))}`;

(() => {
  let t = null; try { t = localStorage.getItem("sp-theme"); } catch(e){}
  if (t) document.documentElement.dataset.theme = t;
  $("theme").onclick = () => {
    const dark = matchMedia("(prefers-color-scheme: dark)").matches;
    const cur = document.documentElement.dataset.theme || (dark ? "dark" : "light");
    const nxt = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = nxt;
    try { localStorage.setItem("sp-theme", nxt); } catch(e){}
  };
})();

$("asof").textContent = `Prices as of ${D.asof} · fundamentals as of ${D.fund_asof} · combines the Technical and Fundamental pages with fixed rules`;
const R = D.rules;
$("r-watch").innerHTML = [`Quality score ${R.q}+ within its sector`, "Stage 2 (above a rising 30-week) or uptrend (above the 200-day, 50-day above it)", `No more than ${R.flags} red flag, and not losing money`].concat(R.rm != null ? [`${R.rmlabel} (added because it passed the backtest test below)`] : []).map(x => `<li>${esc(x)}</li>`).join("");
const M = D.market;
if (M) {
  const both = M.ten && M.a200, none = !M.ten && !M.a200;
  const [cls, head, body] = both ? ["g", "Market trend: healthy.", "The S&P 500 (SPY) is above its 10-month and 200-day averages. The trend filter from the ETF backtest would be fully invested."]
    : none ? ["r", "Market trend: broken.", "SPY is below both its 10-month and 200-day averages. The trend filter from the ETF backtest would be in cash. Historically that's when the deepest drops happened, so treat new ideas with extra caution."]
    : ["y", "Market trend: mixed.", `SPY is ${M.ten ? "above" : "below"} its 10-month average and ${M.a200 ? "above" : "below"} its 200-day. Not a clear signal either way.`];
  $("mkt").className = "mkt " + cls; $("mkt").hidden = false;
  $("mkt").innerHTML = `<span class="dot"></span><div><b>${head}</b> ${body}${M.r12 != null ? ` SPY over the past 12 months: <b>${sgn(M.r12)}%</b>.` : ""} This doesn't change which stocks are listed.</div>`;
}
const T2 = D.rmtest;
if (T2) {
  const row = (x, lab, flag) => `<tr><td>${esc(lab)}${flag||""}</td><td>${sgn(x.excess_3m,2)}%</td><td>${sgn(x.excess_3m_2019,2)}%</td><td>${esc(x.years_positive)}</td><td>${fmt(x.crash,1)}%</td><td>${fmt(x.per_month,0)}</td></tr>`;
  $("rmt").hidden = false;
  $("rmt").innerHTML = `<b>Tested: adding residual momentum.</b> Same months for all three rows. A filter is only used if it's at least as good on every measure, including after 2019.
    <div class="tw"><table class="num"><tr><th></th><th>vs avg 3M</th><th>2019+</th><th>Yrs +</th><th>Fell 20%+</th><th>Stocks/mo</th></tr>
    ${row(T2.base, "Current rule")}${T2.variants.map(v => row(v, "+ " + v.label.replace("Residual momentum", "resid. mom."), ` <span class="${v.passes?"pass":"fail"}">${v.passes?"✓ passes":"✕ doesn't pass"}</span>`)).join("")}</table>
    <div style="margin-top:4px">${T2.adopt ? `Using: <b>${esc(T2.label)}</b>.` : "Neither filter passed, so the rule stays as it was."}</div>`;
}
$("r-risk").innerHTML = [`Quality score below ${R.rq} within its sector`, "Stage 4: below a falling 30-week average"].map(x => `<li>${esc(x)}</li>`).join("");
const btLine = (b, bear) => {
  if (!b) return `<span class="meh">Not backtested yet: results appear after the next Fundamentals backtest run.</span>`;
  const e = b.excess_3m, cls = e > 0 ? "good" : e < 0 ? "bad" : "";
  const crash = b.crash != null && b.crash_base != null ? `fell 20%+ within 6 mo: <b>${fmt(b.crash,0)}%</b> vs ${fmt(b.crash_base,0)}% typical` : "";
  return `Backtest ${esc(b.period||"")}: <b class="${cls}">${sgn(e)}%</b> vs avg stock over 3 months · positive ${esc(b.years_positive||"—")} yrs · ${crash}`;
};
$("bt-watch").innerHTML = btLine(D.bt && D.bt.watch);
$("bt-risk").innerHTML = btLine(D.bt && D.bt.risk, true);
$("n-watch").textContent = D.watch_total; $("n-risk").textContent = D.risk_total; $("n-ins").textContent = D.sugg_total;
const money = v => v >= 1e6 ? "$" + (v/1e6).toFixed(1) + "M" : "$" + Math.round(v/1e3) + "K";
const IB = D.insbt, IDEC = IB && IB.decision, PROVEN = !!(IDEC && IDEC.proven);
$("ins-name").textContent = PROVEN ? "Suggested buys" : "Insider buys";
(() => {
  const m = D.insmeta;
  let h = `<h3>${PROVEN ? "Suggested buys: insiders buying, backed by the backtest" : "Insider buys: names to research"}</h3>`;
  h += `<p>Trigger: an officer or director bought at least ${m ? money(m.min_value) : "$50K"} of their own company's stock on the open market, in filings from the last ${m ? m.window : 60} days (SEC Form 4). Insider sales are ignored, because insiders sell for many reasons (taxes, diversifying, a house) but usually buy because they expect the stock to rise.</p>`;
  if (!IB) h += `<p><span class="status y">Not backtested yet</span> Results appear after the next Fundamentals backtest run. Until then this is a plain list of insider purchases, not a suggestion.</p>`;
  else {
    const LBL = {ins_any: "Insider buying alone", ins_quality: "Insider buying + Quality filter", ins_quality_trend: "Insider buying + Quality + trend filters"};
    const keys = ["ins_any","ins_quality","ins_quality_trend"].filter(k => IB[k]);
    const cells = x => `<td>${sgn(x.excess_3m,2)}%</td><td>${sgn(x.excess_3m_2019,2)}%</td><td>${esc(x.years_positive)}</td><td>${fmt(x.crash,1)}%</td><td>${x.n}</td>`;
    const row = k => { const x = IB[k]; const used = IDEC.rule === k;
      return `<tr><td>${esc(LBL[k] || x.label)}${used ? " <b>← used</b>" : k !== "ins_any" ? ` <span class="fail">(${x.passes ? "passed" : "not better than the rule above it"})</span>` : ""}</td>${cells(x)}</tr>`; };
    const ctl = IB.control ? `<tr><td><i>Same filters without insider buying (comparison)</i></td>${cells(IB.control)}</tr>` : "";
    h += `<div class="rmt" style="border-top:0;padding-top:0"><div class="tw"><table class="num"><tr><th>Backtest ${esc((IB.ins_any||{}).period||"")}</th><th>vs avg 3M</th><th>2019+</th><th>Yrs +</th><th>Fell 20%+</th><th>Cases</th></tr>${keys.map(row).join("")}${ctl}</table></div></div>`;
    h += `<p>Each row adds a filter to insider buying; a filter is used only if it beats the simpler rule on every measure. Typical stock fell 20%+ within 6 months: ${fmt((IB.ins_any||{}).crash_base,0)}%.</p>`;
    if (IDEC.insiders_add != null) h += `<p><b>What the insiders add:</b> <b class="${IDEC.insiders_add > 0 ? "good" : "bad"}">${sgn(IDEC.insiders_add,2)}%</b> per 3 months over the same filters without insider buying (${sgn(IDEC.insiders_add_2019,2)}% after 2019).</p>`;
    const addsNote = IDEC.insiders_add != null ? ", and the insiders must add to the filters overall and after 2019" : "";
    h += PROVEN ? `<p><span class="status g">Cleared the bar</span> The rule beat the average stock by at least ${IDEC.bar.edge}% per 3 months, in at least ${Math.round(IDEC.bar.years*100)}% of years and after 2019${IDEC.insiders_add != null ? ", and insider buying added to the filters on their own" : ""}.</p>`
                : `<p><span class="status y">Didn't clear the bar</span> The rule needs an edge of at least ${IDEC.bar.edge}% per 3 months, positive in ${Math.round(IDEC.bar.years*100)}% of years and after 2019${addsNote}. Until then these are research ideas, not suggestions.</p>`;
  }
  const HO = IB && IB.hold;
  if (HO && HO.exits && Object.keys(HO.exits).length) {
    const ex = HO.exits, used = HO.exit && HO.exit.key, first = ex.hold3 || Object.values(ex)[0];
    const short = {hold3: "Hold 3 months", hold6: "Hold 6 months", trend6: "Up to 6 months, sell if below 200-day", stop6: "Up to 6 months, sell if down 15%"};
    const er = k => { const x = ex[k]; if (!x) return "";
      return `<tr><td>${esc(short[k] || x.label)}${used === k ? " <b>← used</b>" : ""}</td><td class="${x.pm>0?"good":x.pm<0?"bad":""}">${sgn(x.pm,2)}%</td><td>${sgn(x.pm_2019,2)}%</td><td>${esc(x.years_positive)}</td><td>${fmt(x.deep_loss,1)}%</td><td>${Math.round(x.days/21*10)/10} mo</td></tr>`; };
    h += `<h3 style="margin-top:14px">How to hold</h3><p>The same ${first.n} buys, held four different ways. Compared per month held against the average S&P 500 stock over the same days, so short and long holds are fair to each other. A way of holding is used only if it's at least as good as the simpler one on every measure.</p>
      <div class="rmt" style="border-top:0;padding-top:0"><div class="tw"><table class="num keep"><tr><th></th><th>vs avg / month</th><th>2019+</th><th>Yrs +</th><th>Fell 20%+ while held</th><th>Avg hold</th></tr>${["hold3","hold6","trend6","stop6"].map(er).join("")}</table></div></div>`;
  }
  const G = HO && HO.gate;
  if (G && G.off) {
    const broken = D.market && D.market.ten === false;
    h += `<h3 style="margin-top:14px">Market gate</h3><p>Insider buys made while the S&P 500 was below its 10-month average: <b class="${G.off.excess_3m>0?"good":"bad"}">${sgn(G.off.excess_3m,2)}%</b> vs the average stock over 3 months (${G.off.n} buys in ${G.off_months_with_buys} months), compared with ${sgn(G.on.excess_3m,2)}% in healthy markets. `
      + (G.use ? `That gap is too big to be chance (t = ${fmt(G.t,1)}), so <b>new buys are skipped while the market's trend is broken.</b>`
               : `That isn't clear enough to act on (t = ${G.t == null ? "—" : fmt(G.t,1)}; it needs ${G.t_needed} or lower and ${G.min_off}+ buys), so the list ignores the market's trend.`) + `</p>`;
    if (G.use && broken) h += `<p><span class="status y">On hold</span> The S&P 500 is below its 10-month average right now, so by the backtest's rule these are names to watch, not to buy yet.</p>`;
  }
  const TR = D.track;
  if (TR && TR.months && TR.months.length) {
    const S3 = TR.summary && TR.summary["3M"];
    const head = S3 ? `${S3.months} month${S3.months>1?"s":""} closed at 3 months: <b class="${S3.avg_excess>0?"good":"bad"}">${sgn(S3.avg_excess,2)}%</b> vs the equal-weight S&P 500 on average, ahead in ${S3.beat} of ${S3.months}`
                    : `${TR.months.length} month${TR.months.length>1?"s":""} saved; first 3-month result about 3 months after ${esc(TR.since)}`;
    const cell = x => !x || x.excess == null ? `<td class="meh">—</td>` : `<td class="${x.excess>0?"good":"bad"}">${sgn(x.excess,1)}%${x.done ? "" : ` <span class="meh">so far</span>`}</td>`;
    h += `<details class="track"><summary>Live track record since ${esc(TR.since)} <span>${head}</span></summary>
      <p>Each month's list is saved on the first daily run of the month and never changed afterward, then scored as an equal-weight basket against the equal-weight S&P 500 (${esc(TR.bench)}), dividends included. This is new data the rule has never seen.${TR.empty_months ? ` ${TR.empty_months} month${TR.empty_months>1?"s":""} had no picks.` : ""}</p>
      <div class="rmt" style="border-top:0;padding-top:0"><div class="tw"><table class="num keep"><tr><th>Month</th><th>Picks</th><th>vs RSP 3M</th><th>vs RSP 6M</th></tr>
      ${TR.months.map(r => `<tr><td title="${esc(r.picks.join(", "))}">${esc(r.month)}${r.suggested ? "" : ` <span class="meh">(research list)</span>`}</td><td>${r.n}</td>${cell(r["3M"])}${cell(r["6M"])}</tr>`).join("")}</table></div></div></details>`;
  }
  if (m && !m.complete) h += `<p class="meh">Still catching up on recent filings; the list fills in over the next daily runs.</p>`;
  if (!m) h += `<p class="meh">No insider data yet: it appears after the next Daily dashboard run.</p>`;
  $("insbox").innerHTML = h;
})();
const PLAN = PROVEN && IB && IB.hold && IB.hold.exit ? IB.hold.exit.label : null;
function insCard(r, i){
  const I = r.ins;
  return `<div class="cc">
    <div class="top"><span class="rk">#${i+1}</span><a class="tk" href="${scLink(r.t)}" target="_blank" rel="noopener">${esc(r.t)}</a>
      <div class="score num"><b>${money(I.total)}</b><span>${I.insiders} insider${I.insiders>1?"s":""}</span></div></div>
    <div class="nm" title="${esc(r.name)}">${esc(r.name)} · ${esc(r.sector||"")}</div>
    ${spark(r.px, r.ma)}
    ${PLAN ? `<div class="plan num">Plan: ${esc(PLAN)}</div>` : ""}
    <ul class="ins"><li class="inshead">Bought in the last ${D.insmeta ? D.insmeta.window : 60} days (latest filing ${esc(I.last_filed)})</li>${I.buys.slice(0,3).map(b => `<li><b>${money(b.value)}</b> · ${esc(b.title)} ${esc(b.owner)} · ${esc(b.date)}${b.price ? ` at $${fmt(b.price,2)}` : ""}</li>`).join("")}</ul>
    <div class="chips">${stylePill(r)}${chip("Quality", r.Q)}${chip("Strength", r.S)}${stagePill(r.stage)}${n(r.rmp)==null ? "" : `<span class="chip ${r.rmp>=80?"g":r.rmp<=20?"r":""}">Resid. mom. ${Math.round(r.rmp)}th pct</span>`}</div>
    ${r.good.length ? `<ul class="why">${r.good.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    ${r.cautions.length ? `<ul class="why caution">${r.cautions.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    <div class="facts num"><div><span>Price</span><b>${n(r.close)==null?"—":"$"+fmt(r.close,2)}</b></div><div><span>P/E</span><b>${n(r.pe)==null?"—":fmt(r.pe)+"x"}</b></div>
      <div><span>RSI</span><b>${fmt(r.rsi,0)}</b></div><div><span>Off high</span><b>${n(r.off)==null?"—":fmt(r.off)+"%"}</b></div></div>
    <div class="links"><a href="${scLink(r.t)}" target="_blank" rel="noopener">Chart ↗</a><a href="fundamentals.html">Fundamentals</a><a href="https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${encodeURIComponent(I.cik)}&type=4&dateb=&owner=include&count=40" target="_blank" rel="noopener">Form 4 filings ↗</a></div>
  </div>`;
}

document.querySelectorAll(".tab").forEach(b => b.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("on", x===b));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("on", v.id === "v-"+b.dataset.v));
  document.querySelector(".rules").hidden = b.dataset.v === "ins";
  draw();
});
[...new Set(D.watch.concat(D.risk, D.sugg).map(r => r.sector).filter(Boolean))].sort().forEach(s => $("sector").insertAdjacentHTML("beforeend", `<option>${esc(s)}</option>`));
$("sector").onchange = draw;

function spark(px, ma){
  const p = (px||[]).filter(v => v!=null); if (p.length < 3) return "";
  const all = p.concat((ma||[]).filter(v => v!=null)), lo = Math.min(...all), hi = Math.max(...all), W = 100, H = 30;
  const x = i => i/(px.length-1)*W, y = v => H-2-((v-lo)/((hi-lo)||1))*(H-4);
  const path = a => a.map((v,i) => v==null ? null : `${x(i).toFixed(2)},${y(v).toFixed(2)}`).filter(Boolean).join(" L");
  const col = p[p.length-1] >= p[0] ? "var(--up)" : "var(--dn)";
  const mal = (ma||[]).some(v => v!=null) ? `<path d="M${path(ma)}" fill="none" stroke="var(--faint)" stroke-width="1" stroke-dasharray="2 2" vector-effect="non-scaling-stroke"/>` : "";
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${mal}<path d="M${path(px)}" fill="none" stroke="${col}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>`;
}
const chip = (k, v, risk) => n(v)==null ? "" : `<span class="chip ${v>=60?"g":v<40?"r":""}">${k} ${Math.round(v)}</span>`;
// Style tag: sector-relative Value and Growth scores (a description for diversification, not a signal)
const styleOf = r => { const v = n(r.V), g = n(r.G); if (v == null || g == null) return null;
  return v >= 60 && g < 60 ? "Value" : g >= 60 && v < 60 ? "Growth" : "Blend"; };
const stylePill = r => { const s = styleOf(r); return s ? `<span class="chip sty" title="Based on its Value and Growth scores within its sector">${s}</span>` : ""; };
const styleMix = list => { const c = {}; list.forEach(r => { const s = styleOf(r); if (s) c[s] = (c[s]||0) + 1; });
  const parts = ["Value","Blend","Growth"].filter(k => c[k]).map(k => `${c[k]} ${k}`); return parts.length ? " · styles: " + parts.join(", ") : ""; };
const stagePill = s => s ? `<span class="chip ${s==="Stage 2"?"g":s==="Stage 4"?"r":""}">${esc(s==="Transition"?"Flat 30-week":s)}</span>` : "";

function card(r, i, isRisk){
  return `<div class="cc ${isRisk?"risk":""}">
    <div class="top"><span class="rk">#${i+1}</span><a class="tk" href="${scLink(r.t)}" target="_blank" rel="noopener">${esc(r.t)}</a>
      <div class="score num"><b>${r.score ?? "—"}</b><span>Combined</span></div></div>
    <div class="nm" title="${esc(r.name)}">${esc(r.name)} · ${esc(r.sector)}</div>
    ${spark(r.px, r.ma)}
    <div class="chips">${stylePill(r)}${chip("Quality", r.Q)}${chip("Value", r.V)}${chip("Strength", r.S)}${chip("Growth", r.G)}${stagePill(r.stage)}${n(r.rmp)==null ? "" : `<span class="chip ${r.rmp>=80?"g":r.rmp<=20?"r":""}">Resid. mom. ${Math.round(r.rmp)}th pct</span>`}</div>
    <ul class="why ${isRisk?"bad":""}">${r.reasons.map(x => `<li>${esc(x)}</li>`).join("")}</ul>
    ${!isRisk && r.cautions && r.cautions.length ? `<ul class="why caution">${r.cautions.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    <div class="facts num"><div><span>Price</span><b>${n(r.close)==null?"—":"$"+fmt(r.close,2)}</b></div><div><span>P/E</span><b>${n(r.pe)==null?"—":fmt(r.pe)+"x"}</b></div>
      <div><span>RSI</span><b>${fmt(r.rsi,0)}</b></div><div><span>Off high</span><b>${n(r.off)==null?"—":fmt(r.off)+"%"}</b></div></div>
    <div class="links"><a href="${scLink(r.t)}" target="_blank" rel="noopener">Chart ↗</a><a href="fundamentals.html">Fundamentals</a><a href="https://www.sec.gov/edgar/search/#/q=${encodeURIComponent(r.name||r.t)}" target="_blank" rel="noopener">SEC filings ↗</a></div>
  </div>`;
}
function draw(){
  if ($("v-ins").classList.contains("on")) {
    const sec = $("sector").value, list = D.sugg.filter(r => !sec || r.sector === sec);
    $("c-ins").innerHTML = list.length ? list.map(insCard).join("") : `<div class="empty">No ${PROVEN ? "suggested buys" : "insider purchases"} ${sec ? "in this sector " : ""}right now.</div>`;
    $("count").textContent = `${list.length} shown · most insiders buying first, then most dollars${styleMix(list)}`;
    return;
  }
  const sec = $("sector").value, isRisk = $("v-risk").classList.contains("on");
  const list = (isRisk ? D.risk : D.watch).filter(r => !sec || r.sector === sec);
  $(isRisk ? "c-risk" : "c-watch").innerHTML = list.length ? list.map((r,i) => card(r, i, isRisk)).join("")
    : `<div class="empty">No stocks ${sec ? "in this sector " : ""}meet the rules today.</div>`;
  const total = isRisk ? D.risk_total : D.watch_total;
  $("count").textContent = `${list.length} shown${total > (isRisk?D.risk:D.watch).length ? ` · top ${(isRisk?D.risk:D.watch).length} of ${total} by combined score` : ""}${styleMix(list)}`;
}
draw();
}
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
