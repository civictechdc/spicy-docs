# Retained OpenAI capture fixture

This bounded fixture copies the exact capture plan, page metadata, compressed
request, response and observation for House 2008 Q1 part 1, physical page 49.
See `provenance.json` for selected source and file identities. The image exists
once, inside the compressed request; tests decode those original bytes.

This fixture proves offline replay behavior, not source accuracy. It intentionally
retains the original model's shortened voucher literals, incomplete column
representation and the capture's incorrect orientation claim. Source-reviewed
field and layout corrections are separate evidence and are not substituted into
these raw files. Absolute receipt paths remain the original recorded locators;
the replay helper validates supplied bytes and does not open those paths.
