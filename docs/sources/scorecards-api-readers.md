# AFP and IJM public scorecard readers

The explicit `scorecards.afp` and `scorecards.ijm` readers consume the public
`rds-bt50-scorecard` API on each original publisher's host. They share only the
observed plugin mechanics in `scorecards.rds_bt50`. The caller supplies bounded
HTTP and capture callbacks through `ScorecardContext`; public evidence defaults
to `hash_only`. Full publisher bodies remain in the caller's private corpus.

These readers select the observed current federal edition: AFP native scorecard
`3933` and IJM `3995`, with member score sets identifying session `959` / `119th`.
`list_scorecards()` returns that edition only. Archived editions returned by the
API are not qualified and cannot be passed to `acquire_scorecard()`.

## Source selection and completeness

The public index must contain the logged-out scorecard application and its
publisher-hosted application scripts. The scripts must still consume the first
bill-catalog edition and paginate the complete member array in the browser.
The reader checks the federal identity, exact edition title, unique identifiers,
the publisher's `ratedBills` count, public display configuration, and every
selected member's detail response. A member without this edition's score set
does not become a zero rating. Every detail, the complete catalogs, and display
configuration are read again and must agree before the snapshot is accepted.

This proves closure of an observed API edition. The publisher does not supply
a transaction version or a declared member count. It does not establish an
official congressional roster census or a simultaneous publisher snapshot.
The application's browser page size is not an API page boundary.

The API's `publicFlag` is not treated as an access rule: the observed AFP
current edition has `false`, while the logged-out frontend selects that same
edition without testing this field. Access refusals still stop acquisition.
Changed display rules, hidden members, unexpected grade configurations, nonempty
adjustment ledgers, malformed responses, duplicate identifiers, and changed
second reads refuse the entire edition. A failed acquisition emits no rows.

## Literal values and limits

The API is the selected rendition. `score`, `vote_index`, `presence_score`, and
`possible_score` retain their exact numeric text, including nulls and quoted
ratios. The reader does not copy the frontend's rounding, attendance percentage
conversion, range grades, or calculated lifetime values. IJM's source-stated
range thresholds and grade labels are retained verbatim as structured methodology
text at `$.rangeConfigurations`; the reader does not compute individual letter
grades from them. AFP retains its separate no-grade-conversion guard. Publisher methodology
HTML from `styles.info` is retained as a source observation. It does not make
score reproduction supported.

Bill, roll-call, sponsorship, and cosponsorship items remain distinct. Vote
identity includes the native bill identifier, chamber, exact motion and date,
so multiple motions on a bill remain separate. An explicitly displayed `RC#`
supplies the roll number; the reader does not calculate a session. Member
identifiers come from API fields, never from a headshot filename.

`voteRating`, `sponsorRating`, and `cosponsorRating` are retained as signed
literal weights under named participation rules. The observed application maps
the sign of `voteRating` to Support/Oppose/Neutral for presentation, but this
API-literal rendition leaves preferred-action fields null. A signed coefficient
alone does not establish a preferred legislative action or a universal formula.
Sponsorships remain bill-linked even when the source coefficient is zero.
Action comments survive in result `reason_text`. General catalog rationale
comments and categories have no exact field in the frozen V1 tables and remain
unmapped; they are not relabeled as scoring rules. Preserve the private capture
when those fields are needed. Published source titles and action records are
otherwise preserved without official congressional data substitution.

## Qualification

Synthetic tests in `tests/test_scorecards_afp.py` and
`tests/test_scorecards_ijm.py` exercise current selection, literal numeric values,
multiple actions, sponsorships, identifier stability, drift and whole-edition
refusal. They establish behavior for those inputs, not live availability.

The retained API qualification campaign is dated 2026-10-03. AFP completed full-current repeated acquisition and installed-package replay.
IJM's original public index first returned HTTP 403 through direct acquisition.
A later, explicitly authorized retry through existing Zyte `httpResponseBody`
transport returned publisher bytes and exposed its grade configuration. IJM's
full-current repeated-capture qualification remains pending. The earlier refusal
and proxy provenance remain separate evidence; a browser-rendered DOM cannot
stand in for source API bytes. Neither reader claims historical support.

Original sources: [AFP national scorecard](https://americansforprosperity.org/national-scorecard/)
and [IJM scorecard](https://scorecard.ijm.org/).

## Explicit IJM rendered API rendition

IJM alone also accepts a complete HTML document whose body contains one literal
`pre` JSON text node and an optional empty browser JSON-formatter container.
This supports the observed Zyte `browserHtml` rendition of the original API
URLs. The original DOM is captured unchanged; its provider provenance must say
that it is rendered HTML, not publisher response bytes. A missing content type
remains missing. Scripts, additional body content, nested markup, duplicate JSON
keys and incomplete documents refuse. AFP does not opt into this rendition.

Every affected row and nested citation receives the locator prefix
`html:body/pre[1]::json:`. The snapshot records
`rds-bt50-api-literals-with-ijm-rendered-pre-json/1`; native JSON captures keep
their native locators. Repeated reads compare decoded literal data, permitting
a retained native response to be corroborated by a rendered response without
relabeling either capture. This remains the API numeric rendition: range grade
calculation and browser-rounded rating display remain outside its scope.

The host selects the transport explicitly. Original index and script assets
continue to use publisher response bytes; only IJM API routes use the opted-in
DOM rendition. Complete capture and repeated-source checks still apply.
