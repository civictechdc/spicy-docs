# Animal Welfare Institute Compassion Index

`AWIAggregateReader` reads the publisher-defined Congress/chamber rating
tables in AWI's original CongressWeb application. See
[`awi.py`](../../src/spicy_docs/sources/scorecards/awi.py) for the exact public
form and source mapping. AWI links the application from
[its take-action page](https://awionline.org/take-action/); the application's
[elected-officials page](https://www.congressweb.com/AWI/legislators?framed_parent_url=https%3A%2F%2Fawionline.org%2Ftake-action%2F&framed_parent_is_microsite=false&frame_is_responsive=true&frame_is_websticker=false&frame_hide_menu=false&frame_container_id=iframe&full_height_websticker=false)
explicitly identifies the **Congressional Compassion Index**.

## Input and accepted scope

The original index's GET form names each available Congress and chamber.
`list_scorecards()` preserves those native options. Each aggregate edition
has a distinct `Congress-chamber-aggregate` reader key; its
`publisher_edition_key` remains the original `Congress-chamber` query value.
The catalog's highest advertised Congress receives `is_current=True`.

The source table prints a member profile link, name, party/state/district
display and percentage. The reader retains every printed row. It preserves
source `mbr_id` identifiers, district padding, non-voting delegates and literal
names, including source errors or HTML entities printed as text. It decodes
the outer HTML once; it does not turn a printed `&aacute;` string into an
invented accented name. No official congressional identifiers are added.

Historical tables join the publisher's current member directory. An old
House table can therefore print a current senator's name and omit the
district. The source table's historical Congress/chamber and its displayed
member context remain separate. These renditions establish the complete
publisher-displayed aggregate population, not every person who served in
that historical Congress. Historical identity resolution belongs in
SpicyRegs and must account for this source conflict.

The one `Rating` metric preserves the literal percentage and its exact numeric
component. Sort order does not create a rank. Item lists, preferred actions,
scoring weights and member action grids are not inferred from aggregate
ratings. Member profile detail is a distinct rendition and remains acquisition
and qualification work.

## Completeness and evidence

The reader checks the original publisher identity, native edition form,
title, exact table columns and unique member IDs. It requires the source's
complete closing table and HTML document plus its terminal application
footer. Empty responses, repaired truncated HTML, pagination changes, unknown
rating forms and duplicate identities refuse the snapshot.

Every member context and value must agree across the source's Rating and Name
orderings and a fresh rating-table reread. The complete edition catalog must
also reread unchanged. Counts describe the printed source population; no
expected official roster size is substituted. The source does not state a
separate member count, so `publisher_declared_member_count` remains NULL.

Qualification independently walks retained original HTML to compare every
member field and rating. Ordered captures then replay through SpicyRegs'
`RetainedScorecardSequence`, and `check_reference` verifies exact source
tables. See [`test_scorecards_awi.py`](../../tests/test_scorecards_awi.py) for
bounded synthetic fixtures covering source drift, historical display
conflicts, identities, negative percentages, empty/failed acquisition and
truncated table refusal.

Private captures, original comparisons, named-edition qualifications and
frozen integration entries live under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/animal_welfare_institute/`.
Public evidence uses `hash_only`; full source redistribution is refused
because rights have not been established.

## Recovery and remaining source shapes

The old `compassionindex.org` and Capwiz originals remain separate discovery
evidence. The archived Capwiz results explicitly said the service was
temporarily disabled; that observation does not prove retirement. Recovery
through the current publisher-linked legislators form established active
aggregate ratings. The previous recovery refusal stays retained.

Current member profiles disclose historical rating links, bill sponsorship
or cosponsorship observations, preferred support/opposition positions,
monitoring-only bills and separate vote sections. Those profiles need their
own completeness and identity comparisons before detailed renditions can
be admitted. A monitoring label does not prove that a bill contributes to
the rating. The archived methodology also describes negative treatment of
harmful-bill cosponsorship; the reader never invents a weight or applies that
old methodology to a new edition.
