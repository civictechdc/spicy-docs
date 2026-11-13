# White House action-page versions

`spicy_docs.sources.white_house` reads retained White House presidential-action
HTML. The first discovery route is the publisher's nominations and appointments
category. Use Federal Register/GovInfo body readers and the administration-policy
reader for material those routes already supply.

`parse_index` checks the canonical URL, native WordPress post identifiers,
headlines, ordered categories, literal publication times and continuation links.
`select_window` requires connected pages in descending publication order and
refuses a window whose continuation has not been captured. A source-stated empty
listing remains an empty observation; missing listing markup refuses. A rolling
window does not prove historical completeness.

`parse_action` checks the article's canonical URL and content structure. It keeps
the literal article type, headline, publication and modification times, and the
visible date's original offset. The visible and metadata publication instants
must agree. Missing modification time is `None`; a present empty value stays
`""`. It reads searchable body text and parser-serialized body HTML. Keep the
exact original bytes and their SHA-256 beside the result: serialized body HTML
is a derived reading, not the original representation. The body excludes the
publisher's title block and scripts; repeated source paragraphs remain repeated.
Parser revision `white-house-html-v2` passes the selected, serialized body
fragment to the maintained `rendition_text(..., rendition="htm")` normalizer.
Inline links and emphasis preserve partial words and adjoining punctuation;
paragraphs and line breaks remain separate. The fragment is derived input to
normalization, while the original response remains the acquisition evidence.

`WhiteHouseAcquirer` uses the maintained `SourceAcquirer` transport. Each page
has an explicit byte bound, request allowance and timeout. Redirects to different
URLs, access refusals, error responses and changed source shapes fail rather
than becoming empty collections. The application owns retained acquisition
through `CaptureEvidence`, explicit selections and subsequent publication.

The index selectors adapt the small `parse_index` function from
[`brian14708/wh-briefings` at `991ad8598a0eec7235e34cb6cf112c1e93e2e782`](https://github.com/brian14708/wh-briefings/blob/991ad8598a0eec7235e34cb6cf112c1e93e2e782/_scraper/main.py),
licensed CC0-1.0. The article reader also uses its `main`, title-block and
modification-meta selectors, with stricter identity checks and the existing
BeautifulSoup dependency (`html` extra). No upstream scheduler, Pandoc process
or dependency stack is adopted. Full retained current-page fixtures and their
hashes are in `tests/fixtures/white_house/provenance.json`.

These are publisher source versions. A WordPress post identifier is not an
executive-order number, nomination identifier or person identifier. Related
nomination facts appear in GovInfo's Congressional Record. Similar titles or
names do not establish equivalent documents or unique facts. Downstream exact
URL-and-original-digest reuse decisions must retain the existing document route;
other possible matches stay unresolved.
