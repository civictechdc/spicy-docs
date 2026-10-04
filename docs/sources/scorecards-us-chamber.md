# U.S. Chamber of Commerce

`us_chamber.py` is an explicit availability probe for the original `How They
Voted` scorecard rendition. It does not qualify a complete rating dataset.
Both listing and acquisition refuse updates while the publisher's original
page explicitly says the 116th Congress scorecard is temporarily unavailable.
The probe captures that source observation and preserves prior rows. A changed
notice, restored table, HTTP failure or empty response also requires a new
qualification; none returns a successful empty edition.

The publisher remains active. Temporary unavailability of this rendition does
not establish that the publisher is retired, that its scorecard family is
deprecated, or that other original historical material cannot be recovered.
Do not enable this probe as a production-supported rating adapter.

Original routes inspected include the public `how-they-voted` overview, the
annual scorecard notice, the Congressional Scorecard and Legislative
Leadership List methodology, and the publisher's pages sitemap. The overview
describes votes, leadership and bipartisanship but contains no member rating
table or confirmed rating API. The historical methodology supplies a weighted
composite model; it is useful source-shape evidence, not a member rating
dataset. Historical release articles point to the current overview rather
than to an available complete historical rating table. Key-vote letters and
award winners do not establish a complete scorecard snapshot.

See the [original availability notice](https://www.uschamber.com/how-they-voted-the-us-chambers-annual-scorecard),
the [overview](https://www.uschamber.com/how-they-voted), the
[methodology](https://www.uschamber.com/congressional-scorecard-and-legislative-leadership-list),
and `tests/test_scorecards_us_chamber.py`. Retained source receipts document the
specific observations and hashes. Alternate original historical routes remain
eligible for discovery and qualification through the shared document pipeline.
