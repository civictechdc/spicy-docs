# cms-drug-spending.json fixture provenance

This fixture holds bounded excerpts of the real CMS catalog/dataset responses used
to qualify the CMS drug-spending reader (see `src/spicy_docs/sources/cms.py` and
`docs/sources/cms-drug-spending.md`).

- The Part D / Medicaid `series` and selected dataset objects are trimmed excerpts:
  only the members the reader's selection path reads are retained; unrelated DCAT
  keys are omitted.
- The Part B dataset object retains its full DCAT shape, including its
  `describedBy` dictionary member.
- Real drug names, series titles and identifiers are preserved literally; row
  fixtures elsewhere in the suite are synthetic and labeled there.

Source: `https://data.cms.gov/data.json` and the versioned data-api dataset URLs it
names, captured during the October 2026 qualification recorded in `ss-ie9j` /
`ss-aidr`. See the RAW visual review receipt for the retained originals.
