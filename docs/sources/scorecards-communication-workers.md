# CWA native annual lists and key-vote grids

The [`communication_workers` reader](../../src/spicy_docs/sources/scorecards/communication_workers.py)
accepts the named **2025 native descending lists and key-vote grids** rendition.
The publisher's [CWA Congressional Scorecard resource](https://cwa-union.org/cwa-congressional-scorecard)
links the [original application](https://scorecard.cwa-union.org/).
The selected member lists explicitly request the year, chamber, and the
publisher's descending name sort. Every selected native member page and each
source-listed key vote is acquired through its declared terminal page, then
read again in full.

Every member keeps the printed name, chamber, state abbreviation, district,
party, publisher path identifier and member link. At-large district `0` remains
literal. The source does not name the path identifier's official namespace, so
`identifiers_json` stays empty. Its resemblance to another congressional ID
provides no source authority for a crosswalk. Congress and session remain null.
The explicit annual year comes from the selected native filters; lifetime
scores have no invented starting year or period. Neither metric is designated
primary by the publisher, so `is_primary` remains null.

Annual and lifetime values remain source-faithful percentages. The reviewed
filtered lists also contain a bare `%` and an empty lifetime span. The reader
preserves `%` with a null numeric value and retains a rating row for the blank
cell, with `value_text` and `value_number` null and an explicit empty native-cell
observation. It does not fill these cells from the separate default list or
member profile. Those original renditions disagree for some members; their
values require their own qualification.

The native key-vote indexes supply dates, item titles, complete descriptions,
publisher position statements and passage results. Detailed vote pages supply
all authored explanation paragraphs, printed bill/date labels, tally and result
statements, plus separately paginated member actions. `Yes`, `No`, and
`Not Voting` remain literal `action_text`. The publisher's stated position, such
as “This legislation is bad for working people,” remains publisher attribution;
it is not converted into a preferred Yes or No. Bill citations are retained only
when printed in the native detail label. No official roll, Congress, session,
weight, score formula or metric participation is inferred.

Native vote populations are sparse and differ by item. The reader retains every
published action row, checks its exact name/state/district against the selected
native member list, and adds no missing member cells. Repeated party labels in
some action cells remain source-located item context; the list's member party
stays unchanged. The source footer expressly includes current and former members
who served during the congressional session. The full selected footer, list
labels and filters, application introduction, original resource explanation,
index fields and item narratives remain attributable context.

The selected descending sort addresses an observed source pagination problem.
The publisher's ascending House pages repeat a member at a surname boundary and
omit another member. Those source attempts remain private refusal evidence.
The reader refuses duplicates rather than dropping or inserting rows. The
publisher's export route refused direct and Zyte acquisition during this
campaign, so the accepted rendition uses complete original HTML. Earlier year
filters and individual member profiles remain separate qualification work;
these observations do not establish retirement or publisher-wide coverage.

Admission checks HTTP status, original host and final route, HTML completion,
source title/branding, selected filters, column order, literal cell shapes,
unique publisher identities, bounded pagination, a consistent terminal page,
unfiltered action grids and exact list/action identity agreement. Unknown notes
or changed structures refuse the snapshot. Header sections, header rows and the
reviewed native pager grammar include direct text and note-attribute guards.
Headers, filters, footer and item explanations must also agree across every
page in a scope, since its emitted context comes from the first page. Each item
also keeps its complete grid header labels and footer, with the original grid
and footer locators. Every mapped source field, context
and page declaration must agree on the complete second read. A failed, empty,
truncated, redirected, duplicated or unstable source preserves prior rows.

Public evidence defaults to `hash_only`; redistribution rights remain
unestablished. Original HTML, failed routes, independent raw-field enumeration,
full table references and ordered replay receipts stay in the private campaign.
The committed [fixtures](../../tests/fixtures/scorecards/communication_workers)
contain fictional members and bounded synthetic prose. The
[focused tests](../../tests/test_scorecards_communication_workers.py) cover
literal and blank values, sparse action populations, unknown identities,
source note drift, pagination boundaries, complete rereads and refusal behavior.
