# The New American: original Freedom Index application

`new_american.py` reads the publisher's federal reports at
<https://freedomindex.us/us/reports/>. The application's report and About pages
identify it as a program of the John Birch Society published by The New American.
The publisher's legacy site and downloadable PDFs are additional source renditions.
The John Birch Society's distribution of these reports does not create another
publisher for the same edition.

Each original application report retains its native numeric report ID. `Freedom
Index` and `Scorecard` reports form separate series, even when they cover the same
Congress and share native vote IDs. The report suffix is a publisher edition
number, rather than an official legislative session. Congress comes from the
explicit report title; the reader leaves legislative session and year unset.

The reader captures both chambers' complete card and table views. It reconciles
every native member identity, displayed percentage, item header and result cell
between those independent views. Final table, catalogue and methodology reads
must agree with the initial source facts. A failed, incomplete, duplicated or
changed source refuses replacement of the whole edition.

Report HTML embeds `window.fiVoteData` JSON. The reader preserves its native vote
ID, literal title, summary, narrative, date, bill and roll-call text, original vote
and Congress.gov URLs, constitutional citations, and source vote counts. The
visible vote-card text also preserves fiscal cost and numbers that differ from
the embedded JSON. A source discrepancy remains visible in the methodology data;
the reader does not choose a corrected reading. Multiple actions on one bill
retain separate native vote IDs.

Each nonempty native Congress.gov URL also appears as a literal item reference
with its `/bill_url` source locator. Exact downstream resolution can use that
link without inventing a legislative session or an official member action.

Member identities come from original profile links and `data-leg-id`. Image
filenames sometimes contain apparent official IDs; the reader does not promote
those filenames to verified identity crosswalks. Historical membership belongs
to each source report. State abbreviations, district attributes, party codes,
missing party markers, and rating sort attributes remain literal.

Report percentages are published values. The native `fa-check`, `fa-xmark` and
`fa-minus` icon classes remain result tokens, with `action_text` unset. They do
not become invented official Yea/Nay votes. Source methodology covers vote
selection, fiscal cost, nonvoting and eligibility. The reader preserves those
rules without reproducing scores or converting grades. Explicit `N/A` remains
text with no numeric value; its native sorting sentinel remains in rating notes.

`new_american_roster.py` separately reads the original
[congressional roster](https://freedomindex.us/us/legislators/) for each advertised
native Congress filter. Its declared member total, contiguous card indexes and
embedded issue-map membership must agree. The response must explicitly select
the requested filter; an HTTP 200 page that silently resets to the current
Congress refuses the update. Complete roster, filter and methodology rereads
must remain stable.

This rendition preserves lifetime Freedom Scores, source-labelled Session
Scores, issue percentages and their separately reported grades. Unlabeled issue
IDs retain unnamed metrics. A historical roster filter establishes a member
cohort; it does not establish a historical cutoff for the cumulative or issue
scores observed today. Native `NA` grades become `N/A` with their original
spelling retained in notes. Missing numeric scores remain missing.

Individual-member downloadable scorecards, the legacy archive and additional
PDF renditions remain separate qualification work. The separately selected
[2008 printed Freedom Index](scorecards-new-american-print.md) uses the same
publisher identity and a private reviewed native-observation asset. Additional
renditions may contain editions
absent from the modern application catalogue; an edition missing from this
landing page is not a deletion instruction.

The normal application exposes public WordPress AJAX search actions at
`https://freedomindex.us/wp-admin/admin-ajax.php`. These help discover members;
the production report reader uses original HTML and embedded vote JSON. It does
not depend on search results for source completeness.

Qualification inputs, ordered captures, independent raw-table/JSON references,
failures and integration entries live under the private scorecards expansion
campaign's `existing/new_american/`. See each `report-*-qualified/` receipt for
the exact captured edition and counts. Dedicated acquisition, identity,
completeness and source-drift checks are in `tests/test_scorecards_new_american.py`.
Public evidence defaults to `hash_only`; redistribution rights have not been
established for original publisher bytes.
