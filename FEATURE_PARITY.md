# IndexScope V2 feature preservation review

Reviewed against the December 14, 2026 producer bytes (four HTML files plus the pinned tracker), weekly.py, sp500_screener.py, fundamentals.py, watchlist.py, insiders.py and track.py. The frozen dashboard_v2 prototype and the original producers remain untouched. The operational renderer supplies the additional features. Open **Weekly Market Report** directly below Market Overview, or use #weekly.

## Weekly Market Report

V2 previously projected only the latest week and showed three summary lines on Overview. The operational weekly export already contained all 52 reports. The new tab uses the entire archive in producer order from December 19, 2025 through December 11, 2026. The browser test compares parsed weekly objects directly with the reviewed weekly.html. It exercises each week at three widths.

- Full brief, previous comparison date, weekly snapshot date and report selector. The historical label reflects the selected report. Source freshness is based on the latest completed week in the file, with the existing ten-calendar-day warning threshold. Historical selections are retrospective copies in this export. No claim of an immutable contemporaneous vintage.
- Five AI events and 13 cited links on December 11, generated December 13. The other 51 weeks have an explicit unavailable state. Only HTTPS links without embedded credentials are active. Titles, reporting and destinations are unverified. No web search, news generation or FRED download was used.
- 138 producer-supplied economic entries across 52 weeks. FRED data represents the producer's initial-release selection. The actual econ_for_week filter allows the day after trading week end. The April 2, 2026 report contains April 3 payroll and unemployment releases. Both retain their actual date and carry a post-close warning. Missing arrays and supplied empty arrays have distinct messages. Neither establishes complete coverage of government releases.
- Original stance and signal lines, including their explanations. Historical claims in this copied commentary have no independently verified benchmark, period, transaction costs or coverage. They are not platform recommendations. The new breadth panel gives numerator and denominator for sectors and stock/real-asset funds plus previous sector participation.
- US and international size/style grids with 1W, 1M, 3M and 12M controls, signed values, intensity and 200-day direction. Gainers and weakening lists preserve crossing explanations. Leaders and laggards show rank, 3M and 12M changes.
- All six supplied rate and risk gauges, including 10-year, 3-month, curve, VIX, dollar and crude with weekly units. Weekly sector picks show entrants and departures. Eight asset groups, 55 assets each week, signed return bars and all 2,860 weekly asset rows. Sortable return periods, momentum rank and changes, 200-day and 10-month trend crossings. Select Asset to regroup. Missing values have no inferred return.
- The scoped CSS and renderer adapt the local weekly.py template. Original producer navigation, theme switch and standalone app installation controls are not duplicated inside the V2 shell. Original-page links open the currently published source, which can differ from the archived date.

## Cross-page audit

|Original capability|Simplification found|Current operational route and limits|
|---|---|---|
|Technical screen membership, candidates, trend age, mini charts, guide|Short column list and missing illustrated rules|#technical restores 503 rows and 25 screens in producer order, sector filtering, 8/21 and 50/200 direction and age, stage, off-high, relative volume, pullback and residual fields, price/50-day samples, StockCharts links and expandable guide with examples. #opportunities → Legacy Buy Score includes the 25 original cards with sector and score filters. The producer's 12–1 field is labeled explicitly.|
|Company fundamentals and drill-down|Single score view and no annual history|#fundamentals adds valuation, profitability, balance sheet, growth, pillar coverage, 187 flagged companies and 11 sector medians plus market. Company pages and comparisons include the currently mapped issuer's annual figures, revenue bars, sector benchmarks, SEC search and sample charts. 497 companies have annual revenue data. December 12 SEC cache, price date December 14. No verified historical share-class sequence.|
|ETF and sector tools|Sector subset and four overview charts|#sectors retains daily ranking and sector breadth and adds all 25 ETFs, asset-class and sector trend tables, moving-average states and sampled charts. November 30 month-end XLE, XLV and XLP are labeled separately from weekly picks and current ranks.|
|Watch and risk lists|Basic watch table, no risk cards|#watchlist restores searchable sector-filtered lists with reasons, warnings, prices, component scores, trends, external charts and market context. Published 40/69 watch and 40/50 risk. The 29 reconstructed watch names remain separately labeled in Opportunities. No reconstructed risk tail.|
|Insider buying|Names and scores only|#watchlist → Insider buying restores four published suggestions and purchase details, owners, jobs, dates, values, prices, threshold, rule, filing links and cautions. A missing raw Form 4 feed prevents an independent completeness claim.|
|Recorded selections and tracker|Dates and pending states with limited methodology|#record preserves December 10 picks, dollar totals, counts, pending session progress and explains RSP and SPY. track.py shortens unfinished horizons and averages available endpoints. Its two-session interim figures are deliberately withheld. Neither 63 nor 126 sessions has matured.|
|Original backtest panels, timing and diagnostic tables|Restricted Lab|No new simulation or historical results were ported. Direct links to original producer pages preserve access to their historical material outside V2. The HTML does not activate the Lab or any prospective recording.|
|Eight experimental models|No change requested|Same descriptive-sampled-v1 inputs and byte-identical models.json. Candidate and model rankings remain distinct. No model or exposure changes.|

## Rehearsal and launch

The static release is a same-data presentation revision with a new build timestamp. Retain the previous version under its immutable ID. The reviewed state and source feed remain outside git. To repeat with the original private directories and new output paths, run from the development checkout with the test environment active.

~~~sh
cp -a ../work/v2state ../work/parity-state
python -B - <<'PY'
from operational.launch import Path, history, refresh, site, c
from operational.export import frozen_pins
root = Path('../work/parity-state')
old = history(root)[0]
review = Path('../work/v2feed.pins')
assert frozen_pins() == old['inputs'] == c.decode(review.read_bytes())
key = refresh(root, Path('../work/v2feed'), review, receipt=old['publication'])
assert history(root)[0]['artifacts']['models.json'] == old['artifacts']['models.json']
site(root, Path('../work/parity-site'))
PY
bash operational/prepare.sh ../work/parity-state ../work/parity-runner --pages
python -B -m unittest discover
node operational/smoke.cjs ../work/parity-site
node operational/parity.cjs ../work/parity-site ../work/v2feed
sha256sum -c tests/baseline.sha256
ruff check --no-cache operational
~~~

Verified 152 Python tests, nine baseline hashes, Ruff, both offline browser suites at 1440, 390 and 320 pixels, and an HTTP direct route check with navigation to all 25 legacy cards and back. Existing pandas FutureWarning at sp500_screener.py:266. Source equality checks cover data, not independently verified economic accuracy. Browser tests cover all weeks, missing news, late releases, malicious link suppression, table sorting/regrouping, four heatmap controls, company navigation and page width. Local staging reproduced the HTML. Pages workflow YAML and shell syntax checked. No live scheduled job or hosted deployment tested.

Root SHA-256 for this build is d7f7e339d02e06ed89f4a2ff49dc887a7199ff79564ae0e41c3023b5f55ab01d. With full weekly archives the root is about 3.3 MiB. Plan for the existing 850 MB packaging stop before a year of trading-day archives, sooner with repeated rebuilds. Do not erase history automatically.

Use the simplified standalone GitHub Pages path from V2_LAUNCH.md. The --pages runner stages operational/pages.yml.example in an isolated directory with no Worker dependencies. V2_ENABLED permits private package checks. DAILY_APPROVED is needed for scheduled updates and PUBLIC_PAGES_APPROVED plus a dedicated V2-only credential for publishing. Only the packaged HTML tree and .nojekyll belong in the separate Pages repository. Do not publish runner state, data exports or credentials. Standard free public Pages is world-readable. Owner-only access and prior usage restrictions remain unresolved for public release. No account, schedule, public publishing or change to the original website was authorized here.
