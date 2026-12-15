# Optional producer sidecars · proposed only

No generator or workflow has been changed. [contracts.py](contracts.py) is the executable V1 specification. Its LAYOUT and validate_data, validate_tracking and read_bundle functions define exact keys, types, nullable fields and consistency checks. The current HTML projection remains a separate frozen format. Never relabel a reconstruction as producer output.

## Wire contract

Each UTF-8 file is one JSON object with exactly these fields. No duplicate keys, NaN, infinity, boolean counts or implicit schema upgrades.

| Key | Requirement |
|---|---|
| schema | File stem plus .v1 |
| generated_at | Actual generation instant in UTC YYYY-MM-DDTHH:MM:SSZ, no future instant or day before as_of |
| as_of | Effective YYYY-MM-DD matching the payload date below |
| row_count | Nonnegative integer computed from the primary collection |
| expected_count | Independent producer control total before projection or display slicing |
| coverage | Only the literal complete passes producer intake |
| data | Object below. Preserve explicit JSON nulls where allowed. No credentials, markup, credentials metadata or unused raw filings. |

| File | Exact data keys | Primary count and effective date |
|---|---|---|
| technical.json | technical, equities, screens, breadth, hl, sector | equities length and technical |
| fundamental.json | fundamental, fetched, funds | funds length and fundamental |
| etf.json | etf, etfs | etfs length and etf |
| weekly.json | weekly | weekly.summary length and weekly.week |
| watchlist.json | watchDate, watchFund, watchTotal, watch, suggested, insider, rules, months | full watch length equals watchTotal, dated watchDate |
| tracking.json | snapshots | cohort count and latest recorded cohort date |

Field names match the normalized adapter in [build.py](build.py). For example, technical c is the published dollar close, sc the original score, mp and pp rounded percentiles, chg and mom percentage changes. ETF r1, r3 and r12 are changes in percent over 21, 63 and 252 sessions. px has 63 alternate close slots. Fiscal period and cache date are distinct from market date. Weekly text is unverified commentary. The tracking payload carries the original cohort schema, including optional on_hold. The watchlist months carry only date, ordered picks and 3M/6M done and days. Neither contract authorizes return publication. Unavailable measurements remain null, never zero-filled.

The separate review manifest is a JSON object with version equal to release.v1, files mapping the six stems (without extension) to lowercase SHA-256 hex of exact bytes, and approved_watchlist equal to the independently reviewed full watchlist digest. Keep this manifest outside producer write permissions. Digests establish equality only. An operator who controls both files and pins can forge approval. The preview runner must use a protected reviewed manifest, never a manifest supplied by the same untrusted upload. The pinned legacy event study remains a separate local input.

## Minimal changes for later owner review

1. Add an opt-in output directory parameter defaulting to disabled. Project existing in-memory payloads before HTML rendering. Keep the same raw calculations, rounding, sorting and existing output paths. Write fresh sidecars to a private per-run directory, with atomic rename after validation.
2. In sp500_screener.py project the existing full dashboard rows, screens, breadth and sector aggregates plus the ETF payload. In fundamentals.py use the complete company rows and cache dates. In weekly.py use the latest completed report only.
3. In watchlist.py immediately after sorting and before watch[:MAX_LIST], serialize every qualifying row using t, name, sector, close, score, Q and S. Copy watchTotal from len(watch), retain source dates, rules, complete insider metadata and the projected tracker statuses. Record the full suggested list separately within suggested. Leave MAX_LIST and the published page untouched. In track.py project the saved snapshots read-only, without rescoring, downloading prices or appending a cohort.
4. Require a second reviewer to reconcile source universe, rule version, eligibility, duplicates, order, scores, published prefix and control totals. For 2026-12-14, require 69 distinct rows and exact agreement with all 40 published projections. Investigate every difference against the other 29 reconstructed identities. A new date cannot confirm an older list. If the original unsliced rows or contemporaneous generator inputs no longer exist, keep the older list partial indefinitely.
5. Verify before/after legacy output hashes on identical private inputs and submit the exporter diff separately. No deployment or workflow permission follows from approval of this design.

## Local consumption after approval

```sh
python -B dashboard_v2/build.py --exports /private/bundle --manifest /reviewed/pins.json
```

Use a clean isolated checkout. Never use the UI dist directory as input. A producer build requires all six files, agreed daily dates and exact ticker alignment. Missing, mismatched or partial releases fail as a unit. Old but valid dated releases display stale warnings. They must fail a separate human freshness check before distribution. The frozen mode remains available by running without arguments. Its generated watchlist.json is a reconstruction artifact with a different contract. The previous --save interface was removed. --pages now only verifies saved HTML against the reviewed fixture.
