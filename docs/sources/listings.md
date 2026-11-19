# Walk publisher list pages

Give SpicyDocs one explicit list query. It walks the publisher's continuations
page by page, keeps every page's exact bytes, checks the publisher's declared
count against what it observed, and refuses to end early or inconsistently.
Callers own selection, retention and recovery. A list page is an observation
of that query on that day, never a frozen inventory, and a declared count of
zero never establishes absence.

| Route | Selection | Rows | Credential |
| --- | --- | --- | --- |
| Congress.gov bills | Optional Congress and bill type; optional `fromDateTime`/`toDateTime` window | `bills` | api.data.gov key |
| Congress.gov CRS reports | Optional update window | `CRSReports` | api.data.gov key |
| GovInfo published packages | Issued-date window and collection codes; optional `modifiedSince` | `packages` | api.data.gov key |
| GovInfo collection changes | Collection code and `lastModified` start, optional end | `packages` | api.data.gov key |
| GovInfo package granules | Package identifier | `granules` | api.data.gov key |
| GAO reports feed | None; about 25 recent products | RSS items | none |
| GAO Month in Review and Annual Index | A year (2008 on answers; 2000, 1998 and 1996 answer 404) or a month; every page of it | Teasers: products once each with their topic headings, B-numbered decisions kept apart | Zyte token (`ZYTE_TOKEN`) |
| GAO Congressional Review Act Reports on Major Rules | None: every page of the one listing | Teasers: each product page once, classed by its number; one row with the Month in Review | Zyte token (`ZYTE_TOKEN`) |
| LDA lobbying filings | Optional filing year and posted-date window, ordered by `dt_posted` | `results` | optional LDA token |
| CourtListener search | `type=r` dockets or `type=o` indexed opinion clusters; optional filed window, court, nature of suit, query, opinion statuses | `results` | token required for live requests; verified replay needs none |
| SAM.gov entities | Optional registration status and registration-date window narrow enough for 10,000 records | `entityData` | SAM.gov-issued key |
| USAspending recipients | POST body: limit, page, sort, order, award type, optional keyword | `results` | none |
| FCC ECFS proceedings and filings | Explicit date window, both dates included, limit, offset | `proceeding` / `filing` | api.data.gov key |

## Table-driven Congress.gov routes

Every Congress.gov list route, including `bill` and `crsreport`, is one entry
on a single `CongressListRoute` table in
[`sources/congress/listing.py`](../../src/spicy_docs/sources/congress/listing.py)
`LIST_ROUTES`, built by one path builder (`list_route_url`) and walked by one
reader method (`CongressListingReader.records(route, url)`). (Named
`CongressListRoute`, not `ListRoute`, because `cli/list_pages.py` already
defines a different `ListRoute`.) A route's `path` names its placeholders
(`{congress}`, `{chamber}`, `{code}`, `{type}`, `{number}`, `{session}`,
`{eventId}`, `{volume}`, `{issue}`, `{commtype}`, `{law_type}`,
`{system_code}`, `{bioguide_id}`); `optional_params` names the
trailing ones a caller may omit — `bill` may omit both `congress` and
`bill_type`, but only in that order, so a bill type without a Congress
refuses; `law` may likewise omit `law_type`, since a bare `law/{congress}`
already enumerates both public and private laws for that Congress.
`bill_list_url` and `crs_report_list_url` keep their original names,
arguments and behavior as thin aliases over the same table and builder, so
existing callers are unaffected — including refusing a literal `sort=None`,
which `list_route_url`'s optional `sort` allows but these two named builders
never have.

Sort support is measured, not assumed, for every route: a 2026-09-19 pass over
the [legislative data map](../research/legislative-data-map-2026-09-18.md)
Table A found only `bill`, `amendment`, `summaries`, `committee-report` and
`committee` reorder on `sort=updateDate`; a direct probe the same day
(`limit=1`, `sort=updateDate desc` vs `asc`, comparing the first record) found
`committee-bills` and `bill-actions` both answer the identical first record
either way. `list_route_url` refuses a `sort` argument on every route that
ignores it instead of sending one the publisher would silently ignore.
`crs_report_list_url` is the one deliberate exception: it predates the
measurement and already sent `sort` unconditionally, so it keeps doing that
rather than newly refuse a call that has always worked — `list_route_url`
still refuses `sort` on `LIST_ROUTES["crsreport"]` for callers who want that.

Date-window support (`window_honored`) got the same direct probe applied to
`fromDateTime`: a one-day-old window cut `committee-bills`' declared count
from 41,822 to 9 (honored) but left `bill-actions`' declared count at 59
either way (ignored). Every other route defaults to `window_honored=True` — a
carried-forward assumption from `bill`/`crsreport`'s original, always-accepted
contract, not a measurement — and `list_route_url` refuses `from_datetime`/
`to_datetime` on a route where `window_honored` is `False`, the same way it
refuses `sort`.

On `amendment` both bounds are exclusive: a record stamped exactly at
`fromDateTime` or `toDateTime` is left out (measured 2026-09-23; other routes
are unmeasured). Spell a window of whole UTC days with
`utc_day_window(first, last)`, which opens one second before `first` and
closes at the midnight after `last`; its docstring holds the measurement and
receipt. `crsreport` returned nothing even for a one-second window around its
own printed `updateDate`, so its window reads some other field. On a route
whose rows print a date only (`bill`), inclusive bounds would make consecutive
windows overlap on their boundary seconds, deduplicated by identity, never
leave a gap.

| Route | Path | Records key | Sort honored | Window honored | Fixture |
| --- | --- | --- | --- | --- | --- |
| `bill` | `bill/{congress}/{type}` | `bills` | yes | yes (default) | `congress-bill-list.json` |
| `crsreport` | `crsreport` | `CRSReports` | no (legacy builder still sends it) | yes (default) | `congress-crsreport-list.json` |
| `amendment` | `amendment/{congress}` | `amendments` | yes | yes (measured 2026-09-23) | `congress-amendment-list.json` |
| `committee-bills` | `committee/{chamber}/{code}/bills` | `("committee-bills", "bills")` (nested; see below) | no (measured) | yes (measured) | `congress-committee-bills-list.json` |
| `bill-actions` | `bill/{congress}/{type}/{number}/actions` | `actions` | no (measured) | no (measured) | `congress-bill-actions-list.json` |
| `nomination` | `nomination/{congress}` | `nominations` | no | yes (default) | `congress-nomination-list.json` |
| `hearing` | `hearing/{congress}` | `hearings` | no | yes (default) | `congress-hearing-list.json` |
| `hearing-detail` | `hearing/{congress}/{chamber}/{number}` | `hearing` (one record, a bare object) | no (n/a) | no (n/a) | `congress-hearing-detail.json` |
| `committee-report` | `committee-report/{congress}` | `reports` | yes | yes (default) | `congress-committee-report-list.json` |
| `house-communication` | `house-communication/{congress}` | `houseCommunications` | no | yes (default) | `congress-house-communication-list.json` |
| `house-vote` | `house-vote/{congress}/{session}` | `houseRollCallVotes` | no (measured) | yes (default) | `congress-house-vote-list.json` |
| `committee-meeting` | `committee-meeting/{congress}/{chamber}` | `committeeMeetings` | no (measured) | yes (measured) | `congress-committee-meeting-list.json` |
| `committee-meeting-detail` | `committee-meeting/{congress}/{chamber}/{eventId}` | `committeeMeeting` (one record) | no (structural) | no (structural) | `congress-committee-meeting-detail.json` |
| `treaty` | `treaty/{congress}` | `treaties` | no (measured) | yes (measured) | `congress-treaty-list.json` |
| `treaty-detail` | `treaty/{congress}/{number}` | `treaty` (one record, nested in an array; see below) | no (structural) | no (structural) | `congress-treaty-detail.json` |
| `daily-congressional-record` | `daily-congressional-record/{volume}` | `dailyCongressionalRecord` | no (measured) | no (measured) | `congress-daily-congressional-record-list.json` |
| `daily-congressional-record-detail` | `daily-congressional-record/{volume}/{issue}` | `issue` (one record) | no (structural) | no (structural) | `congress-daily-congressional-record-detail.json` |
| `house-communication-detail` | `house-communication/{congress}/{commtype}/{number}` | `houseCommunication` (one record) | no (structural) | no (structural) | `congress-house-communication-detail.json` |
| `senate-communication` | `senate-communication/{congress}` | `senateCommunications` | no (measured) | no (measured) | `congress-senate-communication-list.json` |
| `senate-communication-detail` | `senate-communication/{congress}/{commtype}/{number}` | `senateCommunication` (one record) | no (structural) | no (structural) | `congress-senate-communication-detail.json` |
| `house-requirement` | `house-requirement` | `houseRequirements` | no (measured) | yes (default) | `congress-house-requirement-list.json` |
| `house-requirement-detail` | `house-requirement/{number}` | `houseRequirement` (one record) | no (structural) | no (structural) | `congress-house-requirement-detail.json` |
| `house-requirement-communications` | `house-requirement/{number}/matching-communications` | `matchingCommunications` | no (measured) | yes (default) | `congress-house-requirement-communications.json` |
| `law` | `law/{congress}/{law_type}` | `bills` | no | yes (default) | `congress-law-list.json` |
| `law-detail` | `law/{congress}/{law_type}/{number}` | `bill` (single record; see below) | no (structural) | no (structural) | `congress-law-detail.json` |
| `committee` | `committee/{congress}` | `committees` | yes | yes (default) | `congress-committee-list.json` |
| `committee-detail` | `committee/{chamber}/{system_code}` | `committee` (single record; see below) | no (structural) | no (structural) | `congress-committee-detail.json` |
| `member` | `member` | `members` | no | yes (default) | `congress-member-list.json` |
| `member-congress` | `member/congress/{congress}` | `members` | no (measured) | yes (default) | `congress-member-congress-list.json` |
| `member-detail` | `member/{bioguide_id}` | `member` (single record; see below) | no (structural) | no (structural) | `congress-member-detail.json` |
| `committee-print` | `committee-print/{congress}` | `committeePrints` | no | yes (default) | `congress-committee-print-list.json` |
| `committee-print-detail` | `committee-print/{congress}/{chamber}/{number}` | `committeePrint` (singular; a one-item array) | no (structural) | no (structural) | `congress-committee-print-detail.json` |

`law-detail`, `committee-detail` and `member-detail` answer their records key
as one JSON object, not an array (`{"bill": {...}}`, `{"committee": {...}}`,
`{"member": {...}}`, confirmed live 2026-09-19), and carry no `pagination`
object at all. `reading/paged_json.py`'s `PagedJsonReader` reads a non-empty
object at `records_key` as the page's single record, the same generic path a
tuple `records_key` already reads through, rather than shaping the object
down to a chosen field -- but only when `CongressListRoute.single_record` is
`True`, which these three carry; an empty object still refuses either way,
and a route that leaves `single_record` at its `False` default still refuses
a wrapper object outright, so a caller's wrong or mismatched `records_key`
never silently reads as one bogus record. `single_record` states a fact
about the JSON shape at `records_key` -- "this route's records key holds an
object, not an array" -- not a fact about how many records the route yields:
`committee-print-detail` is a detail route that answers exactly one record
too, with `single_record` left `False`, because the publisher answers it
with a real one-item array. `committee-print`'s
detail route needed no such opt-in: the publisher answers
`committee-print/{congress}/{chamber}/{number}` with a real one-item array
under `committeePrint` and a `pagination.count` of 1. None of the four detail
routes has a list to reorder or window against, so `sort_honored` and
`window_honored` are both `False` on that structural ground, not a
measurement. `law`'s records key `bills` is the same spelling `bill` uses;
`LIST_ROUTES["law"]` reuses `BILLS_KEY` rather than a second identical
constant. `member`'s Congress filter lives at a different URL,
`member/congress/{congress}`, not `member/{congress}` the way `committee`'s
does, so it is a second table entry (`member-congress`) rather than an
optional trailing parameter on `member`; a bare `member/congress` 404s
(the API reads it as `member/{bioguideId}` with `bioguideId="congress"`).
`sort_honored`/`window_honored` for `law`, `committee`, `member` and
`committee-print` are carried from the legislative data map's Table A
(`docs/research/legislative-data-map-2026-09-18.md`), the same way
`nomination`, `hearing`, `committee-report` and `house-communication` carry
theirs — each is the exact route Table A measured, not a sibling.
`member-congress` answers a different URL than Table A's bare `member` row,
so it got the same direct probe `house-vote` did: `member/congress/119`,
`limit=1`, `sort=updateDate desc` versus `asc` answered the identical first
record both times (bioguideId `W000832`) — sort ignored, measured 2026-09-19
(see the fixtures README).

`committee-bills` is the one route here whose rows are not a top-level array:
the publisher nests them inside a `committee-bills` wrapper object alongside
its own `count` and `url` (confirmed live 2026-09-19; see the [fixtures
README](../../tests/fixtures/listings/README.md)). `records_key` there is the
tuple `("committee-bills", "bills")`, and `reading/paged_json.py` reads a
tuple records key the same way it already reads `count_path`/`next_path`.

`house-vote` has no bare or congress-only collection: both `congress` and
`session` (1 or 2) are always required, the way `committee-bills` and
`bill-actions` require every one of theirs. Its rows carry exactly thirteen
fields every time, measured 2026-09-19 against `house-vote/119/1?limit=3`
(see the fixtures README): `congress`, `identifier`, `legislationNumber`,
`legislationType`, `legislationUrl`, `result`, `rollCallNumber`,
`sessionNumber`, `sourceDataURL`, `startDate`, `updateDate`, `url`,
`voteType` -- the same field set the raw-data study's
`congressHouseVoteListingFields` names. This is the index only: member-level
positions live at `house-vote/{congress}/{session}/{roll}/members`, one level
deeper and not in `LIST_ROUTES`.

`house-vote`'s `sort_honored=False` is a direct probe, not only the earlier
inference from its sibling `/{roll}/members` route: `house-vote/119/1?limit=1`
with `sort=updateDate desc` versus `sort=updateDate asc` answered the
identical first record both times (roll 240, `updateDate`
2025-09-09T18:53:19-04:00) and the identical declared count (362) either way
-- sort ignored, measured 2026-09-19 (see the fixtures README).

### Detail routes (A5, A6, A7, A10)

`committee-meeting-detail`, `treaty-detail`, `daily-congressional-record-detail`,
`house-communication-detail`, `senate-communication-detail` and
`house-requirement-detail` answer one record identified by its full path
(every path parameter required, no bare or partial form), not a paginated
list. Congress.gov spells that one record's row two ways, both confirmed
live 2026-09-19: `house-communication`, `daily-congressional-record`,
`senate-communication` and `house-requirement` nest a single JSON object
under their records key; `treaty` nests a one-element array instead.
`reading/paged_json.py`'s `_read_page` reads a non-empty object under the
records key as a one-row page, with no declared count and no continuation,
only when the caller opts in with `single_record` -- `CongressListRoute`'s
`single_record=True` on the five object-shaped routes here (not `treaty`,
whose one-element array already reads through the ordinary list path) is
what `CongressListingReader.records`/`.page` set it from. `single_record`
states a fact about the JSON shape at `records_key` -- "this route's
records key holds an object, not an array" -- not a fact about how many
records the route yields: `treaty-detail` is a detail route that answers
exactly one record too, with `single_record` left `False`, because its one
record already arrives inside a one-element array. The opt-in matters
because the wrapping is not safe as a blanket rule for every family this
reader serves: without it, a caller's wrong or mismatched `records_key` that
happens to resolve to a wrapper object -- reading `committee-bills` by its
own top-level wrapper key instead of the tuple that reaches inside it, for
example -- would silently read as one bogus record instead of refusing.
`sort_honored` and `window_honored` are `False` on all six by construction,
not by probe: a single record has no order to reorder and no window to
narrow, so `list_route_url` refuses both the same way it refuses them on a
route that ignores them.

`hearing-detail` (added 2026-09-19 for the `hearing_transcripts.event_id`
column) answers one hearing by jacket number as a bare object under
`hearing`, so it carries `single_record=True` like the other bare-object
detail routes; its record states `associatedMeeting.eventId`, the key the
data map's `hearing→meeting` edge resolved, and `formats[].url`, whose file
stem is the CHRG package id. Measured once, `hearing/119/house/64431`
(receipt `corpora/supply-2026-09-02/receipts/committee-meetings-edges-2026-09-19/`).
`hearing_detail_event_id(records, congress=, jacket=)` reads that answer: one
record whose jacket and Congress are the requested ones, else a refusal, and
its `associatedMeeting.eventId`, `None` where it names no meeting.

`committee-meeting` closes gap A7 (meetings, hearings and documents): its
detail record carries `relatedItems.bills`, `hearingTranscript[].jacketNumber`,
`witnessDocuments` and `meetingDocuments`, the fields the legislative data
map's `meeting->bill`, `meeting->hearing` and `meeting->documents` edges
resolve on. The detail route also accepts the publisher's `nochamber`
address, as retained meeting `119/nochamber/338692` states. The table keeps
`NoChamber` as lowercase `nochamber`; it does not infer `joint` from the
committee name. This address value is admitted only for meeting details.

#### Upstream `api.congress.gov` coverage and schema boundaries

[`sources/congress/upstream_pin.json`](../../src/spicy_docs/sources/congress/upstream_pin.json)
pins `LibraryOfCongress/api.congress.gov` `ChangeLog.md` (blob
`dc22db035ba18c3d4603555c0dbf0b93b93d259f`, commit
`bf9417c07d1a49cc211cba71756f4bd367561642`) and endpoint docs so confirmed
publisher gaps stay distinct from local acquisition defects:

- **[`#435`](https://github.com/LibraryOfCongress/api.congress.gov/issues/435) (`committee-meeting` coverage floor and `LC*` transcripts):** `/v3/committee-meeting` covers House from the **115th** Congress and Senate from the **116th** Congress onward; `congress.gov` `LC*` event addresses are pre-API `<libraryOfCongressIdentifier>` hearing transcripts absent from `committee-meeting` and lacking an API mapping to `<jacketNumber>` (`hearing_detail_event_id` and `committee-meeting-detail` admit decimal `eventId`s only).
- **[`#171`](https://github.com/LibraryOfCongress/api.congress.gov/issues/171) (`hearing` freshness and Senate typing):** reported cases on `/v3/hearing/{congress}/{chamber}` (`senate`) missed recent/upcoming Senate hearings, and Senate hearings appear under generic `Meeting` type awaiting structured Senate partner data.
- **[`#176`](https://github.com/LibraryOfCongress/api.congress.gov/issues/176) (Senate markup and business meetings):** open Senate business and markup meetings can omit `meetingDocuments` and `relatedItems.bills` (`relatedBills`) upstream pending structured Senate partner data.
- **[`#364`](https://github.com/LibraryOfCongress/api.congress.gov/issues/364) (no reverse bill-to-meeting route):** no `/v3/bill/{congress}/{billType}/{billNumber}/committee_meetings` child route exists and bill `actions` omit `committee-meeting` `eventId`s; committee meetings already list discussed bills in `relatedItems`, so bill-to-meeting lookups index from `committee-meeting` (or House Committee Repository XML).
- **[`#190`](https://github.com/LibraryOfCongress/api.congress.gov/issues/190) (conferee meetings):** conferee/conference `committee-meeting-detail` records (for example `118/senate/335180`) can omit `committees`.
- **[`#182`](https://github.com/LibraryOfCongress/api.congress.gov/issues/182) & [`#159`](https://github.com/LibraryOfCongress/api.congress.gov/issues/159) (structured committee actions and upcoming-week filters):** `#182` requests structured committee amendment and roll-call vote fields/endpoints (note that `CommitteeMeetingEndpoint.md` already lists `"Committee Amendment"` and `"Committee Recorded Vote"` among `meetingDocuments` attachment types, so do not treat document attachments as absent); `#159` requests an upcoming-week filter (`hearing` ignores `sort`, and `committee-meeting` date windows filter `updateDate` rather than meeting `date`).

Validate the packaged pin offline (`--offline`, the default) or check live GitHub blob digests on demand (`--live`, exit `2` on drift):

```sh
uv run --frozen python -m spicy_docs.sources.congress.upstream_pin --offline
uv run --frozen python -m spicy_docs.sources.congress.upstream_pin --live
```

`house-communication-detail` closes the regulatory-bridge half
of gap A5: `isRulemaking`, `reportNature` (which carries the RIN),
`committees[].systemCode` and `matchingRequirements[].number` are the fields
the map's `communication-typing`, `communication->committee`,
`communication->federal-register` and `communication->requirement` edges
resolve on; `senate-communication`/`senate-communication-detail` cover the
Senate side, which the map found carries an abstract, a committee referral
and a Record date but no rulemaking flag, authority or RIN field. `treaty`
and `daily-congressional-record` close gap A10: `daily-congressional-record`
answers `fullIssue.sections` (the legislative-day calendar the map's
`record->legislative-day` edge reads) on its detail record, and `treaty`
resolves to a GovInfo `CDOC` package by the map's `treaty->cdoc` rule.
`house-requirement`/`house-requirement-detail`/`house-requirement-communications`
close gap A6: the list route walks the full 3,226-requirement index, the
detail route states each requirement's legal authority and its
`matchingCommunications.count`/`.url` pointer, and
`house-requirement-communications` is that pointer's own list route,
measured `sort_honored=False` and left at the carried-forward
`window_honored=True` default rather than spending two more requests on a
route whose every record already shares one frozen `updateDate`
(2021-11-05).

```python
from spicy_docs.sources.congress.listing import LIST_ROUTES, CongressListingReader, list_route_url

route = LIST_ROUTES["amendment"]
url = list_route_url(route, congress=119, limit=250)
with CongressListingReader(budget=budget, api_key=key) as congress:
    for page in congress.records(route, url, max_pages=50):
        print(page.declared_count, len(page.records))
```

## One traversal rule for every JSON list

`reading/paged_json.py` states each publisher's contract as data: the HTTPS
host, the request method, how the next page is named, where the count lives,
and how a credential is spelled in its header. Three continuation kinds cover
every publisher here: a full next URL (Congress.gov, GovInfo, LDA,
CourtListener, SAM), a page number rewritten into a POST body (USAspending),
and an offset walk that ends at the first short page (FCC). The reader then
applies one rule everywhere:

- The credential travels only in the header the family names, `X-Api-Key`
  or `Authorization: Token …`. A URL or request body carrying a credential is
  refused, a publisher placeholder such as SAM's `api_key=REPLACE_WITH_API_KEY`
  is dropped from continuations, and a page that echoes the key is refused
  without retaining its bytes.
- Each page must be `application/json`, a JSON object without repeated keys,
  with its rows under the named key. Anything else is refused with the exact
  bytes attached, including HTML served with status 200.
- A continuation must be the same publisher's HTTPS route and must not repeat.
  Continuations are re-encoded before they are requested so the requested and
  final URLs agree; Congress.gov spells `sort=updateDate desc` with a raw
  space, and the raw form stays in the retained page.
- The declared count may not change between pages (`DeclaredCountChanged`),
  the observed total may not exceed it, and at the publisher's terminal page
  the two must agree (`DeclaredCountMismatch`). Both carry their two numbers,
  so a host never matches the message.
  Reaching `max_pages` with a continuation outstanding is a refusal, not an
  end. Pages already yielded remain partial observations.
- 404 and 410 raise `PagedJsonUnavailableError` with the capture; 401 and 403
  abort with `CredentialRefusedError`; 429 and 5xx retry within the request
  budget, and exhaustion is not absence.

## Pool a list that shifts while it is read

An offset walk over a list that reorders mid-read can repeat one record and
skip another while serving exactly its declared count: the 119th Congress
amendments walk served 7,066 rows but 7,013 distinct amendments on
2026-09-23. `pool_walks` in `reading/paged_json.py` repeats whole walks,
keyed by a caller's identity key, and settles on the first of:

- **A clean walk.** No repeated identity and a distinct count equal to the
  declared total. A record moving in the order skips one only by repeating
  another; a population change can skip one without a repeat, and the reader
  refuses it only when it moves the total (see the known limits).
- **A full pool.** The identities of every walk since the declared total last
  changed, keeping the newest version by the caller's `version`, number
  exactly the declared total. A changed total starts a new pool, and a walk
  whose total changes mid-walk (`DeclaredCountChanged`) is spent and pooling
  restarts after it.

A query still unsettled after `max_passes` (default 4) raises
`IncompleteWalkError` with `declared`, `distinct`, `passes` and `restarted`;
a pool larger than `declared` names that as records replaced under an
unchanged total.

**Known limits.** Both come from a deletion offset by an insertion, which
leaves every total unchanged, and a test pins each.

- Within one walk, the per-page count check proves an equal count, not an
  unchanged population. Ascending, a deletion in the part already read and an
  insertion in the part not yet read cancel their shifts: the walk serves the
  deleted record, skips a live one and settles clean. Descending, the walk
  misses the new record instead, which a later window reaches, so prefer
  descending order.
- Between walks, the pool keeps the deleted record. If every pooled walk
  skipped one live record, the deleted record fills its slot and the pool
  settles wrong; otherwise the pool overfills and the query refuses.

`CongressListingReader.pooled` varies the page size per walk (250, 237, 223)
and alternates `updateDate desc` and `asc` where the route honors `sort`, so
each walk's page boundaries fall on other records. With fixed boundaries a walk
tends to skip what the last one skipped. The evidence is a simulation through
the real reader, and it is conditional on its model: 250 a page, tied
`updateDate` stamps in groups of 1 to 17 reshuffled on every request (about 56
skips a walk), three walks unless stated, 30 queries a case, list sizes of
7,000, 7,004, 7,066 and 7,100.

- A churning list settled in all 30 queries at every size with varied
  boundaries, in 2.1 to 2.4 walks. With fixed boundaries it depended on the
  size, 0 of 30 at 7,000 and 30 of 30 at 7,066, as did spicy-regs'
  `pool_passes`; on a route that ignores `sort` it settled 2 to 4 of 30.
- After a changed total, varied boundaries need a fourth walk: growth then
  quiet, or a deletion before walk 2, settled 13 to 25 of 30 at three walks
  and 30 of 30 at four (measured at 7,000 and 7,066), so `max_passes`
  defaults to four. None settled wrong; spicy-regs published the deleted
  record in 7 to 30 of 30.
- The cost is the second known limit: a replacement before walk 2 settled
  wrong in 3 to 12 of 30 with varied boundaries and 0 to 10 with fixed ones,
  refusing otherwise. A replacement during a clean walk settled wrong in 10 to
  16 of 30 under every rule tried.

The receipt, with the script, is
`supply-2026-09-02/receipts/pooled-walk-simulation-2026-09-23/`.

The key must name what identifies a record, never its content. A key over the
whole record never settles once records carry fields that change between
walks: FCC ECFS proceedings do (`last_30_days`, `total_filing_count`), and one
`id_proceeding` can carry more than one document, so key them by content that
excludes the changing fields. A `version` must be present and comparable, or
the walk refuses.

For example:

```python
route = LIST_ROUTES["amendment"]
with CongressListingReader(budget=budget, api_key=key) as congress:
    pooled = congress.pooled(
        route,
        list_route_url(route, congress=119),
        key=lambda row: (row["congress"], row["type"].lower(), row["number"]),
        version=lambda row: row["updateDate"],
    )
    print(pooled.declared, len(pooled.records), pooled.passes)
```

A publisher that states its total elsewhere, such as FCC ECFS's `total` response header,
passes `pool_walks` a function returning one `WalkPass(records, declared)` per
walk.

## Enumerate FCC filings for a mirror

Use `FccEcfsReader.iter_filings` for a received-date selection, optionally scoped
to one proceeding. It returns unchanged native filing dictionaries and owns the
FCC count, offset ceiling and timestamp partitioning. SpicyRegs uses this method
and keeps its existing incremental overlap, Parquet staging, identity merge and
publication. No second mirror database or scheduler is needed.

```python
from pathlib import Path

from spicy_docs.reading.paged_json import PagedJsonBudget
from spicy_docs.sources.fcc_ecfs import FccEcfsReader
from spicy_docs.transport.credentials import read_api_key

with FccEcfsReader(
    api_key=read_api_key(Path(".env"), "API_GOV"),
    budget=PagedJsonBudget(5, 16 * 1024**2, 60, 3.7),
) as reader:
    observed = sum(
        1
        for _ in reader.iter_filings(
            received_from="2017-04-01",
            received_to="2017-05-01",
            proceeding="17-108",
        )
    )
print(observed)
```

The default page size is 1,000; callers can request up to 5,000 filings while
keeping the byte bound. Live page-sizing probes on September 25, 2026 retained
1,000 filings in 1,569,021 bytes and 5,000 in 9,186,765 bytes. These measurements
establish useful page sizes, not a maximum filing size or a throughput promise.
If a page exceeds the caller's byte bound, the read refuses; retry with a smaller
`limit` or an explicitly larger byte budget. Proceedings retain their separate
page-size bound.

The first page's `total` response header decides whether a selection fits below
the measured result ceiling. FCC documents this query-wide count in its
[OpenAPI Counts section](https://www.fcc.gov/ecfs/api/openapi.yaml). Every page
must state one nonnegative integer total; missing, malformed, repeated or changed
totals refuse. Only this explicitly selected header enters the capture.

The optional `express_comment` terms cannot count the whole population: the
retained November 5, 2026 response contained 594 filings but only 593 flag terms.
An absent key means the publisher supplied no flag; JSON null is an explicit
unknown value. Both remain unchanged in native records and never default to
false. Integer 0/1 and Boolean false/true remain their original types; other
non-null shapes or values refuse. The publisher's schema lists the integer
property without requiring it. This rule preserves missing information; it does
not infer which submission route a filing used.

Crowded selections split on
`date_submission`, preserving the caller's received-date and proceeding filters.
This can divide a busy received day because submission times carry finer detail.
Bounds are serialized in UTC; native timestamp strings remain unchanged. Two
timezone-free legacy values were matched by exact UTC point queries in the live
probes. A missing submission timestamp refuses a partitioned selection.

**Every row must match the filters that were sent.** An ignored filter and one
that matched nothing look the same, and the total counts whatever the
publisher selected, so a count cannot prove scope. Every page's rows are checked
against the request: `date_received` inside the closed bound actually sent
(the start date's midnight through the following day's midnight, in UTC), and,
for a proceeding selection, a `proceedings[].name` equal to that docket. A row
outside either refuses the selection, whether or not it was partitioned.

Each leaf pools walks by `id_submission` until the unique records match its
count. Closed child ranges share a midpoint: the reader compares those boundary
IDs, emits them once, and reconciles the child counts with the parent. Missing or
malformed totals, changed counts, disagreement between partitions, and a
crowded single millisecond refuse; two crowded adjacent milliseconds split into
two point queries. Memory follows a bounded leaf and its
boundary IDs, not the entire selection. The download plan is not used: measured
plan offsets exceeded the live ceiling and a plan bucket understated its rows.

**Consume the iterator successfully before replacing an output.** A later page
or partition check can still fail after earlier rows have been yielded. Pass
`on_page=retain_page` to receive every exact `JsonPage`, including probes and
repeated walks, for retention in the caller's existing evidence store. The caller
owns scheduling, checkpoints and refresh. This is a counted observation of the
selected query, not an atomic snapshot or a feed of all historical corrections
and deletions. An empty selection is an observed empty answer, not proof that a
docket never existed. Attachment bytes remain the separate
[document acquisition](fcc-ecfs-attachments.md) operation.

The lower-level `filings(url)` iterator keeps its page interface and does not
acquire these checks merely by using a larger `limit`. The attachment-capture
backfill tool enumerates each date window through `iter_filings`.

## GAO's own listing: Month in Review and Annual Index

GAO publishes "monthly and annual lists of our reports, grouped by topic" at
`/reports-testimonies/month-in-review`: a month page such as `.../2026/August`
and a year page such as `.../2025`. It is the one GAO route that lists
everything it issued; the RSS feed is a recent-items window.
[`sources/gao/month_in_review.py`](../../src/spicy_docs/sources/gao/month_in_review.py)
reads it. The access ruling, the class rule and its exception, and the keys
are recorded in [decisions](../decisions.md#gaos-own-listing-the-robots-ruling-the-class-rule-and-the-major-rule-exception).

- **Access.** `www.gao.gov` refuses plain clients, so pages come through Zyte
  (`httpResponseBody`, the publisher's own bytes). `robots.txt` disallows
  `/reports-testimonies` by prefix and asks for `Crawl-delay: 420`. The
  default walk honours the delay: one worker, 420 seconds apart, under a hard
  Zyte budget. The spacing counts from the last contact the receipts record,
  so stopping and resuming never shortens it.
- **Scopes.** A year page is a calendar year of releases, although its title
  says "(FY2025)". The backfill covered 2009-2025 as years plus
  January-August 2026 as months. Probed 2026-09-29, 2008 answers too (84
  pages, with a Federal Agency Major Rule Report heading on its last), while
  2000, 1998 and 1996 answer 404; 2001-2007 are untested.
- **Shape.** A scope is one Drupal view of 25 teasers per page, paged with
  `?page=N`. Every page must match its scope's first page: title, canonical
  URL, a pager marking the page requested as current, the same last page, and
  the first page's teaser count on every page before the last. A pager or
  count that differs means the listing moved while it was read. The walk then
  writes a `moved` row and restarts the scope from its first page, once. A
  second move stops the scope by name, in this and every later run, until
  someone looks.
- **Products and their keys.** A product appears once under each topic it
  carries. It is stated once, with its topic headings in listed order, GAO's
  `label` and `heading` as written (only HTML whitespace collapses), both
  dates, and every scope that listed it. The title is `label: heading`. It and
  the "Publicly Released" date equal the feed's on all 33 August 2026
  products both held. The key is the product page the teaser links:
  - A GAO number's page is the number lowercased.
  - 2020-2023 link some products by their prerelease path (`/prerelease/3mpz`
    for GAO-21-584); those key on the number.
  - A page listed with Drupal's `-N` suffix as well (`gao-16-75sp` and
    `gao-16-75sp-0`) is one product when every other field agrees.
  - A twin that differs is its own product: `gao-14-280r-0` is a VA
    major-rule report beside Defense's `gao-14-280r`, both numbered
    GAO-14-280R.
  - The same product stated with different fields refuses. A month can list
    a product released the month before, so no date is checked against the
    scope.
- **The number decides the class, with one exception.**
  - A `GAO-` number is a product wherever GAO files it.
  - A `B-` number is a legal decision, even under a topic heading. B-310950.2
    (2009), B-318897 (2010) and B-333501 (2021) sit under topic headings.
  - Any other number (a Contract Appeals Board docket such as `2020-02`, a
    `P` number) or none (2011's Antideficiency Act report `/products/p00459`)
    is kept apart as `others`.
  - The exception is the owner's: every teaser labelled Federal Agency Major
    Rule Report is a product whatever its number. GAO numbered them `GAO-`
    from 2009 to February 2017 (707 pages) and `B-` from April 2017 (948
    pages, 947 products once `b-333095-0` folds into `b-333095`). All 1,655
    carry both the label and the heading.
- **Decision spellings.** A decision's numbers split on commas and
  semicolons, and one teaser can name several (`B-423916.2,B-423916.3`).
  Older indexes spell them loosely (`B-402003; B-402003.2`, a trailing comma,
  `B-235577.2-O.M.`, a list cut mid-number). So the link need only agree with
  the stated number token for token: `B-4241292` does not name
  `b-424129.2`. A decision is keyed on its page: 2019-2021 give one B-number
  two pages released months apart.
- **Cut lists.** GAO's number field holds 64 characters for decisions
  released 2009-2011 and 252 from 2012, and a long list is cut there, or ended
  `et al` by GAO. `decision_numbers` returns the numbers and whether the list
  is cut: it ends `et al` or in a separator, holds a part that is no B-number
  (a bare `B`, `B-414056.` cut before its suffix), or fills the field, whose
  last part is then kept only as a whole six-digit number (`B-4010` is
  dropped). The retained walk of 2026-09-28 holds eight such lists among 6,602
  decisions. The decision's page states the whole list in its caption's File
  line, with the day GAO decided it
  ([`decision_pages.py`](../../src/spicy_docs/sources/gao/decision_pages.py)):
  the two CIO-SP4 pages (2023) list 98 and 28 numbers where the listing kept 19
  each.
- **The outcome sentence.** A decision's teaser states GAO's outcome as a
  sentence (`field--name-field-legal-prod-decision-status`: "We deny the
  protest.", "We deny the protest in part and dismiss it in part."), kept word
  for word as `status` on the entry, the decision, and the rare product that
  states one (GAO-20-220SP, an annual bid-protest report); only HTML
  whitespace collapses, and a teaser with none reads None. A decision listed
  twice with two sentences refuses like differing dates. It is the fourth and
  last field class a teaser carries: the retained walk of 2026-09-28 (1,212
  pages, 29,996 teasers) holds the number, both dates and this, on 5,936
  teasers; every FY2026 bid protest decision states one (264 of 264).
  `interpretation.gao_decisions` reads it into an outcome through a closed
  table of GAO's exact sentences, and `schemas.gao_decision_tables` shapes the
  `gao_decisions` row (`decision_status`, `outcome`, `outcome_rule`).

```sh
export ZYTE_TOKEN
uv run --frozen python -m spicy_docs.sources.gao.month_in_review walk \
  --scope 2026-07 --scope 2025 --store /persistent/gao-listing/blobs \
  --receipts /persistent/gao-listing/receipts.jsonl --max-zyte-requests 60
uv run --frozen python -m spicy_docs.sources.gao.month_in_review read \
  --store /persistent/gao-listing/blobs --receipts /persistent/gao-listing/receipts.jsonl
```

A walk appends one receipt row per page: requested and final URL, status,
time, digest, blob path and the Zyte request id. It fetches each retained
page at most once, walks a scope named twice once, and never starts more
requests than `--max-zyte-requests`. By default it stops at the first failure,
recording it. Run it again to resume; failed pages are retried. On Ctrl-C it
stops the workers, joins them and writes a `stopped` row before exiting.

Parallel walking is a run flag; the default stays polite. `--concurrency N`
runs up to N workers (at most 8, and no more than there are scopes). Each
worker takes whole scopes in turn, so every scope is still read page by page
against its first page. `--delay-seconds` spaces each worker's own requests.
With `--max-consecutive-failures`, a failure stops only its own scope, and the
other scopes' pages are kept. Each failure pauses every worker for
`--failure-backoff-seconds`, doubling with each failure in a row up to 15
minutes. That many failures in a row stop the whole walk.

For the backfill of 2026-09-28 the owner overrode the delay. The first passes
used six workers and the 180-second timeout. Requests hung in bursts until the
timeout, and the doubling backoff then stalled the walk: 385 pages in 426 Zyte
requests over about 45 minutes. The run that finished used
`--concurrency 3 --delay-seconds 0 --timeout-seconds 60
--failure-backoff-seconds 60 --max-consecutive-failures 4`, with resume passes
until complete: 811 pages in 826 requests over about 35 minutes. The whole
campaign made 1,252 requests over about 80 minutes. With 16 pages from two
earlier sample runs, 1,212 pages are retained (receipts in
`corpora/gao-listing-walk-2026-09-28/`). The lesson: a short timeout and few
workers finish sooner than many workers waiting out long timeouts.

`read_listing_run` re-reads only scopes whose every page is retained. A scope
a walk was asked for but has not finished, started or not, is named
unfinished. It checks each digest, re-parses each page against its scope's
first page, and returns the pages with their captures beside the products,
decisions and others. The walk, the receipts and the re-read are
[`sources/gao/listing.py`](../../src/spicy_docs/sources/gao/listing.py)'s,
shared with the major-rule listing below. Offline regressions are in
[`test_gao_month_in_review.py`](../../tests/test_gao_month_in_review.py), on
[complete retained pages](../../tests/fixtures/listings/gao-month-in-review/README.md).

## GAO's Congressional Review Act listing: Reports on Major Rules

GAO lists the reports it makes on major rules under the Congressional Review
Act (5 U.S.C. 801(a)(2)(A)) at
`/legal/congressional-review-act/reports-on-major-rules`: "Your search results
will include any reports on major rules GAO has issued."
[`sources/gao/major_rule_reports.py`](../../src/spicy_docs/sources/gao/major_rule_reports.py)
reads it. It is the one GAO listing found that reaches before 2009, so it fills
`gao_reports`' major-rule reports back to November 2000. Why, and what an
importer changes, are in
[decisions](../decisions.md#gaos-major-rule-reports-before-2009-come-from-its-congressional-review-act-listing).

- **Access.** Through Zyte, as the Month in Review. `robots.txt` disallows the
  CRA rules database's query URLs (`/legal/congressional-review-act/search-database-of-rules?`)
  but not this page, with or without `?page=`. Its `Crawl-delay: 420` is the
  default: one request every 420 seconds, about 43 hours for the whole
  listing. The 2026-10-04 walk ran at a 2-second spacing set by run flag
  under the owner's standing rulings for GAO's pages (see
  [decisions](../decisions.md#gaos-major-rule-reports-before-2009-come-from-its-congressional-review-act-listing))
  and took 16 minutes.
- **Shape.** One Drupal view of six teasers a page, newest release first,
  behind an infinite-scroll pager: page N is `?page=%2CN` (the view's pager is
  element 1). Every page but the last has a "Load More" link to the next; there
  is no total and no last-page link, and `items_per_page` is ignored. Past the
  end GAO answers 200 with no view at all, so an empty page is refused, never
  read as the end: the last page is the one with teasers and no "Load More".
  A page is the one asked for when its search form's `action` echoes the query
  requested; the canonical link is the bare URL on every page. Every page
  before the last must hold the first page's six teasers. The page's own node
  wraps the view; GAO's theme printed it as a `div` on 2026-09-29 and as an
  `article` by 2026-10-04, which is the page, not a teaser. Any other
  `article` outside the view refuses.
- **What a teaser states.** The product page link, GAO's heading as the title
  (`Agency: Rule`, with no "Federal Agency Major Rule Report" label), the
  product number and GAO's issue date ("Published"). Not the release date, the
  topics, the agency as a field, the RIN or the Federal Register citation.
  Those last are in each report's letter on its product page, as prose, which
  [`major_rule_letters.py`](../../src/spicy_docs/sources/gao/major_rule_letters.py)
  reads ([GAO product pages](gao.md#read-a-major-rule-reports-letter-agency-rins-and-federal-register-citations)).
  GAO's issue date is kept as printed: B-338665 reads "Aug 26, 2027".
- **The number decides what a listed page is.** The tail of the listing holds
  GAO products that are not major-rule reports and two legal opinions, so:
  - `GAO-` (November 2000 to February 2017) and `OGC-` (the General
    Counsel's, whose office writes the reports, before then) are reports: a
    product, on this listing's word that it is a major-rule report.
  - A `B-` number is left to the Month in Review, whose label decides it: the
    B-numbered reports from April 2017 are its products already, and the two
    before (B-286338, 2000, and B-287557, 2001) are opinions on whether an
    agency action is a rule.
  - Any other number (`AIMD-`, `GGD-`) is an ordinary GAO product with no
    label (owner ruling 2026-10-04): reviews of federally chartered
    corporations' audits, two 1996 control reviews and a report about major
    rules. A page with no number would stay apart; none is listed.
- **One row per report, the Month in Review's first.** A report is keyed on
  the product page it links, as the Month in Review keys it.
  `merge_with_month_in_review` returns GAO's products once each:
  - A report both listings state is the Month in Review's row, which carries
    the label, the release date and the topics. This listing adds only the whole
    heading where the Month in Review cut it (it ends a long heading "..." at
    about 200 characters), and its issue date, which the Month in Review never
    states for a major-rule report. The two must agree on the number, or the
    merge refuses.
  - A report only this listing states becomes a Federal Agency Major Rule
    Report product, titled as listed and dated by its issue date. A numbered
    other page only it states becomes a product the same way but with no
    label, so its title is the heading as listed.
- **A walk that shifts.** At 420 seconds a page the walk takes about 43 hours,
  and GAO adds a report every few days. A new report enters at the top and
  pushes every teaser down a place, so the walk reads a page's last teaser again
  at the top of the next. Reading forward never skips one. The same page with
  the same fields is one report, counted as a repeat; with differing fields it
  refuses. A report removed mid-walk would go unseen: the listing states no
  total to check against.

```sh
export ZYTE_TOKEN
uv run --frozen python -m spicy_docs.sources.gao.major_rule_reports walk \
  --store /persistent/gao-major-rules/blobs \
  --receipts /persistent/gao-major-rules/receipts.jsonl --max-zyte-requests 400
uv run --frozen python -m spicy_docs.sources.gao.major_rule_reports read \
  --store /persistent/gao-major-rules/blobs \
  --receipts /persistent/gao-major-rules/receipts.jsonl
```

The walk's receipts, resumption, budget, failure and interrupt rules are the
Month in Review's above. `read_major_rule_run` returns the verified pages and
the listed pages once each, with their kind, only once the last page is
retained. Offline regressions are in
[`test_gao_major_rule_reports.py`](../../tests/test_gao_major_rule_reports.py),
on [complete retained pages](../../tests/fixtures/listings/gao-major-rules/README.md).

**What the 2026-10-04 walk holds** (365 pages, one snapshot; receipt
`corpora/fork-execution-2026-09-21/gao-cra-major-rules/walk-2026-10-04/`,
`measurement.json`): 2,189 listed pages, none read twice. 1,221 are reports
(`GAO-` and `OGC-`), 956 B-numbered and 12 other. By GAO's issue date, the
years only this listing reaches:

| Issued | Reports | Other products, and pages left apart |
| --- | ---: | --- |
| 1995-1997 | 0 | 3 other (GGD-95-116R, AIMD-96-31R, AIMD-96-32R) |
| 1998 | 1 (OGC-99-12) | 1 other (GGD-98-102R, a report about major rules) |
| 1999 | 0 | 3 other (audit reviews) |
| 2000 | 12 (from GAO-01-193R, Nov 27) | 5 other (audit reviews); B-286338 left apart |
| 2001 | 73 | B-287557 left apart |
| 2002 | 51 | |
| 2003 | 51 | |
| 2004 | 61 | |
| 2005 | 57 | |
| 2006 | 51 | |
| 2007 | 61 | |
| 2008 | 96 | |

From 2009 on, every page it lists is in the Month in Review walk of 2026-09-28
too, but for seven B-numbered reports issued from 2026-08-31, after that
walk's last month.

The reports of April 1996 to November 2000 (`OGC-96-9` to `OGC-01-13`) are
not on this listing, but GAO publishes their product pages, and its own index
of them survives in the Internet Archive. The next section reads them.

## GAO's old index of major-rule reports, 1996-2000

GAO's General Counsel numbered the Congressional Review Act's first reports
`OGC-`, and GAO listed them at `www.gao.gov/decisions/majrule/majrule.htm`
until 2006. No current GAO listing states them (the listing above states one,
OGC-99-12).
[`sources/gao/major_rule_old_index.py`](../../src/spicy_docs/sources/gao/major_rule_old_index.py)
reads the Internet Archive's capture of that page for the list, and GAO's
product page for each report. The owner's ruling, the measurements and what
an importer changes are in
[decisions](../decisions.md#the-277-reports-of-1996-2000-are-read-from-gaos-old-index-owner-ruling-2026-10-04).

- **The list is one capture, pinned.** `INDEX_URL` is the Archive's capture of
  2000-12-15 by its `id_` address, which answers GAO's own bytes;
  `INDEX_SHA256` is their digest, checked at the fetch and on every re-read.
  It is fetched keyless, straight from the Archive, once. The Archive answers
  a timestamp it lacks with a redirect to its nearest capture; the shared
  client follows none, so that is a recorded failure, never another list.
- **Shape.** One HTML 3.2 `<ul>`. An `<li>` is a link to the letter as HTML,
  a link to its PDF, and `Title, OGC-YY-N, Month D, YYYY`. A report's own
  files are `ogYYNNN.htm` and `.pdf`, a name that spells its number.
- **The page is untidy, and each kind of line has a rule.**
  - A line linking a report's own pair of files is the report. It must state
    the number they spell, and no two lines may link the same pair.
  - A line whose links are not such a pair is a stray repeat (`og015.htm`,
    `d013.htm`, `#d01200r2.htm#`, an editor's backup `og00041.htm~`). It is
    passed over only if it repeats a listed report: the same date, a title
    the report's begins with and, where it states one, the report's `OGC-`
    number. Two state the letter's B-number instead, before the title too.
  - A line stating a `GAO-` number is GAO's later numbering, which the
    listing above states. It is counted, not read.
  - An entry with no date has none; two are so.
  - Any other line refuses.
- **A report's page.** `/products/ogc-YY-N`, through Zyte, one scope a report,
  so the shared walk retains, resumes and re-reads the pages as it does a
  listing's. The page must be the report's own: its canonical link is the
  product's, and its publication block states the report's number exactly
  ([`read_product_heading`](gao.md#read-a-captured-pages-number-heading-and-day)).
- **What a report states.** The page's number, its heading as the title, and
  the day its publication block states as the issue date: the fields the
  listing above prints for its reports. The index's date stands only where a
  page states no day. Its scope is `majrule-index-2000-12-15`, the document
  that lists it.
- **Its letter** is on the same retained page:
  [`major_rule_letters`](gao.md#read-a-major-rule-reports-letter-agency-rins-and-federal-register-citations)
  reads the agency, RINs and citations from it, with no further request but
  for a page that prints no opening.

```sh
export ZYTE_TOKEN
uv run --frozen python -m spicy_docs.sources.gao.major_rule_old_index walk \
  --store /persistent/gao-major-rule-old-index/blobs \
  --receipts /persistent/gao-major-rule-old-index/receipts.jsonl --max-zyte-requests 300
uv run --frozen python -m spicy_docs.sources.gao.major_rule_old_index read \
  --store /persistent/gao-major-rule-old-index/blobs \
  --receipts /persistent/gao-major-rule-old-index/receipts.jsonl
```

`walk` retains the index first, with no token, then walks the pages under the
Zyte budget; its flags, receipts, resumption and failure rules are the Month
in Review's above, and its default spacing is the 420-second crawl delay.
`read_old_index_run` returns the verified pages (the index's capture, then
each report's page, in step with `reports`) and the reports, only once every
page is retained; until then `missing` names the reports still to fetch. A
retained page the index does not list refuses.
`merge_with_month_in_review(listed, (*major_rule_run.reports, *run.reports))`
adds the reports as Federal Agency Major Rule Report products; a page both
listings state is one product carrying both scopes. Offline regressions are
in [`test_gao_major_rule_old_index.py`](../../tests/test_gao_major_rule_old_index.py),
on the [pinned capture and one whole page](../../tests/fixtures/listings/gao-major-rule-old-index/README.md).

**What the 2026-10-04 walk holds** (receipt
`corpora/fork-execution-2026-09-21/gao-cra-major-rules/early-2026-10-04/`,
`walk/`): 277 reports, OGC-96-9 (1996-04-26) to OGC-01-13 (2000-11-16), each
page retained and stating its day. By that day: 1996 40, 1997 60, 1998 70,
1999 46, 2000 61. The index's 1997 and 2006 pages, read by a second route,
list the same reports with the same dates and titles.

## Use the routes

Install the `acquisition` extra. Read the key with `read_api_key`; the
default variable name across GovInfo and Congress.gov tools is `API_GOV`.

```python
from pathlib import Path

from spicy_docs.sources.congress.listing import CongressListingReader, bill_list_url
from spicy_docs.sources.gao.rss import GaoFeedAcquirer, GaoFeedBudget
from spicy_docs.sources.govinfo.discovery import GovInfoDiscoveryReader, collection_url
from spicy_docs.reading.paged_json import PagedJsonBudget
from spicy_docs.transport.credentials import read_api_key

key = read_api_key(Path(".env"), "API_GOV")
budget = PagedJsonBudget(
    max_requests=3, max_page_bytes=16 * 1024**2, timeout_seconds=60, min_request_interval_seconds=0.2
)

with CongressListingReader(budget=budget, api_key=key) as congress:
    url = bill_list_url(congress=119, from_datetime="2026-09-01T00:00:00Z", to_datetime="2026-09-14T00:00:00Z")
    for page in congress.bills(url, max_pages=50):
        print(page.page_index, page.declared_count, len(page.records), page.capture.sha256)

with GovInfoDiscoveryReader(budget=budget, api_key=key) as govinfo:
    for page in govinfo.packages(collection_url("BILLS", "2026-09-01T00:00:00Z")):
        print([row["packageId"] for row in page.records])

with GaoFeedAcquirer(budget=GaoFeedBudget(2, 4 * 1024**2, 60, 1)) as gao:
    feed = gao.acquire_reports_feed()
    print(feed.feed.last_build_date, [item.product_id for item in feed.feed.items])
```

For a pipeline that needs no Python, `spicy-docs-list` walks any of these
routes from the command line, retaining every page's bytes and one receipt row
per page; see [its section in the CLI guide](../cli.md#any-publisher-json-list).

Each `JsonPage` carries `capture` (exact bytes, URLs, status, time, hash),
`records` as the publisher spelled them with decimal numbers preserved,
`declared_count` and the normalized `next_url`. Retain `capture.body` in
caller-owned storage; `records` are a reading of those bytes, not evidence.

The other routes follow the same shape: `LdaFilingsReader.filings`,
`CourtListenerSearchReader.search`, `SamEntitiesReader.entities`,
`UsaspendingRecipientsReader.recipients` (which takes the first request body
from `recipients_request`) and `FccEcfsReader.proceedings` or `filings`. Keys
live in the project env file: `API_GOV` for api.data.gov publishers and
`SAM_GOV` for SAM.gov.

For CourtListener, pass `CourtListenerTraversalBudget` as `traversal_budget`
to bound total requests and waiting across the whole search. A valid `429`
`Retry-After` controls the retry delay. If that delay or the next request exceeds
the allocation, the reader raises an incomplete-traversal error with progress
diagnostics. Retain each yielded capture as it arrives so a later refusal does
not discard successful evidence. This allocation does not estimate remaining
publisher quota; the per-page limits still apply.

Live CourtListener API dispatch requires `api_key`, sent as `Authorization: Token`.
Verified replay needs no key, but a replay miss refuses before live dispatch when
the key is absent. Continuations must keep the HTTPS origin, Search route, and
all selection parameters; only the opaque cursor may change.

For opinion searches, `opinion_statuses=OPINION_STATUSES` explicitly includes all
[publisher-defined statuses](https://wiki.free.law/c/courtlistener/help/api/rest/v4/search#special-notes).
Omitting this argument preserves the published-only default, including historical
query replay. Search completion covers indexed results: it can omit unindexed
RECAP clusters. Bulk remains the collection baseline and later exports carry
historical corrections. Neither search exhaustion nor a maximum ID proves that
every citation endpoint is present. General REST `fields`/`omit` parameters do
not apply to Search.

`TraversalCheckpoint.replay_transport` serves its verified retained GET prefix
before network pacing. Replayed pages retain their original observation times,
still consume the same request allocation and pass the normal byte and native
page checks. Only actual network attempts advance the pacing clock or spend
pacing waits; live retries and `Retry-After` keep the same allocation. A changed
capture or cursor refuses without a live fallback. `RetainedGetTraversal` uses
the same lookup through its evidence wrapper. Injected wrappers must forward
`replay_response(request)` to preserve this behavior; that lookup may return only
a verified local response or `None`, never contact the publisher.

## CRS and GovInfo incremental discovery

A native date filter selects a publisher query; it does not automatically filter
one displayed timestamp. A bounded 2026-11-06 recheck of `/crsreport` selected
current advertised products `R49505` and `R40977`. A one-second interval around
each printed `updateDate` returned zero rows; a broader day interval returned
both. This confirms the earlier CRS warning for those observations without
identifying the publisher's internal predicate. Do not locally discard returned
members by comparing `updateDate` to the requested lower bound. An unfiltered
metadata walk is the maintained reconciliation route; pooled complete walks still
establish an observed query rather than a frozen or historical inventory.

For GovInfo, compare the same native package IDs under explicit issue and
modification scopes. The bounded BUDGET issue inventory for 2025-05-01 through
2025-05-10 and its matching `lastModified` window both returned
`BUDGET-2026-BUD` on 2026-11-06. This one-package comparison does not establish
whole-collection equality. `published_url` and `collection_url` accept both bounds;
retain every capture and exact difference, including valid-empty answers.

Retain live progress only with completed discovery and durable pending work.
A maximum date in imported historical rows is not evidence that a list was walked.
If a host publishes generations, the selected generation's pinned evidence owns
that progress; a later failed conversion must not adopt an unselected crawl.
Bodies, MODS and granules have separate completion and reuse decisions.

Exact requests, raw hashes, native rows, admission limits and differences for the
recheck are retained under
`~/Work/worktrees/crs-depth-p1-20261106/evidence/ss-wx82/`. The source-specific
consumer decision and runner options are in SpicyRegs
`docs/crs-govinfo-discovery.md`. No schedule was enabled by this qualification.

## Read the result correctly

- Congress.gov `pagination.count` is the total for the query; walking a
  window to its terminal page observes exactly that many rows or refuses.
  The lists are keyed; the published rate limit was 20,000 requests per hour
  on 2026-09-14.
- GovInfo `lastModified`, which `/collections` filters on, is the time a
  package was added or updated and equals the sitemap `lastmod`; it is not
  the MODS issued or ingested date. `/published` selects by issue date and
  narrows by `modifiedSince`. Page size is at most 1,000. The rate limit
  observed was 36,000 requests per hour. Every page states its `count`, and
  `GovInfoDiscoveryReader.packages`/`granules` refuse a page without one and a
  `packageId`/`granuleId` that is missing, padded or already served in the
  walk; `spicy-docs-list` walks the raw route without those two checks.
- LDA permits keyless requests at lower rate limits. CourtListener live acquisition
  requires a token. Its cursor pagination requires `dateFiled`
  ordering, and `type=r` pages also state a `document_count`. Docket searches
  (`type=r` and `type=d`) report [cardinality estimates](https://wiki.free.law/c/courtlistener/help/api/rest/v4/search#result-counts),
  which the publisher describes as having an error of ±6% above 2,000 results.
  Above that bound, their explicit terminal cursor establishes completion;
  observed rows need not equal the estimate. Counts at or below 2,000 and
  opinion searches retain exact-count checks.
- SAM.gov needs its own key: the api.data.gov key answered an empty 404 in
  both header and query form on 2026-09-14. **Window by `registrationDate`
  until the declared total is at most 10,000.** That is the whole of what a
  walk can reach: measured that day, `registrationStatus=A&size=10` served
  pages 0 through 999 and answered page 1000 with `400 Results Too Large`,
  "The Page and Size search has exceeded 10,000 records (Page multiplied by
  Size)"; at `size=7` the boundary moved to page 1428, so a page is refused
  once `(page + 1) × size` passes `MAX_REACHABLE_RECORDS`, and
  `reachable_records(size)` states the number. Every reachable page still
  advertises a `links.nextLink` — page 999 pointed at the page that refuses —
  so the publisher never signals the end, and following continuations spends a
  thousand requests to learn it. `SamEntitiesReader.entities` compares the
  first page's `totalRecords` against that bound and refuses there, in one
  request, with the first page attached as `first_page`. `totalRecords` for
  `registrationStatus=A` read 790,545 and then 790,559 twenty minutes later:
  a declared total is that instant's statement, and it is not reachability.
- USAspending's recipient universe exceeded eighteen million rows on
  2026-09-14; bound the walk. FCC's low-level offset iterator checks page shape;
  use `iter_filings` above for counted, partitioned enumeration.
- **FCC date builders keep the following-day end bound.** The September 14
  same-day probe returned no rows while the following-day bound returned rows
  from the requested day. That observation did not establish timezone or
  timestamp precision. September 25 timestamp point queries matched exact
  instants, and `[lt]` still included the boundary. Closed windows can therefore
  share filings at their boundary; do not subtract an assumed timestamp unit
  or treat `[lt]` as a proven exclusive operator.
- The GAO feed is a recent-items window. Every item's link must be the
  canonical product URL, which supplies `product_id`; a duplicated product or
  a non-product link refuses the whole feed. Product pages remain the
  separate, Zyte-backed capture described in [GAO pages](gao.md).

## Evidence

The FCC download-plan/offset measurements are retained in campaign receipts
`fcc-pagination-research-2026-09-25T100156Z/`. Page sizing, UTC point-query
checks and the counted traversal are under
`fcc-mirror-implementation-2026-09-25/`, with exact bodies, hashes, requested
URLs and runnable qualification scripts. Offline regressions are in
[`test_fcc_ecfs_filings.py`](../../tests/test_fcc_ecfs_filings.py).

Complete pinned pages with hashes are in
[`tests/fixtures/listings/README.md`](../../tests/fixtures/listings/README.md).
Headers, rate limits and the complete feed are in
`corpora/supply-2026-09-02/receipts/spicyregs-merge-probes-2026-09-14/`; the
FCC window and SAM deep-page measurements above, with every probe's bytes,
status, digest and time, are in
`corpora/supply-2026-09-02/receipts/publisher-questions-2026-09-14/`
(`q1-fcc-same-day` and `q4-sam-deep-cap`). Each is one day's observation from
one network: they establish these boundaries, not that they will hold. These
routes replace SpicyRegs' `congress_bills.py`, `crs_reports.py`,
`cfr_sections.py`, `gao_reports.py`, `lobbying_filings.py`, `courtlistener.py`,
`sam_entities.py`, `usaspending.py` and `fcc_ecfs.py` readers; the
[Unified Agenda](unified-agenda.md) route replaces `unified_agenda.py`. See
the merge ledger in the [to-do list](../simplification-todo.md#spicyregs-fetcher-merge).


### Nomination relationships

`nomination-detail`, `nomination-committees`, and `nomination-hearings` use the
complete nomination number, such as `1273-8`, within its Congress. A partition
never falls back to the unpartitioned nomination. Committee and hearing walks
retain publisher order and enforce the shared pagination checks. A refused walk
is unknown, not an empty list.

The nomination table records committee and hearing lists only after both walks
finish. `detail_read` distinguishes an unread nomination from a complete read
with empty lists. Committee meetings also retain the complete publisher-listed
nomination and treaty objects, including their Congress, partition and URL.
