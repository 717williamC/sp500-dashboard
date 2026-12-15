"use strict";
const $ = (id) => document.getElementById(id);
const D = JSON.parse($("snapshot").textContent);
const NA = "Unavailable";
const esc = (x) =>
  String(x ?? NA).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const num = Number.isFinite;
const money = (n) => (num(n) ? "$" + n.toFixed(2) : NA);
const pct = (n) => (num(n) ? (n > 0 ? "+" : "") + n + "%" : NA);
const change = (n) =>
  '<span class="' +
  (n < 0 ? "down" : n > 0 ? "up" : "") +
  '">' +
  pct(n) +
  "</span>";
const list = (a) => (Array.isArray(a) ? a : []);
const fmt = (x) => (num(x) ? x.toLocaleString("en-US") : esc(x));
const pages = [
  "Market Overview",
  "Top Opportunities",
  "Technical Screens",
  "Fundamental Research",
  "Sector Rotation",
  "Strategy Models",
  "Backtesting Lab",
  "Live Track Record",
];
const routes = [
  "overview",
  "opportunities",
  "technical",
  "fundamentals",
  "sectors",
  "models",
  "lab",
  "record",
];
const paths = [
  "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  "M2 18l7-7 4 4 9-10m-7 0h7v7",
  "M6 3v5m0 6v7M3 8h6v6H3zM17 3v8m0 6v4m-3-10h6v6h-6z",
  "M5 3h10l4 4v14H5zM9 11h6m-6 4h6",
  "M10 3a9 9 0 1 0 11 11H10zM14 2v8h8a9 9 0 0 0-8-8",
  "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  "M8 3h8m-6 0v7L3 21h18l-7-11V3M8 14h8",
  "M2 12h5l3-8 4 16 3-8h5",
];
document.querySelector("nav").innerHTML = pages
  .map(
    (name, i) =>
      (i === 0
        ? "<small>MARKET</small>"
        : i === 5
          ? "<small>RESEARCH</small>"
          : "") +
      `<a href="#${routes[i]}"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[i]}"/></svg>${name}</a>`,
  )
  .join("");
function status(date, count, limit = 4) {
  if (count === false) return "Incomplete";
  if (!count) return "Missing";
  if (
    typeof date !== "string" ||
    !/^\d{4}-\d\d-\d\d$/.test(date) ||
    !num(Date.parse(date)) ||
    new Date(date).toISOString().slice(0, 10) !== date
  )
    return "Undated";
  const age = Math.floor(Date.now() / 86400000) - Date.parse(date) / 86400000;
  return age < 0 ? "Future date" : age > limit ? "Stale" : "Recent";
}
const last = D.cohorts
  .map((c) => c.date)
  .filter(Boolean)
  .sort()
  .at(-1);
const feeds = [
  ["Technical", D.technical, D.equities.length],
  ["ETF", D.etf, D.etfs.length],
  ["Fundamentals", D.fundamental, D.funds.length],
  ["SEC cache", D.fetched, D.funds.length, 10],
  ["Weekly", D.weekly.week, list(D.weekly.summary).length, 10],
  ["Watchlist", D.watchDate, D.watch.length],
  ["Watchlist fundamentals", D.watchFund, D.watch.length],
  ["Insiders", D.insider.asof, D.insider.complete, 4],
  ["Tracking", last, D.cohorts.length, 40],
  ["Event study", String(D.period || "").split(" to ")[1], D.events.length, 40],
];
function stamp(i) {
  const [name, date, ...args] = feeds[i];
  return esc(name) + " · " + esc(date) + " · " + status(date, ...args);
}
function health() {
  const issues = feeds
    .filter(([, ...args]) => status(...args) !== "Recent")
    .map(([name, ...args]) => name + " · " + status(...args));
  if (!D.confirmed || D.watch.length !== D.watchTotal)
    issues.push(
      "Partial watchlist · " + D.watch.length + " of " + (D.watchTotal ?? NA),
    );
  if (
    new Set([D.technical, D.fundamental, D.watchDate, D.watchFund, D.etf])
      .size !== 1
  )
    issues.push("Source date mismatch");
  const ids = new Set(D.equities.map((r) => r.t));
  if (ids.size !== D.funds.length || D.funds.some((r) => !ids.has(r.t)))
    issues.push("Ticker coverage mismatch");
  return issues;
}
function refreshHealth() {
  const issues = health();
  $("sources").innerHTML =
    `<i class="${issues.length ? "warn" : ""}"></i>Data status · ${issues.length ? issues.length + (issues.length === 1 ? " alert" : " alerts") : "Recent"} ⌄`;
  $("health").textContent = issues.join("  •  ");
  $("health").hidden = !issues.length;
}
refreshHealth();
setInterval(refreshHealth, 60000);
document.addEventListener("visibilitychange", refreshHealth);
function modal(name, body) {
  $("title").textContent = name;
  $("detail").innerHTML = body;
  document.querySelector("dialog").showModal();
}
$("close").onclick = () => document.querySelector("dialog").close();
$("sources").onclick = () =>
  modal(
    "Data status",
    "<p>" +
      esc(health().join(" • ")) +
      "</p>" +
      feeds.map((f, i) => '<p class="line">' + stamp(i) + "</p>").join("") +
      D.provenance
        .map(
          (
            r,
          ) => `<details><summary>${esc(r.file)} · ${fmt(r.count)} ${esc(r.unit)}</summary>
      <p>${esc(r.date)} · ${esc(r.schema)} · Generated ${esc(r.generated_at)}</p>SHA-256 <code>${esc(r.sha)}</code></details>`,
        )
        .join("") +
      "<p>Frozen local exports. Age in UTC calendar days. Stale after 4 days for daily sources, 10 for weekly and SEC, 40 for monthly. Tracking uses the latest cohort date. Event study uses the window end. Recent does not guarantee complete coverage.</p>",
  );
let selected = "SPY",
  horizon = 125;
const etf = (t) => D.etfs.find((r) => r.t === t) || {};
function plot(row, span, mini = false) {
  const px = list(row.px);
  const points = px.map((v, i) => [125 - i * 2, v]).filter(([x]) => x <= span);
  points.push([0, row.c]);
  if (px.length !== 63 || points.some(([, v]) => !num(v) || v <= 0))
    return mini ? "" : NA;
  const values = points.map((p) => p[1]),
    lo = Math.floor(Math.min(...values)),
    hi = Math.ceil(Math.max(...values)) + 1;
  const w = mini ? 100 : 580,
    h = mini ? 36 : 190;
  const x = (d) => w * (1 - d / span),
    y = (v) => (h * (hi - v)) / (hi - lo);
  const line = points.map(([d, v]) => x(d) + "," + y(v)).join(" ");
  const color = mini ? (row.r1 < 0 ? "#ce475d" : "#088572") : "#078875";
  const labels = mini
    ? ""
    : Array.from(
        { length: 5 },
        (_, i) =>
          `<path d="M0 ${(i * h) / 4}h580" stroke="#dfe7ed" stroke-dasharray="4 4"/><text x="590" y="${(i * h) / 4 + 4}">${(hi - (i * (hi - lo)) / 4).toFixed(1)}</text><text text-anchor="middle" x="${(i * w) / 4}" y="215">${i === 4 ? "Close" : "−" + Math.round(span * (1 - i / 4))}</text>`,
      ).join("");
  const desc =
    esc(row.t) +
    " sampled closes in USD, " +
    span +
    " sessions, " +
    money(values[0]) +
    " to " +
    money(row.c);
  return `<svg class="${mini ? "mini" : "plot"}" viewBox="${mini ? "0 -2 100 40" : "-18 -8 654 231"}" role="img" aria-label="${desc}">
 ${labels}${mini ? "" : '<defs><linearGradient id="area" x2="0" y2="1"><stop stop-color="#24bda2" stop-opacity=".27"/><stop offset="1" stop-color="#24bda2" stop-opacity=".01"/></linearGradient></defs><polygon points="0,190 ' + line + ' 580,190" fill="url(#area)"/>'}
 <polyline fill="none" stroke="${color}" stroke-width="${mini ? 1.8 : 2.7}" stroke-linejoin="round" points="${line}"/>
 ${mini ? "" : points.map(([d, v]) => `<circle cx="${x(d)}" cy="${y(v)}" r="${d ? 5 : 4}" fill="${d ? "transparent" : color}"><title>${d} sessions ago · ${money(v)}</title></circle>`).join("")}</svg>`;
}
function chart() {
  const row = etf(selected);
  $("chart").innerHTML =
    `<div class="between"><h2>${esc(row.n)} <em>${selected}</em></h2><div class="tabs">${[21, 63, 125].map((n, i) => `<button aria-pressed="${n === horizon}" data-span="${n}">${[1, 3, 6][i]}M</button>`).join("")}</div></div>
 <div class="price">${money(row.c)}</div>${plot(row, horizon)}
 <div class="muted">USD close · Sampled every 2 sessions plus latest · Axis in sessions · Market quotes only</div>`;
  $("chart")
    .querySelectorAll("button")
    .forEach(
      (b) =>
        (b.onclick = () => {
          horizon = +b.dataset.span;
          chart();
          $("chart").querySelector("[aria-pressed=true]").focus();
        }),
    );
}
function meter(name, n) {
  return `<div class="between"><span>${esc(name)}</span><b>${num(n) ? n + "%" : NA}</b></div><div class="meter"><div style="width:${num(n) ? n : 0}%"></div></div>`;
}
const publishedOrder = list(
  D.screens.find((s) => s.name === "Buy Candidates")?.tickers,
);
function priority(t) {
  const index = publishedOrder.indexOf(t);
  return index < 0 ? Infinity : index;
}
const legacy = D.equities
  .filter((r) => num(r.sc))
  .sort((a, b) => b.sc - a.sc || priority(a.t) - priority(b.t));
function overview() {
  const b = D.breadth;
  return `<div class="cards">${["SPY", "QQQ", "IWM", "TLT"]
    .map((t) => {
      const r = etf(t);
      return `<button class="panel quote" aria-pressed="${selected === t}" data-etf="${t}"><b>${t}</b> <span class="muted">${esc({ IWM: "Russell 2000", TLT: "20+ yr Treasury" }[t] || r.n)}</span><div class="between"><strong>${money(r.c)}</strong>${plot(r, 21, true)}</div>${change(r.r1)} <span class="muted">1M</span></button>`;
    })
    .join("")}</div>
 <div class="grid"><article id="chart" class="panel"></article><article class="panel"><div class="between"><h2>Market breadth</h2><em>${fmt(b.n)} stocks</em></div>
 <div class="breadth"><div class="ring" style="--n:${num(b.a200) ? b.a200 : 0}%"><strong>${num(b.a200) ? b.a200 + "%" : "N/A"}</strong></div><div><b>Above 200-day SMA</b><p>Share of screened stocks</p></div></div>
 ${meter("Above 50-day SMA", b.a50)}${meter("50-day above 200-day", b.m50)}${meter("8-day above 21-day EMA", b.e821)}
 <div class="between">52-week highs / lows · ${fmt(D.hl)}d <b>${fmt(b.hi)} / ${fmt(b.lo)}</b></div></article>
 <article class="panel"><div class="between"><h2>Legacy leaders</h2><a href="#opportunities">Explore models →</a></div>
 <p>Legacy Buy Score · Ranked screen only</p>${
   legacy
     .slice(0, 5)
     .map(
       (r) =>
         `<div class="line stock"><button data-t="${esc(r.t)}">${esc(r.t)}</button><span>${esc(r.n)}</span>${change(r.chg)}<em>${fmt(r.sc)}</em></div>`,
     )
     .join("") || NA
 }</article>
 <article class="panel"><div class="between"><h2>Sector breadth</h2><a href="#sectors">Explore →</a></div><p>Above 200-day SMA · Leading sectors</p>${
   D.sector
     .slice(0, 5)
     .map((r) => meter(r.s, r.a200))
     .join("") || NA
 }</article></div>
 ${intelligence()}<article class="panel"><h2>Weekly briefing</h2><p>${stamp(4)} · Generated commentary, unverified</p>${
   list(D.weekly.summary)
     .slice(0, 3)
     .map((s) => "<p>" + esc(s) + "</p>")
     .join("") || NA
 }</article>`;
}
const techCols = {
  t: "Ticker",
  n: "Company",
  s: "Sector",
  c: "Close",
  chg: "Day %",
  sc: "Legacy Buy Score",
  rsi: "RSI 14",
  stg: "Stage",
};
const watchCols = {
  t: "Ticker",
  name: "Company",
  sector: "Sector",
  close: "Close",
  score: "Watch score",
  Q: "Quality",
  S: "Strength",
};
const opportunityFilters = { sector: "", floor: "", query: "" };
function table(data, cols) {
  const keys = Object.keys(cols);
  let sort = "",
    dir = 1;
  $("table").innerHTML =
    '<div class="between"><input type="search" id="query" aria-label="Filter rows" placeholder="Filter rows…"><span id="count" aria-live="polite"></span></div><div class="scroll" tabindex="0"><table><caption></caption><thead></thead><tbody></tbody></table></div>';
  const root = $("table").querySelector("table");
  root.caption.textContent = document.querySelector("h1").textContent;
  const filtered = cols.mp !== undefined;
  if (filtered) {
    const sectors = [...new Set(data.map((r) => r.s).filter(Boolean))].sort();
    $("table").insertAdjacentHTML(
      "afterbegin",
      formula +
        `<div id="filters" class="tools">
    <label>Sector <select id="sector"><option value="">All sectors</option>${sectors.map((s) => "<option>" + esc(s) + "</option>").join("")}</select></label>
    <label>Minimum legacy score<input type="number" min="0" max="100" id="floor" placeholder="0–100"></label>
    <span>Open a ticker to compare companies.</span></div>`,
    );
    for (const k of Object.keys(opportunityFilters))
      $(k).value = opportunityFilters[k];
    $("sector").onchange = draw;
    $("floor").oninput = draw;
  }
  function draw() {
    let rows = data.filter((r) =>
      keys.some((k) =>
        String(r[k] ?? "")
          .toLowerCase()
          .includes($("query").value.trim().toLowerCase()),
      ),
    );
    if (filtered)
      for (const k of Object.keys(opportunityFilters))
        opportunityFilters[k] = $(k).value;
    if (filtered)
      rows = rows.filter(
        (r) =>
          (!$("sector").value || r.s === $("sector").value) &&
          r.sc >= Number($("floor").value),
      );
    if (sort)
      rows.sort((a, b) => {
        const x = a[sort],
          y = b[sort];
        if (x == null || y == null) return (x == null) - (y == null);
        return (
          dir * (num(x) && num(y) ? x - y : String(x).localeCompare(String(y)))
        );
      });
    $("count").textContent = rows.length + " of " + data.length;
    root.tHead.innerHTML =
      "<tr>" +
      keys
        .map(
          (k) =>
            `<th scope="col" aria-sort="${k !== sort ? "none" : dir === 1 ? "ascending" : "descending"}"><button>${cols[k]} ${k !== sort ? "↕" : dir === 1 ? "↑" : "↓"}</button></th>`,
        )
        .join("") +
      "</tr>";
    root.tHead.querySelectorAll("button").forEach(
      (b, i) =>
        (b.onclick = () => {
          dir = sort === keys[i] ? -dir : 1;
          sort = keys[i];
          draw();
          root.tHead.querySelectorAll("button")[i].focus();
        }),
    );
    root.tBodies[0].innerHTML =
      rows
        .map(
          (r) =>
            "<tr>" +
            keys
              .map((k) => {
                const x = r[k];
                let v = fmt(x);
                if (k === "t" && x && cols !== sectorCols)
                  v = `<button data-t="${esc(x)}">${v}</button>`;
                if (["close", "c"].includes(k)) v = money(x);
                if (["chg", "avg", "r1", "r3", "r12"].includes(k))
                  v = change(x);
                if (k === "breakdown")
                  v = `<button class="points" data-score="${esc(x)}" aria-label="Explain ${esc(x)}">Details</button>`;
                return "<td>" + v + "</td>";
              })
              .join("") +
            "</tr>",
        )
        .join("") ||
      `<tr><td colspan="${keys.length}">${data.length ? "No matching rows" : NA}</td></tr>`;
  }
  $("query").oninput = draw;
  draw();
}
const sectorCols = {
  t: "ETF",
  n: "Sector",
  rk: "Rotation rank",
  c: "Close",
  r1: "21d %",
  relative: "21d vs SPY · pp",
  r3: "63d %",
  r12: "252d %",
};
function groups(options, discoveryMode = false) {
  $("body").innerHTML =
    (discoveryMode && report
      ? `<p class="warning">Experimental · ${report.date} · ${report.version} · Sampled every other session through t−1. Filled quotes may remain. SPY-only residuals retain sector risk. Annual filings lack verified release times. Zero reported debt may reflect missing data. Scores are unvalidated and do not predict a probability.</p>`
      : "") +
    '<article class="panel"><select id="group" aria-label="View">' +
    options.map((o) => "<option>" + esc(o[0]) + "</option>").join("") +
    '</select><p id="note"></p><div id="discovery"></div><div id="table"></div></article>';
  $("group").onchange = () => {
    const [, rows, cols, note, model] = options[$("group").selectedIndex];
    $("note").textContent = note;
    leaderboard(rows, cols, model);
  };
  if (discoveryMode && report) $("group").value = activeModel;
  $("group").onchange();
}
function render() {
  if (location.hash.startsWith("#company/")) {
    let names = [];
    try {
      names = location.hash.slice(9).split("/").map(decodeURIComponent);
    } catch {}
    document
      .querySelectorAll("nav a")
      .forEach((a) => a.setAttribute("aria-current", "false"));
    if (
      names.length >= 1 &&
      names.length <= 2 &&
      new Set(names).size === names.length &&
      names.every((t) => symbols.includes(t))
    )
      company(names);
    else
      $("content").innerHTML =
        '<h1>Company unavailable</h1><a href="#opportunities">Top Opportunities</a>';
    window.scrollTo(0, 0);
    return;
  }
  let i = routes.indexOf(location.hash.slice(1));
  if (i < 0) i = 0;
  document
    .querySelectorAll("nav a")
    .forEach((a, j) =>
      a.setAttribute("aria-current", i === j ? "page" : "false"),
    );
  const note = [
    stamp(0) + " · " + stamp(1),
    report
      ? "Experimental leaderboards · " + stamp(0) + " · " + stamp(2)
      : "Experimental rankings unavailable · Legacy lists only",
    stamp(0),
    stamp(2) + " · " + stamp(3),
    stamp(1),
    "Experimental hypotheses · No validated signals or performance",
    stamp(9),
    stamp(8),
  ][i];
  $("content").innerHTML =
    `<h1>${pages[i]}</h1><p class="sub">${note}</p><div id="body"></div>`;
  switch (i) {
    case 0:
      $("body").innerHTML = overview();
      chart();
      document.querySelectorAll(".quote").forEach(
        (b) =>
          (b.onclick = () => {
            selected = b.dataset.etf;
            document
              .querySelectorAll(".quote")
              .forEach((x) => x.setAttribute("aria-pressed", x === b));
            chart();
          }),
      );
      break;
    case 1:
      groups(
        [
          ...discovery(),
          [
            "Legacy Buy Score",
            legacy.map((r) => ({
              ...r,
              Quality: fundamental.get(r.t)?.Quality,
              Value: fundamental.get(r.t)?.Value,
              Strength: fundamental.get(r.t)?.Strength,
              Growth: fundamental.get(r.t)?.Growth,
            })),
            {
              t: "Ticker",
              n: "Company",
              sc: "Legacy Buy Score",
              mp: "Momentum pctile",
              pp: "Pullback pctile",
              s: "Sector",
              Quality: "Quality",
              Value: "Value",
              Strength: "Strength",
              Growth: "Growth",
            },
            stamp(0) +
              " · " +
              stamp(2) +
              " · All scored names. Legacy uptrend filter with equal momentum and pullback percentile weights. Scores are not probabilities.",
          ],
          [
            "Watchlist",
            D.watch,
            watchCols,
            stamp(5) +
              " · " +
              stamp(6) +
              " · " +
              D.watch.length +
              " of " +
              (D.watchTotal ?? NA) +
              (D.confirmed
                ? " confirmed producer qualifiers. Separate watch score."
                : " published qualifiers. Partial export. Separate watch score."),
          ],
          ...(D.confirmed
            ? []
            : [
                [
                  "Reconstructed watchlist",
                  D.reconstructed,
                  { ...watchCols, origin: "Evidence" },
                  D.reconstructed.length
                    ? stamp(5) +
                      " · " +
                      D.reconstructed.length +
                      " rule matches. " +
                      D.watch.length +
                      " published, " +
                      (D.reconstructed.length - D.watch.length) +
                      " reconstructed only. No independent confirmation of remaining identities."
                    : "Unavailable · Rule or source reconciliation incomplete.",
                ],
              ]),
          [
            "Insider screen",
            D.suggested,
            {
              t: "Ticker",
              name: "Company",
              sector: "Sector",
              close: "Close",
              Q: "Quality",
              S: "Strength",
            },
            stamp(7) + " · Legacy screen only",
          ],
        ],
        true,
      );
      break;
    case 2:
      groups([
        [
          "All stocks",
          D.equities,
          techCols,
          "Daily change and technical snapshot",
        ],
        ...D.screens.map((s) => [
          s.name,
          D.equities.filter((r) => list(s.tickers).includes(r.t)),
          techCols,
          "Published screen membership",
        ]),
      ]);
      break;
    case 3:
      groups([
        [
          "Company scores",
          D.funds,
          {
            t: "Ticker",
            name: "Company",
            sector: "Sector",
            period: "Fiscal period",
            pe: "P/E",
            Overall: "Overall",
            Quality: "Quality",
            Value: "Value",
            Strength: "Strength",
            Growth: "Growth",
          },
          "Legacy scores · Fiscal dates vary · Filing availability unverified",
        ],
      ]);
      break;
    case 4:
      groups([
        [
          "Sector ETFs",
          D.etfs
            .filter((r) => r.g === "Sector")
            .map((r) => ({
              ...r,
              relative:
                num(r.r1) && num(etf("SPY").r1)
                  ? Number((r.r1 - etf("SPY").r1).toFixed(1))
                  : null,
            }))
            .sort((a, b) => (a.rk ?? Infinity) - (b.rk ?? Infinity)),
          sectorCols,
          "Legacy rotation rank · Mean of 63, 126 and 252-session returns. ETF changes are descriptive, before trading costs. 21d vs SPY subtracts the rounded SPY return.",
        ],
        [
          "Sector breadth",
          D.sector,
          {
            s: "Sector",
            n: "Stocks",
            a200: "Above 200d %",
            a50: "Above 50d %",
            chg: "Mean day %",
          },
          stamp(0),
        ],
      ]);
      break;
    case 5:
      modelCards();
      break;
    case 6:
      $("body").innerHTML =
        `<article class="panel"><h2>Legacy technical event study</h2><p class="warning">Retrospective research only · ${esc(D.period)} · 63 sessions from the next session’s close. Gross observations before costs. Net results unavailable. Overlapping windows and incomplete delisting histories limit coverage and can introduce survivorship bias.</p><p>Benchmark: all eligible stock-days with resolved windows (${pct(D.baseline)}). Legacy pooled difference = signal mean minus this unconditional baseline, in percentage points. Dates are not matched. Gross events cannot be interpreted as investable portfolio returns.</p><div id="table"></div></article>`;
      table(D.events, {
        signal: "Signal",
        n: "Observations",
        avg: "Mean %",
        win: "Win %",
        edge: "Legacy pooled difference (pp)",
      });
      break;
    case 7:
      tracking();
      break;
  }
  window.scrollTo(0, 0);
}
function menu(open) {
  $("rail").classList.toggle("open", open);
  $("menu").setAttribute("aria-expanded", open);
  if (open)
    (
      document.querySelector("nav a[aria-current=page]") ||
      document.querySelector("nav a")
    ).focus();
}
$("menu").onclick = () => menu(!$("rail").classList.contains("open"));
document.addEventListener("click", (e) => {
  if (!e.target.closest("#menu")) menu(false);
  const b = e.target.closest("[data-t]");
  if (b) drill(b.dataset.t);
  if (e.target.dataset.score) explain(e.target.dataset.score);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("rail").classList.contains("open")) {
    menu(false);
    $("menu").focus();
  }
});
window.onhashchange = () => {
  render();
  $("content").focus({ preventScroll: true });
};
