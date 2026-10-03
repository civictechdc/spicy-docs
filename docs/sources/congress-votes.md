# House Clerk and Senate LIS roll-call votes

Capture one roll-call vote's full tally and member-level roster from its
publisher of record: the House Clerk's EVS XML for House votes, the Senate's
LIS XML for Senate votes. Both are keyless. Neither Congress.gov route that
touches a vote -- `bill/{c}/{type}/{n}/actions`'s `recordedVotes` references
and `house-vote/{c}/{session}/{roll}/members` -- carries the tally or, for
the Senate, any member-level detail at all; see "Decision" below.

Each chamber also publishes its own session index, and a consumer that needs
"every roll call this session" reads that:
`VoteAcquirer.list_senate_votes` reads the Senate's LIS vote-menu file and
`VoteAcquirer.list_house_votes` reads the Clerk's EVS year pages. Congress.gov's
`house-vote` route is House-only and answers an empty success before the
115th Congress, so it is linkage, not the House population. See "Senate vote
menu" and "House vote index" below.

## What the files are

Two unrelated XML grammars, one per chamber, joined only by the identity
every recorded vote carries (congress, chamber, session, roll number):

| | House Clerk | Senate LIS |
| --- | --- | --- |
| Root element | `<rollcall-vote>` | `<roll_call_vote>` |
| DOCTYPE | External (`-//US Congress//DTDs/vote v1.0 20031119 //EN`), tolerated but not resolved | None |
| Member key | bioguide (`legislator/@name-id`) | LIS (`member/lis_member_id`) |
| Vote values seen | `Yea`, `Nay`, `Not Voting` (measured; `Aye`/`No`/`Present` are in the wider DTD vocabulary this module also accepts) | `Yea`, `Nay`, `Not Voting`, `Present`; rarely `Guilty`, `Not Guilty`, `Present, Giving Live Pair` (measured) |

Senate votes carry no bioguide id at all -- only `lis_member_id`. The only
LIS-to-bioguide crosswalk already in this package is
[`sources/legislators.py`](../../src/spicy_docs/sources/legislators.py)'s
`LegislatorsFile.by_lis`, so `parse_senate_vote` takes one as an optional
parameter instead of this module building a second crosswalk (the Senate's
own `cvc_member_data.xml` is a Table C candidate, not built here). A LIS id
the crosswalk does not carry resolves to `bioguide_id=None`, not a refusal:
`docs/research/legislative-data-map-2026-09-18.md` measured this as a real,
common absence -- roughly 4 of 99 voters on any one 119th-Congress vote,
almost always a member who has just left the seat the crosswalk's current
roster no longer lists.

## URL grammars

| Publisher | Grammar | Example |
| --- | --- | --- |
| House Clerk | `clerk.house.gov/evs/{year}/roll{roll_number:03d}.xml` | `https://clerk.house.gov/evs/2025/roll240.xml`, `https://clerk.house.gov/evs/2025/roll050.xml` |
| Senate LIS | `senate.gov/legislative/LIS/roll_call_votes/vote{congress:03d}{session}/vote_{congress:03d}_{session}_{roll_number:05d}.xml` | `https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00001.xml` |

The roll number is zero-padded to three digits (`roll050.xml`, `roll096.xml`
-- measured in `billtrax-raw-data-2026-09-19.json`'s real `recordedVotes`
urls, `evs/2025/roll050.xml` among them); a roll past 999 still prints in
full, since `:03d` is a minimum width, not a truncation.

The Senate's URL states congress, session and the roll number directly (both
in the folder and the filename; `locator_from_recorded_vote_url` refuses a
url where the two disagree). The Clerk's URL states only a calendar year and
the roll number -- no congress or session -- so `VoteLocator`'s Clerk URL
builder and its reverse parser both go through one fixed rule: session 1 of
Congress *N* convenes January 3 of the odd calendar year `1789 + 2*(N-1)`;
session 2 falls in the following (even) year. The 20th Amendment fixed this
from the 74th Congress (1935) onward, and the Clerk's EVS archive begins in
1990 (101st Congress, per the data map), well inside that range, so the rule
is exact everywhere this source reaches; `clerk_url`/`locator_from_recorded_vote_url`
refuse a congress before the 74th rather than guess at an irregular session.

The Senate congress is also zero-padded to three digits, matching
`SENATE_URL_RE`. Every real congress this route can serve already is three
digits: measured 2026-09-19, `senate.gov/.../vote_menu_101_1.xml` serves a
real 149,123-byte listing while `vote_menu_100_1.xml` and `vote_menu_099_1.xml`
each redirect to `roll-call-vote-not-available.htm`, so the Senate LIS
archive's floor is the 101st Congress -- the same floor the Clerk's EVS
archive measures. `senate_url`/`locator_from_recorded_vote_url` refuse a
congress below 101 rather than build or accept an unmeasured two-digit-congress
url.

`VoteLocator(chamber, congress, session, roll_number).url()` dispatches to
the right grammar; `locator_from_recorded_vote_url(url)` parses either one
back, for exactly the shape a Congress.gov `recordedVotes[].url` names
(`docs/research/billtrax-raw-data-2026-09-19.md` §5).

## Field tables

**House Clerk** (`parse_clerk_vote`) -- every `vote-metadata` field, both
totals blocks, and every `recorded-vote`:

| Field | Source element/attribute | Kept as |
| --- | --- | --- |
| `majority` | `vote-metadata/majority` | `RollCallVote.majority` |
| `congress`, `session` (shared identity) | `.../congress`, `.../session` (ordinal, e.g. `1st`) | `RollCallVote.congress` (int), `.session` (int, parsed from the ordinal) |
| `session_raw`, `chamber_raw` | `.../session`, `.../chamber` verbatim | kept beside the normalized `session`/`chamber` |
| `committee_raw` | `.../committee` verbatim, where the file names its voting body there instead of in `<chamber>` | `RollCallVote.committee_raw`; published as `roll_call_votes.clerk_body_element` |
| `chamber` (shared identity) | `.../chamber` (`U.S. House of Representatives`) | normalized to `RollCallVote.chamber = "house"` |
| `rollcall-num` (shared identity) | `.../rollcall-num` | `RollCallVote.roll_number` |
| `legis-num` | `.../legis-num` | `RollCallVote.legis_num` |
| `vote-question` | `.../vote-question` | `RollCallVote.question` |
| `vote-type` | `.../vote-type` | `RollCallVote.vote_type` |
| `vote-result` | `.../vote-result` | `RollCallVote.result` |
| `action-date` | `.../action-date` | `RollCallVote.date` (literal), `.day` (ISO day; see "Vote day") |
| `action-time` (text and `time-etz`) | `.../action-time` | `RollCallVote.action_time`, `.action_time_etz` |
| `vote-desc` | `.../vote-desc` | `RollCallVote.vote_desc`; published as `roll_call_votes.vote_desc` |
| Totals by party | `vote-totals/totals-by-party` (repeated) | `RollCallVote.party_totals: tuple[PartyTotal, ...]`, each `{party, counts}` with the publisher's own count names |
| Overall totals | `vote-totals/totals-by-vote` | `RollCallVote.tallies`, the publisher's own count names (`yea-total`, `nay-total`, `present-total`, `not-voting-total`) |
| `recorded-vote/legislator/@name-id` | bioguide; absent from every file before 2003, present on every legislator from 2003 on | `MemberVote.bioguide_id`, `None` there, and `member_votes.member_key` is `name:` plus the name |
| `.../@sort-field`, `@unaccented-name`, `@role` | | `MemberVote.sort_field`, `.unaccented_name`, `.role` |
| `.../@party`, `@state` | | `MemberVote.party`, `.state` |
| legislator element text | display name | `MemberVote.name` |
| `recorded-vote/vote` | spelled vote | `MemberVote.vote` (raw), `.vote_normalized` (see below) |

**The voting body is one of two elements.** A file names it in `<chamber>`
or, instead, in `<committee>`; both read `U.S. House of Representatives`, so
the element is the fact, and `parse_clerk_vote` refuses a file naming neither
or both. Over all 22,512 roll calls of 1990-2026 (fetched keyless from the
Clerk 2026-09-28; receipt
`~/Work/corpora/fork-execution-2026-09-21/cbo-112-113/clerk-all/body-element.json`),
3,830 use `<committee>`, all from 2007 on: 3,791 amendment votes, 29 motions for
the committee to rise or calls in committee, 5 rulings of the chair, 3 vacated
votes and 2 House questions. The Clerk calls none of them a Committee of the
Whole vote; that is the inference. `roll_call_votes.clerk_body_element`
publishes which element it was.

**`XX` marks the delegates and the Resident Commissioner.** On 2,169 of those
roll calls (1993-1994, 2007-2010, 2019-2020 and from 2022, none in 2021) the
file lists them with `@state` `XX`, every one an
amendment vote or a motion in committee, under `<committee>` from 2007 and
under `<chamber>` in 1993-1994. `MemberVote.state` and `member_votes.state`
keep it as stated. No other member is ever marked `XX`.

**Files before 2003 carry no `name-id`.** Every one of the 7,327 files of
1990-2002 names its legislators without a bioguide id, and every file from 2003
(the 108th Congress) on names each one. Such a file reads with `bioguide_id`
`None`, its `member_votes` rows keyed `name:` plus the Clerk's name; a file
mixing the two forms, a file from the 108th on without them, or a file naming
one member twice (by name, or by bioguide id) refuses. A `name:` key
identifies the row within its roll call, not a person: the Clerk's labels are
last names disambiguated within a Congress, and over 1990-2002 at least 21
name two different members (18 whose state changes, such as `Allen`, `Schiff`
and `Wilson`, and three in one state, `Jones (NC)`, `McHugh` and `Smith (WA)`;
independent review, 2026-09-28). (congress, name, party, state) does not
identify a person either: one Congress can seat a successor of the same
surname, party and state. Where the Clerk states bioguide ids, 5 such keys name
two (109th Matsui D-CA, 110th Carson D-IN, 112th Payne D-NJ, 117th Letlow R-LA,
119th Grijalva D-AZ), and in 1990-2002 the same shows as a gap inside one
Congress (the 105th's Capps and Bono, CA, and the 107th's Shuster, PA; second
review, `review-2/round2/clerk/`). A host crosswalks persons on those four and
the vote date, checked against each member's service dates.

**Five votes were vacated before any position was recorded.** The House
vacated 112-1-484, 112-2-327, 113-2-275, 114-1-300 and 114-2-44 by unanimous
consent; each file lists no recorded vote, totals zero and says so in
`<vote-desc>` ("This vote was vacated by unanimous consent on 4-Jun-2015.").
`parse_clerk_vote` reads such a file with no member votes, and it publishes a
`roll_call_votes` row whose `vote_desc` states the Clerk's words and which has
no `member_votes` rows (owner decision, 2026-09-28). Any other file listing no
recorded vote refuses. A vote vacated after its positions were recorded reads
as any other: 110-2-640 (2008) lists 433 members and says "Proceedings on Roll
Call 640 were vacated by unanimous consent.", which its `vote_desc` carries. The archive's one remaining refusal is the publisher's
own contradiction: 2003's Speaker election, whose candidate totals disagree
with its member choices (Hastert 228 against 227 votes cast for him). A byte
count, a plain XML walk and `parse_clerk_vote` agree on every file.

**Senate LIS** (`parse_senate_vote`) -- every top-level field, `count`,
`tie_breaker`, `document`, `amendment`, and every `member`:

| Field | Source element | Kept as |
| --- | --- | --- |
| `congress`, `session`, `vote_number` (shared identity) | top-level | `RollCallVote.congress`, `.session`, `.roll_number` |
| `congress_year` | top-level | `RollCallVote.congress_year` |
| `vote_date` | top-level | `RollCallVote.date` (literal), `.day` (ISO day; see "Vote day") |
| `modify_date` | top-level | `RollCallVote.modify_date`; `roll_call_votes.modify_date` |
| `vote_question_text` | top-level | `RollCallVote.vote_question_text`; `roll_call_votes.vote_question_text` |
| `vote_document_text` | top-level | `RollCallVote.vote_document_text` |
| `vote_result_text` | top-level | `RollCallVote.vote_result_text` |
| `question` | top-level | `RollCallVote.question` |
| `vote_title` | top-level | `RollCallVote.vote_title`; `roll_call_votes.vote_title` |
| `majority_requirement` | top-level | `RollCallVote.majority_requirement`; `roll_call_votes.majority_requirement` |
| `vote_result` | top-level | `RollCallVote.result` |
| `count/{yeas,nays,present,absent}` | | `RollCallVote.tallies`, the publisher's own count names; a blank count (`<present/>`) is `0` |
| `tie_breaker/{by_whom,tie_breaker_vote}` | | `RollCallVote.tie_breaker: TieBreaker`, both `None` when the vote was not tied; `roll_call_votes.tie_breaker_by_whom`, `.tie_breaker_vote` |
| `document/document_congress`, `document_type`, `document_number`, `document_name`, `document_title`, `document_short_title` | | `RollCallVote.document: VoteDocument`, `None` when the file carries no `<document>` at all |
| `amendment/amendment_number`, `amendment_purpose`, `amendment_to_amendment_number`, `amendment_to_amendment_to_amendment_number`, `amendment_to_document_number`, `amendment_to_document_short_title` | | `RollCallVote.amendment: VoteAmendment`, every field `None` when the vote carried no amendment (the pinned fixture's own case) |
| `member/member_full`, `last_name`, `first_name` | | `MemberVote.member_full` (also mirrored onto the shared `.name`), `.last_name`, `.first_name` |
| `member/party`, `state` | | `MemberVote.party`, `.state` |
| `member/vote_cast` | spelled vote | `MemberVote.vote` (raw), `.vote_normalized` |
| `member/lis_member_id` | | `MemberVote.lis_id`, and `.bioguide_id` when a crosswalk resolves it |

`document`/`amendment` are kept verbatim as the publisher's own statement of
what the vote was on; matching either to a bill is `vote_matching`'s job (see
"Bill link from the vote file"), not this reader's -- the Clerk's own
statement stays on `legis_num`, unchanged.

Six Senate-only fields reach `roll_call_votes` since 2026-10-03:
`vote_question_text`, `vote_title`, `majority_requirement`, `modify_date`,
`tie_breaker_by_whom` and `tie_breaker_vote`, appended after the Clerk-only
columns. Each is the file's literal, `""` when a captured file states none
(the 108th's files carry no `modify_date`), and NULL on House rows, on
linkage-only rows and on Senate rows captured before the columns, until a host
re-reads them; the two tie-breaker columns are also NULL when the vote was not
tied, which is the empty `<tie_breaker>` block. They answer what the published
row could not before: that 119-2-180 and 119-2-182 decided SA 5823 (named only
in the title and question text, the amendment block being empty), why a 50-50
roll call reads "Agreed to" (119-1-371: the Vice President voted Yea), and
which majority a question needed (`1/2`, `3/5`, `2/3`).

`RollCallVote.chamber` is always the normalized `"house"`/`"senate"`; a
Clerk-only field is `None`/`()` on a Senate record and vice versa.

## Vote value normalization

`normalize_vote` maps every spelled value either chamber's DTD carries to one
of four buckets, case-insensitively: `Yea`/`Aye` → `yea`; `Nay`/`No` → `nay`;
`Present` → `present`; `Not Voting` → `not_voting`. The Senate's rarer
spellings fold where its own `<count>` block counts them: an impeachment
verdict's `Guilty` → `yea` and `Not Guilty` → `nay` (counted in `yeas`/`nays`),
and `Present, Giving Live Pair` → `present`. Measured 2026-09-26 over 72 LIS
files of the 108th-118th (every vote Voteview codes Present, plus the three
impeachment verdicts); the fixtures README pins one of each. Any other
spelling still refuses the file. `MemberVote.vote` keeps
the exact publisher spelling beside `.vote_normalized`. Both pinned fixtures
only ever spell `Yea`, `Nay` and `Not Voting`; `Aye`/`No`/`Present` are
accepted but unexercised by them (a plain RECORDED VOTE, rather than a
YEA-AND-NAY vote, is where the Clerk uses `Aye`/`No`).

## Vote day

Each chamber prints the day it voted in its own spelling, in Eastern local
time: the Clerk's `action-date` (`8-Sep-2025`) and the Senate's `vote_date`
(`January 9, 2025,  02:54 PM`). Neither literal sorts by time, so
`vote_day(chamber, literal)` reads either into an ISO day (`2025-09-08`) and
is the one owner of that rule; `RollCallVote.day` exposes it, and
`roll_call_votes.vote_day` publishes it beside the literal `vote_date`.

- A file that prints no date gives `None`, not a refusal: the Clerk file has
  always been accepted without `action-date`.
- The Clerk prints the month in capitals (`3-JAN-1991`) on nine files of
  1991-2003, seven of them a Speaker election; that spelling is read too.
- A printed date in any other spelling refuses (`VoteSourceError`), so the
  record is never built with a guessed day.
- Rows published before `vote_day` existed carry NULL until a host backfills
  them, so a join from `bill_vote_references` through `vote_id` to `vote_day`,
  or a merge ordered on it, is complete only after that backfill; the version
  column stays `vote_date` until then.
- The day is the chamber's own, never converted through UTC. Congress.gov's
  `recordedVotes` date is a UTC instant whose day runs one later for an
  evening vote: 91 of the 847 vote–date pairs in the live
  `bill_vote_references` that join `roll_call_votes` (145 of 1,347 rows), every
  one later and none earlier, while its Eastern day agrees on every row.

Measured 2026-09-23 on every retained 119th-Congress body (676 House, 897
Senate; the same day as the Congress.gov house-vote index's `startDate` and
the Senate vote menu's day-month on every vote) and on spot samples back to
each archive's floor (Clerk 1990, Senate 1989). The command and receipt are in
`~/Work/corpora/fork-execution-2026-09-21/vote-day-2026-09-23/`.

## Identity rule

`parse_clerk_vote(body, locator)` and `parse_senate_vote(body, locator, crosswalk=None)`
both take the `VoteLocator` the caller requested the file for, and check the
file's own stated congress/session/roll number against it before returning
anything. A mismatch raises `VoteIdentityError` (a `VoteSourceError`), naming
both the requested locator and what the file actually stated. This proves
the fetched bytes are the vote requested, not only that the request URL was
built correctly -- the same shape as `press_releases.py`'s
`_check_feed_identity`, which proves a Senate RSS response is the requested
committee's feed rather than a byte-identical default channel.

## Senate vote menu

The Senate LIS also publishes a session-level index -- the vote menu --
which `VoteAcquirer.list_senate_votes(congress, session)` reads through
`parse_senate_vote_menu`. This closes gap A4
(`docs/research/closing-the-gaps-2026-09-19.md`): Congress.gov's `house-vote`
route is a House-only index, so before this the Senate had none at all. The
menu lists every roll call for one session in the publisher's own
newest-vote-first order (`SenateVoteMenu.votes[0]` is the most recent roll),
matching the order the gap names for the votes rollup: it "walks it newest
first with the same held-set skip" the House side already uses, so a rollup
can stop the walk as soon as it reaches a roll number it already has, rather
than re-reading a whole session on every run.

**URL grammar.** `senate.gov/legislative/LIS/roll_call_lists/vote_menu_{congress:03d}_{session}.xml`,
for example `https://www.senate.gov/legislative/LIS/roll_call_lists/vote_menu_119_1.xml`.
Same three-digit congress and bare session number as `senate_url`, and the
same 101st-Congress floor (measured 2026-09-19: `vote_menu_101_1.xml` serves
a real 149,123-byte listing while `vote_menu_100_1.xml`/`vote_menu_099_1.xml`
each redirect to `roll-call-vote-not-available.htm`); `senate_vote_menu_url`
refuses a congress below 101 the same way `senate_url` does.

**Field table** (`parse_senate_vote_menu`) -- every field one `<vote>` row states:

| Field | Source element | Kept as |
| --- | --- | --- |
| `congress`, `session` (shared identity) | top-level `<vote_summary>` | checked against the requested congress/session, then `SenateVoteMenu.congress`, `.session` |
| `congress_year` | top-level | `SenateVoteMenu.congress_year` |
| `vote_number` | `vote/vote_number` | `SenateVoteMenuEntry.vote_number` (the roll number `locator_from_menu_entry` resolves) |
| `vote_date` | `vote/vote_date` | `SenateVoteMenuEntry.vote_date` (a bare day-month, e.g. `"18-Dec"`, with no year of its own; `congress_year` is only *presumptively* that vote's year, not a fact this row states -- a session can run into the following January before it adjourns, so a caller building an instant from `vote_date` must account for that boundary itself) |
| `issue` | `vote/issue` | `SenateVoteMenuEntry.issue`; `None` on an `en_bloc` vote (see below) |
| `question`, its nested `measure` | `vote/question`, `vote/question/measure` | `SenateVoteMenuEntry.question`, `.question_measure` (`None` when the question carries no `<measure>`; parsing refuses if `<question>` carries any text after `</measure>`, an unmeasured shape); both `None` on an `en_bloc` vote |
| `result` | `vote/result` | `SenateVoteMenuEntry.result`; `None` on an `en_bloc` vote |
| `vote_tally/{yeas,nays}` | `vote/vote_tally` | `SenateVoteMenuEntry.tallies`, the publisher's own count names (the menu states no `present`/`absent`, unlike the vote file itself) |
| `title` | `vote/title` | `SenateVoteMenuEntry.title` |
| `en_bloc/matter/{issue,question,result}` (repeated) | `vote/en_bloc/matter` | `SenateVoteMenuEntry.matters: tuple[SenateVoteMenuMatter, ...]`, each one item's own `issue`/`question`/`result` inside a batch confirmation vote (measured: 9 of 659 votes in the 119th Congress's 1st session are `en_bloc`) |

**Identity rule.** `parse_senate_vote_menu(body, *, congress, session)` checks
the file's own stated `<congress>`/`<session>` against the `congress`/
`session` it was called with before returning anything; a mismatch raises
`VoteMenuIdentityError` (a `VoteSourceError`), the same proof
`parse_clerk_vote`/`parse_senate_vote` make against a `VoteLocator`, one
level up (a session's worth of votes, not one vote's roll number). A
well-formed menu listing zero `<vote>` rows is also a refusal, not an empty
success -- the same rule `parse_clerk_vote`/`parse_senate_vote` apply to an
empty roster.

`locator_from_menu_entry(menu, entry)` builds the `VoteLocator` for one menu
row (always `"senate"`, since every row on the menu is a Senate vote by
construction), so a caller can walk the menu and then `VoteAcquirer.acquire`
each roll's full tally and roster without building the url by hand.

## House vote index

The Clerk's EVS directory for a session's year has an `index.asp` page that
links hundred-row pages (`ROLL_000.asp`, `ROLL_100.asp`, ... `ROLL_1100.asp`),
each row one roll call. `VoteAcquirer.list_house_votes(congress, session)`
reads `index.asp` and every page it links, and `assemble_clerk_vote_index`
joins them into one `ClerkVoteIndex`, newest roll first.

**Why not Congress.gov.** Measured 2026-09-26: `house-vote/{c}/1` answers 200
with `pagination.count` 0 for every Congress from the 108th through the 114th,
and 710 for the 115th. An empty success is not absence, so it cannot bound a
backfill; the Clerk's own pages can.

**URL grammar.** `clerk.house.gov/evs/{year}/{page}`, where `{year}` is the
session's year by the same rule `clerk_url` uses and `{page}` is `index.asp` or
a name `index.asp` links; `clerk_vote_index_url` builds nothing else. Pages are
HTML (`text/html`, no declared charset); every measured page is ASCII, which
`decode_html_page` reads as the UTF-8 it requires.

**Field table** (`parse_clerk_vote_index`) -- every cell one row states:

| Field | Source | Kept as |
| --- | --- | --- |
| congress, session, year (shared identity) | the page's `<H2>` heading, e.g. `116th Congress - 2nd Session (2020)` | checked against the request, then `ClerkVoteIndexPage.congress`, `.session`, `.year` |
| roll | cell 1 and its link `cgi-bin/vote.asp?year={year}&rollnumber={roll}` | `ClerkVoteIndexEntry.roll_number`; the link's year must be the page's and its roll the printed one |
| date | cell 2 (`28-Dec`; no year of its own) | `.vote_date` |
| issue | cell 3 (`H R 6395`, `QUORUM`) | `.issue`, `None` when empty |
| question | cell 4 | `.question`, `None` when empty |
| result | cell 5 (`P` passed, `F` failed, `A` agreed to, and rarer letters the page does not define) | `.result`, `None` when empty |
| title | cell 6 | `.title`, `None` when empty |

**Identity and completeness.** Each page's heading must state the requested
congress and session (`VoteMenuIdentityError`) and the session's year. A row
that is not six cells, does not link its own roll call, or states no date
refuses, as does a page with neither rows nor page links. `index.asp` repeats
the newest rows its last page lists, and a vote cast between two fetches
appears only on the later page, so a later page's row for a roll replaces an
earlier one's. The Clerk numbers a session's roll calls consecutively, so the
assembled rolls must run 1..N; a gap means a page was not read whole and
refuses rather than shortening the population.

Measured 2026-09-26 over every page of 2003-2024 (the 108th-118th Congresses;
201 requests, 11.9 MB with the Senate menus): all 14,774 rows have six cells,
every page is ASCII, and every session runs 1..N -- 14,509 House roll calls in
all. Empty cells: title 575, issue 35, question 5, result 5; roll and date
never. The survey script and every page are in
`~/Work/corpora/fork-execution-2026-09-21/votes-backfill-2026-09-26/survey/`.

## Refusals

| Error | When |
| --- | --- |
| `VoteUnavailableError` | HTTP 404 or 410 |
| `VoteRefusedError` | HTTP 401/403 on either keyless host -- no credential exists to reject, so this is recast from `CredentialRefusedError` the way `LegislatorsRefusedError` and `PressReleaseFeedRefusedError` already are |
| `VoteIdentityError` | The fetched file's own congress/session/roll number does not match the locator |
| `VoteMenuIdentityError` | A fetched session index (the Senate vote menu or a Clerk EVS index page) states a congress/session other than the one requested |
| `VoteSourceError` | Any other shape violation (wrong root element, a missing required field, an unrecognized vote value, a non-integer count, a well-formed file with zero `recorded-vote`/`member`/`vote` rows -- empty success is not absence -- or a Clerk index whose rolls do not run 1..N) |

Every refusal of one fetched file (`VoteAcquirer.acquire`, `.list_senate_votes`,
or one page of `.list_house_votes`) carries the fetched bytes: `.capture`
(when a body was received) and `.refused_response` (bounded evidence,
credential-safe by construction since neither host takes one). A Clerk index
gap is found after every page parsed, so it names the session and the first
missing roll instead; a caller's transport has already seen each page.

## Use the route

```python
from spicy_docs.sources.congress.votes import VoteAcquirer, VoteBudget, VoteLocator
from spicy_docs.sources.legislators import LegislatorsAcquirer, LegislatorsBudget

budget = VoteBudget(max_requests=2, max_bytes=512 * 1024, timeout_seconds=30, min_request_interval_seconds=1.0)

with VoteAcquirer(budget=budget) as source:
    house = source.acquire(VoteLocator("house", 119, 1, 240))

legislators_budget = LegislatorsBudget(
    max_requests=2, max_bytes=4 * 1024**2, timeout_seconds=60, min_request_interval_seconds=1.0
)
with LegislatorsAcquirer(budget=legislators_budget) as legislators, VoteAcquirer(budget=budget) as source:
    crosswalk = legislators.acquire_current().file
    senate = source.acquire(VoteLocator("senate", 119, 1, 1), crosswalk=crosswalk)

print(house.vote.tallies)  # {'yea-total': 397, 'nay-total': 1, 'present-total': 0, 'not-voting-total': 32}
print(senate.vote.tallies)  # {'yeas': 84, 'nays': 9, 'present': 0, 'absent': 6}
```

A `recordedVotes[].url` from the Congress.gov bill-actions route resolves to
a locator without any network access:

```python
from spicy_docs.sources.congress.votes import locator_from_recorded_vote_url

locator = locator_from_recorded_vote_url("https://clerk.house.gov/evs/2025/roll240.xml")
```

Walking a session's Senate votes: read the menu once, then resolve each
row's full tally and roster from its own locator.

```python
from spicy_docs.sources.congress.votes import VoteAcquirer, VoteBudget, locator_from_menu_entry

menu_budget = VoteBudget(max_requests=2, max_bytes=2 * 1024**2, timeout_seconds=30, min_request_interval_seconds=1.0)
with VoteAcquirer(budget=menu_budget) as source:
    menu = source.list_senate_votes(119, 1).menu
    newest = source.acquire(locator_from_menu_entry(menu, menu.votes[0]))

print(menu.votes[0].vote_number, menu.votes[0].title)
print(newest.vote.tallies)
```

The House side is the same walk over the Clerk's index; each page is one
request under the budget, and `request_count` totals them:

```python
from spicy_docs.sources.congress.votes import VoteAcquirer, VoteBudget, locator_from_index_entry

index_budget = VoteBudget(max_requests=2, max_bytes=512 * 1024, timeout_seconds=30, min_request_interval_seconds=1.0)
with VoteAcquirer(budget=index_budget) as source:
    index = source.list_house_votes(116, 2).index
    newest = source.acquire(locator_from_index_entry(index, index.votes[0]))

print(len(index.votes), index.votes[0].title)  # 253 William M. (Mac) Thornberry National Defense Authorization Act
```

## Evidence

Real, unmodified vote-body fixtures with provenance, plus the Senate vote
menu's byte-exact head-and-tail excerpt (over the 200 KB fixture bound; the
full body's digest is recorded beside it):
[`tests/fixtures/congress_votes/README.md`](../../tests/fixtures/congress_votes/README.md).
`tests/test_congress_votes.py` includes four `@pytest.mark.integration`
tests, one per publisher route (House vote, House vote index, Senate vote,
Senate vote menu),
excluded by default (`-m 'not integration and not httpfs'`).

## Change and check

Owner: [`votes.py`](../../src/spicy_docs/sources/congress/votes.py).

```sh
uv run --frozen pytest -q tests/test_congress_votes.py
```

Run the live routes explicitly before trusting a re-pin:

```sh
uv run --frozen pytest -q -m integration tests/test_congress_votes.py
```

## Decision

**The Clerk and Senate LIS files are the tally source; each chamber's own
session index (the Clerk's EVS pages, the Senate's vote menu) is the
population; the Congress.gov house-vote route and `recordedVotes` references
are linkage.** Neither
Congress.gov route this package already reads carries a vote's actual tally.
`recordedVotes` is a reference -- six identity fields plus the url this
module resolves, nothing else (`billtrax-raw-data-2026-09-19.md` §5).
`house-vote/{c}/{session}/{roll}/members` does carry a member-level House
roster, but it only reaches the 115th Congress on and it is bioguide-keyed
for House votes only; it names the Clerk XML as its own `sourceDataURL`, and
the data map's comparison (`Congress.gov house-vote members vs Clerk roll
XML`) found the two agree on every member, every position and every total
for a sampled vote. The Senate has no member-level API route at all -- the
LIS file is the *only* source. Given that, one reading path for both
chambers, rather than a House-only shortcut through the API plus a
Senate-only file, is the plainer design and the only one that also fills
`RollCallVote.tallies`, which no Congress.gov route states for either
chamber. This is a proposal for the maintainer to move into
`docs/decisions.md`, not a decision recorded there yet.

## Candidate elections

The Clerk may publish `totals-by-candidate` instead of `totals-by-vote`,
including when `vote-type` says `YEA-AND-NAY`. The reader uses the native
tally structure and exposes `RollCallVote.tally_kind` as `candidates` or
`positions`. Candidate totals retain their literal labels and native zero
counts. Each member choice must occur in the declared labels, and the
complete member roster must reconcile with every candidate count. Missing,
mixed or malformed totals refuse.

A named choice keeps its literal `MemberVote.vote` and has
`vote_normalized=None`; an actually chosen ordinary label such as Present
retains its ordinary normalization. Ordinary vote files still refuse
unrecognized choices. The source-owned table shaper records `tally_kind`,
keeps the native map in `tallies_json`, and leaves all four ordinary tally
columns NULL for candidate elections. Legacy rows without the appended
column remain distinguishable from newly captured records. See the
[retained Speaker fixture](../../tests/fixtures/congress_votes/README.md#candidate-election-fixture)
for the exact source bytes and measured counts supporting this branch.

## Bill link from the vote file

`roll_call_votes.legis_num` keeps the Clerk's literal `legis-num` (empty when
a captured Clerk file states none, NULL on Senate rows and on House rows
captured before the column), beside the Senate's `documents_json` and
`amendments_json`. `vote_matching.read_vote_file_statement(row)` reads those
columns alone, so a held row relinks without fetching its file again, and
returns a `VoteFileStatement`:

| Chamber | The file states | Link |
| --- | --- | --- |
| House | `legis-num` `H R #`, `H RES #`, `H J RES #`, `H CON RES #`, `S #`, `S RES #`, `S J RES #`, `S CON RES #` | that bill of the vote's Congress |
| House | `QUORUM`, `JOURNAL`, `ADJOURN`, `MOTION` | none (`not_a_bill`) |
| House | no `legis-num` (Speaker elections) | none (`none`) |
| Senate | one bill document (`H.R.`, `S.`, `S.Res.`, `H.J.Res.` ...) | that bill; the document's own Congress where stated, else the vote's |
| Senate | an empty document, or one typed `S.Amdt.` with no number, and an amendment to one bill (`amendment_to_document_number` `H.R. 2555`) | the amended bill |
| Senate | nominations (`PN`), treaties (`Treaty Doc.`), en bloc amendments (a numbered `S.Amdt.`) | none (`not_a_bill`) |
| Senate | two or more different bills | none (`several`) |
| Either | any other spelling | none (`unrecognized`, kept in `statement`) |

The link's rule is `vote_file_legislation`, its URL the vote's own
`source_url`, and it has no action index. The vocabulary above is measured
2026-09-26 over every Clerk index row of the 108th-118th (14,774), every 108th
Clerk and Senate file (1,895) and the published 119th rows (1,579); no
statement fell outside it. Against the bill actions' recorded references on
the 108th and 119th, the files agreed on 1,803 of the 1,809 roll calls both
link, and linked 881 more. The six are Senate passages of a House bill after
its Senate twin (108-1-225, -350, -437; 108-2-94, -184, -185): both bills'
actions record the vote and the file names the House bill. Receipt:
`~/Work/corpora/fork-execution-2026-09-21/votes-backfill-2026-09-26/file-links/`.

## Votes naming several documents or amendments

Senate en-bloc votes may repeat native `document` and `amendment` blocks.
`RollCallVote.documents` and `amendments` preserve every block in source
order, including repeated empty-identifier amendment observations. Numbers
remain strings, including nomination numbers such as `55-25`. The older
singular `document` and `amendment` attributes remain populated when there
is exactly one block of their kind; they are NULL for multiple blocks.

The roll-call table appends `documents_json` and `amendments_json`, with
each array retaining all fields of its corresponding native source objects.
A captured vote with no such objects emits `[]`; legacy and linkage-only
rows keep NULL. A manually constructed older vote with only its singular
attribute still emits a one-item array. A nonempty plural attribute takes
precedence if both representations are supplied. No first-document bill
link or document-to-amendment association is inferred. See the
[multiple-document fixture](../../tests/fixtures/congress_votes/README.md#multiple-document-senate-fixture)
for the exact retained source supporting this branch.
