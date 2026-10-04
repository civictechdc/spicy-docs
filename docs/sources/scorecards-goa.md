# Gun Owners of America federal scorecards

`spicy_docs.sources.scorecards.goa` reads the original congressional application
linked from [GOA's scorecard page](https://www.gunowners.org/scorecard/).
The separate [candidate guide](https://www.gunowners.org/grades/) is a discovery
input; its incumbent and challenger grades are not the application's numeric
edition scores.

## Select the rendition explicitly

`GOAReader.list_scorecards(context)` returns the publisher's active federal
edition catalog. Historical editions that the application still makes active
remain historical editions. The latest explicitly named Congress is marked
current. `GOAReader.acquire_scorecard(edition, context)` reads a complete selected
scoring array and every advertised criterion detail.

`GOAAggregateReader` selects the complete federal chamber table independently.
Its items, member contexts, numeric scores and scoring factors are source backed.
Criterion explanations, preferred positions, detailed action labels and profile
cumulative scores are outside this rendition. Choose this class explicitly;
the detailed reader never silently falls back after a failed request.

The retained qualification selected detailed renditions for the 115th, 116th,
117th and 119th Congresses, and the aggregate rendition for the 118th. See
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/goa/`
for the exact original captures, independent comparisons, ordered manifests,
references, qualification receipts and frozen integration entries.

## Original acquisition and completeness

The publisher page names its VoterVoice plugin, which names the `GunOwners`
application. The application publishes its anonymous API header and scorecard
client. The reader confines that header to reviewed GET requests under
`https://www.votervoice.net/Api`; bootstrap and publisher requests receive none.
The `Federal` government must identify `./USA`.

The client requests these native routes:

- `/Governments?association=GunOwners&activeScorecards=true`
- `/Scorecards?association=GunOwners&government=./USA&active=true`
- `/Scorecards/{publisher_edition_id}/Scorings`
- `/Scorecards/Criteria/{publisher_criterion_id}?association=GunOwners`

These are unpaginated JSON arrays or objects. Complete bounded response reads
must reach EOF. Editions, member office occurrences, items and member factors
must have unique native identities. Every factor must belong to the selected
edition's advertised criteria. In the detailed rendition every factor also
reconciles to a member occurrence in the criterion's complete position groups.
The entire federal catalog, selected scoring population and selected details
must agree on an independent reread. Array lengths are measured source
populations; the API does not provide separate numeric count totals.

HTTP errors, malformed JSON, empty scoring populations, undisclosed factors,
duplicate identities, missing action groups and reread drift refuse the whole
selected rendition. The host preserves any prior accepted rows.

## Preserve the publisher's meaning

- `official.id` is the VoterVoice occupancy ID. `official.politicianId` is a
  different source identity; both survive as named source IDs. Native office,
  name, party, district and remaining member fields survive. Historical arrays
  can include contexts outside today's roster; the reader does not replace them
  with current congressional identities.
- The chamber table's `score` is an edition score. The application explicitly
  renders an absent score as `N/A`; it remains nonnumeric. Zero remains zero.
  Per-politician and per-office profile scores summarize other periods and are
  not substituted for an edition score.
- Native criterion IDs retain separate roll calls, sponsorship and custom
  actions. Item titles, bill citation spelling, visible dates and roll numbers
  remain literal. Official reference URLs survive independently, including
  publisher text/reference disagreements and historical HTTP links. The reader
  does not fetch those congressional records again.
- Detailed action labels come from the publisher's position groups, including
  its spelling and terminology. Aggregate actions retain the native numeric
  `position` code or NULL. Every original factor survives in `reason_text`;
  its `effect` survives as the numeric contribution. Negative effects and zero
  effects remain distinct. No formula, weight, inclusion flag or official action
  is inferred.
- `publisher_position_text` preserves the explicit `supportsMotion` boolean as
  `true` or `false`, with its exact capture/field locator. Custom-action prose
  may discuss extra credit without that boolean; its preferred position stays
  NULL. Each detailed criterion's non-population fields survive as literal JSON
  in `scorecard_methodologies`, including explanation HTML and outcome metadata.

The source item and action locators name the capture that supplied a detail when
the main row came from the edition catalog or scoring array. Publication uses
`hash_only` or `metadata_only`; the reader refuses `full` evidence because the
public bootstrap carries a header value. Original source bytes and private
model observations are not automatically republished.

## Retained recovery work

The 118th criterion `M-4358-9910` returns HTTP 500 with `Sequence contains no
elements`, directly and through Zyte. The complete aggregate edition is still
available. Its missing detailed rendition remains unresolved, not retired.
The inactive 113th catalog advertises an empty criteria list and its scoring
route returns `[]`; that observation is not a complete rating edition or proof
that historical scorecards never existed.

Individual profile requests for former officeholders can return HTTP 400 with
`This person is no longer in office.` Those refused originals stay in the
private discovery corpus. They do not invalidate or remove historical member
rows that the complete edition scoring array publishes. Candidate-guide grades,
earlier HTML grade tables and cumulative profile measurements require separate
source scope and qualification before admission.
