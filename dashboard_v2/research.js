// Current snapshot lookups only. No historical mapping or score recomputation.
const technical = new Map(D.equities.map((r) => [r.t, r]));
const fundamental = new Map(D.funds.map((r) => [r.t, r]));
const symbols = [
  ...new Set([...technical.keys(), ...fundamental.keys()]),
].sort();
const formula = `<details class="guide"><summary>How the legacy Buy Score works</summary>
<p>Eligible when close &gt; 200-day SMA and 50-day SMA &gt; 200-day SMA. Each component uses the full technical cross-section with available inputs, before the trend filter.</p>
<p>Momentum = close 21 sessions ago ÷ close 252 sessions ago − 1. Momentum percentile = 100 × average ascending rank ÷ valid count. Pullback percentile = 100 × (1 − RSI(14) average ascending rank ÷ valid count).</p>
<p>Legacy Buy Score = 0.5 × momentum percentile + 0.5 × pullback percentile. Components and total are rounded independently by the publisher. Fundamental scores remain separate.</p></details>`;
const yes = (v) => (v === true ? "Yes" : v === false ? "No" : NA);
const decimal = (v) => (num(v) ? v.toFixed(2) : NA);
const symbolRoute = (...names) =>
  "#company/" + names.map(encodeURIComponent).join("/");
function drill(t) {
  location.hash = symbolRoute(t);
}
const definitions = {
  "RSI (14)":
    "14-period relative strength index. Lower values increase the legacy pullback component.",
  "Relative volume":
    "Published volume multiple relative to its recent average.",
  "12–1 momentum":
    "Close 21 sessions ago divided by close 252 sessions ago, minus one.",
  "Sector above 200d":
    "Percentage of the technical sector above its own 200-day moving average.",
  "Published flags":
    "Warnings from the fundamental snapshot. An empty list does not establish safety.",
  "Published score":
    "Original Buy Score on a 0–100 scale. Independently rounded inputs may not sum to the printed score.",
  "Trend gate passed":
    "Both the close and 50-day average must exceed the 200-day simple moving average.",
};
function metricLabel(k) {
  const text = definitions[k];
  return text
    ? `<button class="hint" data-hint="${esc(k)}" title="${esc(text)}" aria-label="${esc(k)} definition">${k} ⓘ</button>`
    : esc(k);
}
function comparison([left, right]) {
  const a = fundamental.get(left),
    b = fundamental.get(right);
  const ta = technical.get(left),
    tb = technical.get(right);
  if (!a || !b || !ta || !tb || D.technical !== D.fundamental || !D.technical)
    return '<p class="warning">Comparison unavailable · Missing records or mismatched dates.</p>';
  const differences = (x, y, fields) =>
    fields
      .map(([key, label]) => {
        if (!num(x[key]) || !num(y[key])) return esc(label) + " unavailable";
        const gap = Number(x[key].toFixed(2)) - Number(y[key].toFixed(2));
        return (
          esc(label) +
          (Math.abs(gap) < 0.005
            ? " tied"
            : " " +
              Math.abs(gap).toFixed(2) +
              " " +
              (gap > 0 ? "higher" : "lower"))
        );
      })
      .join(" · ");
  const flags = (r) =>
    Array.isArray(r.flags)
      ? r.flags.map(esc).join(", ") || "None reported"
      : NA;
  return `<article class="panel contrast"><h2>${esc(left)} relative to ${esc(right)}</h2>
 <p>Technical percentiles · ${differences(ta, tb, [
   ["mp", "Momentum"],
   ["pp", "Pullback"],
 ])}</p>
 <p>Sector scores · ${differences(a, b, [
   ["Quality", "Quality"],
   ["Strength", "Strength"],
   ["Value", "Value"],
   ["Growth", "Growth"],
 ])}</p>
 <p>Differences in displayed points. Higher pullback means lower relative RSI. Sector scores use each company’s own peer group. Fiscal periods may differ.</p>
 <b>Reported flags</b><p>${esc(left)} · ${flags(a)}<br>${esc(right)} · ${flags(b)}</p></article>`;
}
function company(names) {
  const [first, second] = names;
  const title = (t) => technical.get(t)?.n || fundamental.get(t)?.name || NA;
  const values = names.map((t) => {
    const r = technical.get(t) || {},
      f = fundamental.get(t) || {};
    const sector = D.sector.find((s) => s.s === r.s);
    const eligible =
      r.a200 === false || r.m === false
        ? false
        : r.a200 === true && r.m === true
          ? true
          : null;
    return {
      "Price & trend": {
        Close: money(r.c),
        "Daily change": change(r.chg),
        Stage: esc(r.stg),
        "Above 50-day SMA": yes(r.a50),
        "Above 200-day SMA": yes(r.a200),
        "50-day > 200-day": yes(r.m),
        "From 52-week high": pct(r.off),
        "Relative volume": decimal(r.rv),
      },
      "Legacy Buy Score": {
        "Published score": fmt(r.sc),
        "Trend gate passed": yes(eligible),
        "Momentum percentile · 50%": fmt(r.mp),
        "Pullback percentile · 50%": fmt(r.pp),
        "12–1 momentum": pct(r.mom),
        "63-session change": pct(r.r3),
        "RSI (14)": fmt(r.rsi),
      },
      "Valuation & fundamentals": {
        "Fiscal period": esc(f.period),
        "P/E": decimal(f.pe),
        "Price / book": decimal(f.pb),
        "Price / sales": decimal(f.ps),
        Value: decimal(f.Value),
        Quality: decimal(f.Quality),
        Strength: decimal(f.Strength),
        Growth: decimal(f.Growth),
      },
      "Sector & risk": {
        "Technical sector": esc(r.s),
        "Sector above 200d": num(sector?.a200) ? sector.a200 + "%" : NA,
        "Sector mean day": pct(sector?.chg),
        "Fundamental sector": esc(f.sector),
        Industry: esc(f.industry),
        "Net debt / EBITDA": decimal(f.netdebt_ebitda),
        "Published flags": Array.isArray(f.flags)
          ? f.flags.map(esc).join(" · ") || "None reported"
          : NA,
      },
    };
  });
  const options = symbols
    .map((t) => `<option value="${esc(t)}">${esc(title(t))}</option>`)
    .join("");
  $("content").innerHTML = `<a href="#opportunities">← Top Opportunities</a>
 <h1>${second ? "Company comparison" : esc(first) + " · " + esc(title(first))}</h1>
 <p>${stamp(0)} &nbsp; / &nbsp; ${stamp(2)} &nbsp; / &nbsp; ${stamp(3)}</p>
 <div class="tools"><form id="switch"><label>Company<input id="primary" list="tickers" value="${esc(first)}" required></label><button>Open</button></form>
 <form id="pair"><label>Compare with<input id="peer" list="tickers" placeholder="Ticker" value="${esc(second || "")}" required></label><button>Compare</button></form>
 ${second ? `<a href="${symbolRoute(first)}">Remove comparison</a>` : ""}<datalist id="tickers">${options}</datalist></div>
 <p role="status" id="message"></p>
 ${second ? `<div class="signals companies">${names.map((t) => `<div><a href="${symbolRoute(t)}">${esc(t)} · ${esc(title(t))}</a><strong>${money(technical.get(t)?.c)} &nbsp; ${change(technical.get(t)?.chg)}</strong></div>`).join("")}</div>` : ""}
 <p>Current ticker lookup only. Historical identity and filing availability unverified. Source dates have no intraday timestamps.</p>
 ${second ? comparison(names) : ""}
 <p>Historical company trends unavailable · No verified dated share-class series.</p>
 ${modelProfile(names)}
 ${formula}
 <div class="models">${Object.keys(values[0])
   .map(
     (section) => `<article class="panel research"><h2>${section}</h2>
 <table><thead><tr><th scope="col">Measure</th>${names.map((t) => `<th scope="col"><a href="${symbolRoute(t)}" title="${esc(title(t))}">${esc(t)}</a></th>`).join("")}</tr></thead>
 <tbody>${Object.keys(values[0][section])
   .map(
     (k) =>
       `<tr><th scope="row">${metricLabel(k)}</th>${values.map((v) => `<td>${v[section][k]}</td>`).join("")}</tr>`,
   )
   .join("")}</tbody></table></article>`,
   )
   .join("")}</div>`;
  document
    .querySelectorAll(".hint")
    .forEach(
      (b) =>
        (b.onclick = () =>
          modal(
            b.dataset.hint,
            "<p>" + esc(definitions[b.dataset.hint]) + "</p>",
          )),
    );
  for (const id of ["switch", "pair"])
    $(id).onsubmit = (e) => {
      e.preventDefault();
      const t = $(id === "switch" ? "primary" : "peer")
        .value.trim()
        .toUpperCase();
      if (!symbols.includes(t) || (id === "pair" && t === first)) {
        $("message").textContent = "Choose a different available ticker.";
        return;
      }
      location.hash = id === "switch" ? symbolRoute(t) : symbolRoute(first, t);
    };
}
function intelligence() {
  const spy = etf("SPY");
  const sectors = D.etfs
    .filter((r) => r.g === "Sector" && num(r.r1))
    .sort((a, b) => b.r1 - a.r1);
  const valid = D.equities.filter((r) => typeof r.a200 === "boolean").length;
  return `<article class="panel context"><h2>Market conditions</h2>
 <p>Descriptive snapshot · Unvalidated · ${stamp(1)}</p><div class="signals">
 <div>SPY above 200-day SMA<strong>${yes(spy.a200)}</strong></div>
 <div>Stocks with a 200-day reading<strong>${valid} / ${fmt(D.breadth.n)}</strong></div>
 <div>Sector ETFs ahead of SPY · 21d<strong>${num(spy.r1) && sectors.length ? sectors.filter((r) => r.r1 > spy.r1).length + " / " + sectors.length : NA}</strong></div>
 </div><details class="guide"><summary>Interpret breadth and relative strength</summary>
 <p>Published breadth divides the number above the average by the entire screen, including missing readings. Changes in participation over 21 sessions are unavailable. No recovery classification is assigned.</p>
 <p>ETF change minus SPY change over 21 sessions, in percentage points from rounded figures. Descriptive market changes before costs. See Sector Rotation for all sectors.</p></details>
 <p>Leading sector ETFs · 21-session change minus SPY</p><div class="tools">${sectors
   .slice(0, 3)
   .map(
     (r) =>
       `<span>${esc(r.n)} <b>${num(spy.r1) ? (r.r1 - spy.r1).toFixed(1) + " pp" : NA}</b></span>`,
   )
   .join("")}</div></article>`;
}
function tracking() {
  $("body").innerHTML =
    `<article class="panel"><h2>Recorded insider cohorts</h2>
 <p>Tracker snapshot · ${stamp(5)} · Execution and maturity unverified independently. Gross and net returns unavailable. Pending status comes from the published tracker, without extrapolation.</p>
 ${
   D.cohorts
     .map(
       (c) => `<section class="cohort"><h2>${esc(c.date)} · ${esc(c.rule)}</h2>
 <p>${c.picks.length} recorded picks · ${c.picks.map((p) => esc(p.t)).join(", ")}</p>
 <div class="signals"><div>3 months<strong>${esc(c.maturity["3M"])}</strong></div><div>6 months<strong>${esc(c.maturity["6M"])}</strong></div><div>Verified SPY / RSP returns<strong>Unavailable</strong></div></div></section>`,
     )
     .join("") || NA
 }
 <div id="table"></div></article>`;
  table(
    D.cohorts.flatMap((c) => c.picks.map((p) => ({ ...p, date: c.date }))),
    {
      date: "Snapshot",
      t: "Ticker",
      insiders: "Insiders",
      total: "Reported USD",
    },
  );
}
render();
