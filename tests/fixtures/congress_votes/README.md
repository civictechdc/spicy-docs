# House Clerk and Senate LIS roll-call vote fixtures

Complete, unchanged publisher XML bodies for one real vote per chamber,
captured keyless on 2026-09-19. Both digests match the 2026-09-18 measurement
in `docs/research/legislative-data-map-2026-09-18.json` (`samples.clerk-vote`,
`samples.senate-vote`) exactly, so neither file changed between that
measurement and this capture. These U.S. government roll-call records are
public domain.

| Fixture | Publisher response | Bytes | SHA-256 |
| --- | --- | --- | --- |
| `clerk-roll240.xml` | [`clerk.house.gov/evs/2025/roll240.xml`](https://clerk.house.gov/evs/2025/roll240.xml), keyless | 82,515 | `0297b0c76d3c14452a91daf9828943e5669c00dcc408c07bc80870b9d8223542` |
| `senate-vote-119-1-00001.xml` | [`www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00001.xml`](https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00001.xml), keyless | 28,670 | `9d71d78a54c83522babd743209ca4a1a27baa2df122d6830c50ec2aa512ea17e` |
| `senate-vote-menu-119-1.xml` | [`www.senate.gov/legislative/LIS/roll_call_lists/vote_menu_119_1.xml`](https://www.senate.gov/legislative/LIS/roll_call_lists/vote_menu_119_1.xml), keyless -- **excerpt**, see below | 19,841 | `55c6f51697a46eac80bf151971bf6d9f428681e7eb1b54f828d7a62c3502789d` |

Both vote-body fixtures are the complete, unmodified publisher response and
are well under the 200 KB bound. Neither route takes a credential.

The menu fixture is not complete: captured 2026-09-19, the real
`vote_menu_119_1.xml` body is 419,112 bytes (sha256
`bbf37be1e0fe327fb6cd623cc7b2ed56253f5410ec0066831ba5eba605244a0c`) -- over
the 200 KB fixture bound named in the gap this fixture closes (A4), because
the 119th Congress's 1st session had recorded 659 votes by the capture date.
Per that bound, `senate-vote-menu-119-1.xml` keeps a **byte-exact head plus
tail excerpt** of the real response rather than the whole body: the first six
`<vote>` elements (`vote_number` 659 down to 654, in the publisher's own
newest-first order, including one `<en_bloc>` batch-confirmation vote) and
the last four (`vote_number` 4 down to 1, including two votes whose
`<question>` carries a nested `<measure>`), each copied verbatim from the
real response and concatenated around the unchanged `<vote_summary>`/
`<votes>` header and footer -- nothing in either kept span was rewritten,
reformatted or re-encoded. The table's SHA-256 is this 19,841-byte excerpt's
own digest (what the file on disk actually hashes to); the digest above is
the full 419,112-byte body's, for anyone re-fetching the live route to
confirm the excerpt is still a faithful subset.

## What each fixture is

`clerk-roll240.xml` -- 119th Congress, 1st session, roll 240 (H.R. 3424, the
SPACE Act, "On Motion to Suspend the Rules and Pass," 8-Sep-2025). Root
`<rollcall-vote>` with an external DOCTYPE
(`-//US Congress//DTDs/vote v1.0 20031119 //EN`), which
`reading/xml.py::parse_xml(allow_external_doctype=True)` tolerates without
resolving. 430 `<recorded-vote>` rows across three `totals-by-party` rows
(Republican, Democratic, Independent) that sum exactly to the
`totals-by-vote` grand total (397 Yea, 1 Nay, 0 Present, 32 Not Voting) --
only three spelled vote values appear (`Yea`, `Nay`, `Not Voting`); the DTD's
wider vocabulary (`Aye`/`No`/`Present`, used on a plain RECORDED VOTE rather
than a YEA-AND-NAY vote) is accepted by `normalize_vote` but not exercised by
this fixture.

`clerk-2026-roll163.xml` -- 119th Congress, 2nd session, roll 163
(13-May-2026), the complete response of
[`clerk.house.gov/evs/2026/roll163.xml`](https://clerk.house.gov/evs/2026/roll163.xml)
captured keyless on October 3, 2026 at 07:36:31 UTC by the round-4 Emeka audit
(`corpora/mcp-chaos-2026-10-02/round4/audit-emeka/clerk/`), 93,654 bytes,
SHA-256 `6e34f65714a28f6f151729df85b500f7345a2cfe5f1e2318e07ce5d32bfc94d8`.
A divided vote whose party totals (Republican 34/179/0/4, Democratic
78/129/0/5, Independent 0/1/0/0) the audit read from this file and from the
published member rows alike; `party_totals_json` is tested against both.

`senate-vote-119-1-00001.xml` -- 119th Congress, 1st session, vote 1 ("On
Cloture on the Motion to Proceed S. 5," January 9, 2025). Root
`<roll_call_vote>`, no DOCTYPE. 99 `<member>` rows (84 Yea, 9 Nay, 0 Present,
6 Not Voting -- the Senate calls this bucket `absent`); `<tie_breaker>` is
present but empty (`<by_whom/>`, `<tie_breaker_vote/>`), since the vote was
not tied. Three of its members -- Cantwell (`S275`), Sanders (`S313`) and
Warner (`S327`) -- are long-serving senators who are also in
[`tests/fixtures/legislators/legislators-current-excerpt.json`](../legislators/legislators-current-excerpt.json),
so the LIS crosswalk test in `tests/test_congress_votes.py` reuses that
excerpt rather than adding a second one; the other 96 members resolve to
`bioguide_id=None`, since that small excerpt (5 of 539 current legislators)
carries only those three.

`senate-vote-menu-119-1.xml` -- the 119th Congress's 1st-session Senate
roll-call index (see above for how it was excerpted). Its ten `<vote>`
entries are exactly the real menu's first six and last four, in the
publisher's own order: `vote_number` 659 ("Motion to Invoke Cloture: Sara
Bailey to be Director of National Drug Control Policy") down through 654,
then 4 down through 1. The last entry, `vote_number` 1, is the same vote
`senate-vote-119-1-00001.xml` carries in full, so the locator this menu
entry builds round-trips to that already-fixtured file without a second live
fetch. Vote 655 is the excerpt's one `<en_bloc>` batch-confirmation vote (97
`<matter>` rows, no vote-level `issue`/`question`/`result` of its own); votes
4 and 3 each carry a `<question>` with a nested `<measure>` (`S.Amdt. 23`,
`S.Amdt. 14`) -- the one other shape the menu states beside the plain form.

## Refusal and identity fixtures

Refusal tests in `tests/test_congress_votes.py` mutate small
synthetic-but-realistic bodies (`CLERK_MINIMAL`, `SENATE_MINIMAL`,
`SENATE_MENU_MINIMAL`) rather than these real files, so a shape violation is
isolated to exactly the field under test. The identity-proof tests reuse the
real fixtures directly, parsed against a deliberately wrong `VoteLocator` or
a deliberately wrong `(congress, session)` pair.

## Clerk not-served envelope

`clerk-2026-roll315-not-served.xml` is the House Clerk's complete answer for a
roll file it does not serve: [`clerk.house.gov/evs/2026/roll315.xml`](https://clerk.house.gov/evs/2026/roll315.xml),
HTTP 200, `application/xml; charset=UTF-8`, captured keyless on October 3,
2026 at 08:01:29 UTC, 65 bytes, SHA-256
`6ac9298d6cd017c739f6eadd6251525dfc0b83d9e9888d07c21bf5f65dbadee2`. The
session's last roll was 314; rolls 316, 318, 320, 330 and 999 of 2026 and
roll 363 of 2025 answered the same envelope naming their own file (captures
under `~/Work/spicy-stack/corpora/mcp-chaos-2026-10-02/round4/scoutD-receipts/clerk/`).
The Clerk's EVS index pages this directory used to hold (`clerk-index-2020/`)
answer 404 for every year since October 2, 2026; the lister that read them was
removed (`docs/decisions.md`, 0.54.0).

`clerk-unnamed-envelope.xml` is **synthetic**, not a capture: an `<xml>`
envelope whose text names no roll file (38 bytes, SHA-256
`066e29e14699ddb65b536b8ba5488481585d36a7b3894d603aa9e8dccff8e817`), standing
for an outage or reworded error page. Only an envelope naming the requested
file proves a roll unserved; this one must refuse and never end a session's
forward probe (ss-xus7).

## Rarer Senate spellings

Two complete, unchanged Senate LIS responses, captured keyless on September
26, 2026 at 12:54 UTC, pin the spellings the 108th-118th surfaced beyond
Yea/Nay/Not Voting/Present, each counted in the file's own `<count>` block:

| Fixture | Publisher response | Bytes | SHA-256 |
| --- | --- | --- | --- |
| `senate-vote-117-1-00059.xml` | [`vote1171/vote_117_1_00059.xml`](https://www.senate.gov/legislative/LIS/roll_call_votes/vote1171/vote_117_1_00059.xml) | 29,316 | `a7fd32fce350da7ff2a71be80145d893765da3dd47f4a40c4ba6ef693582354d` |
| `senate-vote-108-2-00213.xml` | [`vote1082/vote_108_2_00213.xml`](https://www.senate.gov/legislative/LIS/roll_call_votes/vote1082/vote_108_2_00213.xml) | 23,445 | `1c61d147bfac9f3692ee1a2a78c2785fa2c67aca0c719c10cba325097ed5123d` |

Vote 117-1-59 is the verdict on H.Res. 24's article of impeachment: 57
`Guilty` and 43 `Not Guilty`, counted as 57 yeas and 43 nays. Vote 108-2-213
(passage of S. 2986) has one `Present, Giving Live Pair`, counted as 1
present. The survey that found them read 72 files: every 108th-118th Senate
vote Voteview codes Present, plus the three impeachment verdicts (receipt
`~/Work/corpora/fork-execution-2026-09-21/votes-backfill-2026-09-26/survey/vocab.json`).

## A tied vote

`senate-vote-119-1-00371.xml` is the complete, unchanged Senate LIS response
for the 119th Congress, session 1, vote 371 (On the Amendment S.Amdt. 2360 to
H.R. 1, July 1, 2025):
[`vote1191/vote_119_1_00371.xml`](https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00371.xml),
captured keyless on 2026-10-02 and retained in
`corpora/mcp-chaos-2026-10-02/round3/audit-beatriz/publisher/`; 28,700 bytes,
SHA-256 `3a43723c475e88a567204db7c25d35615c0be13f941a80b8473d8287ffcdd1a7`.
50 Yea, 50 Nay, `Amendment Agreed to`, with `<tie_breaker><by_whom>Vice
President of the United States</by_whom><tie_breaker_vote>Yea</tie_breaker_vote>`,
`<majority_requirement>1/2</majority_requirement>` and a `<document>` typed
`S.Amdt.` with no number beside an `<amendment>` naming `H.R. 1` -- the shape
every Senate amendment roll call has had since the 115th, and the one
`vote_matching` reads the amended bill from.

## Candidate election fixture

`clerk-speaker-119-1-2.xml` is the complete, unchanged House Clerk response for
the 119th Congress, session 1, roll 2, Election of the Speaker:
[`clerk.house.gov/evs/2025/roll002.xml`](https://clerk.house.gov/evs/2025/roll002.xml).
Captured keyless on September 22, 2026 at 03:19:51 UTC, it is 85,579 bytes,
SHA-256 `32823e0664ec72fa387d3956b09e1d6f25c939274fc1ccb7d5d3ebb9cd2984b0`.
The raw `vote-type` says `YEA-AND-NAY`, but its native structure is
`totals-by-candidate`: Johnson (LA) 218, Jeffries 215, Emmer 1, Present 0,
Not Voting 0. All 434 literal member choices reconcile with those counts.
The parser therefore selects its tally kind from the native structure,
not the vote-type label. Named choices have no normalized yea/nay position.
This public-domain government source is a bounded regression witness; it
does not establish coverage of other elections.

## Multiple-document Senate fixture

`senate-vote-119-1-00522.xml` is the complete, unchanged Senate response
for Congress 119, session 1, vote 522:
[`vote_119_1_00522.xml`](https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00522.xml).
Captured on September 22, 2026 at 03:30:51 UTC, it is 65,978 bytes,
SHA-256 `418eb3d0635cf1f1f4e8565af24b794d24b1436dd282648742e3f1dbb752803e`.
It states 48 ordered document blocks and 48 ordered amendment blocks,
plus 100 native member observations. The first document numbers are
`55-25`, `55-45` and `54-7`, retained as text. Repeated amendment blocks
carry empty identifiers and the literal purpose “No Statement of Purpose
on File.” They remain separate observations; equal array lengths do not
establish an association between documents and amendments.

## `<committee>`, pre-2003 and vacated Clerk fixtures

Clerk files fetched keyless on 2026-09-28 (receipt
`~/Work/corpora/fork-execution-2026-09-21/cbo-112-113/clerk-all/`). The two
excerpts are reduced cuts: every byte before and after `<vote-data>` is kept,
and inside it only the recorded votes named below, each verbatim. The totals
are the whole file's. The vacated file is whole.

| Fixture | Source | Bytes | SHA-256 | Kept |
| --- | --- | --- | --- | --- |
| `clerk-2023-roll037-committee.excerpt.xml` | [`evs/2023/roll037.xml`](https://clerk.house.gov/evs/2023/roll037.xml), 84,209 bytes, `37d98a9a9ed374035b67cb7978570ad01536922df188057ef4ac571744145b0a` | 3,435 | `704272d38dfa4315cd603ec21ac63163cd8d601d196a544b0006309bea7b6339` | The first two and the six `state="XX"` of 440 recorded votes. The file names its body in `<committee>`, not `<chamber>`: a 118th-Congress amendment vote. The Clerk names no Committee of the Whole; that is the inference. |
| `clerk-1990-roll001-no-name-id.excerpt.xml` | [`evs/1990/roll001.xml`](https://clerk.house.gov/evs/1990/roll001.xml), 55,383 bytes, `8bf10afa1a92c5fb913ec07872b2423ceb47fd135c8371940099f8ea8f9282f6` | 2,155 | `91e8f3320b872d004ff4b7a7335ba885873db6052924770df9efde8e9f3637d9` | The first three of 430 recorded votes. No legislator carries a `name-id`, as in every file before 2003. |
| `clerk-2015-roll300-vacated.xml` | [`evs/2015/roll300.xml`](https://clerk.house.gov/evs/2015/roll300.xml) | 1,938 | `ba44f7befa0c90d61794aa9ca62a7a16c506b902468bb879067f28fa86563797` | The whole file: no recorded vote, zero totals and `<vote-desc>This vote was vacated by unanimous consent on 4-Jun-2015.</vote-desc>`, one of five such files of 2011-2016. |
