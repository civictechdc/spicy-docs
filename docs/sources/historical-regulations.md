# Read retained regulatory history

`read_fr_issue` in `sources.federal_register.issues` reads GovInfo issue MODS.
It checks the native Federal Register collection, package identifier and issued
date together. The result keeps literal volume, issue, physical extent, page
range attributes and advertised rendition URLs. An advertised PDF is not a
held PDF. A printed issue page span does not establish document boundaries.
Unknown MODS fields and lexical details remain accessible through the pinned
original and the existing complete MODS mapper.

`read_ecfr_snapshot` in `sources.cfr.snapshots` reads one `EcfrSelection` and
its exact canonical response URL. The requested snapshot date stays separate
from body-stated amendment and currency dates. Native `SECTION` and `APPENDIX`
elements produce positional occurrences; repeated numbers survive. Each keeps
the native part ancestry, attributes, heading, decoded descendant text and
start-tag byte offset. XML positions count element children, not pages.
Markup and other fields remain in the original bytes. The whole source must
validate before rows are returned; byte and content-occurrence limits refuse
the whole read.

These readers perform no acquisition, OCR, legal interpretation or document
splitting. GovInfo's latest eCFR bulk route cannot select a requested API date.
Neither dated eCFR snapshots nor Federal Register issues replace annual CFR
edition metadata or the Federal Register document API destination.
