# Grants.gov opportunity snapshots

`sources.grants_gov.acquire_snapshot` uses `BoundedAcquirer.download` for one
explicit dated v2 ZIP, with expected size and ETag. Reuse a matching retained
original first. Store that compressed original in the existing blob store;
do not write an expanded XML copy.

For offline source publication, use
`sources.grants_gov_profile.GRANTS_GOV_PROFILE`,
`grants_scope(capture, snapshot_date, member_name)` and
`iter_retained_pages(scope, blob_source=...)` with the normal
`SourceNativeReleasePublisher`. A capture has `request_url`, `response_sha256`,
`observed_at` and `byte_size`; the date and XML member select the publisher's
snapshot separately from acquisition time. The reader admits and independently
replays the original through the same profile.

The shared ZIP reader checks every member's complete decoded size, CRC and
digest before the selected XML is streamed. This means two decoded passes:
archive qualification, then XML parsing. The existing safety guarantee is worth
preserving; no decoded file or full XML tree is retained. Source pages are
bounded, and every input record must be consumed before publication succeeds.
The stream XML reader uses the ordinary XML owner's entity and depth rules.

Each record preserves its literal `opportunity_id`, `notice_type` (`synopsis`
or `forecast`), nullable `version`, XML record `ordinal`, and ordered `fields`.
A field retains its expanded `tag`, decoded `text`, `attributes` and positional
`source_xpath`. Missing fields are absent; empty fields stay empty. Repeated
eligibility codes, Assistance Listing Numbers (the XML's `CFDANumbers`), funding
categories and instruments retain every occurrence. Text receives XML decoding
once, without an additional HTML-unescaping step. Unknown leaf fields remain;
unsupported nested content refuses rather than silently dropping structure.

`source_locator` binds request URL, original ZIP digest, acquisition time,
member name/digest and positional XPath. Original bytes preserve namespace
declarations, exact escaping and markup. A source record ID combines native
notice type and opportunity ID; a later release retains a changed version
without replacing its predecessor. Duplicate identities inside one snapshot
refuse. No application status, funding award or currency interpretation is
introduced here.

The [official export guide](https://www.grants.gov/help/xml-extract/) describes
daily files and v2 forecast support. The observed October 20, 2026 ZIP is
78,308,885 bytes and declares a 321,624,062-byte XML member, motivating a streamed
reader and the explicit 128 MiB compressed / 512 MiB decoded bounds. Its root
references the [publisher XSD](https://apply07.grants.gov/apply/system/schemas/OpportunityDetail-V1.0.xsd);
the retained 14,830-byte control has SHA-256
`f1fb5efcef665248c5a20a6a4ce0583e7a2d995a4c4f5e3c7171dcae5f13cc29`.
The actual ZIP does not contain that XSD despite the help page's general wording.
The XSD guides field interpretation; this reader preserves source values rather
than coercing them or silently discarding fields that do not fit its simple types.

Coverage is the complete selected XML member, including its old notices.
Neither the XSD nor a `synopsis` record establishes current posted/open status.
Archive and deadline dates remain raw source statements. The separate
[search API](https://www.grants.gov/api/common/search2) exposes current status,
but a later live search is not a frozen copy of the daily export.
The XML has no declared row count, deletion marker or complete revision history.
A failed refresh or a record missing from another snapshot does not establish
withdrawal. Full selected-file admission, domain qualification and hosted
publication are separate steps; focused synthetic checks alone prove none
of the latter.

Reuse review:

- [HHS/simpler-grants-gov at fe40bbd44fc83194bb39f1da6911595e7f3156fa](https://github.com/HHS/simpler-grants-gov/tree/fe40bbd44fc83194bb39f1da6911595e7f3156fa)
  is public-domain/CC0. Its maintained opportunity schemas and export query
  provide semantic reference. Its newer API is a separate keyed source with
  typed values, and its exporter builds an in-memory opportunity list.
  Neither replaces this literal XML source reader.
- [muschellij2/grantsgov at bc6d79f192bf6581c7f3229c84d290b86ad786c9](https://github.com/muschellij2/grantsgov/tree/bc6d79f192bf6581c7f3229c84d290b86ad786c9)
  declares MIT licensing. Its R client supports the newer API and extract
  metadata, optional size verification, and CSV loading. It would add another
  runtime and acquisition path without supplying this XML preservation boundary.

No external implementation was copied. Transport, ZIP qualification, XML safety,
source publication and replay remain with their maintained local owners.
