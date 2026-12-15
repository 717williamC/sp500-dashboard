// Adapted from weekly.py. The feed supplies JSON only.
function weeklyReport(D) {
  if (!D?.reports?.[0]?.rows) {
    $("body").textContent = "Full report unavailable for this snapshot.";
    return;
  }
  $("body").innerHTML =
    '<div id="weeklyReport"><label>Report date <select id="wk"></select></label><p id="sub"></p><div id="weekCards"></div></div>';
  const source = (x) => {
    try {
      const url = new URL(x.url);
      if (url.protocol === "https:" && !url.username && !url.password)
        return `<a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">${esc(x.title || url.hostname)}</a>`;
    } catch {}
    return "Source unavailable";
  };
  const listSources = (sources) =>
    sources?.length ? sources.map(source).join(" · ") : "Sources unavailable";
  const n = (v) => (v == null || isNaN(v) ? null : +v);
  const sgn = (v, d = 1) =>
    n(v) == null ? "—" : (v > 0 ? "+" : "") + Number(v).toFixed(d);
  const cls = (v) =>
    n(v) == null ? "meh" : v > 0 ? "good" : v < 0 ? "bad" : "meh";
  const day = (s) =>
    new Date(s + "T12:00:00").toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      year: "numeric",
    });

  $("wk").innerHTML = D.reports
    .map(
      (r, i) =>
        `<option value="${i}">Week ending ${esc(day(r.week))}${i === 0 ? " (latest)" : ""}</option>`,
    )
    .join("");
  $("wk").onchange = () => draw(+$("wk").value);

  const item = (z, showWhy) =>
    `<li><span class="tk">${esc(z.s || z.t)}</span><span class="nm">${esc(z.n)}</span><span class="chg num ${cls(z.r1w)}">${sgn(z.r1w)}%</span>${showWhy ? `<span class="why">${esc((z.why || []).join("; "))}</span>` : ""}</li>`;
  const list = (arr, showWhy, none) =>
    arr.length
      ? `<ul class="items">${arr.map((z) => item(z, showWhy)).join("")}</ul>`
      : `<div class="empty">${none}</div>`;
  const lead = (arr, none) =>
    arr.length
      ? `<ul class="items">${arr.map((r) => `<li><span class="tk">${esc(r.s || r.t)}</span><span class="nm">${esc(r.n)}</span><span class="chg num ${cls(r.r12m)}" title="12-month return">${sgn(r.r12m)}%</span><span class="why">#${esc(r.rank)} by momentum · 3-month ${sgn(r.r13w)}%</span></li>`).join("")}</ul>`
      : `<div class="empty">${none}</div>`;

  function bars(rows) {
    const max = Math.max(1, ...rows.map((r) => Math.abs(n(r.r1w) || 0)));
    return `<div class="bars">${D.groups
      .map((g) => {
        const rs = rows
          .filter((r) => r.g === g && n(r.r1w) != null)
          .sort((a, b) => b.r1w - a.r1w);
        if (!rs.length) return "";
        return `<div class="bgrp"><h3>${esc(g)}</h3>${rs
          .map((r) => {
            const w = (Math.abs(r.r1w) / max) * 50;
            return `<div class="brow" title="${esc(r.n)}: ${sgn(r.r1w, 2)}% this week">
        <div class="lb"><b>${esc(r.s || r.t)}</b><span>${esc(r.n)}</span></div>
        <div class="track"><div class="bar ${r.r1w >= 0 ? "u" : "d"}" style="width:${w.toFixed(2)}%"></div></div>
        <div class="v num ${cls(r.r1w)}">${sgn(r.r1w)}%</div></div>`;
          })
          .join("")}</div>`;
      })
      .join("")}</div>`;
  }

  let boxP = "r1w";
  function styleBoxes(rows) {
    const by = Object.fromEntries(rows.map((r) => [r.t, r]));
    const vals = Object.values(D.box)
      .flatMap((g) => g.flatMap(([, ts]) => ts))
      .filter((t) => t && by[t] && n(by[t][boxP]) != null)
      .map((t) => Math.abs(by[t][boxP]));
    const max = Math.max(1, ...vals);
    const cell = (t) => {
      if (!t) return `<div class="bx empty"></div>`;
      const r = by[t];
      const v = r ? n(r[boxP]) : null;
      const a = v == null ? 0 : Math.min(1, Math.abs(v) / max);
      const bg =
        v == null
          ? "var(--soft)"
          : `color-mix(in srgb, ${v >= 0 ? "var(--bar-up)" : "var(--bar-dn)"} ${Math.round(8 + a * 42)}%, var(--panel))`;
      const tr = r && r.a200 != null ? (r.a200 ? "▲" : "▼") : "";
      return `<div class="bx" style="background:${bg}" title="${esc(r ? r.n : t)}: ${sgn(v)}%${r && r.a200 != null ? (r.a200 ? " · above" : " · below") + " its 200-day" : ""}"><b class="num">${sgn(v)}%</b><span>${esc(t)} <i>${tr}</i></span></div>`;
    };
    return Object.entries(D.box)
      .map(
        ([name, grid]) => `<div class="sbox"><h3>${esc(name)}</h3>
    <div class="grid"><div></div><div class="ch">Value</div><div class="ch">Blend</div><div class="ch">Growth</div>
    ${grid.map(([lab, ts]) => `<div class="rh">${esc(lab)}</div>${ts.map(cell).join("")}`).join("")}</div></div>`,
      )
      .join("");
  }
  let sortK = null,
    sortDir = -1;
  function table(rows) {
    const cols = [
      ["r1w", "1 week"],
      ["r4w", "1 month"],
      ["r13w", "3 months"],
      ["r12m", "12 months"],
      ["rank", "Momentum rank"],
      ["a200", "200-day"],
      ["ten", "10-month"],
    ];
    const trend = (v, x) =>
      v == null
        ? `<span class="meh">—</span>`
        : `<span class="pill ${v ? "g" : "r"}">${v ? "Above" : "Below"}${x ? " · new" : ""}</span>`;
    const body = (rs) =>
      rs
        .map(
          (
            r,
          ) => `<tr><td><b>${esc(r.s || r.t)}</b><span class="sm">${esc(r.n)}</span></td>
      ${["r1w", "r4w", "r13w", "r12m"].map((k) => `<td class="num ${cls(r[k])}">${sgn(r[k])}%</td>`).join("")}
      <td class="num">${esc(r.rank ?? "—")}${r.rank && r.prank && r.rank !== r.prank ? `<span class="sm ${r.rank < r.prank ? "good" : "bad"}">${r.rank < r.prank ? "▲" : "▼"}${Math.abs(r.prank - r.rank)}</span>` : ""}</td>
      <td>${trend(r.a200, r.x200)}</td><td>${trend(r.ten, r.xten)}</td></tr>`,
        )
        .join("");
    let inner;
    if (sortK) {
      const v = (r) => {
        const x = r[sortK];
        return x == null
          ? null
          : typeof x === "boolean"
            ? +x
            : sortK === "rank"
              ? -x
              : x;
      };
      inner = body(
        [...rows].sort((a, b) => {
          const A = v(a),
            B = v(b);
          if (A == null) return B == null ? 0 : 1;
          if (B == null) return -1;
          return sortDir < 0 ? B - A : A - B;
        }),
      );
    } else {
      inner = D.groups
        .map((g) => {
          const rs = rows.filter((r) => r.g === g);
          return rs.length
            ? `<tr class="gh"><td colspan="8">${esc(g)}</td></tr>` + body(rs)
            : "";
        })
        .join("");
    }
    return `<div class="tw" tabindex="0" role="region" aria-label="Weekly asset table"><table class="num"><thead><tr><th><button data-k="">Asset</button></th>${cols.map(([k, h]) => `<th scope="col" aria-sort="${sortK !== k ? "none" : sortDir < 0 === (k === "rank") ? "ascending" : "descending"}"><button data-k="${k}">${h}${sortK === k ? (sortDir < 0 === (k === "rank") ? " ▲" : " ▼") : ""}</button></th>`).join("")}</tr></thead><tbody>${inner}</tbody></table></div>`;
  }

  let cur = 0;
  function draw(i) {
    cur = i;
    const R = D.reports[i];
    if (!R) return;
    $("sub").textContent =
      `${i ? "Historical report" : "Latest completed report"} · Week ending ${day(R.week)} · compared with ${day(R.prev)} · snapshot through ${D.asof}`;
    if (!R.rows) {
      $("weekCards").textContent =
        "Detailed report unavailable. " + R.summary.join(" ");
      return;
    }
    const b = R.breadth;
    $("sub").textContent +=
      " · " +
      R.rows.length +
      " assets · " +
      R.rows.filter((r) => n(r.r1w) != null).length +
      " weekly returns · — unavailable";
    if (R.rows.length < 55 || R.macro.length < 6)
      $("sub").textContent += " · Partial coverage";
    $("weekCards").innerHTML = `
  <section class="card brief"><h2>The week in brief</h2><ol>${R.summary.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></section>
  ${
    R.news?.events?.length
      ? `<section class="card"><h2>What moved markets</h2><p class="note">AI summary · ${esc(R.news.model)} · Generated ${esc(R.news.made)}. News and source links are unverified.</p>
    <ul class="news">${R.news.events.map((e) => `<li><b>${esc(e.title)}</b><p>${esc(e.text)}</p><span class="src">${listSources(e.sources)}</span></li>`).join("")}</ul></section>`
      : `<section class="card"><h2>What moved markets</h2><p>AI news and sources unavailable for this week.</p></section>`
  }
  ${
    Array.isArray(R.econ)
      ? `<section class="card"><h2>Economic data released this week</h2><p class="note">Producer-reported initial releases, not independently verified (source: FRED, Federal Reserve Bank of St. Louis).</p>
    ${R.econ.length ? `<ul class="econ">${R.econ.map((e) => `<li><span class="ed num">${esc(day(e.d).split(",").slice(0, 2).join(","))}</span><span><b>${esc(e.name)}:</b> ${esc(e.text)}${e.d > R.week ? " · Released after the week’s trading close" : ""}</span></li>`).join("")}</ul>` : `<div class="empty">No entries in the supplied FRED series. Coverage may be partial.</div>`}</section>`
      : `<section class="card"><h2>Economic data released this week</h2><p>FRED releases unavailable for this week.</p></section>`
  }
  ${
    R.signals
      ? `<section class="card sig ${esc(R.signals.tone)}"><h2>What the signals say</h2><p class="note">Original rule commentary. Historical claims are unverified. Benchmark, window, costs and coverage are not established here. No investment advice.</p>
    <p class="stance">${esc(R.signals.stance)}</p>
    <ul class="sigs">${R.signals.lines.map((l) => `<li><span class="sk">${esc(l.k)}</span><span class="sv ${esc(l.tone)}">${esc(l.v)}</span><span class="sw">${esc(l.why)}</span></li>`).join("")}</ul></section>`
      : `<section class="card"><h2>What the signals say</h2><p>Commentary unavailable.</p></section>`
  }
  <section class="card"><h2>Market breadth</h2><p>Above the 200-day average · <b>${esc(b.sec_up)} of ${esc(b.sec_n)}</b> sectors (previously ${esc(b.sec_up_prev)}) and <b>${esc(b.risk_up)} of ${esc(b.risk_n)}</b> stock and real-asset funds.</p></section>
  <section class="card"><div class="sbhead"><div><h2>Size, style and geography</h2><p class="note">Returns for each box. Shading shows how strong the move was; ▲ means above its 200-day average, ▼ below.</p></div>
    <div class="seg" role="group" aria-label="Period">${[
      ["r1w", "1W"],
      ["r4w", "1M"],
      ["r13w", "3M"],
      ["r12m", "12M"],
    ]
      .map(
        ([k, l]) =>
          `<button aria-pressed="${k === boxP}" data-p="${k}" class="${k === boxP ? "on" : ""}">${l}</button>`,
      )
      .join("")}</div></div>
    <div class="boxes" id="boxes">${styleBoxes(R.rows)}</div></section>
  <div class="two rowgap">
    <section class="card"><h2><span class="dot g"></span>Gaining strength</h2><p class="note">Crossed above a trend line or moved into the top ${esc(R.topn)} by momentum.</p>${list(R.gaining, true, "Nothing turned up this week.")}</section>
    <section class="card"><h2><span class="dot r"></span>Weakening assets · On the way out</h2><p class="note">Fell below a trend line or dropped out of the top ${esc(R.topn)}.</p>${list(R.losing, true, "Nothing broke down this week.")}</section>
  </div>
  <div class="two rowgap">
    <section class="card"><h2>Leaders</h2><p class="note">Highest momentum scores among assets above both trend lines.</p>${lead(R.leaders, "No asset is above both trend lines.")}</section>
    <section class="card"><h2>Laggards</h2><p class="note">Lowest momentum scores among assets below both trend lines.</p>${lead(R.laggards, "No asset is below both trend lines.")}</section>
  </div>
  <section class="card"><h2>Rates and risk gauges</h2><p class="note">Change from the previous week's close.</p>
    <div class="gauges">${!R.macro.length ? "Unavailable" : R.macro.map((m) => `<div class="gauge"><span>${esc(m.k)}</span><b class="num">${esc(m.v)}</b><i class="num" style="color:var(--muted)">${m.ch > 0 ? "+" : ""}${esc(m.ch)}${m.u === "%" ? "%" : " " + esc(m.u)}</i></div>`).join("")}</div></section>
  <section class="card"><h2>Sector rotation picks</h2><p class="note">Top 3 sectors by momentum score, the rule from the ETF backtest. ${esc(b.sec_up)} of ${esc(b.sec_n)} sectors are above their 200-day.</p>
    <div class="picks">${R.rotation.picks.length ? R.rotation.picks.map((p) => `<div class="pick"><b>${esc(p.t)}</b>${esc(p.n)}${R.rotation.new.includes(p.t) ? `<span class="tag new">New</span>` : ""}</div>`).join("") : "Unavailable"}</div>
    ${R.rotation.out.length ? `<p class="note" style="margin:10px 0 0">Dropped out: ${R.rotation.out.map(esc).join(", ")}</p>` : ""}</section>
  <section class="card"><h2>This week's moves by asset class</h2><p class="note">Price change since the prior week’s trading close. Biggest gain: ${esc(R.movers.up[0] ? R.movers.up[0].n : "—")}; biggest drop: ${esc(R.movers.down[0] ? R.movers.down[0].n : "—")}. A single week says little about what comes next.</p>${bars(R.rows)}</section>
  <section class="card"><h2>Every asset</h2><p class="note">Tap a column to sort; tap "Asset" to regroup. "new" means it crossed this week.</p><div id="tbl">${table(R.rows)}</div></section>`;
    bindSort();
    document.querySelectorAll(".seg button").forEach(
      (b) =>
        (b.onclick = () => {
          boxP = b.dataset.p;
          document.querySelectorAll(".seg button").forEach((x) => {
            x.classList.toggle("on", x === b);
            x.setAttribute("aria-pressed", x === b);
          });
          $("boxes").innerHTML = styleBoxes(D.reports[cur].rows);
        }),
    );
  }
  function bindSort() {
    document.querySelectorAll("#tbl th button").forEach(
      (th) =>
        (th.onclick = () => {
          const k = th.dataset.k || null;
          if (k && sortK === k) sortDir = -sortDir;
          else {
            sortK = k;
            sortDir = -1;
          }
          $("tbl").innerHTML = table(D.reports[cur].rows);
          bindSort();
          $("tbl")
            .querySelector(`[data-k="${k || ""}"]`)
            .focus();
        }),
    );
  }
  draw(0);
}
