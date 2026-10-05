# Read a bill's legislative stage

`interpretation.bill_stage` reads retained BILLSTATUS actions and reports the
matched rule, full action text, date, and position. `bill_family` uses the same
code-aware reader for bill-level and action-level rows. Raw publisher action
codes, types, dates, times, and text remain in the source/action tables.

`STAGES` and `STAGE_KEYS` retain the progress ladder. `OUTCOME_STAGES` adds
`failed` and `vetoed` as separate display labels. They are not progress
percentages: `stage_index` returns `-1` and `stage_progress` raises `ValueError`
for either. No inspected production caller composes stage inference with
`stage_progress`; the bill and action table columns accept strings. Consumers
with a fixed allowlist must add these outcomes before adopting this version.

The latest classified action wins by date, then by place in the list. A
BILLSTATUS list runs newest first (no exception among the 930,779 actions of the
live generation measured on 2026-09-28), so `bill_family` passes
`newest_first=True`; a caller with a chronological list keeps the default. The
list's order, not `actionTime`, orders one day's actions: it already follows the
stated times and places the untimed Library of Congress actions among them.
Unknown actions leave the result alone. A failed passage vote can be
followed by a successful one. A veto stays visible through consideration and a
single chamber's override vote; recorded enactment ends it. `law` is displayed
as **Became law**, covering signature and veto override. An agreed simple
resolution reports `passed_chamber`; it does not become a law.

Calendars, the desk, motions to proceed and cloture exist in both chambers, so
`other_chamber` reads them only outside the bill's own. The chamber of origin
comes from the bill's type (`ORIGIN_CHAMBERS`: `hr`, `hres`, `hjres`, `hconres`
are House measures; the `s` types Senate), which BILLSTATUS `originChamber`
matched on all 173,278 bills of the 108th-119th (2026-10-03). Each such matcher
names its chamber (`StageRule.chambers`): the Senate Legislative Calendar,
motions to proceed and cloture are the Senate's; the Union, House and Discharge
Calendars the House's; the desk, a bare calendar and "placed on calendar" name
none in their text -- the House's 1,936 "Held at the desk." actions say no
chamber, and 101 of the Senate's say both -- so the system that entered the
action (`source_system_name`) supplies it, and a Library of Congress action
gets none. A scoped matcher fires only where both chambers are known and
differ; otherwise it classifies nothing and the earlier rung stands, except
that a named calendar in the bill's own chamber reads `calendared` since round
5 (below). Until then a bill reported and placed on its own calendar read
`committee`, and one placed there unreported kept `introduced` or `committee`. Receipt
("received in the Senate") is the other chamber whatever is known, and a bare
"calendar" is a placement, not "calendar days". `infer_stage` and
`infer_stage_from_action` take `bill_type`; text read alone
(`infer_stage_from_text`, a committee print's phrase) reads no calendar or
floor step as the other chamber.

Before this scope 659 of the 119th's 1,453 `other_chamber` bills read it from
their own chamber. Replayed over the live bill-family generation (`fd1bb730...`,
2026-10-03; the deployed rule reproduces every published stage and matcher of
the 113th-119th, but none of the 108th-112th, which still hold the pre-0.51.0
reading), the scope moves 659 bills in the 119th (561 to `committee`/`reported`,
56 to `committee`/`referred`, 38 to `introduced`, 4 to `passed_chamber`), 3,649 in
the 113th-118th and 2,505 in the 108th-112th, none into `other_chamber`, and no
bill keeps its stage under another matcher spelling. Independently, a seeded
sample of 40 of the 119th's movers holds no printing made in the other chamber
at GovInfo's BILLS collection (GPO, not the BILLSTATUS actions), and every one
holds its own chamber's reported or placed-on-calendar printing (RS/RH/PCS/PCH).
The receipt, with the mover list and both scripts, is
`~/Work/spicy-stack/corpora/mcp-chaos-2026-10-02/round4/scoutD-receipts/`.

## Two rungs the owner added: `calendared` and `passed_both`

The ladder is `introduced`, `committee`, `calendared`, `passed_chamber`,
`other_chamber`, `passed_both`, `conference`, `cleared`, `presented`, `law`
(owner decisions, rounds 5 and 6, 2026-10-03; `stage_progress` divides by nine
steps since `cleared`, eight before it, six before round 5).

- **`calendared`**: a placement on the Union, House or Senate Legislative Calendar
  in the bill's own chamber (the matchers round 4 scoped to the other chamber,
  read as a rung of their own where the chamber is the bill's). It covers a
  reported bill awaiting the floor and one placed there unreported (Senate Rule
  XIV, a discharge: S. 4378, S. 4876, S.J.Res. 99 and 156, the round-4 owner
  item). The bare "calendar", "placed on calendar" and the Discharge Calendar stay
  out: in the own chamber they also name a return to the calendar or a discharge
  motion. It is below passage, so it never lowers a passed bill.
- **`passed_both`**: the bill's state once both chambers' passages stand, by the
  Library of Congress's `8000` and `17000` on a coded list (as for the hold) and by
  text the chamber's system entered, or that names the chamber, on an uncoded one;
  a passage the Senate vitiated does not count. It is read from the passage that
  completed it, outranks `passed_chamber` and `other_chamber`, and is outranked by
  `conference`, `cleared`, `presented`, `law` and the outcomes. One action never
  reads it: `bill_actions.stage` has no `passed_both`. It does not say one text:
  see `cleared` below.

Replayed over `fd1bb730...` against the round-5 rule before the rungs: the 119th
moves 655 bills to `calendared` (616 from `committee`, 39 from `introduced`; 249
House and 406 Senate measures) and 51 to `passed_both` (all from
`passed_chamber`, the count round 5's scout D measured). The 108th-118th move
6,111 more to `calendared` (5,422 from `committee`, 685 from `introduced`, and
the four below) and 701 to `passed_both` (565 from `passed_chamber`, 136 from
`other_chamber`). Four older bills leave another reading: three House
special rules whose rule text matched "conference report" now read their House
Calendar placement, and S. 2011 (110th), placed on the calendar after a failed
vote, reads `calendared`. 16,435 action rows move from `introduced` to
`calendared` (1,417 in the 119th).

## A mention is not an event (round 6, rule F)

An action reads a step only where it is that step. Before round 6 the
`committee` and `introduced` matchers were bare substrings, so text that names a
step without being one read it, and before passage the latest such reading won:

- taking over a bill's sponsorship ("ASSUMING FIRST SPONSORSHIP ... a bill
  originally introduced by ...") read `introduced` (123 bills);
- a special rule's report ("Rules Committee Resolution H. Res. 1333 Reported to
  House"), its adoption, or the House's description of it ("The rule provides
  ...", "The resolution waives ...") read `committee`, `conference` or
  `other_chamber` (42 bills from the report alone);
- "Star Print ordered on the reported bill." read `committee` (10 bills);
- a floor action citing the text "as reported" or "as introduced" read
  `committee` or `introduced` (about 1,200 actions);
- the Library of Congress's "Resolving differences" category (codes
  19500/20500), which files every exchange of amendments, read `conference` (29
  bills, none of which had a conference).

The publisher's code is read first where it names the step (`RUNG_CODES`,
`SPECIAL_RULE_CODES`): an action that carries a code reads `introduced` or
`committee` only where the code is an introduction (`1000`, `10000`, `Intro-H`,
`Intro-S`), referral (`H11100`, `H11100-A`, `H11200`, `2000`, `11000`) or report
(`5000`, `14000`, `H12100`, `H12200`, `1010`) code, and a special rule's codes
(`H1L210` reported, `H1L220` adopted, `H12700` its description, which occurs
only on the rule's own list) classify nothing. A referral is the one step read
from its text whatever the code, because the House records a referral made on
the floor (a motion to refer agreed to, a veto message the Chair refers) under
its narrative code `H8D000`. Uncoded actions -- the Senate's own entries, the
House committees', bare strings -- are read from their text, with `introduced`
anchored to the start of the action, "reported" not read after "as", and the
special-rule and star-print openings classifying nothing.

Before passage, only a referral of the bill lowers `calendared`: a report, an
order to report, a subcommittee referral or a floor step after the placement
leaves the bill on the calendar (H.R. 744, 119th: the day's report is listed
above its own placement; H.R. 2640, 118th: a subcommittee referral after it). A
referral sends it back (S. 1602, 119th, referred sequentially; S. 1364, 117th,
re-referred by unanimous consent). One day's actions are not ranked by rung: the
publisher lists S. 1781's (108th) referral by unanimous consent after the same
day's General Orders placement, and the referral is the later step, so a
same-day ranking would misread it; it is not part of the rule. The general "no
rung moves back before passage" rule was measured and rejected: it hides those
real returns to committee.

Replayed over bill family `e264e62b...` (931,774 actions, 173,273 bills with
actions; the 16c2285 rule reproduces every published stage, rule, matcher and
action index), the scout's rule F moves 266 bills. Reading the code first keeps
two of them where they were and moves nine more, all privileged House
resolutions whose "The Clerk reported the resolution" (`H8D000`, the Clerk
reading it aloud) read as a committee report: they read `introduced`. Every
audited pattern is gone except the legitimate S. 1781 (assuming sponsorship 123
to 0, Rules Committee resolution 42 to 0, star print 10 to 0, resolving
differences 29 to 0, same-day order 14 to 1), and no bill's stage is read from a
`committee` step after its own placement with no referral between (99 before). A
second route, GPO's printings and the BILLSTATUS committees element of bill
family `7d901366...`, agrees on 133 of 133 bills moved to `committee` (a
committee row, no engrossed printing), 9 of 9 moved to `introduced` (no
committee row, no reported printing), and 99 of 101 moved to `calendared` (a
reported or placed-on-calendar printing, none engrossed; for the two others, S. 1
and S. 720 of the 108th, the Senate passed a House companion in their place and
returned them to the calendar, which printings cannot show). A seeded
sample of bills the rule does not move, two per stage per Congress, agrees on
all 24 `committee`, 24 `calendared`, 24 `other_chamber`, 14 `conference` and 24
`law` readings and on 23 of 23 `passed_chamber`; of 15 `introduced` with data,
the two it questions are right by their actions (S. 2731, 116th, whose reporting
the Senate vitiated; S. Res. 520, 119th, placed on the Executive Calendar).
Receipts: `~/Work/spicy-stack/corpora/mcp-chaos-2026-10-02/round6/impl-D1/`
(`m1_replay`, `m3_printings`, `m4_recall_F`, `m5_actions`).

## `cleared`: both chambers agreed to one text (round 6)

`passed_both` says both chambers passed the bill, not that they passed one text.
`cleared` (owner decision, 2026-10-03) is read from the action that completes
agreement, since no publisher code marks it (the Library of Congress's "Cleared
for White House." appears only in the 109th-111th Congresses, and reads it):

- the second chamber passing the measure as it arrived: the Senate says "without
  amendment"; the House names the text in a suspension motion ("On motion to
  suspend the rules and pass the bill", not "..., as amended");
- a chamber agreeing to the other's amendment with no amendment of its own
  ("Senate agreed to the House amendment", "On motion that the House agree to
  the Senate amendment Agreed to", "considered to have agreed", a recession) --
  not where the same action adds an amendment, takes only part (a section, a
  portion of a divided question, the title alone, one of several numbered
  amendments, those "striking" or "adding" something), disagrees or fails;
- both chambers agreeing to a conference report (codes `21000`/`23000`), read
  from the second agreement.

It needs both chambers' passages to stand (by code on a coded list), as
`passed_both` does; where they do not, such an action reads what the rules below
`cleared` read. Once it stands, no lower rung moves the stage back. Where the
wording does not establish one text the bill stays `passed_both` until a later
step: the House's "On passage Passed" names no amendment either way, and 57 of
the 343 Senate measures the House passed with those words were followed by an
exchange of amendments (108th-119th); the House's "On agreeing to the resolution
Agreed to" on a Senate concurrent resolution, 9 of 137. It applies to every
measure both chambers act on; a concurrent resolution is complete at `cleared`.

Measured on bill family `e264e62b...`:

- **Recall.** Every bill that reaches presentation, law or a veto was cleared
  first, so its history as listed before that step should read `cleared`: 4,087
  of 4,333 do (94.3%; 108th 93.1%, 109th 97.1%, 110th and 111th 100%, 112th
  93.7%, 113th 92.2%, 114th 92.0%, 115th 90.7%, 116th 87.8%, 117th 92.9%, 118th
  97.2%, 119th 91.2%). Every miss reads `passed_both` and is wording that does
  not state one text: the House's "On passage Passed" on a Senate bill or joint
  resolution (233), a 117th-Congress en bloc suspension listing many measures in
  one action (9), agreement to one numbered amendment (2), the Senate's "read
  the third time, and passed" with no amendment named (1), and a Library of
  Congress text that omits what was agreed (1).
- **Precision.** No bill reads `cleared` and then shows a further exchange of
  amendments (four did, and the rule now excludes their wording: H.R. 2642 and
  H.R. 2764 of the 110th agreed to one of two numbered House amendments, H.R.
  3221 to a division of them, and H.R. 22 of the 114th to the House's own
  amendments "en gros"); the 12 bills the check still lists show records of the
  clearing vote itself, notes on its 60-vote threshold, or motions mooted by it,
  and one vitiated and repeated adoption of a conference report (H.R. 889,
  109th: one day reads `cleared` early).
- **The 119th** (hr, s, hjres, sjres): 29 `cleared` (26 House bills the Senate
  passed without amendment, S. 2403, S. 240, S. 283), 4 `passed_both` with
  differences pending (S. 1383, S. 1318, H.R. 2400, H.R. 5349), 1 `conference`
  (H.R. 3944), 3 `presented`, 2 `vetoed` -- the audit's hand reading.
- **Printings.** 521 of 554 `cleared` bills hold an enrolled printing; the other
  33 are 22 House bills the Senate passed in the week before the printing
  snapshot and 11 House concurrent resolutions of the 108th-110th (adjournments,
  uses of the Capitol, enrollment corrections) with no enrolled printing. 134
  bills that read `passed_both` hold an enrolled printing: 132 Senate concurrent
  resolutions the House agreed to with no amendment named ("On agreeing to the
  resolution Agreed to", or deemed agreed by a special rule), the gap the
  wording rule leaves, and two House concurrent resolutions whose last step the
  action list does not state. They read `cleared` from the listing since the
  follow-up below.

Per action, 10,050 actions now read `cleared` (from `passed_chamber` 7,352,
`introduced` 1,756, `conference` 665, `other_chamber` 277); 3,612 more change
under rule F, 3,182 of them `committee` readings of special rules and citations.

## `cleared` from the enrolled text the publisher lists (owner decision, 2026-10-05)

A BILLSTATUS document lists the printings GPO has published of the measure
(`textVersions`). An "Enrolled Bill" is, in GPO's words, the "final official
copy of the bill or joint resolution which both the House and the Senate have
passed in identical form". So where the actions read `passed_both` and the
document lists an enrolled text, both chambers agreed to one text in wording
the actions do not state, and the bill reads `cleared`: `stage_rule`
`enrolled_text_listed`, `stage_matcher` `enrolled-bill` (the printing's
`bill_versions.version_code`), `stage_source_text` "Enrolled Bill" (the type as
the publisher states it), and no action index or date, since no action is the
source.

`infer_stage` takes the listed versions as `text_versions`: the document's own
(`bill_family` passes `BillStatus.text_versions`), or the bill's published
`bill_versions` rows, which a host re-deriving a stage from stored rows passes.
`listed_enrolled_text` is the one test: a version whose type (`label` on a row)
names an enrolled printing, and on a row a `source` of `congress` (listed, body
not yet read) or `govinfo` (listed, body read from GovInfo); a PDF twin
(`govinfo-pdf`) or an `upload` is no listing. A caller that passes none gets
the actions' reading unchanged.

Every row must state its `source`, and it must be one of those four, the
column's whole vocabulary (`BILL_VERSION_SOURCES`, declared beside the
`bill_versions` contract). A row that states none, or any other value, raises
`ValueError`: it is never read as listed, and never as unlisted, and
`shape_bill_version` refuses to write one. A host that
stores the rows in another shape passes each with the source it was written
with:

- spicy-regs' native layout has no `source` column. Its `printing_id` is
  `printing:` and a digest of the bill, the version code and the source: the
  row's key, not its source.
- That host recovers the source by matching `printing_id` against each
  source's key. It never renames the column.
- `printing_id` selected as `source` was once read as a row the list does not
  name: all 4,990 enrolled texts of `6afdbce3...` unlisted, the 134 bills left
  at `passed_both`, nothing raised (2026-10-05). It now refuses.

The listing raises `passed_both` and nothing else. On the live bill family
(`6afdbce3...`, 2026-10-04) 4,990 bills list an enrolled text, and their actions
read `law` (4,287), `cleared` (521), `passed_both` (134), `vetoed` (43),
`presented` (3) or `other_chamber` (2): no `conference`, `failed` or rung below
`passed_both` but two House simple resolutions, H. Res. 755 and 798 (116th, the
articles of impeachment and the managers), which GPO printed "Enrolled Bill" for
the Senate; the Senate does not agree to a House resolution, so they keep
`other_chamber`. What reopens a text keeps its reading: a vitiated passage
leaves no `passed_both` to raise, a conference step reads `conference`, a failed
vote `failed`.

The listing is not placed among the actions. BILLSTATUS dates 489 of the 4,990
enrolled texts (109th-116th Congresses only), and some of those dates are the
first chamber's day, not the agreement's: S.Con.Res. 71 (110th) is dated
2008-03-14, the Senate's day, though the House agreed 2008-04-15; H.Con.Res. 75
(116th) likewise. A later chamber step that reads below `cleared` does not hold
the listing back either: a rule that waited for no step on a later day than the
passage completing both would have held back three bills enacted after the
second chamber agreed in wording the `cleared` rules do not read (115-hr-244,
117-hr-5641, 117-hr-7077), and no bill in the generation shows a text reopened
after its enrollment.

Measured on `6afdbce3...` (the actions alone reproduce every published stage,
rule, matcher, index, date and source text):

- **Movers.** 134 bills, all `passed_both` to `cleared`, no action row: 132
  Senate concurrent resolutions the House agreed to in wording that names no
  amendment (128 "On agreeing to the resolution Agreed to", 3 considered agreed
  under a special rule, 1 laid before the House and agreed), H.Con.Res. 259
  (108th; the Senate amended it, and no action states the House's agreement)
  and H.Con.Res. 20 (110th; the Senate vitiated its amendment to the
  preamble). By Congress, 108th to 119th: 13, 12, 7, 8, 13, 13, 11, 19, 9, 14, 8,
  7 (the 119th's include S.Con.Res. 33, the budget resolution). The 99 bills
  still `passed_both` list no enrolled text: 97 hold the second chamber's
  engrossed amendment with no enrollment after it (S. 1383, S. 1318, H.R. 2400
  and H.R. 5349 of the 119th among them), H.J.Res. 78 (108th) a Senate amendment
  the House never took up, and H.R. 2989 (108th) went to conference and into an
  omnibus.
- **Recall**, in the shape of the `cleared` measurement above: of 4,333 bills
  later presented, enacted or vetoed, the history before that step reads
  `cleared` for 4,087 (94.3%) from the actions; with the listing where BILLSTATUS
  dates it before the step, 4,095 (94.5%, eight more in the 109th); with the
  listing whatever its date, all 4,333, since every one of the 246 misses lists
  an enrolled text today. How early it is listed, read across published
  generations of the 119th: the four measures presented 2026-09-29 were listed in
  the 2026-09-27 generation, before presentation; S. 240 and S. 283, cleared
  2026-09-24, by 2026-09-27; four cleared 2026-09-22 and 23 by 2026-09-30; and 22
  others cleared 2026-09-24 to 30 not yet on 2026-10-04. The listing follows
  agreement by days, so it closes the gap for a measure awaiting presentation
  only once GPO has printed it.
- **Precision.** No mover shows a further exchange of amendments or a
  conference after the passage its reading rests on (the round-6 check's
  patterns; its one flag is H.Con.Res. 259's own Senate agreement).
- **GPO, by a route that shares no code with the rule.** 104 movers hold a body
  read from GovInfo whose own stage attribute is `Enrolled-Bill`; the other 30
  (108th-111th, listed only) are in GPO's BILLS sitemaps as `BILLS-...enr`; and
  each of the 344 enrolled concurrent resolutions those sitemaps (2003-2010)
  name for the 108th-111th is listed by BILLSTATUS and reads `cleared`. GPO's
  enrolled texts of H.Con.Res. 259 (108th), H.Con.Res. 20 (110th) and S.Con.Res.
  33 (119th) state "Agreed to August 1, 2003", "March 15, 2007" and "April 29,
  2026"; congress.gov refused the plain request (403).

Receipts: `~/Work/spicy-stack/corpora/mcp-chaos-2026-10-02/round6/impl-E/`.

## The stage never moves back once passed

Once a chamber has passed the bill, a later `introduced` or `committee` reading
no longer moves the stage back: the other chamber's referral or report (H.R.
7257, reported by a Senate committee after House passage and Senate receipt),
the other chamber's referral after its receipt (S. 1377), a Senate star print
after both chambers agreed (H.Con.Res. 14), or an introduction phrase on the
passing action itself (S. 5600's one Senate action, "Introduced in the Senate,
read twice, considered, read the third time, and passed", beside the Library
of Congress's 17000) all read the passage or the later rung instead. Where the
list carries publisher codes (every BILLSTATUS action list does), only the
Library of Congress's passage code (`8000` House, `17000` Senate) holds the
stage; text alone still classifies its action and moves the stage, but does not
hold it. On an uncoded list (bare strings, a caller without codes) a passage
read from text holds it. The Senate's "vitiated previous passage" undoes that
chamber's earlier passage: S. 94 (116th) passed, had the passage vitiated and
was postponed, and reads `committee`; S. 734 (117th) was vitiated, re-referred
and passed again, and reads `committee` between the re-referral and the second
passage.

A motion's or a point of order's result is the motion's: "Motion to proceed to
consideration of measure agreed to in Senate", "Motion to table the motion to
reconsider the vote by which S.J. Res. 49 failed of passage ... agreed to" no
longer read `passed_chamber` (a motion to proceed on a House bill still reads
`other_chamber`). "Disagreed to in Senate" is the measure failing, which the
Library of Congress codes `18000` beside it, so it reads `failed`; a
conference report "disagreed to in House" stays with the conference rule.

Replayed over the live bill-family generation (`fd1bb730...`, 2026-10-03; every
bill of the 108th-119th, 173,273 with actions), these rules move 23 bills of the
119th, 323 of the 113th-118th and 1,005 of the 108th-112th, and reclassify 524
action rows (94 in the 119th: motions read as passage, and 8 "disagreed to").
No bill with an `8000`/`17000` code reads `introduced` or `committee` any more
except the 12 whose passage the Senate vitiated, and no bill reads
`passed_chamber` from text without a passage code. Holding on the code rather
than on any passage reading changes no bill of that generation: after the motion
and "disagreed to" guards, the codes and the text agree on which bills passed
(the one bill passed by text alone, 118-hres-995, was deemed passed by H. Res.
996 and carries no `8000`). The independent check is GPO's: each of the 119th's
movers holds the printings its new stage implies at GovInfo's BILLS collection
(EH/ES plus RFS/RDS/RFH for the 16 raised, only IS/PCS for the 8 lowered; 24 of
24). Receipts: `~/Work/spicy-stack/corpora/mcp-chaos-2026-10-02/round5/`
(`scout-D/w53_*` and `implementation-spicydocs.md`).

Public prints and star prints do not establish a legislative stage. Enrollment
establishes passage, not presentation to the President. Committee referrals
establish committee consideration, not arrival in the other chamber. Debate on
passage, failed procedural motions, and passage of another bill's special rule
do not establish passage of this measure. The text reader recognizes explicit
passage results, including suspension votes; it does not infer a result merely
from the words “on passage.”

Only narrowly qualified codes supplement text. `36000`, `E40000`, or the
`BecameLaw` type establish enactment; `8000`/`17000` establish chamber passage;
`28000`/`E20000` establish presentation. Others only stop text from reading a
step they do not name (see "A mention is not an event"). Explicit failed/veto
text overrides a contradictory passage code, and a `cleared` reading stands over
the passage code of the passage that cleared the measure. The enacted-code rule remains the
same source rule used by the existing signing-date reader. Unknown codes use
text. `E30000` is intentionally excluded: the retained GPO guide describes
signature, but actual veto records also carry that code. Codes alone are not a
universal event map.

## Why these corrections are qualified

The independent cases came from
[unitedstates/congress action tests](https://github.com/unitedstates/congress/blob/8184bcb13160da2389dea4c902de67817db681fc/test/test_bill_actions.py)
and its [vote transitions](https://github.com/unitedstates/congress/blob/8184bcb13160da2389dea4c902de67817db681fc/congress/tasks/bill_info.py#L1140).
We then retrieved complete official histories and retained the regression
inputs under [`tests/fixtures/bill_stage`](../../tests/fixtures/bill_stage/).

- `111-HJRES64`: veto followed by a failed House override, previously shown as
  passed. The result is now `vetoed`.
- `118-HRES5`: introduced and agreed on the same day. Read in its declared
  direction, either list order reports `passed_chamber`; reading the
  newest-first file as chronological selected the introduction, the defect that
  also left most referred bills reading `introduced`.
- `118-HR5525`: the House rejected passage. The result is `failed`; the preceding
  failed motion to recommit does not determine the passage result.

The dated workspace review retains additional live controls for enacted bills,
an override, and ordinary passage. A replay of the live bill-family generation
(`c28ed5b1…`, 2026-09-28) through the 0.50.1 rules reproduces every published
stage, rule, matcher and action index of its 172,991 bills with actions; the
0.51.0 rules change the stage of 154,374 of them, most from `introduced` or
`other_chamber` to `committee`. The receipt is
`~/Work/corpora/supply-2026-09-02/receipts/unitedstates-reuse-20260928/release-0.51.0/stage-replay/`,
and `docs/decisions.md` (0.51.0) lists the largest moves. Full legislative lifecycle
reconstruction, constitutional-amendment completion, and retrospective timeline
queries remain separate work.

`signed_date` reads the coded became-law action for a private law too
(`private_law_and_became_law_action`, round 6): the 16 private laws of the
108th-119th gain a date (H.R. 3377, 119th: 2026-03-26, Private Law 119-1), and
`public_law_number` stays NULL on them. A private law with no coded action reads
`no_public_law`.

```sh
uv run --frozen pytest -q tests/test_interpretation_bill_stage.py tests/test_bill_family.py
```
