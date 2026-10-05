# FCNL selected congressional actions

`fcnl` reads publisher-selected public Quorum sheets linked by the Friends
Committee on National Legislation's original `/congress` route. It preserves
selected member actions and source context. These sources disclose no aggregate
member rating, so the reader emits no metrics or member ratings.

The named `2026-war-powers-current-roster` rendition reads the original
“Advocacy Teams 2026 Campaign Policy Tracker” page and its two native chamber
sheets. The campaign year does not become a Congress for the whole tracker:
its item labels explicitly span multiple Congresses. The introduction says
“SJ Res 83” where a Senate column says “SJ Res 93.” Both survive; the reader
does not attach the introduction's roll-call link to the differing column.
Exact matching native labels can retain their original official vote links
and the literal Congress/session/roll fields encoded by those source URLs.
Links are source observations; they do not establish official action comparison.

The separate `118-votes-current-roster` rendition reads the publisher's House
and Senate vote pages and their 118th-labelled sheets. Their source row filters
select current people, so these are selected historical actions on a current
roster. They do not establish complete historical congressional populations or
member terms. Member period fields remain NULL; the item and sheet periods
stay separate.

The reader reuses `ScorecardContext`, the shared bounded acquisition and
`quorum_public` decoder, metadata retention and stable reread comparison. The
publisher-specific code selects exact original page/sheet identities, reads
JSON string literals without executing JavaScript, handles the standalone
`District` field and maps only reviewed native cell labels. `voting_record`,
`stance_record` and `sponsorship_record` remain different source item kinds.
Sponsorship links to the publisher's bill identity, without an invented roll
call. Internal Quorum member and vote/bill IDs do not become official IDs.

Every source-defined roster row and visible action cell survives, including
blank CSV cells. Cell notes distinguish an absent cache key from an explicit
NULL. Each result's source locator names its original CSV cell and the selected
JSON capture's exact cache entry; shared replay verifies both capture identities.
“Yea,” “Nay,” “Missed,” “Support,” “Oppose,” “Delegate,” “Primary Sponsor”
and “Original Cosponsor” remain publisher-displayed strings. They are not
inferred official actions or preferred publisher positions.

The native exported/cache District and the displayed name sometimes differ
between district `0` and `1`. The exported standalone field supplies typed
state/district; both literal occurrences remain in member notes. The complete
native member record, CSV fields, selected page, introduction, links, row
filters and column metadata remain source-located. Cached people outside the
selected roster remain metadata and do not create member rows.

Completeness requires the original publisher selection, complete public JSON
cache, declared row count, unique member/column identities, matching visible
CSV headers/order/EOF and every action cache/display label. A second complete
read must agree on selected source facts. Transport cache timestamps remain
in the original captures and initial source metadata; the shared reread helper
does not treat them as rating facts. Missing pages, unknown item kinds or cell
codes, changed selection/notes, partial exports and failed HTTP responses
refuse the whole update. The host preserves prior rows on refusal.

The newest named campaign in the retained publisher surface is not a complete
publisher chronology. Other campaign, bill, staff and dashboard widgets remain
catalogue leads. Their existence does not qualify an aggregate scorecard or a
historical cohort. Original response bytes and discovery failures remain
private; public evidence defaults to `hash_only`.

The private source qualification and remaining-edition catalogue are under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/finish-20261004/fcnl/`.
