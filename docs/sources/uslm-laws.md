# Capture public laws and statute compilations

Give SpicyDocs a law's Congress, kind and number, or a compilation's file
identifier. It returns the exact GovInfo bulkdata XML, the native identity it
proved, and bounded HTTP evidence. Both collections are keyless and use United
States Legislative Markup (USLM), which the publisher labels beta.

This module is PLAW and COMPS only. A BILLS package's own USLM rendition
(`uslm/{id}.xml`, a bill's own text before it becomes law) is a different
route with a different identity shape — its root varies by bill type where a
law or compilation each has exactly one fixed root — and is fetched through
`sources/govinfo/bodies.py::PACKAGE_BODY_FORMATS["uslm"]` instead; see
[GovInfo package bodies](govinfo-bodies.md).

| Route | Required selection | What it supplies |
| --- | --- | --- |
| Public law | Congress, `public` or `private`, law number | One law's USLM XML. Native Congress, kind, number and citable form must match the request. |
| Statute compilation | Compilation file identifier | One act with its amendments folded in. The native `fileId` must match; the compiler's currency statement is kept as written. |
| Public law archive | Congress and kind | The publisher's zip for that folder. Every entry is validated against the identity its own file name declares. |
| Statute compilations archive | None | The whole-collection zip (about 81 MB), validated entry by entry. |

A compilation is the statutory counterpart of eCFR: the current text of an act
by its name. A law is the text as signed; most laws amend other laws, so their
text reads as instructions. Compilations state their own currency in
`currentThroughPublicLaw`, per act and in varied forms; an unamended act and a
stale compilation look alike there, and the enacted-law list is what tells
them apart. One compilation (`COMPS-3101`) has an empty body and points to the
U.S. Code from its preface; `body_present` reports that.

## Capture one source

From the checkout, install acquisition dependencies with
`uv sync --frozen --extra acquisition`. Each output directory must be new.

```sh
uv run --frozen python -m examples.uslm_capture public-law \
  --congress 119 --number 1 --max-bytes 33554432 --output /tmp/plaw-capture

uv run --frozen python -m examples.uslm_capture statute-compilation \
  --file-id 10542 --max-bytes 33554432 --output /tmp/comps-capture

uv run --frozen python -m examples.uslm_capture public-law-archive \
  --congress 119 --kind public --max-bytes 67108864 --output /tmp/plaw-119-capture

uv run --frozen python -m examples.uslm_capture statute-compilations-archive \
  --max-bytes 134217728 --output /tmp/comps-archive-capture
```

The example writes `receipt.json` and the original `response.xml` or
`response.zip`. Archive captures also write `entries.json`: every entry's name,
size, hash and validated metadata. Failures retain a receipt and bounded refused
bytes when available. The defaults are two requests, a 60-second transport
timeout and one second between request starts within a client.

## Use the wheel in an application

Pure selection, locator and validation functions need only the core package.
Acquisition needs the `acquisition` extra.

```python
from spicy_docs.sources.govinfo.uslm import PublicLawSelection, StatuteCompilationSelection
from spicy_docs.sources.govinfo.uslm_acquisition import UslmAcquirer, UslmAcquisitionBudget

budget = UslmAcquisitionBudget(
    max_requests=2, max_bytes=32 * 1024**2, timeout_seconds=60, min_request_interval_seconds=1
)
with UslmAcquirer(budget=budget) as source:
    law = source.acquire_public_law(PublicLawSelection(119, "public", 1))
    act = source.acquire_statute_compilation(StatuteCompilationSelection(10542))

print(law.metadata.citable_as, law.capture.sha256)
print(act.metadata.title, act.metadata.current_through_public_law)
# Retain these exact bytes in caller-owned storage:
law_xml = law.capture.body
```

Offline, `validate_public_law_xml` and `validate_statute_compilation_xml` check
retained bytes against a selection and the locator they came from;
`read_public_law_archive` and `read_statute_compilations_archive` check a
retained zip. All of them refuse a wrong root, a nested root, a missing or
repeated identity field, an identity that differs from the request, a body
larger than `max_bytes`, and any DOCTYPE or entity declaration.

## Read retained law text

`sources.govinfo.law_text.read_law_sections` reuses the worked DocumentCapture
USLM grammar and shared markup event tree. Give it the same retained bytes,
`PublicLawSelection`, and final URL used for metadata validation. It first
checks the law's native identity through `validate_public_law_xml`; no bill
printing or enrolled BILLS text can stand in for a public or private law.

```python
from spicy_docs.sources.govinfo.law_text import read_law_sections
from spicy_docs.schemas.law_tables import shape_law_section

document = read_law_sections(law.capture.body, selection=law.selection, final_url=law.capture.resolved_url)
rows = [shape_law_section(section, document=document, observed_at=observed_at) for section in document.sections]
```

`sections` contains native section occurrences in document order. A row's
`seq`, rather than its printed number or ID, distinguishes repeated or missing
labels. Native IDs, identifiers, number text and value, headings, structural
ancestors and a namespace-qualified XPath remain available. `parent_seq`
means containment; only a `quotedContent` ancestor sets `is_quoted`.

Each section owns its text once. Its body excludes its own number and heading,
which have separate fields, and nested section subtrees, which have separate
rows. Tail text after a nested section stays with its parent. Inline mixed text
retains adjacency; structural blocks become newline-separated text. Print
furniture is excluded with an issue: page numbers, running heads and, since
`law-sections-uslm-v2`, the `sidenote` margin notes the Statutes at Large
prints beside the enacted words (`42 USC 405 note.`, the approval date, a
topical catchword such as `Contracts.`), which USLM types as notes rendered in
the page margin. `amendingAction` is inline in the schema and stays inside its
sentence (`is amended by striking paragraph (11) and inserting the following:`
is one line). Whitespace is the publisher's: a newline written inside a leaf
stays a line break, and nothing is collapsed or invented around excluded
furniture. The reader version names the rule (`v1` kept margin notes as body
lines and broke a line at every amending action; measured on the 113 parsed
laws of the 119th, 7,068 and 12,037 such lines, both 0 under `v2`). This is
readable source text, not an exact-byte quote, applied amendments or consolidated
law. The source digest and native paths locate the original XML.

`document.unsectioned_body` retains main-body text outside all section subtrees,
including division headings, the enacting formula and appropriation blocks.
The `laws` row stores it in `law_body_remainder`; an empty string records a
successful read with no remainder. `law_text_issues_json` records reading scope
and observations. Section-specific `issues_json` reports missing or repeated
labels, unknown markup and excluded print furniture. Unknown elements retain
their text; page numbers and running heads are excluded explicitly.
Native XHTML table cells receive block boundaries so adjacent amounts cannot
fuse. `table_structure_rendered_as_text` flags the plain-text rendering;
the retained XML remains the source for cell spans and table layout.

The `law_sections` table joins `laws` through `law_id` and the enacted measure
through `laws.bill_id`. `law_text_outcome` distinguishes `not_requested`,
`parsed` and `refused`; the reader version, section count and refusal reason
travel separately from the metadata acquisition outcome. `parsed` requires a
nonempty native section set and a successfully read main-body remainder. A
sectionless layout refuses; the caller must retain the source and reason,
and preserve a previous successful parent-and-children pair on a failed
reread. Successful rereads replace the entire law's child set.

Pass the capture's actual `resolved_url` to `shape_law(law_text_url=...)` so
readers can open the XML cited by the section rows. This value is separate
from the bill API's `laws.url`; the shaper never constructs an acquisition
claim from the law number. Unattempted reads leave it NULL. A refused read
can retain its actual response URL, without claiming that body proved the
law's identity.

## Interpret acquisition evidence

- `metadata` holds publisher spellings. Citations use an en dash
  (`Public Law 119–1`); the citation check tolerates a hyphen but stores the
  original. `current_through_public_law` is a tuple in document order; three
  compilations state two values and 75 state none.
- `identity_basis` names which facts the body proved. Every field listed is
  native; the request URL supplies nothing the body did not confirm.
- A 404 or 410 raises `UslmSourceUnavailableError` with the exact capture. The
  publisher offers private-law folders for only some Congresses; that absence
  is a fact about the route, not about the laws.
- A 200 that is not XML or not a zip is refused with its bytes attached. The
  bulkdata host has served HTML error pages with status 200.
- Listing times are not act currency. Many compilations show a 2021 file time
  while the collection folder shows the latest refresh.

## Source shapes and evidence

Complete publisher fixtures with hashes are in
[`tests/fixtures/uslm/README.md`](../../tests/fixtures/uslm/README.md). The
pinned zips, every folder listing, both-direction listing checks and the
qualification of these validators against all 2,155 laws and 2,681
compilations are in
`corpora/supply-2026-09-02/receipts/comps-plaw-pin-2026-09-14/`.
The schema is the `proposed` branch of
[`usgpo/uslm`](https://github.com/usgpo/uslm/tree/proposed), which the
publisher's bulkdata readme names for the beta period.
