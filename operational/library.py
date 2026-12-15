"""Read-only detail from reconciled exports. Exclude retrospective test payloads."""

from .export import c, require, ui


def library(d, docs):
    tech, fund, weekly, watch = [
        docs[k]["data"] for k in ("technical", "fundamental", "weekly", "watchlist")
    ]
    for report in weekly["reports"]:
        if "rows" not in report:
            require(set(report) == {"week", "summary"}, "Incomplete weekly report")
            continue
        require(c.day(report["prev"]) < c.day(report["week"]), "Week comparison")
        c.records(report["rows"])
        require(
            isinstance(weekly["box"], dict) and isinstance(weekly["groups"], list),
            "Heatmap layout",
        )
        for grid in weekly["box"].values():
            for label, cells in grid:
                require(isinstance(cells, list) and len(cells) == 3, "Heatmap columns")
        for name, fields in (
            ("rotation", ("picks", "new", "out")),
            ("movers", ("up", "down")),
        ):
            require(
                all(isinstance(report[name][field], list) for field in fields),
                "Weekly selections",
            )
        require(isinstance(report["breadth"], dict), "Missing breadth")
        if report.get("signals"):
            require(isinstance(report["signals"]["lines"], list), "Signal lines")
        if report.get("news"):
            for event in report["news"]["events"]:
                require(
                    c.text(event["title"]) and c.text(event["text"]), "News summary"
                )
                require(isinstance(event.get("sources", []), list), "News sources")
        for change in report["gaining"] + report["losing"]:
            require(c.strings(change["why"]), "Trend explanation")
        for row in report["rows"]:
            require(row["g"] in weekly["groups"], "Unknown asset class")
            for k in ("r1w", "r4w", "r13w", "r12m", "rank", "prank"):
                require(row[k] is None or c.number(row[k]), "Weekly metric")
        for event in report.get("econ") or []:
            end = c.day(report["week"])
            released = c.day(event["d"])
            require(
                -end.weekday() <= (released - end).days <= 1
                and event["d"] <= weekly["asof"],
                "Release outside producer window",
            )
        for key in ("gaining", "losing", "leaders", "laggards", "macro"):
            require(isinstance(report[key], list), "Weekly list")
    if "groups" in weekly:
        require(all("rows" in r for r in weekly["reports"]), "Missing weekly rows")
    lists = {}
    for k in ("watch", "risk", "sugg"):
        rows = watch[k] if k != "sugg" or d["insider"]["complete"] else []
        lists[k] = [
            ui.project(
                row,
                "t name sector close score stage Q V S G O rmp reasons good cautions pe off rsi chg",
            )
            for row in rows
        ]
        if k == "sugg":
            for target, row in zip(lists[k], rows):
                ins = row.get("ins") or {}
                target.update(ui.project(ins, "last_filed insiders total cik"))
                target["buys"] = ui.rows(ins, "owner title value date price", "buys")
    return dict(
        weekly=ui.project(weekly, "asof reports groups box"),
        stocks=ui.by_ticker(tech["rows"]),
        params=tech.get("params") or {},
        descriptions=ui.rows(tech, "name desc", "screens"),
        funds=ui.by_ticker(fund["rows"]),
        sectors=fund.get("sectors") or [],
        market=fund.get("mkt") or {},
        weights=fund.get("weights") or {},
        rotation=ui.project(docs["etf"]["data"], "picks month"),
        etfs=docs["etf"]["data"]["rows"],
        lists=lists,
        controls={k: watch[k + "_total"] for k in lists},
        regime=watch.get("market") or {},
        insider=watch.get("insmeta") or {},
        rule=watch.get("insrule"),
    )


def extend(app, research, replace):
    """Add routes without changing frozen scripts or their numeric page indices."""
    start = app.index("    case 2:")
    end = app.index("    case 4:", start)
    app = (
        app[:start]
        + """    case 8: weeklyReport(L.weekly); break;
    case 9: watchTools(); break;
    case 2: technicalTools(); break;
    case 3: fundamentalTools(); break;
"""
        + app[end:]
    )
    for before, after in [
        (
            'document.querySelector("nav").innerHTML',
            """pages.push("Weekly Market Report","Watchlist & Insiders");
routes.push("weekly","watchlist");
paths.push("M3 5h18v16H3zM3 10h18M8 3v5m8-5v5M7 14h10M7 17h6","M5 3h14v18l-7-5-7 5z");
document.querySelector("nav").innerHTML""",
        ),
        (
            "function status(",
            """const navLinks=document.querySelectorAll("nav a");
navLinks[0].after(navLinks[8]);
navLinks[4].after(navLinks[9]);
function status(""",
        ),
        ('i === j ? "page"', 'a.hash === "#" + routes[i] ? "page"'),
        ("    stamp(8),", '    stamp(8), stamp(4), stamp(5) + " · " + stamp(7),'),
        (
            "<h2>Weekly briefing</h2>",
            '<h2><a href="#weekly">Weekly Market Report →</a></h2>',
        ),
        (
            "      ]);\n      break;\n    case 5:",
            """        ...etfTools(),
      ]);
      $("body").insertAdjacentHTML("afterbegin",rotationSummary());
      break;
    case 5:""",
        ),
        (
            'if (k === "t" && x && cols !== sectorCols)',
            """if (k === "sample") v = sparkline(r);
                if (k === "link") v = chartLink(r.t);
                if (k === "t" && x && cols !== sectorCols && cols.t !== "ETF")""",
        ),
        (
            "  function draw() {\n    let rows = data.filter((r) =>",
            """  const field = cols.sector ? "sector" : (cols.s==="Sector" && cols.t ? "s" : null);
  if (field && !filtered) {
    const select = document.createElement("select");
    select.id = "tableSector";
    select.setAttribute("aria-label","Filter by sector");
    select.add(new Option("All sectors",""));
    for (const name of [...new Set(data.map(r=>r[field]).filter(Boolean))].sort())
      select.add(new Option(name,name));
    $("query").after(select);
    select.onchange = draw;
  }
  function draw() {
    let rows = data.filter((r) =>
      (!$("tableSector") || !$("tableSector").value || r[field]===$("tableSector").value) &&""",
        ),
    ]:
        app = replace(app, before, after)
    research = replace(
        research,
        "${modelProfile(names)}",
        "${names.map(annualDetails).join('')}${modelProfile(names)}",
    )
    app = replace(
        app,
        "  window.scrollTo(0, 0);\n}",
        """  originalPages(i);
  window.scrollTo(0, 0);
}""",
    )
    app = replace(
        app,
        '    $("count").textContent =',
        """
    if (filtered) {
      const open = $("discovery").querySelector("details")?.open;
      $("discovery").innerHTML = candidateCards(rows);
      $("discovery").querySelector("details").open = !!open;
    }
    $("count").textContent =""",
    )
    return app, research
