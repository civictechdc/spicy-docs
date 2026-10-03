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
