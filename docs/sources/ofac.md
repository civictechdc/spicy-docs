# OFAC enhanced sanctions snapshots

Use `sources.ofac` for an explicitly selected `sdn` or `consolidated` enhanced
ZIP. These are separate publisher lists. Neither names nor shared numeric IDs
establish a cross-list or real-world identity.

Acquire through the existing `BoundedAcquirer`, configured with
`validate_download_url(url, selected_list=...)`, then call
`acquire_snapshot(acquirer, selected_list, store=...)`. The validator permits
only the selected official export and its normal Treasury S3 redirect. Every
hop is checked. The returned receipt omits temporary signed query parameters;
errors must use the maintained `failure_reason` before logging. A 401/403
stops acquisition; no fallback is configured. Reuse matching retained originals
before making another request.

Publish offline through `sources.ofac_profile.OFAC_PROFILE`,
`ofac_scope(capture, selected_list)`, `iter_retained_pages(scope, blob_source=...)`
and the ordinary `SourceNativeReleasePublisher`. The capture requires
`request_url`, `response_sha256`, `observed_at` and `byte_size`.
The publisher independently replays its retained evidence through the current
profile before selection. `SourceNativeReleaseReader` checks the exact selected
pin, admits the recorded proof and streams the accepted records. No network
request happens during publication or replay.

The archive reader checks every member's decoded size, CRC and SHA-256 before
XML parsing. It then streams the unique expected enhanced XML member. These
two decoded passes preserve the maintained archive safety boundary; neither
an expanded file nor a whole XML tree is written or retained. The 16 MiB ZIP /
256 MiB decoded bounds cover the observed October 20, 2026 SDN archive
(6,790,200 / 109,874,064 bytes); they are limits, not a declared population.
The source parser bounds each subtree and page separately.

Each observation contains:

- `id`: a positional observation identity combining selected list, ZIP digest
  and ordinal, distinct from the publisher's native identifiers.
- `selected_list`, `kind`, `ordinal`, and nullable `entity_id` / `identity_id`.
- `element`: the existing `XmlTreeElement` shape as JSON: expanded `name`,
  ordered attribute pairs, namespace declarations, integer element `path`,
  and ordered mixed `content` containing text or child elements.
- `source_locator`: stable request URL, archive/member digests, acquisition
  time, member name and positional XPath.

`root` and `container` observations retain shallow declarations and attributes
of `sanctionsData` and `entities`; their children are separate observations.
`metadata` retains every other root subtree once, including `publicationInfo`,
`referenceValues`, `featureTypes` and unknown extensions. `entity` retains its
complete subtree; unknown children of `entities` remain `extension` observations.
Source record counts therefore include metadata, not just entities.

Repeated names, translations, aliases, addresses, documents, memberships,
programs, sanctions types, legal authorities, features and relationships stay
ordered. Missing elements remain missing, empty elements remain empty, and
sparse address translations are not fabricated into complete addresses.
Document numbers retain leading zeros. Native `entity/@id`,
`generalInfo/identityId`, reference IDs and relationship target `entityId`
are separate literal facts. Strings receive XML decoding once, without
trimming or further interpretation. Original bytes retain lexical markup,
container whitespace, comments and processing instructions.

The reader checks the publisher's selected-list filter, required root sections,
native entity/identity presence, complete XML and exact source coordinates.
It refuses additional selection filters rather than claiming a complete list
from a narrower export. Unknown data fields survive; they do not become
recognized selection filters.

The current observed consolidated `dataAsOf` includes a timezone while SDN's
does not. Both remain literal, separate from the timezone-qualified acquisition
timestamp. Two downloaded lists are not a synchronized snapshot. Complete
selected-file replay does not establish full history, delisting from absence,
name matching, sanctions applicability or any other legal conclusion.

The [official list service](https://sanctionslist.ofac.treas.gov/) publishes
the exports and [enhanced XSD](https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ENHANCED_XML.xsd).
The retained XSD guides field meaning; the reader preserves repeated and unknown
data rather than coercing the publisher's values. The OpenSanctions OFAC parser
at `edb16cd9dcef8a956a2235eb455c06abcc738159` was reviewed as a semantic
reference. Its full-tree parsing, normalizations and separate source framework
do not replace this literal stream. No external implementation was copied.
