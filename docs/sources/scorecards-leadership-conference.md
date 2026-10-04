# The Leadership Conference on Civil and Human Rights

`scorecards.leadership_conference.LeadershipConferenceReader` reads the publisher's
complete final 118th Congress report. Exact original PDF and private semantic
observation hashes, source-page counts, and scored-vote narrative counts must
match. Every admitted observation receives a fresh private retention receipt.
Changed source bytes require requalification.

The report supplies House and Senate percentage scores, former and successor
footnotes, and scored-vote narratives with explicit dates, roll numbers, and
preferred positions. Multiple actions on the same bill remain separate. Item
identifiers derive reversibly from literal chamber, date, and roll number; item
ordering does not affect identity. Source vote dates remain text without an
invented session value.

The publisher explicitly says supplementary member vote charts are available
upon request. The reader therefore publishes the complete report's scores and
items, with no invented member-item ledger or reproduced score. The methodology
preserves its missed-vote and present-vote exclusions.

Source `DISTRICT` values remain literal in both chambers. The source prints
Michael Cloud as Texas district `26`; reviewed outcomes retain that value even
though the official district differs. Source observations do not repair it.
Downstream exact resolution may require an explicit versioned override. The Senate
report's `1` and `2` district labels are likewise preserved, not interpreted as
House districts.

Qualification uses existing DocSpec/SpicyDocs rendering and Gemini outcomes about
members and legislative items. Original page images, candidate responses,
continuation-page context, hashes, and refusals stay private. Public evidence
uses `hash_only`. See provider constants and
`tests/test_scorecards_leadership_conference.py` for qualification bounds and
refusal tests.
