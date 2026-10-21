# Federal Register document records (source schemas 1.2 and 1.3)

Exact complete responses from the keyless Federal Register API, captured
2026-10-03 with a plain client. Each request asks for exactly the 28 fields the
reader requested under schema 1.2, sorted. Those original bytes remain unchanged.

| File | Request under `https://www.federalregister.gov/api/v1` | Captured (UTC) | Bytes | SHA-256 |
| --- | --- | --- | ---: | --- |
| `fr-shapes-2026-10-03.json` | `/documents/2026-19936,2026-17779,2026-19200,2026-12696.json` | 2026-10-03T18:22:23Z | 9825 | `e17334aad9563ba1feb826eeddc2a15dbb915b3484f8b61f5fee07faa509caba` |
| `fr-significant-2026-10-03.json` | `/documents.json?per_page=3&order=newest&conditions[significant]=1`, published 2026-09-01 to 2026-09-30 (first page of 7) | 2026-10-03T18:22:25Z | 12648 | `478b34c3bea65e8bb913767473b0d711be0d39d401df29cc3a1b7c8e95ba186e` |
| `fr-correction-links-2026-10-03.json` | `/documents/C1-2012-1234,2012-1234,2012-2931.json` | 2026-10-03T18:23:16Z | 6845 | `1ccee8090bc45230dbcfb874c0cfa6ae256352afa40e1b877c1d6836e3bde643` |

What each record is here for:

- `regulations_dot_gov_info` in each shape the Register states: `{}` (2026-19936,
  never checked), the check instant alone (2026-17779, checked and nothing
  found), a document and a count but no docket (2026-19200,
  FERC-2026-5579-0001), and the full object (2026-12696 → FNA-2026-0034, 41
  comments; the significant rules add `regulatory_plan`). C1-2012-1234 states a
  docket but no document.
- `significant` `true` (the three September 2026 rules), `false` (2012-1234)
  and null (2026-12696, a proposed rule).
- `action` on a rule and on its agency correction (2026-19946, "Final rule;
  correction.", which carries no `correction_of`), and null on the Register's own
  editorial correction C1-2012-1234, whose `correction_of` names 2012-1234, whose
  `corrections` names it back.

The API's own field list is the retained OpenAPI document
`../federal_register_reference/fr-api-documentation-2026-08-15.json`; its
`DocumentField` list was the same 56 names on 2026-10-03 (`/api/v1/documentation.json`,
230,355 bytes, SHA-256 `1f5f7f21268685cb33fb1767b9d192fc95bff9fcfb9da16c6f3ad0ba651868b0`;
only its agency and topic lists had changed). The HTML page
`/developers/documentation/api/v1` answered a plain client with a redirect to an
access challenge (`unblock.federalregister.gov`), which was not worked around.

## Executive-order observations, 2026-10-20

Exact original keyless API responses retained by bounded GET, without following
the returned page cursor. Full commands, URLs, response headers and timestamps
are retained under
`corpora/supply-2026-09-02/receipts/executive-orders-source-20261020/`.

| File | Request and observation | SHA-256 |
| --- | --- | --- |
| `fr-eo-history-2026-10-20.json` | `/documents/2017-02281,2021-01924,2025-01901.json`; identity, dates, type/subtype, EO number, president and both notes selected; 5786 bytes at 11:24:00Z | `8194cb920755dda41dfe3212420b2cae9c66f51435f8fed09742b46f8f0c3a84` |
| `fr-eo-empty-2026-10-20.json` | Publication day 2025-01-01, `PRESDOCU` + `executive_order`, current fields; count zero with other inventory fields omitted; 159 bytes at 11:32:57Z | `a919bdbcb88df41a2262d0cdaad60b206458c0100fafe69cbb150cb271af07c1` |
| `fr-eo-cursor-2026-10-20.json` | Publication year 2025, same filters/fields, `per_page=1`; publisher returned a bounded first page and declared count 239; 34016 bytes at 11:32:57Z | `cbde8a6d62bdedbb6bdbb63fdb3f4ee23a2999612d513a18371134572b8985bc` |

EO 14003's source text includes `EO EO 13836` and CRLF before `Revoked by`.
EO 14148's history includes a later 2026 notice. Preserve these literal
observations; do not infer current legal effect. The first-page count is not a
complete year acquisition or a stable-crawl claim.
