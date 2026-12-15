# V2 release readiness · owner decision

Base `9530487`, branch `quant-dashboard-v2`. **Local frozen review ready. Producer integration and deployment blocked.** No workflow, hosting, production generator, legacy score or historical archive changes.

[Desktop](dashboard_v2/screenshots/1440.png) · [Comparison](dashboard_v2/screenshots/compare-1440.png) · [Phone comparison](dashboard_v2/screenshots/compare-390.png) · [Proposed exporter changes and contract](dashboard_v2/EXPORT_PROPOSAL.md)

## Run and inspect

```sh
python -B dashboard_v2/build.py
python -m http.server 8000 --bind 127.0.0.1 --directory dashboard_v2/dist
```

Open [overview](http://127.0.0.1:8000/#overview) or [comparison](http://127.0.0.1:8000/#company/MPC/CVX). Stop with Ctrl+C. Python 3.12 standard library only for the build. The standalone HTML requires no network requests.

- The comparison describes first minus second using displayed precision. MPC momentum is eight percentile points higher and pullback seven lower than CVX in this fixture. Quality, strength, value and growth use each company's own sector reference group. Reported risk flags are separate. Missing inputs stay unavailable. No recommendations, synthetic rankings or probabilities.
- Company histories remain unavailable. Sampled price points lack individual dates and verified share-class continuity. Current ticker lookups, SEC cache fields and the incomplete recovery archive cannot establish a historical company series. Require dated issue keys, effective mappings, adjustment basis and gap checks before displaying trends.
- The persistent warning reports source age, partial lists and mismatched coverage. It refreshes every minute and on tab visibility changes. Age uses the browser UTC clock, with four calendar days for daily data, ten for weekly and SEC cache, forty for monthly sources. The tracker date is the latest cohort and the study date is its observation end. Neither certifies job success. A stale build can still be studied offline. Do not distribute it as current.
- The baseline is the pinned [manifest](dashboard_v2/provenance.json). A build checks the reviewed projection, root event study and tracker against the recorded hashes and counts. HTML digests in the projection are checked against those pins. Rehashing the actual HTML additionally requires the four original saved pages via --pages. Original generator timestamps are unavailable. No file modification time substitutes for publication time.
- Optional producer mode reads six versioned exports with external pins. Invalid input causes nonzero exit and replaces generated preview files with unavailable states. Always check exit status and build in a fresh staging directory. Publication is never automatic. Legacy helper functions for projection are not standalone release validators.

## Watchlist decision

watchlist.py lines 31 and 203 cap the page at 40 of 69. daily.yml copies watchlist.html into the Pages artifact. No complete producer file was found in the workspace or reachable branch history. The local 69-row reconstruction still labels 40 published and 29 reconstructed. There is no authoritative evidence for the remaining identities. The validator requires a separately approved watchlist hash, complete counts and same-date published prefix agreement. The approval hash must follow human reconciliation. A disposable synthetic positive test exercises intake only. No production bundle has been approved or imported.

## Architecture and staged integration

1. **Current** — reviewed Git revision and immutable local inputs → offline validator → isolated static build → loopback review. Keep the deployment checkout and its permissions separate.
2. **Optional frozen preview** — after explicit approval, stage only the generated index.html and its checksum in an owner-controlled private artifact location. The owner downloads and opens locally or serves it on loopback. For a hosted interactive preview, use a separate access-controlled static origin behind existing owner authentication, TLS, explicit identity allowlist and a 48-hour expiry. No public fallback. No GitHub Pages changes, custom domain changes, workflow edits, third-party analytics or paid services. If authenticated hosting is unavailable, use the offline option. A public repository artifact or obscure URL is not access control.
3. **Producer trial** — only after separate approval, implement optional sidecars privately, preserve legacy bytes, obtain independent pins and run both builds side by side. Verify field units, nulls, expected counts, actual generation times, freshness, cohort matching and the full watchlist. Compare outputs on identical data. Reject incomplete releases. Do not silently switch to a different date.
4. **Future release** — require an independent deployment review, signed-off security and data rights, protected production branch and explicit owner decision. No authority to merge or deploy is granted here.

## Security and rollback

The standalone file embeds data. Anyone with the file can extract it. Confirm market-data redistribution, issuer data and weekly commentary permissions before sharing. Use least privilege, no production tokens, no secrets in HTML, private storage, short retention and no cross-origin access. Check both authenticated and unauthenticated paths, disable caching and directory listings, restrict framing and set nosniff. The current offline CSP permits inline scripts and styles. Require script hashes or nonces before hosting and verify the final HTML checksum independently. Content is escaped and JSON is embedded with less-than signs encoded. Never run downloaded producer JavaScript. Restrict the build runner to trusted paths and read-only sources. Hashes cannot prove authorship or input completeness.

For rollback, disable the preview route, revoke access, purge caches, expire artifacts and verify unauthenticated denial. For local builds stop the loopback server. Rebuild the prior approved revision and its matching inputs in a fresh directory and compare checksums before restoring any private preview. Keep the failed manifest and logs for investigation. No production rollback should be necessary. Previously downloaded files cannot be revoked.

## Verification checklist

Executed with Python 3.12.14, Node 24.22.3, Playwright 1.62.1 and Chromium 156. The saved HTML and checksum scratch paths below are outside Git. Use the default build without --pages when the original capture is unavailable.

```sh
python -B dashboard_v2/build.py --pages ../work/pages
sha256sum dashboard_v2/dist/{index.html,watchlist.json,provenance.json} > ../work/ready.sha256
python -B dashboard_v2/build.py
sha256sum -c ../work/ready.sha256
python -B -m unittest dashboard_v2.test_build dashboard_v2.test_release
python -B -m unittest discover -v
sha256sum -c tests/baseline.sha256
node dashboard_v2/smoke.cjs
```

- [x] 19 adapter and integration tests passed. The first producer trial exposed a legacy index hash lookup. Separating producer provenance corrected it. Cases cover six schemas, malformed dates, missing or inaccessible files, invalid pins, incomplete lists, changed raw bytes, mismatched tickers and invalidation of a previously successful output.
- [x] 115 Python tests passed overall. Nine baseline hashes matched. Existing pandas FutureWarning remains in sp500_screener.py line 266.
- [x] Saved HTML verification and default build produced identical HTML and both JSON outputs. Final HTML SHA-256 `4179a244091772f8a1797152905a357f03b105499984f6ccba1731e804e5263f`.
- [x] Offline Chromium passed at 1440, 390 and 320 pixels. Checks include the eight routes, comparison arithmetic, risk flags, partial watchlist, stale and missing fixtures, unavailable companies, mismatched dates and the actual malformed-build failure document. The final browser run followed a singular/plural alert text fix.
- [ ] Obtain complete authoritative producer inputs, independently verify all rows and protect the manifest approval process.
- [ ] Review accessibility with assistive technology, clock assumptions, mobile devices, authenticated access controls and rollback in an approved private environment.

## Owner approvals required

For a frozen preview approve the precise build checksum, partial-data disclosure, permitted data sharing, recipient list, delivery method and expiry. For hosted access additionally approve the separate private origin and security controls after review. For a producer-backed preview separately authorize the optional exporter changes and private run, supply the original complete export or contemporaneous inputs, and approve independently reconciled hashes. Any workflow edit, deployment, production integration or merge requires a subsequent explicit decision.
