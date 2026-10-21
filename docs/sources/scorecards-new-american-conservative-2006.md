# The New American: July 2006 Conservative Index Senate section

`new_american_conservative_2006.py` supports the named July 10, 2006
**The Conservative Index**, third installment of the explicitly stated 109th
Congress. The scope is the complete Senate grid on physical pages 32–33 of
the original magazine, with its Senate narratives on pages 31 and 33, index
context on page 24, and source-time legal imprint on page 7.

This is `publisher_id="new_american"`. American Opinion Publishing Inc.'s
source-time John Birch Society ownership remains literal imprint context.
Neither ownership nor the historical discovery lead creates a duplicate
publisher. The modern retrospective Scorecard and the separately qualified
2008 Freedom Index remain separate products and scopes.

`ConservativeSenateReader` accepts only the pinned private native observations
and an existing private-retention callback. Acquisition requires the named
edition, exact original PDF and URL, correct media type, and a byte-identical
reread. The shared source context bounds requests and bytes; changed inputs,
partial member/page/state/item membership, invalid marks, inferred session,
or failed private retention refuse the entire acquisition. No model runs in
this reader.

The reader retains both printed score columns, `21-30` and `1-30`, without
recalculation; it associates only the displayed actions with the first metric.
It preserves source surnames, initials, state headings, party-bearing captions,
percent signs, question marks and the original plus/minus alignment. Item 22
explicitly assigns **minuses to the yeas**; this remains negative source wording
rather than an inferred positive endorsement of nays. Narratives, dates, roll
numbers, bill citations and references to House descriptions remain literal.
Official identities, official member votes and legislative session stay unset.
House member rows and cumulative actions 1–20 are outside this scope.

The original visibly clips the final sentence of the Senate legend. Its
incomplete wording is retained and labeled; no missing scoring rule is filled
in. The selected native text is checked through the maintained `PypdfReader`
with pypdf 6.14.2 and an explicit empty password for this permission-encrypted
PDF. An independent PyMuPDF coordinate comparison checks every Senate row,
rating and action cell. Earlier shifted model observations are rejected
research, not reader inputs.

The task qualification reuses one original October 5, 2026 capture in
both deterministic local reads. That checks retained parsing and drift guards;
it does not establish an independent capture or current remote availability.
Private source/observation assets, coordinate reference and qualification
records stay outside the repository. See
`tests/test_scorecards_new_american_conservative_2006.py` for the bounded invented
parsing and refusal cases.
