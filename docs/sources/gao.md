# GAO product pages

Capture exact HTML for named product IDs, preserving each page's one literal
publisher topic and capture metadata. This release covers those products,
not the GAO catalog or linked report files. It emits no attachment renditions.
Readers over a page's HTML state more: a decision's caption, a product's own
number, heading and day, and its recommendation and matter counts, page count
and subject terms.

## Scope and evidence

- The query contains only sorted, distinct `productIds`, at most 1,000.
  The [CLI](../cli.md#publish) accepts repeated `--product-id` values and requires
  `ZYTE_TOKEN` in the environment.
- Zyte raw HTTP capture is bounded to 8 MiB per HTML body and 1 GiB total HTML.
- A response must identify the requested GAO URL, have an accepted status and
  HTML content type, and contain valid UTF-8.
- HTML must declare exactly the expected canonical URL and one topic anchor
  within `views-field-field-topic`. Navigation links do not count.
- A page with **no** topic field is admitted only where its one publication
  block (`block--post-title-info`) states one readable date
  (`native.publication_date`); its record's `publisherTopic` is then `null`, the
  publisher's own silence, never a guessed topic (schema 1.1, policy 1.2,
  2026-10-03). Otherwise a missing topic is a refusal, not null. An unlabeled
  date is readable beside the number that names the page, as GAO's listing
  states it, not only beside the page id in capitals (policy 1.3, 2026-10-05;
  [below](#a-page-whose-block-states-its-number-not-its-id-legal-decisions)).
- Duplicate fields, an empty field, nested labels, unsafe slugs, and incomplete
  markup refuse acquisition.
- A product id is GAO's own (`native.PRODUCT_ID_PATTERN`): lowercase letters and
  digits, then those, `-`, `.` and `,`. Older ids carry dots and a comma
  (`aimd-10.1.22`, `89545-o.m.`, `14508,-14803`), which the hyphen-only grammar
  refused until 2026-10-03 (schema 1.2); the product URL percent-encodes the id
  as GAO's own links do (`.../products/14508%2C-14803`). An id runs to 256
  characters (schema 1.3, round 6): a decision's page id is its listed numbers
  lowercased, up to 252 characters on the CIO-SP4 decisions.

Each deterministic ZIP contains canonical `manifest.json` and exact
`product.html`. Replay checks members, ZIP metadata, body size/digest, capture
facts, URL, and extraction, proving each requested product appears once with
no extras. Labels have HTML character references decoded and outer whitespace
trimmed; the original HTML remains inspectable.

## Read a decision page's caption

A legal decision's page prints the decision under "View Decision" with a
caption: "Matter of:", "File:" (every B-number the decision decides) and
"Date:" (the day GAO decided it, which the listing does not state).
`decision_pages.read_decision_caption(body, product_id=..., listed=...)` reads
both from the page's HTML (a captured page, or `product.html` from this
release's evidence ZIP), after checking the page's canonical link is the
product's. It reads the caption as GAO typed it -- a list run on to the next
line, hyphens typed as U+2011 or spaces, "July 3,2018", "Sept. 1, 2021" -- and
returns None for a page whose decision text has no caption (a letter, a
report, a decision posted only as a PDF). It refuses a caption that does not
read, and a File list lacking a number the listing named (`listed`), with the
reason on the error. Over the 2026-10-03 capture of every decision page, see
[decisions](../decisions.md#round-6-gao-cut-lists) for what it reads and refuses.

## Read a captured page's number, heading and day

`product_metadata.read_product_heading(body, product_id=...)` reads what a
product page states of itself, from HTML captured outside a release's
evidence ZIP: the number its publication block prints in `<strong>`, its one
`<h1>` and the block's day (`native.publication_date`, None where the block
states none). It first checks the page is the product's: the canonical link
is the product's page, and the number names the page as a listing's number
names its link. On all 2,175 major-rule report pages captured on 2026-10-04
the heading is the title GAO's listing prints. The
[old major-rule index](listings.md#gaos-old-index-of-major-rule-reports-1996-2000)
reads each 1996-2000 report so.

## Read a major-rule report's letter: agency, RINs and Federal Register citations

GAO's major-rule listing ([listings](listings.md#gaos-congressional-review-act-listing-reports-on-major-rules))
states no agency field, RIN or Federal Register citation; each report's letter
states all three in its opening paragraph ("Pursuant to section 801(a)(2)(A) of
title 5 ... promulgated by the X, entitled "..." (RIN: ...). ... It was
published in the Federal Register ... 66 Fed. Reg. 6976.").
[`major_rule_letters.py`](../../src/spicy_docs/sources/gao/major_rule_letters.py)
reads them:

- `read_page_letter(body, product_id=..., product_number=...)` reads the letter
  the product page prints under View Decision (`decision_pages.decision_paragraphs`,
  where a lone `<br>` continues a paragraph). It returns None for a page that
  prints no such block; that page's letter is in its Full Report PDF
  (`product_metadata.full_report_path`), which `read_pdf_letter(pdf, product_id=...,
  product_number=...)` reads through the shared PDF text derivation.
- Only the opening is read, and the paragraph after it for the publication
  sentence. The agency is the words between "promulgated by" (or "issued
  by") and "entitled"; the RINs are what the shared `rin` rule reads in the
  parenthesis holding the opening's `RIN` label; the first citation is the
  first the shared `federal_register_cite` rule reads after "published in
  the Federal Register" (`{volume}-{page}`).
- An opening the page's markup cuts before its sentence ends runs on, at most
  three paragraphs: OGC-99-44's is three `<p>`s. A paragraph is cut when it
  ends at a word, a semicolon, or a title's closing quotation mark with no
  full stop before it; one that ends in a digit or a footnote mark is a whole
  sentence GAO left without its full stop. A PDF's text is not run on.
- The agency ends where its clause does. Some 1996-97 letters end the
  sentence there (`Fish and Wildlife Service. The rule is entitled`), and the
  agency stops at that full stop; a sentence end the reader does not know
  leaves the agency `unreadable`, so a value never holds the next sentence.
- A report on several rules states every rule's values (owner ruling
  2026-10-04). `federal_register.values` and `rins.values` are lists in the
  letter's order, each value once; a report on one rule holds one citation.
  - Citations joined to the first by "and" or a semicolon follow it where the
    publication statement says several `were published` ("61 Fed. Reg. 42979
    and 61 Fed. Reg. 42970"). A page alone takes the volume before it ("63
    Fed. Reg. 40630 and 40632"); a comma joins nothing.
  - Where the letter counts its rules ("two major rules", or two titles after
    "major rules"), every citation in the opening after the publication
    statement is read, and every RIN in a later parenthesis holding a `RIN`
    label. "Major rules" alone counts none.
  - An opening that ends with a colon runs on through the titles listed
    under it (OGC-99-38's four rules).
  - A second citation in a report on one rule is a correction, a delay or
    another rule, and is not read.
  - The two lists are not pairs: the letters state one RIN for two citations
    as often as one each.
- A slash before a `RIN` label separates two RINs (OGC-97-20: `RIN:
  3235-AG42/RIN: 3235-AG77`); both are read.
- Every value keeps its span in the letter text (and its PDF page), and the
  letter keeps that text and its digest. A field the opening does not state in
  that form is empty with a status (`not-stated`, `unreadable`,
  `not-published`, `no-publication-statement`, ...), never guessed: GAO's typo
  `7100-AF 45` is `unreadable`, a docket where the RIN would be is `not-stated`.
- A page that is not the product's refuses, and so does a letter whose heading
  states another report's number: on 2026-10-04 b-330560's page printed
  B-330546's letter. The listed number is therefore required.

Hosts record `LETTER_RULE` (`gao-major-rule-letter/3`) beside the values.
`/2` reads the 1996-2000 letters' markup and wordings; over the listed
reports' letters it reads what `/1` read but for two, named in
[decisions](../decisions.md#their-letters-rule-2). `/3` reads every rule a
report is on: 19 of the 2,452 captured letters gain values and the rest read
as before ([decisions](../decisions.md#every-rules-values-rule-3-owner-ruling-2026-10-04)).
What the reader read over every report's page, its hand-checked samples and
its cross-checks against the Federal Register and the Unified Agenda are in
[decisions](../decisions.md#gaos-major-rule-reports-before-2009-come-from-its-congressional-review-act-listing).

## Read a product page's counts, page count and subject terms

`gao_reports` takes recommendation and matter counts, a page count and subject
terms from the CetiAlphaFive/gao R package for the reports it lists (commit
6f61230); a report issued after that copy needs its own page read.
`product_details.read_product_details(body, product_id=...)` reads them from a
product page's HTML (a fresh capture, or `product.html` from this release's
evidence ZIP), after checking the page's canonical link is the product's:

| Field | Where the page states it | None or 0 when |
| --- | --- | --- |
| `recommendation_count` | rows of the "Recommendations for Executive Action" view (`view--recommendations--block-1`) | 0: the page prints no such heading |
| `matters_for_congress_count` | rows of the "Matter for Congressional Consideration" view (`block-3`), a `visually-hidden` row counted too | 0: no such heading |
| `agencies_affected` | the distinct "Agency Affected" cells of the recommendations, in page order | None: no recommendation |
| `page_count` | the `(N pages)` of the file labelled `Full Report` in the full-reports group, never another file's | None: no Full Report file, or it states no count |
| `topics`, `subject_terms` | the Topics block (`block-views-blockproducts-block-8`): each row's topic link and its subject-term `<span>`s, as GAO spells them, in page order | None: no Topics block |

The R package's requester type, committees and members are **not fields of
the page**: it read them from the report PDF. A summary's prose sometimes
names a requesting committee and more often says only "GAO was asked", and no
page names the package's requesting members, so this reader states none. Every table is whole
on the page (gao-04-49 lists 239 recommendations), so a view whose table is
paged refuses, as do a view this reader does not know, a view whose heading or
columns changed, a block printed twice, two different Full Report page counts
and a count that does not read; each refusal names its check on `reason`.

A 0 is a value a host writes, so these pages refuse rather than read as 0
or in part (rule `/2`, [decisions](../decisions.md#a-gao-product-page-that-may-not-be-whole-refuses-gao-product-page-details2)):

- one that prints either view heading, in any heading element, where no row
  was read under it (`unread-section`); a page that prints neither states none;
- one that prints the heading "Full Report" or "Topics" where that block was
  not read (`unread-section`), or a recommendation row without its Agency
  cell (`changed-view`);
- one whose last tag is not `</html>` (`incomplete`);
- one whose "See All N Recommendations" is not the rows read under it
  (`conflicting-row-count`), or whose view carries a pager: a class naming one
  (`pager`, `pagination`) or a link outside the rows to another page (`paged`).

Hosts record `PRODUCT_PAGE_DETAILS_RULE` (`gao-product-page-details/2`) beside
the values they fill, and fill only at `/2` or later.

`GaoProductPageAcquirer(budget=..., transport=...)` captures one product page
per `acquire_details(product_id)` through the Zyte transport its caller
injects, and reads it; 404/410 raise `GaoProductPageUnavailableError`. The
spacing defaults to `robots.txt`'s 420-second crawl delay
(`GaoProductPageBudget`); a host states a shorter one as its run decision, and
the transport's `ZyteBudget` bounds the run's spend. Replayed over 23 pages
captured on 2026-10-04 and the 14 of 2026-09-29, every page reads, and against
the R package's rows ([decisions](../decisions.md#a-gao-product-page-states-its-counts-page-count-and-subject-terms-but-not-its-requesters))
every count and agency set agrees; the page count and subject terms differ only
where the package states none or GAO has since retagged the product.

## Read a topic and its evidence

`SourceNativeReleaseReader.iter_records()` exposes `record.publisherTopic`
(`href`, `label`, `slug`), `canonicalUrl`, `requestedUrl`, `resolvedUrl`,
`htmlSha256`, and `htmlByteLength`. Any syntactically valid topic is preserved;
there is no RefSpec membership check or allowed-topic list.

After opening a release with its expected pin and accepted verifier identity:

```python
from spicy_docs.sources.gao.native import parse_gao_product_page_response

evidence = reader.record_evidence("gao-26-107693")
if evidence is not None:
    pack = reader.read_evidence(evidence["evidenceBlobRef"])
    response = parse_gao_product_page_response(pack)
    print(response["results"][0]["publisherTopic"])
```

This reads the selected successful observation's ZIP; the parser validates its
manifest and HTML. See [reader checks and bounds](../source-native-outcomes.md#inspect-record-evidence).

The [synthetic fixtures](../../examples/fixtures/gao/README.md) cover matching,
unexpected, and missing labels. Examples report exact input digests and retained
output references:

```sh
uv run --frozen python examples/offline_release.py --case matching
uv run --frozen python examples/offline_release.py --case unexpected
uv run --frozen python examples/offline_release.py --case missing
```

The first two publish and verify. The missing case reports the expected refusal
and retained target-body reference; unrelated errors still fail the example.
These fixtures do not establish live GAO availability. A literal label alone
establishes no requirement or applicability; any catalog filter or processor
belongs to the optional sibling DocSpec [D51 example](../../../DocSpec/docs/dataset-experiments-todo.md#d51).

## Diagnose a refused response

A failed URL, status, content type, UTF-8, topic, or markup check aborts acquisition.
During publication, `failedAcquisition` points to bounded exact target bytes in
the blob store, with canonical requested URL and failure stage. Inspect them
offline using [CLI recovery](../cli.md#output-and-failures); they form no partial
release or claim of source absence.

The same 8 MiB/page and 1 GiB/acquisition bounds apply to diagnostic retention:

| Condition | Evidence result |
| --- | --- |
| Fully received empty body | Exact zero-byte evidence |
| Oversize body | `response-byte-limit` or `acquisition-byte-limit`, with observed size; no truncated capture |
| No target bytes reached the adapter | `transport-unavailable` |
| Target data reflects a known transport credential | `credential-suppressed` |
| Unsupported fetch result | No captured body |

Diagnostic context contains target bytes, source-generated requested URL, fixed
media type, stage, and capture limit. It excludes Zyte provider JSON, auth headers,
and untrusted response URL/header metadata. Direct `iter_gao_product_pages()`
calls attach `refused_response` to the original exception in memory; the shared
publisher persists it and supplies failed-run references.

## A page that states no topic: GAO's bid protest annual reports

GAO's Bid Protest Annual Reports to Congress for FY2021-FY2025
(`gao-22-900379`, `gao-23-900462`, `gao-24-900538`, `gao-25-900611`,
`gao-26-900695`) answer HTTP 200 through Zyte with their canonical URL, one
heading and one Full Report link each, and no `views-field-field-topic` at all.
Their publication block states the product number and one unlabeled date
(`GAO-22-900379` then `Nov 16, 2021`), where other pages print `Published: Feb
15, 2017.`. Rule 1.1 admits them with a null topic, and
`product_metadata.product_page_metadata` reads the unlabeled date by the same
`publication_date` rule (`PRODUCT_PAGE_METADATA_RULE`, `/2` for this, `/3`
since the next section). A page that states neither a
topic nor a date in either form, a date beside other text, another product's
number or a day that is no calendar day still refuses. Replayed over the 47
topic-bearing pages retained on 2026-08-22 and the five annual reports
(receipt `corpora/mcp-chaos-2026-10-02/round5/impl-E/gao/`, `replay.py`): the
47 read exactly as before, and the five read their title, their date
(2021-11-16, 2022-11-01, 2023-10-26, 2024-11-14, 2025-12-12) and their PDF.
On the keyless file host every online-report index and four of the five
product-id PDF paths answer `403`, which never establishes absence there; the
pages link numbered asset paths (`/assets/890/882727.pdf`) instead.

## A page whose block states its number, not its id: legal decisions

A legal decision's page states no topic field either. Its publication block
states its number and its date: one unlabeled date on 6,589 of the 6,614 pages
captured on 2026-10-03, `Published:` and `Publicly Released:` on the other 25.
The rule above admits either with a null topic. The block states the decision's
*number*, as GAO's listing does; the page id is GAO's path for that number. On 14 of the 8,780 retained pages that
print the unlabeled form the two differ, and policy 1.2, which read the date
only beside the page id in capitals, refused each:

| Page id | Its block states | Pages |
| --- | --- | --- |
| `b-330776-0` | `B-330776` | Drupal's suffix for a path already taken: five decisions of 2020-2021, the docket `2020-02-0` and a major-rule report, `gao-14-280r-0` |
| `b-401123-b-401123.2` | `B-401123; B-401123.2` | three decisions of 2009 |
| `b-407114,-b-407114.2` | `B-407114, B-407114.2` | two decisions of 2012 |
| `b-419956.184,...,et-al` | `B-419956.184,...,et al` | the two CIO-SP4 decisions of 2023, whose 252-character list GAO cut |

`native.publication_date` now reads the unlabeled date beside the number that
names the page, by the one rule the listing readers already hold a teaser's
link to (`native.names_page`): the number lowercased, or that with Drupal's
suffix of one to three digits, and for a B-number the same letter-and-digit
tokens in order. The number is at most 256 characters, a page id's own bound. A
block stating another number, half a list, digits run together (`B-3307760`), a
report number respelled (`GAO 14 280R`), a "suffix" of four digits or more or
text beside the date still refuses. The number never says *which* page the bytes are:
`b-331093` and `b-331093-0` are two pages stating `B-331093`, and the canonical
link alone tells them apart.

All 6,614 decision pages captured on 2026-10-03 are admitted (6,601 before),
and `product_page_metadata` reads each of the 14 pages' title, date and Full
Report link (rule `/3`); every value read from the other retained pages is
unchanged ([decisions](../decisions.md#gao-number-names-page)).

## Change and check

Owners: [`native.py`](../../src/spicy_docs/sources/gao/native.py) for capture/parsing,
[`profile.py`](../../src/spicy_docs/sources/gao/profile.py) for composition,
[`product_details.py`](../../src/spicy_docs/sources/gao/product_details.py) for a page's counts, page count and
subject terms, [`major_rule_letters.py`](../../src/spicy_docs/sources/gao/major_rule_letters.py) for a major-rule
report's letter, and [`zyte.py`](../../src/spicy_docs/sources/zyte.py) for transport, with
[`transport/zyte.py`](../../src/spicy_docs/transport/zyte.py) wrapping the same
adapter for any acquirer that takes an injected `httpx` transport.

```sh
uv run --frozen pytest -q tests/test_gao_product_pages_source_native.py tests/test_gao_source_native_cli.py tests/test_gao_refused_responses.py tests/test_gao_product_details.py tests/test_gao_major_rule_letters.py tests/test_zyte_transport.py
uv run --frozen python examples/offline_release.py
```

Keep field-versus-navigation fixtures: an arbitrary topic link does not prove
the publisher's topic field. The offline example reads verified records and
evidence through public APIs.
