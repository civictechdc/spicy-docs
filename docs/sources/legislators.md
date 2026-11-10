# Community legislators crosswalk

Capture the two `unitedstates/congress-legislators` JSON files that name
every bioguide, Senate LIS and FEC candidate id a member of Congress has ever
carried, plus their terms. Both routes are keyless, and this is the only
route in this package to a *former* senator's LIS id: Congress.gov and the
Senate's own XML both key votes and member pages on the seat's current
occupant, so once a senator leaves office no publisher file states it any
more.

## What the files are

`unitedstates/congress-legislators` is a civil-society project maintained on
GitHub, not a government publisher. It ships two files relevant here:

| File | What it holds |
| --- | --- |
| `legislators-current.json` | Everyone serving in Congress today. |
| `legislators-historical.json` | Everyone who has ever served and left. |

Both are one JSON array of records with the same shape: `id` (a bag of
cross-reference ids), `name`, `bio`, and `terms` (one entry per election won,
carrying `type`, `start`, `end`, `state`, `party`, `district` and other
fields this module does not read) — see the shape-rule table below for how
`party` and `district` are kept. There is no third "everyone, ever" file, and
no field in either file states when the file itself was generated.

## Routes, bounds and their measured basis

| Route | Answered 2026-09-19 | Credential |
| --- | --- | --- |
| `https://unitedstates.github.io/congress-legislators/legislators-current.json` | `200`, `application/json`, 1,468,926 bytes, 539 records | none |
| `https://unitedstates.github.io/congress-legislators/legislators-historical.json` | `200`, `application/json`, 13,483,039 bytes, 12,231 records | none |

Both are plain GitHub Pages: one `GET`, no pagination, no redirect observed.
`docs/research/legislative-data-map-2026-09-18.md`, Table D, measured the
historical file the day before at the identical byte count and record count;
re-measuring it here on 2026-09-19 reproduced both exactly, so the file had
not changed in that window. That table also measured 228 historical and 100
current records carrying `id.lis`, and 995 historical and 537 current
records carrying `id.fec` — this module's tests assert at least those counts
against the live routes.

`LegislatorsBudget.max_bytes` bounds the current route (default 4 MiB, capped
at 8 MiB — roughly 2.8x and 5.6x the measured size). `max_historical_bytes`
bounds the historical route at a hard **16 MiB** ceiling, matched to the
measured 12.86 MiB file with headroom for the file's slow, append-heavy
growth rather than open-ended trust in its future size. `parse_legislators`
enforces the same 16 MiB ceiling directly, so it refuses an oversized body
even called outside the acquirer.

## Shape rules, and why each exists

`parse_legislators(body, *, max_bytes, max_records)` proves shape before
returning anything; a violation refuses the **whole file**, naming the
offending record's position (`community legislators record 3862 ...`) so the
day a publisher record breaks a rule, it is visible rather than silently
dropped or half-parsed.

| Rule | Why |
| --- | --- |
| The file is a JSON list. | The publisher's whole contract is "an array of legislators"; anything else is not this file. |
| JSON numbers decode as integers only, never floats. | Every number in this file (`govtrack`, `icpsr`, ...) is an integer id; a float would be a different, unexpected shape, not a normal id. |
| Every record has a non-empty `id.bioguide`. | This is the join key every other Congress.gov/GovInfo route already uses; a record with no bioguide cannot be crosswalked to anything. |
| `id.lis`, when present, matches `S\d{3}`. | The Senate LIS id is exactly what this source exists to carry; any other shape is not an LIS id. |
| `id.fec`, when present, is a list of strings, each matching a real FEC candidate id shape. | Garbage in this field would silently poison FEC lookups keyed on it. |
| `terms` is a non-empty list; each entry's `type` is `rep` or `sen`, `start` is a real ISO calendar date, and `end` is a real ISO calendar date **when present**. | A person with no terms is not a legislator record this crosswalk can place in time. The regex proves a date is spelled `####-##-##`; `datetime.date.fromisoformat` proves it is a real date (`2026-13-45` matches the regex but is not a month). `end` is optional because the publisher omits it elsewhere in these files for an in-progress item; refusing the whole file over that shape would be wrong even though no term lacks it today (measured 2026-09-19). |
| A bioguide, LIS or FEC id names **at most one** record in the file. | These are the join keys this crosswalk exists to supply; a duplicate would make a lookup ambiguous, which is worse than refusing the file. |

**`Term.party` is the source's one value per term, not a dated history.**
Nested `party_affiliations` are retained separately; see
[party changes](#preserve-party-changes-within-a-term). Neither assertion
silently replaces the other.
**`Term.district`** is the publisher's `terms[].district` (absent on a `sen`
term), kept as the spelled decimal string rather than parsed to `int` — an
at-large `"0"` included — because a table column keys and joins on it and
does neither better as a number.

**FEC ids come in two real shapes, discovered against the live data, not
assumed.** A House or Senate candidate id embeds the office letter, a decade
digit and the member's state postal abbreviation — `S8WA00194` (Maria
Cantwell). A presidential candidate id carries no state, because a
presidential run is not tied to one, so the FEC assigns `P` plus eight
digits instead — `P80003023`. `parse_legislators` accepts either shape
(`_fec_id_shape_ok`). Restricting the check to the congressional shape alone
would refuse every record of anyone who ever filed for President — including
Mark Warner (`W000805`), a **sitting** senator in the current 539-record
file, and eight more scattered through the historical file (Alexander,
Bachmann, Boxer, Harkin, Hatch, Landrieu, McCain, McCaskill). Five of those
eight (Alexander, Boxer, Landrieu, McCain, McCaskill) are in the fixture
excerpt below, alongside Warner. See the module docstring in
[`legislators.py`](../../src/spicy_docs/sources/legislators.py) for the full
list and reasoning.

Identifier fields `id.icpsr`, `id.govtrack`, `id.votesmart`, `id.opensecrets`
and `id.wikidata` are optional; absence becomes `None`, while a supplied value
must have the source's expected type. Real
records are missing each of them: `id.icpsr` is absent on 252 current-era and
many historical records, `id.opensecrets` on the large majority of historical
records (its tracking starts around 1989), and a freshly seated House member
(`G000607`, current file) has no `id.wikidata` yet. These are real,
common absences, not malformed input.

`id.votesmart` is an integer in the upstream source and remains an optional
integer on `Legislator.votesmart`. `shape_member` publishes its decimal spelling
as `members.votesmart_id` (VARCHAR), or null when unstated. This extends the
existing crosswalk read; it does not fetch Vote Smart or acquire another
congressional dataset. See the upstream
[identifier dictionary](https://github.com/unitedstates/congress-legislators/blob/d5af3d2d2490f8c6532c9490b1f47a76cacca699/README.md#data-dictionary).

Vote Smart IDs do not create a single-value source lookup index. If the source
assigns one value to multiple Bioguides, each record keeps that value so a
downstream resolver can retain the candidates and test historical context.
String or Boolean source values refuse; the reader does not coerce them to
integers or invent IDs from names.

Historical identities stay in the same existing crosswalk read.
`members.other_names_json` preserves the source's `other_names` list in order,
including partial name attributes, explicit nulls, literal `start`/`end` strings,
and extension fields. An unchanged attribute is omitted from a patch rather
than filled in by this reader. `members.bioguide_previous_json` preserves
`id.bioguide_previous` in source order, including repeated values. No date is
invented for those identifiers. For both fields, an absent source field is SQL
NULL, an explicit source null is JSON text `null`, and an empty list is `[]`.
Wrong container or known-field types refuse the file; unrecognized date text
remains source evidence for a downstream resolver to decline.

The pinned [upstream dictionary](https://github.com/unitedstates/congress-legislators/blob/d5af3d2d2490f8c6532c9490b1f47a76cacca699/README.md)
defines previous Bioguide IDs as alternative IDs formerly assigned to the same
person, and historical names as partial changes with optional date bounds.
SpicyDocs retains those assertions without making a first-wins alias index or
assigning an effective period to an undated name. Exact historical resolution
belongs downstream and must account for collisions and the stated dates.

### The name parts the source states

`name.nickname`, `name.middle`, `name.suffix` and `name.official_full` are kept
as `Legislator.name_nickname`, `name_middle`, `name_suffix` and
`name_official_full` and published as the `members` columns of the same names,
the last four, in that order
([nickname](../decisions.md#members-carry-the-nickname-the-crosswalk-states),
[the other three](../decisions.md#members-carry-the-middle-name-suffix-and-official-full-name-the-crosswalk-states)).
Each is the source's statement and nothing else: nothing is split out of
`official_full`, assembled into it from the parts, or read from an
`other_names` patch or another source, and `name_first` and `name_last` are
left as stated beside them.

**NULL means the source states none, not that the person has none.** The
pinned [upstream dictionary](https://github.com/unitedstates/congress-legislators/blob/d5af3d2d2490f8c6532c9490b1f47a76cacca699/README.md#data-dictionary):

- puts the name a person is generally known by in `first`, and uses
  `nickname` for one "used as a common alternative to their first name";
- sets `first` to an initial "when legislators go by a first initial and
  middle name", and advises showing `middle` only then: `J.`, `French`, `Hill`
  is French Hill (`H001072`);
- states `suffix` "only if they use it in official contexts";
- states `official_full` as the House or Senate gives it, "present for those
  serving on 2012-10-30 and later", so a NULL there is mostly an earlier member.

**Shape rule.** An absent or null value is NULL; an empty value or any other
type refuses the file, as the reader's other optional strings do. A stated
string is never trimmed or split.

Measured on the JSON builds this reader fetches (current `ae8cb947…`, historical
`25187633…`; receipts `corpora/members-nickname-2026-10-05/` and
`corpora/members-names-2026-11-10/`):

| Field | Current (539) | Historical (12,231) |
| --- | --- | --- |
| `nickname` | 29 | 244 |
| `middle` | 293 | 8,475 |
| `suffix` | 21 | 436 |
| `official_full` | 538 | 602 |

- Every stated value is a single non-empty string with no surrounding space;
  none is null, empty or a list. `jq` gives the same counts, and outside
  `name` only two `other_names` patches hold any of these keys.
- 43 records give `first` as an initial alone. Every one states a middle name,
  14 an official full name and 5 a nickname. Three middle names are an initial
  too: `W.` for W. W. Dickerson (`D000310`, nickname `William Worth`), `T.` for
  J. T. Rutherford (`R000547`) and `L.` for H. L. Callahan (`C000052`).
- Seven nicknames hold a space, and four of those are an epithet rather than a
  first name: `of Carrollton` (`C000185`), `of Colchester` (`A000122`),
  `of Milton` (`A000123`), `of Ohio` (`B000339`). The others are
  `William Worth`, `Vinegar Bend` and `J. Gresham`. All are published as
  stated; a consumer that tries the nickname in place of the first name must
  expect them.

## This is a civil-society source, not a publisher

There is no version, edition, release date or "as of" field anywhere in
either file. The pin for a capture is therefore what was actually read: the
exact bytes, their SHA-256, and the observed time — never a publisher-stated
release, because none exists.

**Cadence check.** The JSON itself carries no date, so the only signal for
"has this changed, and when" is the GitHub repository's own commit history:
<https://github.com/unitedstates/congress-legislators/commits/main>. Diff a
newly captured SHA-256 against the previously pinned one; if it differs, the
commit history is where to read *why* — a member left office, an id was
corrected, a new Congress was seated — not the JSON, which states none of
that.

**What a changed SHA-256 between runs means, and what it does not.** A
changed digest means the file was re-published since the last capture. It
does **not** by itself mean any one record changed: re-parse both captures
with `parse_legislators` and diff the resulting `LegislatorsFile.records` (or
the relevant `by_bioguide` entries) to find what actually moved. Conversely,
a matching SHA-256 means nothing observable changed between the two
captures; it does not prove the upstream data was ever correct — this module
proves shape, not truth.

## Use the route

Install the `acquisition` extra. No key, no env variable.

```python
from spicy_docs.sources.legislators import LegislatorsAcquirer, LegislatorsBudget

budget = LegislatorsBudget(max_requests=2, max_bytes=4 * 1024**2, timeout_seconds=60, min_request_interval_seconds=1.0)
with LegislatorsAcquirer(budget=budget) as source:
    current = source.acquire_current()
    historical = source.acquire_historical()

warner = current.file.by_bioguide["W000805"]
print(warner.lis, warner.fec)  # S327 ('S6VA00093', 'P80003023')

graham = historical.file.by_lis["S293"]  # left office 2026-07-11; no longer in the current file
print(graham.bioguide, graham.terms[-1].end)
```

`acquire_current` additionally refuses a file whose `by_lis` is empty
(`LegislatorsSourceError`, "carries no id.lis entries"): roughly 100 sitting
senators always carry one, so a file with none is a bad file, not a fact
about Congress, and only this check would have caught it before a caller
found an empty crosswalk downstream.

Both routes are keyless, but GitHub Pages can still answer 401/403 (for
example when rate limited). There is no credential to reject, so that
refusal is recast as `LegislatorsRefusedError` — catchable as a
`LegislatorsSourceError` like every other refusal here — instead of escaping
as the shared client's `CredentialRefusedError`. The refusal body, when one
exists, is retained on `refused_response`.

`result.capture` carries the exact bytes, both URLs, status, observed time
and SHA-256 (`sha256:...`); retain `capture.body` as the pin. `result.file`
is a reading of those bytes, indexed by `by_bioguide`, `by_lis` and `by_fec`.

## Evidence

Reduced excerpts with per-record provenance:
[`tests/fixtures/legislators/README.md`](../../tests/fixtures/legislators/README.md).
Full-file bytes and digests are not retained in this repository; re-capture
live to re-measure. `tests/test_legislators.py` includes one
`@pytest.mark.integration` test that acquires both live files and asserts at
least the counts measured above.


## Change and check

Owner: [`legislators.py`](../../src/spicy_docs/sources/legislators.py).

```sh
uv run --frozen pytest -q tests/test_legislators.py
```

The `@pytest.mark.integration` test makes live requests and is excluded by
default (`-m 'not integration and not httpfs'`); run it explicitly with
`uv run --frozen pytest -q -m integration tests/test_legislators.py` before
trusting a re-pin.

## Preserve party changes within a term

`Term.party` remains the source's single term-level assertion.
`Term.party_affiliations` carries every nested `PartyAffiliation` in source
order, with literal start/end/party values and a complete `raw_json` object.
`party_affiliations_state` distinguishes unread, absent, null, empty and
populated lists. Date statuses report invalid spellings without rewriting them.
Raw JSON distinguishes absent fields from explicit nulls.

`shape_member_party_affiliation` projects an occurrence in
`member_party_affiliations`, keyed by member, input digest, term index and
nested index. Supply the parsed `LegislatorsFile.input_sha256` and capture
instant; `Legislator.source_record_index` supplies the JSON pointer root.
The native T000254 historical fixture retains both intervals across its 1964
party change and the separate term-level Republican value.

No dated party selection or fallback is performed. A consumer may explicitly
choose `start <= day < end` as its boundary policy; that makes the transition
date belong to the later interval, but the policy is not a new source fact.
Overlaps, gaps, missing ends and contradictory assertions remain visible.
A current roster cannot fill historical unknowns. Local source/projection tests
do not establish publication or a rebuilt member-vote-party dataset.
