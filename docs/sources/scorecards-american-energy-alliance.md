# American Energy Alliance scorecard

`american_energy_alliance.py` reads the original publisher's WordPress
DataTables endpoint selected by its scorecard page. It supports the explicit
119th Congress selection labelled `2025 - 2026`. See the source census for
other advertised Congresses; they need separate acquisition qualification.

The reader sends bounded read-only form POSTs to
`https://www.americanenergyalliance.org/wp-admin/admin-ajax.php`, with
`action=aea_datatable_action`. The publisher tables are `house`, `senate`,
`chamber-votes`, `chamber-bills`, `member-votes`, and
`member-co-sponsorship`. Chamber selection and Bioguide `congID` identify the
requested source scope. No third-party rating API or API key is involved.

Each source page must reconcile its unfiltered `recordsTotal`,
`recordsFiltered`, requested offset and returned length. The reader follows
all pages, refuses missing or repeated source identities, and requires a
nonempty roster for each chamber. Every disclosed member action must match
the corresponding publisher item ID, preferred action and literal roll-call
identity. A second complete read must agree on every roster, item and member
action set. Methodology, score headings and period labels also receive a
stable reread. Failure refuses the edition; it never emits a successful empty
snapshot. The pagination bound is 20,000 source records per selected table.

Source ratings remain literal decimal strings. The Senate's integer
`full_term_score` becomes its literal decimal spelling and retains the source
`6 YEAR SCORE` heading and relative period. It does not receive current
Congress item participation. The member page's `averageScore` is a chamber
average and does not become a member lifetime rating.

Roll-call and co-sponsorship components retain the publisher's methodology
paragraph, including its distinct scoring rules. The reader does not turn
those rules into a universal weighted formula or reproduce published scores.
An explicitly empty chamber bill list does not fabricate co-sponsorship
items. A member's disclosed action set may be smaller than the chamber item
set; its complete declared count remains evidence and absent actions remain
absent. Source descriptions and action rows remain source-located JSON in
methodology or reason fields. Explicit bill citations and Bioguide identifiers
remain available for downstream exact resolution.

Public evidence defaults to `hash_only`. Original HTML and JSON bytes and
exact read-only POST bodies remain in the private retained capture set; they
are not automatically redistributed. `metadata_only` and rights-established
`full` remain context-level choices.

See `tests/test_scorecards_american_energy_alliance.py` for source-faithful
fixtures, page/count reconciliation, missing member actions, distinct metric
periods, duplicate identities, shape drift, stable reread and acquisition
refusal checks. Live measurements and ordered capture hashes belong in the
private qualification receipt, rather than this reusable source description.
