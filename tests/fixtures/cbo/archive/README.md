# Common Crawl captures of CBO publication pages

Each file is one gzip WARC member exactly as Common Crawl serves it from
`https://data.commoncrawl.org/<WARC file>` with `Range: bytes=<offset>-<offset+length-1>`:
the archive's own bytes, retained as the original through spicy-regs `CaptureEvidence`
on 2026-10-30 (ticket ss-7ovu D12) and copied here from the raw store
(`~/Work/corpora/spicyregs/raw/objects/sha256/<sha256>`). Nothing was requested from cbo.gov.

| File | SHA-256 | Bytes | Crawl | Archive timestamp | WARC file | Offset | Length | Index answer SHA-256 | Shape |
|---|---|---|---|---|---|---|---|---|---|
| `cc-publication-62589.warc.gz` | `5c83f4b55c32d8eeab29e953ab11cae5a613dc2aa4b7b7868af96c6c5174f4ca` | 14511 | CC-MAIN-2026-43 | 20261017061902 | `crawl-data/CC-MAIN-2026-43/segments/1791170349334.63/warc/CC-MAIN-20261017050455-20261017080455-00849.warc.gz` | 620795108 | 14511 | `4447b0b6e1c9b3e2a90ff3ad309ab41e7ed443e11e95383e03a26c637a0ff340` | genuine page, no card (House suspension-calendar notice); archived header x-datadome: protected |
| `cc-publication-62720.warc.gz` | `8f8e11b7ab57fd4c8d06d045fadb90e047a101efb4b7b5b2ab92192bd55b9bd5` | 12341 | CC-MAIN-2026-43 | 20261017051839 | `crawl-data/CC-MAIN-2026-43/segments/1791170349334.63/warc/CC-MAIN-20261017050455-20261017080455-00576.warc.gz` | 593181977 | 12341 | `4447b0b6e1c9b3e2a90ff3ad309ab41e7ed443e11e95383e03a26c637a0ff340` | tagged card (data-cbo-*), '*' and 'not estimated' cells, mandate 'Yes, Cannot Determine Costs' |
| `cc-publication-61780.warc.gz` | `0408a0c6c14112a678862462cce0bb3e0c36c69d4142ec3ad1a8cf20b6e6931e` | 11576 | CC-MAIN-2025-43 | 20251017173303 | `crawl-data/CC-MAIN-2025-43/segments/1759648665632.70/warc/CC-MAIN-20251017160008-20251017190008-00971.warc.gz` | 672984072 | 11576 | `88b0dffd2dcbfa1e64823437461b3aa0b83aaf0148d43fe5c91fcf95bd81a00a` | untagged card whose article carries no cbo-data-region |
| `cc-publication-62049.warc.gz` | `1688d5b7171b233796f62cfe9af7cb795bededf26f2163984edece6d57d05960` | 13840 | CC-MAIN-2026-30 | 20260713005230 | `crawl-data/CC-MAIN-2026-30/segments/1783663951629.4/warc/CC-MAIN-20260712232836-20260713022836-00920.warc.gz` | 583607856 | 13840 | `a52241640aa596f96a5e6569898293f252ddf6adbb59f4705ed70c684fc725f7` | untagged card with an 'At a Glance' h2 and prose tr.footer rows; negative outlays |
| `cc-publication-62545.warc.gz` | `664cbc5c45fcc098f438c65d5b7eb6fbc21c16567a7cb0fb2de530939f5f5cc9` | 14126 | CC-MAIN-2026-30 | 20260712212234 | `crawl-data/CC-MAIN-2026-30/segments/1783663951621.75/warc/CC-MAIN-20260712202419-20260712232419-00721.warc.gz` | 593523496 | 14126 | `a52241640aa596f96a5e6569898293f252ddf6adbb59f4705ed70c684fc725f7` | tagged card with the at-a-glance-heading caption; mandates 'Excluded from UMRA' |

The 62589 and 62720 members are byte-identical to the planner's 2026-10-30 probe
fetches of the same coordinates (SHA-256 `5c83f4b5…` and `8f8e11b7…`), so the archive
served the same bytes twice.

The November 13 full-population run adds exact WARC controls 61241 and 61486
(printed billions and exact conversion to millions), 61372 (an empty visual
separator with an explicit unreviewed-appropriation note), 62376 (a plain-text
footnote marker on its appropriation label), and 62413 (named committee
components and CBO's stated total). `observed-20261113.json` pins originals,
archive coordinates and the pre-repair refusal outcomes. Rendered original
reviews and corrections are in the workspace lane's `visual-review.md`.
