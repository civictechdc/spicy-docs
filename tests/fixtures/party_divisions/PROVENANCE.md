# Party-division and session-date fixtures

Whole pages, gzip-compressed (`gzip -9 -n`), each fetched once with a keyless GET on 2026-10-31 for
`spicy_docs.sources.congress.party_divisions` (spicy-stack ticket ss-e9qj). sha256 of the decompressed bytes:

| Fixture | Source | Bytes | sha256 |
| --- | --- | --- | --- |
| `house-session-dates-2026-10-31.html.gz` | https://history.house.gov/Institution/Session-Dates/All/ | 236,089 | `689af438f1fc8a894aeb1b89e09a1b7e6928d3643a8a90c08d0ac0bacbaba86b` |
| `house-party-divisions-2026-10-31.html.gz` | https://history.house.gov/Institution/Party-Divisions/Party-Divisions/ | 95,319 | `1fa14b37c88c873870670f8998be0ab5b970bc685fa962abccbba506e015a25f` |
| `senate-party-division-2026-10-31.html.gz` | https://www.senate.gov/about/parties-leadership/party-division.htm | 701,400 | `2be84a8b5cc5c71ba08ee3bf499712e6b5131a9ef8a215ac83c9c3b5625cf9f0` |

`https://www.senate.gov/history/partydiv.htm` answers a meta refresh to the Senate URL above, and
`https://www.senate.gov/legislative/DatesofSessionsofCongress.htm` answered 403 (the Senate bot wall), so the
Senate's session dates come from its party-division page's session headers. The visual review is in
`docs/sources/party-divisions.md`.
