# Humane World Action Fund scorecard

The final 2025 publisher PDF contains separate Senate and House score charts,
methodology pages, cosponsorships, floor votes, letters, caucus membership and
leadership credit. The source publishes numerical scores alongside bonus and
exclusion markers. The reader preserves these values and every action cell,
including blanks, without calculating a replacement score.

`HumaneReader` accepts reviewed semantic observations and a private retention
callback. The observations describe members, named actions and printed scores;
they do not reproduce the visual grid. Both the original PDF and the reviewed
observations must match the reader's SHA-256 pins. Changed source bytes require
requalification. The shared `retain_qualified` helper retains the exact private
asset and issues a fresh opaque observation identifier before publication.

The semantic extraction uses the existing SpicyDocs Gemini backend with medium
thinking. Full-page observations can misassign results under this publisher's
slanted headers. Qualification pairs narrow original member bands with the
original repeated headers and checks the resulting named actions against
independent source observations. Original full-page candidates, refusals,
uncertainties, rendered source bands and processing settings remain private.
Continued state headings come from the preceding source page; the reader refuses
blank state identities.

Completeness checks enforce the reviewed source page boundaries in `PAGE_MEMBERS`,
unique source identities, both chamber methodologies, every expected named action
and the source's displayed symbol vocabulary. Undecoded font tokens refuse. The
module's older Docling path remains available for diagnostics; production should
use the qualified semantic reader.

Source-defined cosponsorship items retain literal bill citations. Floor-vote
items retain the publisher's bill citation and preferred-action paragraph. The
source describes one floor amendment as `floor amendment (#29)`; this remains
literal prose and does not become an invented official amendment or roll call.
Letters, caucus membership and leadership actions retain their distinct source
kinds. Published leadership credit and exclusions remain available through the
full source methodology; reproducing the score needs further publisher-specific
methodology work.

Public evidence uses `hash_only`. Original PDF bytes and semantic observations
are private acquisition and extraction evidence, not public republication.
