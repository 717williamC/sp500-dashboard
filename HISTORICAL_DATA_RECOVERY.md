# Historical data integrity and recovery

Review base `2e1d6ea` on `quant-dashboard-v2` · source snapshot 2026-12-15 UTC · research only

**Keep the historical sample restricted.** On the 89 dates common to both runs the fixed screen's mean selection excess changed by −0.02094 percentage points. Each run separately has 92 complete dates, but three dates changed places. The recovered sample still depends on retrospective membership and incomplete vendor histories. No optimization, net portfolio comparison or inference of investment skill is warranted.

## What changed

| Series | Complete dates | Mean selection excess, percentage points |
|---|---:|---:|
| Original archived comparison | 92 | −0.46628 |
| Recovered, own complete dates | 92 | −0.47699 |
| Original on common dates | 89 | −0.53772 |
| Recovered on common dates | 89 | −0.55866 |

The [stage-by-stage calculations](recovery/attribution.csv) and [date-level differences](recovery/stage_spreads.csv) use a fixed order. These effects depend on that order because additions change ranks and the benchmark together. All changes below are in percentage points.

| Change | Contribution |
|---|---:|
| Remove duplicate member labels while holding quote availability fixed | 0.00000 |
| Restrict successor history at merger boundaries | 0.00000 |
| Admit previously unmatched same-issue histories for KORS and post-combination BHGE | −0.01008 |
| Add outside price histories, including replacing RHI on one adjustment basis | −0.01086 |
| Applied cash settlements or share conversions | None |
| Difference from changing the dates included | +0.01023 |
| Overall difference between own-date means | **−0.01071** |

The date contribution is the own-date change less the common-date change. Corporate actions determined admissible identity windows. No newly documented payment could be applied to an eligible holding with complete supporting terms and price basis. The zero boundary effect on these dates says nothing about the economic importance of missing settlements.

### Unchanged experiment

January 2012 through March 2020 month-end observations. Require 253 consecutive positive adjusted closes, rank close[t−21]/close[t−252]−1 with average ties and 0–100 endpoint scaling, and select ranks ≥80. Entry is next XNYS close. The label ends 63 sessions after entry. Compare the mean pick return against the equal-weight eligible cohort frozen on the signal date. Weight complete dates equally. Missing exits stay unresolved, including after membership removal. No costs, capital simulation or subsequent tuning. Post-April 2020 data did not extend this event study.

[Annual counts](recovery/annual.csv) · [All dates](recovery/dates.csv) · [Exceptions](recovery/exceptions.csv) · [Security impacts](recovery/impact.csv)

| Measure | Original | Recovered |
|---|---:|---:|
| Member-months | 49,691 | 49,659 |
| Usable signal-date marks | 43,935 | 44,649 |
| Eligible member-months | 43,698 | 44,385 |
| Selected and entered | 8,782 | 8,922 |
| Mature resolved picks, including incomplete benchmark dates | 8,382 | 8,518 |
| Selected observations on complete dates | 8,091 | 8,235 |
| Pending picks | 400 | 400 |
| Mature unresolved eligible legs | 3 | 24 |

The original Robert Half file stopped reporting usable marks after June 25 2019 until April 1 2020. Replacing its entire series with a single adjusted vintage restores the March, April and May 2019 signal dates. The two sources have 2,385 shared pre-gap marks and 0.999979 daily return correlation over consecutive common observations. Some returns differ. No price-level stitching was used.

Eight recovered histories end November 10 2017. Their August, September and October 2017 cohorts lose all eight exit marks on each date. Four of the 24 unresolved legs were picks (Red Hat three times and Celgene once). All three dates are excluded in full. The remaining 5,010 member-months without marks and 264 with short or gapped histories stay in the exception report. Four signal dates have immature windows. No delisting loss was inferred from a file ending.

## Identity and evidence

[Verified crosswalk](recovery/crosswalk.csv) · [Action ledger](recovery/ledger.csv) · [SEC source hashes](recovery/evidence.csv) · [Dated identity checks](recovery/identity_checks.csv) · [Original unmatched inventory reconciled](recovery/unmatched.csv)

The initial crosswalk has 16 dated ticker records for 12 issue keys. Inclusive dates are conservative research-use windows inside the original replay, not assertions of listing inception or last trading day. The key combines issuer CIK and class within this bounded sample. A CIK alone cannot identify the issue. Reissues and ticker reuse require further issue-level work. The loader checks dates, issuer-specific SEC evidence against a digest inventory, class/key consistency and overlapping intervals by ticker, issue and vendor column. Manual filing review establishes the meaning of the evidence. No generic inference from a similar ticker or name is allowed. The fixed replay rejects reused crosswalk tickers and multi-source price splicing.

Verified status refers to the documented identity or event described. Vendor files are secondary observations. Correlation checks cannot establish identity, corporate-action completeness or original publication time. Inferred candidates are isolated. Unreviewed raw symbols retain baseline behavior for comparison and remain unverified, including symbols with exact price matches.

### KORS and CPRI

The [2013 10-K](https://www.sec.gov/Archives/edgar/data/1530721/000119312513239625/d494652d10k.htm) identifies KORS ordinary shares from December 15 2011. The [name change 8-K](https://www.sec.gov/Archives/edgar/data/1530721/000119312518362322/d653406d8k.htm) gives December 31 2018 for the name change and January 2 2019 for trading as CPRI. The [2019 10-K](https://www.sec.gov/Archives/edgar/data/1530721/000153072119000023/cpri0330201910-k.htm) confirms CPRI ordinary shares for the same issuer.

The reconstructed membership feed first uses CPRI on January 4 2016. KORS coexists through the August 2018 month end. Normalize premature CPRI labels to KORS, count the issue once and retain the union of listed dates. The underlying source error might conceal another omitted constituent. No replacement member is assumed. The older KORS file and archive CPRI have 1,485 common marks and 0.999997 return correlation. The 109 original label-months become 77 issue-months. Of 58 previously unmatched KORS rows, 32 duplicate the existing label and 26 gain a usable mark.

### Recovery priorities and unresolved cases

Of 5,279 unmatched member-months across 107 symbols, **712 gain a mark**, 32 are duplicate labels, 194 have a reviewed issue without a usable quote, 66 pre-combination BHGE labels remain unverified and 4,275 rows across 96 other labels lack verified links. The prior triage notes in unmatched.csv are hypotheses. They are not approved joins. The mark change across the entire sample is +714 because RHI restores ten additional marks and eight TFC/VIAC successor observations are quarantined.

| Security | Treatment and outstanding risk |
|---|---|
| Berkshire Hathaway B | All 99 months recovered. [2010 filing](https://www.sec.gov/Archives/edgar/data/1067983/000119312511048914/d10k.htm) documents BRK.B and the January 2010 split. Use Class B closes after that split. [2020 filing](https://www.sec.gov/Archives/edgar/data/1067983/000156459021009611/brka-10k_20201231.htm) confirms no cash dividends since 1967. |
| Brown-Forman B | 70 months recovered. [Nonvoting Class B](https://www.sec.gov/Archives/edgar/data/14693/000001469319000099/bfb-2019430x10kapril.htm) is distinct from voting A. Newer BF-B close data have an unspecified adjustment basis and remain outside the diagnostic. |
| BB&T and SunTrust | 70 months each. [December 2019 merger](https://www.sec.gov/Archives/edgar/data/92230/000119312519308844/d841243d8k.htm) changed BB&T to Truist and provided 1.295 shares for eligible STI common. No TFC backfill. A different vendor STI file starting in 2022 was rejected. |
| CBS and Viacom B | 70 months each. [CBS filing](https://www.sec.gov/Archives/edgar/data/813828/000119312519306334/d842322d8k.htm) distinguishes continuing CBS shares from the 0.59625 conversion of Viacom shares by class. No common successor history assigned to both. |
| Celgene | 70 months. [Closing consideration](https://www.sec.gov/Archives/edgar/data/816284/000110465919065939/tm1923405d1_8k.htm) included $50, one BMY share and one tradable CVR. [January 2021 termination](https://www.sec.gov/Archives/edgar/data/14272/000114036121000023/brhc10018575_8k.htm) cannot justify valuing the CVR at zero in 2019. |
| Baker Hughes | 27 previously missing BHGE marks. [2017 combination](https://www.sec.gov/Archives/edgar/data/1701605/000170160517000100/bhge-2017093010xq.htm) included one Class A share per old share and a $17.50 special dividend. Start July 6 2017, the first archived BHGE mark. [October 2019 ticker change](https://www.sec.gov/Archives/edgar/data/1701605/000095010319013957/dp114144_8k.htm) supports continuity to BKR only for the post-combination class. |
| Red Hat and Anadarko | 70 months each. [Red Hat](https://www.sec.gov/Archives/edgar/data/1087423/000095014219001516/eh1900894_8k-rh.htm) documented a $190 cash entitlement. [Anadarko](https://www.sec.gov/Archives/edgar/data/773910/000095015719000863/form8k.htm) documented $59 and 0.2934 OXY. Missing pre-deal years preclude applying these to a 2017 exit. |

Form 25-NSE entries were checked against SEC submissions metadata. Delisting notice, effective exchange, entitlement and actual payment are separate events. Further work needs historical issue identifiers, original announcements, price coverage through each transaction, fractional-share proceeds, distribution dates and historical CVR marks. No paid feed was used. If these gaps require licensed constituent or delisting records, request approval before subscribing.

## Coverage beyond the replay

[Source register](recovery/sources.csv) · [Price overlap checks](recovery/overlap.csv) · [Monthly coverage and missing symbols](recovery/extension.csv) · [Session counts](recovery/sessions.csv)

- Eric Stanley v13 provides an Adj Close field through July 3 2024. On June 28 2024, 497 of 503 historical member labels have a positive mark and 496 have 253 consecutive marks.
- Darkmatternet v260 provides 499 positive closes on December 14 2026, the latest completed XNYS session at collection on December 15 before close. Adjustment treatment is unspecified. The historical membership file ends August 18 2026. July 31 is its last complete month end, with 487 of 503 label matches and 484 complete histories in this vintage. No later membership was projected. December counts refer to the vendor panel only.
- Both extended inventories use symbol lookup and dot-to-hyphen formatting. They are exposed to current-list selection. No matched SPY/RSP extension was validated. Prices outside the original interval never enter that interval's return calculations.
- Raw inputs stay outside Git. Kaggle licenses are publisher declarations at retrieval, without independent clearance of underlying market-data rights. The membership file's redistribution license remains unconfirmed. SEC filings and dynamic submissions were read for evidence. Their hashes record retrieved bytes, not an assurance of future availability. No raw price redistribution or production use is authorized by this analysis.

## Independent audit and reproducibility

The vectorized replay was checked with a second date-by-date reconstruction in research/review.py. That path slices each 253-mark window, ranks independently, checks for duplicate IDs, indexes entry and exit directly and compares mature pick and universe means to 1e−12 absolute tolerance. All seven annual count comparisons agreed. The audit shares normalized inputs, so it cannot rule out vendor mistakes or undocumented identity changes. The baseline path matched the archived date set and selection series. Two separately staged runs matched all four input hashes and yielded byte-identical generated reports. All nine original artifact hashes matched. The baseline archive, phase1 and review files remain unchanged.

Use Python 3.12.14 and requirements-test.txt. Place privately obtained source versions under the filenames in sources.csv. The staging step checks every archive before use. From the repository root, with the pinned environment active, run

```sh
python -B -m research.recovery_inputs ../inputs ../private-stage
python -B -m research.recovery ../inputs ../private-stage ../comparison
for file in ../comparison/*.csv; do cmp "$file" "recovery/$(basename "$file")" || exit 1; done
python -B -m unittest discover -v
sha256sum -c tests/baseline.sha256
```

**45 offline tests passed.** The first new fixture used an exit price one row too late. Its hand calculation was corrected from 417 to 416 for entry 353 and a 63-session hold. The initial extension window also required a correction to 253 inclusive sessions. The final replay and checks use those fixes. The legacy pandas warning at sp500_screener.py:266 remains. No workflow or portfolio simulation ran.

**Next gate.** Review the case ledger and obtain independently verified histories across the November 2017 cutoff. Reconcile the 96 remaining unmatched labels and the old Baker Hughes identity. Require dated membership and common total-return benchmarks before extending the diagnostic. Keep the source archive and all before-and-after reports frozen for that comparison.
