# IndexScope V2 launch runbook

> **Updated staging instructions** — see [FEATURE_PARITY.md](FEATURE_PARITY.md). The simplified Pages package is staged only. Use --owner explicitly for the separate authenticated alternative. Neither route is active. The reviewed December 14 baseline below predates the restored report.

Prepared from quant-dashboard-v2 at e38d17a on 2026-12-15. Local release candidate only. No active V2 schedule, external repository creation, deployment, Quant Lab access or prospective recording.

## Destination and decision

Proposed permanent address **https://717williamc.github.io/indexscope-v2/**. A separate public repository `717williamC/indexscope-v2` would serve the root of gh-pages over HTTPS. Anyone could read, download and retain its HTML, embedded observations, model results and earlier revisions. No login or Codex client would be required. The original site stays at /sp500-dashboard/. Both projects would share an origin, so use no cookies, service workers or browser storage. For stronger isolation or owner-only access use a separate authenticated origin after a separate review. Private repository visibility alone does not ensure private Pages access.

A second, **private** repository `717williamC/indexscope-v2-runner` would hold the minimal builder, verified state and a separate Actions workflow. Both proposed repository names returned 404 through the connected account. Neither was reserved or verified available. Check for existing private repositories and custom domains before creation. Never reuse an unrelated repo. See [Pages availability](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) and [limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits). Plan for free public project Pages and included Linux Actions minutes only. Confirm account eligibility and configure a hard spending stop before activation. No commercial service assumed.

**Public release blocked pending rights.** The technical and valuation producers use Yahoo-derived prices through yfinance. [Yahoo's terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) restrict automated collection and redistribution. [yfinance](https://github.com/ranaroussi/yfinance) provides code, not exchange redistribution rights. Existing publication provides no new sublicense. Obtain documented authorization for collection, daily reuse, derived rankings, archiving and public display or replace restricted inputs. Check constituent attribution, index branding, third-party weekly text and macro series rights separately. SEC-origin facts do not clear the other fields. No affirmative redistribution permission was established. Treat even private automation as pending the applicable usage review.

Owner decisions, in order

1. Confirm data rights for the intended audience and approve the private runner, storage, schedule and zero-spend limits.
2. Approve the exact public address, world-readable history and dedicated Pages repository after public rights clearance. Approve a fine-grained expiring credential with Contents write only on that **new** public repository. Never grant it access to the original repository.
3. Authorize the initial public publish and recurring promotions after the private rehearsal. Without this, keep PUBLIC_PAGES_APPROVED unset and do not provision a publishing credential. No change to the original default branch, workflows, secrets, domain or deployment is needed.

## Reviewed build

On December 15 at 21:47:20 UTC, the latest [daily run](https://github.com/717williamC/sp500-dashboard/actions/runs/49421935751) was December 14. Build, deploy and monitored generator steps reported success. All four Pages documents reported December 14 23:45:51 UTC Last-Modified. Two reads of each plus track_record.json from main revision e831952f563f4f45c6fc0f85b24e5f63069da264 matched the five frozen operational SHA-256 pins in dashboard_v2/provenance.json. Tracking replaces the workbook in the operational input set. No workbook import is needed. Record and source digests are in Snapshot history & methodology.

- Release ID `57ae30fb0b9ae568e6615b9928aaeb997ed8c05177b2b6f2c3fa7b8bc8521254`
- Root HTML SHA-256 `8b66dfdcacc78cacd9a8461c7c7714be7d1627903fd00c09448cb2fa9f5d7d9f`
- 503 technical and 503 matched fundamental rows, 25 ETFs, market date December 14. Weekly report December 11, 52 reports. One recorded cohort dated December 10. No new outcome estimates.
- Watchlist 40/69 published. The separate reconstructed view adds 29 unconfirmed names. Risk 40/50. Four published insider suggestions, raw insider feed unavailable. Absent metadata with empty suggestions is unavailable. Undated nonempty suggestions are rejected.
- December 12 SEC cache, 497 reported financial periods. P/E available for 448, P/B 438, P/S 396. Use the existing daily producer's repriced ratios from fundamentals.py, which uses price times available shares for market capitalization. Require a matching technical close within 0.00505, matching ticker, sector and market date. Never multiply a previously rounded ratio by a price change. Missing denominators stay unavailable. The producer can forward-fill quotes. Share-class accuracy, individual quote origins, filing times and the ratio calculations cannot all be independently verified from the HTML. Cache date and period end are separate from valuation date.
- Eligible counts for descriptive-sampled-v1

|Model|Count|
|---|---:|
|Quality Momentum|284|
|Momentum Pullback|184|
|Residual Momentum|448|
|Contrarian Recovery|48|
|Fundamental Value|270|
|Defensive Compounders|284|
|Volatility Compression|448|
|Sector Rotation|440|
|Legacy Buy Score|220|

These are experimental descriptive rankings using sampled price proxies. Technical screens, sector rotation, company research, comparison and factor details use the existing interface. One reviewed session is sufficient to launch. On a later accepted date the history panel shows the union of both top 25 lists per experimental model, previous and current places, entries and exits. Contributions equal the change in each available global percentile times its fixed weight divided by 100. Missing comparisons remain unavailable. Entry and exit describe list membership only. No real second date, performance comparison, signed prediction or alpha inference.

## Build and install

Use Linux, Python 3.12 and requirements-test.txt. From the source checkout, with a new private working directory outside the repo, the release rehearsal used the following commands. The seed deliberately refuses a different publication. After the feed advances restore the saved state instead of recreating an old run. Rebuild times change release IDs.

~~~sh
source ../work/env/bin/activate
python -B -m operational.seed ../work/v2state ../work/v2feed
python -B -m operational.launch ../work/v2state ../work/v2html
bash operational/prepare.sh ../work/v2state ../work/v2runner
~~~

Open v2html/index.html directly in a browser. Keep the versions directory alongside it. Only the generated HTML tree is intended for serving. The package script created a private runner directory and reproduced the root bytes from its own minimal app. Keep v2state including hidden inventory and marker files, v2feed, v2feed.pins and a separate encrypted backup private. The exact original seed files are local. Later runs retain hashes, normalized JSON and rendered snapshots, not original HTML input bytes.

After approval, initialize only the contents of v2runner in the new private repository on its own default branch named main. Its .github/workflows/close.yml comes from operational/pages.yml.example, inert in the source checkout. Protect access, disable untrusted PR execution, review pinned actions and dependency versions, enable Actions write only for the private state commit, and set V2_ENABLED=yes. Dispatch package first with publication disabled, verify the private state, then rehearse daily. After separate public approval initialize an empty dedicated gh-pages branch, configure branch Pages, HTTPS, V2_PAGES_WRITE and PUBLIC_PAGES_APPROVED=yes. Dispatch package. Confirm the Pages deployment separately, fetch the final URL, compare its SHA-256 with state/index.html and check dates, source history, warnings and navigation in a signed-out browser. A successful push alone does not verify hosting. Never upload runner state, feed files, logs or credentials.

## Daily operation

- Production schedules 22:30 UTC weekdays. Separate polling at 23:15 UTC Monday–Friday and 00:15 and 02:15 UTC Tuesday–Saturday checks completion without any production webhook. XNYS skips exchange holidays, includes early closes and maps retries to the prior UTC day. Review calendar updates and exceptional closures. Actions cron can be delayed or missed.
- Serialize releases and check out the latest private state. A completed date is idempotent. Require the latest daily.yml run to be a successful scheduled main run created on the expected session date. Reject concurrent reruns, mixed publication times, wrong dates, failed required steps and inconsistent source bytes. An unrelated later dispatch, severely delayed start, GitHub API throttling or missing timestamps may conservatively block a valid session. Recheck manually. No automatic catch-up or same-day revisions.
- Require technical, fundamental, watchlist, weekly and preparation steps plus build and deploy success. Monitor insider and tracker steps separately. Partial auxiliary updates produce warnings. A failed insider check suppresses suggestions. GitHub step conclusions can mask tolerated errors. Require embedded daily dates, weekly history order, paired symbols and prices, source schemas, counts, 503 stocks, 25 ETFs, at least 25 eligible per model, nonregressing cache and unchanged prior tracker rows. Review roster size changes manually. Dual retrieval detects drift, not a consistently compromised origin. New hashes are observations, not independently signed producer pins.
- The private state commits before optional public promotion. Only regenerated root and hash-verified archived HTML pass the site packager. Keep backups and monitor growth monthly. The first private snapshot occupies about 4.8 MiB including the working view. History is embedded in successive pages. Plan retention migration before 850 MB of hosted HTML, where packaging stops. Never prune published versions silently.
- Exit 2 means candidate rejected and a verified stale fallback was packaged. The workflow may publish that warning, then fails visibly. Recheck the next retry. If state integrity, rendering, persistence or publishing fails, leave the prior deployed site alone. The browser independently flags overdue daily data at 03:00 UTC after the next NYSE session, on load and every minute using the client clock. Reload after a successful publication. Monitor Actions and Pages independently.

## Recovery and verification

Disable V2_ENABLED and pause publication before recovery. Preserve the failing logs. Compare .catalog, .active and record hashes to an independent backup. Restore a known clean private commit and matching code if tampered. Never repair hashes to fit suspect bytes. To display a prior version run the following from the private app directory.

~~~sh
python -B -m operational.refresh --root ../state --rollback "$VERIFIED_ID"
python -B -m operational.launch ../state ../../rollback-html
~~~

Review and persist the rollback state, then authorize package mode alone to republish the warning. Older active revisions block daily promotion until the latest trusted state is restored. If public content is unsafe, disable V2 Pages and revoke the dedicated token. Public Git history cannot be reliably recalled. Original Pages remains independent.

Executed locally using the launch paths above

~~~sh
python -B -m unittest discover
sha256sum -c tests/baseline.sha256
ruff check --no-cache operational
node operational/smoke.cjs ../work/v2html
cp -a ../work/v2state ../work/v2rollback
python -B -m operational.refresh --root ../work/v2rollback --rollback "$(cat ../work/v2rollback/.active)"
python -B -m operational.launch ../work/v2rollback ../work/v2rolled
node operational/smoke.cjs ../work/v2rolled 'Manual rollback'
python -B -m operational.refresh ../work/no-feed --root ../work/v2rollback
python -B -m operational.launch ../work/v2rollback ../work/v2failed
node operational/smoke.cjs ../work/v2failed 'Refresh failed'
~~~

152 Python tests passed including synthetic two-session promotion with stubbed eligibility counts, duplicate suppression, stale input, timeout, entry tampering, secret rejection, history integrity, holiday alignment and contribution arithmetic. Existing pandas FutureWarning at sp500_screener.py:266. Nine legacy digests and Ruff passed. Missing-feed invocation deliberately failed with SourceUnavailable. All three offline Chromium runs passed at 1440, 390 and 320 pixels including comparison and restricted Lab checks. YAML parsed and shell steps passed bash syntax checks. actionlint was unavailable through the installed go command. No hosted Actions run, public credential, CDN promotion, external backup or real second-date refresh has been verified.
