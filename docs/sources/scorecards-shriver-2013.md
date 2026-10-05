# Shriver Poverty Scorecard 2013

`Shriver2013Reader` reads the complete archived original publisher PDF identified
by `SOURCE_URL` and `SOURCE_SHA256` in
[`shriver_2013.py`](../../src/spicy_docs/sources/scorecards/shriver_2013.py).
This is a named historical rendition. Original publisher custody remains in the
methodology metadata; every row points to the acquired archive document.

The reader requires pinned private qualified observations and the existing
private observation-retention callback. It uses shared bounded acquisition,
reviewed-PDF validation, capture evidence, source tables and retained replay.
It does not call a model during ingestion. Source changes, missing observations,
HTTP failures and incomplete rereads refuse the whole update.

The source's page 8 says that 427 of 435 House members and 98 of 100 senators
were graded. The original state tables on pages 13–74 contain 434 House rows
and 100 Senate rows. Alabama's page 13 prints districts 2–7 and omits district 1;
Florida's page 23 explicitly prints a vacant district 13. The reader retains
every printed occurrence, the vacancy, blank ratings and the source denominator
conflict. It supplies no absent member. The printed graded counts reconcile
with the methodology. These are measured boundaries of this original edition,
not requirements for another year.

`SCORE` and `GRADE` are separate source measurements for each chamber. Native
percent and grade strings remain literal; numeric values copy the printed
percent digits. The separate `POVERTY RATE` column, including native `N/A`,
is contextual data in member notes and never becomes a congressional rating.
The source describes equal vote weighting, different House and Senate
eligibility thresholds, a missed-vote denominator rule and a grade scale.
The reader preserves those disclosures without producing a calculated score
or inventing a numeric item weight.

Action cells retain filled circles, outlined circles, the no-vote dash and true
blanks. The original legend describes publisher judgments about fighting
poverty; these are not official Yes/No votes. All eighteen source slots per
printed row survive, including empty slots. Source vote labels such as `S. 3`
identify publisher items. They do not alone establish bill or roll-call IDs.
Complete item narratives retain every explicit bill and amendment occurrence,
including repeated references and parenthetical publisher vote references.
Source locators preserve text offsets and physical pages. Congress, session,
action date and item-specific preferred action remain unset when undisclosed.

Qualification uses the shared DefaultReader, Docling defaults and OvisOCR2,
plus data-shaped Gemini 3.8 Flash medium outcomes. Independent character/vector
and rendered-page checks correct model misreadings. Hidden white-on-white
text and stale text covered by later paint are excluded. Raw originals, model
outputs, failed attempts, corrections, exact source coordinates and hashes
remain private. Public fixtures contain synthetic prose and members. Evidence
uses the scorecard `hash_only` policy unless redistribution rights are established.

Known newer and earlier edition leads remain in the campaign's separate
edition-discovery receipt. The recovered 2012 PDF is unparsed. The archived
publisher press page establishes a 2014 edition and links to the separately
recovered, publisher-attributed 2014 website landing page. Its member, bill and
download routes remain separate qualification targets. A 2015 member-grade URL
in a bounded archive index remains a lead until original content establishes
its edition. The archive index hit its selected limit and does not establish
complete historical coverage. This reader supports the newest recovered
complete original PDF; it does not establish the latest published edition or
retirement of the series.
