# U.S. Chamber archived native scorecards

`us_chamber_archive.py` reads an explicitly selected archived copy of Chamber's
original 2018 `How They Voted` application and its publisher-selected JSON files.
The current unavailable-rendition probe remains in `us_chamber.py`.

The original index names the edition and declares the Vue application. Its
JavaScript selects complete House and Senate member files and both ordered item
catalogs. The reader checks that declaration, JSON EOF, every member's item
columns, unique source member contexts, and each native roll against the
publisher's official roll reference. Every selected input must repeat with the
same bytes and archive location before an update can replace this edition.
The qualification receipt records measured source populations; the reader does
not substitute an expected official roster size.

`source_url` identifies the actual captured archive response. Source-method
observations retain the original publisher URL, archive URL and archival timestamp. These are
archived original publisher facts, with separate custody evidence. An archive
refusal, changed original locator, missing file or source-layout drift refuses
the whole update. The source rights remain unverified; use `hash_only` public
evidence rather than redistributing the retained JSON or JavaScript.

Annual Score and Cumulative Score remain separate literal metrics. The reader
does not apply Chamber's later composite scoring methodology to this edition.
Numeric percentages keep their exact published number. Native `n/a` becomes
`N/A` in the value column, with the original spelling retained in rating notes.
`S`, empty strings and published `0%` remain distinct observations.

The original file repeats ID `T000469` for Norma Torres and Paul Tonko. The reader
keeps both contexts, their literal publisher IDs and separate source rows. Member
keys use exact chamber, state, district and source name. A Bioguide-looking ID is
not asserted as Bioguide. Resolution belongs downstream.

The application's Symbol Key calls `+` a “Correct” vote and `-` a “Wrong” vote.
These are publisher alignment results, not official yea/nay actions. Native
`p`, `?`, `s` and blank cells also survive. Blank cells are present in JSON but
omitted from the application's `Votes Used` display. Undisclosed eligibility,
weights and contributions remain null.

Item order has explicit meaning: the application maps a member's numbered column
to the corresponding one-based catalog slot. Multiple actions on one bill stay
separate. Nomination citations remain nomination references rather than bill
IDs. Senate links state Congress and session; House links state year and roll,
so the reader does not infer a House Congress or session. Every full summary,
letter link, action and citation remains in an item methodology observation.
Only explicit support/opposition phrases establish a target position; general
concern or encouragement leaves the target null.

Use `list_scorecards(context)` and `acquire_scorecard(EDITION, context)` with the
shared bounded acquisition, evidence and ordered replay interfaces. Synthetic
refusal and fidelity cases are in `tests/test_scorecards_us_chamber_archive.py`.
Private campaign receipts and exact input pins remain outside the repository.

The original archived 2019 application exposes composite scores and additional
leadership inputs. It requires its own qualification and is outside this reader.
Earlier original routes and current unavailable routes remain separate recovery
work; neither an award list nor a current 404 proves an empty historical edition.
