# Senate image-ledger fixture

`provenance.json` pins an original April–September 2023 Senate report page,
its complete positioned Apple Vision observation, and the complete local
GLM-OCR responses for source-selected ledger and account regions. The full
responses remain intact; tests do not download or invoke models. Reconstructed
region crops are checked by `input_pixels_sha256`, the decoded pixels of each
retained model input, because PNG bytes differ between Pillow platform builds.

`expectations.json` records the separately reviewed original-image cells.
Its erratum preserves the printed `03/202023` on document `VSAA22304703`.
The reader retains that literal and separately normalizes the missing separator.
Upper summary values and following pages remain outside the ledger reading.
