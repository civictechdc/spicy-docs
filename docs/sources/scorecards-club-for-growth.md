# Club for Growth Foundation

`club_for_growth.py` reads the original publisher's complete, unfiltered 2025
House and Senate HTML tables and their linked member profiles. The source
publisher is Club for Growth Foundation; Club for Growth hosts the source
pages. The census identity remains `club_for_growth`.

Each roster must have the selected year and chamber, `all` party/state filters,
the reviewed rating columns, complete member/detail row pairs, and unique
Bioguide identifiers in its original profile links. Both literal annual and
lifetime percentages remain source values, with annual rank kept separately.
`n.a.` remains a nonnumeric source value. Senate blank or `00` districts remain
literal source fields. Profile score/rank spellings must reconcile with the
roster's presentation before a snapshot can be accepted.

Every linked profile's complete current-year action table is captured. Full
action definitions must reconcile with the source methodology's chamber item
counts. A member may disclose only a subset of that item set; the reader keeps
every disclosed action and does not fabricate absent rows. Preferred actions,
member actions, narrative descriptions, and explicit bill/amendment citations
remain source facts. Nomination and procedural actions remain distinct. No
roll-call number or Congress is derived from a calendar year alone.

Several items share a bill title while describing different actions. The
reader identifies an item by the chamber, edition and its position in the
first complete original profile definition table, under a versioned rule.
Member actions join through the exact title, complete narrative and preferred
action; they never join by bill title alone. A second complete read must agree
on all rosters, profiles, edition links and methodology. Any failure refuses
the update.

`ClubForGrowthReader` additionally accepts exact privately retained, reviewed
PDF header observations and an independently reviewed source crosswalk. The
original PDFs and observation bytes must match their qualification digests.
The PDF item order differs from the HTML order, so a publisher-specific,
versioned mapping names the exact source action for each weight. Boundary
whitespace follows the HTML text extraction rule; words, internal spacing,
positions and weights must match. Changed narratives or weights require
requalification. PDF titles retain their literal misspellings as additional
source methodology observations. Each weight points to the original PDF,
physical page, private observation ID and record path.

The ordinary module reader accepts the complete HTML rendition with PDF
weights pending. The injected reader selects the reviewed PDF weights as
well. Both retain literal published ratings; neither reproduces a weighted
score. Lifetime ratings receive no current-year item participation. The PDF's
point/X/-/I ledger has no explicit token legend in the reviewed source; it is
a separate available rendition and does not replace HTML `Y`/`N`/`A` actions.

Source bodies and semantic observations remain private by default. Public
evidence uses `hash_only`; structured assets require a distinct private
retention callback returning a fresh UUID4 observation ID. Direct acquisition
uses the shared bounded transport; a host may inject its existing Zyte
`httpResponseBody` transport when the publisher blocks requests. Proxy mode
and provider request IDs belong in the retained capture receipts.

See `tests/test_scorecards_club_for_growth.py` for literal-rating fixtures,
source omissions, repeated bills with distinct actions, complete source
validation, stable reread, pinned PDF/source mappings and refusal behavior.
Historical editions require separate qualification through the production
reader before their source selections are enabled.
