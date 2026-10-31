# Read session dates and chamber party control from the House and Senate history pages

`congress_sessions` (spicy-stack ss-e9qj) needs each Congress's sessions and which caucus held each chamber,
with a row for every change. Congress.gov states session dates but not party control, and neither RefSpec nor
any other reader here held either. The owner chose the official history pages (2026-10-31): majority means the
majority caucus, independents included, recorded as one row per change with effective dates.

| Page | Read by | States |
| --- | --- | --- |
| [House: List of all Sessions](https://history.house.gov/Institution/Session-Dates/All/) | `parse_house_session_dates` | House sessions: beginning and adjournment dates, calendar and legislative days |
| [House: Party Divisions](https://history.house.gov/Institution/Party-Divisions/Party-Divisions/) | `parse_house_party_divisions` | Seats per party *as of the initial election results*, one row per Congress |
| [Senate: Party Division](https://www.senate.gov/about/parties-leadership/party-division.htm) | `parse_senate_party_division`, `senate_sessions` | Per Congress its term and majority; per session the division and a dated row per change |

`party_control(house, senate)` assembles one `PartyControl` row per chamber per change. All three pages are
keyless; `PartyDivisionAcquirer` captures each with one request and parses it before returning the capture.
A 401/403 (the Senate host's bot wall) raises `PartyDivisionRefusedError`.

## Rules the pages force

- **The Senate names its majority by order.** Each session table lists the majority caucus first. That is how
  the page states organizing control when it differs from seat counts: Republicans first in the 83rd Congress
  after July 1953 with 46 seats to 47, Democrats first from 1/20/2021 with 48 to 50 and both independents
  caucusing with them (footnote 2 of the 117th). `majority_basis = "senate-listed-first"`.
- **The House states seats, not caucuses.** Its rows are start-of-Congress counts, so a House row runs for the
  whole term (term dates from the Senate page, which both chambers share). The majority is the larger named
  party (`house-seats-as-elected`), except where the page's own footnote says another party organized the House
  (the 72nd Congress, `house-footnote-organized`). Where the larger party held no more than half the seats the
  row says `house-seats-plurality`: the 18th, 31st, 34th, 36th, 38th, 46th and 65th Congresses. The 65th is
  the known case where the page alone misleads: Democrats organized it with 214 seats to the Republicans' 215.
  The page names no organizing caucus for these seven, so the reader does not invent one; this is open.
- **A Senate date cell can state more than one date.** `12/14/1819; 12/22/1819` (two seatings) and spans like
  `6/23/1868–7/25/1868` show their changes together; the row holds from the last date. `--` or a blank cell
  opens the session. The cell is kept verbatim in `effective_stated`.
- **Rows that repeat a division are not changes.** Consecutive Senate rows with the same counts merge, so a
  session opening with no change adds no row.
- **Effective dates are closed day intervals.** Within a Congress and chamber a row's `effective_to` is the day
  before the next row's `effective_from` (the 117th Senate's Republican row ends 1/19/2021, the Democratic one
  starts 1/20/2021), so every day has exactly one row; the last row ends on the term's printed last day, `None`
  for the current Congress. Across Congresses the printed terms decide: since 1935 a term ends at noon on the
  day the next begins, so January 3 belongs to both Congresses' rows. Open: four Senate cells print a date
  before their own Congress began, apparently a mistyped year (`1/20/1865` in the 39th, `3/15/1907` in the
  61st, `6/15/1959` in the 87th, and the 68th's 2nd session opening 12/1/1922). They are read as printed, so
  each sorts first in its Congress and its row overlaps the previous Congress; no correction is made without
  an authoritative date.
- **Blank stays blank.** The Senate page leaves the vacancy cell of the 118th Congress's 1/3/2024 row empty;
  `vacancies` is `None` there, not a computed 0.

## Visual review (2026-10-31)

Originals: the three fixtures in `tests/fixtures/party_divisions/` (sha256 of each in `PROVENANCE.md`), rendered
with headless Chrome from the retained bytes. Reviewed against the parsed records:

- Senate, page top (Congresses 1-17 summary rows) and the 117th-118th Congress fold (rendered on its own
  without the page's collapsing script): every session header, count and footnote matched the parse,
  including the 117th split at 1/20/2021, the blank 1/3/2024 vacancy cell and the 5/31/2024 Manchin row.
- Senate, 16th Congress fold: `12/14/1819; 12/22/1819` (Alabama's two senators, footnote 1) and the dated
  rows 11/13/1820 and 1/20/1821 matched.
- House party divisions, 31st-75th Congress band: era header rows (Democrats/Oppositions for the 34th,
  Democrats/Republicans after), the 40th's `226¹` seat total and the 72nd's footnote 2 matched.
- Findings, each with its handling: the Senate header "Pro-Admi" (2nd Congress, 1st session) and a singular
  "Republican" header are the publisher's spellings of their era's party; `SenatePeriod` keeps them and
  `PartyControl` uses "Pro-Admin" / "Republicans" (`_PARTY_SPELLINGS`). The House session page's link title
  for the 118th reads "(2021–2023)"; the cell text and dates are right and only the Congress number is read.
  The seven plurality House Congresses above are an unresolved issue, not a correction.

Limits: one capture of each page; the Senate review covered three of 119 Congress folds and the page top,
the House review one band of the divisions table; the session-dates page was checked through the parsed
first, last and `Nov.17, 1800` rows, not a rendered image.
