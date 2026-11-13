# SAM opportunities and exclusions

`spicy_docs.sources.sam_public` reads the keyless public file service used by
SAM Data Services. `exclusions_listing` accepts the public exclusions listing;
`download_url` names an exact advertised file. Download through the existing
`BoundedAcquirer` with `validate_public_url`, caller-selected byte limits, and
the application's evidence transport. A download link does not prove custody.

`exclusion_records` checks the ZIP and dated CSV member, then streams literal
cells with the native `SAM Number`, record ordinal, physical line range and
member digest. `csv_records(kind="opportunities")` preserves notice rows,
including repeated IDs and amendments. Blank CSV cells stay empty strings;
absent columns are different from empty cells. Every unknown column survives.
Unknown encoding, malformed CSV, missing required columns and blank native IDs
refuse. The caller must exhaust the iterator before committing a table.

`spicy_docs.sources.sam_notices.SamOpportunitiesReader` uses the maintained
`PagedJsonReader` transport with SAM's page-index `offset`. It requires an
explicit agency and posted-date window, checks the declared count, and refuses
changed counts, repeated IDs, short pages or exhausted page/request budgets.
`SamExclusionsReader` uses the exclusions endpoint's own page links and refuses
a declared population above the documented synchronous result cap. Prefer the
complete public exclusions file over an unqualified partial API walk.

The opportunities API supplies the latest active version. Public CSV rows are
observations whose repeated identities remain visible; neither route implies
all-version history. Attachments and descriptions advertised as links are not
retained documents. Neither notices nor detailed exclusions replace entity
registrations or spending awards. Preserve `exclusionStatusFlag` independently.

Access and limits are endpoint specific. The [opportunities API](https://open.gsa.gov/api/get-opportunities-public-api/),
[exclusions API](https://open.gsa.gov/api/exclusions-api/) and
[extract download API](https://open.gsa.gov/api/sam-entity-extracts-api/) document
their access requirements and quotas. A credential refusal ends that operation.
The ordinary keyless public file route is a separate source access path.

Reuse assessment: `MindPetal/sam-search` at
`e74e8b4620cd6f49a59a0ede7af97acdaa69ca83` is MIT-licensed and wraps
opportunities with a generated client; it does not supply the required exact
capture/reconciliation behavior. `1102tools-dev/federal-contracting-mcps` at
`cebfcf08bae7493dbd247f8fd29596349d279b75` is MIT-licensed and documents the
public file routes. Its loaders apply application filters, identity collapse
and inferred deadline time zones. Those policies are unsuitable for literal
source observations. Reuse the existing transport, ZIP integrity reader, stdlib
CSV parser and bounded downstream writer; add only the SAM field/route rules.
