# Extraction qualification inputs

`manifest.json` pins inputs and reviewed expectations for the qualification
command. The FAA comment is an exposed development example; its publisher
provenance is in `../regulations_gov_attachments/README.md`. It checks selected
phrases, not complete transcription.

`scanned-correspondence.pdf` is a synthetic scan control authored on 2026-09-30
before candidate execution. Its expected text was written directly into the
manifest, not recovered from an OCR result. It contains only raster page images,
with no embedded text. It is held out from implementation tuning, but it is not
an independent real-document holdout or an estimate of population accuracy.

The control was made with PyMuPDF: each 500 by 700 point page uses Helvetica
at 16 points, text at (40, 60), and line height 1.8. Each page was rendered at
144 dpi and inserted as a PNG covering a new page of the same dimensions.
The manifest records the exact output digest. The first page was visually
checked against its declared text. The text includes a negation, a monetary
decimal and a second page, so missing content and early completion can fail.

Run from the repository root, choosing a new receipt directory outside it:

```sh
uv run --frozen python -m tools.analysis.ocr_qualification \
  tests/fixtures/ocr_qualification/manifest.json /path/to/new/receipt --backend apple
```

Each page can declare `exact_text`, required or forbidden text, ordered phrases,
and exact table cells addressed by table, row and column. Cell comparisons retain
the difference between missing (`null`), empty (`""`) and zero-valued text.
The scorer's tests swap financial values between cells and remove a negation to
prove these errors fail. Financial-table qualification requires a reviewed table
manifest; the included correspondence manifest makes no such claim.
