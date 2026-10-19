# AGC aggregate tables and selected key-vote detail

`scorecards.agc` reads the publisher-designated Voxara HTML tables linked from
[AGC's guide](https://advocacy.agc.org/legislator-scorecard/). Select one qualified
Congress with `edition(congress)`. `list_scorecards(context)` checks the native
congressional selector before returning the qualified editions.

The reader captures the complete unfiltered House and Senate member tables,
their literal `CURRENT` and `LIFETIME` percentages, and both key-vote indexes.
It preserves the publisher's bill citations, titles, preferred positions, bill
outcomes and item URLs. Bill outcomes remain in source-located index context;
they are not member actions. Percentages have literal decimal companions, with
no recalculation. Primary metric designations and undisclosed weights stay NULL.

Completeness requires closed HTML, the exact reviewed native columns and named
cohort sizes, unfiltered controls, unique source identities, and stable rereads
of both chambers, both indexes and the original guide. The reader also captures
the native stylesheet's explicit `span.hide` rule: its sorting surname is
retained separately from the displayed member name. Source-layout, cohort or
period drift refuses the update and preserves the prior edition.

Source IDs remain publisher IDs. A Bioguide-shaped profile URL does not establish
the identifier scheme. Native district labels, including a House row labelled
`Senate`, remain unchanged. Multiple actions on one bill remain separate. The
Senate index can reuse a detail URL for differently titled actions; item keys
include the source title so those observations do not collapse. Duplicate URL
and title identities refuse rather than invent an action number.

This rendition excludes linked profiles, individual vote grids, sponsorships,
past profile scores and item detail pages. Those accessible source shapes remain
separate qualification work. The selected indexes do not establish a specific
roll call or a metric's item weights. Source bodies stay private under
`hash_only`; source URLs, acquisition metadata and opaque capture IDs support
the published rows. Qualification receipts retain exact private input pins and
whole-family replay evidence.

## Selected Senate key-vote detail

`key_vote_edition()` selects the Senate's `H.R.1 — One Big Beautiful Bill Act`
item in the native 119th-Congress key-vote index. Pass it to the existing
`acquire_scorecard(edition, context)` entry point. This is a separate rendition
of that item's complete member grid; `list_scorecards` continues to list the
aggregate editions. It does not establish a complete Senate scorecard.
Retained-input hosts select `AgcKeyVoteReader` through the existing named-reader
seam so edition-reader evidence and snapshots identify `agc-selected-key-vote/1`.

The reader binds the exact index URL, bill citation and title to the detail page,
checks every member's native Congress-qualified profile link, and reconciles
individual actions against every publisher-stated party tally and their total.
The guide, name-display stylesheet, selected index and detail must agree on
reread. Source IDs retain the `agc` scheme; no official roll number, scoring
weight, member credit, rating or metric participation is inferred. Results are
literal, metric-free member actions. The publisher explanation, party totals
and bill outcome remain source-located context.

This detail route requires `spicy-docs[html,reconstruct]`: the existing optional
`lxml` parser recovers the publisher's unmatched closing `div` inside table
headers. Exact originals remain unchanged. The regular HTML parser drops tally
cells from their table; that output must not be treated as an empty result.
Missing parser support, altered columns, hidden notes, duplicate members, a
changed period, tally disagreement or changed reread facts refuse the snapshot.
Native sorting ties can reorder members; rereads compare source IDs and values,
while output locators retain the primary capture's row positions.

The captures under `receipts/agc-detail-20261019/` preserve
why the Senate `H.R.7148` detail remains unqualified: its visible member grid
does not reconcile with the publisher's party totals. It is neither silently
completed nor accepted as a complete item. Retained profile samples expose
individual grids, sponsorships and historical scores, but do not prove a
complete profile cohort or historical roster. Those shapes and other detail
items remain separate qualification work.
