# House floor schedule feed

`spicy_docs.sources.congress.house_floor.parse_house_floor_feed` reads a retained
`https://docs.house.gov/BillsThisWeek-RSS.xml` body. Despite its filename, this is
an Atom feed. The shared `reading.atom` reader uses the existing bounded XML
reader and records exact entry byte spans without building an XML event list.
There is no acquisition or OCR operation in this reader.

Pass complete original bytes. The reader checks the Atom namespace, House title
and alternate link, entry identities, weekly-page dates and inline HTML shape.
Malformed, unsupported, oversized or incomplete inputs raise
`HouseFloorFeedError`; they never become a valid empty feed. An explicitly empty
feed is a valid observation with zero entries.

Every entry occurrence survives, including repeated IDs and weekly URLs. Entries
hold publisher dates, complete decoded HTML, hashes of both the original entry
slice and decoded content, and all Atom links and HTML anchors. Explicit
`xml:base` follows the [Atom specification](https://www.rfc-editor.org/rfc/rfc4287.html).
Without one, links in the House's copied HTML fragment resolve against its
weekly alternate page. Literal hrefs and that resolution base remain available;
unsupported schemes have no resolved HTTP URL.

The reader separately offers `repair_url` for an absolute link written with one
extra leading slash, only when the identical absolute URL appears elsewhere in
the same retained feed. `repair_basis` states that evidence. Literal href and
ordinary resolved URL remain unchanged. This fixes a retained Rules Committee
Print 118-6 link corroborated by the next entry; it does not prove destination
availability and does not enable refetching.

`spicy_docs.schemas.house_floor_tables.shape_house_floor_feed` adds a separately
supplied capture timestamp and source URI. It emits `house_floor_feeds`,
`house_floor_entries` and `house_floor_links`. Each selected capture has its own
identity. Later snapshots do not delete earlier observations. A scheduled week,
entry update or link does not establish passage, a vote, enactment, freshness or
successful document retrieval. Downstream applications choose snapshots and
interpret legislative identifiers; this reader preserves source facts.

The checked-in fixture retains exact entries 0, 1 and 2225 from the body pinned
in `tests/fixtures/house_floor/README.md`. Original HTML was rendered offline
with network access blocked: the first two entries show a changed version and
added committee report for the same week. The last entry's top and bottom show
separate schedule categories, additions and update labels. This bounded visual
review does not claim every historical entry was read visually. Full retained
body replay and resource measurements live with the CT repair evidence named
in that fixture's README.
