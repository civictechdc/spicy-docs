# Hearing MODS fixtures

Three GovInfo package MODS records, verbatim: nothing was reduced or edited.
Scout D of round 5 of the MCP persona tests fetched them keyless from
`https://www.govinfo.gov/metadata/pkg/{package}/mods.xml` on 2026-10-03, along with
the rest of the 185 published hearing transcripts
(`corpora/mcp-chaos-2026-10-02/round5/scout-D/mods/`). The tests pass each one
to `validate_package_mods` under the keyed locator the body acquirer requests,
which the reader checks only as a URL. These U.S. government documents are
public domain.

| Fixture | Bytes | SHA-256 | What it establishes |
| --- | ---: | --- | --- |
| `mods-CHRG-119shrg64451.xml` | 17,536 | `690e18d1e0026bdc48d7eef184b4ad69c847247b2dffddc3b4a3a085d50aa72d` | A Senate hearing (Special Committee on Aging, held 2026-07-29) whose root states `<eventId>338685</eventId>`, which Congress.gov's hearing record does not name, and **no `<witness>`**: the NULL case. |
| `mods-CHRG-118hhrg63377.xml` | 49,048 | `b97f744d42e761ba5d865cd2f3869807089cadcfbef1e6f6c40c46c92b35c00e` | Four witnesses, verbatim and in order, and the subcommittee "Communications and Technology". Its `<eventId>116369</eventId>` is the misassignment both publishers make: 116369 is the Oversight and Investigations hearing that day, and the hearing itself is docs.house.gov's 116330 (`round5/audit-marguerite.md`). |
| `mods-CHRG-118shrg63051.xml` | 51,674 | `d0c2a74f74b544ab00f14dab9ec11bac2e7df4eceb330b65132fd76cea4c7d6b` | A hearing published as two granules (transcript and addendum): the root states neither event id nor witness, the transcript granule states six witnesses, and both granules state `336227` and the subcommittee. |

Offline tests establish behavior for these records as fetched; they establish
neither coverage nor continuing availability.
