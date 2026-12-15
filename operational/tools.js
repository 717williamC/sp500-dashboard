// Explanatory copy from sp500_screener.py. Never execute script from a feed.
function originalGuide(P) {
  const GUIDE = [
    {
      group: "Strong stocks on a dip",
      note: "These look for stocks that did well over the past year but have slipped lately, the idea being to buy strength while it's on sale.",
      items: [
        {
          name: "Buy Candidates",
          tab: "cand",
          kind: "Score",
          line: "Strong stocks that are taking a breather.",
          plain:
            "It only looks at stocks that are already in a healthy uptrend. Among those, it favors the ones that rose the most over the past year and have cooled off the most recently.",
          example:
            "A stock is up 60% over the past year, better than almost every other stock, but it's dipped over the last two weeks. It scores near the top.",
          rule: `Must be above its 200-day average, with the 50-day above the 200-day. Buy Score = half momentum rank (12-month return, skipping the last month) + half pullback rank (lower 14-day RSI = bigger dip). Top ${P.top} shown.`,
          use: "A shortlist to research. Look at the chart and the news to see why it dipped before doing anything.",
        },
        {
          name: "Momentum Pullback",
          kind: "Score",
          line: "A great year, a quiet few months, and a dip last month, but the bigger trend still intact.",
          plain:
            "Gives points for a strong 12-month return, takes points away for a hot last 3 months, and gives extra points for a drop in the last month. Only stocks still in a long-term uptrend can qualify.",
          example:
            "Up 52% this year, up 1% over 3 months, down 5% last month: 52 − 1 + (3 × 5) = a score of 66. Strong year, quiet quarter, recent dip.",
          rule: `Score = 12-month return − 3-month return − 3 × 1-month return. Only stocks in Stage 2, or above the 200-day with the 50-day above it. Top ${P.top} shown.`,
          use: "The safer version of the pullback idea, since the trend filter keeps out stocks that are breaking down.",
        },
        {
          name: "Momentum Pullback (raw)",
          kind: "Score",
          line: "The same score with no safety filter.",
          plain:
            "Uses the same math, but any stock can qualify, including ones that fell hard last month for a bad reason.",
          example:
            "Up 30% this year but down 15% last month. The big drop pushes its score near the top, even if the drop was bad news.",
          rule: `Score = 12-month return − 3-month return − 3 × 1-month return, across the whole S&P 500. Top ${P.top} shown.`,
          use: "It can pick stocks that are breaking down, so look at the crash risk below. If you use it, spread out across many names and keep positions small.",
        },
        {
          name: "12-1 Momentum (top 20%)",
          kind: "Trend state",
          line: "Last year's biggest winners.",
          plain:
            "Ranks every stock by how much it rose over the past year, ignoring the most recent month, and keeps the top fifth. This is the classic momentum measure from academic research.",
          example:
            "A stock was $80 a year ago and $120 a month ago. That's +50%. If that beats 80% of the index, it's on the list.",
          rule: "Momentum = price 1 month ago ÷ price 12 months ago − 1. Top 20% of the S&P 500. The last month is skipped because very short-term moves tend to snap back.",
          use: "Shows which stocks the market has rewarded most. Compare its history with Momentum Pullback below.",
        },
        {
          name: "12-1 Momentum (bottom 20%)",
          kind: "Risk",
          bear: true,
          line: "Last year's biggest losers.",
          plain: "The bottom fifth of the index by the same measure.",
          example:
            "A stock that went from $100 to $70 over the year (not counting last month) is down 30% and likely lands here.",
          rule: "Bottom 20% of the S&P 500 by (price 1 month ago ÷ price 12 months ago − 1).",
          use: "A warning list. Check the crash risk below before owning anything here.",
        },
      ],
    },
    {
      group: "Momentum that isn't just the market",
      note: "When the whole market rises, risky stocks rise even more, just because they're risky. These screens strip that out to find stocks that did well on their own.",
      items: [
        {
          name: "Residual Momentum (top 20%)",
          kind: "Trend state",
          line: "Stocks that beat what the market alone would have given them.",
          plain:
            "For each stock, it estimates how much it 'should' have moved given what the market (and small vs. large, cheap vs. expensive stocks) did. Whatever is left over is the company's own performance. Steady leftover gains rank highest.",
          example:
            "The market is up 20%. Stock A is up 40%, but it always moves about twice as much as the market, so 40% is just what you'd expect: nothing extra. Stock B is up 25% but usually moves less than the market, so you'd only expect about 14%: it earned 11% on its own. B ranks higher here, even though A went up more.",
          rule: "Each month, compare the stock's last 36 monthly returns with the market, size (IWM − SPY) and value (IWD − IWF). Add up the unexplained part over months 12 to 2 ago and divide by how bumpy it was. Top 20% of the S&P 500.",
          use: "A steadier kind of momentum. In the original research it had fewer big crashes than plain momentum; check the history below for how it did here.",
        },
        {
          name: "Residual Momentum, market-only (top 20%)",
          kind: "Trend state",
          line: "The same idea, only removing the market's effect.",
          plain:
            "Skips the small-vs-large and cheap-vs-expensive adjustments and only removes how much the stock normally follows the market.",
          example: "It's exactly the Stock A and Stock B math above.",
          rule: "Same as above, but compared with the market alone. Top 20% of the S&P 500.",
          use: "Compare it with the full version. If the two look alike, removing the market is doing most of the work.",
        },
        {
          name: "Residual Momentum (bottom 20%)",
          kind: "Risk",
          bear: true,
          line: "Stocks that did worse than the market says they should have.",
          plain:
            "Underperformance that can't be blamed on the market. Something specific to the company has been going wrong.",
          example:
            "Based on how the market did, a stock should have gained 15%. It fell 5% instead. That's a big shortfall of its own.",
          rule: "Bottom 20% of the S&P 500 by the full residual momentum score.",
          use: "A warning list. Check the crash risk below.",
        },
      ],
    },
    {
      group: "Short-term trend (weeks)",
      note: "Uses the 8-day and 21-day averages, which react quickly to new prices.",
      items: [
        {
          name: "8-21 Bull Cross",
          kind: "Event",
          line: "The short-term trend just turned up.",
          plain:
            "The last couple of weeks' prices have moved above the past month's average.",
          example:
            "A stock drifts down for three weeks, then rallies for four days. The day the fast average passes the slow one is the cross.",
          rule: `The 8-day EMA crossed above the 21-day EMA in the last ${P.cd} trading days.`,
          use: "An early sign that selling has paused. It works best alongside the longer trend.",
        },
        {
          name: "8-21 Bull Cross + Above 200",
          kind: "Event",
          line: "A dip that may be ending, in a stock that's already in a long uptrend.",
          plain:
            "The same short-term turn up, but only for stocks still above their long-term average.",
          example:
            "A stock that's been climbing all year pulls back for two weeks, then turns back up while staying above its 200-day average.",
          rule: `8-day EMA crossed above the 21-day in the last ${P.cd} trading days, and price is above the 200-day average.`,
          use: "The classic 'buy the dip in an uptrend' setup.",
        },
        {
          name: "8-21 Bear Cross",
          kind: "Event",
          bear: true,
          line: "The short-term trend just turned down.",
          plain: "Recent prices have dropped below the past month's average.",
          example:
            "After a strong run, a stock falls on five of seven days. The fast average dips under the slow one.",
          rule: `The 8-day EMA crossed below the 21-day EMA in the last ${P.cd} trading days.`,
          use: "A heads-up that a run is cooling off.",
        },
        {
          name: "8 above 21 EMA",
          kind: "Trend state",
          line: "The short-term trend is up right now.",
          plain:
            "No cross needed. The fast average is simply above the slow one today.",
          example:
            "Usually about half the S&P 500. Any stock that's risen steadily over the past month will be here.",
          rule: "The 8-day EMA is above the 21-day EMA today.",
          use: "A quick health check. The count also tells you how the whole market feels.",
        },
      ],
    },
    {
      group: "Long-term trend (months)",
      note: "Uses the 50-day and 200-day averages, the trend lines Wall Street watches most.",
      items: [
        {
          name: "Golden Cross",
          kind: "Event",
          line: "The medium-term trend just moved above the long-term trend.",
          plain:
            "Often seen as the start of a lasting uptrend. Because these averages are slow, it shows up late.",
          example:
            "A stock bottoms in March and climbs all summer. By August its 50-day average rises past its 200-day.",
          rule: `The 50-day average crossed above the 200-day average in the last ${P.mcd} trading days.`,
          use: "Confirms a recovery. By the time it happens, much of the move is often already done.",
        },
        {
          name: "Death Cross",
          kind: "Event",
          bear: true,
          line: "The medium-term trend just fell below the long-term trend.",
          plain:
            "The mirror image of the golden cross. It sounds scary, but check what actually happened next below.",
          example:
            "A stock slides for three months. Its 50-day average sinks below its 200-day.",
          rule: `The 50-day average crossed below the 200-day average in the last ${P.mcd} trading days.`,
          use: "Marks a damaged trend. The history may surprise you.",
        },
        {
          name: "50 above 200 SMA",
          kind: "Trend state",
          line: "A long-term uptrend is in place.",
          plain: "The 50-day average is above the 200-day average today.",
          example:
            "Any stock that has mostly risen over the past 6 to 12 months.",
          rule: "50-day simple moving average > 200-day simple moving average.",
          use: "A basic answer to the question 'is this stock in an uptrend?'",
        },
        {
          name: "Above 200 SMA",
          kind: "Trend state",
          line: "The price is above its long-term average.",
          plain: "The simplest and most common trend test there is.",
          example:
            "The 200-day average is $95 and the stock closes at $102. It's above.",
          rule: "Today's close > 200-day simple moving average.",
          use: "A quick first filter.",
        },
      ],
    },
    {
      group: "Weekly trend (Weinstein's stages)",
      note: "Based on weekly charts, from Stan Weinstein's classic trading book. 'Rising' means the average is higher than it was about a month ago.",
      items: [
        {
          name: "Stage 2 (above rising 30W)",
          kind: "Trend state",
          line: "Above a long-term average that's also going up.",
          plain:
            "Weinstein called this the 'advancing' stage, the one he liked to own.",
          example:
            "The 30-week average is $88, up from $85 a month ago, and the stock is at $96.",
          rule: "Price above the 30-week moving average, and the 30-week is higher than 4 weeks ago.",
          use: "A trend-health filter.",
        },
        {
          name: "10W & 30W Rising",
          kind: "Trend state",
          line: "A healthy uptrend on two timeframes at once.",
          plain:
            "Both the 10-week (about 2½ months) and the 30-week (about 7 months) averages are rising, and the faster one is on top.",
          example:
            "10-week at $104 (up from $99), 30-week at $96 (up from $93).",
          rule: "10-week average above the 30-week, and both higher than 4 weeks ago.",
          use: "A stricter version of Stage 2 for smooth, orderly uptrends.",
        },
        {
          name: "30W Just Turned Up",
          kind: "Event",
          line: "A long-term average that just started rising again.",
          plain:
            "After moving sideways or down, the 30-week average has just turned up for the first time. That can mean a new uptrend is starting.",
          example:
            "A stock goes sideways for six months, its 30-week average flattens out, then ticks up.",
          rule: `The 30-week average turned higher than its level 4 weeks earlier, in the last ${P.mcd} trading days.`,
          use: "Early notice. Wait for the price to break above its sideways range.",
        },
        {
          name: "Stage 4 (below falling 30W)",
          kind: "Risk",
          bear: true,
          line: "Below a long-term average that's going down.",
          plain: "Weinstein's 'declining' stage, the one he said to avoid.",
          example:
            "The 30-week average is $70, down from $74, and the stock is at $62.",
          rule: "Price below the 30-week average, and the 30-week is lower than 4 weeks ago.",
          use: "A warning list.",
        },
      ],
    },
    {
      group: "Highs and lows",
      note: "Compares today's price with the highest and lowest prices of the past year.",
      items: [
        {
          name: "New 52W Highs",
          kind: "Event",
          line: "Trading higher than at any point in the past year.",
          plain:
            "A sign of leadership. Buyers are willing to pay more than ever before.",
          example: "The highest price all year was $150. Today it hit $152.",
          rule: `Made a new 52-week high in the last ${P.hl} trading days.`,
          use: "Shows which stocks are leading.",
        },
        {
          name: "New 52W Highs on Volume",
          kind: "Event",
          line: "A new high, with far more shares trading hands than usual.",
          plain:
            "Heavy trading on a breakout is read as stronger conviction behind the move.",
          example:
            "It normally trades 2 million shares a day and hit a new high on 3.5 million.",
          rule: `New 52-week high in the last ${P.hl} days, on a day with at least 1.5× the 50-day average volume.`,
          use: "Check its history to see if the volume really mattered.",
        },
        {
          name: "New 52W Lows",
          kind: "Event",
          bear: true,
          line: "Trading lower than at any point in the past year.",
          plain:
            "A sign of weakness. No buyer has been willing to step in at higher prices.",
          example: "The lowest price all year was $40. Today it hit $38.",
          rule: `Made a new 52-week low in the last ${P.hl} trading days.`,
          use: "Signals weakness.",
        },
      ],
    },
    {
      group: "Everything lined up",
      note: "Every average, from fastest to slowest, stacked in order.",
      items: [
        {
          name: "Bull MA Stack",
          kind: "Trend state",
          line: "Every timeframe agrees the stock is going up.",
          plain:
            "Price is above the short averages, which are above the medium ones, which are above the long one.",
          example:
            "Price $120 > 8-day $118 > 21-day $114 > 50-day $108 > 200-day $95.",
          rule: "Price > 8-day EMA > 21-day EMA > 50-day SMA > 200-day SMA.",
          use: "The cleanest-looking uptrends.",
        },
        {
          name: "Bear MA Stack",
          kind: "Risk",
          bear: true,
          line: "Every timeframe agrees the stock is going down.",
          plain: "The perfect upside-down version of the bull stack.",
          example:
            "Price $60 < 8-day $62 < 21-day $65 < 50-day $70 < 200-day $82.",
          rule: "Price < 8-day EMA < 21-day EMA < 50-day SMA < 200-day SMA.",
          use: "A warning list: the most consistent downtrends.",
        },
      ],
    },
  ];
  const COLUMNS = [
    [
      "6 months",
      "A tiny price chart of the last 6 months. Green means up over that time, red means down. The dashed line is the 50-day average.",
    ],
    [
      "Off 52W High",
      "How far the price is below its highest point of the past year. −10% means 10% below the peak.",
    ],
    [
      "RSI",
      "A 0–100 gauge of recent buying vs. selling. Above 70 means it ran up fast. Below 30–40 means it's been sold off.",
    ],
    [
      "Buy Score",
      "0–100 rank for Buy Candidates. A dash means the stock isn't in an uptrend, so it doesn't qualify.",
    ],
    [
      "Mom. Pullback",
      "The pullback score: 12-month return − 3-month return − 3 × 1-month return. Higher means a strong year with a recent dip.",
    ],
    ["12–1 Mom.", "The return from a year ago to a month ago."],
    [
      "Resid. Mom.",
      "How much the stock beat what the market alone would explain, adjusted for how bumpy it was. +2 or higher is strong and steady; −2 or lower is consistently weak.",
    ],
    [
      "8 / 21",
      "Short-term trend: Bull if the 8-day is above the 21-day, Bear if below, plus how many days since it flipped.",
    ],
    [
      "50 / 200",
      "Long-term trend: Bull if the 50-day is above the 200-day, Bear if below, plus days since the last cross.",
    ],
    [
      "30-week",
      "Weinstein stage: Stage 2 (above a rising 30-week), Stage 4 (below a falling one), or Flat.",
    ],
    [
      "vs 200-day",
      "Whether today's price is above or below its 200-day average.",
    ],
  ];
  return (
    '<details class="guide"><summary>Technical guide · Rules, examples and column definitions</summary><p>Legacy explanations. Examples are illustrative. Historical performance claims are unverified.</p>' +
    GUIDE.map(
      (g) =>
        "<h3>" +
        esc(g.group) +
        "</h3><p>" +
        esc(g.note) +
        "</p>" +
        g.items
          .map(
            (x) =>
              "<details><summary>" +
              esc(x.name) +
              "</summary>" +
              [x.line, x.plain, x.rule, x.example, x.use]
                .filter(Boolean)
                .map((s) => "<p>" + esc(s) + "</p>")
                .join("") +
              "</details>",
          )
          .join(""),
    ).join("") +
    COLUMNS.map(
      ([k, v]) => "<p><b>" + esc(k) + "</b> · " + esc(v) + "</p>",
    ).join("") +
    "</details>"
  );
}

const L = D.library;
const rate = (x) => (num(x) ? +(100 * x).toFixed(2) : null);
const trendWord = (x) => (x == null ? NA : x ? "Above" : "Below");
const chartLink = (t) =>
  '<a target="_blank" rel="noopener noreferrer" href="https://stockcharts.com/sc3/ui/?s=' +
  encodeURIComponent(t.replace("-", ".")) +
  '">Chart ↗</a>';
function sparkline(r) {
  const values = list(r?.px),
    ma = list(r?.ma);
  if (!values.length || !values.every(num)) return NA;
  const lines = [values];
  if (ma.length === values.length && ma.every(num)) lines.push(ma);
  const lo = Math.min(...lines.flat()),
    span = Math.max(...lines.flat()) - lo || 1;
  return (
    '<svg width="124" height="38" viewBox="0 0 124 38" role="img" aria-label="Sampled prices' +
    (lines.length === 2 ? ", dashed 50-day average" : "") +
    '">' +
    lines
      .map(
        (line, i) =>
          '<polyline fill="none" stroke-width="1.8" ' +
          (i ? 'stroke="#6d7992" stroke-dasharray="3 2"' : 'stroke="#087766"') +
          ' points="' +
          line
            .map((v, j) =>
              [
                1 + (122 * j) / (line.length - 1),
                36 - (34 * (v - lo)) / span,
              ].join(","),
            )
            .join(" ") +
          '"/>',
      )
      .join("") +
    "</svg>"
  );
}
function technicalTools() {
  const rows = Object.values(L.stocks).map((r) => ({
    ...r,
    sample: r.t,
    bull: trendWord(r.e),
    long: trendWord(r.m),
    above: trendWord(r.a200),
    link: r.t,
  }));
  const cols = {
    ...techCols,
    sample: "6M sample",
    sc: "Legacy Buy Score",
    off: "Off high %",
    r3: "3M %",
    mps: "Mom. pullback",
    mom: "12–1 %",
    rm: "Residual",
    rv: "Rel. volume",
    bull: "8 vs 21",
    ed: "Days",
    long: "50 vs 200",
    md: "Days",
    above: "vs 200d",
    link: "StockCharts",
  };
  const index = new Map(rows.map((r) => [r.t, r]));
  groups([
    [
      "All stocks",
      rows,
      cols,
      "Sampled prices · dashed 50-day average where available",
    ],
    ...D.screens.map((s) => [
      s.name,
      s.tickers.map((t) => index.get(t)).filter(Boolean),
      cols,
      L.descriptions.find((x) => x.name === s.name)?.desc || NA,
    ]),
  ]);
  $("body").insertAdjacentHTML("beforeend", originalGuide(L.params));
}
const fundMeasures = {
  Valuation: {
    mcap: "Cap USD",
    pe: "P/E",
    pb: "P/B",
    ps: "P/S",
    ev_ebitda: "EV/EBITDA",
    fcf_yield: "FCF yield %",
  },
  Profitability: {
    gross_m: "Gross margin %",
    op_m: "Op. margin %",
    net_m: "Net margin %",
    roe: "ROE %",
    roic: "ROIC %",
    cash_conv: "Cash conversion",
  },
  "Balance sheet": {
    netdebt_ebitda: "Net debt/EBITDA",
    int_cov: "Interest cover",
    cur_ratio: "Current ratio",
    debt_eq: "Debt/equity",
  },
  Growth: {
    rev_g1: "Revenue 1y %",
    rev_g3: "Revenue 3y CAGR %",
    eps_g1: "EPS 1y %",
    eps_g3: "EPS 3y CAGR %",
    op_m_chg: "Margin Δ pp",
    share_chg3: "Shares 3y %",
  },
};
function scaleFund(row) {
  const r = { ...row };
  for (const [k, label] of Object.entries(
    Object.assign({}, ...Object.values(fundMeasures)),
  ))
    if (label.endsWith("%") || label.endsWith("pp")) r[k] = rate(r[k]);
  return r;
}
function fundamentalTools() {
  const rows = Object.values(L.funds)
    .sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity))
    .map((r) => ({
      ...scaleFund(r),
      warnings: list(r.flags).join(" · ") || "None reported",
    }));
  const lead = {
    t: "Ticker",
    name: "Company",
    sector: "Sector",
    period: "Fiscal period",
    mcap: "Cap USD",
  };
  const scores = {
    Overall: "Overall",
    Quality: "Quality",
    Value: "Value",
    Strength: "Strength",
    Growth: "Growth",
  };
  const note =
    "Legacy producer metrics · Fiscal periods vary · Cache " +
    D.fetched +
    " · Filing times unverified";
  groups([
    [
      "Company scores",
      rows,
      {
        ...lead,
        pe: "P/E",
        ...scores,
        rank: "Rank",
        sector_rank: "Sector rank",
        warnings: "Flags",
      },
      note,
    ],
    ...Object.entries(fundMeasures).map(([name, cols]) => [
      name,
      rows,
      { ...lead, ...cols, ...scores },
      note,
    ]),
    [
      "Score coverage",
      rows,
      {
        ...lead,
        Value_cov: "Value",
        Quality_cov: "Quality",
        Strength_cov: "Strength",
        Growth_cov: "Growth",
      },
      "Reported metrics per pillar",
    ],
    [
      "Risk flags",
      rows.filter((r) => r.flags.length),
      { ...lead, warnings: "Flags" },
      note,
    ],
    [
      "Sector medians",
      [...L.sectors, { ...L.market, s: "Market" }].map(scaleFund),
      {
        s: "Sector",
        n: "Stocks",
        pe: "P/E",
        ev_ebitda: "EV/EBITDA",
        fcf_yield: "FCF yield %",
        op_m: "Op. margin %",
        roe: "ROE %",
        rev_g1: "Revenue 1y %",
      },
      note,
    ],
  ]);
  $("body").insertAdjacentHTML(
    "beforeend",
    "<p>Producer weights · " +
      Object.entries(L.weights)
        .map(([k, v]) => esc(k) + " " + fmt(rate(v)) + "%")
        .join(" · ") +
      "</p>",
  );
}
function annualDetails(t) {
  const f = L.funds[t],
    h = f.hist,
    keys = {
      revenue: "Revenue",
      opinc: "Operating income",
      netinc: "Net income",
      eps: "EPS",
      ocf: "Operating cash flow",
      capex: "Capex",
    };
  const dates = [...new Set(Object.values(h).flatMap(Object.keys))].sort();
  const peak = Math.max(1, ...Object.values(h.revenue).filter(num));
  const med = L.sectors.find((s) => s.s === f.sector);
  return (
    '<details class="guide"><summary>' +
    esc(t) +
    " · Annual filings, revenue trend and sector comparisons</summary><p>" +
    sparkline(L.stocks[t]) +
    " Sampled quotes · dashed 50-day average where available · " +
    chartLink(t) +
    '</p><p>Annual periods from the current issuer lookup. Reported USD, EPS per share. Filing dates and historical ticker continuity unverified. <a target="_blank" rel="noopener noreferrer" href="https://www.sec.gov/edgar/search/#/q=' +
    encodeURIComponent(f.name) +
    '">Search EDGAR ↗</a></p>' +
    (dates.length
      ? '<div class="scroll" tabindex="0"><table><caption>Annual period ends</caption><thead><tr><th>Period</th>' +
        Object.values(keys)
          .map((k) => "<th>" + k + "</th>")
          .join("") +
        "</tr></thead><tbody>" +
        dates
          .map(
            (day) =>
              "<tr><th>" +
              esc(day) +
              "</th>" +
              Object.keys(keys)
                .map(
                  (k) =>
                    "<td>" +
                    fmt(h[k][day]) +
                    (k === "revenue" && num(h[k][day])
                      ? '<div class="meter"><div style="width:' +
                        Math.max(0, (h[k][day] / peak) * 100) +
                        '%"></div></div>'
                      : "") +
                    "</td>",
                )
                .join("") +
              "</tr>",
          )
          .join("") +
        "</tbody></table></div>"
      : NA) +
    "<p>Company / sector median</p>" +
    Object.entries(Object.assign({}, ...Object.values(fundMeasures)))
      .map(
        ([k, label]) =>
          "<p>" +
          esc(label) +
          " · " +
          fmt(scaleFund(f)[k]) +
          (med && k in med ? " / " + fmt(scaleFund(med)[k]) : "") +
          "</p>",
      )
      .join("") +
    "</details>"
  );
}
function etfTools() {
  const rows = L.etfs.map((r) => ({
    ...r,
    sample: r.t,
    above: trendWord(r.a200),
    cross: trendWord(r.m),
    month: trendWord(r.ten),
    link: r.t,
  }));
  const cols = {
    t: "ETF",
    n: "Name",
    sample: "6M sample",
    c: "Close",
    r1: "1M %",
    r3: "3M %",
    r12: "12M %",
    rk: "Rank",
    sc: "Score",
    above: "vs 200d",
    cross: "50 vs 200",
    month: "vs 10M",
    link: "StockCharts",
  };
  return ["All ETFs", "Asset class", "Sector"].map((name, i) => [
    i === 2 ? "Sector trends" : name,
    rows.filter((r) => !i || r.g === name),
    cols,
    "10-month trend uses month-end closes. Sampled prices, unverified adjustments.",
  ]);
}
function rotationSummary() {
  return (
    '<article class="panel"><h2>Month-end rotation · ' +
    esc(L.rotation.month) +
    "</h2><p>" +
    list(L.rotation.picks)
      .map(
        (p) =>
          esc(p.t) +
          " · " +
          esc(p.n) +
          " " +
          pct(p.sc) +
          " · " +
          trendWord(p.ten) +
          " 10M",
      )
      .join("　") +
    "</p><p>" +
    L.etfs.filter((r) => r.ten).length +
    " of " +
    L.etfs.length +
    " ETFs above the 10-month average. Current ranks may differ from month-end selections.</p></article>"
  );
}
function watchTools() {
  const rows = L.lists;
  const market = L.regime;
  const meta = L.insider;
  $("body").innerHTML =
    '<article class="panel"><h2>Published research lists</h2><p>SPY · ' +
    esc(market.asof) +
    " · " +
    trendWord(market.a200) +
    " 200-day · " +
    trendWord(market.ten) +
    " 10-month · 12M " +
    pct(market.r12) +
    "</p>" +
    "<p>Watch · Quality ≥60, Stage 2 or established uptrend, at most one flag, no loss flag. Risk · Quality below 40 in Stage 4. Separate producer scores. Reconstructed watch entries remain under Top Opportunities.</p>" +
    "<p>" +
    stamp(7) +
    " · " +
    esc(L.rule) +
    " · " +
    fmt(meta.window) +
    " days · Minimum reported USD " +
    fmt(meta.min_value) +
    " · Raw feed unavailable.</p>" +
    '<div class="tools"><label>List <select id="listName">' +
    ["watch", "risk", "sugg"]
      .map(
        (k, i) =>
          '<option value="' +
          k +
          '">' +
          ["Watchlist", "Risk list", "Insider buying"][i] +
          " · " +
          (k === "sugg" && !D.insider.complete
            ? NA
            : rows[k].length + " of " + esc(L.controls[k])) +
          "</option>",
      )
      .join("") +
    "</select></label>" +
    '<label>Sector <select id="listSector"><option value="">All sectors</option>' +
    [
      ...new Set(
        Object.values(rows)
          .flat()
          .map((r) => r.sector),
      ),
    ]
      .sort()
      .map((s) => "<option>" + esc(s) + "</option>")
      .join("") +
    '</select></label><input type="search" id="findList" aria-label="Find company" placeholder="Company or ticker"></div><p id="matches" role="status"></p></article><div class="models" id="listCards"></div>';
  function draw() {
    const key = $("listName").value,
      sector = $("listSector").value,
      q = $("findList").value.toLowerCase();
    const found = rows[key].filter(
      (r) =>
        (!sector || sector === r.sector) &&
        (r.t + " " + r.name).toLowerCase().includes(q),
    );
    $("matches").textContent =
      key === "sugg" && !D.insider.complete
        ? "Insider update unavailable"
        : found.length +
          " shown · " +
          (rows[key].length < L.controls[key]
            ? "Partial export"
            : "Published list");
    $("listCards").innerHTML = found
      .map(
        (r) =>
          '<article class="panel"><h2><a href="' +
          symbolRoute(r.t) +
          '">' +
          esc(r.t) +
          " · " +
          esc(r.name) +
          "</a></h2>" +
          "<p>" +
          esc(r.sector) +
          " · " +
          money(r.close) +
          " · " +
          esc(r.stage) +
          (r.score != null ? " · List score " + fmt(r.score) : "") +
          "</p>" +
          sparkline(L.stocks[r.t]) +
          " " +
          chartLink(r.t) +
          "<p>RSI " +
          fmt(r.rsi) +
          " · Off high " +
          pct(r.off) +
          " · P/E " +
          fmt(r.pe) +
          " · Residual percentile " +
          fmt(r.rmp) +
          "</p>" +
          "<p>Quality " +
          fmt(r.Q) +
          " · Strength " +
          fmt(r.S) +
          " · Growth " +
          fmt(r.G) +
          " · Value " +
          fmt(r.V) +
          "</p>" +
          "<p>" +
          list(r.reasons || r.good)
            .map(esc)
            .join(" · ") +
          "</p>" +
          (list(r.cautions).length
            ? '<p class="warning">' + r.cautions.map(esc).join(" · ") + "</p>"
            : "") +
          (key === "sugg"
            ? "<p>" +
              fmt(r.insiders) +
              " insiders · USD " +
              fmt(r.total) +
              " · Last filed " +
              esc(r.last_filed) +
              "</p>" +
              list(r.buys)
                .map(
                  (b) =>
                    "<p>" +
                    esc(b.date) +
                    " · " +
                    esc(b.owner) +
                    " · " +
                    esc(b.title) +
                    " · USD " +
                    fmt(b.value) +
                    " at " +
                    money(b.price) +
                    "</p>",
                )
                .join("") +
              (Number.isInteger(r.cik)
                ? '<a href="https://www.sec.gov/edgar/browse/?CIK=' +
                  r.cik +
                  '" rel="noopener noreferrer" target="_blank">SEC filings ↗</a>'
                : "")
            : "") +
          "</article>",
      )
      .join("");
  }
  $("listName").onchange =
    $("listSector").onchange =
    $("findList").oninput =
      draw;
  draw();
}

function originalPages(i) {
  const pages = {
    1: "index",
    2: "index",
    3: "fundamentals",
    4: "index",
    7: "watchlist",
    8: "weekly",
    9: "watchlist",
  };
  if (!pages[i]) return;
  const extra =
    i === 7
      ? "<p>Original tracker windows · 63 and 126 sessions. RSP is the equal-weight benchmark and SPY the market reference. In-progress returns and incomplete baskets are withheld.</p>"
      : "";
  $("body").insertAdjacentHTML(
    "beforeend",
    extra +
      '<p class="muted"><a href="https://717williamc.github.io/sp500-dashboard/' +
      pages[i] +
      '.html" target="_blank" rel="noopener noreferrer">Open original producer page ↗</a> · May reflect a different date. Legacy retrospective results are unvalidated, with potential gaps and survivorship bias.</p>',
  );
}

// Producer rank stays fixed when a sector or minimum score is selected.
function candidateCards(rows) {
  const published = new Map(rows.map((r) => [r.t, r]));
  return (
    '<details class="guide"><summary>Original Buy Candidates · Published order</summary><p>Sampled prices and 50-day average where available. Percentiles are the two legacy components.</p><div class="models">' +
    publishedOrder
      .map((t, i) => {
        const r = published.get(t);
        if (!r) return "";
        return (
          '<article class="panel"><h2>#' +
          (i + 1) +
          ' <a href="' +
          symbolRoute(t) +
          '">' +
          esc(t) +
          "</a> · " +
          fmt(r.sc) +
          "</h2><p>" +
          esc(r.n) +
          " · " +
          esc(r.s) +
          "</p>" +
          sparkline(L.stocks[t]) +
          meter("Momentum", r.mp) +
          meter("Pullback", r.pp) +
          "<p>12–1 " +
          pct(r.mom) +
          " · RSI " +
          fmt(r.rsi) +
          " · Off high " +
          pct(r.off) +
          "</p>" +
          chartLink(t) +
          "</article>"
        );
      })
      .join("") +
    "</div></details>"
  );
}
