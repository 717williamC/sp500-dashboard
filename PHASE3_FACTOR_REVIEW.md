# Phase 3.1 | Factor integrity and forward protocol

**Review decision: keep sampled-v1 descriptive. Block live recording.** Baseline 2372156, frozen 2026-12-14, 503 ticker rows. No model weights, scores, membership or published inputs changed. The original code and report remain byte-pinned. No prospective returns, historical archive or optimization entered this work.

## Source and formula audit

The following checks use sp500_screener.py (download, compute, ETF and sparkline exports), fundamentals.py (company facts, shares and metrics), research/discovery.py and the saved publisher capture. The [original specification](PHASE3_MODELS.md) gives weights and counts. Percent fields divide by 100. Scores use global average rank scaled to 0–100 before gates, full component availability and ticker tie breaks. Published inputs have display rounding. No daily return path can be certified from these exports.

|Feature|Definition checked|Timing and interpretation|
|---|---|---|
|momentum|C[t−21]/C[t−252] − 1|Daily producer endpoints, skips recent month. Adjusted closes may be filled.|
|severity|1 − C[t]/max high over 252 sessions, minimum 200|Daily producer, includes intraday highs. Deep distance alone does not imply recovery.|
|volume|sign(close change) × log(1 + volume/mean50)|Daily producer including today. Missing volume becomes zero upstream. Price direction is no evidence of trade initiation.|
|rotation|Sector ETF return over 63 sessions|Daily endpoint through t. Ties repeat across constituents and rank mass depends on sector size.|
|relative|(1 + stock return63)/(1 + ETF return63) − 1|Daily endpoints through t. ETF is a proxy for sector performance. Stock and ETF trading grids cannot be independently aligned here.|
|stability|−√126 × sample SD of 62 sampled log changes|Annualized variability proxy. Two-session sampling hides intrainterval volatility.|
|adjusted|momentum divided by positive sampled volatility|Mixes horizons and includes recent volatility skipped by momentum.|
|consistency|fraction of 62 changes positive|Sampled hit rate ignores magnitude.|
|acceleration|sum last 10 changes minus preceding 10|Adjacent sampled log returns over roughly 20 sessions each.|
|compression|1 − SD(last 10)/SD(previous 30)|Sampled relative narrowing can reflect stale prices.|
|residual|sum errors 42–52 / (training SD × √11)|sampled-v1/SPY fits intercept and SPY on first 41 intervals, 39 residual df. Sector/style effects remain.|
|reversal|−sum errors 53–62 / (training SD × √10)|Same fixed fit. Pullback rewards a dip but only requires positive momentum and price above SMA200.|
|earnings|annual net income / current cap|Signed annual yield, distinct from TTM or forecasts.|
|cashflow|(annual OCF − nonnegative reported capex)/cap|No zero fill here. Omits financials.|
|profitability|annual operating income / positive sales|Operating margin only. Omits financials.|
|strength|negative reported debt/equity|Lower D/E receives more points. Neither reciprocal nor broad solvency. Omits financials.|
|growth|latest annual sales ratio minus previous annual ratio|Three positive annual sales, 330–400 days apart. No earnings revisions.|

Alternate observations are expected at t−125 through t−1 in steps of two. The recovery gate compares today's price to t−21 and the last ten sampled points. Price paths originate from auto-adjusted downloads, unrestricted stock forward fills and ETF fills up to five sessions. Individual dated origins are absent. In the retained index HTML, 448 paths passed the old screen, 54 had adjacent identical rounded closes and one failed completeness. Equality alone cannot classify these observations. The pinned baseline preserves its original exclusion rule strictly for reproducibility. Unflagged paths can still contain hidden fills. Sector and SPY series are subject to the same provenance limitation.

### Separate candidate calculations

[research/integrity.py](research/integrity.py) accepts identical prices when each is observed on its own expected session. Missing/nonpositive, stale, unknown and future origins fail separately. An origin must represent the underlying trade session before vendor filling. The caller must independently validate source evidence, dated security mapping, sector assignment, benchmark identity, USD total-return basis and close availability. No such daily panel was inferred from sparklines.

**daily-sector-v1** requires exactly 126 consecutive XNYS closes through t, including SPY and the relevant sector. Form 125 daily log returns. Train on the first 84. Residualize the sector on an intercept and SPY, then regress stock on intercept, SPY and sector innovation. Freeze both regressions. Return separate intercept, market, incremental industry and unexplained contributions. Market receives shared exposure by convention. Stock residuals can contain omitted factors. Scale by √(training SSE/81). Momentum sums errors 85–105 divided by scale × √21, reversal negates errors 106–125 divided by scale × √20. Reject condition numbers ≥ 1e8 or scale ≤ 1e−10. No market-only fallback. Synthetic direct joint OLS agrees. This changes sampling, horizon and benchmark together. A future paired review must compare daily SPY versus daily joint on identical data before attributing differences to sector adjustment. No candidate ranks published.

### Fundamental eligibility

The producer sums latest-filed DEI cover counts sharing the latest end, then applies one ticker price. Duplicate facts, multiple classes, stale shares or split mismatches can distort issuer cap. Diluted weighted-average counts are unsuitable substitutes. Of 503 rows, 31 caps were missing, six period fields absent and 72 rows financial. Price agreement to display precision does not reconcile shares. The HTML omits share vintage and accession-level dissemination. Annual inputs anchor to the latest revenue end within 550 days. A period tag on D/E proves neither the balance date nor filing time. Producer debt sums can substitute zero for missing components. 26 usable nonfinancial D/E observations equal zero, including potentially genuine zeros.

The separate annual_screen contract requires an identified single-class USD packet with verified common price/share basis, same-session positive close, positive shares aged ≤120 days and positive cap within one cent of price × shares. Require timezone-aware SEC acceptance and public dissemination for annual, prior growth facts and share count, ordered after period end and through session close. Reject stale annual data beyond 550 days, prior ends beyond 950/1350 days, invalid gaps for growth and missing accessions. Use positive equity and explicit nonnegative debt on the annual basis. Negative operating or earnings amounts remain signed. Missing or invalid components are withheld. The freshness limits are conservative review assumptions. Independent validation must establish original fact vintages, units, restatements, debt completeness and corporate actions before passing a packet. No frozen row qualifies as temporally verified from the export alone.

## Exposure and missingness

[Reproducible report](PHASE3_CONCENTRATION.json) contains eligible and top sector counts, component missingness, names lost under exclusions, 136 factor and 36 model/legacy pair comparisons. Spearman correlations rerank common rows. Top-25 intersections use each original universe. Global points and gates stay fixed during restriction. The complete-case stress requires all 17 features, even unused ones, leaving 241 rows before gates and systematically excluding financials. The second stress excludes reported zero debt ratios only where used. Neither stress estimates unknown values.

|List|Largest sector (one if tied)|Effective sectors|Complete eligible|Top 25 retained, complete|Retained, zero D/E excluded|
|---|---|---:|---:|---:|---:|
|Quality Momentum|Utilities 9|4.31|241|16|24|
|Momentum Pullback|Health Care 10|3.98|105|12|25|
|Residual Momentum|Industrials 7|6.19|241|13|25|
|Contrarian Recovery|Information Technology 7|6.07|38|19|22|
|Fundamental Value|Information Technology 11|3.93|241|22|21|
|Defensive Compounders|Health Care 5|6.58|241|18|23|
|Volatility Compression|Information Technology 6|7.18|241|13|25|
|Sector Rotation|Health Care 10|3.11|241|13|25|
|Legacy|Health Care 8|5.34|115|12|25|

Effective count = 1/Σ(weight²). Equal slots across eight lists give 155 unique tickers but 121.95 effective names, before issuer consolidation. Sector Rotation has only 3.11 effective sectors. The 17-feature complete-case rank correlation spectrum has participation ratio (Σλ)²/Σλ² = 9.54. This measures cross-sectional redundancy, not independent bets or effective return observations. Momentum and adjusted momentum correlate 0.955 (446). Pullback and legacy share 16 names (ρ 0.776, 177). Quality and Residual share seven (ρ 0.712, 284). Do not count overlapping memberships as votes.

## Locked archive and verification plan

The earlier writer allowed caller-provided hashes and unverifiable releases. The replacement in research/prospective.py has **no trusted keys installed**. OpenSSL Ed25519 synthetic tests use temporary independent keys. There is no production signer, vault, capture job or live database. A simulated receipt cannot establish actual independent retention.

1. Before activation require independent approval of the version, code and configuration digests, signed release pipeline, trusted synchronized clock, protocol and two separately controlled keys. Preserve the reviewed commit and lock dependencies. No CLI time override or user-selected trust roots. Revisions require new version and protocol approval.
2. Publisher independently verifies original bytes and point-in-time evidence, dated full roster including exclusions, per-source publication times and replay of scores. Sign canonical role-tagged JSON binding session, release times, all five hashes, temporal audit and full report digest. The writer verifies signatures, byte hashes, roster uniqueness and inclusion, selection and pins. It relies on the publisher for content truth and replay. Unavailable evidence blocks signing.
3. After close and before next open, independently retain the envelope and original files under separate credentials and write-once retention. Require vault-signed locked digest, source hashes, timestamp and identical envelope readback before SQLite insert. Same evidence retries return the original digest. Changed evidence conflicts. Preserve older signals tables separately. Vault must enforce first-write uniqueness per version/session even after local loss.
4. For activation rehearse clock rollback, old-key rejection, vault outage, concurrent retries and disaster recovery. Daily compare signed inventory with local rows including missed sessions. Quarterly restore into an empty environment, verify both signatures, rehash files, reconstruct membership and compare full rankings. Quarantine discrepancies. SQLite triggers alone cannot resist administrator changes. Missing independent storage, trustworthy publication and restored-proof review remain blockers.

## Forward-3.1 preregistration for review

* Start only after approval, at the first subsequent XNYS month-end close. Attempt every month-end for 120 consecutive months. Log missed dates and reasons without replacement. Freeze each model's top 25 and eligible universe at signal time. Fewer than 25 means no cohort for that model. No interim selection, weight changes or retrospective predictions. Extend and validate the calendar beyond 2030 before activation.
* Entry next session close. Exit 21, 63, 126 or 252 sessions after entry. Wait for the exit close and verified levels. Equal initial dollars, buy and hold, reinvest distributions on consistent total-return bases. Compare gross basket return minus SPY, RSP and equal-weight eligible returns over exactly the same dates. Report eligible minus SPY separately for universe context. These are cohort diagnostics, without a funded rolling strategy.
* Primary gross comparison. Descriptive cost scenarios at 5, 10 and 25 bp each side multiply terminal wealth by (1−c)/(1+c). Show equal costs for both legs and basket-only costs against frictionless comparators. No tax, borrow or impact estimates. No scenario selection. Cost and inference procedures are specified here for future implementation.
* Missing endpoint, unknown merger, halted or unpaid exit blocks the full matched comparison. Preserve ownership and list affected names. No dropping or substitution. Require adjudicated cash, conversions or documented zero recovery before resolution. Current helper rejects nonpositive levels. A separate verified settlement ledger is required before admitting total losses. Report pending, missed and unresolved counts. Withhold confirmatory conclusions for incomplete series.
* One final analysis after the last 252-session window. For each of 96 model × horizon × benchmark tests use mean monthly cohort difference, two-sided zero null. Jointly resample date vectors in 13-month circular moving blocks, 10,000 draws, seed 3101. Use percentile 95% intervals and centered absolute bootstrap tails with plus-one correction. Apply Holm familywise 5% across all 96, assigning unavailable tests p=1 for adjustment only. Preserve dependence across lists. Even 120 dates span roughly nine such blocks. Inference is fragile under persistent regimes. No out-of-sample claim for subsequent revisions.

## Checks executed

From the repository root with requirements-test.txt, OpenSSL 3, Node, Playwright and Chromium available:

~~~sh
python -m research.concentration > PHASE3_CONCENTRATION.json
python -m unittest discover
sha256sum -c tests/baseline.sha256
python -B dashboard_v2/build.py
node dashboard_v2/smoke.cjs
~~~

130 tests passed with the existing pandas warning at sp500_screener.py:266. Nine baseline checks passed. Browser checks passed at 1440, 390 and 320 pixels. The loopback response matched the rebuilt HTML. No independent production archive restore or live publication test was performed.
