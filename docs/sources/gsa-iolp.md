# GSA Inventory of Owned and Leased Properties

`spicy_docs.sources.gsa_iolp` reads a caller-selected GSA IOLP buildings/leases pair.
It preserves source facts; SpicyRegs interprets property and lease fields. IOLP
covers GSA-controlled property and is separate from the government-wide Federal
Real Property Profile (FRPP).

The [Data.gov record](https://catalog.data.gov/dataset/inventory-of-owned-and-leased-properties-iolp)
advertised dated XLSX files when this integration was qualified. Its description
still mentions CSV. Use the files the exact retained catalog record states. The
older XML distribution is outside a selected XLSX pair, rather than another file
required to complete that pair.

`select_snapshot(catalog_bytes, "2026-11-06")` requires native dataset identifier
`GSA-4495`, the GSA publisher and one buildings/leases pair with that filename date.
It retains the whole metadata record, including unknown fields. The filename
date, catalog `modified` timestamp and capture observations have different
meanings. None establishes an effective inventory instant.

`read_inventory(workbook_bytes, "buildings")` or `"leases"` reuses
`scorecards.workbooks.literal_sheets`, the maintained bounded OOXML reader. It
returns every source row with native identity, worksheet row, literal fields and
present cells with coordinates, encodings and number formats. Quantities stay
literal, ZIP codes and IDs stay text, and absent cells, present nulls and empty
strings remain distinguishable. Extra columns survive. Missing or renamed
required headers, repeated keys, unsupported sheets, formulas, error cells and
truncated ZIPs refuse the input. A header-only workbook is an observed empty
input; it does not prove source absence or deletion.

`acquire_snapshot(catalog_url, snapshot_date, transport=...)` uses the maintained
`BoundedAcquirer`, including its redirect, byte and request limits. The caller
retains original responses through SpicyRegs `CaptureEvidence` before parsing.
Catalog URLs remain durable locators; signed S3 redirects are temporary access
and must pass the existing credential scrubber before any receipt or log.
Access refusal aborts the pair. No partial snapshot is returned.

No dedicated maintained GSA row parser was identified in the linked reuse
research. This integration adds only source selection and row checks over the
existing workbook syntax reader, bounded HTTP client and raw archive. It adds
no package dependency. The selected publisher metadata declares CC0.

Refresh by explicitly selecting another complete pair. A missing row in a later
snapshot is not a disposal or lease-termination event. Keep earlier originals and
generations; publication selection belongs to the host. See the SpicyRegs
`gsa_iolp` pipeline and its [source guide](../../../spicy-regs/docs/gsa-iolp.md)
for the mapping, bounded raw review, ordinary query and local qualification.
