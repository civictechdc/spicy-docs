# Inspect explicit markup recovery candidates

`spicy_docs.reading.markup_recovery` makes separate inspection candidates from
retained originals. Ordinary HTML/XML readers do not invoke it. The caller owns
the source review, choice of policy, candidate retention and any later selection.
No helper acquires a source, invokes OCR or declares a successful candidate
complete or suitable for publication.

## Choose an encoding from evidence

`recover_html_encoding_candidate(original, source_encoding="utf-8")` strictly
decodes the entire original using that explicit choice. `"windows-1252"` is the
other supported choice. There is no guessing, fallback or replacement decoding;
an undecodable byte or conflicting byte-order mark refuses.

The candidate is UTF-8. Actual encoding `meta` tags are replaced with
`<meta charset="utf-8">`; their complete original tags and byte spans are retained
in `changes`. Tags inside comments or scripts are untouched. Other bytes are
transcoded using the chosen encoding. Candidate positions therefore never name
positions in the original. A declaration edit can remove other attributes from
that metadata tag: inspect the retained original tag when those fields matter.

This supports a reviewed UTF-8 document with an incorrect legacy declaration,
or a reviewed Windows-1252 document with inconsistent declarations. It does not
establish that every conflicting declaration is wrong. An accurately extracted
error page remains an error response.

## Materialize only plain XML literals

`recover_xml_literal_candidate(original)` applies the explicit
`bounded-literal-xml-candidate-v1` policy. Its internal subset must contain only
flat, nonempty literal definitions. External, parameter, recursive, duplicate,
predefined-name and markup-bearing definitions refuse, as do other DTD
declarations and references outside ordinary element text. A literal containing
another reference is not supported, including numeric or predefined references.

The default bounds permit eight definitions, 256 UTF-8 bytes per literal,
64 references and a 16 KiB declaration prefix. The reference limit is checked
incrementally before parsing the body. External DTDs are never loaded. Expat
reports unexpanded text-reference positions; the helper substitutes only the
checked literals. It removes the inert DOCTYPE and records its complete original
span, along with every substituted reference and literal value. The resulting
candidate must pass the ordinary strict XML reader.

This policy is separate from `reading.xml_recovery.recover_xml_candidate`, whose
syntax-recovery behavior continues to refuse entity declarations. Neither path
reconstructs missing source text. A truncated source stays a source gap.

## Retain and check the result

Both helpers retain source SHA-256, byte count, explicit policy identifier,
candidate SHA-256/bytes, exact source edits and refusal diagnostics. Their output
remains `not_qualified_for_selection`. Keep the original and candidate separately;
do not stamp candidate text with an original reading's old version. HTML evidence
also records the caller's selected source encoding.

Input, candidate, event and depth bounds remain explicit. These are output and
parser limits, not a claim that peak process memory equals candidate size. Before
adoption, read source passages against the candidate and actual consumer text,
including the repaired region and relevant unaffected controls. Retain response
roles, damaged-input refusals and partial syntax-recovery results separately.

The retained H.R. 3706 fixture in
`tests/fixtures/markup_compatibility/663a929f5a51.raw` exercises the complete source
with its original literal short-title declaration. Focused tests also cover
source spans, exact edit replay, decoding refusal, hostile definitions, external
DTD isolation, nontext references and resource bounds.
