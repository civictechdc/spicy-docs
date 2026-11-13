# SEC issuer submissions and reported facts

`spicy_docs.sources.sec_edgar` reads official submissions and companyfacts JSON.
Select numeric CIKs (Central Index Keys), never tickers as durable identity.
`EdgarAcquirer` uses the shared bounded capture client with a declared contact,
sequential requests spaced at least 0.5 seconds apart, a request budget and a
per-response byte bound. It makes one attempt per request. Access refusals stop
the operation; neither refusal nor HTTP 404 establishes an empty issuer.

The [official API guide](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
defines the compact submission arrays and advertised historical continuation
files. `read_submissions` retains unknown columns, checks equal array lengths,
and keeps report-date blanks distinct from null. Continuation names must belong
to the selected CIK; the consumer checks their count and date range against the
retained root inventory. Primary documents may include SEC stylesheet directories.
Reported acceptance times remain literal: no UTC correction is inferred.

`read_companyfacts` and `fact_observations` retain every selected observation,
including decimals without binary-float rounding. Each observation keeps its
taxonomy, concept, unit, accession, form, filed date, fiscal context, start/end,
frame and exact JSON pointer. A missing start means an instant; explicit null
start remains unknown. Source bytes preserve original number spelling and all
unselected concepts. An amendment is a separate accession with a `/A` form;
these APIs do not identify the accession it replaces.

Companyfacts covers standard-taxonomy, whole-entity facts. Original XBRL
contextRef values, dimensional/custom-taxonomy facts, full filing interpretation,
ownership forms and insider transactions require separate scopes. The source
reader never chooses a latest financial value or combines units or periods.

## Maintained package qualification

Reviewed [EdgarTools](https://github.com/dgunning/edgartools) at
`eeed365eb0b497b454dce3754e192409a77ab0cd` (MIT), including
`edgar/entity/core.py`, `entity_facts.py`, `filings.py` and `pyproject.toml`.
It supports CIK submissions, historical filings and companyfacts and has useful
full-filing and analytical functionality. Its high-level companyfacts reader
can add predecessor issuers; its analytical APIs select periods/facts. Those
behaviors differ from preserving a caller-selected issuer's native observations.
Adding its larger dependency set for JSON flattening would duplicate the existing
capture, retention and integrity path. This reader therefore uses the official
JSON shape, Python's maintained JSON decoder through `load_bounded_json`, and
the existing SEC contact policy and HTTP capture. No EdgarTools code was copied.
Bounded official excerpts and synthetic change controls live in the SEC tests.

The SpicyRegs `pipelines.sec_edgar` commands capture a bounded cohort through
`CaptureEvidence`, reuse pinned originals, and build an offline generation for
ordinary SQL consumers. Scope and evidence for the initial qualification are in
the ss-h9qm source-completion lane; publication is a separate coordinator action.
