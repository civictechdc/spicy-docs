# SMART Transportation Division committee assessment

The explicit `smart_transportation` reader selects the original SMART-TD article
[House budget votes place Amtrak in the crosshairs](https://www.smart-union.org/house-budget-votes-place-amtrak-in-the-crosshairs/),
published July 24, 2023. See
[`smart_transportation.py`](../../src/spicy_docs/sources/scorecards/smart_transportation.py)
and its [synthetic tests](../../tests/test_scorecards_smart_transportation.py).

The named rendition includes the article's complete assessed cohort. Its table
contains 17 authored rows with two member cells each; the collective caption
describes those members as voting against Amtrak and SMART railroad members'
interests. The surrounding explanation reports a committee vote of 34–27.
These original-source observations justify the reader's bounded shape checks.
The table does not list the other committee members or state individual Yea/Nay
votes. The reader preserves the collective caption with its own locator for
each listed member and retains every explanatory paragraph in source order.

Member names retain honorifics and source spelling; states retain written names,
districts retain leading zeros, and notes retain each complete native cell,
including whitespace. Positional source keys identify table occurrences.
No official member identifier is reported. The item retains `THUD budget`,
`Appropriations vote` and `Tuesday, July 18th` from the original prose. Congress,
session, roll number, bill citation, preferred vote, aggregate rating and metric
designation remain unset. Publication metadata and the visible publication date
stay separate from fiscal-year comparisons in the prose.

Acquisition captures the canonical original article twice. The reader requires
the original title, article identity, publication label, explanatory statements,
complete authored table and caption, and HTML EOF. All selected native fields
must agree across the reread. Empty, truncated, challenge, changed-layout and
failed responses refuse the update and preserve prior data downstream.
The reader also checks every authored block in the assessment column. It
recognizes the original decorative train image and previous/next post navigation
explicitly; new headings, lists, bare text or nested assessment notes refuse
qualification rather than disappearing from the source facts.
Public evidence defaults to `hash_only`; complete source prose and acquisition
bodies remain in the private qualification packet.

SMART-TD is a distinct attributable publisher in this reader. This qualification
does not resolve the historical United Transportation Union census identity or
establish a publisher-wide archive. Separately recovered House and Senate
2013–14 scorecard PDFs remain unqualified archive leads until their original
fields, methodology, glyphs and completeness have been reconciled.
