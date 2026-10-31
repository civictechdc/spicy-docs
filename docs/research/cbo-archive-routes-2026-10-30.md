# CBO cost estimates from web archives: coverage of the 119th Congress (2026-10-30)

Ticket ss-7ovu, D9. Measures how much of CBO's 119th-Congress feed public web
archives hold, through the code this branch adds (`sources/web_archive.py`,
spicy-regs `transforms/bill_family_cbo.py`), before any table is described. It
replaces the "about 82 percent" figure, which no retained measurement backed.

## Inputs

* Feed: retained 119th per-Congress feed, raw object
  `910aab108ffb03d9be9aa5c7109dd35551ef7133cbc919eaa5c410848d2516d9`
  (432,572 bytes, 1,196 items dated 2025-01-10 to 2026-09-17; SHA-256 re-checked).
* Archive index: one Common Crawl index query per crawl and prefix
  (`www.cbo.gov/publication/*`, `www.cbo.gov/system/files/*`), each preceded by
  `showNumPages`, over the 22 crawls CC-MAIN-2025-05 to CC-MAIN-2026-43 that
  `collinfo.json` listed. Every answer was retained through spicy-regs
  `CaptureEvidence` into the central raw store (stage `cbo-archive-index`,
  publisher binding `cbo-web-archive`, policy `cbo-archive-route-q21/1`).
* Wayback CDX: one attempt (`cbo.gov/system/files/2026-`), answered
  `503 Temporarily Offline`, as on every attempt since 2026-09-20. Wayback adds
  nothing here, and its helpers were removed from `web_archive.py` until one of
  its answers has been retained and reviewed.

Nothing was requested from cbo.gov.

## Identity rule

An archived URL names a publication by the ASCII digits of its path,
`/publication/<digits>` with an optional trailing slash; scheme and query are
ignored (`?utm_source=`, `?index=` captures are the same page). A path of other
digits (Arabic-Indic `%DB%B5…` in CC-MAIN-2026-43) names none. This is
`spicy_docs.sources.cbo.archived_publication_id`. The rule explains the
planner's 137 against a validator's 145 for CC-MAIN-2026-43 alone: 137 drops
query captures, 145 keeps them; this measurement keeps them (145).

## Coverage

| Measure | Count | Share of 1,196 |
|---|---|---|
| Items with a status-200 archived page in any swept crawl | 946 | 79.1% |
| Items whose bill-plus-month PDF path is archived (status 200) | 239 | 20.0% |
| Union (page or bill-month PDF) | 951 | 79.5% |
| Items with a bill-month PDF but no page | 5 | 0.4% |

These counts include the second gap pass (below), which read CC-MAIN-2025-18's
publication pages (1,159 rows, one more covered item) and CC-MAIN-2025-08's
PDFs; the tables by month and crawl further down are from the first pass (945).
Bill-month paths name the item's bills as `cbo_feed_bills` reads them.
Re-derived with DuckDB `read_json` over the retained index answers and a regex
over the raw feed bytes (not the spicy-docs feed parser): 946 covered of 1,196
and 1,993 status-200 page captures of them.

By feed month (items, page covered, union):

| Month | Items | Page | Union | Month | Items | Page | Union |
|---|---|---|---|---|---|---|---|
| 2025-01 | 3 | 3 | 3 | 2025-12 | 29 | 27 | 27 |
| 2025-02 | 24 | 24 | 24 | 2026-01 | 45 | 34 | 34 |
| 2025-03 | 29 | 29 | 29 | 2026-02 | 122 | 85 | 85 |
| 2025-04 | 56 | 55 | 55 | 2026-03 | 58 | 32 | 33 |
| 2025-05 | 63 | 61 | 63 | 2026-04 | 86 | 62 | 62 |
| 2025-06 | 65 | 51 | 51 | 2026-05 | 78 | 50 | 50 |
| 2025-07 | 55 | 45 | 46 | 2026-06 | 46 | 43 | 43 |
| 2025-08 | 87 | 84 | 84 | 2026-07 | 54 | 39 | 40 |
| 2025-09 | 56 | 41 | 41 | 2026-08 | 112 | 59 | 59 |
| 2025-10 | 70 | 70 | 70 | 2026-09 | 27 | 20 | 20 |
| 2025-11 | 31 | 31 | 31 | | | | |

Feed items covered per crawl (a page can be in several): 2025-08 2, 2025-13 22,
2025-21 26, 2025-26 8, 2025-30 33, 2025-33 54, 2025-38 68, 2025-43 82, 2025-47
103, 2025-51 104, 2026-04 139, 2026-08 128, 2026-12 136, 2026-17 109, 2026-21
127, 2026-25 127, 2026-30 132, 2026-34 177, 2026-39 168, 2026-43 145. No single
crawl holds more than 177; the union needs them all.

Publication-index rows by status: 200: 23,604; 301: 600; 404: 60; 406: 30;
403: 16; 500: 11; 429: 8; 503: 4; 502: 3. The 403 rows are probably archived
DataDome challenges; the status filter and the card gate's body check are kept
as two separate checks. 1,938 distinct PDF paths are archived with status 200.

**Gaps.** Seven crawl-prefix answers stayed unread after the first pass's index
errors (502/504 twice, or 400 "connection aborted"). A second pass re-requested
only those seven (22 requests, 225 s): it read publication pages of
CC-MAIN-2025-18 and PDFs of CC-MAIN-2025-08; the other five answered 504 twice
again. Still unread: publication pages of CC-MAIN-2025-05, and PDFs of
2026-25, 2026-21, 2026-12 and 2025-21. The counts above are a floor; the
receipts name each refusal.

## Requests, bytes and time

| Step | Requests | Notes |
|---|---|---|
| Planner probes (2026-10-30) | 8 | outside this code |
| Sweep, run 1 | 22 | stopped on an uncaught 502 (fixed: spicy-regs 3c561b97); 17 answers retained |
| Sweep, run 1b | 95 | reused run 1's retained answers from the raw store; 66 answered, 29 failed 5xx attempts; 481 s wall |
| 20 publication pages (D12) | 20 | 38.8 s wall, 228,344 bytes |
| 20 estimate PDFs (D12) | 20 | 38.7 s wall, 3,570,388 bytes |
| Gap re-read (seven crawl-prefixes) | 22 | 2 read, 5 still 504; 225 s wall |
| Revision check (second captures) | 6 | 6 pages, 10.5 s wall |
| **Total** | **193** | cluster cap 200 |

Each count is the run's own `acquirer.request_count`. The evidence journals
cannot reproduce it: they hold every retained answer (123 in the first runs)
and one refusal per failed call, but not the attempts a successful retry
replaced, so a tally of journal events undercounts by the retries.

Retained in the raw store: 16,562,957 bytes in 123 captures, 82 distinct
objects (identical `showNumPages` answers share one). Peak memory of the sweep:
286 MB resident. The index answered 5xx on 34 of the 117 sweep requests; retries
are capped at two attempts per request so they cannot spend the capture reserve.

`showNumPages` answered 1 for every prefix of every crawl read, so the second
request per prefix bought no completeness this time; it is kept because a
multi-page answer read without it would be cut silently at page 0. A full run
can drop it for prefixes whose earlier crawls were one page, saving 44 requests.

## The route chosen, and what was not taken

* Common Crawl first: index rows name the WARC file, offset and length; a ranged
  GET returns the archive's own gzip member, which is retained as the original.
  The payload SHA-1 recomputed with stdlib `hashlib` over the stored payload
  equalled the archive's stated digest on all 46 records fetched. That is one
  independent check: the index row's digest and `WARC-Payload-Digest` are both
  Common Crawl's statements, so their agreement with each other is not a second.
* `cdx_toolkit` (named in the ticket) was not used: it makes its own `requests`
  calls, so its index answers would escape the run budget, pacing and the
  retained index bytes each receipt's `index_sha256` names. Direct GETs through
  `WebArchiveAcquirer` replace it; `warcio` 1.7.5 parses the WARC members.
* Wayback is not read: its CDX has answered 503 on every attempt, so no shape
  of its answer has been seen; its host is off the allowlist until one is
  retained and reviewed.
* The bill-plus-month fallback adds 5 items (0.4%) that have a PDF but no page.
  Rows come from the page's card, so those 5 are a counted gap here, not table
  rows; `match_rule` stays on the D12 review captures and is not a table column.

## Captures per publication, and whether they differ

Of the 946 covered items, 554 have status-200 captures in two or more crawls
(1,993 captures; median 2, most 28). Every one of those 554 has more than one
payload digest, so a digest cannot tell a revised estimate from a changed page
chrome. A bounded check fetched, for each gated card of the D12 sample with a
capture in another crawl, the earliest such capture (6 of 12 cards; the other
6 were captured in one crawl only) and compared every card cell: all 6 equal
the retained latest capture (17 cells each, 102 in all; gaps of 4 to 17
months, e.g. 61232 CC-MAIN-2025-13 against CC-MAIN-2026-34). No revision was
seen; the table reads the latest capture and records how many existed.

## A full run for the table (D13), not yet approved

The card columns come from the page alone: `pdf_url` is the page's own link,
and `pdf_archive_url` the index row already retained for that path, so no PDF
is fetched for the table.

* Index: a page-only run needs the publication prefix alone, read for 21 of
  the 22 crawls; CC-MAIN-2025-05's needs 2-4 more requests (with retries), or
  stays a stated gap. The four unread PDF prefixes do not block the table.
* Pages: 946 ranged GETs of the latest capture, 11.1 MB of members
  (sum of the latest capture's index length per item).
* About 950 requests: at the 1.94 s a request the sample ran at, about 31
  minutes, plus retries. Fetching PDFs too (the earlier estimate of about
  1,450 requests and 95 MB) is only needed to review cards against PDFs, which
  D12 did on a sample.
* A full run must look up each (WARC file, offset, length) in the raw store's
  receipts before requesting it, so an interrupted run resumes without
  fetching a retained capture again.

That run needs an owner-approved request budget above this cluster's 200. Until
then `cbo_estimate_cards` is designed (D13) but not built.
