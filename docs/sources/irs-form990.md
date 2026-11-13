# Selected IRS Form 990 filings

`spicy_docs.sources.irs_form990` reads explicitly selected rows from a retained
IRS annual filing index and their XML members from an official monthly archive.
It uses the existing bounded downloader, ZIP reader and safe XML decoder. The
caller chooses the submission year and object IDs; this reader does not crawl,
extract an archive, or infer missing filings.

Use `read_index(stream, submission_year=2023, object_ids=[...])`, then
`read_selected_returns(zip_stream, filings=rows, archive_sha256=...)`. The caller
verifies the archive/index hashes and retains the original bytes and acquisition
receipts. SpicyRegs `pipelines.irs_form990` supplies that path through
`CaptureEvidence` and `CentralRawArchiveStore`.

Every selected index row must occur exactly once. XML must match its index EIN,
return type and tax-period end month, with one main return form and an explicit
`returnVersion`. Repeated XML entries, attributes, unknown fields, literal text
and positional XPaths remain in `native_xml`; a path such as `/*[1]/*[2]/*[5]`
addresses element children independently of namespace prefixes. Original XML
bytes retain lexical spelling and namespace declarations. Index row numbers are
one-based data rows, excluding the header.

The reader can retain 990, 990EZ and 990PF native XML identities. It does not
interpret their financial meaning. The initial SpicyRegs interpretation supports
only Form 990 `2021v4.2`, selected Part I/VII/VIII/IX fields and Schedule I Part II
domestic-organization entries. Form 990-EZ, 990-PF and the separate Form 990-N
notice dataset have no qualified interpretation. Forms 8871/8872 and complete
donor or political-contribution coverage remain outside this source.

Failures refuse before returning a completed selection: missing/duplicate index
membership, changed header, mismatched XML identity, duplicate or missing ZIP
members, malformed or oversized XML, forbidden entities and changed namespaces.
A missing field in valid XML remains absent; a successful selected source never
supplies an invented zero. Acquisition aborts on credential refusal through the
shared bounded downloader.

The bounded fixture under `tests/fixtures/irs_form990/` is the exact official
Ruth Asawa Fund XML member from `2023_TEOS_XML_01A.zip`, with source/member hashes
and the original selected index row. Its 2021 tax year ends in September 2022
and appears in the 2023 submission index; these dates are deliberately separate.
The retained original was visually reviewed before qualification. See the
`ss-umeo` source-completion handoff for the original paths, visual-review manifest,
cohort limits and current local/public status.

Maintained reuse research inspected IRSx at MIT revision
`79ba39b5339a2bb6285ddf4fd21e3f731388c884` and Giving Tuesday's parser at MIT
revision `592f0e3497e7d880fceb574b33ddd2d8f4c58b16`. Neither supplied the required
bounded original-byte/positional evidence path; no code was copied and no new
parser dependency was added. This adapter reuses the maintained SpicyDocs XML,
transport and archive components; SpicyRegs owns the narrow form-specific mapping.

Official inputs and field definitions:

- [Form 990 series downloads](https://www.irs.gov/charities-non-profits/form-990-series-downloads)
- [2021 Form 990](https://www.irs.gov/pub/irs-prior/f990--2021.pdf)
- [2021 Schedule I](https://www.irs.gov/pub/irs-prior/f990si--2021.pdf)
