# BIPAC ratings in selected original member profiles

`spicy_docs.sources.scorecards.bipac` reads separately named original `cop`
tenant profiles containing literal **BIPAC, 2012:** observations. Each edition
covers one complete original profile and its BIPAC rating. The selected profiles
do not form a publisher-declared collection or a complete annual roster.

## Attribution and values

The original tenant title and footer identify Conoco Phillips. Within its
**Other Ratings:** section, the source labels BIPAC and other organizations
separately. Only the explicitly labeled BIPAC occurrence becomes a BIPAC metric
and member rating. Neighboring organizations' ratings and Conoco Phillips voting
tables remain separately labeled original context.

Literal values such as `(86%)` remain unchanged in `value_text`; their explicit
percent syntax supplies `value_unit_text` and the parsed numeric value. The reader
does not convert percentages to fractions, infer scale bounds, reproduce a
formula or designate a primary metric. Underlying BIPAC actions and scoring
methodology remain unknown.

Native tenant/member identifiers, member heading, party and state remain source
identities. The rating label's year, profile membership context, tenant copyright
year and archival timestamp retain separate meanings. Congress, official member
IDs and unstated scoring-period details remain unset.

## Completeness and acquisition

The reader checks the exact selected original bytes and archive route, profile
identity, complete rating-table boundaries, every adjoining rating label/value,
tenant attribution and original contextual table inventory. An exact reread must
agree. Changed bytes, missing labels, unsupported profiles, conflicting metadata
or incomplete content refuses the selected scope.

Completeness means the entire named original profile and its single BIPAC
observation were obtained. It does not mean all BIPAC members or editions were
captured. Earlier/later ratings and historical profile links remain separate
discovery targets; the reader does not follow them implicitly.

Use the [shared reader API](scorecards.md#reader-api) with adapter `bipac`.
Supported editions and source pins are defined in
[`bipac.py`](../../src/spicy_docs/sources/scorecards/bipac.py).
Existing acquisition, source captures, table validation and retained replay
provide the shared infrastructure. Evidence defaults to `hash_only`; full
originals and qualification references remain private. Retained rereads prove
offline reproducibility, not fresh network stability.

