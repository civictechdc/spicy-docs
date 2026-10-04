# National Parks Action Fund 2020 PDF

`NationalParksAction2020Reader` in `national_parks_action_pdf_2020.py` reads the
publisher's archived **2020 Congressional Scorecard**, covering the 116th
Congress through the August 2020 recess. The original
[scorecard index](https://nationalparksaction.org/scorecard/) links its Google
Drive file `1jog5c3nxMmIAYqvWbpoH0gcWH5zEK_vs`. Qualification retains the
original PDF and a byte-identical fresh reread privately.

This named PDF rendition preserves the historical House and Senate rosters,
separately reported percentages and grades, original item narratives and every
publisher result cell. Senate states retain the printed full state headings;
House states and districts retain their printed codes and values such as
`All`. Midterm successors and predecessors remain separate source rows. The
reader does not replace them with the current API directory.

The 2020 source differs from the 2024 PDF:

- Both chambers have scorecards, including Senate confirmation votes.
- The publisher explicitly doubles the weight of the S. 47 and H.R. 1957
  votes. The reader retains “This vote was double weighted.” as `weight_text`
  and leaves numerical weights unstated.
- The grade scale assigns `50%-64%` to D. The 2024 source uses a different
  lower boundary. Published percentages and grades remain independent values.
- Light gray means `Not Applicable: N/A`; beige means `Ineligible to Vote`.
  They remain separate results, alongside absence, pro-parks and anti-parks
  colors. These observations do not imply official Yea/Nay actions.
- The original methodology describes different minimum attendance rules for
  each chamber. It also names House delegates, deceased members, the Speaker,
  and a deceased member omitted before any scored vote. Those source exclusions
  remain in the methodology records.

Votes span 2019 and 2020. The publisher does not supply legislative session
identifiers here, so `session_text` stays empty. Senate confirmation items do
not acquire invented bill or nomination IDs. Numbered amendments preserve the
publisher's literal `Amendment #` citation.

The shared SpicyDocs extraction API supplies page renderings and structured
Gemini outcomes using a schema about member and scoring facts. Qualification
compares those outcomes with exact embedded source text, original narrative
blocks, and native vector colors linked to the printed chart key. Candidate
outputs, raw extraction observations and disagreements remain retained
separately from the reviewed asset. Citations split across a printed line are
joined for semantic reading; original paragraph text retains those line-break
hyphens. Source dates and apparent factual errors are preserved.

The reader pins both the PDF and the reviewed facts, validates the complete
page roster and item sequence, and refuses changed or incomplete inputs before
publication. Private observations use the shared `retain_qualified` helper.
Public evidence defaults to `hash_only`. Current qualification and release
status belong in the SpicyRegs support matrix and retained receipts.
