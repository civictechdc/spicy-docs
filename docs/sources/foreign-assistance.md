# ForeignAssistance.gov country summaries

Read the publisher's complete country-summary CSV, retain its exact bytes and
separately retain its official data dictionary. This delivers recipient/fiscal
period/measure comparisons without downloading the transaction corpus.

The public source routes are:

- [Country summary](https://s3.amazonaws.com/files.explorer.devtechlab.com/us_foreign_aid_country.csv)
- [Data dictionary](https://s3.amazonaws.com/files.explorer.devtechlab.com/DataDictionary_ForeignAssistancegov.pdf)
- [Publisher download page](https://foreignassistance.gov/data)

The Library of Congress [source catalog](https://www.loc.gov/item/lcwaN0014176/)
also identifies these publisher S3 paths. A portal refusal is recorded separately
from a successful download through its publicly advertised file distribution.
The reader does not work around authentication or fetch the complete transaction
export. The publisher describes these data as U.S. Government work and requests
attribution to ForeignAssistance.gov; see its [license](https://foreignassistance.gov/about?open=2).

## Read and replay

`foreign_assistance.summary_records(body, scope=scope)` preserves the entire
native row, record ordinal, CSV record number and physical line range. Scope
pins each original by request URL, SHA-256, size and observation time. No publisher
release date is inferred from that observation time.

`FOREIGN_ASSISTANCE_PROFILE` and `iter_retained_pages` use the maintained
`SourceNativeReleasePublisher` and independent `SourceNativeReleaseReader`.
The original CSV enters their supported binary file-stream path. The acquisition
receipt keeps the publisher's `text/csv` media type; the artifact member uses
`application/octet-stream`. The dictionary descriptor remains in release scope;
the SpicyRegs build separately checks and retains its exact bytes. Source release
admission by itself does not establish dictionary semantics.

The reader uses Python's maintained `csv` module, strict UTF-8 decoding and
bounded input, row and record sizes. It refuses changed headers, cut rows,
duplicate native dimensions, unsupported financial measures and malformed fiscal
periods. A header-only CSV is an observed empty file. There is no declared native
row count, so completing the captured file proves file coverage only, not complete
agency reporting or an atomic publisher-wide snapshot.

## Preserve the source's distinctions

- Keep obligations, disbursements, appropriated/planned amounts and presidential
  budget requests separate. Keep current and constant dollar columns separate.
- `1976tq` is a distinct transition quarter. Pre-1977 fiscal years follow the
  earlier July-to-June calendar in the dictionary.
- Preserve native recipient codes, including `CS-KM`; the field is not an ISO
  whitelist. Regional and global recipients are separate from each recipient's
  geographic grouping. Historical names and territories remain literal.
- Preserve blank cells, literal `NULL`, signed values and unparsed errors.
  Normalized numeric values do not replace original cells.
- This summary supplies no agency/program identities and no reporting-finality
  flag. Do not invent a drill-down or label reported amounts final.
- The reviewed dictionary states USD and constant USD but no constant-dollar
  price base. Do not infer a base year from equal amounts or compare inflation
  adjustments across releases without additional qualified publisher evidence.

The source-specific interpretation lives downstream in
`spicy_regs.transforms.build_foreign_assistance`. A changed dictionary requires
another bounded original review before that interpretation accepts it. Snapshots
remain distinct; absence in a later summary means unobserved, never deleted or
zero. See the SpicyRegs foreign-assistance guide for acquisition, offline rebuild
and ordinary SQL examples.
