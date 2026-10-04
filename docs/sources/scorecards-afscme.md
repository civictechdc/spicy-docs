# AFSCME legislative scorecard reader

`spicy_docs.sources.scorecards.afscme` reads the original [AFSCME scorecard](https://scorecard.afscme.org/) and the app bundle linked by that page. The publisher embeds complete House and Senate member arrays as JSON string literals and supplies chamber-specific scoring items as JavaScript object literals. The reader decodes this data without executing JavaScript. These embedded arrays are structured source data; they do not establish an external rating API.

Use `list_scorecards(context)` and `acquire_scorecard(edition, context)` with the existing injected `ScorecardContext`. Public evidence defaults to `hash_only`. Original HTML and script bytes belong in private acquisition retention until redistribution rights are established.

The reviewed source set contains explicit item dates in 2025 and 2026. The reader derives its stable edition key `afscme:2025-2026` from those observed years under `afscme-app-literals/1:observed-item-years-edition/1`. The publisher does not label an edition or Congress, so `publisher_edition_key`, `edition_label_text`, and `congress_text` remain NULL. Item dates remain literal source text. New item years require a reviewed edition scope before acquisition can succeed.

The emitted rows preserve:

- The complete publisher population, including replacement members sharing a district and the Puerto Rico row omitted by the app's state selector.
- Source Bioguide IDs in `identifiers_json`, without independently resolving members or importing congressional data.
- Native scores, including `--`. The client explicitly presents scores as percentages; the reader retains the numeric source string in `value_text` and an exact decimal in `value_number` when available. It does not append a percent sign to the source value or recompute scores.
- Literal `Y`, `N`, `DNV`, and `NIO` action results, and explicit publisher preferred `Y` or `N` positions. These do not become derived official-record comparisons.
- Chamber-specific items, including nomination confirmations. The Senate `S.3012` entry remains one publisher scoring item although its description combines two votes. Its bill citations and separate literal action-date occurrences remain in `references_json`; the reader creates no roll-call number.
- Every item definition field, including nickname, excerpt, description and outcome. The frozen item table has no prose column, so a source-located `scorecard_methodologies` row retains the literal-field JSON object and its metric participation links to that definition. The page's general selection methodology remains separate.

Completeness means the complete source-defined app snapshot. The reader requires complete HTML and module closures, recognized chamber bindings, both nonempty member exports, complete unique item definitions, unique Bioguide IDs, and every member's result for every chamber item. It rereads both the index and app, rejecting changes in methodology, selected script, state choices, members, ratings or scoring items. Counts come from the retained source arrays rather than an expected official roster size.

HTTP errors, empty or truncated bodies, missing arrays, changed fields, unsupported JavaScript expressions, unknown result codes and new edition years refuse the acquisition. A refusal produces no replacement snapshot. Historical archives, explicit roll-call linkage, disclosed scoring weights and score reproduction have not been established by this reader.

Qualification retains ordered captures, source hashes, parsed tables and independent raw reconciliation under the private scorecard expansion receipts. See `tests/test_scorecards_afscme.py` for bounded synthetic acquisition, fidelity, source drift, stable identity and refusal fixtures.
