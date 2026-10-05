# GAO report front matter (cut)

Page texts of GAO report PDFs, fetched keyless from `files.gao.gov` on 2026-10-05 with this repository's
`GaoReportFileAcquirer`, at most one request in 1.2 seconds (`~/Work/corpora/gao-requesters-2026-10-05/`:
`fetch.py`, one row per request in `requests.jsonl`, the bytes at `pdfs/<id>.pdf`). These U.S. government reports
are public domain. Each `.json` fixture keeps, for the pages listed, the string the PDF's own text layer gives for
that page (`extraction.api.NativeText`, pymupdf 1.28.2), unchanged, with the PDF's URL, SHA-256, size, page
count and fetch time. A page not listed is left out, and the tests read it as empty. The cutter is the corpus's
`cut_fixtures.py`; it writes a fixture only where the reader reads the kept pages as it reads the whole PDF, so a
cut hides nothing the reader reads. Each expected value in `tests/test_gao_report_requesters.py` was read by hand
from the page text.

`gao-26-108544.pdf` is the publisher's PDF unchanged: fetched from
<https://files.gao.gov/assets/gao-26-108544.pdf> on 2026-10-05T04:01:18Z, 130763 bytes, SHA-256
`03a0cee7e2f7977734bacba003c1b324d627598b175a972ddef3b4b561e2060c`. It is here so one test reads bytes, not
page text.

| Fixture | PDF | SHA-256 of the PDF | Fetched | PDF bytes | PDF pages | Pages kept | Fixture bytes | Here for |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | --- |
| `gao-15-74.json` | <https://files.gao.gov/assets/gao-15-74.pdf> | `1903aea1f92b11a15b463786281d32d048409dd4fc5c9796751e2de9b5a66676` | 2026-10-05T04:01:37+00:00 | 3751460 | 79 | 1, 6 | 2974 | a cover's statement and a letter's head naming one member |
| `gao-16-313.json` | <https://files.gao.gov/assets/gao-16-313.pdf> | `95db52ecdd099b200778fece0c19918d86f42b37a46657dff9f9ea33df4d0121` | 2026-10-05T04:01:16+00:00 | 1334214 | 40 | 1, 5 | 2685 | two members sharing a subcommittee's and its committee's lines; a cover without `Report to` |
| `gao-23-106042.json` | <https://files.gao.gov/assets/gao-23-106042.pdf> | `e5500e272478f21fa3f41bfeee579976fa191caabfedad51c1aca32e1d2514f2` | 2026-10-05T04:01:20+00:00 | 266652 | 12 | 1, 5 | 4974 | a letter to `Congressional Committees` and its `List of Committees` |
| `gao-26-107779.json` | <https://files.gao.gov/assets/gao-26-107779.pdf> | `0ad026081f9b9156a7ab19d16d331a86bc37868f4798e002956ee7c5c8ddb829` | 2026-10-05T04:07:49+00:00 | 351409 | 13 | 1, 10, 11 | 9928 | the 2023 design: no letter head, blocks where the letter ends, margin headings before the page turn; `Congressional Addressees` |
| `gao-15-332t.json` | <https://files.gao.gov/assets/gao-15-332t.pdf> | `af303b9ea947131957123b08eebeddde64c2f470e02971b5d31371bd1fabf9a4` | 2026-10-05T04:02:19+00:00 | 226474 | 15 | 1 | 768 | a testimony's cover |
| `gao-17-313sp.json` | <https://files.gao.gov/assets/gao-17-313sp.pdf> | `5afc3e8a6083b542b76ccbad7ff94862b7b8a2489faddbde5a54ae569ea402b1` | 2026-10-05T04:02:40+00:00 | 1495040 | 152 | 1 | 494 | `By the Comptroller General of the` / `United States` |
| `gao-20-287pr.json` | <https://files.gao.gov/assets/gao-20-287pr.pdf> | `74b02cb54d3ea66a3a5f3aec7a2bef5d893d250468f5bea140ee79e0b073cc88` | 2026-10-05T04:07:23+00:00 | 363518 | 17 | 1 | 3166 | the Comptroller General's letterhead, addressed to an agency's head; a `PR` number is no letter's `R` |
| `gao-15-601r.json` | <https://files.gao.gov/assets/gao-15-601r.pdf> | `a49f4060341065e2c2ff12be47fbb14469b1795cdec6a6c92b677cba3d4ad29c` | 2026-10-05T04:02:31+00:00 | 338589 | 35 | 1 | 3321 | an R-numbered letter to a member |
| `gao-20-447r.json` | <https://files.gao.gov/assets/gao-20-447r.pdf> | `0fd186669b32466f3113d0cc5ece696c95c221fe23655ac1cf48ed3ead322f51` | 2026-10-05T04:02:35+00:00 | 2268479 | 49 | 1 | 3808 | a role printed after the name's comma: `The Honorable Brian Schatz, Ranking Member` |
| `gao-15-341r.json` | <https://files.gao.gov/assets/gao-15-341r.pdf> | `5ee59f97047d146f505f382894d7455f38d8e3c241f711a5953de5d7ecb51484` | 2026-10-05T04:07:08+00:00 | 8203429 | 280 | 1 | 3693 | an R-numbered letter to the President, the President of the Senate and the Speaker |
| `gao-19-113.json` | <https://files.gao.gov/assets/gao-19-113.pdf> | `f8cf797bf99f29ff06eeda0f510a72038996fc027d1298bedc0deda327765a71` | 2026-10-05T04:05:50+00:00 | 7717054 | 40 | 1, 5 | 3403 | `Report to the Secretary of the Treasury`: refused |
| `gao-21-336.json` | <https://files.gao.gov/assets/gao-21-336.pdf> | `b6db41cbc3b6119f0b87a3f84a37ed1949fbdfad2fb1055bbc5a71fa94fa8466` | 2026-10-05T04:05:52+00:00 | 3755557 | 56 | 1, 2 | 5180 | the file at gao-21-336's asset path is GAO-21-322: refused |
| `gao-26-109300.json` | <https://files.gao.gov/assets/gao-26-109300.pdf> | `9dca35d37774ed375e104ff92d66eab73cf2335988dd267e049a6682d53f0f1e` | 2026-10-05T04:08:16+00:00 | 459072 | 3 | 1, 2 | 9450 | a two-page Snapshot, whole: no addressee, refused |
| `gao-26-109183.json` | <https://files.gao.gov/assets/gao-26-109183.pdf> | `9f5f734c1f2119175361068ec07116da38e8cae1d5e3f7159b2715221dfa4687` | 2026-10-05T04:09:07+00:00 | 370589 | 10 | 1, 8, 9 | 10761 | a block the page turn splits: `unread` |
| `gao-18-472.json` | <https://files.gao.gov/assets/gao-18-472.pdf> | `de47eaf1ec523cbffbf1140ee12a5dba53c9da6024693e7c3935cd77e1647afa` | 2026-10-05T04:07:42+00:00 | 12524966 | 142 | 1, 9, 72, 73, 74, 75 | 6301 | a list cut by `Resident Commissioner ...`, a line without `The Honorable`: `unread` |
| `gao-20-16.json` | <https://files.gao.gov/assets/gao-20-16.pdf> | `ce94910f075eeb7f92e3381f7935d07ec521d9c925482aa16ea6e6ca59b17be7` | 2026-10-05T04:02:00+00:00 | 2295551 | 42 | 1, 5 | 3383 | a letter head with no addressee block: the cover's committee |
| `gao-21-223r.json` | <https://files.gao.gov/assets/gao-21-223r.pdf> | `9e3ce8945c40465d8ceab0f802149b0ad59a59309a48ef9d1e063d2dd3f81b17` | 2026-10-05T04:07:20+00:00 | 344249 | 12 | 1 | 2522 | seats not yet filled: `Chair` / `Ranking Member` with no names |
| `gao-21-78.json` | <https://files.gao.gov/assets/gao-21-78.pdf> | `dfcca04793360665a81caab4fc71efc3fca4fb055e351037be12b4e62970895c` | 2026-10-05T04:05:40+00:00 | 4890742 | 76 | 1, 6 | 2509 | `Energy and Commerce Committee`, the name before the word |
| `gao-24-107254.json` | <https://files.gao.gov/assets/gao-24-107254.pdf> | `71c39c5f34a878ceef266367596563f2681286c68be6dc4127faee9f15022040` | 2026-10-05T04:04:02+00:00 | 265013 | 10 | 1 | 2949 | the Senate's leaders: `President Pro Tempore of the Senate`, `Majority Leader`, `Minority Leader` |
| `gao-18-371sp.json` | <https://files.gao.gov/assets/gao-18-371sp.pdf> | `e7ad995ff2aab48653fac74b300e0b611dc17870690c9463759e164288361a89` | 2026-10-05T04:07:52+00:00 | 4363633 | 120 | 1, 2, 26, 27 | 4504 | a wrapped committee whose last word shares the chamber's line; `Ranking Minority Member` |
| `gao-20-534.json` | <https://files.gao.gov/assets/gao-20-534.pdf> | `203cbb99fbd70f06a0ff90079315803f7c97d204bca5ddcab751a40f4a48e769` | 2026-10-05T04:06:13+00:00 | 1753786 | 44 | 1, 5, 29, 30 | 4393 | a list headed `Congressional Committees`; `Related Agencies Committee on Appropriations` on one line |
| `gao-21-90.json` | <https://files.gao.gov/assets/gao-21-90.pdf> | `53f0c194e8ac3e6cd01fcd50a7f0ffd436501add1a7d936d95ab570d35b31d3b` | 2026-10-05T04:04:40+00:00 | 8357923 | 80 | 1, 6 | 3348 | `Special Committee on Aging`, one body |
| `gao-26-109087.json` | <https://files.gao.gov/assets/gao-26-109087.pdf> | `d59cabd9ac0c77137c0cc392a3ffcfae2d349146f90f7eaea55bca5d2aa53039` | 2026-10-05T04:08:42+00:00 | 790697 | 30 | 1, 5, 26, 27, 28 | 9523 | a member and the chamber on one line, one of them wrapped |
| `gao-22-103815.json` | <https://files.gao.gov/assets/gao-22-103815.pdf> | `aeb29f61c31cfe01f393b273eefd4aff52e727e58336e703ddf3334494eb34bd` | 2026-10-05T04:05:02+00:00 | 941047 | 31 | 1, 5 | 3185 | a cover naming a committee and its subcommittee in that order; the package's `Subcommittee on Social Security (House)` |
