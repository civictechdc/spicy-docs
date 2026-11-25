# Read RegInfo.gov OIRA EO 12866 bulk XML

`spicy_docs.sources.oira` reads OIRA's Executive Order 12866 regulatory review
and meeting-log bulk XML exports from `www.reginfo.gov`, keyed by RIN. No API
key is required, and offline replay or injected `fetch_bytes` calls require no
optional `acquisition` dependencies.

## Source files

`list_report_files()` discovers available XML exports from RegInfo.gov's
`XMLReportList` page (`https://www.reginfo.gov/public/do/XMLReportList`) and
downloads each export from `XMLViewFileAction?f={file_name}`:

| Export pattern | Root element | Record element | Purpose |
| --- | --- | --- | --- |
| `AGY_AGENCY_LIST.xml` | `<OIRA_DATA>` | `<AGENCY>` | Maps numeric agency codes to acronym and name (`AgencyMap`). |
| `EO_RULE_COMPLETED_{YYYY}.xml` | `<OIRA_DATA>` | `<REGACT>` | Concluded EO 12866 reviews for calendar year `YYYY` (from 1981 onward). |
| `EO_RULE_COMPLETED_YTD.xml` | `<OIRA_DATA>` | `<REGACT>` | Reviews concluded in the current calendar year. |
| `EO_RULES_UNDER_REVIEW.xml` | `<OIRA_DATA>` | `<REGACT>` | Reviews currently pending at OIRA (`review_status="under_review"`). |
| `EO_12866_Meeting_Data_*.xml` | `<RESULTS>` | `<ROW>` | EO 12866 outside-party meeting logs (`Cp1252` encoded). |

`EO_RULE_COMPLETED_30_DAYS.xml` is skipped explicitly because it is a rolling
subset of `EO_RULE_COMPLETED_YTD.xml`.

## Usage

Live capture with `on_capture` archiving and provenance propagation:

```python
from spicy_docs.sources.oira import OiraCapturedFile, OiraMeetingsReader, OiraReviewsReader

captured: list[OiraCapturedFile] = []

reviews_reader = OiraReviewsReader(on_capture=captured.append)
reviews = list(reviews_reader.iter_records())

meetings_reader = OiraMeetingsReader(on_capture=captured.append)
meetings = list(meetings_reader.iter_records())
```

Offline parsing from retained XML bytes (zero HTTP imports):

```python
from spicy_docs.sources.oira import list_report_files, parse_agency_list, parse_meetings_xml, parse_reviews_xml

index = list_report_files(report_list_html)
agencies = parse_agency_list(agency_xml_bytes)
reviews = list(
    parse_reviews_xml(ytd_xml_bytes, source_file="EO_RULE_COMPLETED_YTD.xml", years_with_files=index.years_with_files())
)
meetings = list(parse_meetings_xml(meetings_xml_bytes, source_file="EO_12866_Meeting_Data_First_Half_2024.xml"))
```

Every yielded review and meeting dict carries `source_file` and `source_sha256`
(`"sha256:<hex>"` of the exact captured XML bytes that produced the record).

## Publisher quirks and source-faithful rules

- **No XML declaration in pre-2000 files:** Historical annual files such as
  `EO_RULE_COMPLETED_1981.xml` omit `<?xml ...?>` and open directly on
  `<OIRA_DATA ...>`. The validator accepts them without requiring a prolog.
- **`Cp1252` meeting files:** Meeting exports declare `encoding='Cp1252'` and
  contain raw Windows-1252 punctuation bytes (such as `\x97` em-dash). The
  parser decodes Cp1252 into UTF-8 in memory for Expat while keeping
  `OiraCapturedFile.raw_bytes` and `source_sha256` pinned to the exact original
  bytes.
- **Double-escaped HTML entities and blank tags:** Meeting text arrives
  double-escaped (`&amp;#040;` -> `(`), and review files contain
  whitespace-only tags such as `<MAJOR> </MAJOR>`. Text normalization unescapes
  HTML entities, collapses whitespace runs, and turns blank values into `None`.
- **Two-digit meeting years:** Meeting dates use Oracle `DD-MON-YY` formatting
  (`02-OCT-24` -> `2024-10-02`). Two-digit years pivot explicitly at `80`
  (`yy >= 80` -> `1900 + yy`; otherwise `2000 + yy`) without locale dependence.
- **Nullable `MEETING_ID`:** The first-half 2024 meeting export omits
  `<MEETING_ID>`; `meeting_id` stays `None`.
- **Dynamic review flags:** Any non-core child element under `<REGACT>` is
  captured into `flags` by lower-cased tag name, preserving live flags such as
  `EXPEDITED_REVIEW`, `TCJA`, `REVIEW_EXTENDED`, and future OIRA fields.
- **Literal source wording and defunct agency codes:** Historical `DECISION`
  strings (for example `Consistent w/no change`) and defunct agency codes
  absent from `AGY_AGENCY_LIST.xml` (such as `2527` and `3039` in 1981) pass
  through unchanged.
- **YTD / annual overlap deduplication:** Around New Year,
  `EO_RULE_COMPLETED_YTD.xml` can overlap a newly published annual file. YTD
  rows whose `concluded_date` falls in a year with a per-year file are dropped.

## Transport bounds and refusals

- **Lazy HTTP dependency:** `httpx` is imported only inside live network
  helpers. Injecting `fetch_bytes` defaults `pause_seconds` to `0.0` (live
  default `0.5`).
- **Host pinning and streaming cap:** Live requests send an explicit
  `User-Agent`, enforce `MAX_FILE_BYTES` (32 MiB) while streaming, and refuse
  redirects or responses whose final host leaves `https://www.reginfo.gov`.
- **Refusals and retries:** HTTP `401` and `403` abort immediately with
  `OiraAccessRefusedError` (a `CredentialRefusedError` and
  `OiraUnavailableError` subclass) and are never skipped, even for
  `AGY_AGENCY_LIST.xml`. Transient `429`, `5xx`, and transport errors retry up
  to `4` attempts with bounded exponential backoff.
- **HTTP 200 error pages and XML safety:** RegInfo.gov returns HTTP `200` with
  an HTML error page for missing exports. Every XML payload is checked with
  `spicy_docs.reading.error_pages`, validated against its expected root tag
  (`<OIRA_DATA>` or `<RESULTS>`), and parsed with DTD and entity declarations
  forbidden.

See `src/spicy_docs/sources/oira.py` and `tests/test_oira.py` for the full API
and test coverage.
