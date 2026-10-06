# The New American: named 2008 printed Freedom Index

`new_american_print.py` reads the separately selected October 27, 2008
**The Freedom Index** original, the final index for the explicitly stated 110th
Congress. It retains the publisher's votes 31–40 and separately printed
cumulative 1–40 percentages. The modern application's retrospective six-vote
Scorecard is a different product. Both use `publisher_id="new_american"`;
John Birch Society lineage does not create duplicate publisher ratings.

The original standalone PDF identifies The New American and its publication
date but states no legal-corporation imprint. The matching magazine's selected
physical page 7 supplies a separate source-time witness: American Opinion
Publishing Inc., a wholly owned subsidiary of The John Birch Society. The
printed Publisher role and copyright remain literal context. They do not
replace the scorecard's publisher name or date. Qualification compares the
standalone's complete index to magazine physical pages 24–33; unrelated
magazine articles are outside the selected observations.

`PrintedFreedomIndexReader` accepts only the pinned private native-observation
asset and its existing private retention callback. It uses the shared reviewed
PDF guards and `Bundle`, reads the original and matching magazine, and requires
a byte-identical original reread. Unsupported editions, source drift, changed
media type or final URL, incomplete member/page/item membership, missing
attribution and unretained observations refuse the entire scope.

Member keys identify printed occurrences. Literal surnames, party letters,
state headings, printed district numbers, Speaker labels, blank scores,
percent signs and `+`, `-`, `?`, `P` marks remain unchanged. Printed item
numbers repeat across chambers and keep separate identities. Exact narratives,
bill-citation occurrences, dates, roll numbers, publisher positions, legends,
headers and other selected source context remain traceable to native blocks.
Congress comes from the original's explicit prose; legislative session and
official member identifiers remain unset. Published scores are retained without
recalculation. Votes 1–30 are not supplied by this grid and are not invented.

Native text and coordinate extraction reconciles every row and cell against
independent PDF text and the matching magazine. Earlier rejected OCR and model
pilots are not production inputs. The complete retained reference, ordered
captures and compact qualification follow-up live beside the existing private
publisher research under `results/john_birch_historical/`. Source and observation
bytes remain private with `hash_only` public evidence. See the focused tests in
`tests/test_scorecards_new_american_print.py`.
