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
