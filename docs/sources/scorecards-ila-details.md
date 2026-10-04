# ILA native member details

`ila_details` acquires the original application's continuing federal detail
scope. The [catalogue reader](scorecards-ila.md) remains a separate rendition with
annual historical identity context.

The application selects its `_buildManifest.js`; that manifest selects the
`/lawmakers/[slug]` JavaScript, which names the original
`/api/lawmakerPage/personDetail?personId=...&organizationId=1` endpoint. The reader
retains and checks this complete route selection before enumerating every unique
person ID in the publisher's complete native lifetime roster. IDs remain under
`limitedgov.org:person`.

These are endpoints used by the publisher's application. The original
`/api-docs` page returned a documentation-coming-soon notice during qualification;
it did not establish a documented developer API or a supported access promise.
Keep source-layout drift checks and complete rereads enabled.

Each detail supplies a native person context and a complete `personYearArticles`
array. This reader preserves the distinct measurements in `scores`, `allScores`,
`categories` and `categoriesByYear`, together with the source's `districtGrade`
and lifetime leaderboard measurements. It preserves exact numeric spellings,
native `is_na` and `meetsThreshold` flags, ranks, signed item weights, zero point
cells, and the complete person metadata. Numerical scores remain numerical even
when the source's flags exclude them from a displayed rating. Score forms remain
separate; the reader does not convert between them.

Metric IDs identify the source group, native period or category, and native field.
The aggregate `categories` values retain their original year labels in rating
notes. Those labels do not establish an annual scoring period. `districtGrade`
retains the person context beside its literal grade without assigning an invented
historical year. Person contexts can be newer than the reported score periods;
the separate annual catalogue editions preserve their original historical
rosters.

Each point cell links to its native `articleId`. Its raw `points` is preserved as
the publisher's reported value; it does not become an official vote or an inferred
eligibility decision. Native detail metadata remains beside the point cell. These
source cells do not identify a metric participation; their native year remains in
cell notes and the grid remains metric-free. In the qualified original snapshot,
some older House actions carry a member's current
Senate label in the detail array. The original catalogue item and the conflicting
detail label both survive. Neither is silently repaired.

Admission checks every success shape, distinct identity, score-period pair,
category, item and metadata field. Percent and alternate score forms must expose
the same native year set. Complete member point arrays must cover the complete
original federal item catalogue. Every full detail object, action array, loader,
catalogue and methodology is read again before the snapshot completes. A changed
category label, point, person context, source selection or transport answer refuses
the entire scope.

Qualification retains the initial transport refusals and differing category
observations separately from the successful complete rereads. Public evidence
defaults to `hash_only`; rights remain unreviewed. See
`tests/test_scorecards_ila_details.py` and the private expansion campaign's
`existing/ila/native-details-qualified/` receipts for complete scope proof and
independent raw JSON comparisons.
