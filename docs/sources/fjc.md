# Read an FJC Article III biography export

`spicy_docs.sources.fjc` reads one exact CSV from the Federal Judicial Center's
[Article III directory export](https://www.fjc.gov/history/judges/biographical-directory-article-iii-federal-judges-export).
The caller declares the retained URL, SHA-256, byte size and observation time using
`fjc_scope(capture)`. `FJC_PROFILE` supplies the maintained source-release publisher
and verifier; `iter_retained_pages` reads the original without another download.

The source reader reuses the existing bounded literal CSV splitter in
`sources.fec.delimited`, which uses Python's standard `csv` reader. It preserves
every source column and exact row byte coordinates, including names, demographic
values, repeated service groups, other service, education and career text. Empty
strings and whitespace survive. It refuses missing or repeated required headers,
ragged rows, invalid UTF-8, repeated `nid`, incomplete bytes and unsupported new
repeated groups. Added unnumbered columns survive for later interpretation.

```python
from spicy_docs.sources.fjc import fjc_scope, snapshot_records

scope = fjc_scope(capture)  # descriptor from the retained acquisition receipt
with original.open("rb") as stream:
    for record in snapshot_records(stream, scope=scope):
        print(record["nid"], record["source_locator"])
```

`snapshot_records` alone is a raw read. The release publisher additionally hashes
the original, validates every record and checks full replay. The observed snapshot
has no publisher-declared frozen revision or row total. A header-only accepted file
means observed-empty; a transport refusal or malformed file cannot become an empty
success. Complete parsing qualifies the selected file, not all federal judges.

The directory includes the historical courts and recess appointees listed by the
FJC. It is separate from FJC case-level data. `nid` is the current native person
key; `jid` remains literal legacy information. Court names and Seat IDs do not
prove cross-source identities.

SpicyRegs owns typed dates, appointment/service tables and joins. It keeps
commission, recess appointment, senior status and termination dates separate;
vacancy dates are not supplied in this export. The qualified original uses ISO
dates although the explanatory page describes `mm/dd/yyyy`; source strings remain
authoritative observations, with date interpretation recorded downstream.

Reuse review: CourtPy at
[`97f054f738d0d40af80c29b524e2d2164c35c742`](https://github.com/WithPrecedent/CourtPy/tree/97f054f738d0d40af80c29b524e2d2164c35c742)
is Apache-2.0. Its `_SERVICE`/`_APPOINTMENT` field selection and
`test_build_roster_appointments` informed the repeated-service and reassignment
checks. This implementation copies no CourtPy code or fixtures and installs none
of its analysis stack. It retains the literal reassignment president/party and
does not inherit analytical attributes, shorten dates to years or turn voice
votes into numeric shares.
