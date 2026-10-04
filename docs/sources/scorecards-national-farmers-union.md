# National Farmers Union archived scorecard

`national_farmers_union.py` reads the publisher's complete original **2016
Congressional Scorecard** preserved in the
[2025-05-01 Internet Archive capture](https://web.archive.org/web/20250501000640id_/https://nfu.org/scorecard/).
The current [original location](https://nfu.org/scorecard/) returns 404. Each
published row uses its actual archived response URL; separate provenance records
preserve the original publisher URL and archive timestamp. A missing current
download does not establish retirement.

The named `2016-archived-html` rendition includes every publisher state table,
both chamber score columns, the six source vote-column titles, and every native
member vote cell. Completeness checks require the reviewed state-table order,
each chamber header, the original table populations, all literal action and
score cells, and an identical source-fact reread. Empty responses, failed archive
requests, missing rows, extra tables, changed columns and unreviewed cell shapes
refuse replacement. The population bounds come from this archived publisher
page rather than an official congressional roster.

Preserve the original percentages, including `33%`, `33.3%`, `66%`, and `66.6%`.
Keep the literal action variant `Voting Against` beside `Voted Against`.
Member notes retain every native cell's original text, member label, state
heading and vote-cell color. The page has no disclosed color legend or scoring
formula, so the reader does not infer preferred actions, eligibility, weights,
contributions or an official vote from its colors. Item identifiers distinguish
the publisher's chamber and column; official bill, amendment and roll-call
identifiers remain NULL when the source supplies none.

Oklahoma's original Senate table has a split six-cell header and one table row
containing two explicitly labeled member blocks. Both members, their ratings,
all six headers and all action cells survive. Its legislative item alignment
remains unqualified: retain the native cells and their individual locators in
member notes rather than assign ambiguous votes to canonical items. A targeted
regression checks that the second member cannot disappear silently. The other
state tables provide directly aligned member-item results.

The original page contains contradictory party labels, party/state suffixes,
embedded scores in member labels, a member literally named `Name`, malformed
`/td>` text, omissions, and members repeated under conflicting state headings.
Retain every occurrence and its native state context. Do not repair these using
official records or merge duplicate names across state groups. Downstream
resolution can explain those conflicts without changing the source observation.

The first 2016 archived page contains materially different cells and table
shapes from the matching 2020 and 2025 pages. Retain those earlier original bytes
and differences as revision history; the reviewed reader selects the later
complete native rendition and does not create new publisher editions from
archive timestamps. Earlier renditions and other historical voting records
remain separate qualification work.

The previous discovery refusals remain retained:

The publisher's [2012 Farm Bill article](https://nfu.org/news/senate-debates-farm-bill-amendments/)
names amendments it intended to score. Its linked original letter now returns
404 through both direct HTTP and Zyte; preserve that refusal. The
[2017 tax-bill letter](https://nfu.org/wp-content/uploads/2017/11/11-29-17-NFU-Letter-Re-Tax-Cut-and-Jobs-Act.pdf)
and accompanying [publisher announcement](https://nfu.org/news/current-tax-reform-plan-disadvantages-family-farmers-and-ranchers-nfu-says-organization-urges-no-vote-will-score-the-vote/)
confirm an annual scorecard distributed to members, but contain an intended
preferred action rather than final member ratings.

Original site searches for scorecards and voting records recovered through
Zyte when direct requests were blocked. Earlier archive catalogue requests
refused before a usable response. A later bounded original-domain catalogue and
exact scorecard-page captures recovered through direct HTTP and Zyte supplied
the archived rendition. Keep both successful recovery and prior failures.

Member-office pages and Vote Smart ratings are discovery leads. They cannot
replace an original publisher scorecard or establish complete edition counts.
Do not construct a rating edition from individual scoring letters, infer final
votes from intended positions, or translate failed downloads into zero records.

Remaining routes include older publisher voting-record pages, archived
downloads and member-distributed editions. Qualify each full source-defined
edition before enabling it. The public WordPress media/search routes explicitly
refuse anonymous access, and the inspected current site scripts contain generic
site behavior rather than rating data. Those are discovery observations, not
proof that the publisher has no other API. Federal-only scope also excludes
affiliate state-legislature scorecards and the unrelated British organization
with a similar name.
