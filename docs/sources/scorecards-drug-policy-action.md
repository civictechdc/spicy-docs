# Drug Policy Action archived House grades

The [`drug_policy_action` reader](../../src/spicy_docs/sources/scorecards/drug_policy_action.py)
accepts the named 2016 archived original **All Representatives** grade list.
The publisher's archived [Congressional Voter Guide](https://web.archive.org/web/20161030093405id_/http://www.drugpolicyaction.org:80/voter-guide/)
explicitly links the [complete member list](https://web.archive.org/web/20161031223355id_/http://www.drugpolicyaction.org:80/voter-guide/list.php).
Archive custody URLs and timestamps remain separate from the original publisher
URLs and the source's `2016 Marijuana Reform Matters` edition banner.

Every native card keeps its printed member name, state, district, grade,
measurement label, profile links and image locator. `bioguide_id` is the
publisher's explicit query-parameter identity scheme; downstream resolution
can use that observation. The reader neither resolves identities nor derives
an identifier from an image URL. Source labels such as `Montana's 1st District`
remain unchanged. Party, eligibility, Congress and session stay null because
this rendition does not disclose them. The explicit year comes from the
edition banner rather than an archive or upload date.

`Grade` retains `A`, `B`, `C`, `D`, `F` and `I`, with no numeric conversion.
`I` remains a published grade. Its source definition explains incomplete
participation and missed-vote handling; it does not become an invented
eligibility field. Each rating retains its corresponding literal grade
definition and source locator. The complete authored grade thresholds, guide
introduction, Senate-scope statement, publisher context and rights statement
survive with their source locations. The publisher does not designate a
primary metric, so `is_primary` remains null.

This is an aggregate House-grade rendition. Individual profile action grids
are separate source renditions and are not fabricated from grade thresholds.
The guide's Senate link is a committee-action reference, not a Senate grade
list. Additional historical guides and profile captures require their own
complete qualification; missing routes remain recovery work.

Admission checks the selected archive URLs, complete HTML boundary, publisher
attribution, native edition banner, source-owned full-list link, complete
reviewed card population, unique member identities, agreement between each
card's repeated profile links, literal grade inventory and complete grading
definitions. Unexpected filters, hidden populations, source notes or changed
card structures refuse admission. Structural card and grading containers
accept only the original child elements and attributes. Added visible direct
text, standalone grading paragraphs or wrapper notes refuse the update;
non-visible HTML comments and formatting whitespace do not change source keys.
Complete paragraph text and markup remain source-backed observations. A fresh read of both originals must agree
on every mapped identity, grade, image locator and authored context. A failed,
empty, truncated, unstable or redirected input refuses the entire snapshot
and leaves prior rows intact.

Public evidence defaults to `hash_only`; redistribution rights remain
unestablished. Complete original HTML, independent raw-field enumeration,
source-grounded full table references and ordered replay receipts stay in the
private qualification corpus. The committed
[fixtures](../../tests/fixtures/scorecards/drug_policy_action) contain bounded
synthetic prose and members. The
[focused tests](../../tests/test_scorecards_drug_policy_action.py) cover literal
grades and districts, unknown fields, source link agreement, complete-population
boundaries, new notes, source-layout drift and stable rereads.
