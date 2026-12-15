// Descriptive cross-section only. Never substitute these scores for the legacy fields.
const report =
  D.experimental &&
  D.experimental.date === D.technical &&
  D.technical === D.fundamental &&
  D.equities.length === Object.keys(D.experimental.scores).length
    ? D.experimental
    : null;
const hypotheses = {
  "Quality Momentum":
    "Residual strength supported by operating margins and lower reported debt/equity.",
  "Momentum Pullback":
    "Positive 12–1 momentum above SMA200 with a recent residual dip.",
  "Residual Momentum":
    "Sampled SPY-only residuals retain sector and style exposure.",
  "Contrarian Recovery":
    "Deeper drawdowns with a positive 21-session change and a close above the sampled mean.",
  "Fundamental Value":
    "Annual earnings and cash generation relative to current market cap.",
  "Defensive Compounders":
    "Operating margin, sampled price stability and lower reported debt/equity.",
  "Volatility Compression":
    "Narrowing price fluctuations with directional participation.",
  "Sector Rotation":
    "Sector ETF momentum, within-sector leadership and acceleration.",
};
const labels = {
  adjusted: "Vol-adjusted momentum",
  momentum: "12–1 momentum",
  residual: "Residual momentum",
  reversal: "Residual pullback",
  relative: "Stock vs sector",
  rotation: "Sector momentum",
  severity: "Drawdown depth",
  stability: "Low volatility",
  acceleration: "Momentum acceleration",
  compression: "Compression",
  consistency: "Trend consistency",
  volume: "Signed log relative volume",
  earnings: "Earnings yield",
  cashflow: "FCF yield",
  profitability: "Operating margin",
  strength: "Lower reported debt/equity",
  growth: "Revenue acceleration",
};
const experiments = Object.keys(hypotheses);
let activeModel = experiments[0],
  activeSector = "";
function memberships(t) {
  return experiments.filter((m) => report.top[m].includes(t));
}
function explain(t) {
  const ranks = report.ranks[t],
    raw = report.raw[t],
    weights = report.weights[activeModel];
  const rows = Object.entries(weights)
    .map(
      ([f, w]) =>
        `<tr><td>${labels[f]}</td><td>${raw[f]?.toFixed(4) ?? NA}</td><td>${decimal(ranks[f])}</td><td>${w}%</td><td>${num(ranks[f]) ? decimal((ranks[f] * w) / 100) : NA}</td></tr>`,
    )
    .join("");
  modal(
    t + " · " + activeModel,
    `<p>${hypotheses[activeModel]}</p>
 <div class="scroll" tabindex="0"><table><thead><tr><th>Factor</th><th>Raw</th><th>Percentile</th><th>Weight</th><th>Points</th></tr></thead><tbody>${rows}</tbody></table></div>
 <p>Raw rates are decimals. Strength and stability use negative debt/equity and negative volatility. Contributions use unrounded ranks.</p>
 <b>Experimental score · ${report.version} · ${decimal(report.scores[t][activeModel])}</b>
 <p>Legacy Buy Score · ${fmt(report.scores[t].Legacy)}</p>
 <b>Experimental top 25 memberships</b><p>${memberships(t).join(" · ") || "None"}</p>
 <p>Models reuse inputs. Memberships are descriptive and do not measure independent evidence.</p>`,
  );
}
function discovery() {
  if (!report) return [];
  const stocks = new Map(D.equities.map((r) => [r.t, r]));
  const options = experiments.map((m) => {
    const rows = Object.entries(report.scores)
      .filter(([, s]) => num(s[m]))
      .sort(([a, x], [b, y]) => y[m] - x[m] || a.localeCompare(b))
      .map(([t, s], i) => ({
        place: i + 1,
        t,
        score: +s[m].toFixed(2),
        breakdown: t,
        legacy: s.Legacy,
        agreement: memberships(t).length,
        sector: stocks.get(t)?.s,
        company: stocks.get(t)?.n,
      }));
    return [
      m,
      rows,
      {
        place: "Rank",
        t: "Ticker",
        score: "Score",
        breakdown: "Factors",
        legacy: "Legacy Buy Score",
        agreement: "Top 25 lists",
        sector: "Sector",
        company: "Company",
      },
      hypotheses[m],
      m,
    ];
  });
  const agreement = Object.keys(report.scores)
    .filter((t) => memberships(t).length)
    .map((t) => ({
      t,
      sector: stocks.get(t)?.s,
      agreement: memberships(t).length,
      legacy: report.scores[t].Legacy,
      lists: memberships(t).join(" · "),
    }));
  options.push([
    "Cross-model agreement",
    agreement,
    {
      t: "Ticker",
      sector: "Sector",
      agreement: "Top 25 lists",
      legacy: "Legacy Buy Score",
      lists: "Experimental memberships",
    },
    "Union of the eight top 25 lists. Counts include correlated models. No consensus ranking.",
    "agreement",
  ]);
  options.push([
    "Model overlap",
    report.models,
    {
      a: "Model",
      b: "Compared with",
      shared: "Shared top 25",
      rho: "Spearman ρ",
      n: "Paired stocks",
    },
    "Rank correlations use common eligible stocks. Top 25 sets use each model’s own eligible universe.",
  ]);
  options.push([
    "Factor correlations",
    report.factors.map((x) => ({ ...x, a: labels[x.a], b: labels[x.b] })),
    { a: "Factor", b: "Compared with", rho: "Spearman ρ", n: "Paired stocks" },
    "Pairwise Spearman correlation of favorable factor ranks. No return data.",
  ]);
  return options;
}
function leaderboard(rows, cols, model) {
  const tools = $("discovery");
  tools.innerHTML = "";
  if (!model) {
    table(rows, cols);
    return;
  }
  const w = report.weights[model];
  if (w) activeModel = model;
  const pair = report.models.find((x) => x.a === model && x.b === "Legacy");
  const sectors = [...new Set(D.equities.map((r) => r.s))].sort();
  tools.innerHTML = `<div class="weights">${
    w
      ? Object.entries(w)
          .map(([k, v]) => `<em>${labels[k]} · ${v}%</em>`)
          .join("")
      : ""
  }</div>
 <div class="tools"><label>Sector <select id="modelSector"><option value="">All sectors</option>${sectors.map((s) => "<option>" + esc(s) + "</option>").join("")}</select></label>
 <b>${rows.length} / ${D.equities.length} ${w ? "eligible" : "in union"}</b>${pair ? `<span>${pair.shared} of 25 shared with legacy · ρ ${fmt(pair.rho)} · ${pair.n} paired</span>` : ""}</div>
 <p>Full-universe ranks stay fixed. Top 25 counts span eight correlated screens. Use Model overlap to inspect dependence.</p>`;
  const filter = $("modelSector");
  filter.value = activeSector;
  filter.onchange = () => {
    activeSector = filter.value;
    table(
      rows.filter((r) => !activeSector || r.sector === activeSector),
      cols,
    );
  };
  filter.onchange();
}
function modelCards() {
  $("body").innerHTML =
    '<div class="models">' +
    experiments
      .map(
        (m) =>
          `<article class="panel"><em>Experimental · ${report?.version ?? NA} · ${report?.eligible[m] ?? NA} eligible</em><h2>${m}</h2><p>${hypotheses[m]}</p>${report ? `<a href="#opportunities" data-model="${m}">View leaderboard →</a>` : "Scores unavailable"}</article>`,
      )
      .join("") +
    '<article class="panel"><em>Disabled</em><h2>Earnings Acceleration</h2><p>Timestamped estimates and surprises unavailable.</p></article></div>';
  document
    .querySelectorAll("[data-model]")
    .forEach((a) => (a.onclick = () => (activeModel = a.dataset.model)));
}

function modelProfile(names) {
  if (!report)
    return "<p>Experimental scores unavailable for this snapshot.</p>";
  function cell(t, m) {
    const value = report.scores[t][m];
    if (num(value))
      return `<b>${decimal(value)}</b>${memberships(t).includes(m) ? " · Top 25" : ""}`;
    const missing = Object.keys(report.weights[m])
      .filter((f) => !num(report.ranks[t][f]))
      .map((k) => labels[k]);
    return missing.length
      ? "Unavailable · " + missing.join(", ")
      : "Entry condition unmet or unavailable";
  }
  return `<details class="guide"><summary>Experimental scores &amp; exclusions · ${report.version}</summary>
 <p>Snapshot ranks use the whole eligible universe. No predictive validation. A missing requirement excludes the stock from that model.</p>
 <div class="scroll" tabindex="0"><table><thead><tr><th>Model</th>${names.map((t) => "<th>" + esc(t) + "</th>").join("")}</tr></thead><tbody>
 ${experiments.map((m) => "<tr><th scope='row'>" + m + "</th>" + names.map((t) => "<td>" + cell(t, m) + "</td>").join("") + "</tr>").join("")}
 </tbody></table></div></details>`;
}
