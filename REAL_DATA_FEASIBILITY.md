# Daily evidence feasibility | Review checkpoint after 313bd32

**Hold real capture.** The 2026-12-15 UTC manual study found dated fields for 14 instruments but **zero independently reconciled total-return paths**. A later download can change the units of a field named Close. The required evidence for raw closes, action completeness, dated security identity, dissemination and rights is still missing. No real ranking, simulated investment outcome, prospective record or dashboard change was made.

## Read-only trial

The sample covers SPY, RSP, XLK, XLE and ten stocks spanning technology, energy, healthcare, banking, staples, industrials and communication services. We audited two retained, publisher-designated CC0 archives locally. No market feed was scraped or republished. We requested SEC Submissions and Companyfacts through the public API for each stock using current ticker-to-CIK leads. The two price windows and the later SEC availability check are separate. Today's issuer records were never joined to past prices for valuation.

[Machine-readable counts](REAL_DATA_COVERAGE.json) include archive hashes, SEC response hashes (Submissions then Companyfacts), accessions, acceptance times, split observations and matches. No price series are distributed. The code in [feasibility.py](research/daily/feasibility.py) only counts fields and checks price units.

* **J** is [Jackson Crow v2](https://www.kaggle.com/datasets/jacksoncrow/stock-market-dataset), Yahoo via yfinance, ending around April 2020. **E** is [Eric Stanley v13](https://www.kaggle.com/datasets/ericstanley/us-stock-market-history-data-csv), crediting Yahoo and IEX. Both carry uploader [CC0](https://creativecommons.org/publicdomain/zero/1.0/) declarations recorded in [sources.csv](recovery/sources.csv). Those declarations cannot establish upstream market-data rights or independent lineage. Restrict this work to metadata and counts. Obtain rights review for retention, derived commercial use and display before further integration.
* W1 spans 2019-10-01 through 2020-03-31. W2 spans 2023-09-28 through 2024-03-28. Each contains 126 XNYS sessions. J cannot supply W2. Counts below are unique expected dates with positive finite Close and Adj Close fields (individual field counts coincided). ETF zeros mean no matching rows under the requested ticker in the window. No duplicate symbol/session was counted. Missing action fields or rows cannot establish that no action occurred.
* The agreement column compares reported Close values within USD 0.01 on W1 dates. E dividend counts are dated event rows only. In the JSON, J20/E20 refer to W1, E24 to W2, and event suffixes are calendar years. Missing counter keys mean zero matching rows. Agreement is undefined without paired prices.

|Symbol|J W1|E W1|E W2|W1 agreeing|E dividends W1 / W2|
|---|---:|---:|---:|---:|---:|
|SPY|126|0|0|—|—|
|RSP|126|0|0|—|—|
|XLK|126|0|0|—|—|
|XLE|126|0|0|—|—|
|AAPL|126|126|126|0|2 / 2|
|MSFT|126|126|126|126|2 / 2|
|XOM|126|126|126|126|2 / 2|
|CVX|126|126|126|126|2 / 2|
|JNJ|126|126|126|126|2 / 2|
|JPM|126|126|126|126|2 / 2|
|KO|126|126|126|126|2 / 2|
|WMT|126|126|126|0|2 / 2|
|CAT|126|126|126|126|2 / 2|
|DIS|126|126|126|126|1 / 1|

### What the evidence supports

|Field|Direct or independent check|Assertion or unresolved item|
|---|---|---|
|Dates|Calendar membership and counts checked separately against exchange_calendars|No original trade timestamp, stale indicator or evidence of absence of vendor fills|
|Raw close|Eight stocks agree on 126/126 W1 dates. AAPL and WMT disagree on all 126 before split scaling.|No official as-traded close or complete adjustment history established for any series|
|Splits|SEC Companyfacts StockholdersEquityNoteStockSplitConversionRatio1 independently supports two ratios below|J price files lack action columns. E event dates alone cannot establish complete action coverage|
|Dividends|E contains 19 stock dividend rows per window. W2 also contains one WMT split.|No independent reconciliation of amount, currency, record/ex/payment dates, special distributions or ETF coverage|
|Adjusted close|Positive field counts as above|Unavailable vintage rules, adjustment factors, rounding history and reinvestment convention. No verified total-return level|
|Identity and release|SEC provides current issuer leads and acceptance timestamps|Historical issue/class intervals, publication receipts, source revisions and provider rights unresolved|

[Apple 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019320000096/) reports a 4:1 ratio with fact end 2020-08-28. E labels the split 2020-08-31. [Walmart filing](https://www.sec.gov/Archives/edgar/data/104169/000010416924000105/) supports 3:1 with fact end 2024-02-23. E labels it 2024-02-26. Both pairs span a weekend. Fact end and first trading day on a new basis are distinct concepts. Multiplying E's earlier Close by the respective SEC ratio restores 126/126 W1 matches for each. Applying the same split again to an already normalized series risks double counting. No adjustments were persisted.

## SEC availability and limitations

[EDGAR API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) and [fair access](https://www.sec.gov/about/developer-resources) govern access. The manual requests used an identifying user agent, sequential access and 0.6-second pauses. All 20 responses returned HTTP 200. The current ticker and CIK matched across the two files for 10/10. This verifies a current lookup only.

* Nine recent submission indexes contained a 10-K. Eight of ten issuers had a matching annual-end NetIncomeLoss USD fact on the selected accession. CAT lacked that exact match. The current XOM CIK 0002115436 had no 10-K in the inspected recent slice. Do not splice a predecessor. All ten had one matching DEI cover-share fact on the latest 10-Q or 10-K accession.
* No newer 10-K/A or 10-Q/A appeared ahead of the selected entries in the recent arrays. This is a limited metadata check. It cannot rule out older pages, restatements embedded in later filings or delayed publication. JPM's submission lists nine symbols, an ambiguity for this contract even if some represent other instrument types. A single listed ticker also cannot prove a single economic class.
* Independent dissemination timestamps, dated share-class mappings, verified common-basis shares and independent same-session capitalizations were unavailable. **Zero issuers cleared the full gate.** Acceptance, filing date and observed public release are separate. No real yields were computed.
* The synthetic SEC validator now checks accession uniqueness and form, aligned filing arrays, acceptance ≤ dissemination ≤ close, matching issuer/class, price and share count, validity interval, unique facts and positive cap within one cent of shares × price. Newer relevant forms or amendments through cutoff block the packet pending review. It rejects newer cover counts within an accession. Synthetic evidence now includes issuer, class, price and shares_count and Submissions tickers. It cannot authenticate a provider or establish absence of later amendments from a partial feed.

## Rights, alternatives and scaling

* [Yahoo terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) restrict automated collection without express prior permission. No direct Yahoo download was made. A software license for yfinance does not confer data rights. [Boris Marjanovic](https://www.kaggle.com/datasets/borismarjanovic/price-volume-data-for-all-us-stocks-etfs) declares adjusted prices through 2017 and lacks a raw/action pair suitable here.
* [Alpha Vantage documentation](https://www.alphavantage.co/documentation/) distinguishes raw daily OHLCV from the premium daily adjusted endpoint containing dividends and splits. Compact daily access covers 100 points, full history requires premium. [Support](https://www.alphavantage.co/support/) states 25 calls/day with an exception for verified projects. [Terms](https://www.alphavantage.co/terms_of_service/) specify personal noncommercial use absent written agreement. No entitlement or project exemption assumed. Neither a fully reproducible adjustment history nor archival/display rights were established.
* A 503-stock panel plus SPY, RSP and 11 sector ETFs requires 516 instruments, 65,016 observations per 126-session window and 130,032 per 252 sessions before actions. At one call per symbol and 25 calls/day, even one sweep needs 21 quota days, before retries or action queries. Compact history also falls 26 sessions short. SEC startup would require up to 1,006 requests for 503 distinct issuers, fewer with shared CIKs. The sample's roughly 48 MiB implies around 2.4 GiB at the same average size. Prefer SEC bulk archives and incremental updates after approval. No provider charge incurred. A dependable full-universe dollar cost is unknown pending permissible-use and data-quality quotes. No procurement authorized.

## Numerical and evidence contract

Previously, nonempty supplier files, hashes and boolean flags could allow a research manifest into the ranking path. Research mode now quarantines the panel. The CLI separates provider assertions, internally consistent row counts, independently reconciled items (empty) and unresolved items. It clears usable levels, closes and origins, blocks real SEC eligibility and rejects direct paired ranking. No self-declared field can grant independent status. The two documentary split checks above confer no automatic eligibility. Synthetic mode remains an explicitly local testing boundary and cannot prove the origin of user-supplied bytes.

For each leg i with unit initial capital, gross wealth Gᵢ is the equal-weight mean of terminal/entry levels, or the individual ETF ratio. With proportional buy and sell fees bᵢ and sᵢ on traded notional, net wealth Nᵢ = Gᵢ(1−sᵢ)/(1+bᵢ). Returns subtract one. Net excess is (Nₚ−1) − (Nⱼ−1). When both legs have identical fees, this simplifies to (Gₚ−Gⱼ)(1−s)/(1+b). Thus the old both-leg shortcut was correct under its equal-cost assumption. The new implementation computes every leg separately and exposes gross/net wealth, returns and fees for each scenario. Missing endpoints and unadjudicated zero wealth cannot enter the calculation.

Hand check with deliberately large fees: gross basket 1.10 at 10% each side gives 0.90 net. SPY at 1.00 free gives 1.00. RSP at 0.80 with 5% exit gives 0.76. Eligible at 1.20 with 20% entry gives 1.00. Excesses are −0.10, +0.14 and −0.10 respectively. These are fictional arithmetic fixtures.

## Reproducibility and decision

Run from the repository root with Python 3.11+ and requirements-test.txt. The local evidence directory contained market.zip, ericstanley.zip and trial/TICKER.sub and trial/TICKER.facts for each stock, retrieved from data.sec.gov/submissions/CIK##########.json and data.sec.gov/api/xbrl/companyfacts/CIK##########.json. Original files stay outside Git. Fresh API responses may differ. The feasibility script takes no network actions.

~~~sh
python -m research.daily.feasibility ../work > ../work/replayed.json
cmp REAL_DATA_COVERAGE.json ../work/replayed.json
python -m unittest tests.test_daily
python -m unittest discover
ruff check research/daily tests/test_daily.py
sha256sum -c tests/baseline.sha256
~~~

The coverage replay matched byte for byte. Nine daily tests and 139 total passed. The existing pandas FutureWarning at sp500_screener.py:266 remains. Ruff and nine legacy hashes passed. Frozen sampled-v1 SHA-256 remained e56ba77222b75227f83b06eaa68530f2dd468c169204e3f7076eec2a607c4b1a.

**Independent review required.** Before any activation, obtain documented usage and retention rights, original session evidence, separate action and identity reconciliation, independent dissemination and capitalization receipts, and full benchmark coverage. Require explicit approval for any new data service or capture change. Keep both recorders disabled for real inputs.
