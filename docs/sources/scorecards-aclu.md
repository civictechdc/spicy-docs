# ACLU congressional scorecards

`spicy_docs.sources.scorecards.aclu` reads the publisher's current federal
[Congressional Scorecards](https://www.aclu.org/congressional-scorecards).
It exposes `list_scorecards(context)` and `acquire_scorecard(edition, context)`.
The current reader accepts the publisher-stated 119th Congress. The edition key
comes from that stated Congress; the publisher does not supply an edition ID.

The original HTML embeds a base64-encoded JSON object on
`#aclu-scorecards-app[data-legislators]`. Its complete index contains member and
item arrays. Every original `?legislator=<publisher ID>` page embeds one member,
the complete item catalog, native counters, and that member's disclosed vote
results. This is structured data embedded in HTML. The inspected application
does not request an external rating API.

The reader loads the complete index, the original application renderer, and
every indexed member page. It reconciles identities, descriptions, item IDs,
native counters, and disclosed results. A second complete member pass and
index/renderer reread must preserve those facts. HTML must reach document end,
arrays must be present, and source identities must be unique. An HTTP failure,
missing bootstrap, inconsistent counter, unknown source shape, or changing
source refuses the edition rather than producing an empty update.

The publisher stores `aligned_votes` and `total_votes` counters and displays
`Math.floor(aligned_votes/total_votes*100)%` when a member-detail denominator is
positive. The reader retains both counters and this explicit publisher display
rule. Qualification compares it with original browser-rendered member views,
including a fractional floor, a scored zero, and absent percentages. Renderer
drift refuses acquisition. A zero denominator does not produce a percentage.
Native index null counters and detail zero counters remain separate observations
in member notes.

Member IDs belong to ACLU; `quorum_id` remains a Quorum identifier. Printed
member names provide literal party, state, and district context. Numeric native
state/party/role values and geographic district IDs remain in notes. Geographic
IDs do not become district numbers, and Quorum IDs do not become Bioguide IDs.
The current source-defined roster includes non-voting delegates.

Items retain their native titles, status dates, descriptions, preferred-position
codes, and IDs. The publisher renderer labels position codes as `ACLU Opposed`
and `ACLU Supported`; both the label and original code remain evidenced. Native
status dates are not identified roll-call dates. The browser can display a
different calendar day when formatting its UTC date, so the reader preserves
the native date. Bills and amendments retain every explicit citation occurrence;
a compound amendment item remains one publisher item. No roll number, official
bill ID, or chamber is inferred from a bill prefix.

Only disclosed member/item results become rows. Native `yea`, `nay`, and `other`
actions remain distinct from `aligned`, `not aligned`, and `did not vote`
results. The publisher explicitly excludes `other` from the scorecard. The
catalog can contain an item with no disclosed results; the qualification records
that gap. The underlying vote selection methodology remains partially disclosed.

Public evidence defaults to `hash_only`. Original HTML, renderer bytes,
browser renderings, ordered captures, and independent source comparisons stay in
the private qualification corpus. See `tests/test_scorecards_aclu.py` and
`tests/fixtures/scorecards/aclu/` for synthetic fidelity and refusal fixtures.

Historical formats are separate renditions. The original
[2018 document](https://www.aclu.org/documents/legislative-scorecard-2018) links a
PDF for a partial 115th Congress period. Its presence does not establish a
complete 115th Congress snapshot. Retained historical PDFs require their own
page/item/member/grid qualification through the shared document extraction
pipeline before this reader admits them. Legacy routes and renderer enum labels
for earlier Congresses are discovery evidence, not proof of available archives.
