# IndexScope V2 | Operational review

**Decision at 98c9fd6** — ready for private manual research refresh testing. Production connection and public release remain on hold. The development build uses a retained snapshot. No new market observations were downloaded.

## Product boundary

|Product|Available in this change|Boundary|
|---|---|---|
|IndexScope V2 Research Platform|Market, technical, fundamental, ETF and weekly views, company comparisons, descriptive opportunities, watchlists, recorded picks and source history|Snapshot comparisons only. A recorded pick gives no proof of execution, maturity or return.|
|IndexScope Quant Lab|Locked navigation destination explaining the evidence requirement|No study, outcome, capture or evaluation route. No operational files enter daily, portfolio, historical or signed research pipelines.|

The isolated app composes the frozen template and scripts in memory. It replaces the event-study section with a locked page and shows the existing tracker as Recorded Picks. The only mathematical dependency is the pure cross-sectional analyzer in research/discovery.py. The frozen dashboard, its dist directory, its V1 sidecar contracts and sampled-v1 report stay untouched. A UI lock alone is insufficient for future Lab access control. Keep the Lab in separate storage and execution environments with restricted credentials.

## Manual architecture and implementation sequence

1. An operator supplies an immutable directory of four generator pages and track_record.json. An independent reviewer supplies a UTF-8 JSON object mapping exact filenames to lowercase SHA-256 digests, outside the feed. Include watchlist_full.json only after verifying producer provenance. The default replay uses the original five pins in dashboard_v2/provenance.json and reads the tracker from the repository. There is no polling, remote execution or scheduled job.
2. [export.py](operational/export.py) reads each reviewed file once, checks bytes, rejects duplicate keys, nonfinite numbers, oversize files and symlink inputs, and parses the literal data object without executing remote scripts. It reuses frozen schema, universe, breadth, date, shape and tracker checks, validates sampled paths and annual inputs, and cross-checks the watchlist. It rejects mismatched daily source dates and weekly vintages. Optional internal generator payloads retained in exports are opaque outside the validated fields. Never inject arbitrary export fields into the UI.
3. [refresh.py](operational/refresh.py) runs only on demand. Each run acquires an exclusive local lock and first replaces its own mutable entry page with an unavailable notice. It stages six JSON files, models.json, an archived UI and record.json on the same filesystem. It checks prior artifact hashes, rejects source date regressions and loss of full producer coverage, verifies staged bytes and renames the directory to the SHA-256 of record.json. Only then does it atomically replace operational/local/index.html. A failed run after lock acquisition leaves the entry unavailable, reports an error and preserves prior versions. Lock contention or unsafe output rejection occurs before invalidation. Already open offline tabs need a reload.
4. **Snapshot history & methodology** links to previous dated builds and shows source digests, schema versions, coverage, weights, gates and methodology identity. Compare export hashes, including revisions on unchanged dates. Identical inputs produce the same descriptive scores. Repeated builds have separate actual build timestamps and an unchanged-source warning. The source dates never advance on rebuild. An archived page identifies itself and links only to older history. Local append-only conventions cannot detect privileged deletion of entire versions. Keep external backups before any deployment.
5. After review only, route producer outputs to private staging after each completed market-day run. Retain immutable reviewed versions and promote a separate research entry only after reconciliation. Check observed publication timestamps, freshness, declines, unexpected roster changes and offline rendering before promotion. No workflow, trigger, public route, or activation is included.

## Export specification

The new namespace is indexscope.<feed>.v2. Existing output paths and contracts are unchanged. Each file includes schema, as_of (effective date), count, expected, coverage, sources (original filename → digest) and data. record.json holds the actual build timestamp, source and artifact hashes and code identification. Generation/publication timestamps are unknown for these pages. No file mtime substitutes for publication. Counts for ETF, weekly and tracker are observed collection sizes, without independent provider totals. Complete means complete against that collection only.

|File|Content|Retained capture|
|---|---|---|
|technical.json|All dashboard stock rows including alternate prices and averages, screens, breadth, sector aggregates, parameters and top lists. Embedded event statistics removed from screens.|503 of 503 on 2026-12-14|
|fundamental.json|All company fields including fiscal series, ratios, coverage, flags, sectors and weights|503 joined, cache 2026-12-12, six missing fiscal periods|
|etf.json|Full ETF rows, periods and published picks|25 on 2026-12-14|
|weekly.json|All published reports and supporting groups, latest summary displayed|52 reports, latest week 2026-12-11|
|watchlist.json|Rules, all available watch/risk/insider rows, list-specific controls, market and tracker status fields|40/69 watch, 40/50 risk, 4/4 insider|
|tracking.json|All original snapshots and picks|One cohort on 2026-12-10 with four picks|

ETF and weekly content comes from producer payloads already present in the generated pages. This avoids changes to five generators. Tracking statuses are projected to dates, picks and reported horizons. Descriptive exports exclude historical return studies. Preserve private inputs for replay, including exact hashes. UI freshness uses UTC calendar days with limits of 4 daily, 10 weekly and SEC, and 40 since the latest tracking cohort. Missing publication times remain visible even for recent dates. Check new ticker membership separately before accepting a run. The development reference sizes 503 and 25 are warnings rather than permanent universe definitions.

### Watchlist authority

The published generator slices watch, risk and suggested lists at 40. The Pages job copies the rendered pages and omits technical_latest.json and fundamentals_latest.json. No original unsliced December 14 producer output was available. An authoritative historical tail cannot be recovered from a rule replay alone.

The development adapter independently regenerates the ordered seven-field projection using watchlist.qualifies and checks the separate frozen reconstruction. With Quality ≥60, Stage 2 or the legacy uptrend, at most one flag, no Losing money flag and no residual cutoff, it finds 69. All 40 published tickers, names, sectors, closes, scores, Quality and Strength values match in order. Ties retain input order. [Comparison evidence](operational/comparison.json) preserves the exact 40 published and 29 reconstructed identities and scores. The second list remains labeled reconstructed. The ten missing risk rows remain unknown.

[Proposed patch](operational/watchlist.proposed.patch) is inactive and has not been applied. If separately approved, setting INDEXSCOPE_FULL_WATCHLIST to a fresh private path named watchlist_full.json writes the unsliced in-memory arrays, dates and rules using exclusive creation. The default path remains disabled. Include the helper package in that reviewed environment. Keep the legacy page slices. Compare old and new producer outputs on identical private inputs before activation. The consumer checks exact published prefixes of all three arrays, independent control totals, distinct in-universe tickers, source dates and rules, and every qualifier's projected fields and stable order. The unsliced risk and insider tails require independent producer review. A hash is an equality check, not proof of authority. Only a separately trusted manifest may include the full file. A later vintage cannot certify December 14. A controlled fixture exercised the full path. No original full producer file was claimed.

## Descriptive model specification

**descriptive-sampled-v1** keeps the exact formulas, global percentile normalization, weights, tie rules and gates in [PHASE3_MODELS.md](PHASE3_MODELS.md). Its version identifies the operational input contract and intended use. It makes no predictive claim. Missing components exclude a name from that model. The company view lists missing requirements. No renormalization or missing-return assumption is applied.

The verified capture was recomputed from price samples and fiscal rows in the pages. No model report is read by the refresh to supply scores. The separate comparison checked raw values, ranks, scores, eligible counts, weights, top lists and pair diagnostics against the original. All matched. Quality Momentum has 284 eligible stocks, Momentum Pullback 184, Residual Momentum 448, Contrarian Recovery 48, Fundamental Value 270, Defensive Compounders 284, Volatility Compression 448 and Sector Rotation 440.

Alternate closes are sampled through t−1 and may include fills. The original equal-neighbor screen can reject genuine flat prices. SPY residuals retain industry risk. Missing debt can look like zero. Fiscal dates do not prove filing availability. Joins are current ticker matches only. No verified total-return assertions or prospective predictions are stored.

## Reproduction and tests

From the repository root on quant-dashboard-v2 with requirements-test.txt, Python on Linux, Node, Playwright, Chromium and Ruff. The four retained original HTML files are private local prerequisites for the comparison and browser test. They are not checked in. The Python fixture suite runs without those pages.

~~~sh
python -m operational.refresh ../work/pages
python -m operational.refresh ../work/pages
python -m operational.compare ../work/pages | cmp - operational/comparison.json
python -m unittest operational.test_refresh
python -m unittest discover
node operational/smoke.cjs
ruff check operational
git apply --check operational/watchlist.proposed.patch
sha256sum -c tests/baseline.sha256
~~~

The two builds exercise history. To inspect privately, serve only the local research output on loopback with `python -m http.server 3010 --bind 127.0.0.1 --directory operational/local` and open http://127.0.0.1:3010/. This directory includes private JSON and should never be hosted publicly. For a separately reviewed later bundle the command is `python -m operational.refresh /private/feed --review /private/review/hashes.json`. Include track_record.json in that feed. Always use a dedicated writable local directory. Do not edit past records.

Four operational tests and 143 total tests passed. The existing pandas warning at sp500_screener.py:266 persists. Offline Chromium passed at 1440, 390 and 320 pixels, covering all eight leaderboard counts, partial versus reconstructed lists, history, archived labels, stale dates, recorded picks, the locked Lab and absence of network requests. Direct file navigation was blocked by the managed browser. Tests loaded the generated HTML into offline Chromium using setContent. The comparison reproduced byte for byte, lint passed, the proposed patch passed an applicability check only, and all nine legacy hashes matched.

## Owner decisions and blockers

* Approve or reject the dormant producer patch and private artifact destination. Supply an independently reviewed full vintage to close the authoritative watchlist gap.
* Approve the descriptive specification and warnings, refresh cadence, freshness limits, acceptable coverage and the person responsible for independent pins. Obtain data rights and retention clearance before distributing even a private hosted preview.
* Separately approve changes to producer execution or workflows, protected storage, backup and restoration tests, access controls and an isolated preview destination. Replace the in-memory template substitutions with supported extension points before coupling releases. A future hosted version needs cache invalidation and stale-tab monitoring.
* Require explicit public release approval after comparing against the frozen baseline. Roll back by withdrawing the entry and reviewing a previously verified archived build with its original date visible. Never redate old data. Production Pages remains independent throughout.
* Quant Lab validation, real capture, model optimization and performance claims remain separately blocked. No research-platform approval unlocks them.
