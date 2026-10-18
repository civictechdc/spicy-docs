# Document capture conversions

The six worked conversions behind
[`../document-capture-schema-2026-09-19.md`](../document-capture-schema-2026-09-19.md),
produced by `tools/analysis/document_capture.py` and re-checked offline by
`tests/test_document_capture.py`. Regenerate from the repository root:

```sh
uv run --frozen python -m tools.analysis.document_capture --output docs/research/document-capture-schema-2026-09-19
```

That command makes no request. It reads four committed fixtures and the
retained inputs below, writes one `<name>.capture.json` and one
`<name>.fragments.json` per document, and `measurement.json`. Pass
`--scotus-pdf <file>` to re-extract the slip opinion from the fetched PDF
instead of reading the retained evidence document; the PDF must match the
receipt's digest.

| Output | Input | Input receipt |
| --- | --- | --- |
| `plaw-119publ1.*` | `tests/fixtures/uslm/plaw-119publ1.xml` | `tests/fixtures/uslm/README.md` |
| `bills-119hjres25enr.*` | `tests/fixtures/govinfo_bills/text-119hjres25enr.xml` | `tests/fixtures/govinfo_bills/README.md` |
| `crpt-119hrpt1.*` | `tests/fixtures/govinfo_bodies/body-CRPT-119hrpt1.htm` | `tests/fixtures/govinfo_bodies/README.md` |
| `fr-2026-19200.*` | `inputs/fr-2026-19200.xml` (10,224 bytes, sha256 `0f0653b6ea1063944e444893cb385f24a3cfe635088683465d6a9ce3e903c3e2`) and `inputs/fr-2026-19200.json` | `inputs/requests.jsonl`, lines 4 and 5 |
| `cfr-2025-title30-vol3-sec716-2.*` | `tests/fixtures/reconstruction/cfr/CFR-2025-title30-vol3-sec716-2.evidence.json` | `tests/fixtures/reconstruction/cfr/README.md` |
| `scotus-26a274_l537.*` | `inputs/26a274_l537.evidence.json`, extracted from the 66,165-byte PDF (sha256 `7c14a9d1e945641c23b82a8838f94d4af5113ef51424d21bd1d623bffbdf2e60`) by `extraction.DocumentExtractor(NativeText())` and `reconstruction.evidence.evidence_from_pages` | `inputs/requests.jsonl`, line 1 |

`inputs/<name>.pages.json` retains each PDF's page sizes in points, pinned to
the PDF's digest, because `evidence_from_pages` keeps line boxes in permille
of the displayed page and drops the size that produced them. Without them a
`page` node cannot state `pageSize` and a page region cannot be cited in the
unit RFC 8118 names.

`inputs/requests.jsonl` is a copy of the request log in
`~/Work/corpora/supply-2026-09-02/receipts/document-capture-schema-2026-09-19/`,
which also holds the fetch commands and this run's `summary.json`. Five keyless
requests were made; the third, a guessed govtrack address, answered 404 and
retained nothing. The fetched documents are public-domain U.S. government
documents. The slip opinion PDF itself is not committed, following the
`tests/fixtures/supreme_court/` policy.

Each `*.fragments.json` renders two leaves of its capture as
`rkaf:SourceFragment`s: one into the capture's text stream (with the
carrier-local URN where the leaf is one contiguous run) and one into the
publisher's artifact in its own coordinates. `tests/test_document_capture.py`
resolves every selector of both against the bytes it names.

`visual-review.md` and `png/` are the 2026-09-19 visual review of the six
profiles against the print rendition of each family's document, retained as
received with the fourteen pages it viewed. The design record says what each
finding changed.

## Historical producer provenance

These captures and `measurement.json` retain historical results; later converter
changes do not justify relabeling them or rerunning every format. Their converter
file pin is SHA-256 `e6d84540d9a458fec2df4008b707786c269dbe081fde2058c8a88cffa72e7097`.
The matching [source snapshot](retained-producer/document_capture.py.txt) was
recovered unchanged from `172df653ecdfc72e2a879192c826c3f91e751581` at
`tools/analysis/document_capture.py`. It is retained evidence, not executable code.
The historical test checks these exact bytes; the fresh USLM test separately
checks the current converter digest, schema, structure and native XML selectors.

The captures' recorded revision `27294ada84b23af4b89265bd2e440ff3116e3e5a` does
**not** reproduce that converter: its file hashes to
`c30c1f9b77b7436126940db5259e85e0fb917c07a957a9c4ea0f5a98e4c0579c`, and it lacks
the recorded `markup_structure.py` and `law_text.py` paths. Keep this discrepancy
visible. Recovering matching converter bytes does not establish the original run
environment; dependency versions remain historical declarations.

The separate primary-checkout regeneration is retained under
`~/Work/corpora/spicyregs/metadata/source-catalog-program/20261010/external-discovery-intake-20261012/checks-repair/`.
Its `capture-regeneration.json`, `regenerate_captures.py` and
`regenerated-captures-3/` match the preserved dirty captures and measurement.
That receipt records offline regeneration with document values and fragments
unchanged. It is historical evidence, not a run of the current USLM correction.

The Senate intermediate in that regeneration **adds** `raw: null` and
`cell_details: []`; all other evidence values are identical. Its exact bytes
(11,414; SHA-256 `650d4d8283b9099332010ce4b23b2ef537bcacd34cc72f29f191c597c656f634`)
and the committed historical bytes
(11,371; SHA-256 `88a28a16259d0a34f8e0b6291802cfceafd5f3dbb4116ca32ee3ba509118aaf2`)
each match their capture's intermediate digest, size and locator. The maintained
table adapter serializes complete `TableObservation` values; native extraction
leaves these fields empty, while populated provider observations must survive.
This reconciliation changes neither Senate pair, any capture nor any measurement.
