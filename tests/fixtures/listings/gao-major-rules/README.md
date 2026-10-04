# GAO Congressional Review Act "Reports on Major Rules" fixtures

Captured 2026-09-29 (one page on 2026-10-04) through Zyte (`httpResponseBody`, the publisher's own bytes)
because `www.gao.gov` refuses plain clients. These U.S. government pages are
public domain. Every file is the complete, unchanged response body, so the
parser meets the whole page, including the navigation, the search form and the
footer. Offline tests establish behavior for these shapes; they do not
establish coverage or continuing live availability.

| Fixture | Request | Captured | Bytes | SHA-256 | Zyte request id |
| --- | --- | --- | --- | --- | --- |
| `page-0.html` | [/legal/congressional-review-act/reports-on-major-rules](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules) | 2026-09-29T03:12:47Z | 85,508 | `d8e094b6c6f9ddd197352bc640fbb219d0f4b3fb82e8b515a20a996422ac4e8f` | `4c31aa85057b3c8048b40b1cc5712969` |
| `page-1.html` | [/legal/congressional-review-act/reports-on-major-rules?page=%2C1](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules?page=%2C1) | 2026-09-29T03:14:26Z | 85,996 | `c104d6dd76ea8705eaa4d0bb4bbc85c0dc4ded020209591d9e5d183fc325c60a` | `d8392aeb99d8b8a1fcdfb33c283f8140` |
| `page-276.html` | [/legal/congressional-review-act/reports-on-major-rules?page=%2C276](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules?page=%2C276) | 2026-09-29T03:14:47Z | 85,881 | `8ab0bd0ce7314f6a5aa29d7d5ead847096aa6d99b301343ae69a12ab2e710ec7` | `32e527074384e487404d5cabf2830185` |
| `page-362.html` | [/legal/congressional-review-act/reports-on-major-rules?page=%2C362](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules?page=%2C362) | 2026-09-29T03:16:03Z | 85,439 | `2c64f55fb9c307c8411a86d39fa01810524d44f6a79bc547e07a89f70bbc662f` | `0684b2bf33c5ce6e0143f94883e39616` |
| `page-363.html` | [/legal/congressional-review-act/reports-on-major-rules?page=%2C363](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules?page=%2C363) | 2026-09-29T03:17:06Z | 85,549 | `c96e9a05d4fbea2b88622bc45f811609e5450e600867b2e2b3cb91cc0d981f5d` | `cfdb666e26e45e4c1217759ed53ac9e4` |
| `page-364.html` | [/legal/congressional-review-act/reports-on-major-rules?page=%2C364](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules?page=%2C364) | 2026-09-29T03:16:46Z | 83,932 | `c331193447f1a6766c6414323e548a35c68d56ef7abffca84ab4573f78b08f51` | `aa86326f6180cc67598462fc7ccd0f14` |
| `page-440.html` | [/legal/congressional-review-act/reports-on-major-rules?page=%2C440](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules?page=%2C440) | 2026-09-29T03:15:07Z | 77,804 | `1d58f182a882c5594dfcca7fb8a14df5b3f82728911657c7ab396c4077656124` | `9c3b6e78a2296b06acb2c277cb1d0e5d` |
| `page-0-2026-10-04.html` | [/legal/congressional-review-act/reports-on-major-rules](https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules) | 2026-10-04T20:03:06Z | 85,518 | `1be1e9226facc0eda7ffc096a7c2a5f1cba6c4207ae23ffc0f916764ccec29bf` | `e10c712f4070436220939454a9b694b8` |

`page-0.html` and `page-1.html` are the listing's first two pages: six
B-numbered reports each, a "Load More" link to the next page, and on page 1
B-338665 with GAO's issue date "Aug 26, 2027" as GAO printed it.
`page-276.html` is where 2009 gives way to 2008 (GAO-09-287R, then GAO-09-269R);
its GAO-09-313R and GAO-09-290R headings are ones the Month in Review cuts.
`page-362.html` to `page-364.html` are the listing's last three pages: the last
GAO-01- reports (November 2000), B-286338 (a 2000 legal opinion), audit-review
letters numbered AIMD- and GGD-, and OGC-99-12, the one 1998 major-rule report
the listing holds; `page-364.html` has five teasers and no "Load More".
`page-440.html` is a page past the end: status 200, no view at all.
`page-0-2026-10-04.html` is page 0 again, from the walk of 2026-10-04: GAO's
theme now prints the node wrapping the view as an `article`, where 2026-09-29
printed a `div`; the reader's first version refused it as a teaser outside the
view (the walk's first receipt, `walk-2026-10-04/receipts.jsonl`).

The walk tests serve pages 362-364 as a whole three-page listing, pages 0-2.
Only what names the page index changes: the search form's `action` and the
"Load More" link, which the test helper rewrites; every teaser is as captured.

The request ledger, `robots.txt` reading and the other probes of that day are
in `corpora/fork-execution-2026-09-21/gao-cra-major-rules/` (`EXPLORE.md`,
`explore/requests.jsonl`, `explore/raw/`).
