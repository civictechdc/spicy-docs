# IPAA captured 119th-period ratings

`ipaa_rendered.IpaaRenderedReader` consumes the named 2026-10-19 House and
Senate browser observations. The existing `ipaa_momentum` native-item reader
and its October 5 qualification remain separate and unchanged.

The host supplies exact pinned DOM observation bytes and the recorded lifetime
request through the existing qualified `reader_inputs` mechanism, plus a private
`retain_observations` callback. The reader attaches each observation to its
captured publisher page using the maintained private-observation helper. It
does not label a DOM observation as an HTTP response, start a browser, calculate
scores or refresh the live site. A module-level call without these inputs refuses.

The reader checks the selected period/chamber, empty filter, complete page set,
headers, row counts, page controls and final disabled Next button. Rendered
member IDs must match the current native KnowWho IDs, recorded lifetime request
and successful lifetime response exactly. Native per-vote identity variants
remain inspectable; the displayed row does not resolve a person across periods.
Every displayed vote cell and session score keeps its original text and private
observation locator. Literal `-1%` remains numeric `-1` with unknown meaning;
it is not converted to zero, absence or a reconstructed score.

Lifetime values come from a separate native POST response. The captured UI has
no lifetime column. The metric keeps the publisher client's `Lifetime Score`
label and lifetime period, with unstated endpoint dates and unit. It does not
inherit the 119th Congress as its lifetime window. HTTP failure or a missing
member refuses the acquisition instead of producing the client's fallback `N/A`.

The private originals and capture manifest are under
`~/Work/corpora/spicyregs/scorecards/ipaa/20261019-rendered/`. The measured page
and member bounds are pinned in the reader from that manifest. Qualification
outputs remain private beside the recovery work; no scheduled activation or
publication follows from reader support. Public evidence defaults to hash-only.
