# Phase 2 accounting review

**Decision — submit for independent synthetic review only.** Reviewed the package initializer, allocation, engine, metrics, validation, strategy contracts and all original portfolio tests at `0c2c12e` on `quant-dashboard-v2`. No historical evaluation, new signal, parameter selection or integration. The [engine guide](PHASE2_ENGINE.md) defines the revised API. The [adversarial suite](tests/test_phase2_review.py) uses invented inputs throughout.

## Reproduction and corrections

For the first two findings use the following at the base revision and again after correction.

```python
import pandas as pd
from research.portfolio.engine import Action, simulate
from research.timebase import exchange
d = exchange().sessions_in_range("2024-05-23", "2024-05-31")
p = pd.DataFrame(10., index=d, columns=["A", "B"])
t = pd.DataFrame([[1, 0], [0, 1]], index=d[:2], columns=p.columns)
for pay in (None, d[4]):
    event = Action(d[2], "A", "delist", cash=8, pay=pay)
    book = simulate(p, t, initial=100, bps=0, actions=[event]).net
    print(book.daily.iloc[2], book.shares.iloc[2])
```

| Severity | Finding | Change and test |
|---|---|---|
| High | Omitted pay previously meant immediate cash. With unknown availability the example acquired eight B shares. | Engine records the $80 claim, cancels and withholds complete NAV. Explicit same-day payment still buys eight. Two original fixtures now explicitly assert same-day availability. See test_unknown_availability and test_delist_dates. |
| High | Delayed proceeds produced a filled order with zero B shares. At $100,000 and 10 bp a residual of about 1.28e−13 dollars could even generate a tiny trade. | Reconcile fully allocated residuals to zero. Cancel unfunded positive orders, suppress comparisons for cancellations and never retry automatically. See test_fee_dust_cannot_fund_an_order. |
| High | Boolean False could encode a total loss. Unmodeled packages lacked dedicated issue codes. | Reject boolean terms. Bare unsupported markers quarantine the security and block any exposed book. Unknown consideration preserves unresolved units. Explicit numeric zero still realizes loss. |
| Medium | Liquid sizing was implicit at the API boundary. | Store and enforce liquid basis. With $80 of delivered stock and $20 unpaid merger cash, a half target holds $40 in stock, $40 cash and $20 due. NAV weight is 40% and turnover 40%. Total-NAV sizing would target $50. See test_liquid_merger. |
| High comparability risk | A caller could manually flatten a benchmark during the cash wait without identifying that choice. | compare computes and labels fully invested or entry-matched paths. The former default remains. Supplying opens for a close comparison fails. See test_timing. |
| Medium | Dropping May 28 from the fixture still allowed a two-row block interval. Holm accepted True and False as probabilities. | Require complete daily or month-end grids, reject boolean probability series and optionally validate the exact named family. See test_bootstrap_grid_and_reference and test_family. |

## Timing and reconciliation

1. The prior close sets a target. Accrue overnight return on prior cash alone. Release scheduled cash before opening. Apply actions to carried units before either auction. A new ex-day buyer has no dividend entitlement. A seller keeps the claim.
2. Known fixed dollars enter NAV at face on entitlement. Availability requires an explicit pre-open session. Later payment exchanges the claim for cash once. A date beyond the panel is valid within the exchange calendar. No cash credit arises from uncertain, contingent or unvalued terms. A merger delivers known shares immediately, including into existing holdings. A retired target cancels the entire basket even with a valid stale quote. Compulsory conversions stand.
3. Execute at the specified auction only. After a split, a missing purchase quote cancels the switch and leaves converted shares intact. Close marks determine end-of-day NAV. Missing marks suppress valuation and adjacent returns. Unsupported actions require corrected replay. No later price repairs an unknown entitlement.
4. In the benchmark test $100 earns 1% then 2% before entry. A synthetic index moving from 10 to 11 to 12 reaches $120 fully invested. Matched close wealth is $103.02. Matched open at 10 followed by close at 12 gives $123.624. Daily arithmetic excess on entry against a flat stock is zero at close and −20.4 percentage points at open. These are fixture identities only.

Seed 312 checks both auctions and both books with changing prices, partial cash, signed overnight rates, overlapping dividends and 37 bp net fees. Reconstruct volume from share changes at auction prices. Check fees, cash after purchases and sales, turnover including claims and closing wealth via pretrade value plus unpaid claims and intraday P&L less fees. This tests conservation independently of trade log totals. The separate fee example invests $100 from $101, then marks at $110, $90, $100 and $95. Reference checks use turnover 100/101, drawdown −2/11, CAGR (95/101)^(252/5)−1, Python statistics sample deviations, downside RMS over all five periods and linear_regression for beta and annualized intercept. Existing centered-residual HAC checks remain. No discrepancy required changing metric formulas.

## Statistical boundaries

For horizon h, a decision i exits at i+1+h. Inclusive assessment [a,b] permits decisions through b−h−1. Last train exit is a−embargo−1. Tests cover horizons 1, 5 and 10 with embargo 12 and the shortest viable assessment. No fold arithmetic change. Inputs must already respect publication and label availability. Later folds can reuse mature earlier assessments for training. Reserve a sealed holdout separately.

Circular blocks sample starts uniformly with replacement, wrap at the end, truncate the final block and use identical row indices across columns. A seven-month scalar reference checks the wrap and partial last block. This assumes approximately stationary dependence and introduces artificial end-to-start adjacency. Two blocks are a computational minimum only. For example, 60 overlapping monthly 12-month outcomes span roughly five nonoverlapping windows within 60 months. That is no estimate of effective sample size. Shared constituents, common shocks, persistence and expanding training sets further undermine independence. More bootstrap draws only reduce simulation noise. Specify dependence length and HAC lag sensitivity before evaluation. Neither five HAC lags nor marginal percentile intervals guarantee valid inference.

Deciles still precede label filtering. Missing labels can bias paired IC. Holm requires valid marginal p-values and a prespecified complete trial family. Omitting family validation leaves completeness to the caller. No correction recovers hidden trials. Allocation and candidate definitions remain unchanged.

## Verification and limits

Python 3.12.14 with pinned test dependencies. Executed from repository root.

```sh
python -B -m unittest tests.test_portfolio tests.test_phase2_review -v
python -B -m unittest discover -v
sha256sum -c tests/baseline.sha256
git diff --exit-code 0c2c12e -- recovery .github phase1 review '*.xlsx' '*.json'
```

49 focused and 94 total tests passed. All nine hashes matched and the protected diff was empty. The original 34 tests also passed separately. The first adversarial run had one error among 13 tests from mixed benchmark column types. Explicitly repeating the cash path across columns fixed the assignment. Two additional regression cases cover boolean losses and fee residue. Existing pandas FutureWarning at sp500_screener.py line 266 remains.

**Remaining blockers.** Exact fractional auction sizing, immediate trade funding and fixed face valuation are synthetic assumptions. No delayed share delivery, separate valuation curve, uncertain settlement resolution, fractional cash-in-lieu, spin-off allocation or contingent right pricing. The feed must flag missing events and guarantee pre-open availability and consistent benchmark adjustment bases. Entry matching does not replicate later cash exposure or costs. Historical identity, price and exit gaps remain under the separate recovery review. Independent approval is required before historical integration, optimization, Phase 3 or deployment.
