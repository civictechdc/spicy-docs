# Bounded House OCR replay

`provenance.json` binds each oriented source page, original PDF and physical page,
complete positioned Apple Vision observation, selected GLM response and raw-image
expectation. These are government report excerpts retained through the campaign's
shared acquisition/evidence path. Full originals remain in the central raw store.

The tests perform no OCR, network request or model download. They replay actual
extraction API responses through the source adapter and compare source-positioned
amounts with independently frozen manual readings. Source crops are
reconstructed with the maintained crop helper and checked against
`input_pixels_sha256`, the decoded pixels of the backend's actual input (its
encoded `input_sha256` is recorded too). PNG bytes are not portable: Pillow's
macOS wheels compress with zlib-ng and its Linux wheels with zlib. The KIMBALL
witness crop, whose exact bytes the manual review binds, is retained verbatim.

The JSON readings omit only `raw.upstream_document`, which repeats raster bodies;
the full original response hash and location remain in provenance. This removed
12,488,665 duplicate fixture bytes in the retained reduction receipt without
changing any text, geometry, configuration or field used by the reader.

The KIMBALL apostrophe is an explicit, independently reviewed manual transcription.
Its incorrect model text remains present. Both identical `2.00` payments retain
their separate measured positions and targeted recognition witnesses. The
addendum is an updated summary, not another transaction part; headerless-page
account and column-role limitations remain explicit.
