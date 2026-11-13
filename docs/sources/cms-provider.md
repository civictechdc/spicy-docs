# CMS Medicare provider release

`sources.cms_provider` reuses `sources.cms.resolve_release` and `cms_selection`
for **Medicare Physician & Other Practitioners - by Provider**. The API controls
identify one versioned release and its dictionary and population. `provider_scope`
also proves the CSV URL against that exact catalog distribution. Retain each
original control and the complete CSV through the caller's existing evidence
writer before reading. Acquisition is a caller-selected bounded download; no
new transport or external parser dependency is introduced.

`provider_records(stream, scope=..., dictionary=...)` streams UTF-8 CSV with
Python's maintained `csv.reader`, explicit comma/double-quote syntax and strict
width checks. It preserves all literal cells, source unknown fields and blank
strings. CSV has no distinct JSON-null encoding. Dictionary, complete byte count,
SHA-256 and API row count must all match. Bounds are source-specific: the provider
file uses a 1 GiB input ceiling and a two-million-row scope ceiling. Existing drug
API policies and their bounded walks remain unchanged and reject this series.

Each record contains `raw`, `selection` and `source_locator`. The locator gives
the original URL, hash, capture timestamp, zero-based data ordinal, one-based CSV
record (header is record 1), and ending physical line. A quoted multiline record
can span physical lines. Callers must exhaust the iterator into an atomic
destination: failure at EOF invalidates every row yielded so far.

The reader does not interpret payment units, suppression flags, provider identity
matches or overlapping totals. SpicyRegs owns those meanings. This is a retained
raw-reader workflow, not a `CMS_PROFILE` drug-spending release and not a claim of
publisher-wide or historical completeness. Refresh by selecting a new exact
release and retaining new bytes; never relabel the prior selection.
