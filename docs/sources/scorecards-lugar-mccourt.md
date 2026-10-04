# Lugar Center and Georgetown McCourt Bipartisan Index

The explicit `lugar_mccourt` reader consumes the publisher's original
[Bipartisan Index archive](https://www.thelugarcenter.org/ourwork-Bipartisan-Index.html).
That page embeds complete HTML tables; its linked PDFs are separate renditions.
See `SCOPES` in the reader for the qualified annual, full-Congress and lifetime
chamber periods. Historical Senate tables remain separate Congress editions.

`list_scorecards(context)` checks every reviewed table and the original
methodology/FAQ sections before returning the archive selection.
`acquire_scorecard(edition, context)` parses one table, verifies its reviewed
population and complete row/column shape, checks unique literal member contexts,
and compares all selected source facts against an independent reread. Changed
populations, missing sections, malformed values, empty/truncated tables and HTTP
failures refuse replacement. Reviewed populations describe original tables,
including delegates and source exclusions; they are not official roster sizes.

The native by-score listing supplies `value_text`, exact decimal spelling and
`rank_text`. The complete alphabetical listing survives in a separate methodology
record, with every native cell and `data-sheets-value` attribute. The publisher's
two views sometimes disagree on name spelling, rank or decimal precision; the
reader retains both views and documents selection, without correcting either.
First/last name cells remain in their original order, with the original cells in
member notes. Lifetime rows keep literal party changes and member-specific
`Congresses` text. No official identity is inferred from a rank or name.

Edition exclusions, the complete original methodology and FAQ survive beside
ratings. The methodology describes sponsorship and cosponsorship components,
baseline comparisons and source exclusions. This HTML rendition does not supply
an item-level bill/action ledger. The reader executes no scoring formula and
reacquires no congressional data.

The older lifetime page linked from Statistics currently answers 404; retained
failures remain an archive recovery task. Other publisher analyses (state
rankings, maps, age study and district comparisons) are separate shapes, outside
these member-ranking editions. A failed route does not retire the publisher.

Original bytes and qualification references stay in the private campaign corpus.
Public evidence defaults to `hash_only`; redistribution rights remain unreviewed.
Every output row uses its captured response's actual resolved URL. Focused
synthetic checks are in `tests/test_scorecards_lugar_mccourt.py`.
