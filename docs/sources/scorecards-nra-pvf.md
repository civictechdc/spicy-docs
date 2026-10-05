# NRA Political Victory Fund public election grades

The `nra_pvf` reader acquires one publisher-advertised state and election
through the original public navigation API and HTML grade page. It selects
only federal offices whose candidates have both the native `Incumbent` label
and `*` marker. This is the publisher-listed election incumbent cohort.
It does not describe every member of Congress, state officials or challengers.

The JSON endpoint supplies state, election type and date. Grades come from
the HTML; this endpoint is not a ratings API. The acquired originals use
both `US-House` and `U-S-House` office identifiers. Source state names, office
and district labels, parties, grades and endorsement indicators remain
literal. A blank visible state heading is accepted only when the source's
own state variable matches the selected navigation identity.

Each snapshot requires the complete HTML document, matching election tabs
and containers, every selected office/candidate context, the complete grade
key, and agreement on a second complete page and navigation read. Separately
advertised Special General election contexts remain outside a General scope.
A state with no disclosed federal incumbent refuses acquisition; it does
not establish an empty edition or retirement. Failed updates preserve prior
scopes downstream.

The reader retains letter grades and questionnaire status without numeric
conversion. Published grade modifiers without their own key definition remain
literal. The acquired source does not disclose an item-level congressional
ledger, an aggregate formula or a primary metric designation. Those fields
remain empty. Congress and official identities resolve downstream only when
exact evidence permits.

Public evidence defaults to `hash_only`; access does not establish
redistribution rights. Original bodies and full source reconciliation belong
in the private qualification corpus. `tests/test_scorecards_nra_pvf.py`
uses synthetic fixtures to check election filtering, completeness, source
drift, stable identities and refusal behavior.
