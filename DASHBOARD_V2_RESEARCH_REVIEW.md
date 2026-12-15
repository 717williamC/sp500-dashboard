# Dashboard V2 research review

**Review boundary** — isolated UI and adapters on `quant-dashboard-v2` from `573be04`. This supersedes the earlier dialog and V1 adapter descriptions in [the prototype notes](DASHBOARD_V2_PROTOTYPE.md). No pipeline, strategy, tracker, research archive or deployment changes.

[Desktop comparison](dashboard_v2/screenshots/compare-1440.png) · [Mobile comparison](dashboard_v2/screenshots/compare-390.png) · [Desktop overview](dashboard_v2/screenshots/1440.png) · [Mobile overview](dashboard_v2/screenshots/390.png)

## Local review

From the repository root with Python 3.12, run

```sh
python -B dashboard_v2/build.py
python -m http.server 8000 --bind 127.0.0.1 --directory dashboard_v2/dist
```

Open [Market Overview](http://127.0.0.1:8000/#overview), [Top Opportunities](http://127.0.0.1:8000/#opportunities), [MPC](http://127.0.0.1:8000/#company/MPC) or [MPC alongside CVX](http://127.0.0.1:8000/#company/MPC/CVX). Stop the loopback server with Ctrl+C. The default build reads local files only. The generated directory is ignored by Git.

## What to inspect

1. Filter the legacy list by Energy and minimum score 92. Select a ticker, use Open to switch names or Compare to show two columns. The column headings link to individual profiles. The filter values persist during navigation within the page. Metric definition buttons work by keyboard or pointer. The eight primary routes remain available.
2. Compare the two independently rounded percentiles and the published score. The original rule in sp500_screener.py lines 247–260 requires close above SMA200 and SMA50 above SMA200. The return is close[t−21] / close[t−252] − 1. Rank that return and RSI(14) separately across available observations with average ties divided by valid count. Score = 100 × (0.5 × momentum rank fraction + 0.5 × (1 − RSI rank fraction)). The producer ranks before filtering. The UI displays the producer's score, never a reconstruction from rounded inputs. Of 503 rows, 220 have scores. Fundamental characteristics do not enter this ordering.
3. Company research uses exact ticker lookup across separately dated current snapshots. A match cannot establish historical identity. Fiscal period, SEC retrieval date and technical date have distinct meanings. Intraday timestamps, verified publication cutoffs, exact current moving-average levels and historical ranks are unavailable. The page uses published moving-average comparisons. No reported flags does not imply low risk.
4. Market conditions show SPY trend, available 200-day readings and sector participation. Published breadth uses 503 rows even though only 500 have a 200-day reading. Relative strength here is a descriptive 21-session ETF return minus SPY return in percentage points using rounded changes. Ties can reflect rounding. The 21-session change in breadth required to identify recovery is missing. No regime classification or allocation follows.
5. The Lab shows 42 legacy signals. Legacy pooled difference is the gross signal mean minus the unconditional eligible stock-day mean across the sample, without matching dates. The window is 63 sessions after next-close entry. Overlap, unavailable exits and survivorship bias limit interpretation. No investable portfolio or net return is implied.
6. The record contains four picks on 2026-12-10. The watchlist tracker reported 2 of 63 and 2 of 126 sessions as of 2026-12-14. These are pending states at capture. The adapter requires a unique date and ordered-pick match and explicit incomplete status within bounds. Other states show unverified. The producer permits forward-filled prices and dropping missing legs. Entry, joint exit coverage and benchmark results lack independent verification. No interim or completed return is imported or inferred.

## Watchlist reconciliation

The original producer limits watchlist.html to MAX_LIST = 40. The reported count is 69. No full producer list was present. The published view stays at 40. The separate reconstructed view and [local JSON export](http://127.0.0.1:8000/watchlist.json) show 69 matches with row-level origin. All 40 published tickers and watch scores match in order. The remaining 29 are reconstructed only. Agreement on the count and prefix cannot independently verify their identities.

The adapter replicates watchlist.py for the captured rules only. Quality must reach 60, with Stage 2 or the legacy uptrend, at most one flag and no Losing money flag. The residual cutoff is disabled. Watch score is the rounded mean of available Quality, Strength, Overall and trend (100 for both conditions, otherwise 75). The implementation checks matching snapshot dates, ticker sets, universe size, rules, reported count and published prefix. Failure withholds the reconstruction. This is a local projection with no write to live exports.

## Provenance and limitations

[Reference manifest](dashboard_v2/provenance.json) · [Current local manifest](http://127.0.0.1:8000/provenance.json)

Data status includes SHA-256, source date or period, coverage count and schema for four saved HTML files, two repository JSON files and the versioned projection. The original Pages files were retrieved 2026-12-15 UTC. Their hashes and the original V1 projection matched before extracting additional fields. HTML digests are retained evidence. The offline build has no raw HTML to reverify. The build hashes the root JSON files and projection directly. Schema labels describe local adapters where sources have no declared version. The committed manifest describes this review build. Regeneration with other inputs writes only dist by default. The snapshot date in the manifest is the technical date. Individual source dates are shown separately. Freshness reflects UTC day thresholds inherited from the prototype, without holiday or publication guarantees.

## Verification

Executed with Python 3.12.14, existing test environment, Node 24.22.3, Playwright 1.62.1 and Chromium 156. The smoke test expects Playwright on Node's module path and uses /usr/bin/chromium or CHROMIUM. The checksum command used an existing scratch directory.

```sh
python -B -m unittest dashboard_v2.test_build
python -B -m unittest discover -v
sha256sum -c tests/baseline.sha256
python -B dashboard_v2/build.py
sha256sum dashboard_v2/dist/{index.html,watchlist.json,provenance.json} > ../work/research.sha256
python -B dashboard_v2/build.py
sha256sum -c ../work/research.sha256
node dashboard_v2/smoke.cjs
```

- 9 adapter tests and 105 total Python tests passed. All nine baseline hashes matched. Existing pandas FutureWarning at sp500_screener.py line 266 remains.
- Offline Chromium passed all eight sections at 1440, 390 and 320 pixels, including company navigation, comparison, definition dialog, sector and score filters, watchlist evidence, pending status and overflow checks. A modified 390-pixel fixture exercised stale fundamentals and missing technical data. Manual screen-reader and physical-device testing remain open.
- Two builds produced byte-identical HTML and both JSON exports. Each response from the loopback server matched its generated file using curl and cmp. The server was stopped.

Ready for independent visual and functional review only. No strategy optimization, historical integration, public preview, workflow execution or deployment.
