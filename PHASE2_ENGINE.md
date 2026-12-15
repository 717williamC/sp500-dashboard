# Phase 2 · synthetic portfolio engineering

**Review boundary.** Original base `5df33be`, [accounting review](PHASE2_REVIEW.md) against `0c2c12e`, branch `quant-dashboard-v2`. The package takes in-memory synthetic inputs. There is no data connector, optimization, publication path or historical portfolio result. No provenance detector can identify arbitrary arrays. Keep historical inputs outside this package until independent approval. The recovery ledger and all legacy models, including Buy Score, stay frozen.

## Run the accounting example

All prices, cash flows and benchmark levels below are invented. The dates exercise the XNYS Memorial Day closure. This small example uses $1,001 so the first 10 bp charge is exactly $1. The default is $100,000.

```python
import pandas as pd
from research.portfolio.engine import Action, simulate
from research.portfolio.metrics import compare
from research.timebase import exchange

days = exchange().sessions_in_range("2024-05-23", "2024-05-31")
close = pd.DataFrame({"A": [80, 100, 110, 108, 54, 54]}, index=days)
targets = pd.DataFrame({"A": [1., 0.]}, index=days[[0, 4]])
events = [
    Action(days[3], "A", "dividend", cash=2, pay=days[5]),
    Action(days[4], "A", "split", ratio=2),
]
run = simulate(close, targets, actions=events, initial=1001, bps=10)
levels = pd.DataFrame({"SPY": [10, 10, 11, 11, 11, 11], "RSP": 10.}, index=days)
report = compare(run, levels, window=2)
table = run.net.daily[["cash", "receivable", "fees", "nav"]].copy()
table["shares"] = run.net.shares.A
table["gross"] = report.nav.gross
print(table.round(3).to_string())
```

Observed output rounded for display. Cash, receivable, fees and shares belong to the net book. Fees are daily dollars.

| Session | Cash | Receivable | Fees | Net NAV | Shares | Gross NAV |
|---|---:|---:|---:|---:|---:|---:|
| May 23 | 1,001 | 0 | 0 | 1,001 | 0 | 1,001 |
| May 24 | 0 | 0 | 1 | 1,000 | 10 | 1,001 |
| May 28 | 0 | 0 | 0 | 1,100 | 10 | 1,101.10 |
| May 29 | 0 | 20 | 0 | 1,100 | 10 | 1,101.10 |
| May 30 | 0 | 20 | 0 | 1,100 | 20 | 1,101.10 |
| May 31 | 1,098.92 | 0 | 1.08 | 1,098.92 | 0 | 1,101.10 |

The May 23 decision earns nothing on the move from $80 to $100. Ten shares earn $100 on the next close. The $2 dividend creates a $20 claim as the price drops to $108. A 2-for-1 split doubles shares and halves price. On May 31 the claim pays and the sale nets $1,078.92. The gross book held 10.01 shares before the split. Subtracting cumulative fees from gross wealth would miss the different number of shares.

## Contracts and accounting

- [Allocation](research/portfolio/allocation.py) accepts a security-indexed score snapshot or a daily score panel via `monthly(scores, count=25, method="equal", sectors=labels, cap=.25)`. Use complete, ordered, unique exchange-local XNYS dates including sessions without marks. Only completed exchange months generate decisions. Supply full dated sectors for a cap. A wholly missing monthly score row raises an error. Omit an instruction to hold. Send explicit zero weights to exit.
- Sort eligible finite scores descending, breaking ties by ascending stable string ID. Equal sizing uses 1/n across the selected names. Factor sizing uses positive scores divided by their sum, rejects negative scores and leaves cash if none are positive. Missing scores are excluded. Count is a maximum. By default the cap is off. With a cap, freeze binding sectors at the cap, preserve within-sector proportions and redistribute to remaining selected sectors iteratively. Infeasible capacity stays in cash. No backfilling from lower ranks or continuous cap enforcement. Drift, conversions or later changes in classification can exceed a target cap. Direct targets bypass selection and sector constraints.
- [Engine](research/portfolio/engine.py) takes raw, unadjusted dollar quotes and separate events for stable share-class IDs. Never pass adjusted stock prices alongside distributions. Use synthetic total-return levels for benchmarks. Opening quotes must use the same raw basis as closes. Targets are sparse dated fractions of post-fee liquid wealth. The simulation records weight_basis="liquid" (default and only supported value). A total_nav target would size against liquid wealth plus unpaid claims and can require borrowing. That mode raises ValueError even if current claims are zero. Unspecified columns mean zero. NaN, negative, duplicate, unknown and leveraged targets are rejected. Unavailable tradable successors must still have an explicitly named column, even if all marks are missing.
- Start flat. Accrue the supplied simple cash return on prior cash, collect scheduled receivables, apply pre-trade corporate actions, execute the prior close's instruction, then value at the close. Cash returns align to the session ending the accrual and begin at zero. Default zero represents unremunerated synthetic cash. No BIL history or implicit risk-free estimate. Cash earns one overnight accrual before either execution convention, with no intraday cash return.
- Next close is the default. Set `execution="next_open"` and pass aligned `opening` for an open fill. There is no automatic timing substitution. A signal on the last date remains in targets with no fill. Each instruction uses the immediately following session, never the next nonmissing quote. Existing shares bear the overnight move. A new open purchase earns that session's intraday return. A new close purchase first earns the following close-to-close return. Target-dollar fills assume an ideal simultaneous auction with fractional shares at the observed fill price. This assumes exact sizing at the auction, with no volume, spread, slippage or order-cutoff model.
- Gross and net books independently follow the same target fractions. The gross fee is zero. Net fee rate c = bps / 10,000, default 10 bp on both purchases and sales. For liquid pretrade wealth V, marked security dollars x and target fractions w, solve **L + c Σ|wᵢL − xᵢ| = V** by 64 bisections on [0,V]. The function increases because c < 1 and Σw ≤ 1. Buy or sell Δᵢ = wᵢL − xᵢ. Shares become wᵢL / fillᵢ and residual cash is V − ΣwᵢL − fees. No margin or tax. A fully allocated target clears rounding residue after reconciliation within 1e−10 × max(V,1). A positive instruction with zero liquid capital cancels with no_liquid_capital. A valid zero-volume instruction otherwise records unchanged. Calculations use floating-point dollars with a small rounding tolerance, without cent or lot rounding.
- Receivables are assets but cannot fund trades until paid. Daily NAV = cash + outstanding receivables + Σ(shares × raw close). Weights use marked dollars / NAV. No intervening weight reset. Turnover = Σ|Δᵢ| / pretrade NAV including claims. An initial full purchase is near 100% and a complete switch near 200%. No fee on residual cash or compulsory actions. Daily orders, issue flags, trades, weights and share quantities are retained for both books.

### Ownership and data failures

Use `Action(day, symbol, kind, cash=..., ratio=..., successor=..., pay=...)` on an effective exchange session. All events attach to pre-trade units. Dollar terms are per old share. Numeric zero is explicit. Omitted cash is unknown for cash-bearing actions, including a pure stock merger, which requires `cash=0`.

| Input | Accounting response |
|---|---|
| split | Multiply shares by positive new/old ratio. Reverse splits are allowed. |
| dividend | Recognize a receivable on the ex-session. The original holder retains it after sale. |
| merger | Deliver successor shares at ratio per old share, add to any existing holding and recognize the stated cash leg. Retire predecessor. |
| delist | Retire only with known proceeds. Explicit zero realizes total loss. |
| Unknown terms or unknown action | Preserve unresolved ownership, permanently flag the affected book, suppress complete cash and NAV and prevent trading until corrected replay. |
| Missing, zero, negative or infinite quote | Never use it as a zero recovery. Missing held close makes that NAV and adjacent returns unavailable. Shares persist. A later valid close may restore point valuation. |
| Missing required fill or retired target | Cancel the entire instruction, record the cause and retain the current book. No implicit retries. |

For fixed known cash, entitlement and face valuation coincide on day. No discount or interest accrues on claims. Explicit pay is the first XNYS session when cash is available before the open, including pay=day for immediate payment. A later date beyond the panel leaves a receivable. Positive cash without pay now records an undated claim, blocks trading and suppresses cash and NAV until corrected replay. Zero requires no pay. Boolean terms fail. For a cash-only retirement use delist. Stock delivery must be immediate. Separate delayed valuations, intraday availability and delayed stock delivery are unsupported. Use unknown if terms are unavailable at entitlement.

Use bare spinoff, contingent, cash_in_lieu or unknown markers for unsupported packages. They quarantine the ID from further use and freeze affected books with the original position unresolved. Quarantine is a safety restriction, with no assumed liquidation. Ambiguous same-day actions on a single issue, chained same-session conversions, conflicting retired IDs and invalid ratios fail validation. Multiple dates are supported. No spin-off baskets, CVRs, due bills, fractional cash-in-lieu or unsettled trade-credit model. Missing events cannot be detected from quotes alone. The caller must explicitly flag incomplete event feeds.

## Benchmark integrity and formulas

[compare](research/portfolio/metrics.py) accepts SPY, RSP and arbitrary named total-return level columns. Require exact ordered dates and positive finite levels. No inner joins, fills, substitutions or basket shrinkage. All comparators start at initial NAV. Default benchmark_mode="fully_invested" owns the index from the first close. For benchmark_mode="execution_matched", accrue the identical overnight cash path through the first actual net purchase session and invest once at that auction. For next_open pass a complete benchmark_opens panel on exactly the same total-return basis. Close matching uses that close. A matched level at t from entry e equals cash through e × close[t] / auction[e]. No first buy, invalid opens or unused opens fail explicitly. Matching covers initial timing only. Benchmarks stay invested thereafter without fees. The caller owns reconstitution and dividend basis. Mode, entry and auction travel with Comparison and summary and as pandas table attributes. Preserve summary alongside exports since CSV drops attributes.

The comparison rejects incomplete NAV, cancelled orders, unavailable risk-free returns, fewer than two daily observations and any zero NAV preceding a subsequent return. A documented terminal loss remains measurable. Undefined ratios are NaN. All reported rates are decimals. With n close intervals, annualization A = 252, portfolio return r, benchmark return b and supplied cash rate f, formulas are

| Metric | Definition |
|---|---|
| Daily return and excess | r = NAVₜ / NAVₜ₋₁ − 1. Excess = r − b. |
| CAGR | (final / initial)^(A/n) − 1 using a trading-year convention |
| Volatility | Sample SD(r) × √A |
| Sharpe | mean(r−f) / sample SD(r−f) × √A |
| Sortino | mean(r−f) / √mean(min(r−f,0)²) × √A, using all days |
| Drawdown | Minimum of NAV / running peak − 1, including starting capital |
| Tracking error and information ratio | SD(r−b) × √A and mean(r−b) / SD(r−b) × √A |
| Beta and regression alpha | OLS r−f = a + β(b−f) + error. Report β and arithmetic A × a, with A × Newey-West intercept SE. |
| Rolling excess | Portfolio trailing compounded return minus benchmark trailing compounded return, default 63 sessions |
| Annual return and turnover | Compound by ending calendar year, including partial years. Annualized turnover = total turnover × A/n. |

The Bartlett sandwich uses five lags by default, clipped at n−1, without finite-sample correction. For constant market excess or fewer than three return pairs, regression outputs are unavailable. No statistical interpretation is warranted from the short example.

## Validation and strategy interfaces

[Validation](research/portfolio/validation.py) is independent of execution. `folds(days, windows, horizon, embargo=...)` takes inclusive assessment windows. For the longest label horizon h, the decision at i fills at i+1 and matures at i+1+h. For window [a,b], training exits must be strictly before a−embargo. Evaluation decisions start at a and must mature by b. Embargo defaults to h and cannot be smaller. Later expanding folds may train on earlier matured validation observations. Keep a prospective holdout wholly outside this API. It does not fit, choose, tune or promote models.

- `monthly_factors` assigns completed month-end deciles before looking at labels using ceil(10 × (average rank − 0.5) / scored count). Ties stay together. Some bins may be empty. Decile mean and D10−D1 spread remain missing if required returns are absent. Monthly Spearman IC uses paired average ranks, requires at least three observations and variation on both sides, and reports paired and scored counts. Inspect coverage selection bias and the sample SD of monthly IC before any inference.
- `block_interval` returns seeded circular moving-block percentile intervals for column means, resampling contiguous date rows jointly, default 2,000 draws and 95% coverage. Require a complete ordered panel with at least two blocks. Use grid="daily" for complete XNYS sessions or grid="monthly" for consecutive completed exchange month ends and choose block length in observation units to cover overlapping labels and persistence. Calendar gaps and missing IC months require explicit resolution outside this helper. Intervals are marginal. `holm` adjusts the complete prespecified family of valid p-values by sorted cumulative maxima of (m−i+1)pᵢ, clipped to one. Pass family=trial_ids to require exact coverage. Boolean probabilities fail. This cannot undo undisclosed trials.
- [Candidate contracts](research/portfolio/strategies.py) preserve the six section 5 definitions under synthetic-v1. Inputs are favorable 0–100 ranks. Gates are externally supplied boolean snapshots. B requires positive M12_1 and price above SMA200. C requires positive 21-session return and price above SMA20. E is disabled. The contract reports coverage, eligibility, score, name and version. The fixed version requires 100% coverage, stricter than the plan's 80% floor. No partial-weight renormalization or V2 composite. Any modified weights require a new version. No live factors, legacy comparisons or Phase 3 implementation.

## Verification and independent review

Use Python 3.12.14 and the existing pinned requirements-test.txt from the repository root. No new service or dependency is needed. Original pre-review commands in the pinned environment

```sh
python -B -m unittest tests.test_portfolio -v
python -B -m unittest discover -v
sha256sum -c tests/baseline.sha256
git diff --exit-code 5df33be -- recovery .github phase1 review '*.xlsx' '*.json'
```

The focused suite passed 34 tests, the complete offline suite passed 79, and all nine baseline hashes matched. Intermediate suites of 20 and 28 also passed. The documentation example ran against the engine. An existing pandas FutureWarning remains in sp500_screener.py:266. No historical strategy or portfolio replay ran. Legacy offline tests include reconciliation of frozen reports.

- [x] Hand-check next-open and next-close timing, drift, both fee legs, partial cash, sector redistribution and residual cash.
- [x] Check split, dividend, delayed payment, merger, explicit zero, missing successor and retained unresolved ownership.
- [x] Check incomplete benchmark rejection, synthetic beta, independent centered-regression HAC, fold boundaries, decile ties, joint resampling and Holm adjustment.
- [x] Preserve production code, workflows, recovery ledger and legacy exports. The separate [recovery ledger](recovery/ledger.csv) remains unchanged. No new documentary evidence was collected on this engineering track.
- [ ] Independent review of order sizing, liquidity assumptions, data-failure policy and validation contracts.
- [ ] Resolve dated identity gaps, 96 unresolved labels, the 2017 history cutoff, 24 unresolved eligible exits, payment evidence, membership staleness and comparable benchmark vintages in the separate [recovery workstream](HISTORICAL_DATA_RECOVERY.md).
- [ ] Obtain explicit approval before historical integration, strategy evaluation, optimization or Phase 3.

**Ready for independent synthetic engineering review only.** See [review results and current test commands](PHASE2_REVIEW.md), including tests/test_phase2_review.py.
