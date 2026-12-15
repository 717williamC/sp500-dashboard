# Phase 1 independent review of a32bfc9

**Recommendation — keep Phase 2 on hold.** The event arithmetic reconciles. The history still contains future ticker labels, a confirmed alias collision and unresolved economic identities. Do not promote the sample to a portfolio research benchmark. No production path changed.

## 1 · Execution clock

Let C0 be the observed signal close. O1 and C1 are the next session's open and close. Returns are indexed by their ending session. For a flat-to-long decision the timeline is

|Convention|Decision and order|Fill|Who owns the gap C0→O1|First accrual under new decision|
|---|---|---|---|---|
|Signal close|Requires an order before observing final C0|C0|New holder|C0→C1. Diagnostic with hindsight for close-derived signals|
|Next open|Observe C0, submit before next opening auction|O1|Old holder|O1→C1|
|Next close|Observe C0, submit before next closing auction|C1|Old holder|C1→C2|

On reversal the old holder earns returns until the fill. Next-open gross growth multiplies the overnight and intraday growth factors with their respective holdings. It cannot be represented by shifting close returns alone. All quotes must share adjustment units. This is an ownership check with zero costs and idle cash yield, without NAV simulation.

**No off-by-one correction was needed in etf_exposure.** At row t, target[t−2] owns C[t−1]→C[t]. Calling etf_exposure(target).shift(2) would apply four shifts in total. The original legacy ETF code still applies one. The added etf_timeline starts flat and exposes each leg separately. etf_exposure leaves startup unknown until two decisions are available.

Hand fixture, May 23–31 2024, excludes Memorial Day. Closes 100, 110, 99, 198, 99, 108.9 and decisions 1, 1, 0, 1, 0, 0 yield next-close accruals after the initial row of 0%, −10%, +100%, 0%, +10%. On the first trade O1 = 105, so the signal-close convention earns 10%, next-open earns 110/105−1 and next-close earns zero that day. A missing scheduled session fails verification. The timeline stops on missing required quotes, with no synthetic exit or presumed fill. It does not model partial fills or pending orders.

## 2 · Settlement and share basis

The existing no-entry rule for a terminal date on or before the entry close was correct. The previous check rejected valid post-horizon events outside the quote panel. research/study.py now validates the effective session on XNYS. Only events strictly after entry through exit inclusive affect proceeds. A later event cannot resolve a missing exit. Gaps preserve the claim. A missing mark or vendor zero is unresolved, while explicit zero cash recovery is −100%. Cash terms must be independently documented per adjusted unit and remain idle after settlement.

Conversion now carries successor exposure to the horizon. For old and new raw shares per adjusted unit a and b, new shares per old share r and cash per old share c, value per old adjusted unit is a × (c + r × successor adjusted mark / b). A $100 entry converting 2-for-1 into shares marked $60 yields +20%. With a=b=0.5 and c=$10 the value is $125. Missing successor marks remain unresolved even with partial cash. Invalid ratios and in-window chained actions fail. These are synthetic checks. Real action terms, adjustment factors, fractional entitlements, cancellation versus payment dates and multi-leg distributions require independent records. A terminal flag on conversion ends the predecessor only.

## 3 · Historical identity and exposure

[Company-by-year inventory](review/missing.csv) covers every unmatched row. [Review annotations](review/identities.csv) are proposed explanations for missing filenames, never automatic price joins. A company may leave the index long before a transaction. A later merger does not prove why a vendor omitted a file.

|Primary triage category|Symbols|Member-months|
|---|---:|---:|
|Merger, acquisition or take-private candidates|87|4,284|
|Rename or successor ticker candidates|7|537|
|Missing class histories or class consolidation|3|201|
|Inactive, restructuring or liquidation candidates|6|169|
|Other complex reorganizations|4|88|
|Total|107|5,279|

Annual unmatched totals from 2012 through March 2020 were 1,055, 945, 908, 793, 589, 458, 350, 175 and 6. All 107 exact filenames are absent. No inference about availability at other vendors follows.

**Data acquisition priorities**

1. Brown-Forman B and Berkshire Hathaway B each miss all 99 dates. Both dotted and hyphenated names are absent. Obtain actual class histories. Do not substitute another class.
2. BB&T/SunTrust and CBS/Viacom each account for 190 paired company-months across two predecessors. Reconcile both legs before mapping to Truist or ViacomCBS. Jacobs adds 95 months. Each of these five names and both class B names spans all 92 complete dates. Each has a 45.82 bp one-name scenario width.
3. Celgene, HCP and Symantec each miss 94 dates. Retrieve merger consideration for Celgene and dated issue histories for the others. Investigate Baker Hughes (93) before using BKR across the earlier business combination.
4. Resolve the KORS/CPRI overlap first in any crosswalk. Both labels occur on 32 month-ends from January 2016 through August 2018. KORS lacks a file, so the baseline does not select that alias twice. Blind mapping would duplicate the same series. This review rejected that join.

The one-name width in the inventory is the average change in the fixed-pick spread between adding one missing reference leg at −100% and +100%, in basis points. Each affected date contributes 20,000/(eligible count + 1) before averaging across 92 dates. Widths are not observed losses and cannot be added.

A separate retrospective sensitivity re-ranked the unchanged screen after testing JEC→J, TMK→GL, HCP→PEAK, SYMC→NLOK, BHGE→BKR and FII→FHI. That added 479 file links, 384 current marks and 373 eligible histories. Mean selection changed from −0.46628 to −0.46997 percentage points across the same 92 dates. This small change tests only those six candidates. The scenario uses subsequent knowledge and is excluded from the baseline.

Identity leads come from the [historical changes table](https://en.wikipedia.org/w/index.php?title=Historical_components_of_the_S%26P_500&oldid=1391700274), [2019 change ledger](https://github.com/fja05680/sp500/blob/a2430f2af0c79ddf0748e91de11bdeb1616ab5a7/sp500_changes_since_2019.csv) and archive symbols_valid_meta.csv. History dates identify lookup rows, not effective settlement dates. Unverified annotations including later corporate events are research leads. No permanent issue IDs or documentary liquidation records were available in the replay inputs.

## 4 · Missing benchmark observations

RHI (Robert Half) has a final valid pre-gap mark on June 25 2019, then no usable mark until April 1 2020. This is a vendor coverage gap. RHI was in the eligible basket but never among the 97 picks on each affected date. No stale mark, interpolated price or inferred liquidation was used.

|Signal|Entry|Exit|Eligible|Observed-only selection, pp|Conditional range, pp|
|---|---|---|---:|---:|---:|
|Mar 29 2019|Apr 1|Jul 1|484|+0.307|+0.107 to +0.520|
|Apr 30 2019|May 1|Jul 31|483|+2.260|+2.057 to +2.471|
|May 31 2019|Jun 3|Aug 30|483|+3.049|+2.852 to +3.266|

[Date-level sensitivity](review/sensitivity.csv) uses decimal returns. Each date has equal weight. Four pending months remain excluded.

|Sample|Pick minus eligible basket, pp|Pick minus SPY, pp|Pick minus RSP, pp|
|---|---:|---:|---:|
|92 complete dates, 8,091 picks|−0.46628|−0.01385|+0.18740|
|95 mature dates, 8,382 picks, omit missing RHI leg and renormalize|−0.39244|+0.00454|+0.24150|
|95 dates, retain RHI weight under stress|−0.39876 to −0.38570|+0.00454|+0.24150|

The observed-only shift is +0.07384 pp. Most of the difference reflects inclusion of three favorable dates. For k missing reference returns and m measured returns with sum S, the stress reference is (S + k × r)/(m + k). The low spread uses r=+100%, the high spread r=−100%. These are conditional scenarios. Long-only upside has no finite universal cap. No hypothetical value is a reported settlement.

Expanding that stress to every unmatched symbol plus RHI produces **−11.1923 to +11.3906 pp** across 95 dates. This intentionally severe exercise assumes every unmatched label qualifies as an additional distinct benchmark leg while holding actual picks fixed. It excludes other insufficient or unpriced histories and cannot bound the fully re-ranked strategy. The wide range highlights unresolved selection risk.

## 5 · Independent numerical review

- Both ETF archives contain the same 2,579 valid dates as XNYS over the sampled grid. Month transitions derived from ETF observations reproduce 99 signal dates. This checks the pinned calendar against two series from a common vendor.
- A separate loop used only each trailing 253-mark slice for ranks, compared entry and exit positions i+1 and i+64, and reproduced annual counts, all 7,986 exception rows and 92 complete date means within 1e−10. No duplicate symbol within a sampled date or duplicate date in the paired sample was found. Repeated holdings across dates are intentional. Economic duplicates cannot be ruled out without issue IDs.
- The reconstruction found no forward return in signal arithmetic. **The sample is exposed to future information.** Archive file availability depends on later survival, membership history is reconstructed and labels such as AABA precede the Yahoo transition. Adjusted price vintages are unverified. Excluding incomplete dates conditions evaluation on subsequent data. Never describe this as a clean point-in-time sample.
- Independent lag-sum HAC used centered observations on the full session grid with zero score contribution on unsampled sessions. Bartlett weights 1−lag/64 reproduce the matrix SEs for eligible, SPY and RSP within 1e−14 at 0.620887, 0.386736 and 0.403514 pp. Tests also cover 1, 21 and 126 lags. No finite-sample correction or protection against longer dependence is implied.
- Training exits precede 2019. Validation starts after 63 embargo sessions. Independent exit-date checks reproduce 80 training, six boundary and six validation paired dates. No holdout or fitting. The pooled timing diagnostic uses the full opportunity mean and must stay outside predictive inputs.
- A seeded QR projection independently matches the 36-month least-squares proxy residual score to 11 decimal places, using the last 11 in-fit residuals and sample SD. Changing the skipped month close leaves the raw score unchanged. Prefix, missing factor and cutoff tests remain green. Actual proxy publication vintages and accounting inputs were not validated.

## Reproduction and release gate

Use the pinned Python environment and two hash-checked files in [Phase 1 validation](PHASE1_VALIDATION.md). Run from the repository root with a fresh output directory.

```sh
python -B -m unittest discover -v
python -B -m research.review ../members.csv ../market.zip ../review-check
diff review/missing.csv ../review-check/missing.csv
diff review/sensitivity.csv ../review-check/sensitivity.csv
python -B -m research.replay ../members.csv ../market.zip ../baseline-check
diff -r phase1 ../baseline-check
sha256sum -c tests/baseline.sha256
```

Executed 36 tests successfully. Nine legacy hashes matched and the replay reproduced the three original Phase 1 CSVs byte for byte. The legacy pandas downcasting warning remains. Initial checks exposed a year-index dtype difference, the KORS collision and a test window too short to mature a 126-session validation label. Normalized year types, excluded the ambiguous link and extended only the synthetic test calendar. No strategy settings changed.

Before moving forward require a dated issuer/share-class crosswalk, documented corporate actions and missing-quote evidence, a fresh replay with those corrections, and review of the forward validation design. No workflow, deployment, portfolio implementation or model optimization was performed.
