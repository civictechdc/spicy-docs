# U.S. Chamber archived composite scorecard

`us_chamber_2019.py` reads Chamber's original application, contemporaneous
methodology and complete member/item JSON files through a selected archived
rendition. `2019` is the publisher's route and edition label. Its methodology
states a legislative period from the beginning of the 116th Congress through the
Senate USMCA vote in January 2020. The reader preserves both observations rather
than assuming a calendar-year boundary.

The original method gives Annual Score three components: Legislative (80%),
Leadership (10%) and Bipartisanship (10%). It describes party-relative rankings
for Leadership and Bipartisanship, a Lifetime average that continues across
breaks and chamber changes, and additional credit for USMCA leaders. The extra
credit amount and full ranking inputs are undisclosed. Source component weights
and all five published values survive; the reader calculates no replacement
score. Nonnumeric `N/A` stays nonnumeric. `NA` spelling normalizes to `N/A`, with
the literal source value retained in rating notes.

The method's chamber vote counts must reconcile to the complete item catalogs.
Every member must have the exact reviewed metric, context and component-cell
fields. All selected originals must repeat with identical bytes and archive
custody. Member keys use exact chamber, state, district and source name;
`uniqueid` remains a publisher ID without an asserted Bioguide namespace.
The qualification receipt records measured populations and all source columns.
It does not substitute an expected official roster size.

The complete House catalog includes `hl41`, H.R. 5674, but every member record
omits that column. The reader retains the item and its Leadership participation
with no fabricated results. A newly disclosed `hl41` column or an additional
unreviewed gap requires requalification. Bipartisanship scores have no disclosed
item grid in these files. Native member facts, rank descriptions, award
designations and party-leader advisory text remain observations, not inferred
eligibility exclusions.

Legislative `+`/`-` cells denote the publisher's “Correct”/“Wrong” vote labels.
Leadership `+`/`-` cells carry the application's explicit cosponsorship labels.
Blank cells remain blank; the vote renderer labels them `No Recorded Vote`,
while the leadership renderer supplies an empty label. No blank cell becomes
an official action, contribution or invented count exclusion.

Two native leadership cells conflict with their catalog targets: Joaquin Castro
has `+` on `hl33`, H.R. 2474, and Debra A. Haaland has `+` on `hl36`, H.R. 448,
although both item positions are `Oppose`. The reader retains the cells, the
explicit item targets and the publisher's symbol labels. It records the
conflicting source facts in `native-display` methodology observations and the
private qualification receipt. It does not correct the publisher's scores.

Native item IDs distinguish roll-call and leadership actions on the same bill.
Empty nomination bill fields stay absent. The two Senate rolls with
`(2nd session)` retain that literal text; their original official links also
retain the precise numeric roll and session. Titles, internal labels, complete
descriptions and source letter links remain in item methodology observations.
An asterisk in a title does not become an inferred item weight.

`source_url` identifies the actual captured archive response. Capture records and
`native-display` retain the original publisher URL, archive URL and archival timestamp. Public
evidence defaults to `hash_only`; the retained source bytes stay private.
Current counterpart requests and their failures remain separate evidence.
This archived rendition does not establish current 116th, 118th or 119th
availability, nor qualification of Chamber's other historical formats.

Use `list_scorecards(context)` and `acquire_scorecard(EDITION, context)` with the
shared bounded acquisition and ordered replay interfaces. Focused refusal and
fidelity cases are in `tests/test_scorecards_us_chamber_2019.py`. Campaign
captures, source comparisons and replay receipts remain outside the repository.
