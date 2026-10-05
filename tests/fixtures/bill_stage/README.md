# Native BILLSTATUS stage regressions

These are exact official GovInfo BILLSTATUS documents retrieved on 2026-09-28.
`provenance.json` records source URLs, complete-file SHA-256 values, and the
expected bounded reading. No source elements were edited or synthesized.

The cases exercise a failed veto override, an agreed resolution whose timed
passage and undated introduction share a day, and a failed bill-passage vote.
The independent comparison source is unitedstates/congress at
`8184bcb13160da2389dea4c902de67817db681fc`; the actual fixture bytes come from
GovInfo, not the community collector's derived JSON.

Three more, retrieved 2026-10-03 by the round-4 Hana audit
(`corpora/mcp-chaos-2026-10-02/round4/audit-hana/pub/`, GET log beside them;
`retrieved_at` per file in `provenance.json`), bind the chamber scope of the
calendar and floor matchers: S. 3062 and S. 545 were reported by Senate
Judiciary and placed on the Senate's own calendar, so they read `committee`,
not `other_chamber`; H.R. 6719, placed on the Senate calendar after House
passage, still reads `other_chamber`. S. 3062 is byte-identical to its member
of the GovInfo bulk zip `BILLSTATUS-119-s.zip` read at 07:59Z the same day.
The same three documents carry the committee activities (S. 545 lists
`Referred To` twice at one instant) and the "for portions of this bill" short
title (H.R. 6719) that `bill_committee_activities` and `short_title` test.

Ten more, retrieved 2026-10-03 at 11:49Z by round 5 (GET log in
`corpora/mcp-chaos-2026-10-02/round5/implementation-spicydocs.md`), bind the
stage hold, the motion and "disagreed to" guards and vitiated passage: H.R.
7257, S. 1377, S. 5600, S.J.Res. 49 and S. Res. 520 (119th), H.R. 2579 (115th),
S. 94 and S. Res. 333 (116th) and S. 734 (117th) are whole documents.
H.Con.Res. 14 (119th) is 2,358,002 bytes whole, so
`BILLSTATUS-119hconres14.actions.json` keeps only its 35 actions as
`parse_bill_status` reads them, in the publisher's order, with the whole
document's URL, size and SHA-256.

Five more, retrieved 2026-10-03 at 14:15Z, bind the two rungs the owner added in round 5:
`passed_both` (H.R. 952 and S. 2403, passed by both chambers, and H.Con.Res. 11, agreed to by
both; each read `passed_chamber` before) and `calendared` (H.R. 1013, reported and placed on the
Union Calendar, and S. 4378, placed on the Senate Legislative Calendar under Rule XIV without a
report; they read `committee` and `introduced`). S. 3062, S. 545 and S. 94 now read `calendared`
too. All whole documents.

Sixteen more, retrieved 2026-10-03 at 18:27-18:28Z by round 6 (GET log
`corpora/mcp-chaos-2026-10-02/round6/impl-D1/pub/get.log`, all 200), bind rule F
and the `cleared` rung. A mention is not an event: H.R. 1114 (assuming sponsorship
read `introduced`), H.R. 8872 (a Rules Committee resolution's report read
`committee`), S. 314 (a star print), H.R. 744 (a report listed above its own
placement); the guards S. 1602, S. 1364 (117th), S. 1781 (108th) and H.R. 2640
(118th). `cleared`: S. 240 and S. 283 (the Senate agreed to the House
amendment), H.R. 2400 (`passed_both`, the Senate's amendment pending), S. 3186
(111th, "Cleared for White House."). H.R. 3377 binds a private law's signing
date. H.R. 3944 (119th, 481,533 bytes), S. 1383 (119th, 831,332 bytes) and
H.J.Res. 31 (116th, a conference report agreed by both chambers, 565,579 bytes)
are kept as `*.actions.json` excerpts like H.Con.Res. 14, each recording the
whole document's URL, size and SHA-256 and its expected stage. H.R. 952, S.
2403, H.Con.Res. 11 and H.Con.Res. 14 read `cleared` since round 6.

Four more, retrieved 2026-10-05 at 04:17Z (GET log
`corpora/mcp-chaos-2026-10-02/round6/impl-E/pub/get.log`, all 200), bind the
enrolled text the document lists: S.Con.Res. 29 (119th; the House agreed
"without objection"), H.Con.Res. 259 (108th; no action states the House's
agreement to the Senate amendment) and H.Con.Res. 20 (110th; the Senate
vitiated its amendment to the preamble) read `passed_both` from their actions
and `cleared` with their listed text versions; H. Res. 798 (116th), a House
simple resolution printed "Enrolled Bill" for the Senate, keeps `other_chamber`.
All whole documents. Since then `expected_stage` in `provenance.json` is the
reading `bill_family` publishes: the actions with the document's text versions.
