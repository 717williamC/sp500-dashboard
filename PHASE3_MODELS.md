# Phase 3 • Experimental discovery • sampled-v1

The frozen 2026-12-14 cross-section has 503 common ticker records. These are exploratory rankings, with no observed forward outcomes, investment recommendations or validation of predictive power. The ranking experiment uses neither the recovery archive nor backtest results. No strategy parameter was selected against returns. Changing a formula, universe rule or calendar convention requires a new version. The Phase 2 strategy interfaces and original scores remain intact.

## Inventory and novelty

Inventory by underlying calculation (screen flags, thresholds and repeated displays grouped together) from sp500_screener.py, sp500_backtest.py, the fundamental and weekly generators, their backtests and research modules.

* Price and flow include OHLC, volume, daily change, RSI14, volume relative to 50 sessions, 52-week extremes and distance, proximity within 5%, 20% drawdowns, first crossings and high-volume breakouts at 1.5×. Trend includes SMA50/200, price relative to each, reclaim/loss, golden/death crosses and elapsed time, EMA8/21 direction and crosses above/below 200, pullbacks, bull/bear stacks and RSI below 40 in uptrends. Weekly rules include 10/30-week averages, four-week slope, turn timing, Stage 2, Stage 4 and transitions.
* Return families include 1/3/12-month returns, 12–1 momentum, percentiles and quintiles. Legacy Buy Score equally blends momentum percentile and inverse RSI percentile with uptrend eligibility (price and SMA50 above SMA200), top 25 and threshold 70 screens. MPS uses 12m − 3m − 3 × 1m, with raw, Stage 2 or trend-filtered and ranked variants. Existing market and Fama–French residuals use monthly regression variants including 36 months, market excess, SMB, HML, RF and standardized 11-month residual accumulation skipping the latest month. Phase 1 already includes daily volatility scaling, 252-session close drawdown and monthly residual calculations.
* Breadth, sector aggregates and relative leadership, ETF 1/3/12-month returns, mean 3/6/12 momentum, completed-month top three with 10-month trend/cash rules, 200-day exposure, weekly ETF price scores, ranks and changes, top-quartile breadth and macro/style ratios provide context. Watchlist intersections, counts, risk lists and Form 4 purchase screens ($50k, 60 days) are separate observations.
* Fundamental value includes earnings and FCF yields, EBITDA/EV, inverse sales and book multiples, P/E and EV/EBITDA. Quality includes ROIC, ROE, operating and gross margins, cash conversion and margin stability. Strength includes interest coverage, inverse net debt/EBITDA, current ratio and inverse debt/equity. Growth includes one- and three-year revenue and net-income growth (check EPS labels), margin change and dilution. Existing sector rankings, financial exceptions, missing-component neutral scores, coverage and equal/calibrated Overall scores remain separate. Flags include losses, margin declines over 3 points, net debt above 4× EBITDA, interest coverage below 3×, conversion below 0.7, negative FCF, revenue contraction over 5% and dilution over 10%.
* **Reused concepts** include momentum, drawdown, ETF leadership, both yields, operating margin and leverage. Volatility scaling, reversal and residuals have earlier relatives. **New constructions** include held-out sampled residual windows, stock/sector wealth ratios, adjacent-window acceleration, positive-interval frequency, dispersion contraction, signed log volume and second differences of annual revenue growth. These distinctions concern formulas only. Statistical independence does not follow.

## Evidence and computation

The saved Pages capture from December 15 UTC is checked against snapshot.v2 provenance for index, fundamentals, weekly and watchlist and the frozen projection. Only index and fundamentals supply model features. The HTML includes sampled prices and fiscal series omitted by the reduced adapter. Require matching ticker sets, sectors and closes within $0.00505 absolute for display rounding. This verifies correspondence to published bytes. Security identity over time, revisions, adjustment basis and original source accuracy remain unverified. The [report](dashboard_v2/experimental.json) contains hashes, raw observations, ranks, coverage, scores, lists and pair diagnostics. The offline build pins this report to the frozen inputs and withholds it for separate producer exports.

Let t be the published session. The producer's alternate samples are expected at t−125, t−123, …, t−1. No independent dates accompany individual points. Producer forward fills, including ETF fills up to five sessions, may survive. Reject paths missing any of 63 finite positive observations or showing any equal neighbors (55 stocks excluded). This may also exclude genuine flat prices. No daily interpolation. All path measures below are **sampled proxies** pending dated daily total-return series. Let y be the 62 successive log changes and s the sample standard deviation. Use σ = √126 s(y). Require denominators for volatility scaling and residual dispersion above 1e−10.

|Feature|Raw definition, higher receives more points|Available|
|---|---|---:|
|momentum|Published 12–1 close ratio t−21 over t−252 minus one|500|
|severity|Negative published fractional distance from rolling intraday high (252 sessions, minimum 200)|500|
|volume|sign(daily change) × ln(1 + nonnegative volume/50-session mean)|503|
|rotation|Mapped sector ETF 63-session simple return repeated by stock|503|
|relative|(1 + stock 63-session return)/(1 + rotation) − 1|502|
|stability|−σ|448|
|adjusted|momentum/σ, intentionally different horizons|446|
|consistency|fraction of y strictly positive|448|
|acceleration|sum last 10 y minus sum preceding 10|448|
|compression|1 − s(last 10)/s(preceding 30)|448|
|residual|sum errors 42–52 divided by training dispersion × √11 (entire product in denominator)|448|
|reversal|negative sum errors 53–62 divided by (training dispersion × √10)|448|
|earnings|signed annual net income / positive snapshot market cap|458|
|cashflow|(operating cash flow − reported nonnegative capex) / positive cap|349|
|profitability|operating income / positive revenue|351|
|strength|negative published nonnegative debt/equity, period required|389|
|growth|z/y − y/x for three consecutive positive annual revenues x,y,z oldest first, gaps 330–400 days|490|

Residuals use OLS with intercept against corresponding SPY log changes, fit on intervals 1–41 only, design condition number below 1e8, 39 residual degrees of freedom. Freeze coefficients for both subsequent windows. SPY must pass the same path checks. This short market model leaves industry and style exposures. Sector mapping in research/discovery.py covers XLK, XLF, XLV, XLE, XLI, XLY, XLP, XLU, XLB, XLRE and XLC. Larger sectors contribute more rows to rotation percentiles.

Annual inputs use the latest revenue fiscal end through t within 550 calendar days and same-end amounts. Fiscal end cannot establish publication time. Strength uses the published ratio without an independent balance sheet age check. Exclude financials from cashflow, profitability and strength. These are narrow accounting measures, not the producer composites. Missing capex stays missing. No historical reconstruction from today's statements.

## Fixed hypotheses

For each feature independently rank all finite observations globally before gates. Points = 100 × (ascending average rank − 1)/(n − 1), requiring n ≥ 2. A constant column scores 50. No clipping, neutral imputation or reweighting. Require every component and any gate. Sum points × listed percentage / 100. Sort descending then ticker ascending. Sector filters preserve global ranks. Legacy uses published sc (220 available), so alphabetical ties may differ from publisher ordering. Scores are relative positions, without probability calibration.

|Model|Components in percent|Economic hypothesis|Eligible|First three|Shared with legacy top 25|
|---|---|---|---:|---|---:|
|Quality Momentum|residual 40, profitability 30, adjusted 20, strength 10|Operating profitability and modest leverage may support persistent gains|284|EXR SPG EW|0|
|Momentum Pullback|momentum 40, reversal 35, adjusted 25|Temporary weakness within an established trend may reverse|184|MPC VLO PSX|16|
|Residual Momentum|residual 60, relative 25, consistency 15|Persistent gains beyond market and sector moves may reflect gradual information diffusion|448|RKT IDXX BRK-B|2|
|Contrarian Recovery|severity 40, profitability 30, strength 30|Profitable, less leveraged firms may survive a deep decline and rebound|48|WDC PLTR APP|0|
|Fundamental Value|earnings 25, cashflow 25, profitability 30, strength 20|Cash generation and profitability may help distinguish cheap firms from distressed firms|270|SNDK MU FSLR|0|
|Defensive Compounders|profitability 40, stability 30, strength 30|Stable prices and lower leverage may accompany durable operating returns|284|EXR SNA REG|0|
|Volatility Compression|compression 40, consistency 25, volume 20, acceleration 15|Narrowing dispersion with buying activity may precede directional moves|448|T EIX VRSN|1|
|Sector Rotation|rotation 40, relative 30, acceleration 15, growth 15|Industry leadership may persist among accelerating constituents|440|MRNA BIIB CASY|0|

Pullback requires positive momentum and close above SMA200. Recovery requires close above t−21 and above the last ten sampled closes' mean. That mean differs from a daily SMA20. Rotation ranks stocks within a global universe, without trading ETFs. These weights and windows define a separate specification from the illustrative master-plan models. Earnings Acceleration remains disabled pending timestamped estimates, revisions, surprises and release histories. Annual revenue acceleration cannot substitute for those inputs.

## Dependence audit

The eight 25-name lists cover 155 distinct stocks. For 136 factor pairs and 36 score pairs including legacy, rerank common available observations with average ties and compute Pearson correlation of those ranks (Spearman). Require three observations and nonconstant series. Compare top-25 intersections from each original eligible universe separately. Coverage differences, industry exclusions and gates can drive both statistics. Recovery selects 25 of only 48.

* Momentum and adjusted momentum correlate 0.955 (446), so Pullback double-counts a common exposure. Severity versus stability is −0.626 (446), severity versus relative −0.601 (500), acceleration versus residual −0.584 (448).
* Pullback and legacy are particularly redundant (0.776 across 177, 16 shared). Quality and Residual share seven (0.712 across 284). Quality and Defensive share nine (0.656 across 284). Quality versus legacy is 0.068 across 132 with no overlap.
* Agreement shows memberships without vote-weighting or a combined rank. Neither agreement nor dissimilarity establishes incremental return. Inspect sector clustering, missingness and tie boundaries before interpretation.

## Original prospective proposal (superseded)

**Do not execute the original capture instructions.** [Phase 3.1](PHASE3_FACTOR_REVIEW.md) replaces this interface and locks recording pending independent review.

For future independently verified close publications only, retain original files and release timestamps, build research.discovery.snapshot(tech, fund, etfs, asof, hashes) with freshly verified maps, then call research.prospective.record(path, report) before the next XNYS open. The caller must verify publication and input authenticity. The clock gate, code digest, source hash checks and selection checks cannot prove external availability. SQLite preserves full reports with wall time and digest, unique session/version, idempotent identical retries, conflict rejection and update/delete guards. Protect the database separately against administrative changes. No capture runs from the UI, no scheduled collection is enabled and no predictions were backfilled.

Freeze top 25 and each model's entire eligible set at capture. Use next session close entry and 21/63/126/252 XNYS sessions thereafter as approximate 1/3/6/12 months. Revalidate calendar coverage beyond 2030. compare_window requires independently verified total-return levels including distributions and conversions. Equal initial weights, buy and hold, mean endpoint ratio minus one, less each of SPY, RSP and equal-weight eligible returns on identical dates. Pending until maturity, unresolved for missing or nonpositive endpoints including unadjudicated delistings. Documented total losses require separate settlement handling. Never shrink baskets. These are gross cohort comparisons without execution costs or a funded portfolio.

Before inference, preregister capture cadence, data exclusions and an untouched evaluation period. Cluster by signal date and resample contiguous date blocks spanning at least the return horizon, accounting for serial dependence. Overlapping dates and shared securities reduce effective observations. Plan Holm adjustment across at least 8 × 4 × 3 = 96 comparisons and expand for additional variants. No significance tests or optimization were performed.

## Reproduction and inspection

From the repository root with requirements-test.txt, Node, Playwright and Chromium available, the following checks passed.

```sh
python -B -m unittest tests.test_discovery   # 8
python -B -m unittest discover -v           # 123 including the 8
sha256sum -c tests/baseline.sha256          # 9
python -B dashboard_v2/build.py
node dashboard_v2/smoke.cjs                 # 1440, 390, 320 pixels
python -m http.server 3000 --bind 127.0.0.1 --directory dashboard_v2/dist
```

The full suite emitted an existing pandas FutureWarning in sp500_screener.py. Browser checks cover model switching, filtering, details, dependence tables and company navigation. A test initially counted hidden dialog rows and was scoped to the visible table. Open /#opportunities. [Desktop](dashboard_v2/screenshots/discovery-1440.png) · [Mobile](dashboard_v2/screenshots/discovery-390.png).

Offline display needs only the committed report. Regeneration additionally requires the exact original four HTML files (not distributed with the report). The following produced identical bytes using the saved capture. Do not substitute newer live pages.

```sh
sha256sum dashboard_v2/experimental.json > ../work/phase3.sha256
python -B -m research.discovery ../work/pages
sha256sum -c ../work/phase3.sha256
```
