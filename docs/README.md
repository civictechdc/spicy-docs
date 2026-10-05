# Documentation

**Start here:** [Run the offline example](../README.md#try-it-offline) ·
[Contribute a change](../CONTRIBUTING.md)

## Use SpicyDocs

- [Installation](installation.md): core reader or optional acquisition, table and extraction tools.
- [Source workflows](source-workflows.md): choose raw records, releases or tables.
- [Mapped markup](markup-reading.md): XML/HTML observations and original byte positions.
- [Image headers](image-headers.md): declared dimensions without image decoding.
- [JSON reading](json-reading.md): source values and exact record positions.
- [PDF/image extraction API](extraction/pdf-extraction-api.md): injected readers, strategies
  and recognition backends with separate metadata, body and raw observations.
- [PDF page text](pdf-page-text.md): pypdf's original page strings, installed separately from any renderer, OCR engine or model.
- [GPO text normalization](extraction-gpo.md): the post-extraction step that strips GPO line numbers, footers and page numbers from PyMuPDF page text, by page-level evidence, before any text parser reads it.
- [PDF extraction choices](extraction/pdf-extraction-choices.md): saved native, OCR, vision
  and converter candidates by source and page type, with tested settings and limits.
- [Commands](cli.md): publish, verify, replay and run campaigns.
- [Collection outcomes](source-native-outcomes.md): scope, failures and evidence.
- [Raw readers](sources/raw-readers.md): Mirrulations, CourtListener and FEC acquisition.

## Work on a source

- [Federal Register](sources/federal-register.md) · [GovInfo bodies](sources/federal-register-body-sources.md) · [reference data](sources/federal-register-reference.md) · [topics](sources/federal-register-topics.md)
- [Regulations.gov](sources/regulations-gov.md)
- [GAO pages](sources/gao.md): exact product pages and their one topic; a decision's caption; a product's recommendation and matter counts, page count and subject terms.
- [GAO open recommendations](sources/gao-recommendations.md): the recommendations database's CSV export of every open recommendation, keyed on the number GAO states, the directors' phones never read.
- [Congressional bills](sources/congress-bills.md)
- [Bill stages](sources/bill-stage.md): source-backed passage, veto and enactment interpretation with retained action evidence.
- [Administration-policy statements](sources/administration-policy.md): pinned community metadata, explicit bill links and selected archived PDFs.
- [CFR/eCFR XML](sources/cfr.md)
- [eCFR authority notes and source metadata](sources/ecfr-authority.md)
- [CFR agencies and subject index](sources/cfr-roster-index.md)
- [Public laws and statute compilations](sources/uslm-laws.md): keyless GovInfo USLM XML with native identity checks.
- [Publisher list pages](sources/listings.md): Congress.gov, GovInfo, GAO feed, Month in Review, major-rule listing and old major-rule index, LDA, CourtListener search, SAM.gov, USAspending and FCC ECFS on one traversal rule; `spicy-docs-list` walks any of them from the [command line](cli.md).
- [Unified Agenda](sources/unified-agenda.md): one reginfo.gov edition file, proved from every record.
- [U.S. Code](sources/uscode.md): OLRC release-point USLM titles, annual archives, the Popular Name Tool and Table III · [structure](sources/uscode-structure.md) · [references and source credits](sources/uscode-references.md).
- [OLRC classification tables](sources/uscode-classification.md): the per-Congress table of which Code sections each new public law touched, proving the Congress and session its own caption states.
- [Supreme Court](sources/supreme-court.md): slip-opinion term index and official opinion PDFs.
- [CRS report files](sources/crs-files.md): report PDFs by the publisher's stated URL, beside the CRS listing.
- [GAO report files](sources/gao-files.md): keyless report PDFs and online-report index behind product pages.
- [regulations.gov API](sources/regulations-gov-api.md): keyed document list and detail, attachment relationships, attachment PDFs.
- [CBO cost estimates](sources/cbo.md): per-Congress cost-estimate feeds and estimate documents.
- [Congress bulk status](sources/congress-bulk-status.md): one BILLSTATUS zip per Congress and bill type, every member proved or refused with its digest · [guide code tables](sources/billstatus-guide.md): the BILLSTATUS guide's own bill-type sentence and code tables.
- [Congress bulk bill text](sources/congress-bulk-bills.md): one BILLS folder per Congress, session and bill type from the 113th on, its listing read first and its zip once for the printings a caller keeps.
- [GovInfo package bodies](sources/govinfo-bodies.md): a report, hearing, Record, document or directory body by package id, identity proved from the summary and MODS before any body byte.
- [Legislators crosswalk](sources/legislators.md): the community legislators JSON as the bioguide, LIS and FEC identifier crosswalk, pinned by capture.
- [IAVA Action Fund 2008 report](sources/scorecards-iava.md): original grade and point metrics, exact publisher index links, cosponsorship bonuses and native status glyphs.
- [Congressional scorecards](sources/scorecards.md): publisher-specific readers, source completeness and PDF qualification limits.
- [Common Cause Democracy Scorecards](sources/scorecards-common-cause.md): original and revised PDFs, complete native criteria and explicit archive custody.
- [Bread for the World](sources/scorecards-bread-world.md): reviewed partial-Congress PDF scores, item descriptions and literal member-result glyphs.
- [Defenders Action Fund](sources/scorecards-defenders-action.md): original conservation report cards, complete native grids and literal source exceptions.
- [Federally Employed Women](sources/scorecards/few.md): reviewed session PDFs, exact member actions and per-occurrence recognition and departure locations.
- [AFP and IJM scorecard APIs](sources/scorecards-api-readers.md): literal measurements, publisher-specific scopes and live qualification limits.
- [IAM congressional scorecards](sources/scorecards-machinists.md): original native API periods, complete publisher cohorts and separate nomination actions.
- [HRC congressional scorecard](sources/scorecards-hrc.md): pinned reviewed PDF observations, source-faithful reader and semantic Gemini outcomes.
- [ACLU congressional scorecards](sources/scorecards-aclu.md): original HTML bootstrap data, publisher percentage display and disclosed member actions.
- [First Focus Campaign for Children](sources/scorecards-first-focus.md): complete named tier cohorts, scoring entries and reviewed PDF methodology.
- [Children's Defense Fund Action](sources/scorecards-childrens-defense.md): source-counted historical member profiles, literal leadership grades and repeated legislative actions.
- [The New American Freedom Index](sources/scorecards-new-american.md): separate report series, complete native member views and embedded vote JSON.
- [The New American member rosters](sources/scorecards-new-american-roster.md): original issue grades and scores in independently complete chamber lists.
- [NumbersUSA gradecards](sources/scorecards-numbersusa.md): original Congress, category and member-action JSON.
- [National Taxpayers Union](sources/scorecards-ntu.md): complete source catalog, PDF grades and workbook vote weights.
- [NTU historical HTML](sources/scorecards-ntu-historical.md): literal annual scores, grades, weighted vote lists and source count conflicts.
- [Club for Growth Foundation](sources/scorecards-club-for-growth.md): complete HTML ratings/actions and reviewed PDF weights.
- [Foreign Policy for America](sources/scorecards-foreign-policy-america.md): reviewed ratings, member exclusions and composite bill actions.
- [Americans for Democratic Action](sources/scorecards-ada.md): reviewed member scores, every printed action cell and procedural references.
- [NORML federal incumbent grades](sources/scorecards-norml.md): complete publisher-linked guides, literal grades and disclosed supporting actions.
- [NRA-PVF election incumbent grades](sources/scorecards-nra-pvf.md): named original state/election federal-incumbent cohorts, literal letter grades and complete source rereads.
- [NFIB federal scorecards](sources/scorecards-nfib.md): original public Quorum sheets, displayed CSV scores and source action cells.
- [FCNL selected congressional actions](sources/scorecards-fcnl.md): publisher-selected public Quorum sheets, literal vote and sponsorship cells, and current roster filters distinct from historical item periods.
- [NFIB congressional PDFs](sources/scorecards-nfib-pdf.md): reviewed named reports, historical scores and disclosed member actions.
- [Arts Action Fund federal scorecards](sources/scorecards-arts-action.md): reviewed PDF ratings, legislative indicators and member action cells.
- [FRC Action federal scorecards](sources/scorecards-frc-action.md): original public Quorum sheets and publisher narrative items.
- [FRC Action congressional PDFs](sources/scorecards-frc-action-pdf.md): reviewed historical chamber scores, exclusions and complete action grids.
- [FFRF Action Fund federal scorecards](sources/scorecards-ffrf-action.md): original public Quorum scores, member actions and adjustments.
- [ACEC congressional scorecards](sources/scorecards-acec.md): reviewed chamber ratings and scoring narratives from original PDFs.
- [National Parks Action Fund scorecards](sources/scorecards-national-parks-action.md): historical PDF ratings and source color-legend actions.
- [National Parks API catalogue](sources/scorecards-national-parks-action-api.md): native period scores, current directory context and bill catalogues.
- [National Parks API details](sources/scorecards-national-parks-action-api-details.md): complete native vote and sponsorship arrays, including neutral actions.
- [National Parks historical PDF](sources/scorecards-national-parks-action-pdf-2020.md): reviewed 2020 chamber ratings, doubled votes and literal eligibility categories.
- [NAACP congressional report card](sources/scorecards-naacp.md): complete named ratings-and-items rendition; action-grid qualification remains pending.
- [U.S. Chamber availability](sources/scorecards-us-chamber.md): explicit original-rendition refusal and historical discovery boundary.
- [U.S. Chamber archived native scorecards](sources/scorecards-us-chamber-archive.md): original JSON ratings, member contexts and action grids with archival custody.
- [U.S. Chamber composite scorecards](sources/scorecards-us-chamber-2019.md): archived annual and lifetime measurements, component weights and leadership actions.
- [U.S. Chamber archived HTML](sources/scorecards-us-chamber-html.md) and [legacy HTML](sources/scorecards-us-chamber-legacy-html.md): named chamber grids, source legends and historical format changes.
- [Gun Owners of America](sources/scorecards-goa.md) and [Planned Parenthood Action Fund](sources/scorecards-planned-parenthood.md): publisher-linked VoterVoice JSON editions and literal member actions.
- [National Association of Social Workers](sources/scorecards-nasw.md): national federal JSON editions, literal scores and complete criterion objects.
- [American Bakers Association](sources/scorecards-american-bakers.md): original federal JSON scores, exact source cohorts and separately cited missing-score display.
- [Food Policy Action lifetime PDF](sources/scorecards-food-policy-action-lifetime.md): literal lifetime ratings, an unnamed score row and source district values.
- [Planned Parenthood current profiles](sources/scorecards-planned-parenthood-current.md): current-office cumulative scores and disclosed action history.
- [National Retail Federation](sources/scorecards-nrf.md): complete original chamber grids, cosponsorship and letter actions.
- [NETWORK](sources/scorecards-network.md): reviewed PDF member scores, voting cells and source discrepancies.
- [SBA Pro-Life America](sources/scorecards-sba.md): complete native current and former member grades, with separate profile API data.
- [NIAC Action](sources/scorecards-niac-action.md): original current CSV metrics and point/flag cells, plus historical published-sheet grades and action glyphs.
- [NAM Voting Record](sources/scorecards-nam.md): named original PDFs with literal scores, awards, complete action grids and procedural footnotes.
- [SBA profile terms](sources/scorecards-sba-profiles.md): complete current and former profile term ratings, vote and activity observations.
- [ILA API catalogs](sources/scorecards-ila.md): native annual/lifetime measurements and weighted item catalogs.
- [ILA member details](sources/scorecards-ila-details.md): complete native score forms, categories, grades and member point cells.
- [AWI Compassion Index](sources/scorecards-awi.md): complete original Congress/chamber rating tables with literal member contexts.
- [AWI member profiles](sources/scorecards-awi-profiles.md): disclosed current-member actions and historical percentages displayed for that cohort.
- [AFGE voting tracker](sources/scorecards-afge.md): native item explanations and reviewed House and Senate member grids.
- [AFGE annual voting records](sources/scorecards-afge-pdf.md): named original editions with native scores, source legends and complete action grids.
- [AFGE recent annual voting records](sources/scorecards-afge-recent-pdf.md): grouped vote topics, distinct scoring columns and original annual and congressional period statements.
- [AFGE annual records with member notes](sources/scorecards-afge-noted-pdf.md): grouped actions, complete member grids, numbered notes and conflicting source citations.
- [Peace Action native scorecards](sources/scorecards-peace-action.md): stored source metrics, complete annual vote records and distinct reported query cohorts.
- [Peace Action joint 2010 record](sources/scorecards-peace-action-2010.md): complete original member percentages, scored items and literal result symbols.
- [Boilermakers Reporter scorecards](sources/scorecards-boilermakers.md): named original annual and lifetime scores, complete action grids and publisher corrections.
- [Lugar Center and McCourt Bipartisan Index](sources/scorecards-lugar-mccourt.md): original annual, congressional and lifetime HTML rankings with alternate views and methodology retained.
- [Radical Middle congressional reports](sources/scorecards-radical-middle.md): complete online leader ratings, issue-area narratives and a separate expert nomination poll.
- [National Farmers Union scorecard](sources/scorecards-national-farmers-union.md): archived original state tables, literal ratings, native actions and unresolved malformed cells.
- [SACE Action Fund scorecards](sources/scorecards-sace-action.md): original regional federal ratings, native vote grids, member exclusions and source scoring rules.
- [Reproductive Freedom for All](sources/scorecards-reproductive-freedom.md): reviewed annual originals, native member results, vacancies and party presentation.
- [FreedomWorks annual print tables](sources/scorecards-freedomworks.md): archived 2005-2020 key votes, weights, member exclusions and literal glyphs.
- [FreedomWorks WordPress tables](sources/scorecards-freedomworks-wordpress.md): archived House and Senate member tables, both scores, tooltips and mixed periods.
- [CPAC legacy scorecards](sources/scorecards-cpac.md) and [current scorecards](sources/scorecards-cpac-current.md): distinct GraphQL and Wix source renditions.
- [CPAC congressional PDF](sources/scorecards-cpac-pdf-2023.md): complete reviewed 2023 ratings and member results.
- [C4IP scorecards](sources/scorecards-c4ip.md): current public JSON and the historical report's reviewed semantic observations.
- [AFSCME scorecards](sources/scorecards-afscme.md): complete embedded member arrays and scoring definitions.
- [Drum Major Institute 2005](sources/scorecards-drum-major-2005.md): the complete visible original member grid, separate SCORE/GRADE values and located source explanations.
- [Drum Major Institute 2007](sources/scorecards-drum-major-2007.md): original percent/grade cells, publisher thumbs, issue labels and complete source context.
- [Consumer Federation of America newsletter ratings](sources/scorecards-consumer-federation.md): the complete reported four-senator lifetime-rating cohort, literal word values and full article context.
- [American Farm Bureau Federation](sources/scorecards-farm-bureau.md): the named archived Senate key-vote API tables, preferred positions and missing action fields.
- [Shriver Poverty Scorecard 2013](sources/scorecards-shriver-2013.md): visible percent/grade/glyph cells, eligibility, poverty context and original cohort discrepancy.
- [AFT voting record](sources/scorecards-aft.md): the original congressional member-result grids, with literal judgments and no fabricated aggregate ratings.
- [AGC native scorecard tables](sources/scorecards-agc.md): complete unfiltered aggregate ratings and key-vote indexes, with source district conflicts and distinct actions preserved.
- [CQ Roll Call native vote-study tables](sources/scorecards-congressional-quarterly.md) — separate support/participation metrics, literal member cohorts and complete rereads.
- [American Energy Alliance scorecards](sources/scorecards-american-energy-alliance.md): original DataTables JSON, member actions and component weights.
- [AAUW voting records](sources/scorecards-aauw.md), [Alliance for Retired Americans](sources/scorecards-ara.md), [Leadership Conference](sources/scorecards-leadership-conference.md) and [Humane World Action Fund](sources/scorecards-humane.md): complete edition scopes over privately retained PDF observations.
- [Public Citizen vote charts](sources/scorecards-public-citizen.md): complete named original archived HTML grids, literal period conflicts, additional description occurrences and source-located financial context.
- [Drug Policy Action House grades](sources/scorecards-drug-policy-action.md): complete named archived grade cohort, explicit source identities, literal incomplete grades and separate Senate/reference scope.
- [CWA native annual lists and key votes](sources/scorecards-communication-workers.md): complete selected member lists, sparse action grids, literal score anomalies and full source rereads.
- [National DAV archived scorecards](sources/scorecards-dav.md): complete named Capwiz grids, replacement occurrences, blank scores, native positions and source legend.
- [Teamsters archived scorecard](sources/scorecards-teamsters.md): complete named House Capwiz grid, replacement occurrences, delegate, blank scores and literal action legend.
- [21Wilberforce religious freedom scorecard](sources/scorecards/wilberforce.md): revised original PDF, source-located points, grades, recognition and narrative criteria.
- [UAW Senate voting record](sources/scorecards-uaw.md): original 2019 scores, native agreement glyphs, a blank vacancy context and linked publisher narratives.
- [Citizens for Global Solutions](sources/scorecards-global-solutions.md): original mixed-Congress grades, graphical extra credit, weighted key issues and separate HTML/PDF methodology observations.
- [Environment America](sources/scorecards-environment-america.md): original member/vote grids, literal period and summary conflicts, and separate named-cohort/state-average context.
- [SMART Transportation Division](sources/scorecards-smart-transportation.md): named original committee assessment, complete published member cohort and literal context without aggregate ratings.
- [SMART Transportation Division original PDF grids](sources/scorecards-smart-transportation-pdf.md): separate House and Senate source grids, literal statuses and complete private original-image observations.
- [GovTrack scorecard discovery](sources/scorecards-govtrack-discovery.md): pinned repository metadata and original-publisher leads, without rating imports.
- [Appropriations press releases](sources/press-releases.md): the House and Senate Appropriations Committees' RSS feeds at their two live URLs, every channel and item field kept, identity proved from the channel body.
- [Roll-call votes](sources/congress-votes.md): House Clerk and Senate LIS vote XML by locator, identity proved against the file, tallies and every member's vote with bioguide ids through the legislators crosswalk.
- [Committee rosters](sources/committee-rosters.md): the Congress.gov committee route beside the House Clerk's and Senate's roster files, whose assignments are proved from each file's own Congress statement.
- [Agency report blocks](sources/agency-report-blocks.md): the committee-report heading splitter over extracted page text and the two report-section aggregates, measured on real reports · [agency report readers](sources/agency-reports.md): native FOIA XML and Oversight.gov HTML for agency-report inputs.
- [Inspector General archives](sources/inspectors-general-archive.md): retained community report metadata and source-declared original-file links.
- [Bill versions](sources/congress-bill-versions.md): the sealed version-code vocabulary against the publisher's measured codes, format choice by rendition folder, and bill PDFs through the GovInfo body acquirer.
- [Bill tree and section diff](sources/congress-bill-tree.md): the DeltaTrack engine as a pinned dependency behind the `bill-diff` extra, with thin adapters that gate bytes through this repo's XML entry, keep an inventory of dropped elements, and shape diff records with provenance.
- [Congressional Record speech turns](sources/congressional-record-speeches.md): the @unitedstates `congressionalrecord` parser as a pinned fork dependency behind the `record-speeches` extra, reading one retained granule body against its own MODS or its issue's package MODS into speech turns with line spans, and a partial parse reported as partial.
- [Interpretation](interpretation.md): shared judgment over publisher facts, rules in tables and findings that name the rule: bill stage, money bills, bill signals, vote, release and member matching, section classification and summaries.
- [Reconstruction](reconstruction.md): deterministic structure from text renditions where retrieval has nothing structured to give -- evidence-linked nodes that name the rule that placed them, serialization to a pinned vocabulary with a source-map sidecar, five validation findings and an acceptance gate; the CFR benchmark measures it.
- [Tables](tables.md): the table contracts spicy-regs hosts, each with grain, identity, version column, supplier and per-column descriptions, and the one-pass bill-family build behind them.
- [Report of the Secretary of the Senate](sources/senate-secretary-report.md): the Senate's semiannual expenditure statement as a GovInfo `GPO-CDOC` package — what its listing and MODS state, and the ruled tables only the PDF holds.
- [GovInfo metadata](sources/govinfo-metadata.md): published field definitions and mapped source records · [preservation metadata (PREMIS)](sources/govinfo-premis.md): retained GovInfo PREMIS 2 XML and digest comparison.
- [Captured public comments](sources/public-comments.md)
- Agency comment systems outside regulations.gov: [SEC rule comments](sources/sec-comments.md), [FERC eLibrary](sources/ferc.md), [CFTC comments](sources/cftc-comments.md) and [USITC EDIS](sources/usitc-edis.md), with the [FCC ECFS attachment route](sources/fcc-ecfs-attachments.md) beside its [listings](sources/listings.md).
- [Agency scraper completion plan](research/agency-scraper-completion-2026-09-24.md): bounded live qualification, remaining source access and coverage work, and acceptance checks for durable acquisition and release verification.
- [Fetcher formats](fetcher-formats.md): current inputs and XML/JSON opportunities.
- [Source-field references](source-reference.md) · [Documented-value drift](source-domain-drift.md)
- [FEC acquisition](sources/fec.md): official JSON/XML metadata and separate originals · [bulk originals](sources/fec-bulk.md) · [positional rows](sources/fec-rows.md) · [PostgreSQL rows](sources/fec-postgres.md) · [filing fields](sources/fec-filing-fields.md).
- [CBO cost estimates](research/cbo-cost-estimate-routes-2026-09-20.md): the routes to the estimate index and text that do not depend on beating cbo.gov's wall · [what landed](research/cbo-cost-estimates-build-2026-09-20.md), re-derived offline from the retained bytes.
- [Remaining data and delivery gaps](research/remaining-gaps-2026-09-21.md): current cross-repository backlog, evidence, priorities and completion checks after validation, repairs and fork setup.
- [FEC research and integration handoff](research/fec-data-2026-09-11.md): inventory, bulk acquisition plan and retained evidence.
- [BillTrax intake plan](research/billtrax-port-2026-09-15.md): acquisition and parsing port from the sibling BillTrax app, phased with open decisions.
- [Legislative-branch data map](research/legislative-data-map-2026-09-18.md): what each Congress.gov, GovInfo and publisher route lists, from when, and which are integrated, ported or proposed; tables generated by `tools/analysis/legislative_data_map.py`.
- [Document capture schema](research/document-capture-schema-2026-09-19.md): one JSON shape for a captured federal document in any rendition, composing Rulespec's parent schema per family; six worked conversions produced by `tools/analysis/document_capture.py`.
- [congressional-tech reuse review](research/congressional-tech-reuse-2026-09-20.md): what the sibling `civictechdc/congressional-tech` monorepo holds, what is worth taking (one committee-to-YouTube-channel crosswalk), and what stays here, with an offline measurement of its Event-ID rule.

## Change shared behavior

- [Architecture](architecture.md): find the implementation and tests.
- [Releases](releases.md): publication, checks and profile extensions.
- [Ownership](source-ownership.md): SpicyDocs, SpicyRegs, DocSpec and Rulespec.
- [Decisions](decisions.md): reasons for unusual rules and current formats.
- [Task status](simplification-todo.md): open follow-ups, completed work and deferrals · [pre-work inventory](remaining-source-prework.md): the reuse review captured before the source fidelity fixes.
- [Release specification](superpowers/specs/2026-08-25-source-native-release-spec.md): exact format requirements.

[Corpus diagnostics](../tools/README.md), [repository checks](../scripts/README.md)
and [documentation maintenance](documentation.md) have their own guides.
