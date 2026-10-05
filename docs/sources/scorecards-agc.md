# AGC native aggregate tables and key-vote indexes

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
