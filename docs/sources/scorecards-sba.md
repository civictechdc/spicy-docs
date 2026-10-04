# SBA native grade catalog

The [`sba` reader](../../src/spicy_docs/sources/scorecards/sba.py) acquires every
grade in SBA Pro-Life America's original native HTML scorecard catalog. Both
chamber tables include source-labelled `Current` and `Former` members. The
reviewed publisher client filters `Current` by default and paginates the
already supplied rows locally. It does not fetch additional rating pages.

The reader checks the original canonical identity, Congress declaration,
complete HTML trailer, both chamber headers, every full member row, unique
source profile links and the reviewed client asset. All catalog facts must
agree with a full reread. Changed scripts, source layouts, missing responses,
duplicate profile contexts or incomplete rows refuse the update.

Names, party labels, status, grades, Senate state names and House district
codes remain literal. House state and district fields preserve the components
of the source's explicit hyphenated district code; notes keep the entire code,
including zero padding and `AL`. Member keys use exact chamber and publisher
profile URL. No official ID or grade-to-number conversion is invented.
`NA`, `N/A` and `n/a` ratings use `N/A` in native columns; notes retain their
original spelling.

The source prologue identifies the 119th Congress, but the index also supplies
former members without stating their grading periods. The reader retains the
prologue and leaves each rating's separate grading period unassigned. It does
not turn those former-member grades into 119th Congress scores.

This reader qualifies the complete grade catalog rendition. Publisher-linked
member pages separately expose a confirmed JSON API: their original profile
scripts POST the read-only actions `get_senator_data` and
`get_representative_data` to
[`wp-admin/admin-ajax.php`](https://sbaprolife.org/wp-admin/admin-ajax.php),
using the publisher member ID and a public page-issued nonce. Original JSON
responses include current and past term ratings, votes, activities, preferred
positions, source dates and official roll-call links. Senate term periods can
span multiple Congresses. Those profiles require complete population and item
qualification as a separate rendition; empty item tables in this index output
do not mean the publisher has no item data. Portrait image routes do not
constitute a rating API.

Public evidence defaults to `hash_only`, and redistribution rights remain
unestablished. Campaign receipts retain source and reader hashes, full source
row comparisons, exact ordered replay and separate profile acquisition
observations. See the bounded synthetic [fixtures](../../tests/fixtures/scorecards/sba)
and [focused tests](../../tests/test_scorecards_sba.py).
