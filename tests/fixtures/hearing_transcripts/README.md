# Hearing MODS fixtures

Six GovInfo package MODS records, verbatim: nothing was reduced or edited.
Scout D of round 5 of the MCP persona tests fetched them keyless from
`https://www.govinfo.gov/metadata/pkg/{package}/mods.xml` on 2026-10-03, along with
the rest of the 185 published hearing transcripts
(`corpora/mcp-chaos-2026-10-02/round5/scout-D/mods/`); the Ways and Means record's row
says where it came from. The tests pass each one
to `validate_package_mods` under the keyed locator the body acquirer requests,
which the reader checks only as a URL. These U.S. government documents are
public domain.

| Fixture | Bytes | SHA-256 | What it establishes |
| --- | ---: | --- | --- |
| `mods-CHRG-119shrg64451.xml` | 17,536 | `690e18d1e0026bdc48d7eef184b4ad69c847247b2dffddc3b4a3a085d50aa72d` | A Senate hearing (Special Committee on Aging, held 2026-07-29) whose root states `<eventId>338685</eventId>`, which Congress.gov's hearing record does not name, and **no `<witness>`**: the NULL case. |
| `mods-CHRG-118hhrg63377.xml` | 49,048 | `b97f744d42e761ba5d865cd2f3869807089cadcfbef1e6f6c40c46c92b35c00e` | Four witnesses, verbatim and in order, and the subcommittee "Communications and Technology". Its `<eventId>116369</eventId>` is the misassignment both publishers make: 116369 is the Oversight and Investigations hearing that day, and the hearing itself is docs.house.gov's 116330 (`round5/audit-marguerite.md`). |
| `mods-CHRG-118shrg63051.xml` | 51,674 | `d0c2a74f74b544ab00f14dab9ec11bac2e7df4eceb330b65132fd76cea4c7d6b` | A hearing published as two granules (transcript and addendum): the root states neither event id nor witness, the transcript granule states six witnesses, and both granules state `336227`, the subcommittee and the committee `ssju00`. |
| `mods-CHRG-119hhrg59656.xml` | 45,300 | `b72c915eb6540b7753ad48cfc232f9f2053f764777a8366bd7d6d4f23bc81d3a` | A Ways and Means hearing whose root states `congCommittee authorityId="hswm00"` (round 6, `audit-caetano.md` claim 14). Fetched keyless again on 2026-10-03 18:29Z (200, publisher Last-Modified 2025-10-08) and byte-identical to the audit's copy; receipt `round6/impl-D3/mods/`. |
| `mods-CHRG-114shrg25637.xml` | 7,447 | `fe8d377e4074cdb919ef274819591d2f8d9064cf3eecff54d39a3e9c2ba95f50` | A joint hearing: the root states two committees, the Senate's `ssva00` then the House's `hssm00`. |
| `mods-CHRG-119hhrg64429.xml` | 4,511 | `6050a3de0caf1e33342e05fe464ea76f515288944efbc264a12d496da1051568` | A stub record (empty title, held 2026-04-29) that states no `congCommittee`: the `[]` case, 1 of the 185. |

Offline tests establish behavior for these records as fetched; they establish
neither coverage nor continuing availability.
