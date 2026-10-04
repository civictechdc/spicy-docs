# AWI member-profile scorecards

`AWIProfileReader` reads the original Animal Welfare Institute (AWI)
Congressional Compassion Index profiles in its publisher-linked CongressWeb
application. `awi.py` remains the separate aggregate-table reader. This reader
accepts explicitly current Congress/chamber editions ending in `-profiles`.

The original aggregate table defines the member population. Each member's
exact native `mbr_id` link supplies the profile. The reader selects the named
Compassion Index rating-history, current-Congress Bills, and current-Congress
Votes modules. It excludes unrelated biography and sponsored-legislation
modules. Every required profile and each referenced vote summary must succeed.

The output preserves these source facts:

- The profile's member name, native `mbr_id`, party, state, district and comments.
  The aggregate name and full profile identity remain in member notes. Native
  name encodings can differ between these renditions; the reader preserves
  both rather than repairing them or assigning an official identifier.
- Every displayed Congress-period percentage. A separate metric holds each
  explicit period; only the current period is primary. Historical percentages
  describe the current aggregate members whose profiles display those values.
  They do not establish a complete historical congressional roster. Historical
  metric chambers remain NULL because the rating-history module names Congress
  periods without stating which chamber the member served in then.
- Each native bill ID, literal citation/title, support/oppose/monitoring
  statement, and sponsorship/cosponsorship statement. Monitoring remains the
  publisher's literal position. The item is linked to its displayed metric,
  while `weight_number` and `counts_toward_metric` remain NULL because these
  modules do not state how each item affects the score.
- Each native vote ID, literal bill citation, date, publisher-reported action,
  and displayed outcome such as `Voted With Us`. The vote summary supplies the
  exact Congress, chamber, session and roll-call number.

The vote summary's `Our Position` field can say
`Vote Result Opposed Our Position`. That literal relationship is retained as
the publisher's position text; the reader does not convert it into a preferred
Yea or Nay action. Downstream comparisons must distinguish these field meanings.

An explicitly empty vote module produces no invented member/item cell. Where
the publisher displays `Legislator did not vote` and omits its with/against
outcome, the action remains literal and the outcome remains NULL. The reader
does not substitute an official voting record or manufacture an exclusion.

The current aggregate Rating and Name orderings must agree. Every profile's
current percentage must match its aggregate row. Native item identities and
shared titles/positions must agree across profiles. Every selected profile,
vote summary, aggregate population and catalog must agree on reread; an HTTP
failure, missing module, duplicate ID or disagreement refuses the entire
edition. Prior accepted rows stay intact downstream.

Acquisition uses `ScorecardContext` and its existing byte/request bounds.
Public evidence defaults to `hash_only`; this reader refuses `full` because
redistribution rights have not been established. Private original captures,
independent field comparisons, refusals and exact retained-replay qualifications
belong under the campaign receipt directory. See
`tests/test_scorecards_awi_profile.py` for bounded synthetic source fixtures.

Older native profile-history links are discovery inputs for a future separate
historical detail rendition. This current reader does not claim their bill or
vote grids have been acquired.
