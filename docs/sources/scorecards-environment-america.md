# Environment America original congressional scorecard

The [`environment_america` reader](../../src/spicy_docs/sources/scorecards/environment_america.py)
accepts the named original **2009 Congressional Scorecard** PDF linked by the
[publisher's own resource page](https://environmentamerica.org/resources/environment-america-2009-congressional-scorecard/).
That page establishes custody of the [original PDF](https://publicinterestnetwork.org/wp-content/uploads/2011/12/Env-America-Scorecard.pdf)
on Public Interest Network. The original cover and publication page establish
the edition year and November publication label. The HTML's December date and
the file's later upload path remain separate source observations.

The reader retains every printed House and Senate member, percentage or
non-numeric Score, source district and numbered vote cell. Both printed
`CA-42` identities survive separately, with their native names. Source `NA`
becomes `N/A` in native rating/result columns using the existing literal
normalization; private observations retain the original glyph. `*` remains
literal in both score and vote cells. The member-grid legend does not explain
that star, and the reader invents no explanation. Source absent/present and
pro/anti-environment legend meanings survive without invented official actions,
eligibility labels, party, government identifiers or numerical conversions.

The original PDF says its period begins in May 2007; the original HTML says
April 2008. Both end in September 2009 and both statements survive with their
source locators. Single Congress/session fields remain unknown. Each selected
key vote retains its native number, title, literal date, roll citation,
preferred Yes/No header and complete explanation, including paragraphs that
continue onto the next physical page. Multiple actions on one bill remain
distinct source items. All citation occurrences survive; a single bill field
stays null when the explanation mentions multiple bills. The reader does not
assign an official Congress/session from a date or recalculate a score.

Original overview counts, summary charts, complete named Environmental
Champions/Natural Disasters cohorts, and the state-average table survive as
source-located methodology context. Conflicting counts remain literal. These
ancillary tables do not create inferred joins to the member grid or treat
states as members. Relational querying of state aggregates or resolved cohort
membership remains an unsupported shape in this reader; the original data
remains available in its attributable context. The affiliate contact directory
does not supply scorecard members, ratings or scoring items.

`EnvironmentAmericaPDFReader` requires a separately qualified private fact
asset and a host-owned retention callback. Existing `require_reviewed_pdf`
and `retain_qualified` check the exact complete PDF, reviewed asset and fresh
private observation. Acquisition rereads the original resource and PDF,
checking custody, source-owned linkage, EOF, exact digest, native populations,
ordinal grids and literal guide context. Changed, incomplete, failed or
unqualified input refuses the entire snapshot and preserves the prior scope.

Private qualification uses the shared SpicyDocs `DefaultReader` native
observations and original renders with schema-oriented Gemini outcomes about
member/score/item data. Independent embedded-text enumeration compares every
member field and vote cell. Any disagreement requires direct original-image
adjudication; raw/model candidates, failed attempts, source crops, complete
references and ordered replays remain private. Public evidence uses
`hash_only`; redistribution rights remain unestablished. The
[fixtures](../../tests/fixtures/scorecards/environment_america) contain bounded
synthetic members and prose. The [tests](../../tests/test_scorecards_environment_america.py)
cover native symbols, duplicate districts, conflicting periods, ancillary
shapes, repeated bill actions, complete admission and stable reread refusals.

Other original editions require their own complete qualification. Unavailable
or blocked routes remain recovery work and do not establish retirement.
