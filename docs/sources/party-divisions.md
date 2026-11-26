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
  row sets `majority_basis = "house-seats-plurality"` and `majority_party = None` while retaining seat counts and
  total seats: the 18th, 31st, 34th, 36th, 38th, 46th and 65th Congresses. The 65th is the known case where the
  largest plurality alone misleads: Democrats organized it with 214 seats to the Republicans' 215. Because the
  page names no organizing caucus for these seven, the reader does not invent one.
- **Historical unstated adjournment dates are distinct from open sessions.** Both chambers leave the active
  session (`119th`, session `2`) open (`adjourned = None`, `adjournment_status = "open"`, marked `---` on the
  Senate page and blank on the House page). Three 18th-century Senate sessions print only an opening date with
  no dash or adjournment date (`2nd executive`, `3rd executive`, `5th special`): they stay `adjourned = None`
  with `adjournment_status = "unstated"`.
- **Cross-page session-date mismatches keep both printed dates and explicit reasons.** `reconcile_sessions`
  pairs House and Senate sessions and resolves the three start-date disagreements while preserving `house_*` and
  `senate_*` originals and `correction_reason`:
  - `57th, 1st`: House `1901-12-02` (first Monday in December under pre-20th-Amendment Art. I Sec. 4) corrects
    Senate `1901-12-01` (Sunday).
  - `68th, 2nd`: House `1924-12-01` to `1925-03-04` corrects Senate's mistyped `12/1/1922–3/3/1923` (two years
    before the 68th term `1923-03-04` to `1925-03-03`). Passing `house_sessions` to `party_control` also
    reconciles the 68th Senate row's `effective_from` while retaining `printed_effective_from`.
  - `71st, 1st`: House `1st` (`1929-04-15` to `1929-11-22`) pairs with Senate `1st (E)` (`4/15/1929–11/22/1929`),
    while Senate's `1st` (`3/4/1929–3/5/1929`) is kept separately as `1 (senate-special)` with its printed label.
  - Pre-1935 March 3 vs March 4 term ends (`pre-1935-march-boundary`), Senate adjournment year typos (`74/2`, `97/2`),
    and chamber-specific adjournments (`103/2`, `110/1`, `111/1`, `113/2`) retain both printed dates and reasons.
- **A Senate date cell can state more than one date.** `12/14/1819; 12/22/1819` (two seatings) and spans like
  `6/23/1868–7/25/1868` show their changes together; the row holds from the last date. `--` or a blank cell
  opens the session. The cell is kept verbatim in `effective_stated`.
- **Rows that repeat a division are not changes.** Consecutive Senate rows with the same counts merge, so a
  session opening with no change adds no row.
- **Effective dates are closed day intervals.** Within a Congress and chamber a row's `effective_to` is the day
  before the next row's `effective_from` (the 117th Senate's Republican row ends 1/19/2021, the Democratic one
  starts 1/20/2021), so every day has exactly one row; the last row ends on the term's printed last day, `None`
  for the current Congress. Across Congresses the printed terms decide: since 1935 a term ends at noon on the
  day the next begins, so January 3 belongs to both Congresses' rows. Open: three Senate mid-session change cells
  print a date before their own Congress began, apparently a mistyped year without a House-session counterpart
  (`1/20/1865` in the 39th, `3/15/1907` in the 61st, and `6/15/1959` in the 87th). They are read as printed, so
  each sorts first in its Congress and its row overlaps the previous Congress; no correction is made without an
  authoritative date.
- **Blank stays blank.** The Senate page leaves the vacancy cell of the 118th Congress's 1/3/2024 row empty;
  `vacancies` is `None` there, not a computed 0.

## Visual review (2026-10-31; House session dates rendered 2026-11-26)

Originals: the three fixtures in `tests/fixtures/party_divisions/` (sha256 of each in `PROVENANCE.md`), rendered
with headless Chrome from the retained bytes. Reviewed against the parsed records:

- Senate, page top (Congresses 1-17 summary rows) and the 117th-118th Congress fold (rendered on its own
  without the page's collapsing script): every session header, count and footnote matched the parse,
  including the 117th split at 1/20/2021, the blank 1/3/2024 vacancy cell and the 5/31/2024 Manchin row.
- Senate, 16th Congress fold: `12/14/1819; 12/22/1819` (Alabama's two senators, footnote 1) and the dated
  rows 11/13/1820 and 1/20/1821 matched.
- House party divisions, 31st-75th Congress band: era header rows (Democrats/Oppositions for the 34th,
  Democrats/Republicans after), the 40th's `226¹` seat total and the 72nd's footnote 2 matched.
- House session dates (`house-session-dates-2026-10-31.html.gz`, rendered 2026-11-26 with headless Chrome
  across the top rows 1st-9th Congresses, middle rows 57th/58th/68th/69th/71st, and tail rows 116th-119th):
  every rendered cell matched `parse_house_session_dates`, including 1st Congress sessions 1-3 (`Mar. 4, 1789`
  to `Mar. 3, 1791`), the unspaced `Nov.17, 1800` opening in 6th/2 (`Mar. 3, 1801`), 57th/1 (`Dec. 2, 1901` to
  `Jul. 1, 1902`), 68th/2 (`Dec. 1, 1924` to `Mar. 4, 1925`), 71st/1 (`Apr. 15, 1929` to `Nov. 22, 1929`), and
  119th/2 (`Jan. 3, 2026` with blank adjournment date and day counts, yielding `adjourned = None` and
  `adjournment_status = "open"`).
- Findings, each with its handling: the Senate header "Pro-Admi" (2nd Congress, 1st session) and a singular
  "Republican" header are the publisher's spellings of their era's party; `SenatePeriod` keeps them and
  `PartyControl` uses "Pro-Admin" / "Republicans" (`_PARTY_SPELLINGS`). The House session page's link title
  for the 118th reads "(2021–2023)"; the cell text and dates are right and only the Congress number is read.
  The seven plurality House Congresses above are an unresolved issue, not a correction.

Limits: one capture of each page; the Senate review covered three of 119 Congress folds and the page top,
the House divisions review one band of the divisions table, and the House session-dates rendered review
covered the sampled early, reconciled-mismatch, and current Congress bands above rather than every row
of all 119 Congresses.
