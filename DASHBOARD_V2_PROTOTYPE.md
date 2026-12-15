# Dashboard V2 · independent review build

Branch `quant-dashboard-v2` from `f31a9a4`. The accounting patch is isolated in `b2af68e`. The dashboard has no dependency on the portfolio engine, historical recovery sample, production scripts or deployment pipeline.

[Desktop screenshot](dashboard_v2/screenshots/1440.png) · [Mobile screenshot](dashboard_v2/screenshots/390.png)

## Run locally

From the repository root with Python 3.12, build and serve the generated directory only.

```sh
python -B dashboard_v2/build.py
python -m http.server 8000 --bind 127.0.0.1 --directory dashboard_v2/dist
```

Visit [Market Overview](http://127.0.0.1:8000/#overview). Stop the local server with Ctrl+C. The generated HTML embeds the CSS, JavaScript and data. Building needs only the Python standard library. No external scripts, fonts, runtime fetches or credentials. The ignored dist directory is disposable. Never copy it to the production site.

## Review path

- **Market Overview** — choose SPY, QQQ, IWM or TLT and switch the price window. The source exports 63 alternate closes over 126 sessions ending one session before the latest close. The chart appends the current close and uses offsets of 21, 63 or 125 sessions. A gap suppresses the affected plot. The cards use the published 21-session change. These are instrument quotes with no strategy benchmark. Breadth uses published percentages and the producer's denominator, which can include missing marks. The weekly briefing is generated commentary and has no independent verification.
- **Top Opportunities** — switch between all published legacy scores, the watchlist and insider screen. The legacy score uses a trend filter and equally weighted momentum and pullback percentiles. Displayed ties favor the published Buy Candidates order where available. Watch scores are separate. Only 40 of 69 watchlist qualifiers appear in the saved export.
- **Technical Screens** — choose published memberships, filter rows, sort columns and open a ticker. **Fundamental Research** shows fiscal periods, valuation and legacy scores. The dialog looks up the same symbol in separate snapshots. No historical identity or point-in-time join is implied. Contributions, historical ranks and reliable earnings dates are unavailable.
- **Sector Rotation** — compare descriptive ETF changes and published ranks or switch to stock breadth. Session horizons are trading days. No strategy costs or performance inference.
- **Strategy Models** — six proposals only. Earnings Acceleration lacks the required timestamped estimates. The others are experimental. No new signal code, optimized parameters or model outcomes.
- **Backtesting Lab** — legacy technical event study only. See sp500_backtest.py prepare/evaluate logic around lines 405–455. Gross 63-session returns from next close use complete observations. The baseline pools eligible member-days across dates. No matched SPY inference, net simulation or independent observations assumption. Read the displayed period and limitations before comparing rows. Other archived performance panels are intentionally withheld.
- **Live Track Record** — historical snapshots of forward selections, with reported insider purchases. No inferred execution or maturity. No live polling, tracker writes or new cohort creation.

## Read-only adapter contract

[build.py](dashboard_v2/build.py) reads a projected `dashboard.snapshot.v1` fixture plus root `track_record.json` and version 2 `backtest_summary.json` at build time. The latter two are read independently. Production inputs are never written. The Pages snapshots were retrieved 2026-12-15 UTC with read-only HTTPS GETs from [the existing site](https://717williamc.github.io/sp500-dashboard/). Original HTML SHA-256 digests are keyed by page stem in snapshot.json. The adapter decodes the literal JSON after `const D = ` and retains selected fields. It never executes downloaded JavaScript.

| Input | Snapshot observation |
|---|---|
| index.html | 2026-12-14 · 503 equities, 25 ETFs, screens, sectors and breadth |
| fundamentals.html | 2026-12-14 · 503 rows, cache fetched 2026-12-12 |
| weekly.html | Week ending 2026-12-11 · latest summary only |
| watchlist.html | 2026-12-14 · watchlist and insider selections |
| track_record.json | Latest recorded cohort 2026-12-10 |
| backtest_summary.json | 2009-12-31 through 2026-12-10 |

To preview another saved Pages directory containing the four HTML files, run `python -B dashboard_v2/build.py --pages /path/to/saved-pages`. An explicit additional `--save` replaces the prototype fixture only. Review provenance, coverage tests and screenshots before refreshing it. Ordinary builds never refresh inputs. The adapter depends on the existing HTML assignment convention. Missing pages and absent collections produce unavailable states. Unsupported fixture versions and nonfinite JSON fail the build. Unknown study versions hide study results. This is a narrow projection, without exhaustive validation of malformed vendor fields.

Data status compares source dates to the browser's UTC date on load. The conservative display tolerances are four calendar days for daily exports, ten for weekly reports and SEC retrieval, forty for monthly cohorts and event study end dates. These are age heuristics, without holiday or job-run knowledge. A recent date cannot certify completeness. The browser flags missing, incomplete, undated, stale and future inputs. Rebuild after any input change. Accessibility includes semantic controls, text values, SVG descriptions, keyboard navigation, sortable table headers and horizontally scrollable table regions. Manual assistive technology review remains open.

## Accounting correction

Previously an unfunded positive instruction could enter the solver and assign returned shares and cash before being declared cancelled. The new solver guard test failed on the starting revision. Ordinary zero-capital examples often returned zero balances anyway. No measured loss is asserted. The engine now checks validated liquid marks and cash after independent events and before solver entry. A control simulation without the cancelled instruction matches both gross and net ledgers at both auctions. In the gross example five shares split to ten and $50 cash earns $5 before a $10 payment settles. The cancelled switch leaves ten shares and $65 cash. No fee, turnover or trade is introduced.

## Verification

Executed on Python 3.12.14 with the existing pinned test environment. Browser tests used Node 24.22.3, Playwright 1.62.1 available to Node and Chromium 156.0.8078.79. For a separate test environment make Playwright available to Node and set CHROMIUM to your Chromium executable if outside /usr/bin/chromium. Browser tooling is optional for building.

```sh
python -m unittest tests.test_phase2_review tests.test_portfolio
python -B -m unittest dashboard_v2.test_build
python -B -m unittest discover -v
sha256sum -c tests/baseline.sha256
python -B dashboard_v2/build.py
sha256sum dashboard_v2/dist/index.html > ../work/v2.hash
python -B dashboard_v2/build.py
sha256sum -c ../work/v2.hash
node dashboard_v2/smoke.cjs
```

The checksum log used an existing scratch directory outside the repository. Substitute any writable temporary path. All 51 focused accounting tests, 5 adapter tests and 101 total Python tests passed. Nine frozen baseline hashes matched. The existing pandas FutureWarning in sp500_screener.py line 266 remains. Two builds matched SHA-256 `a9b53a93686700abc0b249b5f37a00d2220a42d71a7bf655336b96e7434103b2`.

Direct file navigation was blocked by the managed browser. The final test loads the built HTML into an offline Chromium document, checks all eight routes at 1440, 390 and 320 pixels, checks page width, navigation, tabs, filtering, sorting, dialogs, warnings, stale and missing fixture behavior and captures screenshots. All three widths passed. A separate loopback server check returned bytes identical to the build via curl and cmp. The server was stopped afterward. No public preview, production workflow, real-data simulation or historical strategy evaluation was run.

**Review gate** — local prototype only. Historical integration, Phase 3, optimization, deployment and merging remain blocked. Roll back the UI independently by removing this document and dashboard_v2 on the development branch.
