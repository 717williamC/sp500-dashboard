# Second-date integration | Availability check only

**Hold at the source gate.** On December 15, 2026, no complete vintage later than December 14 was available from the [published site](https://717williamc.github.io/sp500-dashboard/). All five data artifacts matched the prior capture byte for byte by SHA-256. The December 15 session had closed, but this check preceded the 22:30 UTC scheduled run listed in the [workflow at 82be157](https://github.com/717williamC/sp500-dashboard/blob/82be157/.github/workflows/daily.yml). The schedule does not guarantee a publication.

## HTTP evidence

Read-only GETs returned HTTP 200 and Last-Modified 2026-12-14 23:45:51 UTC throughout. Despite Cache-Control no-cache, reported Age was 473–474 seconds. A separate query-keyed index request at 21:35:35 UTC returned the same hash and Age 486. These observations describe the public responses only. They cannot establish origin freshness, first publication time or the contents of any private run.

|Artifact|Request start–end, December 15 UTC|SHA-256|
|---|---|---|
|index.html|21:35:23–21:35:23|bb607c98063420b61d037a10fd62b376884f8969956052c061aeca98f5269464|
|fundamentals.html|21:35:23–21:35:23|ea8666d7aeb8807e801709146c72e42a6c8cf69bc4092c02afbee640a41b039d|
|weekly.html|21:35:23–21:35:24|5b4281f2f0e633634929cdb501ea53c7871963eae727c09734799727e1615819|
|watchlist.html|21:35:24–21:35:24|87e995b3ef580e72c9c4bc3e67f14987b5cb4d6c1c87a5b8e00a8d0a61f33024|
|latest_screen.xlsx|21:35:24–21:35:24|b1a041c9f8fc248d78402b0197b0e3817b5e801ae3bb5483e2102cd05b131a59|

The HTML hashes match [dashboard_v2/provenance.json](dashboard_v2/provenance.json). The workbook matches the prior trial pin in [operational/trial.py](operational/trial.py). The temporary private capture retains bodies, headers and UTC start/end receipts. No raw artifacts were added to Git.

## Embedded source dates and availability

* Technical and ETF payloads both report December 14, with 503 stocks and 25 ETFs. The workbook's All Stocks sheet has 503 data rows.
* Fundamentals report 503 rows dated December 14, with a December 12 cache. The weekly page reports December 14 and contains 52 reports through December 11.
* Watchlist and linked fundamentals both report December 14. Only 40 of 69 watch rows and 40 of 50 risk rows are visible.
* Insider metadata reports complete for December 14, with four of four suggestions displayed. The underlying producer input is unavailable for independent inspection. Missing input must not be interpreted as zero suggestions. The embedded tracker still shows a December 10 cohort.
* The Pages packaging step publishes the market payloads embedded in HTML. It does not publish the standalone producer JSON files, full sidecar or tracking JSON. A retained file cannot establish a new vintage.

## Recheck procedure and decision

Use a fresh restricted directory for each check. For example, from the repository root:

~~~sh
umask 077
D=$(mktemp -d)
for f in index.html fundamentals.html weekly.html watchlist.html latest_screen.xlsx; do
  date -u +%FT%TZ > "$D/$f.start"
  curl -sS --max-time 25 -H 'Cache-Control: no-cache' -D "$D/$f.headers" -o "$D/$f" "https://717williamc.github.io/sp500-dashboard/$f"
  date -u +%FT%TZ > "$D/$f.end"
  sha256sum "$D/$f"
done
~~~

Check HTTP status and headers, decode the JSON following each literal `const D = ` with Python's JSONDecoder.raw_decode without executing scripts, and count workbook sheet2 data rows excluding the header. Compare effective dates and source hashes with the references above.

**No release advancement.** A later retrieval time is insufficient. Resume only with a later completed-session bundle and evidence for complete producer inputs. No producer executions, refreshes, ranking comparisons, browser or regression suites, scheduled workflows, recording or deployment were performed. December 14 remains the immutable comparison.
