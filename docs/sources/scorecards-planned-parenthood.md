# Planned Parenthood Action Fund congressional scorecards

`planned_parenthood.PPFAReader` reads the original publisher-linked VoterVoice
application. The publisher index links the plugin, the plugin names `PPFA`, and
the public app supplies its anonymous API header and scorecard client. The shared
`votervoice_public` helper handles bounded acquisition and native JSON validation;
this reader owns Planned Parenthood's periods, items, positions and table mapping.

`list_scorecards(context)` reads both active and inactive federal catalogs. It
returns configured editions, preserving the exact native edition ID and period.
Empty archived configurations remain captured observations. They do not establish
retirement or an acquired zero-member scorecard. `acquire_scorecard(edition,
context)` refuses an empty scoring array, failed detail, duplicate identity,
unknown factor, missing action-group member, or changed complete reread.

The accepted rating rendition contains the complete original `Scorings` array
and every advertised criterion detail. Native VoterVoice occupancy and politician
IDs remain distinct source identities. Member names, chamber, party, state,
zero-padded district and remaining native metadata survive unchanged. An absent
score becomes the source client's literal `N/A`; a reported zero stays zero.
Numeric source scores are preserved without calculating a new score.

The publisher explicitly distinguishes the score shown by individual Congress
from its current cumulative profile score. Its original page describes the latter
as votes during the current and preceding six sessions of Congress. The reader
retains that methodology and leaves cumulative profiles to a distinct rendition.
It does not relabel this rolling period as a lifetime or annual score.

Every advertised item remains separate, including multiple actions on one bill.
The native `Roll Call Votes`, `Sponsorship` and `Custom Action` forms survive.
An amendment citation occupies `amendment_citation_text`; source bill citations
remain in `bill_citation_text`. A native boolean stance is explicit. When absent,
a single original “A vote FOR/AGAINST” paragraph supplies its literal preferred
position, without conversion to a boolean. Undisclosed positions remain NULL.
All explanation HTML, native outcome and motion/proposal metadata survive in
item methodology rows. Every literal reference URL survives, including source
links whose chamber or roll differs from the surrounding prose. Resolution must
retain those conflicts rather than silently repairing the source.

Member item rows retain the exact publisher action-group label, raw factor
position and numeric `effect`. The reader does not treat an effect as a weight,
infer inclusion flags, or reproduce a score. Advertised unconfigured criteria
with empty position groups are preserved only when no scoring factor requires
an action from them.

`PPFACriteriaReader` selects an independent `:criteria` edition key. It retains
all original criterion action groups without requiring or inventing a rating
measurement. This allows the archived 115th Congress details to remain useful
when the original scoring array is empty. Member identities come only from the
original occupancy IDs and display names. State, district, party, chamber,
ratings and metric participation remain NULL unless that rendition states them.
Repeated native name observations survive in member notes.

Completeness requires terminal JSON arrays, unique source identities, all scoring
factors reconciled to their exact criterion groups, and independent equality of
the entire active/inactive catalogs, selected scoring array and every selected
criterion detail. Catalog lengths are measured observations, not separately
publisher-declared numeric totals. Private qualifications retain that distinction,
raw originals, stable rereads, ordered `captures.json`, complete table references,
independent original comparisons and shared SpicyRegs replay results.

Use `hash_only` by default. The public bootstrap header receives only fixed,
reviewed GET requests on the original VoterVoice API host and never appears in
public evidence. Bootstrap byte redistribution via `full` refuses. Request header
names and a canonical digest may be retained privately; header values remain in
the private original capture. Transport, scheduling, retries and scoped publication
belong to the caller.

Campaign evidence and integration entries live outside the repository under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/planned_parenthood/`.
The focused fixtures are synthetic. The original-source qualification and shared
replay receipts establish source acceptance; fixtures alone do not.
