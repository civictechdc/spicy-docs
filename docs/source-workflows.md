# Choose a source workflow

Choose the output first. SpicyDocs acquires source records and preserves their
provenance; the caller chooses the source and scope.

## Choose the output you need

| You need | Use | Keep and check |
| --- | --- | --- |
| An issuer's filing history and selected reported financial observations | The [SEC EDGAR reader](sources/sec-edgar.md), with numeric CIKs and explicit dates/concepts downstream | Retain submissions, overlapping advertised continuations and companyfacts; preserve accession, unit, period and competing observations. No latest-value inference. |
| Records with exact acquisition evidence and offline replay | `publish` a supported source for explicit dates, agencies, or product IDs | Keep the release, blob store, and artifact pin. `inspect` checks admission and reports outcomes; `verify` reconstructs records and failures. |
| Flat Parquet rows from a release | `publish-public-table` for Federal Register or Mirrulations | Keep the table pin and input release. Publication checks every row; `verify-public-table` checks admission. The library verifier also checks rows. |
| Exact metadata or original files from a caller-selected public publisher | `spicy_docs.transport.download.BoundedAcquirer` | Supply URL validation and byte bounds; optional public-site Zyte recovery uses the same request budget and blob writer. Dataset selection and recovery remain with the caller. |
| One indexed capture of a publisher file from the Wayback Machine | `WebArchiveAcquirer` with a `WaybackSelection` for the exact public URL and UTC day | Keep the exact CDX response and raw `id_` replay. The replay must match the selected row's payload SHA-1. Archive capture and retrieval times do not establish a publisher's release date or API revision. |
| Publisher catalog or native inventory facts from selected metadata | The [catalog metadata reader](sources/source-catalog.md), over pinned retained captures or an explicit refresh | Keep exact bytes, native fields, capture time, selected scope and errors. Listed items are advertised; collection-wide completion and covered periods require separate evidence. |
| Parsed dictionaries in an application that owns recovery | A Mirrulations, CourtListener or FEC raw reader | The caller retains input pins, failures, checkpoints, and completion evidence. A raw read has no release verification. |
| An immutable release of a retained OpenFEC committee, filing, candidate, legal-search or audit query | The [FEC profiles](sources/fec.md#publish-a-retained-committee-census) and existing publisher | Pin every capture, replay exact JSON, check page/count/ID membership, and retain observed-crawl scope. Other FEC families remain raw-reader inputs. |
| An immutable inventory of retained FEC bulk originals | The [bulk file profile](sources/fec-bulk.md) and existing publisher | Stream exact originals; retain every ZIP member, including duplicate names. Release counts mean files; the separate row profile counts positional observations. |
| An immutable release of positional FEC bulk rows or native filing records | The [row profile](sources/fec-rows.md) and existing publisher | Select one original/member and explicit syntax. Keep row coordinates, literal fields and separate filing-body references; financial interpretation remains downstream. |
| A bounded address or coordinate Census geography lookup | The [geocoder reader and retained profile](sources/census-geocoder.md) and existing publisher | Select the exact Census2020 benchmark/vintage; retain complete input/response evidence, native precision and codes, and explicit matched, unmatched, ambiguous, refused or conversion-failed outcomes. |
| Literal official federal election workbook rows | The [FEC election-results reader](sources/fec-election-results.md), over a selected retained workbook | Check original digest, result title and reviewed headers. Keep every worksheet row and cell; downstream applications interpret election stages, rounds, ballot lines and overlapping appendices. |
| Selected ACS five-year county estimates, errors and annotations | The [ACS reader and retained profile](sources/census-acs.md) and existing publisher | Bind one vintage/state, preserve literal cells and metadata, and join split requests by geography before exact offline replay. |
| House Statement of Disbursements CSV links and normalized rows | The [House CSV reader, normalizer and index scraper](sources/house-disbursements.md) | Select actual links, retain exact captures and correction evidence, normalize values without merging records or totals, and keep unresolved date issues visible. |
| House financial-disclosure filing lookup and selected native periodic transaction reports | The [House index and PTR readers](sources/house-disclosures.md) | Preserve every index category and occurrence; select exact P filing originals separately. Keep blank ownership, brackets, amendments, page continuations and explicit image/layout refusals. |
| House and Senate disbursement report PDF links | The [House](sources/house-disbursements.md) and [Senate](sources/senate-disbursements.md) index readers | Retain every full-report and part anchor with literal period context, source coordinates and any stated package identity; acquire originals separately and reconcile incomplete dates with pinned evidence. |
| Public Senate electronic transaction filings for a declared submission year | The [Senate eFD reader](sources/senate-disclosures.md), using the supported public agreement/session | Retain complete search pages and each selected HTML report. Preserve paper links as unsupported, original/amended UUIDs separately, literal ranges and blank markers. Refused access never means an empty year. |
| Native House and Senate disbursement ledger pages | The source-owned [House](sources/house-disbursements.md) and [Senate](sources/senate-disbursements.md#read-complete-native-ledgers) PDF readers | Select original full reports or qualified historical parts; retain every page and native word, exact money, raw cells, continuation witnesses, corrections and explicit unread content. Source retention and page visitation do not prove image/table completeness. |
| Disbursement financial and mailing summaries | The [House](sources/house-disbursements.md) and [Senate](sources/senate-disbursements.md) summary readers | Select reviewed original pages; preserve repeated rows, signed values, blanks, units, printed periods and amendment labels. Summary amounts remain separate from ledger payments. |
| Selected scanned House disbursement pages | The [House OCR association reader](sources/house-disbursements-ocr.md) with the maintained extraction API | Retain exact rendered inputs and model responses; associate unique measured rows, keep unresolved content explicit and qualify against independent original-image review. |
| Selected Senate image ledgers | The [Senate OCR association reader](sources/senate-disbursements.md#read-selected-image-ledgers) with the same extraction and image-evidence helpers | Bind model lines to unique measured monetary occurrences; preserve raw dates, local context, source gaps and separate normalization evidence. |
| Treasury debt balances and Monthly Treasury Statement source rows | The [Fiscal Data reader and retained profile](sources/treasury-fiscal.md) and existing publisher | Select an exact endpoint/date, retain literal cells and complete page evidence, and leave units, budget periods and signs to the downstream interpreter. |
| Selected IRS nonprofit filing-index rows and original XML | The [IRS Form 990 reader](sources/irs-form990.md), over retained official annual indexes and monthly ZIPs | Keep EIN, filing identity, submission year, tax period, version and exact XML positions separate; financial and schedule interpretation remains downstream. |
| Foreign-assistance recipient/fiscal-period/measure summaries | The [country-summary reader and retained profile](sources/foreign-assistance.md) | Retain the complete CSV and dictionary; preserve native recipients, measures, fiscal periods, dollar bases and revisions. Reporting finality and an unstated constant-dollar base stay unknown. |
| Complete Grants.gov daily export snapshots | The [Grants.gov profile](sources/grants-gov.md) and existing publisher | Stream one pinned dated ZIP, preserve literal fields and XPaths, and treat an empty snapshot as observed-empty, never as absence. |
| Source-stated Grants.gov lifecycle status | The [bounded status reader and retained profile](sources/grants-gov.md#bounded-lifecycle-status-observations) | Select an explicit search2 population, retain every POST response, reconcile offsets/counts/IDs, and keep status observation times separate from daily XML. |
| Selected FARA registrants, foreign principals and historical filing metadata | The [production bulk reader and retained profile](sources/fara.md) and existing publisher | Pin exact exports and native registration numbers; preserve duplicate observations, absent/empty values, source coordinates and missing principal entity IDs. Acquire filing PDFs separately. |
| FJC Article III judge biographies | The [FJC flat-export reader and retained profile](sources/fjc.md) and existing publisher | Read one complete pinned CSV, preserve every literal field and repeated service group, and retain exact CSV record numbers and byte spans. Court/person matching and appointment/service interpretation remain downstream. |
| A declared GSA property and lease inventory pair | The [GSA IOLP reader](sources/gsa-iolp.md), using retained catalog metadata and workbooks | Select matching dated buildings/leases distributions, retain literal cells and native keys, and keep filename timing separate from capture time. GSA inventory is not government-wide FRPP. |
| CMS annual provider utilization and payments | The [provider CSV reader](sources/cms-provider.md), over pinned retained originals | Resolve one exact release with the shared CMS controls, exhaust the CSV into an atomic destination, verify header/count/hash, and leave units and suppression interpretation downstream. |
| SAM public notice and detailed exclusion observations | The [SAM public file and API readers](sources/sam-public.md) | Select an exact public file or bounded agency/date API query; preserve native IDs, literal fields, repeated observations and complete source evidence. Entity registrations and spending remain separate. |
| Native hospital cost-report records and worksheet cells | The [hospital cost-report reader](sources/hospital-cost-reports.md), over one pinned CMS-2552-10 fiscal-year-start 2010 ZIP | Keep every RPT/NMRC/ALPHA row, report version and exact byte coordinates. Downstream code selects measures and interprets units; unavailable superseded filings remain a source limit. |
| CMS annual drug spending rows | The [versioned CMS reader and retained profile](sources/cms-drug-spending.md) and existing publisher | Resolve DCAT-US 3 series/releases, retain original metadata and literal pages, and leave manufacturer aggregates and spending interpretation downstream. |
| Literal NPPES provider cohort or sidecar observations | The [offline NPPES reader](sources/nppes.md), over exact pinned CSV members or excerpts | Preserve literal cells, repeated sidecar rows and source coordinates. The retained weekly excerpt supports observed changes only; current directory and sidecar lifecycle acceptance remain held on the exact source and V2 documentation. |
| CMS Open Payments summaries | The [release-bound DKAN summary reader](sources/cms-open-payments.md) | Select one program year/publication, retain every literal page and native occurrence, and keep summary levels, payment categories and research associations separate downstream. |
| Literal USAspending award transactions from one retained full ZIP | The [monthly inventory and transaction archive reader](sources/usaspending-monthly-files.md#read-a-retained-transaction-archive) | Pin one archive version, retain every native CSV cell and row/member coordinate, and refuse malformed or mixed-grain input. Agency/year qualification, money, revision policy and table generation belong to SpicyRegs. |
| OFAC SDN or consolidated enhanced export | The [OFAC reader and retained profile](sources/ofac.md) and existing publisher | Select one exact ZIP, preserve ordered entities and snapshot dictionaries, and keep native IDs, capture time and publisher date separate. No name matching or legal inference. |
| Complete GovInfo MODS metadata | The [MODS mapping](sources/govinfo-metadata.md), available with annual CFR edition capture | Keep the original response and mapped package/constituents. Repeated fields, attributes and unknown extensions survive; advertised links remain unfetched. |
| GovInfo preservation metadata and a selected file's digest check | The [PREMIS reader](sources/govinfo-premis.md) and comparison API | Keep both exact captures. Every metadata object survives; only an unambiguous file location and supported digest can establish byte consistency. |
| The body of one committee report, hearing, Record issue, congressional document, directory or bill text | The [GovInfo body routes](sources/govinfo-bodies.md), by package id | Keep the summary, MODS and body captures. The package MODS states which renditions exist; an unoffered format redirects to a 200 error page and is refused, never recorded as absence. |
| Every field an appropriations committee's own press-release feed states | The [press-release source](sources/press-releases.md), keyless | Keep the exact channel and item bytes; identity is proved by checking the channel `<title>`/`<link>`, never the request URL alone. |
| One bill version's parsed sections, or the diff rows between two versions | [Bill tree and section diff](sources/congress-bill-tree.md), over already-acquired bill text XML | Keep the dropped-element inventory beside the sections. The diff engine is the pinned DeltaTrack dependency behind the `bill-diff` extra; without it, both modules still import and refuse by naming why. |
| Recorded House and Senate roll-call votes, tallied, with every member's vote | The [vote readers](sources/congress-votes.md), by chamber, Congress, session and roll number | Keep the exact XML and its receipt; identity is proved against the locator, an empty roster refuses, and Senate members resolve to bioguide ids through the legislators crosswalk. The archive floors are the 101st Congress for both publishers. |
| Literal third-party congressional scorecard tables | A [publisher reader](sources/scorecards.md) with `ScorecardContext` | Select an edition and retain acquisition captures; the reader proves a complete source-defined snapshot. The caller owns scheduling, private PDF observations, identity resolution and publication. |
| One public law, one statute compilation, or a whole bulkdata zip of either | The [USLM routes](sources/uslm-laws.md) | Keep the exact XML or zip and its receipt. Native identity is proved per file; law text yields native sections plus a main-body remainder, while compilation currency stays as the compiler wrote it. |
| Exact pages of a publisher list query with declared counts checked | The [list routes](sources/listings.md): Congress.gov, GovInfo, GAO feed, Month in Review, major-rule listing and old major-rule index, LDA, CourtListener, SAM.gov, USAspending, FCC ECFS | Keep every page's bytes; the walk refuses to end early or inconsistently. A count is that day's statement, and zero is not absence. |
| One Unified Agenda edition with every record proved, or its citations and timetables | The [Unified Agenda route](sources/unified-agenda.md) and its projection | Keep exact XML and any repair receipt; only the two hash-qualified 2004 originals permit the historical in-memory repair. Other malformed bytes refuse. |
| A U.S. Code title at a release point, an annual archive, the Popular Name Tool or Table III | The [U.S. Code routes](sources/uscode.md) | Keep the exact zip, page or bulk file; identity is proved from each title's own meta, never its file name. |
| A Supreme Court term index and the opinion PDFs it states | The [Supreme Court route](sources/supreme-court.md) | Keep the index render and each PDF; links are byte-exact revision tokens and the index is a live render. |
| Every recommendation GAO lists as open, from its recommendations database | The [GAO recommendations reader](sources/gao-recommendations.md), one Zyte request | Keep the exact CSV and its receipt; a changed header or a cut export refuses whole. The export lists only open recommendations, so a host accumulates it, and it redacts the directors' phones from anything it publishes. |
| A CRS, GAO, regulations.gov or CBO document PDF | The [CRS files](sources/crs-files.md), [GAO files](sources/gao-files.md), [regulations.gov API](sources/regulations-gov-api.md) and [CBO](sources/cbo.md) routes | Keep the exact bytes; every PDF is proved by its magic, its trailer and the final URL, plus each publisher's own completeness witness. |
| Text and observations from retained PDFs or images | The [extraction API](extraction/pdf-extraction-api.md), with the Docling default or an explicit page strategy and backend | Retain source bytes, metadata, body blocks and raw observations separately. Model output is derived evidence; extraction does not publish a source release. |
| Inspection text from retained markup with reviewed encoding or plain literal-entity issues | The explicit [markup recovery candidate helpers](extraction/markup-recovery.md) | Keep original bytes, chosen policy, exact edits and a separate candidate. Strict reread does not qualify content or change ordinary reader policy. |
| GPO print artifacts stripped from extracted bill or report PDF text, before any text-driven parser reads it | [GPO text normalization](extraction-gpo.md), a post-extraction step over `DocumentExtractor` page text | Keep the `GpoCleanupRecord` beside the normalized pages; gated on page-level evidence (a gutter line number), never applied unconditionally. |
| Source fields from retained FOIA XML or Oversight.gov report pages | The [agency-report readers](sources/agency-reports.md) | Native XML elements remain traceable; HTML descriptions and recommendation tables stay separate from metadata. Linked originals are acquired independently. |
| Administration statements linked to bills, with selected archived PDFs | The [administration-policy reader](sources/administration-policy.md), by commit and administration | Keep complete metadata captures, explicit many-to-many bill links, unidentified-bill statements, rescission fields, and separately selected PDF captures. |
| Historical presidential veto totals | The [Senate summary reader](sources/historical-vetoes.md), over one dated retained HTML capture | Keep literal administration spans, merged category headers, footnotes, total row and original-byte locators. Per-president documents and per-term splits are separate scope. |
| White House action-page versions missing from selected official-document delivery | The [White House reader](sources/white-house.md), with explicit category pages and article URLs | Keep exact HTML, native category and dates; refuse unfinished windows and leave possible official-document equivalence unresolved. |
| Historical Inspector General report metadata and original-file locators | The [Inspector General archive reader](sources/inspectors-general-archive.md), over retained report JSON | Keep every source field and declared asset; archive membership and downloaded originals are checked separately. |
| A selected publicly posted Executive disclosure and qualified Excel Form 278e Parts 2, 5, 6, and 7 | The [Executive disclosure route](sources/executive-disclosures.md) | Keep exact PDFs, access outcomes, native cover metadata, page-scoped row keys, endnotes and amendment state; Route B requires explicit `accepted_terms=True`, while Form 201, CAPTCHA challenges, unreviewed Integrity/278-T layouts and scanned PDFs refuse explicitly. |

Use the [CLI commands](cli.md), [raw-reader APIs](sources/raw-readers.md), or
[offline GAO example](../examples/offline_release.py). The example requires no
network or credentials and leaves inspectable output.

## Know what each source supplies

| Source | Input | Captured result and coverage limit |
| --- | --- | --- |
| [Federal Register](sources/federal-register.md) | Inclusive publication dates, optionally executive orders only | Exact API responses, literal presidential attribution/history, and body links. Two consecutive crawls agree within the selected scope; no frozen publisher-wide version is established. |
| [Mirrulations](sources/regulations-gov.md) | Agencies, collection, dates | Exact JSON objects and selected documents, dockets, or comments. Date selection follows live listing acquisition; objects are pinned individually. |
| [Community comments](sources/public-comments.md) | Agencies | Exact Parquet parts and rows. Discovery stops at the first missing numbered part; later parts are unrequested. |
| [FEC](sources/fec.md) | Explicit API filters, bulk prefixes, sitemaps or selected originals | Metadata and retained responses; linked bodies are acquired separately. Committee, processed-filing, candidate, legal-search and audit profiles can seal one pinned observed query. The bulk profile seals selected original files and ZIP member inventories; the row profile seals selected positional streams. Raw-reader output and other families do not automatically become releases. |
| [GAO](sources/gao.md) | Product IDs | Exact HTML, product identity, and one literal publisher topic per page; readers state a product's recommendation and matter counts, page count and subject terms, and a major-rule report's agency, RINs and Federal Register citations from its letter. Other products and linked report files are outside the capture. |
| [Congressional bills](sources/congress-bills.md) | Explicit bill IDs and text-version package IDs | BILLSTATUS metadata and selected XML text with exact captures and identity checks. This API does not enumerate a collection or publish a release. |
| [Bill sections and section diff](sources/congress-bill-tree.md) | One or two bill text-version XML byte strings | Parsed content-bearing sections with a dropped-element count, or the diff rows between two versions. The diff engine is a pinned dependency behind the `bill-diff` extra. |
| [Congressional Record speech turns](sources/congressional-record-speeches.md) | One retained CREC granule HTML body and its own MODS or its issue's package MODS | Speech turns and the other items the parser emits, each with its MODS-stated bioguide id and source line span; a partial parse says so. The parser is a pinned fork dependency behind the `record-speeches` extra. |
| [Appropriations press releases](sources/press-releases.md) | Two fixed, keyless feed URLs (House and Senate) | Exact RSS 2.0 channel and item bytes, every field kept whole; identity checked against the channel `<title>`/`<link>`, not the request URL. |
| [House floor schedule feed](sources/house-floor-feed.md) | One complete retained BillsThisWeek Atom body | Every entry revision and link occurrence, exact original byte spans and hashes, publisher dates and separate capture time. Offline only; no votes or passage inferred. |
| Roll-call votes (House and Senate) | *In flight, not yet on `main`* | See the [port status](research/billtrax-port-2026-09-15.md) for progress. |
| [CFR/eCFR](sources/cfr.md) | Explicit route, title and date/edition where supported | Regulation XML and separately requested annual edition metadata, including publisher-stated cover-only status. Exact payloads and native identity/date checks; no collection discovery or release publication. |
| [Public laws and statute compilations](sources/uslm-laws.md) | Congress, kind and law number; compilation file identifier; or one bulkdata zip | Exact USLM XML with native identity checks per file. Archives validate every entry against its own name. No release publication; private-law folders exist for only some Congresses. |
| [Publisher list pages](sources/listings.md) | One explicit list query per publisher: a date or lastModified window, a package's granules, a search, a registration window, a POST body, or the GAO feed | Exact JSON or RSS pages with rows as the publisher spelled them. Declared counts are checked against observed rows where the publisher states one; a bounded walk that cannot reach the terminal page refuses. |
| [Unified Agenda](sources/unified-agenda.md) | One edition file stem | Exact edition XML; every record proves its RIN and edition. |
| [U.S. Code](sources/uscode.md) | Release point and title, an archive year, or a Table III key | Exact OLRC files with native identity; absent acts answer 200 with a truncated page and are refused. |
| [Supreme Court](sources/supreme-court.md) | Term code, then an index-stated PDF link | Exact index and PDF bytes; a wrong-term render is refused. |
| [CRS files](sources/crs-files.md) | The publisher's stated file URL, or id and version | Exact signed PDF; family directories are not always the id prefix. |
| [GAO recommendations](sources/gao-recommendations.md) | None: one fixed export URL | The CSV of every open recommendation, one row per recommendation per agency, keyed on the number GAO states; a closed recommendation is absent, not marked. |
| [GAO files](sources/gao-files.md) | Product id and rendition | Exact PDF from the keyless file host; the web host is gated. |
| [regulations.gov API](sources/regulations-gov-api.md) | A filtered document query, a document id, or a stated attachment locator | Exact pages and PDFs; the reachable count is capped at forty pages and the declared count drifts. |
| [SEC rule comments](sources/sec-comments.md) | The rulemaking-activity index, a rule-page URL (its received-comments links), a stated listing URL, a file number (legacy derived listing), or a stated comment-file locator | Exact index, rule-page and listing HTML plus comment files; a listing is identified by its stated URL and docket directory, a comment by its absolute URL. A rule page with no file number or no listing link is kept as an observation; a 404 is never read as absence. |
| [FERC eLibrary](sources/ferc.md) | A docket (with optional subdocket), an accession number, an advanced search, a new-docket date window, or one docket's sheet | Exact eLibrary API responses: docket descriptions, comment/accession rows, file lists, new dockets and docket-sheet documents; every requested-empty answer stays a retryable key with its timestamp, never absence. |
| [CFTC comments](sources/cftc-comments.md) | A release year, one rule's comment list, or a stated comment page | Exact pages and comment-letter PDFs, with direct/proxy recovery for intermittent walls. Files opened from 2026-04-28 onward use the separate Regulations.gov workflow. |
| [USITC EDIS](sources/usitc-edis.md) | An investigation number, phase, known document id, retained bulk ZIP, or the new-document feed | Exact XML metadata and qualified token-authenticated public PDFs. Basket and direct-HTTP bulk jobs matched one selected document's complete attachment set. Direct bulk requests require a web session; package integration, larger batches and recovery remain open. See the source guide for archive validation and mirror ownership. |
| [CBO](sources/cbo.md) | A Congress number, or a feed-stated document link | Exact per-Congress feed; the site's XML feed and documents sit behind a bot wall. The estimate *index* is keyless in the BILLSTATUS bulk zips and the letter *text* is reprinted in the bill's committee report ([routes](research/cbo-cost-estimate-routes-2026-09-20.md)); neither needs this host. |

Prefer community SpicyRegs tables when they supply the needed data; choose origin
acquisition for uncovered needs. This [supply rule](decisions.md#community-supply-precedes-origin-acquisition)
requires an explicit source choice. SpicyRegs' public pipeline and this package's
optional public-table export are separate products.

## Read the result before using it

For retained error responses, damaged PDF byte witnesses and mechanical text
anomalies, use the [shared quality observations](source-quality.md). Applications
keep capture history, acceptance and recovery decisions.

Read `collectionOutcome` for selectors, discovery assumptions, counts, and record
rejections. **Accepted empty input describes an observation, not source absence.**
An acquisition refusal leaves the request unresolved and publishes no partial
release. See [outcomes](source-native-outcomes.md) and
[failed-run evidence](cli.md#output-and-failures).

Verification checks agreement among retained bytes, source rules, and records;
it does not authenticate the publisher. Retention covers acquisition inputs and
selected refused bodies, not every retry or discovery probe. Admission uses
bounded memory but reads payloads to check hashes; full replay repeats source
interpretation.

The Senate roll-call reader uses a separate Wayback fallback after its live
ladder refuses. It reads one exact menu or one session directory index, selects
the latest indexed capture per file, checks the served bytes against the index
digest and decodes any gzip before parsing XML. Each archive request has one
attempt and is paced. A failed index scope is skipped for the rest of the run;
an archive connection failure or access refusal skips all further archive
requests. The roster reader shares the replay locator and gzip decoder for
caller-selected captures. CBO continues to use Common Crawl.

## Stop at a useful boundary

An admitted release is usable on its own: inspect it, stream records, retain it,
or export a supported table. Rendition rows describe locators and source metadata;
they do not establish downloaded or hashed body content.

The [Federal Register body API](sources/federal-register-body-sources.md) separately
prefers publisher XML, checks identity, and returns exact bytes. It falls back
to GovInfo HTML only after XML 404/410; strict XML and explicit HTML are available.

Use DocSpec when combining sources, document fetchers, processors, and successive
runs. Its optional sibling-checkout [walkthrough](../../DocSpec/docs/offline-walkthrough.md),
[capabilities](../../DocSpec/README.md#what-you-can-use-today), and
[GAO example plan](../../DocSpec/docs/dataset-experiments-todo.md#d51) cover that
work. Literal publisher topics alone establish no legal requirement,
applicability, or taxonomy match.

A schema or [field reference](source-reference.md) describes supported data,
not a working live fetcher. Offline fixtures establish behavior for their inputs,
not live availability or coverage. Planned integrations stay in the
[to-do list](simplification-todo.md).
