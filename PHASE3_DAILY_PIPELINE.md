# Daily research pipeline and unsigned shadow rehearsal

**Contract update after 313bd32.** [Real-data feasibility review](REAL_DATA_FEASIBILITY.md) supersedes the research eligibility and cost reporting below. Research bundles report assertions and unresolved evidence only. Only synthetic fixtures may enter calculations.

**Review checkpoint from 4471acb. Real capture is disabled.** The importer operates on local evidence files. No downloader, scheduler, paid subscription, production connection or signed recorder was enabled. The two candidates are single-factor residual lists. They do not replace the eight sampled-v1 lists or their formula. The frozen report retains SHA-256 e56ba77222b75227f83b06eaa68530f2dd468c169204e3f7076eec2a607c4b1a.

## Data sources and rights

|Source|Potential use|Limits and release evidence|
|---|---|---|
|[SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) and [data.sec.gov](https://data.sec.gov/)|Free Companyfacts and Submissions JSON. Use /api/xbrl/companyfacts/CIK##########.json and /submissions/CIK##########.json.|Public access under [SEC fair access guidance](https://www.sec.gov/about/developer-resources). Use identified requests, cache by retrieval and accession, respect rate limits and review third-party filing rights. Acceptance time alone cannot establish public availability.|
|[Yahoo Finance via yfinance](https://github.com/ranaroussi/yfinance) as used in the existing generators|Candidate for private price cross-checks. Preserve raw OHLC, action rows and adjusted close separately.|[Yahoo terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) and provider restrictions apply. Library license grants no market data rights. Sampled exports and adjusted close alone lack evidence of actual origins, complete distributions and stable historical identity.|
|[State Street funds](https://www.ssga.com/us/en/intermediary/etfs) and [Invesco RSP](https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=RSP) |Consult fund sponsor distribution records for SPY, sector funds and RSP and cross-check issuer notices, SEC filings and exchange notices for stock actions.|Public viewing is not bulk redistribution permission. Check the relevant product history, actual market close rather than NAV, timestamp, rights and retention individually.|

No verified real daily bundle was available in the reviewed repository. No real price or SEC coverage percentage can be asserted. The only imported data in this rehearsal were fictional. No paid feed has been selected. If free evidence fails the gates below, pause for a rights and budget decision.

## Running a manual audit

From the repo root with requirements-test.txt installed, pass a dedicated flat directory of files. The CLI reads regular files, ignores symlinks and prints JSON to stdout. Keep the output outside the evidence directory.

~~~sh
python -m research.daily /path/to/bundle > /tmp/coverage.json
~~~

The executable example is fixture() plus seal() in [tests/test_daily.py](tests/test_daily.py). To reproduce the separate clean-input CLI check in an empty temporary directory:

~~~sh
python - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import run
from sys import executable
from tests.test_daily import fixture, seal
with TemporaryDirectory() as folder:
    for name, raw in seal(*fixture()).items():
        (Path(folder)/name).write_bytes(raw)
    run([executable, "-m", "research.daily", folder], check=True)
PY
~~~

### Input contract

* **manifest** is UTF-8 JSON with schema daily-1, kind research or synthetic, currency USD, inclusive start/end XNYS dates, timezone-aware published and retrieved timestamps, provider, license, method, identity_evidence, action_evidence, universe and sources. Sources maps every other filename to SHA-256 of the exact bytes. Research requires the vendor original named vendor and two distinct evidence files named by the evidence fields. Preserve the original files under restricted access. Hash checks establish byte consistency only. An independent reviewer must reconcile the normalized price rows against originals, validate publication and rights, and confirm complete point-in-time membership.
* **universe** maps historical security ID to issuer, class, symbol, role (stock, sector, benchmark), inclusive from/to and verified. Require unique issuer/class pairs and symbols. Stocks and sector funds carry sector. Stocks reference the matching sector fund ID via etf. SPY and RSP are mandatory benchmark symbols. Require a dated, independently documented mapping for the whole interval. A rename, class transition, merger or reused ticker needs separate adjudication. Never extend a map to a predecessor automatically.
* **prices** is a JSON array of id, symbol, date, origin, close, level, basis, split, dividend, event and actions_verified. Origin means the actual observed session before any vendor fill. Close must be the raw USD per-share close. Only verified_total_return with affirmative action review enters the return matrix. A price_adjusted observation cannot supply a total-return level. Unknown or stale origin, missing dates, nonpositive values or inconsistent actions exclude the path. Equal neighboring prices with fresh origins pass. Duplicate keys/observations, off-calendar rows, unknown IDs and invalid manifests reject the batch.
* Require ordinary gross ex-date reinvestment at close. Given split ratio s (new shares per old), post-split cash dividend d and raw close P, require L[t] = L[t−1] × s × (P[t]+d)/P[t−1] within 1e−7 relative tolerance. Event none requires s=1 and d=0. Ordinary requires an actual change. Never apply these cash flows twice. Initial level is an arbitrary positive anchor and requires provider evidence. Gaps break the chain and invalidate full-window use even if later observations resume. Special distributions, unverified delistings, spin-offs and uncertain consideration remain unresolved.
* **SEC subset** for stock ID K uses K.facts, K.submissions and K.evidence. Require single_class true, unique ten-digit cik and a verified dated class map. The evidence packet includes cik, security, verified, basis_verified, cap, cap_date, source and annual/shares objects with accession, end and timezone-aware published. Research source references an additional capitalization document. Match unique recent Submissions accessions, form, filing day, fiscal dates, units and acceptance time against Companyfacts. Use only 10-K NetIncomeLoss (330–370 day USD duration) and 10-K/Q DEI EntityCommonStockSharesOutstanding. Require both public by signal close, annual age ≤550 days and share age ≤120 days. Reconcile positive integral shares × same-day verified price to cap within $0.01. Only signed annual earnings yield is returned. Ambiguous cases are excluded. The reviewer must establish latest eligible accession, dissemination, absence of superseding amendments, currency and share basis. No inference from company name, diluted counts or a current ticker. SEC exclusions are reported separately and never enter these price-only models.

## Reconciliation and source coverage

[PHASE3_DAILY_COVERAGE.json](PHASE3_DAILY_COVERAGE.json) contains input hashes, expected and usable sessions per ID, gaps by session, exclusions, both scores, full orders, selections and sector counts. The seed-3102 stress fixture has 126 sessions ending 2024-05-24. Its dates exercise the calendar and do not represent recorded predictions. Both benchmarks and two fictional sector series have 126 usable dates. Of 32 fictional stocks, 29 pass. S29 is price-adjusted only on the last session, S30 lacks an origin and S31 lacks the final observation. The clean CLI fixture admits all 32 price paths and excludes all 32 absent SEC packets. A separate synthetic filing test exercises the eligible path.

For both candidates use 125 consecutive log total returns. Train with intercept on the first 84. daily-market-v1 uses SPY with 82 residual degrees of freedom. daily-sector-v1 adds the sector return orthogonalized against SPY and intercept on those same training dates with 81 residual degrees of freedom. Freeze coefficients. Divide the sum of errors 85–105 by training residual standard error times √21. Skip the latest 20 changes. Reject unstable designs and degenerate dispersion. Keep market-only availability separately but rank both only on common eligibility. Higher scores first, stable ID ties. Spearman uses average ranks.

|Synthetic list|Available before intersection|Ranked|Technology in 25|Energy in 25|
|---|---:|---:|---:|---:|
|daily-market-v1|29|29|13|12|
|daily-sector-v1|29|29|11|14|

Rank correlation 0.70591 and 23 shared names. With only 29 eligible, at least 21 of 25 must overlap. This is a calculation check with no economic inference. No tuning or retrospective return study was performed.

## Shadow lifecycle

1. Proposed manual update after each completed XNYS session. Retain a new vintage and a receipt for every input. Reconcile corrections separately. Never overwrite history. Audit 126 sessions ending at the signal close. No future information or late patching. The source timestamp is when the assembled close bundle became available.
2. research.daily.pilot.capture(path, files) accepts synthetic manifests only. Both versions are written atomically in one local SQLite record after retrieval and before next open using the machine clock. No date override. Preserve timestamp, Git revision, code hashes, roster, exclusions, scores, selection, coverage, source digests and every original byte. Same key and identical payload in the window are idempotent. Conflicts fail. Readback checks hashes and dates. SQLite triggers deter accidental changes. An administrator could alter the database, clock or manifest. This unsigned exercise provides no external attestation. Tests use patched clocks and temporary storage only.
3. evaluate(db, key, version, horizon, files) checks maturity daily on demand. Use next XNYS close entry and 21/63/126/252 additional sessions. Require a separate full entry-through-exit vintage, unchanged identity and verified daily paths for the frozen eligible set, SPY and RSP. Missing source after maturity or unresolved constituent yields no return. Malformed bundles fail validation explicitly. No survivor substitution. Documented zero recovery still requires a future settlement ledger. Gross cohort observation is mean terminal/entry wealth minus one, equal initial dollars with distributions reinvested. Compare with the two ETFs and the same-date equal-weight eligible set. At 0/5/10/25 bp per side multiply wealth by (10000−bp)/(10000+bp) for both-leg and basket-only sensitivities. These are separate buy-and-hold cohorts. Only fictional tests have exercised outcomes.
4. Before real use require independent confirmation of license and archive rights, complete dated membership and identifiers, all required benchmark and sector sessions, 126/126 verified dates for every admitted name, at least 25 paired candidates and a documented disposition for every exclusion. Require a full source report for each vintage. Test gaps, revisions, database restore, independent code replay, calendar extension beyond 2030 and manual clock controls. Require explicit owner approval and a separate reviewed code change to admit real inputs. No automated recording is approved.
5. For signed transition, register the exact new versions, universe rules, cadence and multiple-testing family separately. The locked Phase 3.1 writer pins other model definitions. Do not bypass its pins. Verify two independent control domains, trusted time, detached publication signatures, write-once backup receipts and full recovery drills. Start a fresh prospective series only after approval. Do not migrate shadow rows as signed predictions or select weights from their outcomes.

## Verification

~~~sh
python -m unittest tests.test_daily
python -m unittest discover
python -m tests.test_daily | cmp - PHASE3_DAILY_COVERAGE.json
ruff check research/daily tests/test_daily.py
sha256sum -c tests/baseline.sha256
~~~

Six daily tests and 136 total tests passed. The full suite emitted the existing pandas warning in sp500_screener.py:266. The committed synthetic comparison reproduced byte for byte in this environment. Ruff and nine legacy hash checks passed. No real upstream retrieval, independent licensing review, attested recording or prospective performance measurement occurred.
