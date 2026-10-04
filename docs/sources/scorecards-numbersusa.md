# NumbersUSA congressional gradecards

`spicy_docs.sources.scorecards.numbersusa` reads the original JSON service that
the publisher configures in `window.NUSA_URLS` on its [grades page](https://www.numbersusa.org/grades/).
Use the existing `ScorecardContext` to inject bounded acquisition and capture
writing. The caller can supply the existing Zyte transport when direct access
is blocked. The reader does not own credentials, HTTP clients, scheduling or
publication.

The selected edition covers the publisher's selected-Congress federal grade-search
population. It preserves the published overall grade and numerical score as
separate metrics, career grades and scores, nested category grades and scores,
component weights, action-impact definitions and every member-specific action
occurrence. Source Bioguide IDs remain literal identifiers for downstream exact
resolution. Historical scores embedded in a current member's chart do not prove
a complete historical roster. `list_scorecards()` returns the publisher's
advertised Congress catalog; each edition must independently pass the same
acquisition checks. Qualification of a current edition does not qualify archives.

The reader preserves HTML templates in publisher target fields and rendered
member prose in `action_text`, encoded as a JSON object containing the source
`action_header`, `action_text` and member-specific `date`. Official bill,
amendment and roll-call URL occurrences remain in `references_json`; the source
layer does not invent a roll call for a sponsorship action. Source action IDs
and impact IDs identify scoring definitions. Content-based result keys retain
multiple dated observations of the same definition and remain stable when
response arrays are reordered.

Category rating notes retain the source score object, numerator, denominator,
declared action count, live totals, nonaction explanation and category
description. These fields can disagree within the publisher response. The
reader preserves both rather than deriving a replacement score. Likewise,
`correct_points` and `incorrect_points` stay in participation rules and result
notes; the reader does not interpret either as a calculated contribution.
`no_grade` in a search bracket reconciles with the gradecard's null display
grade. Raw responses preserve both source representations.

Acquisition is complete only when:

- Every unpaginated grade-search JSON response reaches EOF and has the expected
  bracket shape; an empty roster or newly advertised pagination refuses.
- The full roster equals the union of source state and chamber partitions,
  including additional state codes actually observed in the roster. State
  filters accept abbreviations, while chamber filters accept source IDs. The
  publisher's state dropdown can omit DC even when its full roster includes a
  DC member.
- Every source-listed member's detail agrees with its member/edition identity
  and its overall and category listings.
- Every member detail, complete rating catalog, edition catalog, grade-range
  methodology and edition filter catalog agrees with its second read.
- Every emitted row passes the shared table validator.

Failures return no accepted edition; the application preserves the previous
snapshot. Future ratio-based category objects require an explicit mapping and
refuse rather than disappearing from a successful parse.

The default public evidence policy is `hash_only`. Original bodies, full
publisher prose and qualification outputs remain in the caller's private
corpus unless redistribution rights are established. Public access to the API
does not grant those rights.

Run the synthetic drift, identity, completeness and source-value tests with:

```sh
uv run --frozen pytest tests/test_scorecards_numbersusa.py
```

Live qualification is reproducible from the ordered `captures.json` manifest
and the retained bodies through the same production reader. Campaign commands
and input digests belong beside that manifest in the private receipt directory,
not in the package repository.
