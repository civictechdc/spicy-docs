# Citizens for Global Solutions original report

The [`global_solutions` reader](../../src/spicy_docs/sources/scorecards/global_solutions.py)
accepts the named original **2010 Congressional Report Card** PDF. The
publisher's [archived guide](https://web.archive.org/web/20101119043042id_/http://globalsolutions.org:80/capitol-hill/reportcard/2010)
links its [complete original report](https://web.archive.org/web/20101123152630id_/http://globalsolutions.org/files/public/documents/reportcard_2010.pdf).
Original publisher URLs, archive custody URLs and archive timestamps survive
separately. The edition year comes from the original cover and guide.

The report supplies House and Senate letter grades, graphical extra-credit
marks and numbered weighted key issues. Printed surnames, wrapped names,
leading-zero districts, state headings, party glyphs, grades and asterisks
remain source observations. `I` and `S` stay literal grades. No official member
identifier, numerical grade conversion, eligibility label or primary metric
is invented. A present or absent extra-credit graphic remains a separate
member observation with its original legend. The Carnahan/Cao double-credit
footnote remains prose; the reader does not invent a point amount.

The source explicitly selects votes from both the 110th and 111th Congresses.
That period remains attached to each chamber's grade metric; the scorecard's
single Congress and session fields remain null. Item references retain native
Congress/roll strings, bill and amendment citations, including multiple
citations and the printed `H.Res. 6` citation. Individual item sessions and
dates remain unknown. Printed `W=` weights and `FOR`/`AGAINST` supporter
statements survive without conversion to official Yea/Nay actions.

The PDF says **21 votes** and the original linked HTML says **20 votes**.
Both authored observations survive separately. The complete PDF calculation
paragraph spans two columns; the grade metrics link the retained paragraph
group, grade boundaries, extra-credit policy and newly elected-member policy.
Original item explanations, native legends, footnotes, printed footers,
leadership/award context and publisher context retain exact source locators.
Historical Kennedy/2008 and named 2010 legislator-award narratives remain
separate literal context, not additional inferred grades or action results.
This rendition does not disclose a complete member action grid or reproduce
the publisher's score.

The original guide's separate selection block also survives as text and HTML,
with its source locator. It contains the native `S` Speaker definition,
`+`/`-`/`A`/`N` action legend, newly elected-member `I` explanation, selection
controls and issue labels. These HTML explanations remain separate from the
PDF's grade legend and methodology. Changing any retained guide context
between acquisition and reread refuses the snapshot.

`GlobalSolutionsPDFReader` requires an independently qualified private fact
asset and a host-owned retention callback. Shared `require_reviewed_pdf` and
`retain_qualified` bind that asset to the exact complete PDF and record a fresh
private observation. The acquisition path reads the source-owned guide and
PDF again, checks exact custody, PDF magic/trailer/digest, every reviewed
source row and item, page populations, graphical-mark totals and complete
HTML context. Failed, changed, truncated or unqualified input refuses the
whole snapshot, preserving the prior source scope.

Private qualification uses the existing SpicyDocs `DefaultReader` native
observations and original page renders with schema-oriented Gemini output.
Native text and image-instance enumeration independently check the member
grid; discrepancies require direct original-image adjudication. Raw inputs,
model candidates, configuration, corrections, complete references and ordered
replay receipts stay in the private qualification corpus. Public evidence
defaults to `hash_only`; redistribution rights remain unestablished. The
[fixtures](../../tests/fixtures/scorecards/global_solutions) contain bounded
synthetic prose and members, and the [tests](../../tests/test_scorecards_global_solutions.py)
cover source values, unknowns, mixed periods, weighted items, graphic marks,
complete admission, stable rereads and private retention failure.

Other recovered historical originals require their own named source
qualification. Missing or blocked archive routes remain recovery work;
they do not prove a retired publisher or a deleted historical edition.
