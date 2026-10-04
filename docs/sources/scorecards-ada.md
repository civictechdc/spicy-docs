# Americans for Democratic Action

`ada.ADAReader` reads the original
[2023 Congressional Voting Record](https://adaction.org/wp-content/uploads/2024/09/2023.pdf).
The qualified report includes every House and Senate member table, published
annual percent score, source vote narrative and explicit `Y`/`N` preferred
position. Stable scoring items use the original chamber and roll number;
member action columns map to the report's exact roll headers.

The reader requires exact original bytes, reviewed semantic observations and a
private-retention callback. Shared Gemini structured outcomes use semantic
member/action fields. Original embedded text, page counts, repeated headers and
narrow original row images independently check every cell. The measured report
page bounds live in `PAGE_MEMBERS`; incomplete pages or changed pins refuse an
update. Initial full-page candidates collapsed some minus signs or shifted
columns. Explicit glyph choices and narrow source rereads corrected those
candidates; all original attempts and corrections remain retained privately.

The publisher penalizes missed votes and describes tenure and Speaker
limitations. Its printed legend uses `?` for did not vote while its actual
member grids print `X`. The reader retains the grid's `X`, the legend and this
inconsistency without inventing a conversion. Parenthesized signs, zero scores,
wholly blank action rows and missing districts remain literal source facts.
Several named rows may conflict with official service dates; downstream member
resolution reports those discrepancies instead of changing the publisher's
observations.

Only the year is explicit in the report. Congress/session values remain null
in native fields. A versioned downstream period rule can link dated rolls to
official congressional records. A procedural item names multiple underlying
bills and keeps each citation occurrence without selecting a primary bill.
Named nominations remain nomination references; bare `amendment no.` labels
keep their original scope. No score reproduction or identity repair occurs in
SpicyDocs. Public evidence defaults to `hash_only`; private receipts retain
source and observation pins, original candidates and full table output.
