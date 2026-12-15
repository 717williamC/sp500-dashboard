# Phase 1 validation · research review required

**The fixed momentum screen did not show positive average selection excess on matched dates.** Its mean was −0.466 percentage points over 63 sessions relative to the eligible basket. The historical archive excludes many former members and may join unrelated issuers by ticker. This experiment checks methodology on a partial universe. It cannot validate a strategy for the complete historical index.

### Scope and historical evidence

I chose one diagnostic from the existing technical screens, top-quintile 12–1 momentum at completed XNYS month ends, January 2012 through March 2020. This is a retrospective event study. No portfolio, capital allocation, cash funding, reinvestment across cohorts, transaction costs or net performance is simulated. No alternative thresholds, models or horizons were selected on these results.

[Annual waterfall](phase1/coverage.csv) counts **symbol-months**, except distinct_symbols, which counts distinct raw strings among month-end constituents in each year. Membership changes wholly between sampling dates are outside the estimand. 2020 covers three signal dates only.

|Year|Member rows|Symbol links|Current marks|Eligible|Selected and entered|Resolved picks|
|---|---:|---:|---:|---:|---:|---:|
|2012|5,964|4,909|4,806|4,762|956|956|
|2013|5,964|5,019|4,914|4,885|980|980|
|2014|5,978|5,070|4,994|4,970|1,001|1,001|
|2015|6,009|5,216|5,146|5,116|1,029|1,029|
|2016|6,065|5,476|5,424|5,383|1,083|1,083|
|2017|6,071|5,613|5,580|5,567|1,120|1,120|
|2018|6,065|5,715|5,691|5,685|1,141|1,141|
|2019|6,060|5,885|5,874|5,836|1,172|1,072|
|2020 partial|1,515|1,509|1,506|1,494|300|0|
|Total|49,691|44,412|43,935|43,698|8,782|8,382|

The [exception ledger](phase1/exceptions.csv) records 5,279 absent stock files, 477 missing signal marks, 237 insufficient histories, 1,990 pending eligible outcomes and three unresolved exits. No failed pick entries or resolved zero/total-loss picks occurred. All 400 pending picks remain unscored. The absence of observed bankruptcies is a warning about sample coverage. Mapping means exact stock filename only. Dated and renamed symbols remain in the denominator. Coverage improving toward the archive end is consistent with survivor selection.

- Use the latest supplied membership set effective by each close. Require positive finite adjusted quotes on 253 consecutive sessions. Rank price[t−21]/price[t−252]−1 with averaged ties on a 0–100 endpoint scale, choose ≥80. This differs from legacy rank/N, daily sampling and its high-history gate.
- Assume entry at next session adjusted close and mark after 63 further sessions. No entry on a missing quote. Freeze the original cohort despite removals. Gaps preserve exposure and never imply a sale. A missing final price leaves an open unresolved observation. Only explicit dated settlement per adjusted unit can replace it, with zero cash interest thereafter. A price of zero alone is invalid. A documented zero settlement means −100%. No actual settlement feed was available.
- Form a fixed equal-weight buy-and-hold basket of all eligible names including picks. Require all legs and both ETFs on the same dates. Four of 99 months are pending. RHI lacks a usable endpoint for March 29, April 30 and May 31 2019 cohorts. Its cause is unknown. These three basket failures exclude 291 otherwise resolved picks from the common comparison. [92 complete dates](phase1/dates.csv) contain 8,091 picks. Complete-date exclusion itself can bias results.

### Benchmark and uncertainty checks

All numbers below are percentage points per 63-session event, equally weighted across complete signal dates. Returns in CSV files are decimals.

|Pick return minus|Mean|HAC standard error|Mean / SE|
|---|---:|---:|---:|
|Eligible universe|−0.466|0.621|−0.75|
|SPY|−0.014|0.387|−0.04|
|RSP|+0.187|0.404|+0.46|

Selection = pick mean less same-date universe. Timing = same-date universe less the equal-date opportunity mean. Their sum is excess over that constant baseline. Monthly selection occurs on every complete date, so average timing is mechanically zero with date weighting. Weighting dates by pick count instead gives −0.542 points versus the constant baseline, comprising −0.092 timing and −0.451 selection (rounded). This is a weighting diagnostic, distinct from the original daily pooled stock-day statistic. A synthetic sparse signal yields +5 points pooled with zero selection. No claim that the original published Edge was reproduced.

For inference, collapse securities to one paired observation per date. Use the square root of u′Ku divided by date count for the mean SE, with centered date means u and Bartlett K = max(0, 1 − session distance/64). This allows overlapping labels and preserves gaps. It does not correct long memory beyond 63 sessions, selection bias or prior multiple testing. No hypothesis promotion or independent-event p-values. The pooled and timing series share an estimated baseline and are descriptive only.

The full retrospective table includes boundary dates. For separate diagnostic labels, training outcomes must end before 2019, then validation starts after 63 embargo sessions. Among paired dates 80 are training, six excluded at the boundary and six validation. No fit or selection used those labels. Six validation dates are inadequate for independent confirmation. No period here is an untouched holdout. Any later changes require a new prospective freeze.

### Temporal and watchlist checks

Pinned exchange_calendars XNYS schedule uses local dates and UTC closes. Tests cover Good Friday month end, Memorial Day, January 9 2025 closure, missing session rejection and an early close. This verifies alignment to that calendar, without independent exchange-feed reconciliation. Dense ETF close targets first earn the return ending two rows later. On 100→110→99 the legacy one-row shift earns +10%, corrected exposure earns −10%. No production ETF simulation changed.

SEC snapshots accept a mapping from accession to aware public release timestamp by actual session close. Date-only observations require an earlier filing date. Missing or ambiguous publication evidence should remain excluded. No intraday SEC feed was fetched. Legacy extraction still chooses tags and restatements.

Shared watch_history and watch_live require aligned, unrounded, already as-of quality, flag counts and loss indicators. Use adjusted closes and 200 complete sessions for trend eligibility. At each completed exchange month i fit the legacy intercept plus three proxy factors over i−36 through i−1, subtract RF and standardize the sum of the final 11 in-fit residuals by their sample SD. Missing, late or rank-deficient factor windows invalidate the refresh. Carry the entire row until next month end, including missing cells. Re-rank daily among current members with a current mark and valid residual. Missing rank fails an active strict >20 or >50 filter. Quality ≥60, zero or one flag, explicit no loss and Stage 2 or uptrend are required. Risk requires Quality <40 and Stage 4. Synthetic live prefixes match replay. This preserves in-fit residual methodology and does not establish predictive residuals or parity of real input vintages.

### Reproduction and source lineage

Retrieved December 15 2026 UTC per execution host. Direct Yahoo chart requests returned rate limits. Used these public inputs without redistributing raw files. The replay rejects changed bytes.

- [fja05680 historical snapshots](https://github.com/fja05680/sp500/tree/a2430f2af0c79ddf0748e91de11bdeb1616ab5a7), reconstructed history, no announcement timestamps. SHA-256 36326709d46d6cd25834de5df457b16f5f96fad3a06b9beac28f7b88aa0b0d54
- [Jackson Crow archive](https://www.kaggle.com/datasets/jacksoncrow/stock-market-dataset), stock and ETF Adj Close, XNYS grid January 2010 through April 1 2020 including warmup. Dividend and split treatment assumed from field, unverified by issuer. SHA-256 072d36a18e3e2f675e7775fcd4ff1af6508a439dc7c39d73ce3be2b432f0f356

From repository root use Python 3.12.14. Only the downloads and installation need network. Test pins are separate from production.

```sh
python -m venv ../env
../env/bin/python -m pip install -r requirements-test.txt
../env/bin/python -m pip check
../env/bin/python -B -m unittest discover -v
sha256sum -c tests/baseline.sha256
curl -fLsS 'https://raw.githubusercontent.com/fja05680/sp500/a2430f2af0c79ddf0748e91de11bdeb1616ab5a7/S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv' -o ../members.csv
curl -fLsS 'https://www.kaggle.com/api/v1/datasets/download/jacksoncrow/stock-market-dataset' -o ../market.zip
../env/bin/python -B -m research.replay ../members.csv ../market.zip ../check
diff -r phase1 ../check
```

Executed in an isolated environment and froze installed versions. Initial expanded suite passed 23 tests, then 24 with the report reconciliation check. Existing pandas FutureWarning at sp500_screener.py:266 persists. pip check reported no broken requirements. All nine legacy hashes matched. Two runs of the final replay produced identical CSV files and console summaries. The initial exploratory replay preceded addition of eligible-outcome counts and event-weighted reporting. No model settings changed.

### Blockers before promotion

1. Obtain dated share-class identifiers, announcement-aware membership and historical sectors. Audit reuse, mergers and archive coverage beyond April 2020.
2. Reconcile missing exits with verified delisting proceeds and corporate actions. Quantify sensitivity to excluded members and incomplete dates.
3. Source public SEC dissemination and proxy factor vintages, verify accounting contexts and compare archived live inputs against historical watchlists.
4. Independently review the calendar, thresholds, missing-data policy and uncertainty design. Freeze prospective evaluation before considering model selection.
5. Production paths and workflow permissions remain unchanged. Review [the audit status matrix](AUDIT.md) before any integration. Phase 2 has not started.
