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
`other_chamber`, `passed_both`, `conference`, `presented`, `law` (owner decision,
round 5, 2026-10-03; `stage_progress` divides by eight steps, not six).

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
  `conference`, `presented`, `law` and the outcomes. One action never reads it:
  `bill_actions.stage` has no `passed_both`.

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
`28000`/`E20000` establish presentation. Explicit failed/veto text overrides a
contradictory passage code. The enacted-code rule remains the same source rule
used by the existing signing-date reader. Unknown codes use text. `E30000` is
intentionally excluded: the retained GPO guide describes signature, but actual
veto records also carry that code. Codes alone are not a universal event map.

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
queries remain separate work. The
existing signing-date API is unchanged.

```sh
uv run --frozen pytest -q tests/test_interpretation_bill_stage.py tests/test_bill_family.py
```
