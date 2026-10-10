# Historical Federal Register document regions

`read_historical_fr_document` reads a bounded document selection from a retained issue PDF. Supply the original bytes and SHA-256, dated issue package ID, optional literal document number, and ordered `HistoricalFrRegion` values. Each region records the one-based PDF page, literal printed page, and a normalized displayed-page `Box`.

The reader uses the maintained extraction API. Its default `NativeText` strategy reads the existing PDF text layer. An injected `DocumentExtractor` can use another reviewed strategy. Selection order controls reading order across columns and pages. The reader returns selected blocks and text beside complete page evidence, including raw observations and processing limitations.

The reader verifies the original hash and page evidence attribution. It refuses incomplete or duplicate pages, overlapping regions, missing coordinates, boundaries that clip text blocks, empty regions, and input or text bounds. An extraction failure returns no partial document.

Printed identifiers and boundaries remain caller declarations. A successful read does not establish transcription accuracy or complete issue coverage. Historical text layers can misread digits and mix columns. Qualification must independently compare selected text and boundaries against rendered original pages, retain corrections separately, and pair native metadata when available. The retained 1939 sample is a single visually reviewed document; it does not qualify the historical issue family.
