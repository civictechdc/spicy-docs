# Read retained NPPES provider observations

`spicy_docs.sources.nppes.read_csv_cohort` reads an explicitly pinned decoded CSV
member or excerpt. Supply the exact SHA-256 and byte length, reviewed ordered
columns, declared National Provider Identifier (NPI) cohort, source URL/member,
byte/row bounds and RefSpec's `validate_npi` callable. It makes no requests.

The reader hashes during a complete scan and returns only the selected cohort.
It uses the maintained positional CSV reader in `sources.fec.delimited`, backed
by Python's standard CSV implementation. Literal whitespace, blank strings,
record numbers, byte offsets and repeated sidecar occurrences survive. A missing
column never becomes null. Main NPI uniqueness is checked within the declared
cohort; this does not audit duplicate NPIs outside it. Memory grows with selected
rows and their bounded record size, rather than the nationwide population.

Read an admitted retained ZIP with the existing bounded ZIP readers and retain
the archive identity separately from its decoded member identity. This API
does not download or establish a complete archive. It reads the whole selected
CSV before returning; malformed input, bounds and changed member pins refuse
without a partial result. A main-row deactivation must disclose only NPI and
deactivation date, as the retained CMS dissemination page states. A row with
both lifecycle dates refuses pending current V2 documentation.

`kind` is `main`, `othername`, `practice_location` or `endpoint`. Sidecar headers
must come from the exact qualified original; the old main excerpt supplies none.
Repeated sidecar rows are observations, never inferred relationships or deletion
commands. External taxonomy cells remain literal source values; this integration
does not import or interpret a taxonomy codebook.

## Source qualification remains held

The retained original fixture in `tests/fixtures/nppes/` is a July/August weekly
excerpt. It supports literal provider lookup and identifier joins within those
observations. It establishes neither a complete weekly changes file nor a
current directory. The source ticket is workspace `ss-jknq`.

On 2026-11-13 a single HEAD for the ticket's exact
`NPPES_Data_Dissemination_101226_101826_Weekly_V2.zip` answered HTTP 404.
No substitute full archive or repeated availability polling is permitted.
The paired `NPPES_Data_Dissemination_October_2026_V2.zip`, bundled
`NPPES_Data_Dissemination_Readme_v.2.pdf`, lifecycle samples and sidecar rules
remain required before source acceptance. A ZIP tail listing member names
does not establish their contents or removal semantics.

The landing-page facts establish monthly replacement, weekly supplementation
and sparse deactivation disclosure. They do not establish which weekly sidecar
omissions mean removal, whether sidecars replace all relationships for an NPI,
or how combined deactivation/reactivation dates appear in V2. Do not invent a
history or publish a current directory from the excerpt. The SpicyRegs
main-record candidate tests only the supported replacement mechanics and refuses
sidecar application. It is not a source-accepted monthly/update delivery.
