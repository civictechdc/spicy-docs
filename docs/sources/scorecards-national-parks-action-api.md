# National Parks Action Fund native API catalogue

`NationalParksActionAPICatalogueReader` publishes a clearly named **catalogue
ratings/items rendition** for each source-native scorecard period. Its source is
the publisher-hosted API under
`https://nationalparksaction.org/wp-json/rds-bt50-scorecard/v1/`.
The original [online scorecard](https://nationalparksaction.org/online-scorecard/)
loads the publisher's `rds-bt50-scorecard` JavaScript, which names the public
`legislators/`, `bills/`, `styles/` and member-detail routes. No API credential is
required for these public responses. Redistribution rights remain unestablished;
public evidence defaults to `hash_only`.

The qualified scope includes the complete native directory, every available
score-set value in the selected period, the complete declared bill catalogue and
native methodology/display settings. The reader requires byte-identical
rereads of all three source arrays/settings before accepting a snapshot. Edition
IDs use `api-catalogue:<source scorecard ID>`; native scorecard IDs remain in the
source edition key. PDF editions and full detail editions have separate scopes.

Source `score`, `possible_score`, `vote_index` and `presence_score` are separate
measurements. JSON numeric token spellings survive exact parsing, including
negative values and long decimals. Native period titles, internal `sessionid`
and adjustments remain beside each rating. An internal API session ID is not a
legislative session number. The adapter preserves `-1` instead of replacing it
with an invented score or grade. Native `adjustment` structures remain in rating
metadata; they are not discarded or interpreted as a universal formula.

The source directory is current publisher context beside historical score sets.
Its chamber, district, party and names are retained as supplied. It is not a
complete historical congressional roster. Some current Senators have scores
from earlier House service. The adapter neither repairs those identities from
the PDF nor claims that their present chamber received the historical rating.
Catalogued bills and nominations remain distinct source items, with their
original identifiers and metadata; catalogue presence does not establish a
particular member action or metric participation. Native `publicFlag` and
zero-valued scoring metadata remain in the source observations.

The catalogue rendition has no member-item results. This boundary is explicit:
member details are outside that complete rendition and remain pending separate
qualification. Many original detail requests return HTTP 500 and the publisher's
WordPress critical-error page, through both direct capture and Zyte. Successful
native details and all retained refusals stay private. These failures do not
become zero actions or deleted source editions. The full action reader refuses
an incomplete detail enumeration or an unqualified sponsorship shape.

The frontend computes rounded score displays, attendance displays, letter
grades and lifetime averages from native fields. The catalogue rendition reports
the native API measurements and preserves the frontend methodology settings;
it does not add these calculated displays as publisher-reported values.
The frontend also filters a dummy bill in the current period. The complete
native catalogue preserves that bill and its zero-valued metadata without
claiming that it contributes to a metric.

The downloadable PDF and JSON API differ in historical roster, district details,
grade thresholds and bill citations. In particular, the PDF prints `H.R. 4832`
where the API has `HR4821`. Each rendition retains its own source fields. Exact
links or comparisons must record conflicts rather than import a correction from
another rendition.

See private campaign directories
`existing/national_parks_action_api/catalogue-<source scorecard ID>/` for ordered
captures, exact native references, complete production-reader tables and
qualification receipts. The original API source arrays and before/after hashes
are retained at their parent directory. Full action qualification is recorded
separately from these complete catalogue snapshots.
