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
differ; otherwise it classifies nothing and the earlier rung stands. A bill
reported and placed on its own calendar reads `committee`; one placed there
unreported (Senate Rule XIV, a discharge) keeps `introduced` or `committee`:
the ladder has no calendared rung, and adding one is an owner decision. Receipt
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
reconstruction, a calendared rung, constitutional-amendment completion, and
retrospective timeline queries remain separate work. The
existing signing-date API is unchanged.

```sh
uv run --frozen pytest -q tests/test_interpretation_bill_stage.py tests/test_bill_family.py
```
