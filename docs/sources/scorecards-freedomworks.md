# FreedomWorks archived congressional scorecards

`freedomworks.py` reads the original annual House and Senate **print editions**
advertised by the publisher's [archived application index](https://web.archive.org/web/20220821163800id_/http://congress.freedomworks.org/).
See `PRINT_EDITIONS` for reviewed years and native table populations. Archive
timestamps identify custody; they neither create publisher editions nor prove a
final annual score. The newer WordPress member tables have their own
[reader](scorecards-freedomworks-wordpress.md); historical lifetime views remain
unqualified.

Each acquisition selects the original unfiltered print route, consumes every
native table segment through its footer, checks the reviewed member and item
populations, and rereads all selected source facts. Headers, table columns,
internal member identifiers, row uniqueness, preferred positions, weights,
exclusions and every action glyph must reconcile. An empty response, failed
archive request, filtered result, missing row, missing description, changed
fact or unfamiliar cell shape refuses replacement.

The reader requires one unambiguous native “We use a scale of” statement and
retains that exact statement in the metric. The reviewed originals supply bare
numeric `Score` values on a stated scale of 100. Preserve those literal numbers
without adding a percent sign. The page has a single score and designates no
primary metric, so `is_primary` stays NULL. Preserve `N/A` and normalize a
native `NA` to `N/A` in both value and status columns, retaining the original
spelling in notes. Source internal `/node/` member identifiers and optional
`keyvote` identifiers remain publisher identities. Print-table names may contain
only surnames; do not replace them with official full names.

The publisher scores roll calls alongside letters, discharge petitions and
sponsorship or cosponsorship activity. The title, narrative, original metadata
links, preferred `Yea` or `Nay`, native attributes and explicit item weights
survive together. Keep source-defined item ordinals distinct when several
actions concern the same bill. Items with no disclosed roll call retain NULL
roll identifiers. The reader does not invent an official action for a letter
or bill-level scoring item.

The four source glyphs express agreement with FreedomWorks, disagreement,
nonvoting and ineligibility. Preserve the glyph and its native class beside the
publisher's legend. A glyph is not an independently observed official `Yea`
or `Nay`. The reader leaves points, per-member counting rules and score
reproduction unset unless the source explicitly supplies them.

Unscored members remain in the source member table with their native reason.
An exclusion named only in methodology receives no fabricated rating or vote
grid. Native flags, full exclusion names and original party/state/district
labels remain in notes beside the print-table labels.

Every item retains all authored summary blocks in source order, including their
prefixes, attributes, links and locators. The first summary remains available
for compatibility. The 2011 Senate item 11 contains conflicting “Key Vote” and
“Bill” narratives; both survive without selecting a preferred account.

The publisher has literal errors. Some bill metadata is `Array`; the original
2020 Senate print table includes Nancy Pelosi and her N/A score. Preserve those
observations and their source context rather than import corrections from
official congressional data. Item narratives can also contain conflicting bill
citations; they survive without choosing a corrected citation.

## Citations

The heading and every summary block are read for typed references. Bills use
SpicyDocs' shared `bill_number` grammar (`BILL_NUMBER_PATTERN`), which also
reads concurrent resolutions and period-less spellings such as `H.J. Res 37`.
Explicit `H.Amdt.` and `S.Amdt.` labels, with or without the period, are
amendments; SpicyDocs has no shared amendment grammar, so that one pattern
lives in this reader and the WordPress reader reuses it. The misspelled
`H.Admt. 713` and the nonstandard `S.C.Res. 18` stay literal, untyped text, as
do native metadata link labels such as `Amdt. H 904`.

Each occurrence keeps its literal text and source locator in `references_json`.
Its matching entry in the native item methodology records Unicode character
offsets into the retained normalized heading or summary text, including that
text's authored prefix; these are not byte offsets in the HTML. Repeated
references remain separate. No occurrence receives a Congress, session, roll
call or congressional identifier, and the literal bill metadata field stays
unchanged beside them.

## Acquisition and evidence

Current originals returned an `Unknown site` 404 through the bounded Zyte
recovery path. Earlier direct failures and every successful archived response
remain private. A missing live site is not a zero-scorecard result or proof of
publisher retirement. Rights remain unreviewed; public evidence uses
`hash_only` and does not republish original HTML or retained response bodies.
The newer WordPress client's JSON routes are described with the
[WordPress reader](scorecards-freedomworks-wordpress.md); they do not supply
print-table rows.

The qualification campaign retains independently enumerated original fields,
ordered captures, fresh receipt-ID replay, full table-family references,
module/source digests and refusal tests under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/freedomworks/`.
Identical response bytes share a retained body file while each reread keeps
distinct capture metadata. This saves storage without replacing a fresh source
observation with a cached assumption.
