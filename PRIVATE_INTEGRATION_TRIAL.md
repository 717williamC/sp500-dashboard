# IndexScope V2 private integration trial

**Decision — continue local review. Defer hosting.** The isolated exporter passed the full-array comparison. The only available market date was still 2026-12-14. A second market vintage, a complete producer run including insiders and independently approved publication evidence remain outstanding. No hosted service, scheduler, investment record, historical performance calculation or Quant Lab connection was started.

## Evidence and authority

Work started on quant-dashboard-v2 at 95be46d. From 2026-12-15 21:27:29 to 21:27:31 UTC, five read-only GETs to the existing [published site](https://717williamc.github.io/sp500-dashboard/) returned HTTP 200. Each response reported Last-Modified 2026-12-14 23:45:51 GMT. This records HTTP metadata. It does not establish the first publication time of any dataset. The scheduled daily workflow lists 22:30 UTC, later than the check. No workflow was invoked.

* index.html, fundamentals.html, weekly.html and watchlist.html matched all four pre-existing SHA-256 pins in the [baseline manifest](https://github.com/717williamC/sp500-dashboard/blob/95be46d/dashboard_v2/provenance.json). The retained track_record.json matched its separate pre-existing pin. These checks establish byte equality to a reviewed vintage. The files come from one publisher.
* latest_screen.xlsx was newly captured, SHA-256 b1a041c9f8fc248d78402b0197b0e3817b5e801ae3bb5483e2102cd05b131a59. There was no prior independent workbook pin. The trial pins these exact bytes for repeatability. All 503 All Stocks rows joined to the technical page. Close rounded to cents, stage and positive SMA predicates agreed. Two empty stage cells (HONA, VYLR) corresponded to HTML nulls. The first preflight rejected that representation. The rerun normalized only empty stages to missing. Blank boolean cells cannot distinguish missing from false.
* The private trial directory retained response bodies, headers, request start/end timestamps, receipts.json, the tracker bytes, input projections, both producer copies, patch, emitted files, in-memory array dumps and trial.json with hashes and file timestamps. No raw data or response headers are part of the commit. Local storage is temporary and needs an approved retention destination before it can be considered durable.

|Dataset|What ran|Limit|
|---|---|---|
|Technical|Re-exported 503 real published rows. Derived the private producer input using workbook residual percentiles, five-day highs and page technical fields including sampled closes.|No fresh price download or screener execution. This is a projection of existing observations.|
|Fundamentals|Re-exported 503 company rows and indexed them by ticker for the private producer.|December 12 SEC cache, six missing periods. No filing refresh.|
|ETF|Re-exported 25 dated records from index.html.|No fresh ETF observations.|
|Weekly|Re-exported all 52 reports, latest completed week December 11.|No new briefing or external model request.|
|Watch and risk|Generated new HTML and full arrays twice per experiment on isolated copies, using the real December 14 cross-section.|No original scheduled-job intermediates, insider feed, tracker-score file or backtest inputs. The applicable published residual cutoff was null.|
|Tracking|Re-exported the retained December 10 cohort of four picks and displayed the original published pending states.|No tracking generator, recording, settlement or return computation.|

## Producer experiment

[trial.py](operational/trial.py) obtains watchlist.py from the baseline Git object into two new private directories. Only the patched copy receives [the proposed diff](operational/watchlist.proposed.patch). The hook now imports [sidecar.py](operational/sidecar.py), which depends only on json and os, uses exclusive creation with mode 0600 and preserves the original HTML slice. Both children ran with isolated Python, site packages disabled, bytecode disabled and empty environments except the patched output filename. The repository generator was neither imported by the integration adapter nor executed in place.

A profiler captured each function's unsliced local arrays at return, independently of the writer. Both memory dumps were byte-identical. The emitted arrays matched the unpatched control in order and all serialized fields. The operational adapter separately checked eligibility, stable order and scores from the 503 source rows. No list was seeded with reconstructed qualifiers.

|Array|Control / patched / sidecar|Agreement with published page|SHA-256 of compact array|
|---|---|---|---|
|Watch|69 / 69 / 69|40 of 40 complete row objects, original total 69|147dbdafe08d1f69fc1db97761d4793eea474375afe465ff2b7c59612a8a9b39|
|Risk|50 / 50 / 50|40 of 40 complete row objects, original total 50|9ab8bb6ded6111f86d4b73bce57b494e93062310fed5686130e227991dcdf4b9|
|Insider suggestions|0 / 0 / 0|Input unavailable. Published four preserved separately.|No completeness claim|

Control and patched trial HTML both hashed to b51eb4ff74b1af385819670aea2dd40dd8e1b70bb96412b8a66507a0e1a5f946. These are comparisons between trial copies, not a claim of identical HTML to the published site. The entire sidecar hashed to 8f64449e1d048150f52b768fd6ba8ddb9a0a0efdb7f9d324910250405536dac2 on both successful repeat checks. The validated run finished at 21:31:41 UTC.

**Authority is limited to the trial invocation.** The original 29 watch and ten risk rows beyond the published prefixes were unavailable for comparison. The trial sidecar was never promoted into the live or reviewed frozen feed. The browser continues to distinguish 40 published watch rows from 29 reconstructed names. Its four recorded picks remain separate from the trial's unavailable insider input.

## Descriptive ranking comparison

The six local research exports and descriptive-sampled-v1 rankings were regenerated. The output of operational.compare was byte-identical to [comparison.json](operational/comparison.json). All 17 feature values and availability masks, ranks, scores, eligibility, ordered top lists and pair diagnostics agreed. The same input bytes and formula explain the agreement. There was no newer session to measure day-over-day changes. Trial watch and risk arrays do not feed the factors.

|Model|Eligible|Same positions in top 25|Largest sector count (one if tied)|
|---|---:|---:|---|
|Quality Momentum|284|25|Utilities 9|
|Momentum Pullback|184|25|Health Care 10|
|Residual Momentum|448|25|Industrials 7|
|Contrarian Recovery|48|25|Information Technology 7|
|Fundamental Value|270|25|Information Technology 11|
|Defensive Compounders|284|25|Real Estate 5|
|Volatility Compression|448|25|Information Technology 6|
|Sector Rotation|440|25|Health Care 10|

No change in membership or underlying sector labels occurred. Coverage remains selective, including 448 usable sampled paths and 349 cash-flow yields. No new predictive evidence follows from same-date parity.

## Failure behavior and security

The trial uses a new private root. This supersedes the original operational/local default in OPERATIONAL_V2_PLAN.md. Prior uncatalogued directories stay untouched. Use an empty dedicated root with umask 077. Never serve the whole trial directory.

* Missing or timed-out reviewed **feed** files leave the refresh unsuccessful and trigger a red, explicitly stale copy of the last selected, hash-checked snapshot. No new history entry is added. Remaining available hashes are checked before fallback. A first failure with no archive displays unavailable.
* Unsafe sources, a missing trusted manifest, changed pins, invalid schemas, secret-pattern hits, partial archive inventories or altered artifacts block the entry. Manual rollback selects an exact verified ID, marks it stale and preserves later versions. The catalog and active selection are local integrity controls. They cannot defend against an administrator replacing all evidence. Reload an already open page to observe a failure.
* Generated views use projected JSON, escaped markup, a hashed script policy, no network requests and generic error messages. The output guard checks recognizable credentials, email and private path patterns. A synthetic credential test was blocked. This is not a general privacy guarantee. Only review allowlisted HTML in private storage. Never expose JSON, environment variables, receipts, originals, file listings or build logs. A hosted option would need independent access control and an explicit disclosure review.

## Reproduction and tests

From the repo root in the same private environment, the source directory contains the five pinned response bodies. Use new empty destinations for each trial. The Python suite uses separate controlled fixtures. The array evidence above came from actual producer invocations.

~~~sh
umask 077
T=../work/private95
python -m operational.trial "$T/sources" "$T/validated"
cmp "$T/final/patched/watchlist_full.json" "$T/validated/patched/watchlist_full.json"
python -m operational.compare "$T/sources" | cmp - operational/comparison.json
P="$T/review"
mkdir "$T/missing"
K=$(python -m operational.refresh "$T/sources" --root "$P")
python -m operational.refresh "$T/sources" --root "$P"
python -m operational.refresh --root "$P" --rollback "$K"
node operational/smoke.cjs "$P" 'Manual rollback'
python -m operational.refresh "$T/missing" --root "$P"  # expected nonzero
node operational/smoke.cjs "$P" 'Refresh failed'
python -m operational.refresh "$T/sources" --root "$P"
node operational/smoke.cjs "$P"
python -m unittest discover
ruff check operational
sha256sum -c tests/baseline.sha256
~~~

The final suite passed 145 tests with the existing pandas FutureWarning at sp500_screener.py:266. During development a stale-label assertion compared a literal middle dot against JSON's Unicode escape. The test now checks the warning and state separately. Browser tests checked the displayed recovery text and styling. Offline Chromium passed normal, rollback and missing-source checks at 1440, 390 and 320 pixels. The tests exercised the original-source Research UI, eight model counts, watchlist distinction, read-only history, tracker and locked Lab. Three successful builds remained after rollback, failure and recovery. Ruff and nine legacy hashes passed.

## Recommendation

Keep the preview local for now. Require a genuinely new, independently pinned complete run with original unsliced inputs, independent review of the full insider feed, and a second-date comparison of exclusions and concentrations. Confirm rights for a hosted audience, private authentication, protected pins and rollback backups, cache invalidation and an HTML-only serving boundary before authorizing a private host. Hosting, workflow edits, real recording and Quant Lab evaluation require separate decisions.
