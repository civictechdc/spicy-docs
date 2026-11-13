# Senate electronic periodic transaction reports

`spicy_docs.sources.senate_disclosures` reads public Senate eFD search pages and
one listed electronic periodic transaction report (PTR). A selection names the
calendar **submission year**, not the year of every transaction. Search type 11
includes paper filings; their native links remain explicit unsupported records.
Annual reports and paper image extraction are outside this reader.

`SenateEfdReader.open(accepted_terms=True)` uses the publisher's public agreement
route. The caller must authorize use within the restrictions shown at
https://efdsearch.senate.gov/search/home/. Cookies and CSRF tokens stay in memory;
search form captures contain selectors only, with the token sent in a header.
No authentication bypass, private enrichment, proxy ladder or paid service is
used. An expired/refused session aborts. A successful empty JSON response is a
recorded empty observation; an agreement page, failed request or bad layout is
unresolved access or parsing, never an empty year.

The reader reuses `BoundedHttpCapture` for protected reads. It makes one attempt
per request, limits response bytes and request count, and paces calls. Retain each
capture before interpreting its body. Reconcile every page's total and filtered
counts, exact row membership and unique filing UUIDs before claiming the selected
search complete. A live listing is an observation at capture time, not a frozen
publisher-wide snapshot.

`parse_electronic_ptr(body, filing)` validates the listing's report title, filer,
filed date, exact table headings, row identities and printed transaction count.
Unknown sections, extra tables or changed layouts refuse the complete report.
The returned fields keep native ownership, asset/ticker text, dates, action,
amount text, comments and raw displayed cells. Blank ownership never defaults to
Self. Blank and double-dash ticker/comment cells become null only alongside the
original marker. Native row numbers and displayed positions both survive.

The parser is a narrow attributed Python port of `parseSenateElectronicPtr` and
related path/title rules from Austin Starks' `congressional-disclosures`, revision
`2965e8796bd4cb9423a83b964a1f9dbd076a0ad6`, MIT; see
`src/spicy_docs/sources/senate_disclosures.LICENSE`. The package's model-assisted
paper pipeline, image conversion, storage and amendment resolution are not
imported. This port adds filing identity and completeness checks. It retains
unknown amount strings rather than estimating a value.

SpicyRegs owns dollar-bound interpretation, candidate amendment relationships,
and native report/transaction tables. Both original and amendment observations
remain available. A shared name and title date do not establish replacement,
addition, final corrected amounts or a unique person. Source UUID links, retained
HTML checksums and HTML row selectors provide traceability. The source-workflow
boundary remains acquisition and literal reading in SpicyDocs, interpretation
and publication in the consumer.
